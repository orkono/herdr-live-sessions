#!/usr/bin/env python3
"""Dispatcher for herdr-live panes: run.py <list|viewer|startup>."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main(argv: list[str]) -> int:
    command = argv[1] if len(argv) > 1 else ""
    if command == "list":
        from herdr_live.list_ui import main as list_main

        list_main()
        return 0
    if command == "viewer":
        from herdr_live.viewer import main as viewer_main

        viewer_main()
        return 0
    print("usage: run.py <list|viewer|startup>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
