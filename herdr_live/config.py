"""Plugin configuration loaded from config.toml."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

_FLOAT_KEYS = ("scan_interval", "active_window", "viewer_interval", "preview_delay")


@dataclass(frozen=True)
class Config:
    scan_interval: float = 2.0
    active_window: float = 180.0
    viewer_interval: float = 0.5
    # Empty means every agent kind Herdr recognises.
    agents: tuple[str, ...] = ()
    # Seconds the arrow-key highlight must rest on a row before the viewer follows.
    preview_delay: float = 1.5


def load_config(path: Path) -> Config:
    if not path.exists():
        return Config()
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    values: dict = {}
    for key in _FLOAT_KEYS:
        if key in data:
            v = data[key]
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError(f"config key '{key}' must be a number")
            values[key] = float(v)
    if "agents" in data:
        v = data["agents"]
        if not isinstance(v, list) or not all(isinstance(a, str) for a in v):
            raise ValueError("config key 'agents' must be a list of strings")
        values["agents"] = tuple(v)
    return Config(**values)
