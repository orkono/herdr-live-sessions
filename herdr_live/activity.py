"""Content-hash activity tracking for watched panes."""

import hashlib
from dataclasses import dataclass


@dataclass(frozen=True)
class PaneActivity:
    pane_id: str
    last_change: float


def _digest(text: str) -> bytes:
    return hashlib.blake2b(text.encode(), digest_size=16).digest()


class ActivityTracker:
    def __init__(self, window: float):
        self._window = window
        self._hashes: dict[str, bytes] = {}
        self._changes: dict[str, float] = {}

    def update(self, contents: dict[str, str], now: float,
               keep: frozenset[str] = frozenset()) -> None:
        """Record new screen contents. Ids in `keep` (still present, but their
        read failed) retain their previous hash and last change."""
        hashes = {pid: _digest(text) for pid, text in contents.items()}
        kept_hashes = {
            pid: self._hashes[pid] for pid in keep
            if pid not in hashes and pid in self._hashes
        }
        changes = {
            pid: self._changes[pid]
            for pid in (*hashes, *kept_hashes) if pid in self._changes
        }
        for pid, digest in hashes.items():
            previous = self._hashes.get(pid)
            if previous is not None and previous != digest:
                changes[pid] = now
        self._hashes = {**hashes, **kept_hashes}
        self._changes = changes

    def active(self, now: float) -> list[PaneActivity]:
        items = [
            PaneActivity(pid, ts)
            for pid, ts in self._changes.items()
            if now - ts <= self._window
        ]
        return sorted(items, key=lambda p: p.last_change, reverse=True)

    def last_change(self, pane_id: str) -> float | None:
        return self._changes.get(pane_id)


def format_age(seconds: float) -> str:
    whole = int(seconds)
    if whole < 60:
        return f"{whole}s"
    if whole < 3600:
        return f"{whole // 60}m"
    return f"{whole // 3600}h"
