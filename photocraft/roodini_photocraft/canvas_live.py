# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Pick on PhotoCraft's own picture: what lies under the pointer lights up, and a click selects what is lit.

PhotoCraft gets every press, key and turn of the wheel itself. While Pick is on, it has a tool that does nothing on the
picture (``lent_tool``), and Roodini only watches the mouse (``hands``). ``live_rules`` tells which presses are picks
and where the picture lay; they go to the line of picks (``pick_queue``). The light and the marks are in windows that let
every click through, directly above PhotoCraft's main window and below everything else that lies over it. Only a pen, of
which Windows tells nobody else, presses on a window of Roodini's (``pen``).

Below the light lies the pink: what the picks have selected (``marked``), in the color that PhotoCraft's brush paints
with, so that nobody takes what a click would select for what is selected already. The light is fainter meanwhile.

What is lit and what a click selects are chosen by one rule (``wevisone.steps``), from the objects Select's model found in
one look at the picture (``Service.things``). Once the slider on the bar asks for parts (``depth``), the model is asked for
those too, list after list (``Service.deepen``), and first for what lies under a pointer that rests where none is known."""

from __future__ import annotations

import functools
import math
import sys
import threading
import time
import tkinter as tk
import traceback
from collections import deque

from PIL import Image, ImageChops, ImageFilter

from roodini.backend import GenerationCancelled

from . import canvas_pick as cp
from . import canvas_start, marked, point_at, quick_mask, ui
from .control import ControlError
from .hands import Hands
from .lent_tool import BRUSHES, MENUS
from .live_rules import IDLE, SCROLL_BAR, SETTLE, Seen, Steady, Turn, mode_for, nearly, place, same_view, tool_words
from .pick_queue import Pick, is_pick
from .pieces import pieces
from .scale import px
from .selection import saved_depth
from .selection_advice import picture_key
from .wevisone import DEEPEST, EngineNotRunning, at_depth, clean_matte, doubtful, steps

PLAIN_REST = 1.0  # s the pointer rests where nothing lights up before the line says that a click helps there too
LOOP = 1 / 3  # a path that ends so near to where it began, by its own width and height, went round something
TICK, SOON = 25, 10  # ms between two turns of the timer; the shorter one while an object is being drawn
GLOW, FAINT = 0.30, 0.13  # how strongly the object under the pointer is tinted; and while something is selected
PINK, PINK_GLOW = "#ff4fc3", 0.36  # what is selected: about as PhotoCraft shows what its brush has painted
COLOURS = {"replace": "#8af1dd", "add": "#8af1dd", "subtract": "#ff9a76", "intersect": "#9fc3ff"}
SIGNS = {"replace": "", "add": "+", "subtract": "−", "intersect": "×"}
SHAPES = 24  # drawn objects that are kept for the same view
UNKNOWN = 1.5  # s that Pick stays on without PhotoCraft telling where the picture is: a zoom to fit takes a moment
TWICE = 0.5  # s between the presses of a double click, which counts once
FIRST_REST, LAYERS_REST = 0.15, 1.0  # s the pointer rests before the picture is read: one layer; more of them
SLOW_READ = 3.0  # s: a picture with layers that takes longer is read by a click only, not by pointing
AGAIN, SHORTLY = 30.0, 1.0  # s until the objects are asked for again: no engine; PhotoCraft was busy
RETRY = 0.25  # s until PhotoCraft is asked again which picture is in front: it had a dialog open, say
SHOWN = 3.0  # s a press that missed stays marked, as long as the bar says why (canvas_select_bar.REFUSED)
HELD_LOOK = 0.1  # s between two looks while something is lit and Shift or Alt is held
PART_REST = 0.4  # s the pointer rests on a thing before the model is asked for the part at that place
# Of the picture's width and height: so near to a place where the model has looked the light asks nothing again. A click,
# which means something there, asks as soon as it is further away than the second.
PLACE, SAME_PLACE = 0.02, 0.005
TELLS = 2.5  # s after a move of the slider that the last click shows what it would take now
BEGUN = 0.2  # s after which PhotoCraft can tell of a transform that a key or a click began
MOVING = "The picture was still moving. Click again."
# So much of two objects in common, and they are one thing found twice; so much of an object selected, and there is nothing to add.
ALIKE, ALL_IN, TINY = 0.75, 0.95, 320  # the last one: pixels, how large they are compared


def usable(ws, pc) -> bool:
    """Whether Pick can work now: on Windows, tied to PhotoCraft's window, with its tool and the picture's place known
    (or no picture open), the tool that does nothing not refused and no error in Pick yet."""
    if not possible(ws.bar) or getattr(ws, "live_broken", False) or not isinstance(pc.get("tool"), str):
        return False
    return (not pc.get("document") or isinstance(pc.get("view"), dict)) and _one_scale(ws.bar.tether)


def possible(bar) -> bool:
    """Whether the new Select can show at all here: on Windows, tied to PhotoCraft's window, the tool that does nothing
    not refused."""
    lent = getattr(getattr(bar, "service", None), "lent", None)
    return (sys.platform == "win32" and getattr(bar, "tied", False) is True
            and getattr(lent, "refused", False) is not True)


def _one_scale(tether) -> bool:
    """Whether PhotoCraft lies on a screen of the scale Roodini was started with. On another one Windows stretches
    Roodini's windows, and the light would lie beside its object."""
    try:
        user = tether.user32
        return user.GetDpiForWindow(tether.wintypes.HWND(tether.hwnd)) == user.GetDpiForSystem()
    except (AttributeError, OSError):
        return True  # an older Windows, which cannot tell


def drawn(cut, colour, where):
    """(tint, outline, left, top) of an object as it lies on PhotoCraft's canvas, whose corner is (0, 0), cut to that
    canvas; None where none of it shows. It is drawn as a click loads it: with the faint parts it encloses, such as the
    cookies on a plate. ``where``: (view, window, size, box), box the canvas on the screen."""
    view, window, size, box = where
    left, top = cp.to_screen(view, window, size, (0.0, 0.0))
    right, bottom = cp.to_screen(view, window, size, (1.0, 1.0))
    wide, high = (right - left) / cut.width, (bottom - top) / cut.height  # screen pixels for one of the mask
    pad = px(4)  # room for the outline; and as much is drawn past the canvas, so that no outline runs along its edge
    x1 = max(math.floor(left + cut.box[0] * wide), box[0] - 2 * pad)
    y1 = max(math.floor(top + cut.box[1] * high), box[1] - 2 * pad)
    x2 = min(math.ceil(left + cut.box[2] * wide), box[2] + 2 * pad)
    y2 = min(math.ceil(top + cut.box[3] * high), box[3] + 2 * pad)
    if x2 <= x1 or y2 <= y1:
        return None
    pixels, (across, down) = clean_matte(cut.image()).crop(cut.box), cut.box[:2]
    part = (max(0.0, (x1 - left) / wide - across), max(0.0, (y1 - top) / high - down),
            min(pixels.width, (x2 - left) / wide - across), min(pixels.height, (y2 - top) / high - down))
    if part[2] <= part[0] or part[3] <= part[1]:
        return None
    level = max(8, round(cut.getextrema()[1] * 0.25))  # what wevisone.choose counts as hit
    inside = pixels.resize((x2 - x1, y2 - y1), Image.Resampling.BILINEAR, box=part)
    solid = Image.new("L", (x2 - x1 + 2 * pad, y2 - y1 + 2 * pad))
    solid.paste(inside.point([0] * level + [255] * (256 - level)), (pad, pad))
    outer = solid.filter(ImageFilter.MaxFilter(3 if px(2) < 3 else 5))
    rim = ImageChops.subtract(outer, solid.filter(ImageFilter.MinFilter(3)))
    dark = ImageChops.subtract(outer.filter(ImageFilter.MaxFilter(3)), outer)
    tint, line = Image.new("RGB", solid.size, cp.KEY), Image.new("RGB", solid.size, cp.KEY)
    tint.paste(colour, mask=solid)
    line.paste(cp.DARK, mask=dark)
    line.paste(colour, mask=rim)
    return tint, line, x1 - pad - box[0], y1 - pad - box[1]


