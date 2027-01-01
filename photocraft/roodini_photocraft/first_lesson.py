# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The first removal, led by the hand: a balloon that needs no AI, a person with a shadow once the AI is there, then a photo of
the person's own. ``step`` says from two snapshots what the card shows; ``Lesson`` opens the sample, sets the view and the brush,
and does a step itself when asked (Show me). It only advises: every button of Roodini works at every step.

**What it never does:** close, change or save over anything of the person's. The sample is closed again only while it is as the
lesson has left it.

**Threads.** ``Lesson`` lives on Tk's thread. What it asks of PhotoCraft is done one after the other on a thread of its own
(``_do``), under the lock that jobs and quick commands take too, and ``bar.call_soon`` brings the answer back."""

from __future__ import annotations

import json
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from . import canvas_actions, canvas_layout, canvas_say, scale, shell_links
from . import setup_words as w
from .bridge import sample_tab
from .canvas_pick import photocraft_on_screen
from .control import TOO_OLD, ControlError
from .lent_tool import AT_REST, BRUSH, _offered
from .make_room import free, on_canvas, put
from .removal_advice import AUTO
from .right_tab import in_front, run_if
from .scale import px

SAMPLES = Path(__file__).with_name("samples")
ENOUGH, BESIDE = 0.80, 0.05  # the share of the thing's box inside the selection's bounds: from here on it is covered; up to here it is not
MUCH = 6.0  # so many times the thing's box is more than it
MOST = 0.5  # a job that works on so much of the box takes the thing out; one that works on less leaves something to paint
# In samples/*.json a task has the thing's "box", with its string or its shadow, and its "heart", the thing without them.
KEPT = ("kept", "kept_all")  # JobState.ended
PAINTING = ("paint", "again", "more", "beside", "too_much")  # nothing, too little, something else or too much is painted
BY_HAND = (*PAINTING, "press")  # what follows from the selection, and so changes while the hand paints
POINTS = {**dict.fromkeys(("paint", "again", "more", "beside"), "add"), "press": "go", "keep": "keep"}  # step: what the ring is around
# How the view is chosen (view_for), in the screen's pixels at 100%.
TALL, LEAST = 120, 60  # how tall the thing should be at least; below that it is no use
AWAY = canvas_layout.SPOT_PAD + 2  # and its distance from cards and bars: with less the card would step aside when the results come
CARD, RESULTS = (322, 264), (434, 190)  # the lesson's tallest card; the results card, which comes where the Remove bar is
GROWS = 24  # what the small Remove bar gets taller by as soon as something is selected
TASK_BAR = 12  # the distance of PhotoCraft's own task bar from the picture above it
STEADY = 0.45  # seconds a new selection has to stay before the card speaks of it: longer than from one look of the watcher to the next
READY = 1.5  # seconds "press the green Remove button" waits at the most until that button is green
SHINE = 1.2  # seconds the ring shines before Show me does the step
STROKE, PIECES = 0.07, 6  # Show me paints like a hand: a stroke in so many pieces, so many seconds apart
OPENING = 20.0  # seconds PhotoCraft may take to show the sample it has opened: it starts for the first time, while files are unpacked beside it
LATER = 3.0  # seconds until a task is tried again that something of the person's was in the way of
SLOW = 1.5  # seconds after which a photo that is not there yet is spoken of
TRIES = 3  # for the brush and the view, in each step: a question of PhotoCraft's own can be in their way
TAKEN = 1.5  # seconds after which another tool in PhotoCraft is the person's own choice, and not one that a key brings for a moment
FIRST_TOOL = "Move"  # PhotoCraft's, until the person chooses another
OWN_BRUSH = (0.045, 40, 400)  # of the longer side of a photo; the smallest and the largest, in its pixels
PICTURES = "{33E28130-4E1E-4676-835A-98395C3BC3BB}"  # Windows' name for the person's Pictures folder
PHOTOS = ("*.jpg", "*.jpeg", "*.heic", "*.heif", "*.png", "*.webp", "*.tif", "*.tiff", "*.bmp", "*.gif", "*.psd", "*.pcraft")
# Steps of PhotoCraft's History that change a selection and nothing in the picture.
SELECTS = frozenset({"Selection Brush", "Deselect", "Reselect", "Select All", "Inverse", "Lasso", "Polygonal Lasso", "Magnetic Lasso",
                     "Rectangular Marquee", "Elliptical Marquee", "Magic Wand", "Quick Selection", "Object Selection", "Load Selection"})
OPENED = "Open"  # the first step of every picture's History
# What one removal leaves there once it is over: its results came as layers, and some or all of them went again.
REMOVED = ([], ["Duplicate Layer"], ["Duplicate Layer", "Delete Layer"], ["Duplicate Layer", "Delete Layers"])
UNDER_WAY = ("camTransform", "typeTransform", "perspectiveCrop")  # changes that PhotoCraft names itself while they are not applied
OPENS = "Opening {name}. A large photo takes a moment."
NOT_OPENED = "PhotoCraft could not open {name}. Please choose another photo."
UNFINISHED = "You are in the middle of a change in PhotoCraft. Please press Done or Cancel there first."


@dataclass(frozen=True)
class Sample:
    """The picture that comes with Roodini, and what there is to do in it (samples/*.json)."""

    picture: Path
    name: str
    size: tuple[int, int]
    tasks: tuple[dict[str, Any], ...]

    def task(self, key: str) -> dict[str, Any] | None:
        return next((t for t in self.tasks if t["key"] == key), None)


@lru_cache(maxsize=1)
def sample() -> Sample | None:
    """None where it cannot be read: then there is no lesson, and the setup goes on without one."""
    try:
        told = json.loads(next(SAMPLES.glob("*.json")).read_text(encoding="utf-8"))
        picture = SAMPLES / told["file"]
        with Image.open(picture) as im:
            size = im.size
        return Sample(picture, told["name"], size, tuple(told["tasks"])) if list(size) == told["size"] else None
    except (OSError, ValueError, KeyError, TypeError, StopIteration):
        return None


def is_sample(tab: Any) -> bool:
    """Whether an open picture (``pc["document"]``, a row of ``pc["tabs"]``) is the sample as Roodini opened it. One that the person
    has saved under a name of theirs is theirs."""
    there = sample()
    return there is not None and sample_tab(tab, there.name, there.size)


def _sample_in_front(view: dict) -> bool:
    return is_sample(in_front(view))


class NotNow(Exception):
    """A job of the person's has begun in the same moment, or its results wait: the lesson comes after them. With words when there is
    something that only the person can end."""


@dataclass
class Run:
    """What a lesson remembers itself: its task of the sample's list, and the number of the last job when it began."""

    task: dict[str, Any]
    serial: int = 0
    kept: bool = False
    chosen: Any = None  # the selection while nothing ran last: what the next job works on
    hit: int = 0  # the last job that worked on this task's thing. One that removed something else is not the lesson's


def covered(selection: Any, box: Any) -> tuple[float, float]:
    """(the share of ``box`` inside the selection's bounds, those bounds as a multiple of ``box``); both [x, y, width, height]."""
    if not selection:
        return 0.0, 0.0
    wide = max(0, min(selection[0] + selection[2], box[0] + box[2]) - max(selection[0], box[0]))
    high = max(0, min(selection[1] + selection[3], box[1] + box[3]) - max(selection[1], box[1]))
    return wide * high / (box[2] * box[3]), selection[2] * selection[3] / (box[2] * box[3])


def step(pc: dict, job: dict, run: Run, mode: str = "remove") -> str:
    """What the card says now: a key of the lesson's words in setup_words.S, without its task. "" for nothing. A result that was kept
    sets ``run.kept``, which ends the lesson. Whatever the person does instead of what the card says is right: a removal of something
    else in the sample is theirs, and the card is away until it is over."""
    serial, kind, state = job.get("serial", 0), job.get("kind"), job.get("state")
    ours = serial > run.serial and job.get("tool") == "remove" and kind != "select"  # Grow is the Remove bar's too
    runs, waits = state == "running" and kind != "select", bool(job.get("variations"))
    here, box = is_sample(pc.get("document")), run.task["box"]
    if here and (run.chosen is None or not (runs or waits)):
        run.chosen = pc.get("selection")
    if ours and run.hit != serial and (runs or waits):
        left, top, right, bottom = job.get("spot") or (0, 0, 0, 0)  # what was changed: the selection, and its shadow
        if covered((left, top, right - left, bottom - top) if waits and right > left else run.chosen, box)[0] >= MOST:
            run.hit = serial
    if ours and run.hit == serial and job.get("ended") in KEPT:
        run.kept = True
    if run.kept or not pc.get("connected") or pc.get("waiting") or (pc.get("chrome") or {}).get("dialog") or job.get("held"):
        return ""
    if runs:
        return "working" if run.hit == serial else ""
    if waits and run.hit != serial:
        return ""
    if not here:
        return "other_picture" if any(is_sample(tab) for tab in pc.get("tabs") or ()) else "closed"
    if waits:
        return "keep"
    if mode != "remove":
        return "wrong_tool"  # before what is painted: the brush is there with Remove alone
    if not pc.get("selection"):
        return "again" if run.hit else "paint"
    if ours and state == "error":
        return "failed"
    share, times = covered(pc["selection"], box)
    if share <= BESIDE:
        return "beside"
    if times > MUCH:
        return "too_much"
    if share < ENOUGH:  # "Almost" is said only when the thing itself is painted, and not to a string or a shadow alone
        return "more" if covered(pc["selection"], run.task.get("heart") or box)[0] >= MOST else "beside"
    return "press"


def led(lesson: dict[str, str], selection: Any) -> bool:
    """Whether a removal of ``selection`` in the sample is a step of the task that runs now (``Wish.lesson``). The person may have taken
    out something else there."""
    there = sample()
    return there is not None and any(lesson.get(t["key"]) == "going" and covered(selection, t["box"])[0] >= MOST for t in there.tasks)


def no_shadow(box: Any) -> bool:
    """Whether what ``box`` (left, top, right, bottom) marks in the sample is one of its things without a shadow, and nothing much besides."""
    there = sample()
    marked = (box[0], box[1], box[2] - box[0], box[3] - box[1]) if box else None
    return there is not None and any(share >= MOST and times <= MUCH for share, times in (
        covered(marked, t["box"]) for t in there.tasks if t.get("shadow") is False))


def view_for(canvas: tuple, bars: list, box: tuple, size: tuple, card: tuple, reach: float = 0.0, under: float = 0.0) -> dict | None:
    """``{"zoom", "center"}`` for ``ui.set``, so that ``box`` of the picture lies free beside the card and above the bars. None:
    there is no such view, and the picture stays as PhotoCraft opened it.

    ``canvas``, ``bars`` and ``card`` are boxes on the screen (left, top, right, bottom; ``card`` empty for none), ``box`` is [x, y,
    width, height] in the picture's pixels, ``size`` the picture's. At zoom 1 a pixel of the picture is one of the screen. The picture is
    shown whole, larger only where the thing would be too small, and is moved as little as that needs. ``reach``: what a brush paints
    beyond the box, in the picture's pixels, lies free too. ``under``: room for PhotoCraft's own task bar below a picture that has to be
    lifted above the bars, by a smaller picture too (``best_view``)."""
    whole = min((canvas[2] - canvas[0]) / size[0], (canvas[3] - canvas[1]) / size[1])
    wanted = max(whole, px(TALL) / box[3])
    thing = box[0] - reach, box[1] - reach, box[2] + 2 * reach, box[3] + 2 * reach
    middle, best = ((canvas[0] + canvas[2]) / 2, (canvas[1] + canvas[3]) / 2), None
    for room in _free(canvas, [b for b in (*bars, card) if b]):
        _left, top, _right, bottom = room
        zoom = min(wanted, (room[2] - room[0]) / thing[2], (bottom - top) / thing[3])
        if zoom * max(box[2:]) < px(LEAST):
            continue
        center, moved = _put(thing, room, size, middle, zoom)
        score = -zoom, moved[0] ** 2 + moved[1] ** 2
        if best is not None and score >= best[0]:
            continue
        if under and moved[1] > 0 and bottom < canvas[3] - px(canvas_layout.GAP):
            snug = (bottom - top - under - px(AWAY)) / (size[1] - thing[1])  # with it all from the thing's top to that bar's end fits in
            if snug * max(box[2:]) >= px(LEAST):
                zoom = min(zoom, snug)
                center, moved = _put(thing, room, size, middle, zoom)
            lift = middle[1] + (size[1] - center[1]) * zoom + under - bottom
            if 0 < lift <= middle[1] + (thing[1] - center[1]) * zoom - top:
                center[1] += lift / zoom
        best = score, {"zoom": round(zoom, 4), "center": [round(n, 1) for n in center]}
    return best[1] if best else None


def best_view(bounds: tuple, area: tuple, sizes: dict, pins: dict, own: tuple, task: dict, size: tuple, card: tuple,
              insets: tuple | None = None) -> dict | None:
    """``view_for`` this window (``bounds``), with everything where it lies once the view is set.

    PhotoCraft shows a task bar of its own below the picture, or at the lower edge of its canvas (``area``) where there is no room for
    it. ``own`` is that bar's (width, height), (0, 0) for none; ``insets`` are the margins the bars keep in the window, when they are
    known. What comes out is the first view in which the thing lies free, of the bars as they are now and as they are with the results,
    and that task bar has its place above them; else one in which the thing does."""
    insets, reach = insets or canvas_layout.insets_for(bounds, area), task["brush"] / 2
    now = {name: (wide, high + (px(GROWS) if name == "remove" else 0)) for name, (wide, high) in sizes.items()}

    def laid(parts: dict, row: tuple | None = None) -> list:
        points = canvas_layout.positions(bounds, parts, pins, insets=insets, row=row)
        return [canvas_layout._box(points[name], parts[name]) for name in parts]

    bars = laid(now) + laid({"results": px(RESULTS)}, canvas_layout.row_size(sizes))
    return ((own[1] and view_for(area, bars, task["box"], size, card, reach, own[1] + px(TASK_BAR) + 2))  # a little more: all of it is rounded
            or view_for(area, bars, task["box"], size, card, reach))


def _on_canvas(view: dict, area: tuple, box: tuple) -> tuple:
    """Where a box of the picture (left, top, right, bottom) lies on the screen with this view."""
    return on_canvas(view["zoom"], view["center"], ((area[0] + area[2]) / 2, (area[1] + area[3]) / 2), box)


def _put(thing: tuple, room: tuple, size: tuple, middle: tuple, zoom: float) -> tuple[list, list]:
    """(the picture's point that lies in the ``middle`` of the canvas, how far the picture was moved to the left and up) when ``thing`` is
    brought into ``room``, with some air around it where there is any."""
    return put(thing, room, size, middle, zoom, px(AWAY))


def _free(canvas: tuple, used: list) -> list:
    """The largest free rectangles of ``canvas`` beside what lies on it, a gap away from everything."""
    return free(canvas, used, px(canvas_layout.GAP))


class Lesson:
    """One for the companion, made by guide_card."""

    def __init__(self, ws: Any, setup: Any) -> None:
        self.ws, self.setup = ws, setup
        self.run: Run | None = None
        self.usable = sample() is not None  # False: PhotoCraft did not open it either, so nothing is offered that needs it
        self.over: set[str] = set()  # the tasks that have ended since the companion began: none begins again by itself
        self.whole = False  # Show me a removal: the person follows the balloon there, whatever the setup would show then
        self.opening = False  # the sample is on its way: the card comes with it, not before
        self.choosing = False  # the window in which the person chooses a photo is open, or that photo is on its way
        self.leaving = False  # after Skip: the picture that was in front before is on its way back
        self.not_before = 0.0  # something of the person's was in the way (NotNow): until then no task begins
        self._said, self._now = "", ""  # the step the card shows; the one of the last look
        self._next = "", 0.0  # the one the card is about to show, and since when
        self._shining = self._showing = 0.0  # Show me: the ring shines until then; the step is being done until then
        self._told = ""  # what was in the way of the last task, so that it is said once
        self._was: dict[str, str] = {}  # where the lessons stood when "Show me a removal" was pressed
        self._chosen: Path | None = None  # the photo the person has chosen, and the last notice about one
        self._spoken: Any = None
        self._spent: set[str] = set()  # the tasks whose thing is gone from the sample that is open
        self._left = [OPENED]  # the History of that sample as the lesson has left it, without steps that only select
        self._before: dict[str, Any] | None = None  # the person's own picture that was in front before the sample
        self._after: dict[str, Any] | None = None  # the same after a Skip that came while a removal ran or waited
        self._ours: tuple[int, str] | None = None  # the removal of the lesson's that is not over yet, and its task
        self._gone: set[str] = set()  # the names of the samples that were put away
        self._theirs: dict[str, Any] = {}  # what the lesson has changed of the person's settings for a while: size, method
        self._lending = self._framing = 0  # tries since the last step
        self._hand = False  # the brush stays in the person's hand while Remove is open (_keep_the_brush)
        self._first: bool | None = None  # the first photo of the person's own is still to come, and gets the brush too. None: not looked up yet
        self._other = 0.0  # since when PhotoCraft has another tool than the brush that was lent
        self._at: Any = None  # the job and the tool of the last look without a task
        self._used: Any = None  # the selection whose result was kept just now
        self._framed: tuple | None = None  # the size of PhotoCraft's window, and Roodini's Interface size, when the view was set
        self._away = False  # another tab is in front of the sample
        self._size: tuple = (0, 0, 0), 0.0  # both now, and since when
        self._jobs: deque[tuple[Callable[[], Any], Callable[[Any, Exception | None], None] | None]] = deque()
        self._guard, self._worker = threading.Lock(), None

    # ---- what the card asks -----------------------------------------------------------------------------------------------------

    @property
    def busy(self) -> bool:
        """Something of the lesson's own is being done in PhotoCraft."""
        with self._guard:
            return self._worker is not None

    def look(self, pc: dict, job: dict) -> str:
        """At every look: what the card shows now ("sky.paint"), or "". Words about what is painted wait until the hand has let go."""
        run, front = self.run, pc.get("document")
        if (self.ws.told or {}).get("text") in (w.OWN_FIRST, w.SHADOW_FIRST):
            self.ws.told["text"] = self._first_words()  # the tick for shadows was pressed, or the part that finds them has come
        if not self.opening and job.get("state") != "running" and not job.get("variations") and not self.ws.bar.service.layers:
            self._removal_is_over(front, job)
        if (self.ws.told or {}).get("document") in self._gone:
            self.ws.told = None  # "You can bring it back", into a picture that is closed
        if run is None and not self.opening:
            if self._first is None and self.setup.wish is not None:
                self._first = self._still_to_come()
            if self._first and front and not is_sample(front) and not self.choosing:
                self._came_by_itself(pc, job)
            self._keep_the_brush(pc, job)
            if front and not is_sample(front):
                self.whole = False  # back at a picture of their own: the person does not follow any more
        if run is None or self.opening:
            return ""
        said = step(pc, job, run, self.ws.mode)
        if said in ("other_picture", "closed") and front and not is_sample(front) and run.task is not sample().tasks[0]:
            said = ""  # they have learned how it goes, and are at a photo of their own: nothing calls them back from there
        self._now = said
        if front and self._away == is_sample(front):
            self._away = not self._away
            if not self._away:
                self._framed = None  # PhotoCraft has moved the view when that tab came or went, and the thing may lie under the card
        if said in ("working", "keep"):
            self._ours = run.hit, run.task["key"]
        if run.kept:
            self._end("done")
            return ""
        now, down = time.monotonic(), self.ws.bar.tether.down(1, 2) is True  # Windows' codes of the mouse buttons
        if said in BY_HAND and self._said in BY_HAND and said != self._said:
            if self._next[0] != said:
                self._next = said, now
            patience = READY if said == "press" and self.ws.bar.go.disabled else STEADY
            if now < self._showing or now - self._next[1] < patience or down:
                said = self._said
        else:
            self._next = "", 0.0
        if said != self._said:
            self._said, self._next, self._lending, self._framing = said, ("", 0.0), 0, 0
        if not down and not self.busy and pc.get("documentKey"):
            if POINTS.get(said) == "add":
                self._give_the_brush()
            if said in ("paint", "again"):
                self._keep_in_sight(now)
        return f"{run.task['key']}.{said}" if said else ""

    def points(self) -> tuple[str, bool]:
        """(what the ring is around: "add", "go", "keep" or "", whether it shines)."""
        shines = time.monotonic() < self._shining
        return (POINTS.get(self._said, "") if self.run is not None and not self.opening else ""), shines

    # ---- what the person does ---------------------------------------------------------------------------------------------------

    def open(self, task: str) -> None:
        """Open the sample (or find it again) and begin ``task``: sky or person."""
        there = sample()
        told = there.task(task) if there else None
        if told is None or self.opening:
            return
        front = self.ws.bar.watcher.snapshot().get("document")
        if front and not is_sample(front):  # else the one from before the first task is still the one to go back to
            self._before = front
        self._begin(told)
        self.opening, run = True, self.run
        self._do(lambda: self._set_out(told), lambda _done, err: self._is_open(run, err))

    def take_up(self, task: str) -> None:
        """Go on with ``task``, which was begun before PhotoCraft was closed. Where the person is at work on another picture the card
        offers the sample and does not open it by itself."""
        front, there = self.ws.bar.watcher.snapshot().get("document"), sample()
        told = there.task(task) if there else None
        if front and not is_sample(front) and told is not None:
            self._begin(told)
        else:
            self.open(task)

    def show_me(self, step: str) -> None:
        """Do ``step`` for the person. Its button shines for a moment first, so that they see which one it was."""
        do = {"press": self.go, "keep": self.keep}.get(step) or (self._paint if step in PAINTING else None)
        run, now = self.run, time.monotonic()
        if do is None or run is None or now < self._showing:
            return
        self._shining, self._showing = now + SHINE, now + SHINE + 1.0

        def then() -> None:
            self._showing = 0.0
            if self.run is run and (self._now == step or {self._now, step} <= set(PAINTING)):  # not when they did it themselves meanwhile
                do()

        self.ws.bar.root.after(round(SHINE * 1000), self._guarded(then))
        self._again()

    def skip(self, task: str = "") -> None:
        """End the lessons, this task and the one that would follow: whoever wants to go on is shown their own photos next, and nothing
        that looks like one more lesson. ``task``: the one the card speaks of, where none runs."""
        now, there = self.run.task["key"] if self.run is not None else task, sample()
        keys = [t["key"] for t in there.tasks] if there else []
        for later in reversed(keys[keys.index(now) + 1:] if now in keys else []):  # before this one: no look in between may begin it
            self.over.add(later)
            self.setup.lesson(later, "skipped")
        if self.run is not None:
            self._end("skipped")
        elif task:
            self.over.add(task)
            self.setup.lesson(task, "skipped")

    def own_photo(self) -> None:
        """Let the person choose a photo, open it, and lay the brush in their hand."""
        if self.choosing:
            return
        from tkinter import filedialog

        folder, card, chosen = shell_links.known_folder(PICTURES) or Path.home() / "Pictures", self.ws.guide, ""
        where = {"initialdir": str(folder)} if folder.is_dir() else {}
        # Elsewhere the window tells "IMG_1.JPG" from "IMG_1.jpg", and cameras write the first.
        photos = PHOTOS if sys.platform == "win32" else (*PHOTOS, *(kind.upper() for kind in PHOTOS))
        self.choosing = True
        try:
            chosen = filedialog.askopenfilename(title=w.S["own"].main[1], filetypes=(("Photos", " ".join(photos)), ("All files", "*.*")),
                                                **({"parent": card.window} if card is not None else {}), **where)
        finally:
            self.choosing = bool(chosen)  # until it is there: nothing of the lesson's own begins meanwhile
        if chosen:
            self._chosen = path = Path(chosen)
            self._do(lambda: self._open_own(path), lambda _done, err: self._own_is_open(path, err))
            self.ws.bar.root.after(round(SLOW * 1000), self._guarded(lambda: self._it_takes_a_while(path)))

    def demo(self) -> None:
        """Show me a removal: the whole lesson once more, from the balloon on."""
        if not self.usable or self.opening:
            return
        why = self.ws.not_now()
        if why:
            self.ws.notice(why)
            return
        wish = self.setup.wish
        came_before = wish is None or not wish.made
        if came_before:
            self.setup.act("now")  # an artist who came before the setup: a wish for what is there, so that the lesson has its place
        self._was = {task["key"]: "skipped" if came_before else wish.lesson.get(task["key"], "") for task in sample().tasks}
        self.setup.opened = False  # the lesson has the card from now on
        self.setup.lesson("person", "")
        self.whole = True
        self.over.clear()
        self.open("sky")

    def restart(self) -> None:
        """Start again: nothing is painted any more."""
        self._do(self._nothing_selected)

    def go(self) -> None:
        """The green Remove button, as soon as Automatic has looked at the selection. With another method, which may not be here, it could
        stay grey, and nothing would happen."""
        self._remove_with_automatic()
        self.ws._remove_picked()

    def keep(self) -> None:
        """The green Keep button of the results card."""
        results = getattr(self.ws.main, "results", None)
        if results is not None:
            results.act("selected")

    def bring_sample(self) -> None:
        """Open it again: the person has closed it."""
        if self.run is not None:
            self.open(self.run.task["key"])

    def activate(self) -> None:
        """Show the sample: another picture is in front of it."""
        self._do(self._to_the_front, lambda _done, err: self.ws.notice(str(err)) if isinstance(err, NotNow) else None)

    def back_to_remove(self) -> None:
        self.ws.open_tool("remove")

    # ---- one task ---------------------------------------------------------------------------------------------------------------

    def _begin(self, told: dict[str, Any]) -> None:
        self.run, self._after = Run(told, serial=self.ws.bar.service.state.snapshot().get("serial", 0)), None
        self._said, self._now, self._next, self._lending, self._framing = "", "", ("", 0.0), 0, 0
        self._shining = self._showing = 0.0
        self._away = False
        self._gone.clear()
        self.over.discard(told["key"])
        self.setup.lesson(told["key"], "going")

    def _end(self, how: str) -> None:
        """This task is over: kept or skipped. PhotoCraft gets back what the lesson had lent or changed."""
        key, kept, back, brush = self.run.task["key"], how == "done", self._before, self.run.task["brush"]
        front = self.ws.bar.watcher.snapshot().get("document")
        elsewhere = not kept and bool(front) and not is_sample(front)  # they have gone on to a photo of their own by themselves
        self.run, self._said, self._now, self.opening, self._shining, self._showing = None, "", "", False, 0.0, 0.0
        self.over.add(key)
        if kept:
            self._spent.add(key)
        self.whole = self.whole and kept and key == "sky"
        self.setup.lesson(key, how)
        service, wish = self.ws.bar.service, self.setup.wish
        lent, waits = service.lent, not kept and (service.busy() or bool(service.layers))
        # An artist who has only watched gets their own tool back at once, and so does whoever had chosen one before a Skip. Else the brush
        # stays, as soon as there is a photo of their own to paint in: with Move they would drag it about.
        hers = (elsewhere or (back is not None and not waits)) and self.ws.mode == "remove" and getattr(lent, "theirs", {}).get("tool", FIRST_TOOL) == FIRST_TOOL
        new = wish is not None and not wish.lesson.get("own")  # not an artist to whom a removal was only shown
        self._hand, self._at, self._first = (kept or hers) and new, None, new and not kept and not elsewhere and back is None
        self._after, back = (back, None) if waits else (None, None if elsewhere else back)  # what waits in the sample is kept or thrown away there first
        if not self._hand and getattr(lent, "use", "") in canvas_actions.BRUSHES:
            lent.want("")
        method, size = self._theirs.pop("method", None), self._theirs.pop("size", None)
        if method:
            self.ws._method(method)
        self.leaving = back is not None and not kept
        self._do(lambda: self._tidy(kept, None if kept else back, None if self._hand else size), lambda _done, _err: self._has_left())
        if elsewhere and not waits:
            self._do(self._put_sample_away)
        if self._hand and not kept:
            self._do(lambda: self._try(lambda: self._own_brush(brush)))

    def _removal_is_over(self, front: Any, job: dict) -> None:
        """Kept or thrown away, or none ran. After a Skip that did not wait for it, the way back is free now."""
        ours, self._ours = self._ours, None
        if ours is not None:
            if job.get("serial") == ours[0] and job.get("ended") in KEPT:
                self._spent.add(ours[1])
            self._do(self._count_it_in)
        back, self._after = self._after, None
        if back is not None and is_sample(front):
            self.leaving = True
            self._do(lambda: self._tidy(False, back, None), lambda _done, _err: self._has_left())
        elif back is not None:
            self._do(self._put_sample_away)  # they have gone on to a picture of their own by themselves

    def _has_left(self) -> None:
        if self.leaving:
            self.leaving = False
            self._again()

    def _is_open(self, run: Run, err: Exception | None) -> None:
        """On Tk's thread, once the sample is there or cannot be."""
        if self.run is run:  # else it was skipped meanwhile
            self.opening = False
            if err is not None:
                self._not_begun(run.task["key"], err)
            else:
                self._told = ""
        self._again()

    def _not_begun(self, key: str, err: Exception) -> None:
        """NotNow: the task comes by itself when what was in the way is over. "Show me a removal" says why it does not, and its card is
        there again for the next press: a sample that comes by itself would come over the artist's work. Else PhotoCraft cannot open the
        sample, and the next start tries again."""
        shown, self.run = self.whole and key == sample().tasks[0]["key"], None
        self.setup.lesson(key, "")
        if isinstance(err, NotNow):
            self.not_before = time.monotonic() + LATER
            words = str(err) or (self.ws.not_now() if shown else "")
            if words and (shown or words != self._told):
                self.ws.notice(words)
            self._told = words
            if shown:
                self.whole = False
                self.over.update(task for task, state in self._was.items() if state in ("done", "skipped"))
                for task, state in self._was.items():
                    self.setup.lesson(task, state)
                self.setup.open()
        else:
            self.usable = self.whole = False
            self.over.add(key)

    def _it_takes_a_while(self, path: Path) -> None:
        if self.choosing and self._chosen is path:
            self.ws.notice(OPENS.format(name=path.name), tone="ok")
            self._spoken = self.ws.toast

    def _own_is_open(self, path: Path, err: Exception | None) -> None:
        self.choosing = False
        if err is not None:
            self.ws.notice(str(err) if isinstance(err, NotNow) else NOT_OPENED.format(name=path.name))
            self._spoken = self.ws.toast
        else:
            if self._spoken is not None and self.ws.toast is self._spoken:
                self.ws._drop("toast")  # that it takes a while, or that the one before did not open
            self._hers_is_here(self.ws.bar.service.state.snapshot())
        self._again()

    def _hers_is_here(self, job: dict) -> None:
        """The card has gone with its words: they stay above the bar until Remove is pressed."""
        self.ws.told = canvas_say.told(self._first_words(), tool="remove", serial=job.get("serial", 0))
        self._hand, self._at, self._first = True, None, False

    def _first_words(self) -> str:
        """Whether they have to paint the shadow themselves: not where the tick beside these words says that Remove looks for it."""
        ticked, waits = getattr(self.ws.bar, "remove_cast", None), getattr(self.ws.bar.service, "shadow_waits", None)
        looks = (ticked is None or bool(ticked.get())) and not (callable(waits) and waits())
        return w.OWN_FIRST if looks else w.SHADOW_FIRST

    def _still_to_come(self) -> bool:
        """At the start: the lessons ended on another evening, and the card "Now a photo of yours" stands there again (setup_view.which).
        Only this window knew that a photo was awaited, so on the next day it came with PhotoCraft's Move tool and without a word."""
        wish = self.setup.wish
        return bool(wish.made) and wish.lesson.get("sky") in ("done", "skipped") and wish.lesson.get("person") != "going" and not wish.lesson.get("own")

    def _came_by_itself(self, pc: dict, job: dict) -> None:
        """She has skipped the lesson, and drags a photo into the window instead of pressing the card's button: it is the same photo, so she
        gets the same words and the brush. Not when she is at something else by then."""
        self._first = False
        if self.ws.mode == "remove" and pc.get("tool") == FIRST_TOOL and job.get("state") != "running" and not job.get("variations"):
            self._hers_is_here(job)
            self._do(lambda: self._try(self._own_brush))

    def _again(self) -> None:
        self.ws.last_layout = None
        self.ws.sync()

    # ---- on the lesson's own thread ----------------------------------------------------------------------------------------------

    def _set_out(self, task: dict[str, Any]) -> None:
        """The sample in front, Remove with its Automatic, the brush in hand and the thing free of cards and bars. Only the first of these
        has to work: without the others the ring shows the way."""
        there, service = sample(), self.ws.bar.service
        with service._operation_lock:  # no job begins before it is let go
            if service.busy() or service.layers:
                raise NotNow
            session = service.bridge.session()
            if self._unfinished():
                raise NotNow(UNFINISHED)
            open_ones = [t for t in session.get("documents") or [] if is_sample(t)]
            as_left = [t for t in open_ones if self._is_as_left(t["index"])]
            if as_left and task["key"] not in self._spent:
                if as_left[-1]["index"] != session.get("active"):
                    service.client.run("document.activate", document=as_left[-1]["index"])
            else:  # none is open, or in each of them the thing is gone or something was done by the person
                service.bridge.open_sample(there.picture, there.name, fresh=bool(open_ones))
                self._spent, self._left = set(), [OPENED]
                for tab in reversed(as_left):  # behind the new one, and nobody has touched it
                    self._try(lambda tab=tab: service.bridge.close_tab(tab))
        pc = self._until(lambda pc: is_sample(pc.get("document")), OPENING)
        if pc is None:
            raise ControlError("PhotoCraft does not show the sample")
        again = self.whole and task["key"] == there.tasks[0]["key"]  # Show me a removal: from the first step on
        if pc.get("selection") and (again or covered(pc["selection"], task["box"])[0] <= BESIDE):
            self._nothing_selected()  # left from the task before: this one does not begin with "That is beside it"
        self._try(lambda: self._on_ui(self._remove_with_automatic))
        self._try(lambda: self._brush(task["brush"]))
        self._try(lambda: self._frame(task))

    def _unfinished(self) -> bool:
        """Whether something is being transformed or cropped in PhotoCraft. With another picture in front a transform is gone, and a crop lets
        none come there. Mostly PhotoCraft tells of it in its menus alone (lent_tool). A text stays as far as it was written."""
        client = self.ws.bar.service.client
        ui = client.call("ui.inspect") or {}
        if not ui.get("document"):
            return False  # nothing is offered on the start page either
        warps = ui.get("distort")
        if any(ui.get(name) for name in UNDER_WAY) or (isinstance(warps, dict) and any(warps.values())):
            return True
        offered = self._try(lambda: _offered(client.call("ui.menu.list"))) or {}  # an older PhotoCraft does not know them
        told = [offered[item] for item in AT_REST if item in offered]
        return bool(told) and not any(told)

    def _to_the_front(self) -> None:
        service = self.ws.bar.service
        if self._unfinished():
            raise NotNow(UNFINISHED)
        with service._operation_lock:
            found = [t for t in service.bridge.documents() if is_sample(t)]
            if found:
                service.client.run("document.activate", document=found[-1]["index"])

    def _open_own(self, path: Path) -> None:
        service = self.ws.bar.service
        if self._unfinished():
            raise NotNow(UNFINISHED)
        service.bridge.open_photo(path, service._operation_lock)
        doc = service.client.call("ui.inspect").get("document") or {}
        self._until(lambda pc: (pc.get("document") or {}).get("name") == doc.get("name"))
        self._try(lambda: self._on_ui(lambda: self.ws.navigate("remove") or True))
        self._try(self._own_brush)
        self._try(self._put_sample_away)

    def _own_brush(self, instead_of: int | None = None) -> None:
        """The brush in a size that suits the photo in front. ``instead_of``: only while it still has this one, the sample's."""
        from . import next_step  # it reads OWN_BRUSH here

        ui, (share, least, most) = self.ws.bar.service.client.call("ui.inspect"), OWN_BRUSH
        doc = ui.get("document") or {}
        if not doc or (instead_of is not None and (ui.get("selectionBrush") or {}).get("size") != instead_of):
            return
        size = round(min(most, max(least, share * max(doc["width"], doc["height"]))))
        self._brush(size)
        self._theirs.pop("size", None)  # from now on this one is theirs
        self.ws.bar.call_soon(next_step.fitted, self.ws.bar, size)  # and a photo of another size gets another

    def _paint(self) -> None:
        """Show me: the strokes of the sample's list, as a hand would draw them."""
        task, run = self.run.task, self.run
        self._showing = time.monotonic() + 10.0

        def done(_answer: Any, _err: Exception | None) -> None:
            if self.run is run:
                self._showing = 0.0
                self._again()

        self._do(lambda: self._strokes(task), done)

    def _strokes(self, task: dict[str, Any]) -> None:
        if self._try(lambda: self._on_ui(lambda: self._in_sight(task))) is False:
            self._try(lambda: self._frame(task))  # the person has scrolled away from it, or lost it altogether
        self._nothing_selected()
        service, size = self.ws.bar.service, task["brush"]
        with service._operation_lock:
            try:
                if self.ws.bar.watcher.snapshot().get("brushless") is True:
                    raise ControlError(TOO_OLD)
                for stroke in task["strokes"]:
                    for part in _growing(stroke, PIECES):
                        if not run_if(service.client, _sample_in_front, "select.brush", points=part, size=size, mode="add")[0]:
                            return  # they have gone to a photo of their own: nothing is marked in that one
                        time.sleep(STROKE)
            except ControlError:  # an older PhotoCraft: the same as a selection made of a picture
                self._load(task)
        self._until(lambda pc: covered(pc.get("selection"), task["box"])[0] >= ENOUGH)

    def _load(self, task: dict[str, Any]) -> None:
        there, service = sample(), self.ws.bar.service
        index, mask = service.bridge.session().get("active"), Image.new("L", there.size, 0)
        pen, size = ImageDraw.Draw(mask), task["brush"]
        for stroke in task["strokes"]:
            pen.line([tuple(p) for p in stroke], 255, size)
            for x, y in stroke:
                pen.ellipse((x - size / 2, y - size / 2, x + size / 2, y + size / 2), 255)
        guide = Image.new("RGBA", there.size, "white")
        guide.putalpha(mask)
        scratch, layer = service.bridge._open(guide, "mask")
        try:
            service.client.run("document.activate", document=index)
            run_if(service.client, _sample_in_front, "select.loadSelection", channel="transparency", document=scratch, layer=layer, operation="new")
        finally:
            service.bridge._close(scratch)

    def _nothing_selected(self, name: str | None = None) -> None:
        """Take away what is selected in the sample, or in her own photo ``name``. In no other one she may have gone to."""
        def right(view: dict) -> bool:
            there = _sample_in_front(view) if name is None else in_front(view).get("name") == name
            return there and (view.get("document") or {}).get("hasSelection") is not False

        service = self.ws.bar.service
        with service._operation_lock:
            if service.busy():
                return  # a job that has just begun works with what is selected
            try:
                run_if(service.client, right, "select.deselect")
            except ControlError:
                pass  # nothing was

    def _tidy(self, kept: bool, back: dict[str, Any] | None, size: int | None) -> None:
        """After a task: no dotted line is left where the thing was (somebody took it for a ghost), and the brush has its old ``size``.
        After Skip the picture that was in front before is there again (``back``)."""
        service = self.ws.bar.service
        if kept:
            session = service.bridge.session()
            tab = next((t for t in session.get("documents") or [] if t.get("index") == session.get("active")), None)
            if is_sample(tab):
                self._nothing_selected()
        if size:
            self._try(lambda: service.client.call("ui.set", selectionBrush={"size": size}))
        if back:
            found = next((t for t in service.bridge.documents() if (t.get("name"), t.get("path") or "") == (back["name"], back.get("path") or "")), None)
            if found is not None:
                with service._operation_lock:
                    service.client.run("document.activate", document=found["index"])
                self._put_sample_away()
                self._until(lambda pc: not is_sample(pc.get("document")))  # until then the card would speak of the sample

    def _count_it_in(self) -> None:
        """What a removal of the lesson's has left in the sample's History is the lesson's too. A stroke or a removal of the person's own
        in between is not, and keeps that sample open."""
        service = self.ws.bar.service
        with service._operation_lock:  # Keep and Discard have done all of it then
            tab = next((t for t in reversed(service.bridge.documents()) if is_sample(t)), None)
            did = _changes(self._history(tab["index"])) if tab is not None else []
        if did[:len(self._left)] == self._left and did[len(self._left):] in REMOVED:
            self._left = did

    def _put_sample_away(self) -> None:
        """Close the sample, or PhotoCraft asks at its end whether to save a picture that nobody has made. Not when anything in it is
        not the lesson's, nor while Roodini works on it."""
        service = self.ws.bar.service
        with service._operation_lock:
            if service.busy() or service.layers:
                return
            for tab in sorted((t for t in service.bridge.documents() if is_sample(t)), key=lambda t: -t["index"]):
                if self._is_as_left(tab["index"]):
                    if not service.bridge.close_tab(tab):
                        continue  # something has just been done in it
                    self._spent, self._left = set(), [OPENED]
                    self._gone.add(tab["name"])

    def _history(self, index: int) -> list[str]:
        return [str(name) for name in (self.ws.bar.service.client.run("document.inspect", document=index) or {}).get("history") or ()]

    def _is_as_left(self, index: int) -> bool:
        """Nothing was done in this sample but what the lesson did, and perhaps some of that was undone."""
        did = _changes(self._history(index))
        return bool(did) and did == self._left[:len(did)]

    def _brush(self, size: int | None = None) -> None:
        """PhotoCraft's Selection Brush, in this size, lent through the same door as the brush button's (canvas_actions)."""
        service, pc = self.ws.bar.service, self.ws.bar.watcher.snapshot()
        doc = pc.get("document") or {}
        now = service.client.call("ui.inspect").get("selectionBrush") or {}
        service.lent.offered = frozenset()  # asked for, as with its button: whatever they hold
        canvas_actions.run_editor(service, "add", pc.get("documentKey") or "", name=doc.get("name"), wait=5.0,
                                  tab=(doc.get("index"), doc.get("path") or ""))
        if size is None:
            return
        if now.get("size") and now["size"] != size:
            self._theirs.setdefault("size", now["size"])
        service.client.call("ui.set", selectionBrush={"size": size})

    def _frame(self, task: dict[str, Any]) -> None:
        """Bring the thing of ``task`` into sight, beside the card and above the bars."""
        began, watcher = time.monotonic(), self.ws.bar.watcher
        self._until(lambda _pc: watcher.looks_since(began))  # PhotoCraft's window may have got another size since the last look
        size, view = self._on_ui(lambda: self._view(task))
        if view:
            self.ws.bar.service.client.call("ui.set", **view)
        self._framed = size

    def _until(self, seen: Callable[[dict], Any], wait: float = 5.0) -> dict | None:
        """The first look at PhotoCraft for which ``seen`` is true, None when there is none in time."""
        watcher, end = self.ws.bar.watcher, time.monotonic() + wait
        while time.monotonic() < end:
            pc = watcher.snapshot()
            if seen(pc):
                return pc
            watcher.look_soon()
            time.sleep(0.05)
        return None

    def _try(self, do: Callable[[], Any]) -> Any:
        """Something that is welcome and not needed."""
        try:
            return do()
        except Exception as err:  # noqa: BLE001 - the lesson goes on without it
            self._note("a step of the lesson did not work: %s", err)
            return None

    def _on_ui(self, do: Callable[[], Any]) -> Any:
        """``do`` on Tk's thread, waited for."""
        done, box = threading.Event(), []

        def run() -> None:
            try:
                box.append((do(), None))
            except Exception as err:  # noqa: BLE001 - it belongs to whoever waits for the answer, not to Tk's loop
                box.append((None, err))
            finally:
                done.set()

        self.ws.bar.call_soon(run)
        if not done.wait(5.0):
            raise ControlError("Roodini's own window did not answer")
        answer, error = box[0]
        if error is not None:
            raise error
        return answer

    def _do(self, job: Callable[[], Any], then: Callable[[Any, Exception | None], None] | None = None) -> None:
        """``job`` on the lesson's own thread, after those before it; ``then(answer, error)`` on Tk's."""
        with self._guard:
            self._jobs.append((job, then))
            if self._worker is None:
                self._worker = threading.Thread(target=self._work, name="Roodini lesson", daemon=True)
                self._worker.start()

    def _work(self) -> None:
        while True:
            with self._guard:
                if not self._jobs:
                    self._worker = None
                    return
                job, then = self._jobs.popleft()
            answer, error = None, None
            try:
                answer = job()
            except Exception as err:  # noqa: BLE001 - told to whoever asked, and to the log
                error = err
                self._note("the lesson: %s: %s", type(err).__name__, err)
            if then is not None:
                self.ws.bar.call_soon(self._guarded(then), answer, error)

    # ---- on Tk's thread again --------------------------------------------------------------------------------------------------

    def _remove_with_automatic(self) -> bool:
        """Remove, and its Automatic: that one takes the patch without AI for a clear sky. The person's own method comes back."""
        ws, bar = self.ws, self.ws.bar
        if ws.mode != "remove" or bar.tab.get() != "remove":
            ws.navigate("remove")
        if bar.remove_scene != AUTO:
            self._theirs.setdefault("method", bar.model_choice.get())
            ws._method(AUTO)
        return True

    def _give_the_brush(self) -> None:
        """The brush went back to PhotoCraft when a run began or another tool was opened, and now there is something to paint again. Not
        when the person has taken another tool in PhotoCraft: they know why, and the ring shows where the brush is."""
        if self._lending < TRIES and getattr(self.ws.bar.service.lent, "use", "") not in canvas_actions.BRUSHES:
            self._lending += 1
            size = self.run.task["brush"]
            self._do(lambda: self._brush(size))

    def _keep_the_brush(self, pc: dict, job: dict) -> None:
        """After a task, and in a photo that was opened through the card, the brush comes back when the results are gone, as long as
        Remove is open. PhotoCraft's own first tool is Move: whoever has just learned to paint would drag the picture about with it. After
        a Keep nothing is painted any more, or the next thing would take the last one along. Another tool that the person takes in
        PhotoCraft ends this."""
        if not self._hand:
            return
        lent, now = getattr(self.ws.bar.service.lent, "use", "") in canvas_actions.BRUSHES, time.monotonic()
        if not lent or self.busy or pc.get("tool") in (BRUSH, None):
            self._other = 0.0
        elif not self._other:
            self._other = now
        elif now - self._other > TAKEN:
            self._hand = False
            return
        at = self.ws.mode, job.get("serial"), job.get("state"), bool(job.get("variations")), (pc.get("document") or {}).get("name")
        if at != self._at:
            if self._at and self._at[3] and not at[3] and job.get("ended") in KEPT:
                self._used = pc.get("selection")
            self._at, self._lending = at, 0
        free = self.ws.mode == "remove" and job.get("state") != "running" and not job.get("variations") and not self.ws.pending
        if free and self._used:
            if pc.get("selection") == self._used:
                self._do(lambda name=at[-1]: self._nothing_selected(name))
            self._used = None
        if (free and not lent and self._lending < TRIES and not self.busy and pc.get("documentKey")
                and not (pc.get("chrome") or {}).get("dialog") and self.ws.bar.tether.down(1) is not True and not self._clicks(pc)):
            self._lending += 1
            self._do(self._brush)

    def _clicks(self, pc: dict) -> bool:
        """They have clicked the last thing, and can click in this photo too: the brush came into that, and it was over."""
        from . import next_step  # it stands on this module

        return next_step.clicks_next(self.ws, pc)

    def _keep_in_sight(self, now: float) -> None:
        """Nothing is painted yet: when PhotoCraft's window got another size, or PhotoCraft could not be asked at first, the thing may
        lie under a card or beyond the edge. Never while the person works."""
        size = self.ws.width, self.ws.height, scale.SCALE  # larger letters cover more
        if self._size[0] != size:
            self._size, self._framing = (size, now), 0
        if self._framed != size and now - self._size[1] >= STEADY and self._framing < TRIES:
            self._framing += 1
            task = self.run.task
            self._do(lambda: self._frame(task))

    def _view(self, task: dict[str, Any]) -> tuple[tuple | None, dict | None]:
        """(the size of PhotoCraft's window and Roodini's, None when it does not tell its view yet; ``best_view`` in the units of ``ui.set``)."""
        ws = self.ws
        ws.last_layout = None
        ws.sync()  # the bars take their places for this tool and this picture
        pc = ws.bar.watcher.snapshot()
        shown, client, (area, avoid) = pc.get("view"), photocraft_on_screen(ws.bar), ws._canvas_area(pc)
        if not shown or area is None or client is None or ws.bounds is None:
            return None, None
        real = _real(shown, client)
        if real is None:
            return None, None
        sizes = {name: (strip.width, strip.height) for name, strip in ws.strips.items() if strip.point is not None}
        size, points = px(CARD), {name: ws.strips[name].point for name in sizes}
        at = canvas_layout.corner(ws.bounds, size, "panel:guide", ws.pins, sizes, points, area, avoid)
        if at is None and ws.guide is not None and ws.guide.point is not None:
            # With large letters its tallest screen has no room there, but this one has: the balloon lay under it.
            at, size = ws.guide.point, ws.guide.size
        own = max(((right - left, bottom - top) for left, top, right, bottom in avoid), default=(0, 0))
        found = best_view(ws.bounds, area, sizes, ws.pins, own, task, sample().size, (*at, at[0] + size[0], at[1] + size[1]) if at else (),
                          ws.insets)
        return (ws.width, ws.height, scale.SCALE), {**found, "zoom": round(found["zoom"] * real, 4)} if found else None

    def _in_sight(self, task: dict[str, Any]) -> bool | None:
        """Whether the thing lies free on the screen, off the edge of the canvas, the bars and the cards. None where that is not known."""
        ws, pc = self.ws, self.ws.bar.watcher.snapshot()
        shown, client, (area, _avoid) = pc.get("view"), photocraft_on_screen(ws.bar), ws._canvas_area(pc)
        real = _real(shown, client) if shown and client is not None and area is not None else None
        if real is None:
            return None
        x, y, wide, high = task["box"]
        left, top, right, bottom = _on_canvas({"zoom": shown["zoom"] / real, "center": shown["center"]}, area, (x, y, x + wide, y + high))
        if left < area[0] or top < area[1] or right > area[2] or bottom > area[3]:
            return False
        above = [canvas_layout._box(s.point, (s.width, s.height)) for s in ws.strips.values() if s.point is not None]
        above += [canvas_layout._box(c.point, c.size) for c in (ws.guide, ws.said) if c is not None and c.point is not None]
        return canvas_layout._clear((left, top, right, bottom), above, 0)

    def _guarded(self, do: Callable[..., Any]) -> Callable[..., None]:
        """For ``after`` and ``call_soon``: an error is written down, and the card goes on."""

        def run(*args: Any) -> None:
            try:
                do(*args)
            except Exception as err:  # noqa: BLE001 - see above
                self._showing = 0.0
                self._note("the lesson: %s: %s", type(err).__name__, err)

        return run

    def _note(self, text: str, *args: Any) -> None:
        log = getattr(getattr(self.ws.bar.service, "app", None), "log", None)
        if log is not None:
            log.info(text, *args)


def _real(shown: dict[str, Any], client: tuple) -> float | None:
    """The screen's own pixels, which ``ui.set`` counts, in one of Roodini's: those can be larger (Windows' scale, seen by a program that
    does not know it). None while PhotoCraft still speaks of its window as it was before."""
    real, down = (float(shown["ppp"]) * float(shown["window"][i]) / (client[i + 2] - client[i]) for i in (0, 1))
    return real if abs(real - down) <= 0.02 * real else None


def _changes(history: list[str]) -> list[str]:
    """A picture's History without the steps that only select."""
    return [name for name in history if name not in SELECTS]


def _growing(stroke: list, pieces: int) -> list[list]:
    """A stroke as it comes into being: ``pieces`` strokes, each a little longer, the last one the whole."""
    lengths = [((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 for a, b in pairwise(stroke)]
    whole, out = sum(lengths), []
    for n in range(1, pieces):
        left, part = whole * n / pieces, [stroke[0]]
        for (a, b), length in zip(pairwise(stroke), lengths, strict=True):
            if left <= length:
                part.append([round(a[i] + (b[i] - a[i]) * left / length) for i in (0, 1)])
                break
            left -= length
            part.append(b)
        out.append(part)
    return [*out, stroke]
