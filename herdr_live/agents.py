"""Display names and colours for the agent kinds Herdr recognises."""
from __future__ import annotations

_NAMES = {
    "claude": "Claude", "codex": "Codex", "muse": "Muse", "gemini": "Gemini",
    "opencode": "OpenCode", "copilot": "Copilot", "cursor": "Cursor",
    "qwen": "Qwen", "kimi": "Kimi", "grok": "Grok", "amp": "Amp", "pi": "Pi",
    "droid": "Droid", "devin": "Devin", "cline": "Cline", "kiro": "Kiro",
    "kilo": "Kilo", "hermes": "Hermes", "letta": "Letta", "qodercli": "Qoder",
    "mastracode": "Mastra", "agy": "Antigravity", "omp": "OMP", "maki": "Maki",
}
# Executable names of the agent kinds Herdr can start (`herdr agent start --kind`).
KINDS = frozenset(_NAMES)
# 256-colour foregrounds; kinds not listed use the default colour.
_COLOURS = {
    "claude": 209, "codex": 44, "muse": 141, "gemini": 75, "opencode": 220,
    "copilot": 250, "cursor": 252, "qwen": 99, "kimi": 81, "grok": 247,
    "amp": 203, "pi": 114, "droid": 178,
}


def display_name(kind: str) -> str:
    """'claude' -> 'Claude'; unknown kinds are capitalised."""
    return _NAMES.get(kind, kind[:1].upper() + kind[1:]) if kind else "?"


def coloured(kind: str) -> str:
    """Bold display name in the kind's colour, followed by an SGR reset of both."""
    code = _COLOURS.get(kind)
    colour = f"\x1b[38;5;{code}m" if code is not None else ""
    return f"\x1b[1m{colour}{display_name(kind)}\x1b[22;39m"
