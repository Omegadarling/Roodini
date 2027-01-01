# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The rules of Pick, without windows. While Pick is on, PhotoCraft has a tool of its own that does nothing (``IDLE``)
and gets every press, key and turn of the wheel itself. Roodini only watches: ``Turn`` tells which presses on the
picture are picks, ``Steady`` where the picture lay when they were made. Both are told what the artist's hand did
(``Act``) and what each look at PhotoCraft showed (``Seen``). Nothing here calls Tk, Windows or PhotoCraft."""

from __future__ import annotations

import re
from typing import NamedTuple

IDLE = "EditToolbar"  # the tool of PhotoCraft's "•••" button: it does nothing on the picture and has no letter
MENU_BAR = 26, 500  # points: PhotoCraft's menu bar, at the top of its window; further right it only moves the window
SCROLL_BAR = 16  # points: its scroll bars, inside the canvas it reports, at the right and at the bottom
TITLE = 12  # screen pixels: so near the last press a second one is on the same title of the menu bar
SETTLE = 0.5  # s: a look begun this long after a press beside the picture has seen what the press did
EASE = 0.3  # s: PhotoCraft reports at once where a zoom will end, and takes 0.22 s to get there
CREEP = 4  # points between two looks: let go in the middle of a push the picture glides on, at the end no faster
SAME_VIEW = ("document", "zoom", "center", "canvas", "window", "ppp", "rulers")
# PhotoCraft's tools whose names are not their words.
TOOL_WORDS = {"RectMarquee": "Rectangular Marquee", "EllipseMarquee": "Elliptical Marquee",
              "PolygonLasso": "Polygonal Lasso", "Type": "Horizontal Type", "SpotHealing": "Spot Healing Brush",
              "Healing": "Healing Brush", "ContentAwareMove": "Content-Aware Move", "EllipseShape": "Ellipse"}


class Act(NamedTuple):
    """One thing the artist did: a key while PhotoCraft had the keyboard, a mouse button wherever the pointer was."""

    kind: str  # "press" or "release" of a mouse button, "key" or "up" of a key
    what: str  # "left", "right", "middle"; "A" to "Z", "space", "ctrl", "enter", "esc"; "alt": tapped, nothing with it
    at: float  # time.monotonic()
    place: str = ""  # of a button, as ``place`` says; "" on any window but PhotoCraft's main one
    alt: bool = False
    ctrl: bool = False
    shift: bool = False


class Seen(NamedTuple):
    """What counts here of one look at PhotoCraft (menu.DocInfo)."""

    began: float  # time.monotonic() right before the look
    stamp: int  # everything a menu, a panel or the options bar can change, without zoom and place
    revision: int
    tool: str | None
    menu: bool  # something is open or unfinished that PhotoCraft itself reports
    view: tuple = ()  # zoom, place and rulers of the picture: left out of the stamp, changed by the View menu


def place(view, x, y):
    """Where a point of PhotoCraft's window (in its points) lies: on the "picture" (the canvas, also past the picture's
    own edge), on a "scroll" bar, on the "menu" bar or "beside" the picture; "" where a press only moves the window. The
    bar PhotoCraft lays over the canvas (``holes``) is beside it."""
    left, top, right, bottom = view["canvas"]
    if any(a <= x < c and b <= y < d for a, b, c, d in view.get("holes") or ()):
        return "beside"
    if left <= x < right and top <= y < bottom:
        return "scroll" if x >= right - SCROLL_BAR or y >= bottom - SCROLL_BAR else "picture"
    return "beside" if y >= MENU_BAR[0] else "menu" if x < MENU_BAR[1] else ""


def mode_for(shift, alt, chosen):
    """The mode of a press: the keys win over the button that is lit, as in PhotoCraft."""
    return "intersect" if shift and alt else "add" if shift else "subtract" if alt else chosen


def tool_words(tool):
    """PhotoCraft's tool as the artist reads it there: "Lasso tool", "Spot Healing Brush tool"."""
    return (TOOL_WORDS.get(tool) or re.sub(r"(?<=[a-z])(?=[A-Z])", " ", tool)) + " tool"


