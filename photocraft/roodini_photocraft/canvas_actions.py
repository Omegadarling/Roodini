# SPDX-License-Identifier: Apache-2.0
"""Document-checked PhotoCraft commands for the floating canvas controls."""

from __future__ import annotations

from . import later, photocraft_itself
from .control import TOO_OLD, ControlError, unknown
from .right_tab import run_if
from .selection import MAX_GROW_PIXELS, active, key_for, valid_grow_pixels
from .selection_advice import remember_all, tab_file
from .tips import NO_PICTURE

MOVED = "Another picture is in front now. Check it and click again."
_COMMANDS = {
    "undo": "history.undo",
    "redo": "history.redo",
    "all": "select.all",
    "fit": "view.fitOnScreen",
    "actual": "view.actualPixels",
    "zoom_in": "view.zoomIn",
    "zoom_out": "view.zoomOut",
    "edges": "view.show.selectionEdges",
    "screen": "view.screenMode.cycle",
    "deselect": "select.deselect",
}
BRUSHES = ("add", "subtract")  # PhotoCraft's Selection Brush, lent for a while (lent_tool.LentTool)
# PhotoCraft's own workspace for hair and soft edges: a menu entry that opens a dialog, not a command of its engine.
SELECT_AND_MASK = "select_and_mask"
# And what PhotoCraft does itself, by the way there (photocraft_itself): its sliders for light and colour, and the like.
_MENU = {SELECT_AND_MASK: "select.selectAndMask", **{way.where: way.menu for way in photocraft_itself.WAYS if way.menu}}
NOT_OPENED = "PhotoCraft did not open Select and Mask. Open it from PhotoCraft's Select menu."
NOT_THERE = "PhotoCraft did not open it. You find it under {where}."
NO_LAYER = "No layer is chosen in PhotoCraft. Click the photo's layer in its Layers panel, then try again."
# Show it, on the line that says PhotoCraft draws no outline around selections: never off (uncover.Uncover.show).
OUTLINE = "outline"
# Commands that change only the view, never the picture: they work while results wait.
VIEW = frozenset({"fit", "actual", "zoom_in", "zoom_out", "edges", "screen"})


def _check_ready(service, document_key: str, *, view: bool = False) -> None:
    if not document_key:
        raise ValueError(NO_PICTURE)
    if service.busy():
        raise RuntimeError("Wait for the current operation to finish.")
    if service.layers and not view:
        raise RuntimeError("Keep or discard the results first.")


def _same_tab(view, tab) -> bool:
    """Whether the tab in front of a ``ui.inspect`` reply is ``tab``, (its place, its file), the tab a click was
    made in (canvas_bar.Workspace._editor). Two open pictures can share a name. None: the click knows no tab."""
    return tab is None or ((view.get("session") or {}).get("active"), tab_file(view)) == tuple(tab)


def _same_picture(client, expected: str, name: str, tab=None):
    """The document in front, if it is the one clicked on: the same key or, for a click queued behind
    Roodini's own commands (whose steps move the key on), the same name in the same tab."""
    view = client.call("ui.inspect")
    doc = view.get("document") or {}
    if not doc:
        raise ValueError(NO_PICTURE)
    index = (view.get("session") or {}).get("active")
    if key_for(index, doc) != expected and (not name or doc.get("name") != name or not _same_tab(view, tab)):
        raise ValueError(MOVED)
    return index, doc


def _still(view, index, doc) -> bool:
    """Whether the picture ``doc`` in the tab ``index``, which was in front a moment ago, still is."""
    return (view.get("session") or {}).get("active") == index and (view.get("document") or {}).get("name") == doc.get("name")


def front(service, name: str, tab=None) -> str:
    """The key of the document in front if it is still ``name`` in the tab ``tab`` and has a selection, else ""."""
    view = service.client.call("ui.inspect")
    doc = view.get("document") or {}
    if not name or doc.get("name") != name or not doc.get("hasSelection") or not _same_tab(view, tab):
        return ""
    return key_for((view.get("session") or {}).get("active"), doc)


