"""Right pane of herdr-live: redraws the selected pane's colour screen."""
from __future__ import annotations

import os
import re
import select
import shutil
import signal
import sys
import termios
import time
import tty
from pathlib import Path

from herdr_live.ansi import clip, display_width
from herdr_live.config import load_config
from herdr_live.herdr import HerdrClient, HerdrError, default_bin
from herdr_live.jump import go_to_pane
from herdr_live.state import config_path, read_selected, state_dir

_ENTER_SCREEN = "\x1b[?1049h\x1b[?25l\x1b[?7l\x1b[?1000h\x1b[?1006h"
_LEAVE_SCREEN = "\x1b[?1006l\x1b[?1000l\x1b[?7h\x1b[?25h\x1b[?1049l"
# Clickable button at the right end of the header; `g` does the same.
BUTTON = "[ go to tab ]"
_BUTTON_STYLE = "\x1b[0;1;30;43m"
_NOTICE_TTL = 4.0
_PRESS = re.compile(rb"\x1b\[<0;(\d+);(\d+)M")
_TOKEN = re.compile(rb"\x1b\[<\d+;\d+;\d+[Mm]|\x1b\[[0-?]*[ -/]*[@-~]|.", re.DOTALL)
_ERASE_EOL = "\x1b[K"
_HEADER_TTL = 5.0
_NO_SELECTION = "Select a session on the left"


def _erase_tail(line: str, width: int) -> str:
    """Append erase-to-end-of-line unless the line fills the width: erasing in
    the pending-wrap state would blank the last column."""
    return line if display_width(line) >= width else line + _ERASE_EOL


def _header_lines(header: str, width: int, button: str | None) -> list[str]:
    """Reverse-video top bar: the header, then, with a button, a second row
    that starts with the button."""
    head = clip(header, width)
    first = f"\x1b[7m{head}{' ' * (width - display_width(head))}\x1b[0m"
    bw = display_width(button) if button else 0
    if not button or width <= bw:
        return [first]
    return [first, f"{_BUTTON_STYLE}{button}\x1b[0m\x1b[7m{' ' * (width - bw)}\x1b[0m"]


def frame(header: str, body: str | None, message: str | None,
          width: int, height: int, button: str | None = None) -> str:
    """Build one full redraw: reverse-video header, then the bottom of body."""
    lines = _header_lines(header, width, button)
    room = max(height - len(lines), 0)
    if body is None:
        shown = [clip(message or "", width)] if room else []
    else:
        rows = body.split("\n")
        if rows and rows[-1] == "":
            rows = rows[:-1]
        shown = [clip(r, width) for r in rows[-room:]] if room else []
    lines += [_erase_tail(ln, width) for ln in shown]
    return "\x1b[H" + "\r\n".join(lines) + "\x1b[J"


def _header_for(client: HerdrClient, pane_id: str) -> str:
    """Header text '<workspace label> · <title>' for a pane."""
    pane = next((p for p in client.list_panes() if p.get("pane_id") == pane_id), None)
    if pane is None:
        return pane_id
    ws_id = pane.get("workspace_id", "")
    labels = {w["workspace_id"]: w.get("label", "") for w in client.list_workspaces()}
    return f"{labels.get(ws_id, ws_id)} · {pane.get('terminal_title_stripped', '')}"


def _read_or_message(client: HerdrClient, pane_id: str) -> tuple[str | None, str | None]:
    try:
        return client.read_pane(pane_id, "ansi"), None
    except HerdrError as exc:
        try:
            alive = any(p.get("pane_id") == pane_id for p in client.list_panes())
        except HerdrError:
            alive = True
        return None, (f"! {exc}" if alive else f"Pane closed: {pane_id}")


class _HeaderCache:
    def __init__(self, client: HerdrClient):
        self._client = client
        self._pane: str | None = None
        self._text = ""
        self._at = 0.0

    def get(self, pane_id: str, now: float) -> str:
        if pane_id != self._pane or now - self._at >= _HEADER_TTL:
            try:
                self._text = _header_for(self._client, pane_id)
            except HerdrError:
                self._text = self._text if pane_id == self._pane else pane_id
            self._pane, self._at = pane_id, now
        return self._text


def button_clicked(token: bytes, width: int) -> bool:
    """True for a left press on the button (second top-bar row, left end)."""
    match = _PRESS.fullmatch(token)
    if not match or width <= display_width(BUTTON):
        return False
    column, row = int(match.group(1)), int(match.group(2))
    return row == 2 and column <= display_width(BUTTON)


def wants_jump(data: bytes, width: int) -> bool:
    """True if an input chunk holds a `g` key or a click on the button."""
    return any(t in (b"g", b"G") or button_clicked(t, width)
               for t in (m.group() for m in _TOKEN.finditer(data)))


def render_frame(client: HerdrClient, cache: _HeaderCache,
                 selected: str | None, now: float, notice: str | None = None) -> str:
    """Produce the frame for the current selection and terminal size."""
    size = shutil.get_terminal_size()
    if selected is None:
        return frame("LIVE", None, _NO_SELECTION, size.columns, size.lines)
    body, message = _read_or_message(client, selected)
    header = notice or cache.get(selected, now)
    return frame(header, body, message, size.columns, size.lines, BUTTON)


def _safe_selected(directory: Path) -> tuple[str | None, str | None]:
    """Read the selection; an unreadable file becomes a message, not a crash."""
    try:
        return read_selected(directory), None
    except OSError as exc:
        return None, f"! {exc}"


def _raise_exit(signum, _frame) -> None:
    raise SystemExit(0)


def _next_frame(client, cache, directory, notice) -> str:
    try:
        selected, problem = _safe_selected(directory)
        if problem:
            size = shutil.get_terminal_size()
            return frame("LIVE", None, problem, size.columns, size.lines)
        return render_frame(client, cache, selected, time.time(), notice)
    except HerdrError as exc:
        size = shutil.get_terminal_size()
        return frame("LIVE", None, f"! {exc}", size.columns, size.lines)


def _jump(client: HerdrClient, directory: Path) -> str | None:
    """Go to the selected pane's tab; returns a notice to show, or None."""
    selected, problem = _safe_selected(directory)
    if problem or selected is None:
        return problem
    error = go_to_pane(client, selected)
    return f"! {error}" if error else None


def _loop(client, cache, directory, interval: float) -> None:
    fd = sys.stdin.fileno()
    notice, notice_until = None, 0.0
    while True:
        if notice and time.time() >= notice_until:
            notice = None
        sys.stdout.write(_next_frame(client, cache, directory, notice))
        sys.stdout.flush()
        ready, _, _ = select.select([fd], [], [], interval)
        if ready:
            data = os.read(fd, 1024)
            if data in (b"q", b"Q"):
                return
            if wants_jump(data, shutil.get_terminal_size().columns):
                notice = _jump(client, directory)
                notice_until = time.time() + _NOTICE_TTL


def main() -> None:
    config = load_config(config_path())
    directory = state_dir()
    client = HerdrClient(default_bin())
    cache = _HeaderCache(client)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, _raise_exit)
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        sys.stdout.write(_ENTER_SCREEN)
        _loop(client, cache, directory, config.viewer_interval)
    except KeyboardInterrupt:
        pass
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        sys.stdout.write(_LEAVE_SCREEN)
        sys.stdout.flush()
