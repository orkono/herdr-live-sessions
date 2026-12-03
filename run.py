#!/usr/bin/env python3
"""Dispatcher for herdr-live panes: run.py <list|viewer|startup>."""
import os
import sys
from pathlib import Path

RUN_PY = Path(__file__).resolve()
sys.path.insert(0, str(RUN_PY.parent))


def _startup(focus: bool) -> int:
    from herdr_live.bootstrap import ensure_live_workspace
    from herdr_live.herdr import HerdrClient, HerdrError, default_bin
    from herdr_live.state import state_dir

    client = HerdrClient(default_bin())
    try:
        ws_id = ensure_live_workspace(client, state_dir(), RUN_PY)
        if focus:
            client.run("workspace", "focus", ws_id)
    except HerdrError as exc:
        print(f"herdr-live startup failed: {exc}", file=sys.stderr)
        return 1
    return 0


def _record_pid(role: str) -> None:
    from herdr_live.state import state_dir, write_pidfile

    write_pidfile(state_dir(), role, os.getpid(), os.environ.get("HERDR_PANE_ID", ""))


def main(argv: list[str]) -> int:
    command = argv[1] if len(argv) > 1 else ""
    if command in ("list", "viewer"):
        _record_pid(command)
    if command == "list":
        from herdr_live.list_ui import main as list_main

        list_main()
        return 0
    if command == "viewer":
        from herdr_live.viewer import main as viewer_main

        viewer_main()
        return 0
    if command == "startup":
        return _startup(focus="--focus" in argv[2:])
    print("usage: run.py <list|viewer|startup [--focus]>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
