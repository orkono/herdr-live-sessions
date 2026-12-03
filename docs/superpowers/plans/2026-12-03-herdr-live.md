# herdr-live Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Herdr plugin that keeps a `LIVE` workspace whose tab shows, on the left, the agent panes whose screen changed recently and, on the right, a live colour view of the one clicked.

**Architecture:** Two long-running Python processes in two native Herdr panes of the LIVE workspace. The left process scans panes through the `herdr` CLI, tracks screen-content hashes and renders a clickable list; it writes the selected pane id to a state file. The right process polls that file and redraws the selected pane's `pane read --format ansi` output, clipped to its width. A `[[startup]]` hook creates the workspace idempotently.

**Tech Stack:** Python 3.11+ standard library only (`subprocess`, `json`, `tomllib`, `termios`, `tty`, `unicodedata`, `unittest`); Herdr 0.9.1 CLI.

**Spec:** `docs/superpowers/specs/2026-12-03-herdr-live-design.md`

## Global Constraints

- Standard library only; no `pip install`.
- Never send input to, resize, focus, zoom or move a watched pane. The only calls against non-LIVE panes are `herdr pane list` and `herdr pane read`.
- Agents watched by default: `claude`, `codex` (from `agent_session.agent`).
- Defaults: scan interval 2.0 s, active window 180 s, viewer interval 0.5 s, left/right split ≈ 35 % / 65 %.
- Activity is defined only by a change in the hash of `pane read --source visible --format text`; `agent_status` and `revision` are not used.
- Selection file: `$HERDR_PLUGIN_STATE_DIR/selected`, written atomically (`os.replace`).
- Config file: `$HERDR_PLUGIN_CONFIG_DIR/config.toml`, keys `scan_interval`, `active_window`, `viewer_interval`, `agents`; missing file or key → default.
- Herdr binary: `$HERDR_BIN_PATH`, falling back to `herdr` on `PATH`.
- Workspace label is exactly `LIVE`.
- English for code, comments, docs and commit messages; conventional commits.

## Review Focus

1. The selected pane is closed while being watched → viewer shows "pane closed", list drops it, nothing crashes. (Task 5 test `test_frame_for_missing_pane`; Task 3 test `test_read_pane_missing_raises`.)
2. Wide and multi-byte characters (`✳`, box drawing, emoji, Turkish letters) in source lines → clipped by display width, no wrapped or broken lines. (Task 1 test `test_clip_wide_chars`.)
3. The Herdr server is briefly unavailable or the CLI exits non-zero → one-line error in the pane, retry next tick. (Task 3 test `test_run_nonzero_raises_herdr_error`; Task 4 test `test_render_error_line`.)
4. The LIVE pane is resized → width and height are re-read every frame. (Task 5 test `test_frame_respects_size`.)
5. Startup runs again while LIVE already exists (Herdr restart, plugin re-link) → no second LIVE workspace. (Task 6 test `test_ensure_reuses_existing_workspace`.)

---

## File Structure

```
herdr-live/
  herdr-plugin.toml          manifest: startup hook + "open" action
  run.py                     entry point: `python3 run.py startup|list|viewer`
  herdr_live/
    __init__.py
    ansi.py                  ANSI-aware display-width clipping
    activity.py              content-hash activity tracker, age formatting
    herdr.py                 thin CLI client + pane filtering
    config.py                Config dataclass + loader
    state.py                 selected-pane file read/write
    list_ui.py               left pane: row building, rendering, mouse parsing, loop
    viewer.py                right pane: frame rendering, loop
    bootstrap.py             ensure LIVE workspace exists and runs both processes
  tests/
    test_ansi.py test_activity.py test_herdr.py test_config_state.py
    test_list_ui.py test_viewer.py test_bootstrap.py
  README.md
```

Run all tests with: `python3 -m unittest discover -s tests -v` (from repo root).

---

### Task 1: ANSI-aware clipping

**Files:** Create `herdr_live/__init__.py` (empty), `herdr_live/ansi.py`, `tests/test_ansi.py`

