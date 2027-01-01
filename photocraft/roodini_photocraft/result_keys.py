# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Left and Right show the result before and the next one while results wait.

People expect it: with several versions of a picture on the screen the arrow keys mean "the other one". They went to
PhotoCraft instead, whose Move tool pushed the shown result aside by a pixel, and a thin line in the picture was all there was
to see of it. So on Windows the two keys are borrowed (tether.want, as F1 and Esc are) as long as the results card shows and the
pointer is on their picture or on Roodini. Anywhere else they keep their meaning: in another picture, in a dialog, and in
PhotoCraft's menus and text fields. PhotoCraft does not tell of an open menu or a field that has the cursor, so the last press
does (win_shortcut.Hand): after one on its menus or panels the keys are its own until the next one on the picture or on Roodini.

Up and Down push the photo as well, and all four do it while the job still runs and its marking is there: a piece of the photo was
moved by a pixel, and in the end the card asked whether to add the results to a picture that had changed. So with the Move tool in
the hand all four are borrowed under the same conditions, from the beginning of a job in the picture in front until its results are
kept or gone. Where they mean nothing they do nothing.

Enter keeps the result that is shown, wherever Left and Right show another one: it has started the removal, and people press it
on the bright button. ``keeps`` is stricter than they are, as a wrong arrow is put right with the other one. It is no Enter
that has started the job and is still down (a key is borrowed only once it is up), none in the first moment in which nobody
can have seen the results yet, and none of somebody who was writing the next prompt as they came. canvas_keys takes the key,
which is that of Remove at other times.

