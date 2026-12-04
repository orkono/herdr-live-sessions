"""Create or repair the LIVE workspace: list pane on the left, viewer on the right."""
from __future__ import annotations

import fcntl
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
    try:
        cmdlines = client.process_cmdlines(pane)
    except HerdrError:
        cmdlines = []
    if runs_role(cmdlines, role):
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


def _serving_roles(client: HerdrClient, panes: list[str], state_dir: Path) -> dict:
    """Map each role to a pane that already runs it, decided by what is running."""
    serving: dict = {}
    for role in ROLES:
        for pane in panes:
            if pane not in serving.values() and is_running(client, pane, role, state_dir):
                serving[role] = pane
                break
    return serving


def _split_new_pane(client: HerdrClient, ws_id: str, base: str) -> str:
    before = set(_pane_ids(client, ws_id))
    result = client.run(
        "pane", "split", base, "--direction", "right", "--ratio", SPLIT_RATIO, "--no-focus"
    )
    new = result.get("result", {}).get("pane", {}).get("pane_id")
    added = [p for p in _pane_ids(client, ws_id) if p not in before]
    if new or added:
        return new or added[0]
    raise HerdrError(f"split of {base} produced no new pane")


def _assign_missing(client, ws_id, panes, serving, stored) -> dict:
    """Give every role without a running process a free pane, splitting if none is left.
    Free panes prefer the role stored for them. A recreated pane may swap the layout."""
    assigned = dict(serving)
    for role in ROLES:
        if role in assigned:
            continue
        free = [p for p in panes if p not in assigned.values()]
        if stored.get(role) in free:
            assigned[role] = stored[role]
        elif free:
            assigned[role] = free[0]
        else:
            assigned[role] = _split_new_pane(client, ws_id, panes[0])
    return assigned


def pane_command(run_py: Path, role: str, state_dir: Path) -> str:
    """Shell line for a LIVE pane; plugin env is forwarded since the pane shell lacks it."""
    env = [f"HERDR_PLUGIN_STATE_DIR={state_dir}"]
    env += [f"{key}={os.environ[key]}" for key in FORWARDED_ENV if os.environ.get(key)]
    return shlex.join(["env", *env, sys.executable, str(run_py), role])


def _start(client: HerdrClient, panes: dict, run_py: Path, state_dir: Path) -> None:
    for role, pane in panes.items():
        # Keys typed into the pane while its role was not reading input sit in
        # the shell's line buffer and would be prepended to the command.
        client.run("pane", "send-keys", pane, "ctrl+u")
        client.run("pane", "run", pane, pane_command(run_py, role, state_dir))


def _write_state(state_dir: Path, ws_id: str, panes: dict) -> None:
    (state_dir / "live_workspace").write_text(ws_id)
    (state_dir / "live_panes.json").write_text(json.dumps({r: panes[r] for r in ROLES}))


def ensure_live_workspace(client: HerdrClient, state_dir: Path, run_py: Path) -> str:
    """Ensure exactly one LIVE workspace runs the list and viewer; return its id.
    Serialised by an exclusive lock so concurrent callers cannot both create one."""
    with open(state_dir / "startup.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _ensure_locked(client, state_dir, run_py)


def _ensure_locked(client: HerdrClient, state_dir: Path, run_py: Path) -> str:
    ws_id = _find_live(client) or _create_workspace(client, run_py.parent)
    existing = _pane_ids(client, ws_id)
    if not existing:
        raise HerdrError(f"LIVE workspace {ws_id} has no panes")
    serving = _serving_roles(client, existing, state_dir)
    assigned = _assign_missing(client, ws_id, existing, serving, _read_stored(state_dir))
    _start(client, {r: assigned[r] for r in ROLES if r not in serving}, run_py, state_dir)
    _write_state(state_dir, ws_id, assigned)
    return ws_id