**Interfaces:**
- Produces: `display_width(text: str) -> int` (ignores escape sequences; East Asian Wide/Fullwidth and emoji = 2, combining = 0); `clip(line: str, width: int) -> str` (keeps every escape sequence encountered before the cut, stops adding printable chars once width would be exceeded, appends `"\x1b[0m"` if any SGR was seen, strips trailing `\r`).

- [ ] **Step 1: Write failing tests** in `tests/test_ansi.py`:
  - `test_clip_plain`: `clip("abcdef", 3) == "abc"`
  - `test_clip_keeps_colour`: `clip("\x1b[31mabcdef\x1b[0m", 2) == "\x1b[31mab\x1b[0m"`
  - `test_clip_wide_chars`: `clip("日本語", 5) == "日本"`; `display_width(clip("日本語abc", 5)) <= 5`; `display_width("çğış") == 4`; `display_width("✳ a") == 3`
  - `test_clip_shorter_than_width`: `clip("ab", 10) == "ab"`
  - `test_display_width_ignores_escapes`: `display_width("\x1b[38;2;1;2;3mhi\x1b[0m") == 2`
  - `test_clip_strips_cr`: `clip("ab\r", 10) == "ab"`
- [ ] **Step 2:** Run `python3 -m unittest tests.test_ansi -v` → FAIL (module missing).
- [ ] **Step 3:** Implement `display_width` and `clip` in `herdr_live/ansi.py`. Tokenise with one regex for CSI (`\x1b\[[0-?]*[ -/]*[@-~]`) and OSC (`\x1b\][^\x07]*(\x07|\x1b\\)`); width per char via `unicodedata.east_asian_width in ("W","F")` → 2, `unicodedata.combining` → 0, else 1.
- [ ] **Step 4:** Run the same command → PASS.
- [ ] **Step 5:** `git add herdr_live tests/test_ansi.py && git commit -m "feat: add ANSI-aware line clipping"`

### Task 2: Activity tracker

**Files:** Create `herdr_live/activity.py`, `tests/test_activity.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class PaneActivity: pane_id: str; last_change: float`
  - `class ActivityTracker: __init__(self, window: float)`; `update(self, contents: dict[str, str], now: float) -> None` (pane_id → visible text; first sight stores a baseline hash with no change time; a different hash sets `last_change = now`; ids absent from `contents` are forgotten); `active(self, now: float) -> list[PaneActivity]` (changed within `window`, newest first); `last_change(self, pane_id: str) -> float | None`.
  - `format_age(seconds: float) -> str`: `<60` → `"12s"`, `<3600` → `"3m"`, else `"2h"` (integer floor).

- [ ] **Step 1: Write failing tests:**
  - `test_first_sight_is_not_active`: update `{"a": "x"}` at 0 → `active(0) == []`
  - `test_change_marks_active`: update `{"a":"x"}`@0, `{"a":"y"}`@5 → `active(5) == [PaneActivity("a", 5)]`
  - `test_unchanged_stays_inactive`: `"x"`@0, `"x"`@5 → `[]`
  - `test_expires_after_window`: window 180, change @5 → `active(184) != []`, `active(186) == []`
  - `test_removed_pane_forgotten`: change @5 then update `{}`@6 → `active(6) == []`, `last_change("a") is None`
  - `test_newest_first`: a changes @5, b changes @7 → ids `["b","a"]`
  - `test_format_age`: `format_age(12.9)=="12s"`, `format_age(185)=="3m"`, `format_age(7300)=="2h"`
- [ ] **Step 2:** `python3 -m unittest tests.test_activity -v` → FAIL.
- [ ] **Step 3:** Implement in `herdr_live/activity.py`; hash with `hashlib.blake2b(text.encode(), digest_size=16)`; return new dicts rather than mutating inputs.
- [ ] **Step 4:** Same command → PASS.
- [ ] **Step 5:** `git commit -m "feat: add content-hash activity tracker"` (add the two files).

### Task 3: Herdr client, config and selection state

**Files:** Create `herdr_live/herdr.py`, `herdr_live/config.py`, `herdr_live/state.py`, `tests/test_herdr.py`, `tests/test_config_state.py`

