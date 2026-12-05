"""Card layout of the LIVE list: header, blank line, then one card per session.

    LIVE · 1 waiting · 2 active

    ? Claude · infra › db     1m
      Upgrade Postgres

    ● Codex · web › ui        5s
      Dark mode toggle
"""
from __future__ import annotations

from dataclasses import dataclass

from herdr_live.agents import coloured
from herdr_live.ansi import clip, display_width

_REVERSE = "\x1b[7m"
_RESET = "\x1b[0m"
_WAITING_MARK = "\x1b[33m?\x1b[39m"
TOP = 2            # screen lines above the first card: header + blank
CARD_LINES = 2
CARD_STEP = 3      # card lines + one blank separator


@dataclass(frozen=True)
class Row:
    pane_id: str
    workspace: str
    title: str
    agent: str
    age: str
    active: bool
    waiting: bool = False
    tab: str = ""


def header(rows: list[Row]) -> str:
    waiting = sum(r.waiting for r in rows)
    active = sum(r.active and not r.waiting for r in rows)
    prefix = f"LIVE · {waiting} waiting · " if waiting else "LIVE · "
    return f"{prefix}{active} active"


def card_lines(row: Row, selected: bool, width: int) -> list[str]:
    """Two lines: marker, agent, workspace and right-aligned age; then the title."""
    marker = _WAITING_MARK if row.waiting else ("●" if row.active else "○")
    place = f"{row.workspace} › {row.tab}" if row.tab else row.workspace
    left = clip(f"{marker} {coloured(row.agent)} · {place}",
                max(width - display_width(row.age) - 1, 0))
    gap = max(width - display_width(left) - display_width(row.age), 1)
    first = clip(f"{left}{' ' * gap}{row.age}", width)
    second = clip(f"  {row.title}", width)
    if not selected:
        return [first, second]
    return [_highlight(first, width), _highlight(second, width)]


def _highlight(line: str, width: int) -> str:
    """Reverse video across the full width; inner resets re-enable reverse."""
    body = line.replace(_RESET, _RESET + _REVERSE)
    return f"{_REVERSE}{body}{' ' * (width - display_width(line))}{_RESET}"


def render(rows: list[Row], selected: str | None, width: int, height: int,
           error: str | None, window_minutes: int) -> list[str]:
    lines = [header(rows), ""]
    if rows:
        for i, row in enumerate(rows):
            if i:
                lines.append("")
            lines += card_lines(row, row.pane_id == selected, width)
    else:
        lines.append(f"No active sessions in the last {window_minutes} minutes")
    if error:
        lines = lines[: max(height - 1, 1)] + ["! " + error]
    return [clip(ln, width) for ln in lines[:height]]


def row_at(screen_line: int, count: int) -> int | None:
    """Index of the card drawn on a 0-based screen line, or None."""
    offset = screen_line - TOP
    if offset < 0 or offset % CARD_STEP >= CARD_LINES:
        return None
    index = offset // CARD_STEP
    return index if index < count else None