def run_editor(service, action: str, document_key: str, *, name: str | None = None, wait: float = 0.0,
               tab=None, gone_on=None) -> None:
    """Run from a worker. Reject stale clicks instead of queueing them behind a job.

    ``name`` and ``tab``: the click waited its turn behind Roodini's own commands, so its key may be from
    before them; the same picture in front, by name and tab, is enough. ``wait``: how long to wait for
    another canvas operation, unless ``gone_on`` says that they do something else by now (later.GoneOn)."""
    if action not in _COMMANDS and action not in _MENU and action not in BRUSHES and action != OUTLINE:
        raise ValueError("Unknown canvas action.")
    if not later.take(service._operation_lock, wait, gone_on):
        raise RuntimeError("Roodini is using the canvas. Try again in a moment.")
    try:
        view = action in VIEW
        _check_ready(service, document_key, view=view)
        if action == OUTLINE:  # a setting of PhotoCraft's own, the same for every picture
            service.uncover.show()
            return
        client = service.client
        index, document = (active(client, document_key) if name is None
                           else _same_picture(client, document_key, name, tab))
        if action in BRUSHES:
            if action == "subtract" and not document.get("hasSelection"):
                raise ValueError("Make a selection before subtracting from it.")
            try:
                service.lent.take(action)  # the artist's own tool comes back afterwards (Workspace._follow_brush)
            except ControlError as err:
                if client.call("ui.inspect").get("tool"):
                    if unknown(err):
                        raise ValueError(TOO_OLD) from err
                    raise
                # An older PhotoCraft, which does not say what its tool is: the brush for good, as before 0.53.
                # Never the ordinary Brush or Eraser, which change artwork.
                client.run("tools.select.selectionBrush")
                client.call("ui.set", selectionBrush={"mode": action})
        elif action in _MENU:
            _open(client, action)
        elif view and service.layers and callable(getattr(service, "quiet_view", None)):
            # While results wait: Keep and + More must not take the view change for a change in the picture.
            service.quiet_view(_COMMANDS[action])
        elif action in VIEW:
            client.run(_COMMANDS[action])
        elif ((action != "deselect" or document.get("hasSelection") is not False)  # with nothing selected PhotoCraft refuses, in orange
              and not run_if(client, lambda now: _still(now, index, document), _COMMANDS[action])[0]):
            raise ValueError(MOVED)
        if action == "all":
            now = client.call("ui.inspect")
            remember_all(getattr(service, "bridge", None), (now.get("session") or {}).get("active"),
                         now.get("document") or {})
        if action == "edges" and callable(getattr(getattr(service, "uncover", None), "user_toggled", None)):
            service.uncover.user_toggled()  # the artist's own outline from now on
    finally:
        service._operation_lock.release()


def _open(client, action: str) -> None:
    """A menu entry of PhotoCraft's. A click on the photo with its Move tool can leave no layer chosen, and then its sliders are grey: in a
    photo of one layer that one is meant."""
    try:
        client.call("ui.menu.invoke", id=_MENU[action])
        return
    except ControlError as err:
        view, why = client.call("ui.inspect"), err
    if view.get("dialogs"):
        return  # a first press has opened it already
    doc = view.get("document") or {}
    layers = doc.get("layers") or []
    if layers and doc.get("activeLayer", 0) is None:
        if len(layers) > 1 or layers[0].get("children"):
            raise ValueError(NO_LAYER) from why
        client.run("layer.select", layer=layers[0]["id"])  # no step in the History
        try:
            client.call("ui.menu.invoke", id=_MENU[action])
            return
        except ControlError as err:
            why = err
    raise ValueError(NOT_OPENED if action == SELECT_AND_MASK else NOT_THERE.format(where=action)) from why


def grow_selection(service, document_key: str, pixels: int) -> None:
    """Use the existing undoable Grow job. Service.start locks and checks the live key."""
    if not valid_grow_pixels(pixels):
        raise ValueError(f"Enter a whole number from 1 to {MAX_GROW_PIXELS} pixels.")
    _check_ready(service, document_key)
    service.start("select", {"action": "grow", "key": document_key, "pixels": pixels})
