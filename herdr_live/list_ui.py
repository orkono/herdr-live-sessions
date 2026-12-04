"""Left pane of herdr-live: recently active agent panes, click to select."""
from __future__ import annotations

import os
import re
import select
import shutil
import sys
import termios
import time
import tty
from dataclasses import dataclass
from typing import Callable
from pathlib import Path

from herdr_live.activity import ActivityTracker, PaneActivity, format_age
from herdr_live.ansi import clip, display_width
from herdr_live.config import Config, load_config
from herdr_live.herdr import HerdrClient, HerdrError, default_bin, filter_agent_panes
from herdr_live.jump import go_to_pane
from herdr_live.state import config_path, read_selected, state_dir, write_selected
from herdr_live.waiting import is_waiting

_CLICK = re.compile(rb"\x1b\[<0;(\d+);(\d+)M")
_REVERSE = "\x1b[7m"
_RESET = "\x1b[0m"
_WAITING_MARK = "\x1b[33m?\x1b[39m"
_ENTER_SCREEN = "\x1b[?1049h\x1b[?25l\x1b[?7l\x1b[?1000h\x1b[?1006h"
_LEAVE_SCREEN = "\x1b[?1006l\x1b[?1000l\x1b[?7h\x1b[?25h\x1b[?1049l"
_KEY_UP = b"\x1b[A"
_KEY_DOWN = b"\x1b[B"


@dataclass(frozen=True)
class Row:
    pane_id: str
    workspace: str
    title: str
    agent: str
    age: str
    active: bool
    waiting: bool = False


def _make_row(pane_id, pane, ws_labels, age, active, waiting=False) -> Row:
    ws_id = pane.get("workspace_id", "")
    return Row(
        pane_id=pane_id,
        workspace=ws_labels.get(ws_id, ws_id),
        title=pane.get("terminal_title_stripped", ""),
        agent=(pane.get("agent_session") or {}).get("agent", ""),
        age=age,
        active=active,
        waiting=waiting,
    )


def build_rows(
    active: list[PaneActivity],
    panes: dict[str, dict],
    ws_labels: dict[str, str],
    selected: str | None,
    now: float,
    waiting: frozenset[str] = frozenset(),
    changed_at: dict[str, float] | None = None,
) -> list[Row]:
    """Waiting panes first (no time limit), then recently active ones."""
    changed_at = changed_at or {}
    rows = [
        _make_row(pid, panes[pid], ws_labels,
                  format_age(now - changed_at[pid]) if pid in changed_at else "-",
                  True, waiting=True)
        for pid in sorted(waiting, key=lambda p: -changed_at.get(p, 0.0))
        if pid in panes
    ]
    rows += [
        _make_row(a.pane_id, panes[a.pane_id], ws_labels,
                  format_age(now - a.last_change), True)
        for a in active
        if a.pane_id in panes and a.pane_id not in waiting
    ]
    if selected in panes and selected not in {r.pane_id for r in rows}:
        rows.append(_make_row(selected, panes[selected], ws_labels, "-", False))
    return rows


def _row_line(row: Row, selected: str | None) -> str:
    marker = _WAITING_MARK if row.waiting else ("●" if row.active else "○")
    text = f"{marker} {row.workspace} {row.title} {row.agent} {row.age}"
    return f"{_REVERSE}{text}{_RESET}" if row.pane_id == selected else text


def render(
    rows: list[Row],
    selected: str | None,
    width: int,
    height: int,
    error: str | None,
    window_minutes: int,
) -> list[str]:
    lines = [_header(rows)]
    if rows:
        lines += [_row_line(r, selected) for r in rows]
    else:
        lines.append(f"No active sessions in the last {window_minutes} minutes")
    if error:
        lines = lines[: max(height - 1, 1)] + ["! " + error]
    return [clip(ln, width) for ln in lines[:height]]


def _header(rows: list[Row]) -> str:
    waiting = sum(r.waiting for r in rows)
    active = sum(r.active and not r.waiting for r in rows)
    prefix = f"LIVE · {waiting} waiting · " if waiting else "LIVE · "
    return f"{prefix}{active} active"


def parse_click(data: bytes) -> int | None:
    match = _CLICK.fullmatch(data)
    return int(match.group(2)) - 1 if match else None


@dataclass
class UiState:
    rows: list[Row]
    selected: str | None
    error: str | None = None


def _live_workspace(directory: Path) -> str | None:
    try:
        return (directory / "live_workspace").read_text().strip() or None
    except FileNotFoundError:
        return None


