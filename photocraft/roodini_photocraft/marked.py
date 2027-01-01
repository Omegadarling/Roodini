# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What Roodini itself has selected, kept as pictures: for the pink that shows it while Select is the tool (canvas_live),
and for the button Both, which brings back what a later pick has taken the place of (canvas_select_bar).

Nothing here asks PhotoCraft anything. Every pick knows the mask it leaves (selection.Selection.remember_import); it is
kept for the state of the picture it belongs to, so that it is found again after an Undo, a Redo or a click on a layer. A
selection made another way, or changed since by PhotoCraft's own tools, is not known here: its outline shows it alone."""

from __future__ import annotations

from typing import NamedTuple

from PIL import Image, ImageChops

from . import sides
from .selection_advice import _same_selection, document_key, selected_by
from .selection_cache import Cut

KEPT = 10  # selections of all pictures together, the newest last
PAYLOAD = 80_000_000  # and so many pixels of them at the most: a cut-out has those in its box alone
APART = 0.2  # of the smaller of two things: with more in common the later one is that thing again, or a part of it
ALL = 0.97  # of the picture: two that cover so much of it together are a thing and what lies around it


class Known(NamedTuple):
    """One selection."""

    key: str  # the document key right after the pick
    same: tuple  # what stays the same as long as the selection does (selection_advice)
    cut: Cut
    before: Cut | None = None  # what was selected before it, where the pick has let all of that go


def note(bridge, index, before: dict, after: dict, mask) -> None:
    """A pick has made ``mask`` the selection of the tab ``index``, which PhotoCraft described as ``before`` and now as
    ``after``. None: nobody knows what it looks like now. On the pick's own thread."""
    if not after.get("hasSelection"):
        return
    names, was = _names(index, after), _find(bridge, *_names(index, before))
    # One that was undone can have had the same bounds after the same steps: it would be taken for this one.
    kept = [one for one in _all(bridge) if one.same != names[1]]
    if mask is None:
        bridge.marked = tuple(kept)
        return
    cut = Cut(mask)
    two = was is not None and was.cut.size == cut.size and not sides.side_of(bridge, index, before) and _apart(was.cut, cut)
    kept = [*kept, Known(*names, cut, was.cut if two else None)][-KEPT:]
    while len(kept) > 1 and sum(one.cut.pixels.width * one.cut.pixels.height for one in kept) > PAYLOAD:
        del kept[0]
    # A new one each time: the bars read it on Tk's thread meanwhile.
    bridge.marked = tuple(kept)


def now(bridge, pc) -> Cut | None:
    """What is selected in the watcher's snapshot ``pc``, None where that is not known."""
    found = _here(bridge, pc)
    return found.cut if found is not None else None


def known(bridge, pc) -> Known | None:
    """The same with which selection it is (``same``), which holds as long as that one does, also in a picture that was changed."""
    return _here(bridge, pc)


def of(bridge, index, doc) -> Image.Image | None:
    """The mask of what is selected in ``doc``, as PhotoCraft describes the tab ``index``, None where that is not known. Good to
    show, not to select with: it is found by its bounds and the steps that made it."""
    found = _find(bridge, *_names(index, doc)) if doc.get("hasSelection") else None
    return found.cut.image() if found is not None else None


def let_go(bridge, pc) -> Cut | None:
    """What was selected before the pick that made the selection of ``pc``, where that pick took its place and lies
    somewhere else."""
    found = _here(bridge, pc)
    return found.before if found is not None else None


def _here(bridge, pc) -> Known | None:
    doc = pc.get("document") or {}
    if not pc.get("selection") or not _all(bridge):
        return None
    return _find(bridge, pc.get("documentKey") or "",
                 _same_selection(doc.get("index"), doc, pc["selection"], pc.get("selectedBy")))


def _all(bridge) -> tuple[Known, ...]:
    kept = getattr(bridge, "marked", None)
    return kept if isinstance(kept, tuple) else ()


def _find(bridge, key, same) -> Known | None:
    kept = _all(bridge)
    return next((one for one in reversed(kept) if key and one.key == key),
                next((one for one in reversed(kept) if one.same == same), None))


def _names(index, doc) -> tuple[str, tuple]:
    """How the selection of ``doc``, as PhotoCraft describes it, is found again: exactly, and after a step that left it as it was."""
    bounds = doc.get("selectionBounds") if doc.get("hasSelection") else None
    key = document_key(index, doc.get("name"), doc.get("revision"), doc.get("width"), doc.get("height"), bounds, doc.get("activeLayer"))
    return key, _same_selection(index, doc, bounds, selected_by(doc.get("history")))


def _apart(one: Cut, other: Cut) -> bool:
    """Whether two selections of one picture are two things, and not one thing and a part of it."""
    if _solid(one) + _solid(other) >= ALL * one.width * one.height:
        return False  # a thing and the picture around it: together they are all of the photo
    left, top = max(one.box[0], other.box[0]), max(one.box[1], other.box[1])
    right, bottom = min(one.box[2], other.box[2]), min(one.box[3], other.box[3])
    if right <= left or bottom <= top:
        return True
    both = ImageChops.darker(*(cut.crop((left, top, right, bottom)) for cut in (one, other)))
    return _solid(both) < APART * min(_solid(one), _solid(other))


def _solid(mask: Image.Image | Cut) -> int:
    return sum(mask.histogram()[128:])