**Interfaces:**
- Produces:
  - `class HerdrError(RuntimeError)`
  - `class HerdrClient: __init__(self, bin_path: str, runner=subprocess.run)`; `list_panes() -> list[dict]` (`result.panes` of `pane list`); `list_workspaces() -> list[dict]` (`result.workspaces` of `workspace list`); `read_pane(pane_id: str, fmt: str) -> str` (`pane read <id> --source visible --format <fmt>`); `run(*args: str) -> dict` (parsed JSON, `{}` for empty stdout). Non-zero exit → `HerdrError` carrying the first stderr line. Each call has `timeout=5`.
  - `default_bin() -> str`: `$HERDR_BIN_PATH` or `"herdr"`.
  - `filter_agent_panes(panes: list[dict], agents: tuple[str, ...], exclude_workspace: str | None) -> list[dict]`: keep panes whose `(agent_session or {}).get("agent")` is in `agents` and whose `workspace_id != exclude_workspace`.
  - `@dataclass(frozen=True) class Config: scan_interval: float = 2.0; active_window: float = 180.0; viewer_interval: float = 0.5; agents: tuple[str, ...] = ("claude", "codex")`; `load_config(path: Path) -> Config` (missing file → defaults; wrong-typed value → `ValueError` naming the key).
  - `state.write_selected(state_dir: Path, pane_id: str) -> None` (tmp file + `os.replace`); `state.read_selected(state_dir: Path) -> str | None`; `state.state_dir() -> Path` (`$HERDR_PLUGIN_STATE_DIR`, else `~/.local/state/herdr-live`, created if missing); `state.config_path() -> Path` (`$HERDR_PLUGIN_CONFIG_DIR/config.toml`, else `~/.config/herdr-live/config.toml`).

- [ ] **Step 1: Write failing tests** with a fake runner returning `subprocess.CompletedProcess`:
  - `test_list_panes_parses_result`: stdout `{"result":{"panes":[{"pane_id":"w1:p1"}]}}` → `[{"pane_id":"w1:p1"}]`; runner called with `["herdr","pane","list"]`
  - `test_read_pane_args`: runner receives `["herdr","pane","read","w1:p1","--source","visible","--format","ansi"]`
  - `test_run_nonzero_raises_herdr_error`: returncode 1, stderr `"boom\nmore"` → `HerdrError` with message containing `"boom"`
  - `test_read_pane_missing_raises`: returncode 1 → `HerdrError`
  - `test_filter_agent_panes`: from claude/w1, codex/w2, no-agent/w1, claude/wL with exclude `"wL"` → ids of first two only
  - `test_load_config_defaults` (missing path) and `test_load_config_override` (`active_window = 60`, `agents = ["claude"]` → `60.0`, `("claude",)`) and `test_load_config_bad_type` (`scan_interval = "x"` → `ValueError` mentioning `scan_interval`)
  - `test_selected_roundtrip`: `read_selected(tmp) is None`; write `"w1:p1"` → reads `"w1:p1"`
- [ ] **Step 2:** `python3 -m unittest tests.test_herdr tests.test_config_state -v` → FAIL.
- [ ] **Step 3:** Implement the three modules.
- [ ] **Step 4:** Same command → PASS. Then smoke-test against the real server: `python3 -c "from herdr_live.herdr import *; c=HerdrClient(default_bin()); print(len(filter_agent_panes(c.list_panes(),('claude','codex'),None)))"` → prints a number > 0.
- [ ] **Step 5:** Commit `feat: add herdr CLI client, config and selection state`.

### Task 4: List pane (left)

**Files:** Create `herdr_live/list_ui.py`, `tests/test_list_ui.py`

