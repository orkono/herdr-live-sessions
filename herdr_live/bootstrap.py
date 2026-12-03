"""Create or repair the LIVE workspace: list pane on the left, viewer on the right."""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

from herdr_live.herdr import HerdrClient, HerdrError
from herdr_live.state import read_pidfile

LIVE_LABEL = "LIVE"
# `pane split --ratio` sizes the original (left) pane: 0.35 gives ~35 % left.
SPLIT_RATIO = "0.35"
ROLES = ("list", "viewer")
FORWARDED_ENV = ("HERDR_PLUGIN_CONFIG_DIR", "HERDR_BIN_PATH")


def runs_role(cmdlines: list[str], role: str) -> bool:
    """True if one of the command lines is `... run.py <role>`."""
    for cmdline in cmdlines:
        tokens = cmdline.split()
        for i, token in enumerate(tokens[:-1]):
            if Path(token).name == "run.py" and tokens[i + 1] == role:
                return True
    return False


def pid_runs_role(pid: int, role: str) -> bool:
    """True if the local process `pid` is `... run.py <role>`."""
    try:
        proc = subprocess.run(
            ["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, timeout=5
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0 and runs_role([proc.stdout.strip()], role)


def is_running(client: HerdrClient, pane: str, role: str, state_dir: Path) -> bool:
    """process-info first; shells wrapped in an inner pty (e.g. atuin pty-proxy)
    hide python from it, so fall back to the pidfile the role wrote at start."""
    if runs_role(client.process_cmdlines(pane), role):
        return True
    recorded = read_pidfile(state_dir, role)
    return recorded is not None and recorded[1] == pane and pid_runs_role(recorded[0], role)


def _pane_ids(client: HerdrClient, workspace_id: str) -> list[str]:
    return [p["pane_id"] for p in client.list_panes() if p.get("workspace_id") == workspace_id]


def _find_live(client: HerdrClient) -> str | None:
    for ws in client.list_workspaces():
        if ws.get("label") == LIVE_LABEL:
            return ws["workspace_id"]
    return None


def _create_workspace(client: HerdrClient, cwd: Path) -> str:
    result = client.run(
        "workspace", "create", "--label", LIVE_LABEL, "--no-focus", "--cwd", str(cwd)
    )
    created = result.get("result", {}).get("workspace", {}).get("workspace_id")
    ws_id = created or _find_live(client)
    if ws_id is None:
        detail = json.dumps(result)[:200]
        raise HerdrError(f"LIVE workspace not found after create: {detail}")
    return ws_id


def _read_stored(state_dir: Path) -> dict:
    try:
        data = json.loads((state_dir / "live_panes.json").read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _ordered_panes(existing: list[str], stored: dict) -> list[str]:
    """Stored list/viewer ids if both still exist, else the listed order."""
    remembered = [stored.get(role) for role in ROLES]
    if all(pane in existing for pane in remembered):
        return remembered
    return existing[:2]


def _ensure_split(client: HerdrClient, ws_id: str, panes: list[str]) -> list[str]:
    if not panes:
        raise HerdrError(f"LIVE workspace {ws_id} has no panes")
    if len(panes) >= 2:
        return panes
    left = panes[0]
    client.run("pane", "split", left, "--direction", "right", "--ratio", SPLIT_RATIO, "--no-focus")
    others = [p for p in _pane_ids(client, ws_id) if p != left]
    if not others:
        raise HerdrError(f"split of {left} produced no new pane")
    return [left, others[0]]


def pane_command(run_py: Path, role: str, state_dir: Path) -> str:
    """Shell line for a LIVE pane; plugin env is forwarded since the pane shell lacks it."""
    env = [f"HERDR_PLUGIN_STATE_DIR={state_dir}"]
    env += [f"{key}={os.environ[key]}" for key in FORWARDED_ENV if os.environ.get(key)]
    return shlex.join(["env", *env, sys.executable, str(run_py), role])


def _start_missing(client: HerdrClient, panes: list[str], run_py: Path, state_dir: Path) -> None:
    for pane, role in zip(panes, ROLES):
        if not is_running(client, pane, role, state_dir):
            client.run("pane", "run", pane, pane_command(run_py, role, state_dir))


def _write_state(state_dir: Path, ws_id: str, panes: list[str]) -> None:
    (state_dir / "live_workspace").write_text(ws_id)
    (state_dir / "live_panes.json").write_text(json.dumps(dict(zip(ROLES, panes))))


def ensure_live_workspace(client: HerdrClient, state_dir: Path, run_py: Path) -> str:
    """Ensure exactly one LIVE workspace runs the list and viewer; return its id."""
    ws_id = _find_live(client) or _create_workspace(client, run_py.parent)
    existing = _pane_ids(client, ws_id)
    panes = _ensure_split(client, ws_id, _ordered_panes(existing, _read_stored(state_dir)))
    _start_missing(client, panes, run_py, state_dir)
    _write_state(state_dir, ws_id, panes)
    return ws_id
