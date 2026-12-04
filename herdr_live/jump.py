"""Switch Herdr to the workspace and tab that hold a pane.

Only runs when the user asks for it (the `g` key or the viewer's button). Herdr
has no command to focus an arbitrary pane, so the tab is the finest target: the
tab opens with whichever of its panes was focused last.
"""
from __future__ import annotations

from herdr_live.herdr import HerdrClient, HerdrError


def go_to_pane(client: HerdrClient, pane_id: str) -> str | None:
    """Focus the pane's workspace, then its tab. Returns an error message or None."""
    try:
        pane = next((p for p in client.list_panes() if p.get("pane_id") == pane_id), None)
        if pane is None:
            return f"Pane closed: {pane_id}"
        workspace, tab = pane.get("workspace_id"), pane.get("tab_id")
        if not workspace or not tab:
            return f"No workspace/tab for {pane_id}"
        client.run("workspace", "focus", workspace)
        client.run("tab", "focus", tab)
    except HerdrError as exc:
        return str(exc)
    return None
