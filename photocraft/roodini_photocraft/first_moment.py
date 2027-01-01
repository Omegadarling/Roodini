# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The first moment of a photo that has just come to the front: opened, or back from behind PhotoCraft's start page or a dialog.
Many people double-click everything. The start page opens a photo with the first click, and the second one falls on
that photo: with the brush in the hand there is a dotted ring beside somebody's head, and Remove it is lit, though they only wanted
to look at it. Such a dot is no wish, and it is taken back. After a change between two open tabs it is one: no second click of
anything falls on the photo then, and whoever goes through a row of photos takes a spot out of each.

Nothing is asked of PhotoCraft here: the looks that are made anyway tell when the photo has come, and the way of the pointer
(win_shortcut.Hand.ways) when and where the press was. Where nobody knows that (macOS, Linux) only a photo that was just opened
counts, one with nothing in its History but the dot."""

from __future__ import annotations

from .canvas_pick import photocraft_on_screen, to_picture
from .next_step import STROKE, dot
from .selection_advice import picture_key

MOMENT = 1.0  # seconds after the first look at the photo in which a press was still meant for what was there before
LOOKS = 0.5  # and so long a press can be over before a look shows what it has done
NEAR = 0.03  # of the photo's width or height: so far from the press the dot may lie
CLICK = 6  # screen pixels: a press that goes no farther is a click


def look(ws) -> None:
    """With every ``Workspace.sync``."""
    pc = ws.bar.watcher.snapshot()
    here, known = _key(pc), _known(ws, pc)
    if here != getattr(ws, "_moment_of", None):
        looks = ws.bar.watcher.looks_since(float("-inf"))
        if not isinstance(looks, list):
            return  # a test's stand-in
        since = next((i for i in range(len(looks), 0, -1) if _key(looks[i - 1][1]) != here), 0)
        if since == len(looks):
            return  # that look is being written down this moment
        # With no look from before nobody knows when it came: Roodini was hidden meanwhile, or has just been started.
        ws._moment_of, ws._moment = here, (looks[since - 1][0], looks[since][0]) if here and since else None
        if since and _key(looks[since - 1][1]) and here in _open(looks[since - 1][1]):
            ws._moment = None  # another open photo was in front of it, and nothing else
        ws._moment_was = known.get(here)  # its History as it was left, None where it has just been opened
    if here:
        known[here] = tuple(pc.get("history") or ())
    if getattr(ws, "_moment", None) is None:
        return
    if pc.get("waiting") or ws.bar.tether.down(1, 2) is True or ws.bar.service.busy() or ws.pending:  # Windows' codes of the mouse buttons
        return
    before, came = ws._moment  # the last look without it, and the first with it
    newest = ws.bar.watcher.looks_since(float("-inf"))[-1:]
    if newest and newest[0][0] > came + MOMENT + LOOKS:
        ws._moment = None  # what is painted from now on is meant
    if pc.get("selection") and _by_accident(ws, pc, before, came):
        ws._moment = None
        ws._editor("undo", pc.get("documentKey"))


def _key(pc) -> tuple:
    """The photo that is seen now, () for none. Over an open one there can be PhotoCraft's start page or a dialog: then it tells no canvas."""
    chrome = pc.get("chrome")
    covered = isinstance(chrome, dict) and "canvas" in chrome and chrome["canvas"] is None
    return _photo(pc["document"]) if pc.get("document") and not covered else ()


def _photo(doc) -> tuple:
    """Its file and name, without its size: after a Crop or an Expand it is the same one, and has not just come."""
    key = picture_key({"document": doc})
    return key[:2] if isinstance(key, tuple) else ()


def _open(pc) -> set:
    return {_photo(tab) for tab in pc.get("tabs") or ()}


def _known(ws, pc) -> dict:
    """The Histories of the open photos as they were seen last."""
    if not isinstance(getattr(ws, "_moment_known", None), dict):
        ws._moment_known = {}
    open_ones = _open(pc)
    for key in [key for key in ws._moment_known if key not in open_ones]:
        del ws._moment_known[key]  # closed: opened again it is another one
    return ws._moment_known


def _by_accident(ws, pc, before, came) -> bool:
    history, was = tuple(pc.get("history") or ()), ws._moment_was
    if was is not None and history != (*was, STROKE):
        return False  # it had that dot before, or something else was done
    opened = was is not None or (len(history) == 2 and history[-1] == STROKE)  # nothing but the dot was done in it since
    ways = getattr(ws.bar.tether.hand(), "ways", None)
    if not isinstance(ways, tuple):
        return opened and dot(pc) is not None
    way = ways[-1] if ways else None
    if way is None or not before - MOMENT <= way.began <= came + MOMENT:
        return False
    if was is not None:  # also beside what was marked there before
        return max(abs(a - b) for point in way.points for a, b in zip(way.points[0], point, strict=True)) <= CLICK
    return dot(pc) is not None and (opened or _there(ws, pc, way))  # one that was open before Roodini was may have had it all along


def _there(ws, pc, way) -> bool:
    """Whether that press has made the dot."""
    doc, window, at = pc["document"], photocraft_on_screen(ws.bar), dot(pc)
    place = to_picture(pc["view"], window, (doc["width"], doc["height"]), way.points[0]) if window is not None and pc.get("view") else None
    return place is not None and max(abs(a - b) for a, b in zip(place, at, strict=True)) <= NEAR
