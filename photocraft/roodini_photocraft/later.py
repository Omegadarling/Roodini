# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""A press that comes while Roodini reads the picture is not refused: it waits, and is carried out as soon as that is over.

Roodini looks at the picture now and then by itself: for Automatic, for the light of Select, for how much is selected. Nobody can see
when, and whoever pressed Remove it in such a moment read "Try again in a moment" and had to press once more.

Two ways, by where the press is carried out:

- ``Later`` (``Workspace.later``), for what begins on Tk's thread: ``Service.start`` raises ``Reading``, and whoever has called it says
  with ``wait`` what is to be done again.
- ``take``, for what runs on a thread of its own and can stand still there.

Neither for longer than SECONDS, and neither for somebody who has gone on to something else meanwhile."""

from __future__ import annotations

import time
from typing import Any, NamedTuple

from . import outcome
from .selection_advice import picture_key

SECONDS = 10.0
SOON = 0.8  # s after which a line says that the press was heard
SAME = 0.25  # s: Windows is asked now and then, so it can tell of the very press that waits a moment after Tk has
LOOK = 0.6  # s that a look at PhotoCraft may take which shows the picture as it is after the reading
STEP = 0.05
# True also while a computer is being checked, which holds the same lock.
WAITS = "Roodini finishes something first. Then it begins by itself."
TOO_LONG = "Roodini is still busy. Press it again in a moment."
CHANGED = "Selection changed. Check the current selection."


class Reading(RuntimeError):
    """The picture is being read. Its words are for whoever does not wait."""


class GoneOn(RuntimeError):
    """Whoever pressed has gone on in PhotoCraft before their press could be carried out: it does nothing any more, and nothing is said."""


def last_press(tether: Any) -> tuple | None:
    """The last press of a mouse button: (when, "photocraft" or "roodini", where). None where nobody looks (not on Windows)."""
    hand = getattr(tether, "hand", None)
    press = getattr(hand() if callable(hand) else None, "press", None)
    return press if isinstance(press, tuple) else None


def in_photocraft(tether: Any, canvas: Any = None) -> Any:
    """A function that says whether somebody has pressed something in PhotoCraft since now. For any thread. ``canvas``: (left, top,
    right, bottom) on the screen where a press counts for nothing: who has chosen a brush there begins to paint, and still wants it."""
    began = time.monotonic()

    def gone_on() -> bool:
        press = last_press(tether)
        if press is None or press[1] != "photocraft" or press[0] <= began + SAME:
            return False
        return canvas is None or not (canvas[0] <= press[2][0] < canvas[2] and canvas[1] <= press[2][1] < canvas[3])

    return gone_on


def take(lock: Any, seconds: float | None = None, gone_on: Any = None) -> bool:
    """Take ``lock`` once the picture has been read, never on Tk's thread. False when that takes longer than ``seconds``. ``gone_on``
    ends it with GoneOn."""
    end = time.monotonic() + (SECONDS if seconds is None else seconds)
    while not lock.acquire(timeout=max(0.0, min(STEP, end - time.monotonic()))):
        if gone_on is not None and gone_on():
            raise GoneOn("the hand has gone on")
        if time.monotonic() >= end:
            return False
    return True


def _marked(pc: dict) -> tuple | None:
    return tuple(pc["selection"]) if pc.get("selection") else None


class Press(NamedTuple):
    """What waits, and how everything was as it was pressed."""

    again: Any  # what to do
    dropped: Any  # what to do when nothing comes of it, or None
    queued: bool  # it stands in a row with others: a press on Roodini is one more of them, and nothing else
    picture: Any
    selection: Any
    mode: str
    hand: tuple | None  # the last press of the mouse then
    began: float


class Later:
    """``Workspace.later``, on Tk's thread. One press waits at the most: the last one."""

    def __init__(self, ws: Any) -> None:
        self.ws = ws
        self._press: Press | None = None
        self._trying: Press | None = None  # the one that is carried out now: it may be refused once more
        self._free: float | None = None  # since when nothing is read any more
        self._said: Any = None  # the notice that says so
        self._listens = False
        self._mouse = float("-inf")  # the last press on Roodini, elsewhere than on Windows

    @property
    def waits(self) -> bool:
        return self._press is not None

    def wait(self, again: Any, dropped: Any = None, *, queued: bool = False) -> None:
        """``again`` was refused with Reading: once more when that is over."""
        before, tether = self._trying, self.ws.bar.tether
        if before is None:
            self.drop()
            self._said = None
            if tether.available is not True and not self._listens:
                self._listens = True
                self.ws.bar.root.bind_all("<ButtonPress>", self._pressed, add="+")
        pc = self.ws.bar.watcher.snapshot()
        now = Press(again, dropped, queued, picture_key(pc), _marked(pc), self.ws.mode, last_press(tether), time.monotonic())
        self._press = now if before is None else before._replace(again=again, dropped=dropped)
        self._free = None

    def _pressed(self, _event: Any) -> None:
        self._mouse = time.monotonic()

    def drop(self) -> bool:
        """Nothing comes of it any more, and the line that promised it goes. Whether something waited."""
        press, self._press = self._press, None
        if press is not None:
            if press.dropped is not None:
                press.dropped()
            self._unsay()
        return press is not None

    def _unsay(self) -> None:
        said, self._said = self._said, None
        if said and self.ws.toast is said:
            self.ws.notice("")

    def step(self) -> None:
        """With every turn of the Bar's queue."""
        press, ws, now = self._press, self.ws, time.monotonic()
        if press is None:
            return
        if self._gone_on(press):
            self.drop()
            return
        lock, watcher = ws.bar.service._operation_lock, ws.bar.watcher
        if now - press.began >= SECONDS:
            self.drop()
            ws.notice(TOO_LONG)
            return
        if lock.locked():
            self._free = None
        elif self._free is None:
            self._free = now
            watcher.look_soon()
        elif watcher.looks_since(self._free) or now - self._free >= LOOK:
            self._go(press)
            return
        if self._said is None and now - press.began >= SOON:
            ws.notice(WAITS, tone="ok")
            self._said = ws.toast or False

    def _gone_on(self, press: Press) -> bool:
        ws, bar = self.ws, self.ws.bar
        if not ws.active or bar.gui_hidden or ws.mode != press.mode:
            return True
        pc, hand = bar.watcher.snapshot(), last_press(bar.tether)
        if pc.get("document") and picture_key(pc) != press.picture:
            return True
        if hand is not None and hand is not press.hand and hand[0] > press.began + SAME:
            return not press.queued or hand[1] == "photocraft"
        return not press.queued and self._mouse > press.began + SAME

    def _go(self, press: Press) -> None:
        ws = self.ws
        self._press = None
        if press.selection is not None and _marked(ws.bar.watcher.snapshot()) != press.selection:
            if press.dropped is not None:
                press.dropped()
            ws.notice(CHANGED)
            return
        self._unsay()
        ws.sync()  # what is compared with the picture is as it is now
        ws.keys.began()
        self._trying = press
        try:
            press.again()
        except (ValueError, RuntimeError, OSError) as err:
            ws.notice(outcome.refusal(err))
        finally:
            self._trying = None
