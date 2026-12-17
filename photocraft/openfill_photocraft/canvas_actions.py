# SPDX-License-Identifier: Apache-2.0
"""Document-checked PhotoCraft commands for the floating canvas controls."""

from __future__ import annotations

from .selection import MAX_GROW_PIXELS, active, key_for, valid_grow_pixels
from .selection_advice import tab_file
from .tips import NO_PICTURE

MOVED = "Another picture is in front now. Check it and click again."
_COMMANDS = {
    "undo": "history.undo",
    "redo": "history.redo",
    "fit": "view.fitOnScreen",
    "actual": "view.actualPixels",
    "zoom_in": "view.zoomIn",
    "zoom_out": "view.zoomOut",
    "edges": "view.show.selectionEdges",
    "screen": "view.screenMode.cycle",
}
_BRUSHES = ("add", "subtract")
# Commands that change only the view, never the picture: they work while results wait.
VIEW = frozenset({"fit", "actual", "zoom_in", "zoom_out", "edges", "screen"})


def _check_ready(service, document_key: str, *, view: bool = False) -> None:
    if not document_key:
        raise ValueError(NO_PICTURE)
    if service.busy():
        raise RuntimeError("Wait for the current operation to finish.")
    if service.layers and not view:
        raise RuntimeError("Keep or discard the current choices first.")


def _same_tab(view, tab) -> bool:
    """Whether the tab in front of a ``ui.inspect`` reply is ``tab``, (its place, its file), the tab a click was
    made in (canvas_bar.Workspace._editor). Two open pictures can share a name. None: the click knows no tab."""
    return tab is None or ((view.get("session") or {}).get("active"), tab_file(view)) == tuple(tab)


def _same_picture(client, expected: str, name: str, tab=None):
    """The document in front, if it is the one clicked on: the same key or, for a click queued behind
    OpenFill's own commands (whose steps move the key on), the same name in the same tab."""
    view = client.call("ui.inspect")
    doc = view.get("document") or {}
    if not doc:
        raise ValueError(NO_PICTURE)
    index = (view.get("session") or {}).get("active")
    if key_for(index, doc) != expected and (not name or doc.get("name") != name or not _same_tab(view, tab)):
        raise ValueError(MOVED)
    return index, doc


def front(service, name: str, tab=None) -> str:
    """The key of the document in front if it is still ``name`` in the tab ``tab`` and has a selection, else ""."""
    view = service.client.call("ui.inspect")
    doc = view.get("document") or {}
    if not name or doc.get("name") != name or not doc.get("hasSelection") or not _same_tab(view, tab):
        return ""
    return key_for((view.get("session") or {}).get("active"), doc)


def run_editor(service, action: str, document_key: str, *, name: str | None = None, wait: float = 0.0,
               tab=None) -> None:
    """Run from a worker. Reject stale clicks instead of queueing them behind a job.

    ``name`` and ``tab``: the click waited its turn behind OpenFill's own commands, so its key may be from
    before them; the same picture in front, by name and tab, is enough. ``wait``: how long to wait for
    another canvas operation."""
    if action not in _COMMANDS and action not in _BRUSHES:
        raise ValueError("Unknown canvas action.")
    lock = service._operation_lock
    if not (lock.acquire(timeout=wait) if wait > 0 else lock.acquire(blocking=False)):
        raise RuntimeError("OpenFill is using the canvas. Try again in a moment.")
    try:
        view = action in VIEW
        _check_ready(service, document_key, view=view)
        client = service.client
        _, document = (active(client, document_key) if name is None
                       else _same_picture(client, document_key, name, tab))
        if action in _BRUSHES:
            if action == "subtract" and not document.get("hasSelection"):
                raise ValueError("Make a selection before subtracting from it.")
            # Never fall back to the ordinary Brush or Eraser, which change artwork.
            client.run("tools.select.selectionBrush")
            client.call("ui.set", selectionBrush={"mode": action})
        elif view and service.layers and callable(getattr(service, "quiet_view", None)):
            # While results wait: Keep and + More must not take the view change for a change in the picture.
            service.quiet_view(_COMMANDS[action])
        else:
            client.run(_COMMANDS[action])
        if action == "edges" and callable(getattr(getattr(service, "uncover", None), "user_toggled", None)):
            service.uncover.user_toggled()  # the artist's own outline from now on
    finally:
        service._operation_lock.release()


def grow_selection(service, document_key: str, pixels: int) -> None:
    """Use the existing undoable Grow job. Service.start locks and checks the live key."""
    if not valid_grow_pixels(pixels):
        raise ValueError(f"Enter a whole number from 1 to {MAX_GROW_PIXELS} pixels.")
    _check_ready(service, document_key)
    service.start("select", {"action": "grow", "key": document_key, "pixels": pixels})
