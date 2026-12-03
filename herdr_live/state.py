"""Selection state shared between the scanner and the viewer."""
from __future__ import annotations

import os
from pathlib import Path


def state_dir() -> Path:
    env = os.environ.get("HERDR_PLUGIN_STATE_DIR")
    path = Path(env) if env else Path.home() / ".local" / "state" / "herdr-live"
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_path() -> Path:
    env = os.environ.get("HERDR_PLUGIN_CONFIG_DIR")
    base = Path(env) if env else Path.home() / ".config" / "herdr-live"
    return base / "config.toml"


def write_selected(state_dir: Path, pane_id: str) -> None:
    target = state_dir / "selected"
    tmp = state_dir / "selected.tmp"
    tmp.write_text(pane_id)
    os.replace(tmp, target)


def read_selected(state_dir: Path) -> str | None:
    try:
        text = (state_dir / "selected").read_text().strip()
    except FileNotFoundError:
        return None
    return text or None