**Interfaces:**
- Consumes: `ActivityTracker`, `PaneActivity`, `format_age` (Task 2); `HerdrClient`, `HerdrError`, `filter_agent_panes`, `Config`, `load_config`, `state.*` (Task 3); `clip` (Task 1).
- Produces:
  - `@dataclass(frozen=True) class Row: pane_id: str; workspace: str; title: str; agent: str; age: str; active: bool`
  - `build_rows(active: list[PaneActivity], panes: dict[str, dict], ws_labels: dict[str, str], selected: str | None, now: float) -> list[Row]`: one row per active pane in tracker order; if `selected` is not active but still in `panes`, append it with `active=False`. Workspace column = label, falling back to the id.
  - `render(rows: list[Row], selected: str | None, width: int, height: int, error: str | None, window_minutes: int) -> list[str]`: line 0 header `"LIVE · <n> active"`; one line per row `"● <workspace> <title> <agent> <age>"` (`○` when inactive), selected row in reverse video, every line clipped to `width`; empty state text `f"No active sessions in the last {window_minutes} minutes"`; if `error`, last line is `"! " + error`. At most `height` lines.
  - `parse_click(data: bytes) -> int | None`: SGR mouse press `b"\x1b[<0;X;YM"` → zero-based screen row `Y-1`; anything else → `None`.
  - `main() -> None`: alt screen, hide cursor, enable `\x1b[?1000h\x1b[?1006h`, raw mode via `tty.setcbreak`; loop: every `scan_interval` scan (list panes, workspaces, read text of each filtered pane, `tracker.update`), redraw; between scans `select.select` on stdin with the remaining timeout; click on row line → `write_selected` and redraw; `↑`/`↓` move the highlight, Enter selects, `q` quits. Restore terminal in `finally`. `HerdrError` sets `error` and keeps looping. Exclude the LIVE workspace id read from `state_dir()/live_workspace`.

- [ ] **Step 1: Write failing tests:**
  - `test_build_rows_order_and_labels`: two activities (b newer) → rows `["b","a"]`, workspace `"ORKONO"` from labels, age `"5s"`
  - `test_build_rows_keeps_inactive_selection`: selected `"c"` present in panes but not active → last row `pane_id=="c"`, `active is False`
  - `test_build_rows_drops_closed_selection`: selected `"z"` not in panes → not in rows
  - `test_render_highlights_selected`: selected row line contains `"\x1b[7m"`
  - `test_render_empty_state`: no rows → a line contains `"No active sessions"`
  - `test_render_error_line`: `error="server down"` → last line starts with `"! server down"`
  - `test_render_clips_to_width`: every line `display_width(...) <= 20` for width 20
  - `test_parse_click`: `parse_click(b"\x1b[<0;5;3M") == 2`; release `b"\x1b[<0;5;3m"` → `None`; `b"x"` → `None`
- [ ] **Step 2:** `python3 -m unittest tests.test_list_ui -v` → FAIL.
- [ ] **Step 3:** Implement. Keep `main` under ~50 lines by splitting `scan(...)` and `handle_input(...)` helpers.
- [ ] **Step 4:** Tests PASS. Manual: in a spare Herdr pane run `python3 run.py list` (create `run.py` now with the `list` branch only) → list appears within 2 s after any agent prints; clicking a row updates `cat "$HOME/.local/state/herdr-live/selected"`; `q` restores the terminal.
- [ ] **Step 5:** Commit `feat: add LIVE list pane with mouse selection`.

### Task 5: Viewer pane (right)

**Files:** Create `herdr_live/viewer.py`, `tests/test_viewer.py`; modify `run.py` (add `viewer` branch)