class Turn:
    """Which presses on the picture are picks. A press that is not one has done in PhotoCraft what it does there; one
    wrongly taken for a pick costs an Undo.

    ``why`` Pick went off: "tool" when the artist chose a tool in PhotoCraft, else "". Aside from that, Pick rests while
    something of PhotoCraft's may lie over the picture that a look does not show: after its menu bar or a panel's own
    menu was used ("menu"), until a look shows a change; after a press beside the picture ("beside") that changed
    nothing, until another one there changes something; and while something is transformed, or a crop is not applied yet
    ("transform"): of that PhotoCraft tells only when it is asked (``doubt``, ``rest``, ``over``).

    A menu closed without a choice and a click on the tab in front change nothing, so no look ever ends the first two.
    Then the artist's next click on the picture does (``_tried``): it can be a row of a submenu. If it changes nothing
    either, nothing lies there any more, and Pick goes on. That click was a pick then, where ``tries`` says so: whoever
    has made it did not know that anything had to be woken up."""

    def __init__(self):
        self.on, self.why = False, ""
        self._tool = None  # what PhotoCraft's tool must be now; None while Roodini is setting it
        self._seen = self._base = None  # the newest look; the newest one from before the press that counts
        self._held = set()  # keys that are down, buttons that are PhotoCraft's
        self._since = 0.0  # only a look begun later has seen everything the artist did
        self._clear = 0.0  # the newest act before which everything was known, and nothing in the way of a pick
        self._aside, self._first, self._last = "", 0.0, 0.0  # since when, and the last press or release there
        self._chosen = self._title = False  # a change may now come from the artist's choice there; it began in a title
        self._point = None  # where that title was pressed
        self._settled = False  # a late look showed no change: nothing says when this is over
        self._tried = False  # since then the artist has clicked on the picture: a late look tells what became of that
        self.tries, self._woke = None, False  # when such a click was made that may be a pick; whether it was, None until known
        self._titles = False  # PhotoCraft's menu bar has the keyboard (``titles``)
        self._other = None  # ``_since`` when a look first showed another tool than ``_tool``

    def begin(self):
        """The artist pressed Pick, or opened Select. ``expect`` follows when PhotoCraft has the tool."""
        self.__init__()
        self.on = True

    def expect(self, tool, now):
        """Roodini is about to set PhotoCraft's tool (None), or PhotoCraft has just taken ``tool`` from it."""
        self._tool, self._since = tool, max(self._since, now)

    def end(self, why=""):
        self.on, self.why = False, why
        self._back()

    @property
    def aside(self):
        return self.on and bool(self._aside)

    @property
    def free(self):
        """Whether the object under the pointer may light up."""
        return self.on and not self._aside and not self._held and self._shows(self._since) is True

    @property
    def idle(self):
        """Whether the hand is free: nothing is held, and nothing of PhotoCraft's may lie over the picture."""
        return self.on and not self._aside and not self._held and not (self._seen and self._seen.menu)

    @property
    def titles(self):
        """Whether PhotoCraft's menu bar has the keyboard with no menu open: Alt was tapped, as when the artist only
        looked what it would take away. The next letter opens a menu, and so does one after Esc has closed that menu; a
        click, Esc, another tap or a shortcut with Ctrl ends it. A menu opened by mouse or with Alt and its letter
        leaves the keyboard alone."""
        return self.on and self._titles and self._aside in ("", "beside")

    @property
    def unseen(self):
        """Whether a look is wanted: none has shown yet what the artist did last, or what a press beside the picture
        changed, or a second one has to say that they chose a tool."""
        if not self.on or self._held:
            return False
        return (self._seen is None or self._seen.began <= self._since or self._other is not None
                or ((self._aside == "beside" or self._tried) and not self._settled))

    @property
    def doubt(self):
        """When the hand did what may have begun a transform without a sign of it in the looks since; None: nothing."""
        silent = (self._chosen if self._aside == "menu" else self._settled if self._aside == "beside" else self._aside)
        return self._since if self.on and silent and not self._held else None

    def lit(self, now):
        """Whether Pick is drawn lit. The first half second aside does not count, so a click on a layer never blinks."""
        return self.on and not (self._aside and now - self._first > SETTLE)

    def act(self, act):
        """Something the artist did. True: a press that may be a pick; ``verdict`` tells."""
        if not self.on:
            return False
        if act.kind in ("press", "key") and self.free:
            self._clear = act.at
        if act.kind == "press":
            return self._press(act)
        if act.kind == "key":
            self._key(act)
        else:
            if act.what in self._held:
                self._held.discard(act.what)
                self._since = act.at
            if act.kind == "release" and self._aside:
                self._since = self._last = act.at
                if self._aside == "menu" and self._title and act.place != "menu":
                    self._chosen = True  # pulled from the menu's title to a row and let go there
        return False

    def _press(self, act):
        self._titles = False
        if act.place in ("menu", "beside"):
            pops = act.what == "right"  # a panel's own menu, which can hang over the picture too
            shut = self._shuts(act)
            if self._aside != "transform" and (act.place == "menu" or pops or self._aside != "menu"):
                self._go("menu" if pops else act.place, act.at)
                if pops:
                    self._base = None  # what the press itself changes, such as the layer, is no choice yet
            self._chosen = act.place == "beside" and not pops  # the title of a menu is no choice, one of its rows is
            self._title, self._point = act.place == "menu", getattr(act, "point", None)
            self._since = self._last = act.at
            self._settled = shut or self._settled  # nothing hangs there any more, and no look will say so
            return False
        if not act.place:
            return False
        if self._settled and act.what == "left" and act.place == "picture":
            self._tried, self._settled, self._base = True, False, self._seen
            self._chosen, self._since, self._last = self._aside == "menu", act.at, act.at
            if self._aside == "beside" or self._title:  # else it is a panel's own menu, or one that a letter has opened
                self.tries, self._woke = act.at, None
            return False
        if self._aside == "menu":
            self._chosen, self._since, self._last = True, act.at, act.at  # an open menu can hang over anything
            return False
        if self._aside and (self._settled or self._aside == "transform"):
            self._chosen = self._chosen and self._aside == "transform"  # what it changes, it changes for PhotoCraft
            return False
        if act.what == "left" and act.place == "picture" and not self._held and not (self._seen and self._seen.menu):
            return True
        self._held.add(act.what)
        return False

    def _shuts(self, act):
        """Whether this press is on the title of the menu that the last one has opened: that closes it."""
        here, there = getattr(act, "point", None), self._point
        if not (act.place == self._aside == "menu" and self._title and here and there) or self._chosen or self._settled:
            return False
        return max(abs(here[0] - there[0]), abs(here[1] - there[1])) <= TITLE

    def _key(self, act):
        if act.what == "alt":
            self._titles = not self._titles
            return
        letter, titles = len(act.what) == 1, self.titles and not act.ctrl
        self._since = act.at
        if (letter and act.alt and not act.ctrl and not act.shift) or (titles and (letter or act.what == "enter")):
            self._go("menu", act.at)
            self._chosen, self._titles = False, titles and not act.alt
        elif act.what == "T" and act.ctrl and not act.alt:
            self._go("transform", act.at)
        elif act.what == "esc" or (act.what == "enter" and self._aside == "transform"):
            self._titles = self._titles and self._aside == "menu"
            self._back()
        elif self._aside == "menu" and (letter or act.what == "enter"):
            self._chosen = True
        if letter or act.what in ("space", "ctrl"):
            self._held.add(act.what)
        if act.ctrl:
            self._titles = False

    def rest(self, why, at, tool=None):
        """Something is being transformed in PhotoCraft ("transform"), or a menu may be open that hangs over the picture
        ("menu"). ``tool``: PhotoCraft's meanwhile, where Roodini is about to set it."""
        self._go(why, at)
        self._chosen, self._tool = why == "menu", self._tool or tool
        if self._chosen:
            self._since, self._last = max(self._since, at), max(self._last, at)

    def over(self, at):
        """Nothing was being transformed in PhotoCraft at ``at``. False: the hand did something since, or in the same
        tick of the clock, so it has to be asked again."""
        if self._aside == "transform" and at > self._since:
            self._back()
        return self._aside != "transform"

    @property
    def transforming(self):
        return self.on and self._aside == "transform"

    def rebase(self):
        """Roodini changed the picture itself (a pick went in): that says nothing about the artist's choice."""
        self._base = None

    def look(self, seen):
        """A look at PhotoCraft came back."""
        self._seen = seen
        if not self.on or self._held or seen.began <= self._since:
            return
        if self._aside:
            self._judge(seen)
        if self._tool is None or seen.tool in (self._tool, IDLE):  # that one is lent once a transform is over
            self._other = None
        elif self._other == self._since:
            self.end("tool")
        else:  # PhotoCraft hears of a key up to a frame later than Windows tells: this can be a letter's, just let go
            self._other = self._since

    def _judge(self, seen):
        if self._base is None:
            self._base = seen
        elif self._aside == "transform":
            if seen.revision != self._base.revision:
                self._back()
        elif self._chosen and (seen.stamp != self._base.stamp or self._zoomed(seen)):
            self._titles = False
            self._back()
        elif seen.began >= self._last + SETTLE and (self._chosen or self._aside == "beside"):
            if self._tried and seen.stamp == self._base.stamp and not seen.menu:
                self._woke = True
                self._back()
            else:
                self._settled, self._tried, self._woke = True, False, False

    def _zoomed(self, seen):
        """Whether a row of a menu has changed how the picture lies."""
        before = self._base.view
        return self._aside == "menu" and bool(before and seen.view) and seen.view != before

    def verdict(self, at):
        """Whether the press made at ``at`` is a pick: None until a look begun after it has told. One that was made
        before the artist went on, with a tool's letter or in a panel, is one, whatever came of that: PhotoCraft may
        have been busy for a while."""
        if at == self.tries:
            return self._woke
        if at < self._clear:
            return True
        if not self.on or self._aside in ("menu", "transform") or self._settled:
            return False
        return None if self._aside else self._shows(at)

    def _shows(self, at):
        seen = self._seen
        if self._tool is None or seen is None or seen.began <= at:
            return None
        return seen.tool == self._tool and not seen.menu

    def _go(self, why, at):
        if not self._aside:
            self._first = at
        self._base = self._seen if self._aside != "menu" or why != "menu" else self._base
        self._aside, self._settled, self._tried, self._woke = why, False, False, self._woke is True

    def _back(self):
        self._aside, self._chosen, self._settled, self._tried = "", False, False, False
        self._woke = self._woke is True


