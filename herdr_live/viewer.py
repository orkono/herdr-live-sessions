"""Right pane of herdr-live: redraws the selected pane's colour screen."""
from __future__ import annotations

import shutil
import signal
import sys
import time

from herdr_live.ansi import clip
from herdr_live.config import load_config
from herdr_live.herdr import HerdrClient, HerdrError, default_bin
from herdr_live.state import config_path, read_selected, state_dir

_ENTER_SCREEN = "\x1b[?1049h\x1b[?25l"
_LEAVE_SCREEN = "\x1b[?25h\x1b[?1049l"
_HEADER_TTL = 5.0
_NO_SELECTION = "Select a session on the left"


def frame(header: str, body: str | None, message: str | None,
          width: int, height: int) -> str:
    """Build one full redraw: reverse-video header, then the bottom of body."""
    lines = [f"\x1b[7m{clip(header, width)}\x1b[0m\x1b[K"]
    room = max(height - 1, 0)
    if body is None:
        shown = [clip(message or "", width)] if room else []
    else:
        rows = body.split("\n")
        if rows and rows[-1] == "":
            rows = rows[:-1]
        shown = [clip(r, width) for r in rows[-room:]] if room else []
    lines += [f"{ln}\x1b[K" for ln in shown]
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


def render_frame(client: HerdrClient, cache: _HeaderCache,
                 selected: str | None, now: float) -> str:
    """Produce the frame for the current selection and terminal size."""
    size = shutil.get_terminal_size()
    if selected is None:
        return frame("LIVE", None, _NO_SELECTION, size.columns, size.lines)
    body, message = _read_or_message(client, selected)
    return frame(cache.get(selected, now), body, message, size.columns, size.lines)


def _raise_exit(signum, _frame) -> None:
    raise SystemExit(0)


def main() -> None:
    config = load_config(config_path())
    directory = state_dir()
    client = HerdrClient(default_bin())
    cache = _HeaderCache(client)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, _raise_exit)
    try:
        sys.stdout.write(_ENTER_SCREEN)
        while True:
            try:
                out = render_frame(client, cache, read_selected(directory), time.time())
            except HerdrError as exc:
                size = shutil.get_terminal_size()
                out = frame("LIVE", None, f"! {exc}", size.columns, size.lines)
            sys.stdout.write(out)
            sys.stdout.flush()
            time.sleep(config.viewer_interval)
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write(_LEAVE_SCREEN)
        sys.stdout.flush()
