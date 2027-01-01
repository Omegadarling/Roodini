# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Which side of an outline is selected: a thing, or the picture around one. What Select offers next depends on it
(whats_next), and a wrong guess takes the thing away instead of its background.

A pick knows what it has selected. That is remembered for the state of PhotoCraft's History the pick has left
(``remember``), so it still holds after an Undo, a pick that found nothing, a click on another layer, or PhotoCraft's own
Inverse (``side_of``). Of a selection made another way ``shape_of`` tells only what its shape leaves no doubt about; for
the rest the menu has words that are right both ways."""

from __future__ import annotations

from .bridge import history_steps
from .selection_advice import ALL, area_label, document_key

KEPT = 60  # states of all pictures together; PhotoCraft's History keeps 50 of each unless the artist changed that
TURNS = frozenset({"Inverse", "Select Inverse"})
# Steps after which a thing is still a thing, and a background a background.
SAME = frozenset({"Selection Brush", "Expand Selection", "Contract Selection", "Smooth Selection", "Feather Selection",
                  "Smooth", "Feather", "Save Selection"})  # the short ones since PhotoCraft 0.25
IT = "it"  # the thing a background lies around, where nobody has named it
# Steps of a patch drawn by hand.
PATCHES = frozenset({"Rectangular Marquee", "Elliptical Marquee", "Lasso", "Polygonal Lasso", "Selection Brush"})


def remember(bridge, index, doc, around) -> None:
    """What is selected in ``doc``, as PhotoCraft describes it right after a pick, is the picture around ``around``, or a
    thing where that is "". None, for nobody knows, is not kept."""
    if around is None or not isinstance(doc, dict) or not doc.get("hasSelection"):
        return
    kept = getattr(bridge, "sides", None)
    kept = kept if isinstance(kept, tuple) else ()
    bounds = tuple(doc.get("selectionBounds") or ())
    entry = (_key(index, doc), _picture(index, doc), _steps(doc.get("history")), bounds, around)
    # A new one each time: the bars read it while a pick is in its own thread.
    bridge.sides = (*[one for one in kept if one[1:4] != entry[1:4]][1 - KEPT:], entry)


def side_of(bridge, index, doc) -> str | None:
    """What the selection of ``doc`` lies around, "" where it is a thing, None where no pick tells."""
    kept = getattr(bridge, "sides", None)
    if not isinstance(kept, tuple) or not isinstance(doc, dict) or not doc.get("hasSelection"):
        return None
    key, picture = _key(index, doc), _picture(index, doc)
    now, bounds = _steps(doc.get("history")), tuple(doc.get("selectionBounds") or ())
    best = None
    for one in reversed(kept):
        if one[0] == key:
            return one[4]
        if one[1] != picture or not one[2] or not now:
            continue
        steps = history_steps(list(one[2]), list(now))
        if steps is not None and (steps or one[3] == bounds) and (best is None or len(steps) < len(best[0])):
            best = steps, one
    return None if best is None else _after(*best, bounds)


def _after(steps, entry, bounds) -> str | None:
    """What it is after ``steps``, all of them known, beginning with what ``entry`` says."""
    from .selection import MASK_ONLY_EDITS  # it remembers here what its picks select

    around, turned = entry[4], False
    for step in steps:
        if step in TURNS:
            around, turned = ("" if around else IT), True
        elif step not in SAME and (step in MASK_ONLY_EDITS or turned or bounds != entry[3]):
            return None  # another selection, or a step that may have made one
    return around


def after(operation, before, found) -> str | None:
    """What is selected once ``found`` has gone into ``before`` (each as in ``side_of``) with this ``operation``."""
    if operation == "new":
        return found
    if operation == "add":
        return found or before  # the background, with the skateboard
    if operation == "subtract":
        return before
    if found and before:
        return before
    return "" if "" in (found, before) else None


def turned(before, old, new, size) -> str | None:
    """What it is once the selection has been turned around: from what it was before (``side_of``), else by its bounds,
    ``old`` and ``new``. The picture around something reaches more of the picture's edges than the thing does."""
    if before is not None:
        return "" if before else IT
    was, now = _edges(old, size), _edges(new, size)
    return None if was == now or not old or not new else IT if now > was else ""


def shape_of(bridge, pc) -> bool | None:
    """Whether the selection of the snapshot ``pc`` is the picture around something, by its shape alone: None where that
    leaves it open. A thing seldom reaches more than two edges of the picture. What reaches all four and covers half of
    it lies around something; a wall, a sky and the background of a portrait reach three, and so does a large thing."""
    doc, bounds = pc.get("document") or {}, pc.get("selection")
    if not bounds:
        return False
    reached = _edges(bounds, (doc.get("width"), doc.get("height")))
    if reached < 3:
        return False
    share = area_label(bridge, pc)
    if reached == 4 and share not in ("", ALL) and (share[0] == ">" or (share[0] != "<" and float(share.rstrip("%")) >= 50)):
        return True
    return None


def around(bridge, pc) -> str | None:
    """What the selection of the snapshot ``pc`` lies around, as the pick says that made it: ``side_of``."""
    doc = pc.get("document") or {}
    return side_of(bridge, doc.get("index"), {
        **doc, "revision": pc.get("revision"), "history": pc.get("history"), "hasSelection": bool(pc.get("selection")),
        "selectionBounds": pc.get("selection"), "key": pc.get("documentKey")})


def background(bridge, pc) -> bool | None:
    """Whether the selection of the snapshot ``pc`` is the picture around something, as the pick that made it says, else
    by its shape. None: nobody knows."""
    found = around(bridge, pc)
    return shape_of(bridge, pc) if found is None else bool(found)


def patch(pc) -> bool:
    """Whether what is selected is a patch drawn by hand, with a tool of PhotoCraft or with Paint, not the outline of a
    thing: that is where people put something new."""
    from .selection import MASK_ONLY_EDITS

    if not pc.get("selection"):
        return False
    steps = [step for step in _steps(pc.get("history")) if step in MASK_ONLY_EDITS and step != "Save Selection"]
    while steps[-1:] == ["Selection Brush"] and steps[-2:-1] and steps[-2] != "Deselect":
        steps.pop()  # what it was painted on decides
    return bool(steps) and steps[-1] in PATCHES


def _steps(history) -> tuple[str, ...]:
    return tuple(map(str, history)) if isinstance(history, (list, tuple)) else ()


def _picture(index, doc):
    return index, doc.get("name"), doc.get("width"), doc.get("height")


def _key(index, doc) -> str:
    """The document key: that of a snapshot as it is, else from what PhotoCraft says."""
    return doc.get("key") or document_key(index, doc.get("name"), doc.get("revision"), doc.get("width"), doc.get("height"),
                                          doc.get("selectionBounds") if doc.get("hasSelection") else None,
                                          doc.get("activeLayer"))


def _edges(bounds, size) -> int:
    """How many of the picture's edges ``bounds`` (left, top, width, height) reach."""
    if not bounds or not all(size):
        return 0
    left, top, width, height = bounds
    return (left <= 0) + (top <= 0) + (left + width >= size[0]) + (top + height >= size[1])