On macOS and Linux no key can be borrowed: there they work once the results card has the keyboard."""

from __future__ import annotations

import time
import tkinter as tk
from typing import Any

from . import generate
from .canvas_card import FIELDS
from .win_shortcut import NEVER

KEYS = {"previous": -1, "next": 1}  # win_shortcut.KEYS
PUSH = (*KEYS, "up", "down")  # the keys with which PhotoCraft's Move tool pushes what is marked, or the layer
MOVE = "Move"
NEW = (generate.KIND, "txt2img")  # jobs that may make a new picture, and work on none that is open then
EVERY = 50  # ms between two looks at the pointer and the keys, only while results wait
SEEN = 1.0  # s that a result is there before Enter keeps it
SWITCHES = 2.0  # s that Enter waits at the most for the result that an arrow key has just asked for
DRAWS = ("Pen", "CurvaturePen", "PolygonLasso")  # PhotoCraft's tools that Enter ends a line of, which PhotoCraft does not tell of
TABS = 30  # points: the row of open pictures right above PhotoCraft's canvas. It has neither fields nor menus


class ResultKeys:
    def __init__(self, ws: Any) -> None:
        self.ws = ws
        self.on = False  # Left and Right show the results
        self.taken: frozenset[str] = frozenset()  # the keys that are borrowed
        self._next: str | None = None  # the timer of the next look
        self._shows: Any = None  # the results' card that Enter was held against last, and since when it shows what it shows
        self._since = NEVER
        self._wrote: Any = None  # the last press of the mouse then, for somebody who was writing as it came; (): nobody was
        self._until = NEVER  # Enter was pressed: until then it waits for the result that is on its way

    def follow(self) -> None:
        """At the end of every ``Workspace.sync``: begin to look once a job runs or results wait."""
        if self._next is None and self.ws.bar.tether.available is True and (self._card() is not None or self._works()):
            self._look()

    def _works(self) -> bool:
        """Whether a job of Roodini's works on the picture in front, or its results wait there. A job names its picture once it
        has read it; one that makes a new picture never does, and meanwhile they work on in whichever they like."""
        ws = self.ws
        if not ws.active or ws.bar.gui_hidden:
            return False
        state = ws.bar.service.state.snapshot()
        view = ws._job_view(state)
        if view is None or (view != "results" and state.get("kind") in NEW and not state.get("document")):
            return False
        made_for, doc = state.get("document"), ws.bar.watcher.snapshot().get("document") or {}
        return bool(doc) and (not made_for or made_for == doc.get("name"))

    def _card(self) -> Any | None:
        """The results' card while it is in sight."""
        card = self.ws.main
        there = card is not None and card.name == "results" and not card.closed and card.point is not None
        return card if there and self.ws.active and not self.ws.bar.gui_hidden else None

    def _look(self) -> None:
        self._next = None
        card, tether = self._card(), self.ws.bar.tether
        works = self._works()
        mine = (card is not None or works) and self._mine()
        self.on = on = card is not None and mine
        # The arrows do nothing with most tools. With Move they push the photo, results or not.
        pushes = mine and works and self.ws.bar.watcher.snapshot().get("tool") == MOVE
        taken = frozenset((*(KEYS if on else ()), *(PUSH if pushes else ())))
        for name in PUSH:
            if (name in taken) != (name in self.taken):
                tether.want(name, name in taken)
        self.taken = taken
        self._follow(card)
        for name in taken:
            if tether.pressed(name) is True and on and name in KEYS:
                self._wrote = ()
                card.results.step(KEYS[name])
        if card is not None or works:
            self._next = self.ws.bar.root.after(EVERY, self._look)

    def _follow(self, card: Any) -> None:
        """Since when the card shows its result, and an Enter that waits for the one on its way."""
        now = time.monotonic()
        if card is None or card is not self._shows or card.rests is None or card.rests() is True:
            if card is not self._shows:
                self._until = NEVER
                self._wrote = self._press() if now - self.ws.keys.wrote < SEEN else ()
            self._shows, self._since = card, now
        elif now < self._until and card.results.ready():
            self._until = NEVER
            card.results.act("selected")

    def _press(self) -> Any:
        return getattr(self.ws.bar.tether.hand(), "press", None)

    def keeps(self) -> bool:
        """Whether Enter is Roodini's now, to keep the result that is shown. Not while a control of Roodini's has the keyboard,
        which it presses then, nor where it may end something of PhotoCraft's."""
        ws, card = self.ws, self._card()
        if not self.on or card is None:
            return False
        pc, tool = ws.bar.watcher.snapshot(), ws.bar.watcher.snapshot().get("tool") or ""
        if ws.keys.opened(pc) or tool in DRAWS or "Type" in tool or ws.bar.service.state.snapshot().get("reviewWhere"):
            return False
        hand = ws.bar.tether.hand()
        if getattr(hand, "pen", NEVER) > (getattr(hand, "press", None) or (NEVER,))[0]:
            return False  # nobody can tell where a pen was
        try:
            has = ws.bar.root.focus_get()
        except KeyError:  # a list that is open
            return False
        return has is None or has.winfo_class() == "Toplevel"

    def keep(self) -> None:
        """Enter was pressed."""
        now = time.monotonic()
        self._follow(self._card())
        if now - self._since < SEEN or (self._wrote != () and self._wrote is self._press()):
            return
        self._until = now + SWITCHES
        self._follow(self._card())

    def _mine(self) -> bool:
        """Whether the arrows are meant for the results now."""
        ws, root = self.ws, self.ws.bar.root
        if ws.bar.tether.front() not in ("photocraft", "roodini") or ws.keys.walking:
            return False  # without a mouse the arrows move the frame (canvas_keys)
        if ws._menu is not None:
            return False  # a press on one of its rows may lie over the picture
        pc = ws.bar.watcher.snapshot()
        area = ws._canvas_area(pc)[0]
        try:
            field = root.focus_get()
            if field is not None and field.winfo_class() in FIELDS:
                return False
            if pc.get("unfinished") or self._elsewhere(pc, area):  # they nudge what is transformed or cropped
                return False
            x, y = root.winfo_pointerxy()
            if root.winfo_containing(x, y) is not None:
                return True
        except (KeyError, tk.TclError):  # a window Tk itself made, such as a list that is open
            return False
        if area is None or pc.get("menuOpen") or (pc.get("chrome") or {}).get("dialog"):
            return False
        if ws.bar.service.state.snapshot().get("reviewWhere"):
            return False  # another picture is in front: there they nudge what the person works on
        return area[0] <= x < area[2] and area[1] <= y < area[3]

    def _elsewhere(self, pc: dict, area: Any) -> bool:
        """Whether PhotoCraft's menus or panels had the last press, and so perhaps have the keyboard. ``area``: its canvas on
        the screen."""
        hand = self.ws.bar.tether.hand()
        if hand is None:
            return False
        when, whose, (x, y) = hand.press or (NEVER, "roodini", (0, 0))
        if hand.on_bar > when:
            return True
        if whose != "photocraft" or area is None:
            return False
        canvas = (pc.get("chrome") or {}).get("canvas")
        tabs = TABS * (area[2] - area[0]) / (canvas[2] - canvas[0]) if canvas and canvas[2] > canvas[0] else TABS
        return not (area[0] <= x < area[2] and area[1] - tabs <= y < area[3])


def bind(card: Any) -> None:
    """The same keys while the results' card itself has the keyboard, on every system (Card._arrow_key asks first).
    ``card.results`` answers them."""
    card.turns = lambda event: _pressed(card, event)


def _pressed(card: Any, event: Any) -> bool:
    """Whether this arrow has shown another result. In the note it moves the cursor, and for somebody who walks through
    the controls without a mouse it goes on to the next one."""
    by = {"Left": -1, "Right": 1}.get(event.keysym)
    if by is None or event.widget.winfo_class() in FIELDS or card.ws.keys.walking:
        return False
    card.results.step(by)
    return True