def scan(
    client: HerdrClient,
    tracker: ActivityTracker,
    config: Config,
    exclude_workspace: str | None,
    selected: str | None,
    now: float,
) -> tuple[list[Row], int]:
    """Poll herdr once, update the tracker; return (rows, failed read count)."""
    panes = filter_agent_panes(client.list_panes(), config.agents, exclude_workspace)
    labels = {w["workspace_id"]: w.get("label", "") for w in client.list_workspaces()}
    contents: dict[str, str] = {}
    failed: set[str] = set()
    for pane in panes:
        try:
            contents[pane["pane_id"]] = client.read_pane(pane["pane_id"], "text")
        except HerdrError:
            failed.add(pane["pane_id"])
    tracker.update(contents, now, keep=frozenset(failed))
    by_id = {p["pane_id"]: p for p in panes}
    waiting = _waiting_ids(panes, contents)
    changed_at = {pid: t for pid in waiting if (t := tracker.last_change(pid)) is not None}
    rows = build_rows(tracker.active(now), by_id, labels, selected, now,
                      waiting=waiting, changed_at=changed_at)
    return rows, len(failed)


def _waiting_ids(panes: list[dict], contents: dict[str, str]) -> frozenset[str]:
    """Panes Herdr reports as blocked, or whose screen shows a choice dialog."""
    blocked = {p["pane_id"] for p in panes if p.get("agent_status") == "blocked"}
    dialogs = {pid for pid, text in contents.items() if is_waiting(text)}
    return frozenset(blocked | dialogs)


def _move(state: UiState, step: int) -> str | None:
    ids = [r.pane_id for r in state.rows]
    if not ids:
        return state.selected
    if state.selected not in ids:
        return ids[0]
    return ids[max(0, min(len(ids) - 1, ids.index(state.selected) + step))]


_TOKEN = re.compile(rb"\x1b\[<\d+;\d+;\d+[Mm]|\x1b\[[0-?]*[ -/]*[@-~]|.", re.DOTALL)


Jump = Callable[[str], "str | None"]


def _apply_token(token: bytes, state: UiState, directory: Path,
                 jump: Jump | None) -> bool:
    """Apply one input token. Returns True to quit."""
    if token in (b"q", b"Q"):
        return True
    if token in (b"g", b"G"):
        if state.selected and jump is not None:
            write_selected(directory, state.selected)
            state.error = jump(state.selected)
        return False
    if token == _KEY_UP:
        state.selected = _move(state, -1)
    elif token == _KEY_DOWN:
        state.selected = _move(state, 1)
    elif token in (b"\r", b"\n"):
        if state.selected:
            write_selected(directory, state.selected)
    else:
        row = parse_click(token)
        index = None if row is None else row - 1
        if index is not None and 0 <= index < len(state.rows):
            state.selected = state.rows[index].pane_id
            write_selected(directory, state.selected)
    return False


def handle_input(data: bytes, state: UiState, directory: Path,
                 jump: Jump | None = None) -> bool:
    """Apply every event in an input chunk in order. Returns True to quit.

    `jump(pane_id)` switches Herdr to the pane's tab (the `g` key) and returns
    an error message or None.
    """
    for match in _TOKEN.finditer(data):
        if _apply_token(match.group(), state, directory, jump):
            return True
    return False


def draw_text(lines: list[str], width: int) -> str:
    """Full-redraw text; erase-to-EOL only on lines shorter than the width."""
    def tail(line: str) -> str:
        return line if display_width(line) >= width else line + "\x1b[K"

    return "\x1b[H" + "\r\n".join(tail(ln) for ln in lines) + "\x1b[J"


def _draw(state: UiState, config: Config) -> None:
    size = shutil.get_terminal_size()
    lines = render(state.rows, state.selected, size.columns, size.lines,
                   state.error, int(config.active_window // 60))
    sys.stdout.write(draw_text(lines, size.columns))
    sys.stdout.flush()


def _loop(client, tracker, config, directory, state) -> None:
    fd = sys.stdin.fileno()
    next_scan = 0.0
    while True:
        now = time.time()
        if now >= next_scan:
            try:
                state.rows, failed = scan(client, tracker, config,
                                          _live_workspace(directory), state.selected, now)
                state.error = f"{failed} pane reads failed" if failed else None
            except HerdrError as exc:
                state.error = str(exc)
            next_scan = now + config.scan_interval
            _draw(state, config)
        ready, _, _ = select.select([fd], [], [], max(0.0, next_scan - time.time()))
        if ready:
            if handle_input(os.read(fd, 1024), state, directory,
                            lambda pid: go_to_pane(client, pid)):
                return
            _draw(state, config)


def main() -> None:
    config = load_config(config_path())
    directory = state_dir()
    client = HerdrClient(default_bin())
    tracker = ActivityTracker(config.active_window)
    state = UiState(rows=[], selected=read_selected(directory))
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        sys.stdout.write(_ENTER_SCREEN)
        _loop(client, tracker, config, directory, state)
    except KeyboardInterrupt:
        pass
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        sys.stdout.write(_LEAVE_SCREEN)
        sys.stdout.flush()
