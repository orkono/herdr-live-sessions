"""ANSI-aware width measurement and clipping for terminal lines."""

import re
import unicodedata

_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07]*(?:\x07|\x1b\\)")
_SGR = re.compile(r"\x1b\[[0-9;:]*m")
_RESET = "\x1b[0m"


def _char_width(char: str) -> int:
    if unicodedata.combining(char):
        return 0
    if unicodedata.east_asian_width(char) in ("W", "F"):
        return 2
    return 1


def _tokens(text: str):
    """Yield (is_escape, chunk) pairs; plain text is yielded per character."""
    pos = 0
    for match in _ESCAPE.finditer(text):
        for char in text[pos:match.start()]:
            yield False, char
        yield True, match.group()
        pos = match.end()
    for char in text[pos:]:
        yield False, char


def display_width(text: str) -> int:
    """Number of terminal columns the text occupies, ignoring escapes."""
    return sum(_char_width(chunk) for is_escape, chunk in _tokens(text) if not is_escape)


def clip(line: str, width: int) -> str:
    """Cut a line to `width` columns, keeping escapes seen before the cut."""
    out = []
    used = 0
    saw_sgr = False
    ends_reset = False
    for is_escape, chunk in _tokens(line.rstrip("\r")):
        if is_escape:
            out.append(chunk)
            if _SGR.fullmatch(chunk):
                saw_sgr = True
                ends_reset = chunk in (_RESET, "\x1b[m")
            continue
        char_width = _char_width(chunk)
        if used + char_width > width:
            break
        out.append(chunk)
        used += char_width
    if saw_sgr and not ends_reset:
        out.append(_RESET)
    return "".join(out)