def shade(cut, colour, where):
    """The same of what is selected, as a tint alone: PhotoCraft draws the outline itself."""
    view, window, size, box = where
    left, top = cp.to_screen(view, window, size, (0.0, 0.0))
    right, bottom = cp.to_screen(view, window, size, (1.0, 1.0))
    wide, high = (right - left) / cut.width, (bottom - top) / cut.height
    x1, y1 = max(math.floor(left + cut.box[0] * wide), box[0]), max(math.floor(top + cut.box[1] * high), box[1])
    x2, y2 = min(math.ceil(left + cut.box[2] * wide), box[2]), min(math.ceil(top + cut.box[3] * high), box[3])
    if x2 <= x1 or y2 <= y1:
        return None
    part = [max(0.0, (x1 - left) / wide - cut.box[0]), max(0.0, (y1 - top) / high - cut.box[1]),
            min(cut.pixels.width, (x2 - left) / wide - cut.box[0]), min(cut.pixels.height, (y2 - top) / high - cut.box[1])]
    if part[2] <= part[0] or part[3] <= part[1]:
        return None
    inside = cut.pixels.resize((x2 - x1, y2 - y1), Image.Resampling.BOX, box=part)  # the wires of a fence shown small stay
    tint = Image.new("RGB", inside.size, cp.KEY)
    tint.paste(colour, mask=inside.point([0] * 96 + [255] * 160))
    return tint, None, x1 - box[0], y1 - box[1]


def _tk_image(image, canvas):
    try:
        from PIL import ImageTk
    except ImportError:
        return ui.photo(image)
    return ImageTk.PhotoImage(image, master=canvas)


class _Press:
    """A press of the left button on the picture that may be a pick."""

    def __init__(self, act, mode, window):
        self.at, self.start, self.mode, self.window = act.at, act.point, mode, window
        self.held = bool(act.shift or act.alt)
        self.end = self.ended = None  # where and when it was let go
        self.low = self.high = act.point  # the corners of all the pointer has come by since
        self.view = self.after = None  # where the picture lay then and at the end: None until a look told, or False
        self.size, self.picture = None, ()

    def come_by(self, point):
        """The pointer is at ``point``, and the button still held."""
        self.low = min(self.low[0], point[0]), min(self.low[1], point[1])
        self.high = max(self.high[0], point[0]), max(self.high[1], point[1])

    def corners(self, now=None):
        """Two opposite corners of the box that is drawn with the pointer at ``now``, or was drawn. A loop, as with a
        lasso, ends near where it began: the box round all of it is meant then, not the little one between its ends."""
        end = self.end if now is None else now
        low, high = map(min, self.low, end), map(max, self.high, end)
        low, high = tuple(low), tuple(high)
        wide = [there - here for here, there in zip(low, high, strict=True)]
        if min(wide) >= 4 * px(cp.DRAG) and all(abs(e - s) <= LOOP * w
                                               for s, e, w in zip(self.start, end, wide, strict=True)):
            return low, high
        return self.start, end

    @property
    def boxed(self):
        return self.end is not None and _far(*self.corners())


class _Menu:
    """The menu of the artist's own tool, from the right button on: PhotoCraft has that tool again for it."""

    def __init__(self, at):
        self.at = at  # where in PhotoCraft's window; None once PhotoCraft has been asked for it (_ask_for_menu)
        self.asked = None  # since when PhotoCraft was asked to open it
        self.open = False  # a look has shown it
        self.over = False  # it is gone, and PhotoCraft gets the tool that does nothing again


class _Picked:
    """The last pick that went in. PhotoCraft's own outline shows its object now, so that stays dark until the pointer
    leaves it, or until the selection is another one: undone, say."""

    def __init__(self, told, point, rests=False):
        target, self.mode, self.cut = told.pick.target, told.pick.operation, told.pick.lit
        self.rests = rests  # the hand has not gone on since the press
        self.at = tuple(sum(target[n::2]) / len(target[n::2]) for n in (0, 1))  # in the picture; of a box its middle
        self.point = point  # where the pointer was last on it, or when the pick went in
        self.key, self.shown = told.outcome.key, False  # the document key right after it; a look has shown that one

    def over(self, key):
        self.shown = self.shown or key == self.key
        return self.shown and key != self.key


def _alike(one, other):
    """Whether two places of the picture, as ``drawn`` takes them, are one."""
    return one is other or (one is not None and other is not None and same_view(one[0], other[0])
                            and one[1:] == other[1:])


def _lies(view):
    """How the picture lies, for live_rules.Seen."""
    return () if view is None else (view.get("zoom"), tuple(view.get("center") or ()), view.get("rulers"))


def _far(one, other):
    return max(abs(one[0] - other[0]), abs(one[1] - other[1])) >= px(cp.DRAG)


def _tiny(cut):
    """An object on a small picture, to be compared with one that was found in a copy of another size."""
    k = TINY / max(cut.size)
    left, top, right, bottom = (round(n * k) for n in cut.box)
    small = Image.new("L", (max(1, round(cut.width * k)), max(1, round(cut.height * k))))
    small.paste(cut.pixels.resize((max(1, right - left), max(1, bottom - top)), Image.Resampling.BOX), (left, top))
    return small


