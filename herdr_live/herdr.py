"""Thin client for the herdr CLI."""
from __future__ import annotations

import json
import os
import subprocess

TIMEOUT_SECONDS = 5


class HerdrError(RuntimeError):
    """Raised when a herdr CLI call fails."""


def default_bin() -> str:
    return os.environ.get("HERDR_BIN_PATH") or "herdr"


class HerdrClient:
    def __init__(self, bin_path: str, runner=subprocess.run):
        self._bin = bin_path
        self._runner = runner

    def _exec(self, *args: str) -> str:
        argv = [self._bin, *args]
        try:
            proc = self._runner(
                argv, capture_output=True, text=True, timeout=TIMEOUT_SECONDS
            )
        except subprocess.TimeoutExpired as exc:
            raise HerdrError(f"herdr timed out: {' '.join(args)}") from exc
        except FileNotFoundError as exc:
            raise HerdrError(f"herdr binary not found: {self._bin}") from exc
        if proc.returncode != 0:
            lines = (proc.stderr or "").strip().splitlines()
            detail = lines[0] if lines else f"exit code {proc.returncode}"
            raise HerdrError(f"herdr {' '.join(args)} failed: {detail}")
        return proc.stdout or ""

    def run(self, *args: str) -> dict:
        out = self._exec(*args)
        if not out.strip():
            return {}
        try:
            return json.loads(out)
        except json.JSONDecodeError as exc:
            raise HerdrError(f"invalid JSON from herdr {' '.join(args)}") from exc

    def list_panes(self) -> list[dict]:
        return self.run("pane", "list").get("result", {}).get("panes", [])

    def list_workspaces(self) -> list[dict]:
        return self.run("workspace", "list").get("result", {}).get("workspaces", [])

    def list_tabs(self) -> list[dict]:
        return self.run("tab", "list").get("result", {}).get("tabs", [])

    def shell_pid(self, pane_id: str) -> int | None:
        """Pid of the pane's shell process."""
        info = self.run("pane", "process-info", "--pane", pane_id)
        pid = info.get("result", {}).get("process_info", {}).get("shell_pid")
        return pid if isinstance(pid, int) else None

    def process_cmdlines(self, pane_id: str) -> list[str]:
        """Command lines of the pane's foreground processes."""
        info = self.run("pane", "process-info", "--pane", pane_id)
        procs = info.get("result", {}).get("process_info", {}).get("foreground_processes", [])
        return [p.get("cmdline") or "" for p in procs]

    def read_pane(self, pane_id: str, fmt: str) -> str:
        return self._exec("pane", "read", pane_id, "--source", "visible", "--format", fmt)


def filter_agent_panes(
    panes: list[dict], agents: tuple[str, ...], exclude_workspace: str | None
) -> list[dict]:
    """Panes running an agent, outside LIVE; `agents` limits the kinds (empty: all)."""
    def wanted(kind) -> bool:
        return bool(kind) and (not agents or kind in agents)

    return [
        p
        for p in panes
        if wanted((p.get("agent_session") or {}).get("agent"))
        and p.get("workspace_id") != exclude_workspace
    ]
