"""Find which agent really runs in a pane by walking its process tree.

Herdr's `agent_session` can be stale (a pane that ran Codex and now runs Claude
keeps the Codex session) and misses agents behind an inner pty such as
`atuin pty-proxy`. The process tree under the pane's shell is the ground truth.
"""
from __future__ import annotations

import os
import re
import subprocess
from collections import deque

from herdr_live.agents import KINDS
from herdr_live.herdr import HerdrClient, HerdrError

_INTERPRETERS = {"node", "bun", "deno", "python", "python3"}
_SCRIPT_SUFFIXES = (".js", ".mjs", ".cjs", ".py")
# "muse", "muse-bin-1.4.25-R9361.1", "claude-2.1.3": a kind, optional "-bin",
# optional version. Anything else after the kind ("codex-helper") is not an agent.
_VERSIONED = re.compile(r"([a-z]+)(?:-bin)?(?:[-_@]v?\d[\w.\-]*)?")


def _kind_name(name: str) -> str | None:
    match = _VERSIONED.fullmatch(name)
    return match.group(1) if match and match.group(1) in KINDS else None


def parse_ps(output: str) -> dict[int, list[tuple[int, list[str]]]]:
    """`ps -axo pid=,ppid=,args=` output -> {ppid: [(pid, argv), ...]}."""
    children: dict[int, list[tuple[int, list[str]]]] = {}
    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 3 or not (parts[0].isdigit() and parts[1].isdigit()):
            continue
        children.setdefault(int(parts[1]), []).append((int(parts[0]), parts[2:]))
    return children


def kind_of(argv: list[str]) -> str | None:
    """Agent kind of one command line: `claude ...`, `node .../bin/codex ...`."""
    if not argv:
        return None
    name = os.path.basename(argv[0])
    if name in _INTERPRETERS and len(argv) > 1:
        script = os.path.basename(argv[1])
        for suffix in _SCRIPT_SUFFIXES:
            script = script.removesuffix(suffix)
        return _kind_name(script)
    return _kind_name(name)


def agent_in_tree(root: int, children: dict[int, list[tuple[int, list[str]]]]) -> str | None:
    """Shallowest agent below `root`, so an agent's own helper processes do not count."""
    queue = deque(children.get(root, []))
    seen = {root}
    while queue:
        pid, argv = queue.popleft()
        if pid in seen:
            continue
        seen.add(pid)
        kind = kind_of(argv)
        if kind:
            return kind
        queue.extend(children.get(pid, []))
    return None


def _run_ps() -> str:
    proc = subprocess.run(["ps", "-axo", "pid=,ppid=,args="],
                          capture_output=True, text=True, timeout=5)
    if proc.returncode != 0:
        raise OSError(f"ps failed: exit code {proc.returncode}")
    return proc.stdout


class AgentDetector:
    """Agent kind per pane from the process tree; shell pids are cached."""

    def __init__(self, client: HerdrClient, run_ps=_run_ps):
        self._client = client
        self._run_ps = run_ps
        self._shells: dict[str, int] = {}

    def kinds(self, pane_ids: list[str]) -> dict[str, str]:
        """{pane_id: kind} for panes whose tree holds an agent. Empty if ps fails."""
        try:
            children = parse_ps(self._run_ps())
        except (OSError, subprocess.SubprocessError):
            return {}
        alive = {pid for kids in children.values() for pid, _ in kids}
        self._shells = {p: s for p, s in self._shells.items() if p in pane_ids and s in alive}
        found: dict[str, str] = {}
        for pane_id in pane_ids:
            shell = self._shell_pid(pane_id)
            kind = agent_in_tree(shell, children) if shell else None
            if kind:
                found[pane_id] = kind
        return found

    def _shell_pid(self, pane_id: str) -> int | None:
        if pane_id not in self._shells:
            try:
                pid = self._client.shell_pid(pane_id)
            except HerdrError:
                return None
            if pid is None:
                return None
            self._shells = {**self._shells, pane_id: pid}
        return self._shells[pane_id]


def with_detected_agents(panes: list[dict], kinds: dict[str, str]) -> list[dict]:
    """Copies of the panes with `agent_session.agent` replaced by the detected kind;
    panes without a detected agent keep Herdr's own label."""
    def fix(pane: dict) -> dict:
        kind = kinds.get(pane.get("pane_id", ""))
        if not kind:
            return pane
        return {**pane, "agent_session": {**(pane.get("agent_session") or {}), "agent": kind}}

    return [fix(p) for p in panes]
