# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What Select's bar speaks of can be seen: the photo makes room for it.

"It has more attached to it", with a button Add it, is a question about a place in the photo, and the bar that asked it lay on that
place; with large letters it covers half of the photo. The same with a search for words: nobody has pointed at the thing, so nobody
knows that it was found under the bar. Then the photo moves once, as little as it takes (make_room.Room.show_place). After a click it
moves for an offer alone: the thing itself was seen, or nobody could have clicked on it.

Somebody who has zoomed in to work there has not asked for the offer. Their photo stays as large as it is, and once the offer is
answered, or Select is left, they are back where they were. Where the place cannot come into sight at that size, it is tried again at
the next one: an offer counts as shown when it was seen. Not after they have only moved the photo, or it would jump back.

``Places`` lives on Tk's thread and asks PhotoCraft nothing by itself."""

from __future__ import annotations

import time
from typing import Any

from PIL import Image

from . import canvas_layout
from .make_room import AGAIN, TRIES

HIDDEN = 0.25  # as much of a place may lie under the toolbar
SMALL = 64


def _small(pixels: Any) -> Any:
    """A mask as a picture of at most SMALL pixels a side: enough to tell how much of it is hidden."""
    size = tuple(max(1, min(SMALL, n)) for n in pixels.size)
    return pixels.resize(size, Image.BOX) if size != pixels.size else pixels


class Places:
    """``Workspace.places``."""

    def __init__(self, ws: Any) -> None:
        self.ws = ws
        self._over: Any = None  # the last place that needs nothing more: it is free
        self._stuck: tuple = ()  # (a place, the zoom, what lies over it) where nothing can be done
        self._offer: Any = None  # the offer for which the photo was moved
        self._box: tuple = (None, None)  # (the pick, the box of what it has found; the offer, its small picture): reckoned once
        self._last: Any = None  # the place that was tried last,
        self._tries, self._not_before = 0, 0.0  # how often PhotoCraft was at something else then, and when to try again

    def look(self, pc: dict, calm: bool) -> None:
        """At the end of every layout. ``calm``: no job runs, no results wait, and nothing is being asked."""
        ws = self.ws
        if not calm or ws.picks.busy:
            return
        self._answered(pc)
        if ws.mode != "select" or ws.main is None or time.monotonic() < self._not_before:
            return
        what, box, mask = self._spoken_of(pc)
        if what is None or what is self._over:
            return
        covers, zoom = self.covers(), (pc.get("view") or {}).get("zoom")
        if self._stuck and self._stuck[0] is what and self._stuck[1:] == (zoom, covers):
            return
        if what is not self._last:
            self._last, self._tries = what, 0
        self._stuck, self._over = (), what
        done = ws.room.show_place(pc, covers, box, HIDDEN, mask, self._failed, ws.picks.parts is not None)
        if not done:  # None: a mouse button is down, or a view is being set. The next look tries again
            self._over, self._stuck = None, () if done is None else (what, zoom, covers)
        elif ws.picks.parts is not None:
            self._offer = what

    def _failed(self) -> None:
        """PhotoCraft was at something else."""
        self._tries += 1
        if self._tries < TRIES:
            self._over, self._not_before = None, time.monotonic() + AGAIN

    def _answered(self, pc: dict) -> None:
        """The person has added what was offered, taken their pick back or left Select: whoever had zoomed in has their view again. Not
        whoever has gone on to the next thing in the one that shows the offer."""
        ws, picks = self.ws, self.ws.picks
        if self._offer is None or (ws.mode == "select" and picks.parts is not None and picks.parts.extra is self._offer):
            return
        told = picks.told
        by_a_button = told is not None and (told.kind == "undone" or (told.pick is not None and told.pick.action == "parts"))
        if ws.room.show_theirs(pc, ws.mode != "select" or by_a_button):
            self._offer = None

    def _spoken_of(self, pc: dict) -> tuple:
        """(the offer or the pick itself, its box in the picture's pixels, the thing in that box as a small picture), or three
        times None."""
        picks = self.ws.picks
        if picks.parts is not None:
            extra = picks.parts.extra  # and not ``parts``: that is another one as soon as it has a name
            if self._box[0] is not extra:
                self._box = extra, _small(extra.pixels)
            return extra, extra.box, self._box[1]
        told = picks.told
        made = told.outcome if told is not None and told.kind == "done" else None
        if made is None or made.empty or told.pick is None or told.pick.action != "describe" or made.key != pc.get("documentKey"):
            return None, None, None
        if self._box[0] is not told:
            self._box = told, self._found(made, pc)
        return (told, self._box[1], None) if self._box[1] is not None else (None, None, None)

    @staticmethod
    def _found(made: Any, pc: dict) -> tuple | None:
        """The box of what a search has found: of all that is selected where the rest of it went, else of that alone."""
        if made.around != "":  # everything around a thing: that is no place
            return None
        if made.operation == "replace" and pc.get("selection"):
            x, y, wide, high = pc["selection"][:4]
            return x, y, x + wide, y + high
        return made.matte.getbbox() if made.operation == "add" and made.matte is not None else None

    def covers(self) -> list:
        """Where the toolbar and the cards beside it lie on the screen."""
        ws = self.ws
        found = [canvas_layout._box(s.point, (s.width, s.height)) for s in ws.strips.values() if s.point is not None]
        cards = (ws.main, ws.side, ws.said, ws.guide)
        return found + [canvas_layout._box(c.point, c.size) for c in cards if c is not None and not c.closed and c.point is not None]