class Steady:
    """Where the picture lies. ``view`` is set while two looks in a row agree, and None while the picture moves: nothing
    is lit then."""

    def __init__(self):
        self.view = self._near = self._last = None
        self._began = self._zoomed = self._stirred = float("-inf")

    def look(self, began, view):
        last, self._last, self._began = self._last, view, began
        if last and view and last["zoom"] != view["zoom"]:
            self._zoomed = began
        self._near = view if last and view and nearly(last, view) and began > self._stirred else None
        self.view = view if self._near and same_view(last, view) else None

    def stir(self, at):
        """The wheel turned, or something else came that can move the picture: a look begun later has to tell."""
        self.view, self._near, self._stirred = None, None, at

    @property
    def unsure(self):
        """Whether the next look can tell where the picture lies."""
        return self.view is None and self._last is not None

    def rest(self, now):
        """The view while the picture lies there on the screen too: ``view``, once a zoom has come to its end."""
        return self.view if now >= self._zoomed + EASE else None

    def under(self, at):
        """The view a press was made on: None until a look begun after ``at`` has come, False when the picture was
        moving. One that only creeps on lies still for a hand (``nearly``). Ask after every look, so that the first one
        after the press decides."""
        if self._began <= at:
            return None
        return self._near if self._near and at >= self._zoomed + EASE else False


def same_view(one, other):
    return all(one.get(key) == other.get(key) for key in SAME_VIEW)


def nearly(one, other):
    """Whether the picture lies in the same place in both views, but for a last bit of gliding (CREEP)."""
    if any(one.get(key) != other.get(key) for key in SAME_VIEW if key != "center"):
        return False
    step = max(abs(a - b) for a, b in zip(one["center"], other["center"], strict=True))
    return step * one["zoom"] / one["ppp"] <= CREEP