class LivePick:
    """``Workspace.live``, made the first time it is needed. Tk's thread only."""

    why: str  # "" (off or resting), "never", or PhotoCraft's tool that ended it, as live_rules.tool_words says it
    looking: bool  # the first look at the picture runs
    dark: bool  # no engine runs, so nothing lights up
    unlit: bool  # the pointer rests on something that does not light up: a click looks closer
    parting: bool  # the parts are being looked for: what is known of them lights up already

    def __init__(self, ws):
        self.ws, self.bar = ws, ws.bar
        self.why, self.looking, self.dark, self.parting = "never", False, False, False
        self.turn, self.steady, self.hands = Turn(), Steady(), Hands()
        self.hands.heard = ws.bar.watcher.look_soon
        self.light = self.marks = self.pink = None  # the windows, made when Pick goes on for the first time
        self.shown = False  # they are on the screen
        self._timer = None
        self._round = 0  # of Pick being on: what a thread asked for in an earlier one is forgotten
        self._reset()

    def _reset(self):
        self.presses = []  # not decided yet, in order
        self.things = None  # (the picture, its objects) as the light has them (service.Light)
        self._shown = {}  # what the newest look showed (menu.DocInfo.snapshot)
        self._ground = None  # its view, for live_rules.place
        self._seen = time.monotonic()  # the beginning of the newest look taken in
        self._doubt = float("-inf")  # the newest Turn.doubt that PhotoCraft was asked about
        self._turned = self._strayed = float("-inf")
        self._known = self._read = None  # the document key the light was last held against; its picture is read
        self._again = self._retry = 0.0  # not before then are the objects asked for again; is it a known picture
        self._parts_again = 0.0  # nor their parts, which never hold up the next picture
        self._ending = None  # ends the question that runs (_ask)
        self._answers = deque()  # of the threads: (what is to be done with it, its arguments)
        self._loading = False  # a pick is going into PhotoCraft now
        self._told = self.ws.picks.told  # what the line of picks said last: only what it says from now on counts
        self._last = None  # (when, where, mode) of the last press, for a double click
        self._right = None  # the right button's press, while it may ask for the tool's menu
        self._menu = None  # _Menu, while PhotoCraft has the artist's own tool for its menu
        self._done = None  # _Picked, while its object stays dark
        self.unlit = False
        self._places = []  # of the picture, where the model has looked for a part, for the light or for a click
        self._lists_next = False  # a question about a place failed: an engine that is busy answers one for a list
        self._aim = None  # (where the last click was, the key of its picture)
        self._tells = float("-inf")  # until then the last click shows what it would take now (``turned``)
        self._stack = None, [None]  # what lies at one place, step after step, as it was looked up last
        self._chosen_cut, self._compared = None, (None, None, 0.0, 0.0)  # what is selected; what was held against it last (_has)
        self._missed = None  # (where, when) of a press beside the picture, or of a pick that found nothing
        self._lost = None  # since when PhotoCraft does not tell where the picture is
        self._esc = False  # Esc is Roodini's now
        self._begun = 0.0
        self._pictures, self._wanted, self._painting = {}, [], False  # objects drawn for one view, and to be drawn
        self._where = self._box = None
        self._spot = "", None  # what the pointer is on (_pointed)
        self._on_screen = {}  # what each group of drawn things shows now
        self._public = None

    # what others ask ------------------------------------------------------------------------------------------------

    @property
    def on(self) -> bool:
        """Whether the button is drawn lit."""
        return self.turn.lit(time.monotonic())

    @property
    def picking(self) -> bool:
        """Whether Pick is on, also while it only rests and its button is out."""
        return self.turn.on

    @property
    def mode(self) -> str:
        """The mode of the button that is lit; Shift and Alt win over it."""
        return self.bar.select_view_panel.operation

    @property
    def depth(self) -> int:
        """How deep a click goes into the thing it hits (``wevisone.at_depth``): the slider on the bar. For Remove, whose card has
        none, all of it."""
        if getattr(self.ws, "serving", "") == "remove":
            return 0
        given = getattr(self.bar.select_view_panel, "depth", None)
        return saved_depth(given.get()) if given is not None else 0

    def turned(self) -> None:
        """The slider was moved. The pointer is on it, not on the picture, so the last click shows what it would take."""
        self._tells, self._parts_again = time.monotonic() + TELLS, 0.0

    def toggle(self) -> None:
        """The Pick button."""
        if self.on:
            self.hide()
        else:
            self.begin()
            why = "" if self.on else canvas_start.select_lacks(self.ws)
            if why:
                self.ws.notice(why)
        self.ws.sync()

    def set_mode(self, mode: str) -> None:
        """One of the four mode buttons."""
        self.bar.select_view_panel.operation = mode

    def escape(self) -> bool:
        """Esc. True: it had something to end here."""
        if self.presses:  # a box that is being drawn, or a press PhotoCraft has not answered yet
            self.presses.clear()
            return True
        if self.ws.picks.cancel():
            return True
        if not self.on:
            return False
        self.hide()
        return True

    def begin(self) -> None:
        """Pick goes on, because the artist pressed it or opened Select."""
        try:
            self._begin(self.bar.watcher.snapshot())
        except Exception:  # noqa: BLE001 - the card with the preview takes over
            self._break()

    def _begin(self, pc):
        if not usable(self.ws, pc) or self._elsewhere() or not self._windows():
            return
        if canvas_start.select_lacks(self.ws):
            return  # nothing could light up, so PhotoCraft's own tool stays in the artist's hand
        if self.turn.on:
            self.turn.begin()  # it rested
            if self._ending is not None:  # nobody takes the answer any more: it is of the round before
                self._ending.set()
            self._ending, self.looking, self.parting = None, False, False
        else:
            self._reset()
            self.turn.begin()
            tool = pc.get("tool")
            self.set_mode((pc.get("pickMode") if tool != IDLE else None) or "replace")
            self.steady = Steady()
            self.hands.start(self.bar.tether, lambda: self._ground)
        self.why, self._begun = "", time.monotonic()
        self._round += 1
        self.bar.watcher.rulers_wanted = True
        self._lend()
        self._go_on(0)

    def update(self) -> bool:
        """From every Workspace.sync: Pick goes off with whatever ends it besides the artist's hand. Whether anything
        shows."""
        if self.turn.on:
            now, pc = time.monotonic(), self.bar.watcher.snapshot()
            # While a dialog is open PhotoCraft does not tell where the picture is, and Pick only rests.
            opened = pc.get("menuOpen") or (pc.get("chrome") or {}).get("dialog")
            self._lost = None if opened or usable(self.ws, pc) else self._lost or now
            if self._elsewhere() or (self._lost is not None and now - self._lost > UNKNOWN):
                self.hide()
        return self.turn.on

    def hide(self) -> None:
        """Pick off, its windows away, PhotoCraft's tool and Esc given back."""
        if self.turn.on:
            self.turn.end()
            self._off()

    def destroy(self) -> None:
        """The same for good."""
        self.hide()
        for window in (self.light, self.marks, self.pink):
            if window is not None:
                window.destroy()
        self.light = self.marks = self.pink = None

    # on and off -----------------------------------------------------------------------------------------------------

    def _elsewhere(self):
        """Whether something else has the picture: another tool of Roodini's, its Refine card, results or a run."""
        service = self.bar.service
        if self.ws.mode != "select" or getattr(self.ws, "_refiner", None) is not None or service.layers:
            return True
        state = service.state.snapshot()
        return state.get("state") == "running" and state.get("kind") != "select" and not is_pick(self.ws, state)

    def _lend(self):
        """PhotoCraft gets the tool that does nothing, once nothing is open or being transformed there. ``Turn`` hears
        when it has it."""
        number, lent = self._round, self.bar.service.lent
        self.turn.expect(None, time.monotonic())
        lent.want("pick", lambda error: self._answers.append(
            (self._lent, (number, error, time.monotonic(), lent.asked))))

    def _lent(self, number, error, at, asked):
        if number != self._round or not self.turn.on:
            return
        if error:
            self.hide()
            if not self.bar.service.lent.refused:  # else the card with the preview takes over
                self.ws.notice(error)
            return
        self._menu = None
        self._settled(number, asked)
        self.turn.expect(IDLE, at)
        self.bar.watcher.look_soon()

    def _follow_transform(self, now):
        """The looks show no transform, but PhotoCraft tells of one when it is asked (LentTool): shortly after whatever
        may have begun one, and then with each thing the hand does until it is over."""
        lent, doubt, number = self.bar.service.lent, self.turn.doubt, self._round
        if lent.transforming and not self.turn.transforming:  # it was open before, or was ended with Enter or Esc
            self.turn.rest("transform", now, lent.transforming)
            self._doubt = now
            lent.hurry()
        elif doubt is None or doubt <= self._doubt:
            return
        elif lent.transforming:
            self._doubt = doubt
            lent.hurry()
        elif now >= doubt + BEGUN and self._menu is None and lent.use == "pick":
            self._doubt = doubt
            lent.settle(lambda _error: self._answers.append((self._settled, (number, lent.asked))))

    def _settled(self, number, asked):
        if number == self._round and not self.turn.over(asked):
            self._doubt = float("-inf")

    def _off(self, *, give_back=True):
        self._round += 1
        if self._timer is not None:
            self.bar.root.after_cancel(self._timer)
            self._timer = None
        self.hands.stop()
        if self._ending is not None:
            self._ending.set()  # closing Select ends the look
        self.looking = self.parting = False
        self._want_escape(False)
        if self.shown:
            self.shown = False
            for window, canvas in self._layers():
                window.withdraw()
                canvas.delete("all")  # nothing of now for a moment when Pick goes on again
        self._reset()
        if give_back:
            self.bar.service.lent.want("")

    def _break(self):
        """An error in here: the card with the preview takes over, for the rest of the session."""
        traceback.print_exc()
        self.ws.live_broken = True
        try:
            self.turn.end()
            self._off()
        except Exception:  # noqa: BLE001 - the tool comes back with the next look (LentTool.watch)
            traceback.print_exc()
        self.ws.sync()

    # the timer ------------------------------------------------------------------------------------------------------

    def _go_on(self, ms=TICK):
        if self._timer is None:
            self._timer = self.bar.root.after(ms, self._tick)

    def _tick(self):
        self._timer = None
        if not self.turn.on:
            return
        try:
            self._work(time.monotonic())
            public = (self.on, self.why, self.looking, self.dark, self.unlit, self.parting, self.mode, self.depth,
                      id(self.ws.picks.told))
            if public != self._public:
                self._public = public
                self.ws.sync()  # the bar shows it at once
        except Exception:  # noqa: BLE001 - never a light that stays, or a tool that is gone
            self._break()
            return
        if self.turn.on:
            self._go_on(SOON if self._painting else TICK)

    def _work(self, now):
        while self._answers:
            step, given = self._answers.popleft()
            step(*given)
            if not self.turn.on:
                return
        pc = self.bar.watcher.snapshot()
        self._follow_picks(now)
        looks = self.bar.watcher.looks_since(self._seen)
        for press in self.presses:
            if press.end is None:
                press.come_by(self.hands.point)
        done = [(act.at, self._act, (act, now)) for act in self.hands.take()]
        done += [(began, self._look, (began, shown, now)) for began, shown in looks]
        for _at, step, given in sorted(done, key=lambda one: one[0]):
            step(*given)
        if not self.turn.on:
            if self.turn.why:
                self._chosen()
            return
        self._ask_for_menu()
        self._follow_transform(now)
        if self.hands.turned > self._turned:
            self._turned = self.hands.turned
            self.steady.stir(self._turned)
        self._spot = self._pointed(pc)
        self._follow_escape()
        if not self.turn.on:
            return
        self._look_for_things(now, pc)
        self._draw(now, pc)
        self._follow_pen(now)
        waits = any(press.view is None or press.ended is not None for press in self.presses)
        waits = waits or (self._menu is not None and self._menu.at is None and not self._menu.over)
        if (self.hands.shift or self.hands.alt) and self._on_screen.get("lit"):
            waits = waits or now - self._seen >= HELD_LOOK  # the wheel cannot be told from a key that repeats
        if waits or self.turn.unseen or self.steady.unsure:
            self.bar.watcher.look_soon()

    def _chosen(self):
        """The artist took another tool in PhotoCraft; or Paint its brush, which it then keeps."""
        painting, tool = self.bar.service.lent.use in BRUSHES, self._shown.get("tool")
        self.why = "" if painting or not tool else tool_words(tool)
        self._off(give_back=not painting)
        self.ws.sync()

    # what the hand did, and what PhotoCraft shows -------------------------------------------------------------------

    def _act(self, act, now):
        if act.kind == "press" and act.place == "picture" and self.hands.pen and not self.hands.front:
            self.bar.tether.give_back()  # the pane took the press: PhotoCraft comes to the front by itself for a mouse
        if act.what == "right":
            self._press_right(act)
        if self._menu is not None and act.kind == "press" and not self.turn.transforming:
            if self._menu.at is None:
                return  # a row of that menu, or a click that closes it
            self._menu = None  # it has not come yet, and the artist goes on without it
            self.turn.expect(IDLE, act.at)
        if act.what == "left" and act.kind == "release":
            press = next((press for press in reversed(self.presses) if press.end is None), None)
            if press is not None:
                press.end, press.ended = act.point, act.at
        titles = self.turn.titles
        # The click that wakes Pick up is a pick too, unless an open menu of PhotoCraft's menu bar has taken it (``Turn.tries``).
        if self.turn.act(act) or (act.kind == "press" and act.at == self.turn.tries and getattr(self.ws, "_menu", None) is None):
            self._missed = None
            self.presses.append(_Press(act, mode_for(act.shift, act.alt, self.mode),
                                       cp.photocraft_on_screen(self.bar)))
        elif (act.kind == "key" and act.what == "esc" and self._mine()
                and (titles or not self.bar.tether.has("escape"))):
            self.escape()  # PhotoCraft has heard it too, and left its menu bar; or Windows refused Roodini the key

    def _look(self, began, pc, now):
        self._seen, self._shown = max(self._seen, began), pc
        if self._done is not None and self._done.over(pc.get("documentKey")):
            self._done = None
        view = pc.get("view") if isinstance(pc.get("view"), dict) else None
        if view is not None and view.get("rulers") is None and now - self._begun < SHORTLY:
            view = None  # whether its rulers show is being asked
        self._ground = None if view is None else {**view, "canvas": cp.inner(view)}
        if self._loading:  # what a pick of Roodini's own changes is no choice of the artist's
            self.turn.rebase()
            self._loading = self._going_in()
        # What PhotoCraft lays over all of its window: a dialog, and those it does not count as one (menu.chrome_of).
        dialog = (view or {}).get("dialog") or (pc.get("chrome") or {}).get("dialog")
        self.turn.look(Seen(began, pc.get("stamp", 0), pc.get("revision", 0), pc.get("tool"),
                            bool(pc.get("menuOpen") or dialog), _lies(view)))
        self.steady.look(began, view)
        self._look_at_menu(began, pc)
        for press in list(self.presses):
            self._judge(press, pc)

    def _judge(self, press, pc):
        """Whether a press was a pick, asked after every look until one can tell."""
        if press not in self.presses:
            return  # the one before it ended Pick
        if press.view is None:
            press.view = self.steady.under(press.at)
            doc = pc.get("document") or {}
            press.size, press.picture = (doc.get("width") or 0, doc.get("height") or 0), picture_key(pc)
        if press.after is None and press.ended is not None:
            press.after = self.steady.under(press.ended)
        verdict = self.turn.verdict(press.at)
        if verdict is None or (verdict and (press.end is None or press.view is None
                                            or (press.boxed and press.after is None))):
            return
        self.presses.remove(press)
        if not verdict or quick_mask.on(pc) or not pc.get("document"):
            return  # it was PhotoCraft's; or the line says already why nothing can be selected
        if press.view is False or (press.boxed and (press.after is False or not nearly(press.view, press.after))):
            self.ws.picks.refuse(MOVING)
        else:
            self._pick(press)
        self.ws.sync()

    def _pick(self, press):
        before, self._last = self._last, (press.at, press.start, press.mode)
        if (not press.boxed and before is not None and press.at - before[0] < TWICE and before[2] == press.mode
                and not _far(before[1], press.start)):
            return  # the second press of a double click
        where = press.view, press.window, press.size
        # A straight line is no box, but a click.
        found = cp.target(*where, *press.corners()) or cp.target(*where, press.start, press.start)
        if found is None:
            self._missed = press.end, time.monotonic()
            self.ws.picks.refuse(cp.OUTSIDE)
            return
        kind, target = found
        depth, lit, no_part = self.depth if kind == "click" else 0, None, False
        if kind == "click":
            self._aim = target, press.picture
            lit = self._thing(target)
            if depth and lit is not None and self._unsettled(target):
                known = self._searched(target)
                no_part = known and len(self._steps(target)) < 2
                lit = lit if known else None  # there may be a part still: the click looks for it
        if press.mode == "replace" and point_at.as_drawn(self.ws, kind, target):
            kind = "rect"
        self.ws.picks.add(Pick(kind, press.mode, target, lit=lit, source=None if lit is None else self.things[0],
                               picture=press.picture or (), depth=depth, no_part=no_part, held=press.held,
                               named=point_at.named(self.ws, target, depth) if kind == "click" else ""))

    def _going_in(self):
        state = self.bar.service.state
        return bool(state.committing) and self.ws.picks.running is not None

    def _follow_picks(self, now):
        """What the line of picks says of the last one."""
        self._loading = self._loading or self._going_in()
        told = self.ws.picks.told
        if told is self._told:
            return
        self._told = told
        if told is None or told.pick is None or told.kind in ("full", "refused"):
            return
        self._again = self._parts_again = 0.0  # an engine runs now, or the picture has been read
        if told.kind == "done" and told.pick.action == "click" and any(
                getattr(told.outcome, name, False) is True for name in ("no_part", "part")):
            self._places.append(told.pick.target)
        if told.kind == "done" and told.pick.action in ("click", "box"):
            self._done = _Picked(told, self.hands.point, self._rests_on(told.pick.target))
        elif told.kind == "nothing" and told.pick.target:
            self._missed = told.pick.target, now

    # Esc and the right button ---------------------------------------------------------------------------------------

    def _mine(self):
        """Whether Esc is meant for Pick: it does not rest, PhotoCraft is in front, and the pointer is on the picture or
        on Roodini. So Esc still ends the renaming of a layer."""
        return (self.turn.idle and not self.turn.titles and self._menu is None and self.hands.front
                and (self.hands.ours or self._spot[0] == "picture"))

    def _want_escape(self, on):
        if on != self._esc:
            self._esc = on
            self.bar.tether.want("escape", on)

    def _follow_escape(self):
        if self._esc and self.bar.tether.pressed("escape"):
            keys = getattr(self.ws, "keys", None)  # a card that is open goes first (canvas_keys)
            self.escape() if keys is None else keys.escape()
            self.ws.sync()
        self._want_escape(self.turn.on and self._mine())

    def _press_right(self, act):
        """The right button on the picture, alone and let go where it was pressed: the menu of the artist's own tool,
        where that has one (MENUS). With Ctrl PhotoCraft's list of layers opens by itself."""
        press, self._right = self._right, None
        if act.kind == "press":
            alone = (self.turn.idle and self._menu is None and not (act.ctrl or act.alt or act.shift)
                     and all(one.end is not None for one in self.presses))  # not while a box is drawn
            self._right = act if alone and act.place == "picture" else None
        elif press is not None and not _far(press.point, act.point):
            window, view = cp.photocraft_on_screen(self.bar), self._ground
            if window is None or view is None or self.bar.service.lent.theirs.get("tool") not in MENUS:
                return
            at = [(p - low) / (high - low) * size for p, low, high, size in
                  zip(act.point, window[:2], window[2:], view["window"], strict=True)]
            self._menu = _Menu(at)
            self.turn.expect(None, act.at)  # the tool is theirs for a moment

    def _ask_for_menu(self):
        """Not while the picture is being read: the copy that comes to the front would take the menu away again."""
        menu, service = self._menu, self.bar.service
        if menu is not None and menu.at is not None and not service.reading:
            at, menu.at, number = menu.at, None, self._round
            service.lent.menu(at, lambda _error: self._answers.append((self._menu_asked, (number, time.monotonic()))))

    def _menu_asked(self, number, at):
        if number == self._round and self._menu is not None:
            self._menu.asked = at
            self.bar.watcher.look_soon()

    def _look_at_menu(self, began, pc):
        """Pick goes on once that menu is gone, or when none came: not every tool has one. What was chosen there may be
        a dialog or a transform: LentTool waits for its end."""
        menu = self._menu
        if menu is None or menu.asked is None or began <= menu.asked or menu.over:
            return
        if pc.get("menuOpen"):
            menu.open = True
        elif menu.open or began - menu.asked > SETTLE:
            menu.over = True
            self._lend()

    def _follow_pen(self, now):
        """Where the pane for a pen may lie (pen.py): over all of the canvas, also beside the picture, but not over its
        scroll bars and PhotoCraft's task bar. A pen that goes on beside it can open a menu that hangs over the
        picture, and nothing tells: Pick rests."""
        hands, where, free = self.hands, self._where, self.turn.idle and self._menu is None
        if free and hands.strayed > self._strayed:
            free = False
            self.turn.rest("menu", now)
        self._strayed, lay = hands.strayed, None
        if free and where is not None:
            view, window, _size, box = where
            lay = box, cp.holes(view, window), self.bar.tether.frame_of(self.marks)
        hands.pane = lay

    # what lights up -------------------------------------------------------------------------------------------------

    def _pointed(self, pc):
        """(live_rules.place of the pointer, where it is on the picture in fractions, None beside it); ("", None) on any
        window but PhotoCraft's."""
        window, view = cp.photocraft_on_screen(self.bar), self._ground
        if not self.hands.over or window is None or view is None:
            return "", None
        x, y = self.hands.point
        points = ((x - window[0]) / (window[2] - window[0]) * view["window"][0],
                  (y - window[1]) / (window[3] - window[1]) * view["window"][1])
        doc = pc.get("document") or {}
        at = cp.to_picture(view, window, (doc.get("width") or 0, doc.get("height") or 0), (x, y))
        return place(view, *points), at if at is not None and 0 <= at[0] < 1 and 0 <= at[1] < 1 else None

    def _look_for_things(self, now, pc):
        """The objects of the picture, asked for once per picture and never twice at a time."""
        key = pc.get("documentKey") if pc.get("document") else None
        if self.parting and not (self.depth and self._still(key)):
            self._ending.set()  # another picture waits for its light, or nobody wants the parts any more
        if key is None or self._ending is not None or self.ws.picks.running is not None:
            return
        service = self.bar.service
        if key != self._known:  # something changed: is it the same picture still?
            if now >= self._retry:
                self._ask(service.glance, self._glanced, key)
        elif self.things is None and now >= self._again and not quick_mask.on(pc) and self._may_read(now, pc):
            self.looking = True
            self._ask(service.things, self._found, key)
        elif self.depth and self._fits() and now >= self._parts_again and not quick_mask.on(pc):
            self._look_for_parts(now, service, key)

    def _still(self, key):
        """Whether the picture in front, with this document key, is as the light was held against it last: nothing has
        changed but the selection, by a pick. Somebody can pick one thing after the other while the parts come."""
        running, outcome = self.ws.picks.running, getattr(self.ws.picks.told, "outcome", None)
        picked = running is not None or (outcome is not None and outcome.key == key)
        return key == self._known or (picked and self._fits())

    def _look_for_parts(self, now, service, key):
        """The parts of the picture's objects: what lies under a pointer that rests on one where no part is known comes
        first, else the next list."""
        (where, at), every = self._spot, getattr(self.things, "every", True)
        found = self._steps(at) if where == "picture" and at is not None else []
        if (found and found[0] is not None and self._unsettled(at) and not self._looked_at(at, PLACE)
                and now - self.hands.moved >= PART_REST and (every or not self._lists_next)):
            self.parting = True
            self._ask(lambda cancel: service.deepen_at(at, cancel), lambda *told: self._deepened(*told, at=at), key)
        elif not every:
            self.parting = True
            self._ask(service.deepen, self._deepened, key)

    def _deepened(self, _key, _answer, error, at=None):
        """The light has them already (``service.Light``). ``at``: the place that was asked about."""
        self.parting = False
        if error is None and at is not None:
            self._places.append(at)
        elif error is None and getattr(self.things, "every", True):
            self._places.clear()  # now that all lists are known a closer look is worth it there
        failed = error is not None and not isinstance(error, GenerationCancelled)
        self._lists_next = failed and at is not None
        if failed:
            self._parts_again = time.monotonic() + AGAIN
            if not isinstance(error, EngineNotRunning):
                self.bar.service.app.log.info("no parts yet: %s", error)

    def _unsettled(self, at):
        """Whether a closer look at a place may find a smaller part: none is known there, or for the slider's last step one that
        nobody is sure of."""
        found = self._steps(at)
        return len(found) < 2 or (self.depth >= DEEPEST and doubtful(found, getattr(self.things, "parts", ()), at))

    def _looked_at(self, at, near):
        return any(abs(at[0] - x) <= near and abs(at[1] - y) <= near for x, y in self._places)

    def _searched(self, at):
        """Whether the parts at a place are known as far as they can be, so that a click there need not look for one."""
        return getattr(self.things, "every", True) and self._looked_at(at, SAME_PLACE)

    def _may_read(self, now, pc):
        """Whether the picture may be read in PhotoCraft now: the first time the pointer rests on it. For one with
        layers PhotoCraft shows a copy for a moment, so the hand has to rest as well; and where that takes long it is
        not read by pointing at all."""
        if self._spot[0] != "picture" or self._spot[1] is None or not self.turn.idle or self._menu is not None:
            return False
        if self._read:
            return True  # a pick has read it already
        if pc.get("flat") is True:
            return now - self.hands.moved >= FIRST_REST
        return (now - self.hands.moved >= LAYERS_REST and not self.hands.holding
                and self.bar.service.read_took <= SLOW_READ)

    def _ask(self, question, then, key):
        """Ask the service off Tk's thread; ``then(key, answer, error)`` comes with a turn of the timer."""
        over, number = threading.Event(), self._round
        self._ending = over

        def work():
            answer = error = None
            try:
                answer = question(over.is_set)
            except Exception as err:  # noqa: BLE001 - told below
                # One that was ended is no failure, in whatever words the engine's client says so.
                error = GenerationCancelled("Not wanted any more.") if over.is_set() else err
            self._answers.append((self._answered, (number, then, key, answer, error)))

        threading.Thread(target=work, daemon=True, name="Roodini look").start()

    def _answered(self, number, then, key, answer, error):
        if number == self._round:
            self._ending = None
            then(key, answer, error)

    def _glanced(self, key, answer, error):
        if error is None:
            if answer[0] is not self.things:
                self._places = []  # of another picture
            self.things, self._read = answer
            self._answered_once()
            here = key == self.bar.watcher.snapshot().get("documentKey") and (self.things is None or self._fits())
            self._known = key if here else None  # else the artist went to another picture meanwhile
        else:  # a dialog of PhotoCraft's, or the picture changed again
            self._known, self._retry = None, time.monotonic() + RETRY

    def _found(self, key, answer, error):
        self.looking = False
        self.dark = isinstance(error, EngineNotRunning)
        if error is None:
            self.things, self._read, self._places, self._parts_again = answer, True, [], 0.0
            self._answered_once()
            self._known = key if self._fits() else None  # else the artist went to another picture meanwhile
            return
        self._later(error)

    def _answered_once(self):
        """The model that has found the things of a picture is loaded: the line of picks need not say of the next one that this is
        the first time."""
        if self.things is not None:
            self.ws.picks.worked = True

    def _later(self, error):
        soon = isinstance(error, ControlError) or type(error) is ValueError  # PhotoCraft was busy, or it changed
        self._again = time.monotonic() + (SHORTLY if soon else AGAIN)
        if not self.dark:
            self.bar.service.app.log.info("nothing lights up yet: %s", error)

    def _hovered(self, mode):
        """The object under the pointer, None where a click there would have to look for one."""
        where, at = self._spot
        if where != "picture" or at is None:
            self._done = None
            told = self._aim is not None and time.monotonic() < self._tells and self._aim[1] == picture_key(self._shown)
            return self._thing(self._aim[0]) if told else None
        found, done = self._thing(at), self._done
        if done is not None:
            done.cut = done.cut or self._thing(done.at)  # nothing was lit there when it was picked
            same = mode in (done.mode, self.mode) or (done.mode, mode) == ("replace", "add")  # nor when Shift or Alt is let go
            if found is not None and found is done.cut:
                done.point = self.hands.point
                if same:
                    return None
            elif _far(done.point, self.hands.point):
                self._done = None  # not at its edge, where a hand is never quite still
            elif same and done.rests:
                return None  # another list of parts has come, or a box ended beside its middle
        return None if found is not None and self._has(found, mode) else found

    def _rests_on(self, target):
        """Whether the pointer is still where that was pressed: on the spot, or at the box that was drawn."""
        if self._where is None:
            return False
        spot, slip = self._mark(self._where, target, None)[:-1], px(cp.DRAG)
        return all(low - slip < n < high + slip for n, low, high in
                   zip(self.hands.point, map(min, spot[:2], spot[-2:]), map(max, spot[:2], spot[-2:]), strict=True))

    def _has(self, found, mode):
        """Whether what a click would take is what is selected already: then the pink shows it alone. She saw two outlines of one
        hose that ended at different places, and could not tell which one was her selection."""
        chosen = self._chosen_cut
        if chosen is None or mode not in ("replace", "add"):
            return False
        if self._compared[0] is not found or self._compared[1] is not chosen:
            one, other = (_tiny(cut).point([0] * 128 + [255] * 128) for cut in (found, chosen))
            other = functools.reduce(ImageChops.lighter, pieces(other, touching=one, block=1), Image.new("L", other.size))  # one of two hoses
            both, all_of_it = (sum(join(one, other).histogram()[128:]) for join in (ImageChops.darker, ImageChops.lighter))
            self._compared = found, chosen, both / max(1, all_of_it), both / max(1, sum(one.histogram()[128:]))
        alike, inside = self._compared[2:]
        return alike >= ALIKE or (mode == "add" and inside >= ALL_IN)

    def _fits(self):
        """Whether the objects that are known are of the picture in front. They can be of another one still: nothing is
        asked while a pick or a job runs."""
        return self.things is not None and getattr(self.things, "picture", None) in (None, picture_key(self._shown))

    def _thing(self, at):
        """What lights up at a place of the picture in front and what a click takes there: the whole thing or one of its
        parts, as the slider says. None where nothing lights up."""
        return at_depth(self._steps(at), self.depth)

    def _steps(self, at):
        """What lies at a place, from the whole thing to the smallest part that is known (``wevisone.steps``)."""
        if not self._fits():
            return [None]
        things, parts = self.things[1], getattr(self.things, "parts", ()) if self.depth else ()
        key = at, id(things), len(things), len(parts), getattr(self.things, "every", True)
        if self._stack[0] != key:
            self._stack = key, steps(things, parts, at, every=getattr(self.things, "every", True))
        return self._stack[1]

    # drawing --------------------------------------------------------------------------------------------------------

    def _layers(self):
        """The windows with what is drawn in each, the lowest first."""
        return (self.pink, self.pink_cv), (self.light, self.light_cv), (self.marks, self.marks_cv)

    def _windows(self):
        """The windows, tied to PhotoCraft's. False: they could not be."""
        tether = self.bar.tether
        if self.light is None:
            self.pink, self.pink_cv = self._window("Roodini · Selected")
            self.pink.attributes("-alpha", PINK_GLOW)
            self.light, self.light_cv = self._window("Roodini · Light")
            self.marks, self.marks_cv = self._window("Roodini · Marks")
            self.light.attributes("-alpha", GLOW)
            self._faint = False
        for window, _canvas in self._layers():
            if not tether.attach(window):
                return False  # never a window over every program
            window.attributes("-topmost", False)
            tether.click_through(window)
        return True

    def _window(self, title):
        window = tk.Toplevel(self.bar.root, bg=cp.KEY)
        window.withdraw()
        window.title(title)
        ui.make_borderless(window, keyboard=False)
        window.attributes("-transparentcolor", cp.KEY)
        canvas = tk.Canvas(window, bg=cp.KEY, bd=0, highlightthickness=0)
        canvas.pack(fill="both", expand=True)
        return window, canvas

    def _lay(self, view, pc):
        """Lay the windows over the canvas, up to its scroll bars. (view, window, size, box) as ``drawn`` takes it, or None."""
        window = cp.photocraft_on_screen(self.bar) if view is not None else None
        box = cp.canvas_on_screen(view, window) if window else None
        if box is None:
            return None
        edge = math.ceil(SCROLL_BAR * (window[2] - window[0]) / view["window"][0])
        box = (box[0], box[1], max(box[0] + 1, box[2] - edge), max(box[1] + 1, box[3] - edge))  # not over its scroll bars
        if box != self._box:
            self._box = box
            for top, canvas in self._layers():
                top.geometry(f"{box[2] - box[0]}x{box[3] - box[1]}+{box[0]}+{box[1]}")
                canvas.configure(width=box[2] - box[0], height=box[3] - box[1])
        if not self.shown:
            self.shown = True
            for top, _canvas in self._layers():
                top.deiconify()
        tether = self.bar.tether
        for top, _canvas in self._layers():
            tether.click_through(top)  # Tk makes a window anew now and then
        tether.put_under(self.pink, self.light, self.marks)
        doc = pc.get("document") or {}
        return view, window, (doc.get("width") or 0, doc.get("height") or 0), box

    def _draw(self, now, pc):
        """Show what is lit, what was pressed and what waits, at the picture's place."""
        where = self._lay(self.steady.rest(now), pc) if pc.get("document") else None
        if not _alike(where, self._where):
            self._pictures, self._wanted, self._where = {}, [], where
        hands, picks, free = self.hands, self.ws.picks, self.turn.free and self._menu is None
        mode = mode_for(hands.shift, hands.alt, self.mode)
        lit, spots, sign, box, plain, pink = [], [], None, None, False, None
        press = next((press for press in self.presses if press.end is None), None)
        corners = None if press is None else press.corners(hands.point)
        if corners and _far(*corners):
            box = (*corners[0], *corners[1], COLOURS[press.mode])
        if where is not None and not quick_mask.on(pc):
            pink = self._chosen_cut = marked.now(getattr(self.bar.service, "bridge", None), pc)
            for pick in (picks.running, *picks.waiting):
                if pick is not None and pick.picture == picture_key(pc):
                    if pick.lit is not None:
                        lit.append((pick.lit, COLOURS[pick.operation]))
                    if pick.target:
                        spots.append(self._mark(where, pick.target, COLOURS[pick.operation]))
            if picks.parts is not None and picks.running is None:
                lit.append((picks.parts.extra, COLOURS["add"]))
            if free and press is None:
                found = self._hovered(mode)
                where_to, at = self._spot  # not over what is selected already, which does not light up either (_has)
                plain = (found is None and self._done is None and where_to == "picture" and self._fits()
                         and (at is None or self._thing(at) is None))
                if found is not None and found not in [cut for cut, _colour in lit]:
                    lit.append((found, COLOURS[mode]))
                if SIGNS[mode] and self._spot[0] == "picture":
                    sign = (*hands.point, mode)
            if self._missed is not None and (now - self._missed[1] < SHOWN or self._box_waits(pc)):
                spot = self._missed[0]
                spots.append(self._mark(where, spot, cp.WARN) if isinstance(spot[0], float) else (*spot, cp.WARN))
        spots += [(*one.start, COLOURS[one.mode]) for one in self.presses if box is None or one is not press]
        self.unlit = plain and (self.unlit or now - hands.moved >= PLAIN_REST)
        self._show_lit(lit, pink)
        self._show_marks(spots, box, sign)

    def _box_waits(self, pc):
        """Whether the box nothing was found in stays marked: as long as the bar offers to select the box itself."""
        from . import canvas_select_bar  # it stands on the bars, and they on this module

        told, memory = self._told, canvas_select_bar.seen(self.ws)
        return (told is not None and told.kind == "nothing" and told.pick.action == "box" and memory.told is told
                and memory.key == pc.get("documentKey"))

    @staticmethod
    def _mark(where, target, colour):
        """A dot or a box of the picture on the screen."""
        corners = [cp.to_screen(*where[:3], target[n:n + 2]) for n in range(0, len(target), 2)]
        return (*(round(v) for corner in corners for v in corner), colour)

    def _show_lit(self, lit, pink=None):
        """The objects in ``lit``, and what is selected (``pink``). One that is not drawn yet is drawn off Tk's thread, the
        newest wish alone."""
        ready, chosen = [self._pictures[one] for one in lit if self._pictures.get(one)], (pink, PINK)
        self._wanted = [one for one in (*([chosen] if pink is not None else ()), *lit) if one not in self._pictures]
        self._show_pink(self._pictures.get(chosen), faint=pink is not None)
        if self._wanted and not self._painting:
            self._painting = True
            threading.Thread(target=self._paint, args=(self._where,), daemon=True, name="Roodini light").start()
        if self._on_screen.get("lit") != ready:
            self._on_screen["lit"] = ready
            for canvas, number in ((self.light_cv, 0), (self.marks_cv, 1)):
                canvas.delete("lit")
                for picture in ready:
                    canvas.create_image(*picture[2:4], image=picture[number], anchor="nw", tags="lit")
                    canvas.tag_lower("lit")  # below the marks

    def _show_pink(self, picture, *, faint):
        if faint is not self._faint:
            self._faint = faint
            self.light.attributes("-alpha", FAINT if faint else GLOW)
        if self._on_screen.get("pink") is not picture:
            self._on_screen["pink"] = picture
            self.pink_cv.delete("all")
            if picture is not None:
                self.pink_cv.create_image(*picture[2:4], image=picture[0], anchor="nw")

    def _paint(self, where):
        """Off Tk's thread: draw what is wanted, as long as it is and the picture lies there."""
        made, error = {}, None
        try:
            for one in list(self._wanted):
                if where is self._where and one in self._wanted:
                    made[one] = (shade if one[1] == PINK else drawn)(*one, where)
        except Exception as err:  # noqa: BLE001 - raised on Tk's thread (_painted)
            error = err
        self._answers.append((self._painted, (where, made, error)))

    def _painted(self, where, made, error):
        self._painting = False
        if error is not None:
            raise error  # never the same try over and over: the card with the preview takes over (_tick)
        if where is not self._where:
            return  # the picture lies elsewhere now
        if len(self._pictures) > SHAPES:
            self._pictures.clear()
        for one, shape in made.items():
            self._pictures[one] = shape and (_tk_image(shape[0], self.pink_cv if one[1] == PINK else self.light_cv),
                                             shape[1] and _tk_image(shape[1], self.marks_cv), *shape[2:])

    def _show_marks(self, spots, box, sign):
        canvas, shown = self.marks_cv, self._on_screen
        if self._box is None:
            return
        left, top = self._box[:2]
        if shown.get("spots") != spots:
            shown["spots"] = spots
            canvas.delete("spots")
            for *at, colour in spots:
                self._mark_on(canvas, [v - o for v, o in zip(at, (left, top) * 2, strict=False)], colour, "spots")
        if shown.get("box") != box:
            shown["box"] = box
            canvas.delete("box")
            if box is not None:
                x1, x2, y1, y2 = *sorted((box[0], box[2])), *sorted((box[1], box[3]))
                self._mark_on(canvas, (x1 - left, y1 - top, x2 - left, y2 - top), box[4], "box")
        if shown.get("sign") != sign:
            shown["sign"] = sign
            canvas.delete("sign")
            if sign is not None:
                x, y, r = sign[0] - left + px(17), sign[1] - top + px(17), px(10)
                canvas.create_oval(x - r, y - r, x + r, y + r, fill=COLOURS[sign[2]], outline=cp.DARK, width=px(2),
                                   tags="sign")
                canvas.create_text(x, y - 1, text=SIGNS[sign[2]], fill=cp.DARK, font=self.bar.fonts.bold, tags="sign")

    @staticmethod
    def _mark_on(canvas, at, colour, tag):
        if len(at) == 2:
            (x, y), r = at, px(7)
            canvas.create_oval(x - r, y - r, x + r, y + r, fill=colour, outline=cp.DARK, width=px(2), tags=tag)
            return
        x1, y1, x2, y2 = at
        edge = px(1)
        canvas.create_rectangle(x1 - edge, y1 - edge, x2 + edge, y2 + edge, outline=cp.DARK, width=px(4), tags=tag)
        canvas.create_rectangle(x1, y1, x2, y2, outline=colour, width=px(2), tags=tag)
