"""Render the README demo as an asciicast, using the plugin's own drawing code.

All sessions, workspaces and screens are made up. Run from the repository root:

    python3 scripts/make_demo.py /tmp/demo.cast
    agg --font-size 16 /tmp/demo.cast assets/demo-v0.6.gif
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from herdr_live.ansi import clip, display_width  # noqa: E402
from herdr_live.list_ui import Row, render  # noqa: E402
from herdr_live.viewer import BUTTON, frame  # noqa: E402

WIDTH, HEIGHT = 120, 30
SIDEBAR = 18
LIST_WIDTH = 34
VIEW_WIDTH = WIDTH - SIDEBAR - LIST_WIDTH - 2
WORKSPACES = ["api", "web", "docs", "infra", "LIVE"]
DIM, BOLD, RESET = "\x1b[2m", "\x1b[1m", "\x1b[0m"
ORANGE, GREEN, CYAN, YELLOW = "\x1b[38;5;209m", "\x1b[32m", "\x1b[36m", "\x1b[33m"

SESSIONS = {
    "w1:p1": ("api", "server", "Add rate limiting", "claude"),
    "w2:p1": ("web", "ui", "Dark mode toggle", "codex"),
    "w3:p2": ("docs", "guide", "Rewrite install guide", "muse"),
    "w4:p1": ("infra", "db", "Upgrade Postgres", "claude"),
}


def row(pane_id: str, age: str, waiting: bool = False) -> Row:
    ws, tab, title, agent = SESSIONS[pane_id]
    return Row(pane_id, ws, title, agent, age, True, waiting, tab)


def claude_screen(task: str, steps: list[str], prompt: str = "") -> str:
    lines = [f"{ORANGE}✻{RESET} {BOLD}Claude Code{RESET}", "",
             f"{DIM}>{RESET} {task}", ""]
    for step in steps:
        lines += [f"{GREEN}●{RESET} {step}", ""]
    lines += [f"{DIM}{'─' * 60}{RESET}", f"> {prompt}", f"{DIM}{'─' * 60}{RESET}"]
    return "\n".join(lines)


def codex_screen(steps: list[str]) -> str:
    lines = [f"{CYAN}>_ Codex{RESET}", "", "› Add a dark mode toggle to the header", ""]
    lines += [f"• {s}" for s in steps]
    return "\n".join(lines + ["", f"{DIM}  Working (esc to interrupt){RESET}"])


def question_screen() -> str:
    return "\n".join([
        f"{ORANGE}✻{RESET} {BOLD}Claude Code{RESET}", "",
        f"{DIM}>{RESET} Upgrade Postgres from 15 to 17", "",
        f"{GREEN}●{RESET} Read docker-compose.yml and the migration notes", "",
        f"{GREEN}●{RESET} Two ways to upgrade; I need your call.", "",
        f"{DIM}{'─' * 60}{RESET}",
        " ☐ Upgrade method", "",
        "How should the database be upgraded?", "",
        f"{CYAN}❯ 1. pg_upgrade in place{RESET}",
        "     Fast, needs a short downtime",
        "  2. Dump and restore",
        "     Slower, safest",
        "  3. Type something.", "",
        f"{DIM}Enter to select · ↑/↓ to navigate · Esc to cancel{RESET}",
    ])


def sidebar(active_ws: str) -> list[str]:
    lines = [f"{BOLD} Workspaces{RESET}", ""]
    for ws in WORKSPACES:
        text = f" ● {ws}"
        if ws == active_ws:
            lines.append(f"\x1b[7m{text}{' ' * (SIDEBAR - len(text))}{RESET}")
        else:
            color = YELLOW if ws == "LIVE" else DIM
            lines.append(f" {color}●{RESET} {ws}")
    return lines


def frame_lines(raw: str) -> list[str]:
    body = raw[len("\x1b[H"):-len("\x1b[J")]
    return [ln.removesuffix("\x1b[K") for ln in body.split("\r\n")]


def pad(text: str, width: int) -> str:
    text = clip(text, width)
    return text + RESET + " " * (width - display_width(text))


def compose(columns: list[tuple[list[str], int]]) -> str:
    out = []
    for y in range(HEIGHT):
        cells = [pad(lines[y] if y < len(lines) else "", w) for lines, w in columns]
        out.append(f"{DIM}│{RESET}".join(cells))
    return "\x1b[H\x1b[2J" + "\r\n".join(out)


def live_screen(rows: list[Row], selected: str, header: str, body: str,
                pressed: bool = False) -> str:
    left = render(rows, selected, LIST_WIDTH, HEIGHT, None, 3)
    right = frame_lines(frame(header, body, None, VIEW_WIDTH, HEIGHT, BUTTON))
    if pressed:
        right[1] = right[1].replace("\x1b[0;1;30;43m", "\x1b[0;1;97;41m")
    return compose([(sidebar("LIVE"), SIDEBAR), (left, LIST_WIDTH), (right, VIEW_WIDTH)])


def workspace_screen(ws: str, body: str) -> str:
    tabs = f"\x1b[7m 1 {ws} {RESET} {DIM}2 shell{RESET}"
    lines = [tabs, ""] + body.split("\n")
    return compose([(sidebar(ws), SIDEBAR), (lines, WIDTH - SIDEBAR - 1)])


def scenes() -> list[tuple[float, str]]:
    rows = [row("w4:p1", "1m", waiting=True), row("w1:p1", "2s"),
            row("w2:p1", "5s"), row("w3:p2", "48s")]
    api_steps = ["Read src/server.ts and src/routes/*.ts",
                 "Added a token-bucket limiter in src/middleware/rate.ts",
                 "Wired it into the /v1 router, 100 req/min per key",
                 "Running npm test… 42 passed"]
    web_steps = ["Explored src/components/Header.tsx",
                 "Added ThemeToggle with prefers-color-scheme default",
                 "Stored the choice in localStorage",
                 "Updated 3 snapshots"]
    api = "api · Add rate limiting"
    shots: list[tuple[float, str]] = []
    for n in range(1, 5):
        shots.append((0.7, live_screen(rows, "w1:p1", api,
                                       claude_screen("Add rate limiting to the API",
                                                     api_steps[:n]))))
    for n in range(1, 5):
        shots.append((0.7, live_screen(rows, "w2:p1", "web · Dark mode toggle",
                                       codex_screen(web_steps[:n]))))
    ask = "infra · Upgrade Postgres"
    shots.append((2.2, live_screen(rows, "w4:p1", ask, question_screen())))
    shots.append((0.5, live_screen(rows, "w4:p1", ask, question_screen(), pressed=True)))
    shots.append((3.0, workspace_screen("infra", question_screen())))
    return shots


def main(path: str) -> None:
    header = {"version": 2, "width": WIDTH, "height": HEIGHT,
              "env": {"TERM": "xterm-256color"}}
    events, clock = [], 0.0
    for duration, screen in scenes():
        events.append([round(clock, 3), "o", screen])
        clock += duration
    events.append([round(clock, 3), "o", ""])
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(header) + "\n")
        for event in events:
            fh.write(json.dumps(event) + "\n")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "demo.cast")
