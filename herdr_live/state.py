"""Selection state shared between the scanner and the viewer."""
from __future__ import annotations

import json
import os
from pathlib import Path


def state_dir() -> Path:
    env = os.environ.get("HERDR_PLUGIN_STATE_DIR")
    path = Path(env) if env else Path.home() / ".local" / "state" / "herdr-live-sessions"
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_path() -> Path:
    env = os.environ.get("HERDR_PLUGIN_CONFIG_DIR")
    base = Path(env) if env else Path.home() / ".config" / "herdr-live-sessions"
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


def write_pidfile(state_dir: Path, role: str, pid: int, pane_id: str) -> None:
    """Record which process serves a LIVE role, and in which pane."""
    target = state_dir / f"{role}.pid.json"
    tmp = state_dir / f"{role}.pid.json.tmp"
    tmp.write_text(json.dumps({"pid": pid, "pane": pane_id}))
    os.replace(tmp, target)


def read_pidfile(state_dir: Path, role: str) -> tuple[int, str] | None:
    try:
        data = json.loads((state_dir / f"{role}.pid.json").read_text())
        return int(data["pid"]), str(data["pane"])
    except (FileNotFoundError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None