**Interfaces:**
- Consumes: `clip` (Task 1); `HerdrClient`, `HerdrError`, `load_config`, `state.read_selected`, `state.state_dir` (Task 3).
- Produces:
  - `frame(header: str, body: str | None, message: str | None, width: int, height: int) -> str`: returns `"\x1b[H"` + header (reverse video, clipped) + up to `height-1` body lines from the **bottom** of `body` (the visible screen's last lines matter most), each clipped and followed by `"\x1b[K"`, then `"\x1b[J"`. When `body is None`, show `message` centred-ish on line 2.
  - `main() -> None`: alt screen, hide cursor; every `viewer_interval`: read selection; none → message `"Select a session on the left"`; else `read_pane(id, "ansi")`; `HerdrError` → if the id is no longer in `list_panes()` message `"Pane closed: <id>"`, otherwise `"! <error>"`. Header: `"<workspace label> · <title>"` (refreshed at most every 5 s). Size from `shutil.get_terminal_size()` each frame. Restore terminal on exit (`KeyboardInterrupt`, SIGTERM).

- [ ] **Step 1: Write failing tests:**
  - `test_frame_respects_size`: body of 50 lines of 200 chars, width 40, height 10 → 9 body lines, each `display_width <= 40`, and the last body line is source line 49
  - `test_frame_for_missing_pane`: `body=None, message="Pane closed: w1:p1"` → output contains `"Pane closed: w1:p1"`
  - `test_frame_starts_home_and_clears`: starts with `"\x1b[H"`, ends with `"\x1b[J"`
- [ ] **Step 2:** `python3 -m unittest tests.test_viewer -v` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Tests PASS. Manual: run `python3 run.py list` and `python3 run.py viewer` in two side-by-side panes → clicking a row switches the right side within 0.5 s, colours intact, no flicker, resizing the split re-clips.
- [ ] **Step 5:** Commit `feat: add live viewer pane`.

### Task 6: LIVE workspace bootstrap, manifest, install

**Files:** Create `herdr_live/bootstrap.py`, `herdr-plugin.toml`, `README.md`, `tests/test_bootstrap.py`; modify `run.py` (add `startup` branch)

**Interfaces:**
- Consumes: `HerdrClient`, `state.state_dir` (Task 3).
- Produces: `ensure_live_workspace(client: HerdrClient, state_dir: Path, run_py: Path) -> str` returning the LIVE workspace id.
  - If a workspace with label `LIVE` exists: reuse it. Read panes in it; if it has fewer than 2 panes, split the first one; for each of the left/right panes whose process is not our script (check `pane process-info` or the stored ids in `state_dir/live_panes.json`), `pane run` the right command.
  - Else: `workspace create --label LIVE --no-focus --cwd <repo>`, find its pane via `list_panes()` filtered by the new `workspace_id`, `pane split <pane> --direction right --ratio <r>`, find the new pane id the same way, then `pane run <left> python3 <run_py> list` and `pane run <right> python3 <run_py> viewer`.
  - Write `state_dir/live_workspace` (id) and `state_dir/live_panes.json`.
  - Before coding, check once by hand which side `--ratio` sizes (create a throwaway workspace, split with `--ratio 0.35`, look, close it) and pick the value giving the left pane ≈ 35 %.
- Manifest `herdr-plugin.toml`: `id = "orkono.herdr-live"`, `name = "herdr-live"`, `version = "0.1.0"`, `min_herdr_version = "0.9.1"`, `platforms = ["macos", "linux"]`, `[[startup]] command = ["python3", "run.py", "startup"]`, `[[actions]] id = "open"`, `title = "LIVE: open active sessions"`, `contexts = ["workspace"]`, `command = ["python3", "run.py", "startup", "--focus"]` (startup + `workspace focus <id>`).

- [ ] **Step 1: Write failing tests** with a fake client recording calls:
  - `test_ensure_creates_workspace_and_split`: no LIVE workspace → calls include `workspace create` with `--label LIVE`, one `pane split`, two `pane run` (one `list`, one `viewer`); returns new id; `live_workspace` file written
  - `test_ensure_reuses_existing_workspace`: LIVE exists with two panes recorded in `live_panes.json` and both running → no `workspace create`, no `pane split`
  - `test_ensure_restarts_missing_processes`: LIVE exists, two panes, processes not ours → two `pane run`, no create
- [ ] **Step 2:** `python3 -m unittest tests.test_bootstrap -v` → FAIL.
- [ ] **Step 3:** Implement `bootstrap.py`, the `startup` branch of `run.py`, the manifest, and a README (what it does, install with `herdr plugin link ~/Development/herdr-live`, config keys and defaults).
- [ ] **Step 4:** Full suite `python3 -m unittest discover -s tests -v` → all PASS. Then `herdr plugin link /Users/osmanhomek/Development/herdr-live`, `herdr plugin action` to invoke `open` (or restart Herdr), and verify: `LIVE` appears once in the Workspaces list; clicking it shows the split; list fills within a few seconds; clicking rows drives the viewer; running startup a second time creates no duplicate; `herdr plugin log` shows no errors.
- [ ] **Step 5:** Commit `feat: add LIVE workspace bootstrap and plugin manifest`; when `github.com/orkono/herdr-live` exists, `git push -u origin main`.
