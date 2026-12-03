# herdr-live — design

Date: 2026-12-03
Status: draft, awaiting approval

## Intent

The user runs dozens of AI agent panes (Claude Code, Codex) across many Herdr
workspaces — 115 panes, ~64 of them agents, at the time of writing. He wants one
place to see which of them are working right now and to watch any one of them
without leaving that place. Watching is enough; typing into the watched session
is not required.

## Goals

- A workspace labelled **LIVE** that appears in Herdr's normal Workspaces list.
  Clicking it is the entry point.
- Its tab is split in two:
  - **Left — list:** agent panes whose screen changed in the last few minutes,
    most recent first, showing workspace, title, agent and "last change" age.
  - **Right — viewer:** the screen of the pane selected on the left, in colour,
    refreshed about twice a second.
- Selecting by mouse click on the left (keyboard arrows + Enter as a fallback).

## Non-goals

- Typing into or controlling the watched session from LIVE.
- A grid of several viewers at once.
- A plugin-provided sidebar item (Herdr plugin v1 has no such hook; the LIVE
  workspace replaces it).
- Other named Herdr sessions or remote machines — only the current session.

## Anti-goals (failure even if it "works")

- Disturbing the watched panes: no resize, no focus stealing, no input, no
  moving panes between workspaces.
- Noticeable CPU load or lag in Herdr.
- Listing panes that are merely open — the list must reflect real activity.

## Constraints found during recon (herdr 0.9.1 on this machine)

- `herdr pane list` returns JSON with `pane_id`, `workspace_id`, `tab_id`,
  `agent_session.agent` (claude / codex / absent), `agent_status`,
  `terminal_title_stripped`, `revision`.
- `agent_status` is `unknown` for nearly all panes, so it cannot define
  "active".
- `revision` does **not** change when pane output changes, so it cannot define
  "active" either.
- `herdr pane read <id> --source visible --format ansi|text` works; reading all
  64 agent panes as text took 0.35 s in total.
- Source panes are wider than half a tab, so ANSI lines must be clipped to the
  viewer width without breaking escape sequences.
- Plugin manifest is `herdr-plugin.toml` with `[[startup]]`, `[[actions]]`,
  `[[panes]]`; commands are argv (not shell). Env provides
  `HERDR_BIN_PATH`, `HERDR_PLUGIN_STATE_DIR`, `HERDR_PLUGIN_CONFIG_DIR`.
  Installed locally with `herdr plugin link`.

## Approaches considered

1. **Two Herdr panes, list + viewer, sharing a state file — chosen.**
   Herdr's own split, mouse-resizable; each side restarts independently.
2. One TUI drawing both halves in a single pane. Simpler click handling, but a
   self-drawn divider, no native resize, and harder clipping. Rejected.
3. Moving the real pane into LIVE, or nesting `herdr session attach`. The first
   tears the pane out of its workspace; the second applies only to named
   sessions, not panes. Rejected.

## Design

**Language/runtime:** Python 3, standard library only (builder's call;
available on the machine, no install step).

**Repository:** `~/Development/herdr-live`, remote `github.com/orkono/herdr-live-sessions`
(created by the owner).

**Startup (`[[startup]]`):** idempotently ensure the LIVE workspace exists:
find a workspace labelled `LIVE`; if missing, create it without focusing, split
its pane vertically (~35 % left / 65 % right), run the list command on the left
and the viewer command on the right. Remember the LIVE pane ids in the state
dir and exclude LIVE's own panes from the list. If the workspace exists but its
processes are gone (e.g. after a restart), re-run them.

**Activity tracker (left process):** every 2 s, list panes, keep those with an
agent of `claude` or `codex`, read each one's visible text, hash it, and record
the time the hash last changed. A pane is *active* if it changed within the
window (default 180 s). On first sight a pane gets a baseline, not a "changed"
stamp. Panes that disappear are dropped.

**List UI (left):** full-screen terminal UI with SGR mouse reporting. Rows:
status dot, workspace label (or id), title, agent, age ("12s", "2m"). Click or
Enter selects; selection is written atomically to
`$HERDR_PLUGIN_STATE_DIR/selected`. The selected row stays highlighted and
stays visible even if it drops out of the active window. Empty state: "no
active sessions in the last 3 minutes".

**Viewer (right):** every 0.5 s, read the selected id, run
`pane read --source visible --format ansi`, clip each line to the viewer width
preserving escape sequences, and redraw in place (cursor home, overwrite, clear
to end of line) to avoid flicker. One header line with workspace + title. If
nothing is selected or the pane is gone, show a short message.

**Config:** scan interval, active window, viewer interval and agent list are
read from `$HERDR_PLUGIN_CONFIG_DIR/config.toml` (tomllib), with the defaults
above.

**Errors:** a failing `herdr` call shows a one-line error in the affected pane
and retries on the next tick; it never crashes the loop silently.

**Tests:** `unittest` for the pure parts — ANSI-aware clipping, the activity
tracker (baseline, change, expiry, removal), pane filtering, age formatting.
Manual check in Herdr for startup, click selection and live refresh.

## Left to the builder

- Exact manifest fields and whether the panes are plain panes run via
  `pane run` or `[[panes]]` plugin panes — whichever keeps LIVE a normal
  workspace in the sidebar.
- Terminal UI details (colours, column widths, truncation).
- How workspace labels are looked up (`workspace list` cached per scan).
