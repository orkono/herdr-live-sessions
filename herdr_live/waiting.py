"""Detect agent screens that are waiting for the user to answer a question.

Herdr reports `blocked` only for agents it recognises, which fails when panes
run inside an inner pty such as `atuin pty-proxy`. This module recognises the
choice dialogs Claude Code shows for questions, permission prompts and usage
limits directly from the visible screen text.
"""
from __future__ import annotations

import re

# A numbered choice with the selection cursor: "❯ 1. Yes".
_OPTION = re.compile(r"^\s*[❯›]\s*\d+\.\s+\S")
# The dialog footer: "Enter to select · ... · Esc to cancel", "Esc to cancel · Tab to amend".
_FOOTER = re.compile(r"\b(Enter to (select|confirm)|Esc to cancel)\b")
# Dialogs sit at the bottom of the screen; only the last lines are inspected,
# so prompt text quoted higher up in the conversation does not count.
_TAIL_LINES = 12


def is_waiting(text: str) -> bool:
    """True if the bottom of the screen shows a choice dialog."""
    tail = [line for line in text.splitlines() if line.strip()][-_TAIL_LINES:]
    has_option = any(_OPTION.match(line) for line in tail)
    has_footer = any(_FOOTER.search(line) for line in tail)
    return has_option and has_footer
