# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The picks of the new Select, in line: one runs, others wait, each with the mode it was made in, and a run pressed
meanwhile waits behind them.

``Service.pick`` makes a pick, in a thread of the line's own. ``is_pick`` and ``only_picks`` are for the rest of
Roodini, to which a pick's own job is no job (canvas_bar, canvas_tools, canvas_expand)."""

from __future__ import annotations

import contextlib
import threading
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, NamedTuple

from roodini.backend import GenerationCancelled, describe_error

from . import canvas_say, cut_out, marked, quick_mask, soft_shadow
from .control import TOO_OLD
from .selection import DRAW_FIRST, NOTHING_TO, NOTHING_YET, OTHER_PICTURE, PICK_STALE, Refused
from .selection_advice import picture_key
from .tips import NO_PICTURE
from .wevisone import EngineNotRunning, NothingFound, SelectModelMissing

if TYPE_CHECKING:
    from .selection import Outcome, Parts
    from .selection_cache import Cut

NOT_STARTED = "The object was not found, so the run did not start. Open Select and pick it again."
REST = 1.0  # s without a pick after which what hangs on the last object is looked for (Service.parts)
READY = 1.0  # s a waiting run gives its tool to take in the new selection
NEWS = 1.0  # s in which the watcher may not have seen yet what the last pick selected


@dataclass(eq=False)
class Pick:
    """One pick as the artist made it."""

    action: str  # "click", "box", "describe", "exact", "parts"; or one of cut_out.ACTIONS, which ask no model
    operation: str = "replace"  # "replace", "add", "subtract", "intersect"
    target: tuple | None = None  # (x, y) or (left, top, right, bottom), fractions of the picture
    words: str = ""
    lit: Cut | None = None  # what was lit, and the picture it was found in
    source: object = None
    picture: tuple = ()  # selection_advice.picture_key at the click
    tool: str = "select"  # "remove" for the small Make exact
    depth: int = 0  # how deep a click goes into the thing it hits (wevisone.at_depth): the slider then
    named: str = ""  # Edit's words name this, and a click on it means it: "the red leather jacket" (point_at)
    no_part: bool = False  # the light has looked there and found no part, so ``lit`` is the whole thing
    colour: tuple[str, str] = ()  # what "white" and "blank" put behind the thing, (color, name); () for white
    after: Pick | None = None  # made as soon as this one is in, before what waits; it goes with it if this one fails
    joins: bool = False  # it came behind the pick that found the thing: both are one step of the History, and one Undo
    wish: str = ""  # what was written into Edit that it does (canvas_start.on_plain): done, the words leave the box
    held: bool = False  # with Shift or Alt held: others may come (point_at.follow)


class Told(NamedTuple):
    """What became of a pick, as facts; the bar turns them into words."""

    kind: str  # "done", "nothing", "failed", "refused", "full", "stopped", "undone"
    pick: Pick | None = None
    outcome: Outcome | None = None
    text: str = ""  # the ready sentence of "failed" and "refused"
    at: float = 0.0  # time.monotonic()


class PickQueue:
    """``Workspace.picks``. Tk's thread only. The bar calls ``add``, ``then`` and ``undo_done`` and reads the rest."""

    LIMIT = 3  # that many may wait
    running: Pick | None
    waiting: tuple[Pick, ...]
    told: Told | None  # what became of the last one
    parts: Parts | None  # what hangs on the object picked last, offered with [Add it]
    since: float  # time.monotonic() when the running one began
    next: str  # the tool whose run waits behind them, or ""
    worked = False  # the model has answered since Roodini started, so it is loaded and the next pick is quick
    took: tuple = ()  # seconds of the last three that a model was asked for

    def __init__(self, ws):
        self.ws = ws
        self.running, self.waiting, self.told, self.parts = None, (), None, None
        self.since, self.next = 0.0, ""
        self._numbers = set()  # of the service's jobs that were picks (JobState.serial)
        self._stop = threading.Event()  # stops the running one
        self._sure = threading.Event()  # that one, asking no model, is at its last step: too late to stop it
        self._turn = threading.Lock()  # held to set either, so that nothing is both stopped and made
        self._worker = None  # its thread, also while one that was stopped is not over yet
        self._run = None  # the run of the tool ``next``
        self._idle = 0.0  # since when it waits for its tool alone
        self._last = None  # the Outcome of the last pick that went in; its matte goes once nobody asks for parts
        self._look = None  # ends the look for what hangs on it; None before one began

    @property
    def busy(self) -> bool:
        """One runs or waits."""
        return self.running is not None or bool(self.waiting)

    def add(self, pick: Pick) -> bool:
        """Take a pick into the line and fill in its picture. False: refused or full, and ``told`` says why."""
        pc = self.ws.bar.watcher.snapshot()
        if pc.get("brushless") is True and any(one is not None and one.action in cut_out.COLOURED for one in (pick, pick.after)):
            self.ws.notice(TOO_OLD)  # before the AI looks for a minute for the thing that the color was to go around
            return False
        if pick.action == "shadow" and any(one is not None and one.action == "shadow" for one in (self.running, *self.waiting)):
            return False  # pressed twice: the second one found a shadow there, and said that it goes under something else
        pick.picture = pick.picture or picture_key(pc) or ()
        from . import part_wait  # it stands on the cards, and they on this line

        if part_wait.hold_pick(self.ws, pick):
            return True
        if len(self.waiting) >= self.LIMIT:
            self._tell("full", pick)
            return False
        why = "" if self.busy else self._refusal(pick, pc)
        if why:
            self.refuse(why, pick)
            return False
        self._no_parts()
        self.waiting += (pick,)
        self._next()
        return True

    def refuse(self, text, pick=None):
        """Say why a press was no pick; Pick on the picture (canvas_live.LivePick) uses it too."""
        self._tell("refused", pick, text=text)

    def then(self, tool: str, run) -> None:
        """Call ``run()``, the run of ``tool``, as soon as no pick runs or waits. One place: the newest wins."""
        self.next, self._run, self._idle = tool, run, 0.0

    def pump(self) -> None:
        """Start what is next, from every ``Workspace.sync``."""
        pc = self.ws.bar.watcher.snapshot()
        if self.waiting or self._run is not None:
            state = self.ws.bar.service.state.snapshot()
            if state.get("state") == "running" and state.get("kind") != "select":
                self.drop_waiting()  # a run from the browser page
        here = picture_key(pc) if pc.get("document") else ()
        gone = [pick for pick in self.waiting if here and pick.picture not in ((), here)]
        if gone:
            self.waiting = tuple(pick for pick in self.waiting if pick not in gone)
            self._no_run()
            self.refuse(OTHER_PICTURE, gone[-1])
        self._next()
        self._start_run(pc)
        self._look_for_parts(pc)

    def cancel(self) -> bool:
        """Esc: stop the running one, drop the rest and the run that waits. False when there was none."""
        had = self.busy or self._run is not None
        self.drop_waiting()
        if self.running is None:
            return had
        service = self.ws.bar.service
        state = service.state.snapshot()
        begun = self.mine(state) and state.get("state") == "running"
        with self._turn:
            made = self._sure.is_set() or (begun and (state.get("committing") or state.get("ready")))
            if not made:  # else it is as good as in
                self._stop.set()
        if not made:
            stopped, self.running = self.running, None
            if begun:
                service.cancel()
            self._tell("stopped", stopped)
        return True

    def drop_waiting(self) -> None:
        """Roodini goes out of sight: what waits goes, the run too."""
        self.waiting = ()
        self._no_run()
        self._no_parts()

    def undo_done(self) -> None:
        """The bar ran Undo."""
        self._no_parts()
        self._last = None
        self._tell("undone")

    def mine(self, state: dict) -> bool:
        """Whether this state of the service's job (``JobState.snapshot``) is a pick's of this line, running or over."""
        return state.get("kind") == "select" and state.get("serial") in self._numbers

    def exact_now(self, pc) -> bool:
        """Whether the selection is still as a pick left it, so there is nothing to make exact."""
        return self._last is not None and not self._last.empty and not self._last.rough and self._here(pc)

    # one after the other ---------------------------------------------------------------------------------------

    def _tell(self, kind, pick=None, outcome=None, text=""):
        self.told = Told(kind, pick, outcome, text, time.monotonic())

    def _here(self, pc):
        """Whether the picture is as the last pick left it."""
        return bool(self._last is not None and self._last.key) and self._last.key == pc.get("documentKey")

    def _refusal(self, pick, pc):
        """Why this pick cannot be made, as far as the last look tells and nothing comes before it, or ""."""
        if not pc.get("document"):
            return NO_PICTURE
        if quick_mask.on(pc):
            return quick_mask.WORDS
        told = self.told
        if pc.get("selection") or (told is not None and told.kind == "done" and not told.outcome.empty
                                   and time.monotonic() - told.at < NEWS):
            return ""
        if pick.action in cut_out.ACTIONS and pick.action not in ("rect", "shadow"):
            return NOTHING_YET
        return DRAW_FIRST if pick.action == "exact" else NOTHING_TO.get(pick.operation, "")

    def _next(self):
        """Start the first that waits."""
        if self.running is not None or not self.waiting:
            return
        pick, self.waiting = self.waiting[0], self.waiting[1:]
        self.running, self.since = pick, time.monotonic()
        service, call_soon, before = self.ws.bar.service, self.ws.bar.call_soon, self._worker
        stop, sure = self._stop, self._sure = threading.Event(), threading.Event()

        def begin():
            with self._turn:
                if stop.is_set():
                    raise GenerationCancelled("stopped before its last step")
                sure.set()

        serial = service.state.snapshot().get("serial", 0)
        params = {"action": pick.action, "operation": pick.operation, "picture": pick.picture, "query": pick.words,
                  "lit": pick.lit, "source": pick.source, "tool": pick.tool, "stopped": stop.is_set,
                  "begin": begin, "numbers": self._numbers, "depth": pick.depth, "noPart": pick.no_part, "colour": pick.colour,
                  "named": pick.named, "joins": pick.joins}
        if pick.target is not None:
            params["box" if pick.action in ("box", "rect") else "point"] = list(pick.target)

        def work():
            outcome = error = None
            try:
                while before is not None and before.is_alive() and not stop.is_set():
                    before.join(0.05)  # one that was stopped is not over yet
                if stop.is_set():
                    raise GenerationCancelled("stopped before its turn came")
                outcome = service.pick(params)
            except BaseException as err:  # noqa: BLE001 - told in the line's own words
                error = err
            call_soon(self._ended, pick, outcome, error, serial)

        self._worker = threading.Thread(target=work, daemon=True, name="Roodini pick")
        self._worker.start()

    def _ended(self, pick, outcome, error, serial):
        """``serial``: the number of the service's newest job before this pick."""
        self.ws.bar.watcher.look_soon()  # what is selected now, its share of the picture and Undo show at once
        if self.running is not pick:
            return  # stopped, and told
        self.running = None
        if (error is None and pick.lit is None and pick.action not in cut_out.ACTIONS) or isinstance(error, NothingFound):
            self.worked = True
            self.took = (*self.took, time.monotonic() - self.since)[-3:]
        if error is None:
            self._no_parts()
            self._last = outcome
            self._tell("done", pick, outcome)
            if pick.action in cut_out.LAYS:
                self._cut(pick, outcome)
            if pick.after is not None:
                pick.after.picture = pick.after.picture or pick.picture
                self.waiting = (pick.after, *self.waiting)
            if pick.wish:
                from . import canvas_start  # it stands on this module

                canvas_start.used_up(self.ws, "fill", pick.wish)
        elif isinstance(error, GenerationCancelled):
            self._no_run()
            self._tell("stopped", pick)
        else:
            self._failed(pick, error, serial)
            self._no_run(NOT_STARTED)
        self._next()
        self.ws.sync()

    def _cut(self, pick, outcome):
        """A cut-out is a step like a Keep, with the same line on every tool (canvas_save.cut)."""
        from . import canvas_save, canvas_select_bar  # they speak through the cards, which know this line

        shadow = pick.action in ("white", "blank") and not outcome.cut_off and soft_shadow.shows_on((pick.colour or cut_out.PLAIN)[0])
        if canvas_save.cut(self.ws, canvas_select_bar.cut_words(outcome, pick.colour), outcome.key, ("soft",) if shadow else ()):
            canvas_select_bar.seen(self.ws).closed = self.told  # and not a second time on the tool it was asked in

    def _failed(self, pick, error, serial):
        pc = self.ws.bar.watcher.snapshot()
        elsewhere = bool(pc.get("document")) and picture_key(pc) != pick.picture
        if isinstance(error, Refused) or (elsewhere and str(error) == PICK_STALE):
            self.refuse(OTHER_PICTURE if elsewhere else str(error), pick)
        elif isinstance(error, NothingFound):
            self._tell("nothing", pick)
        else:
            state = self.ws.bar.service.state.snapshot()
            own = self.mine(state) and state.get("serial", 0) > serial  # else it failed before its job began
            line = canvas_say.after(state, pick.tool) if own else None
            line = line or canvas_say.told(str(error) or describe_error(error), level="fail", tool=pick.tool,
                                           actions=getattr(error, "actions", ()))
            self._tell("failed", pick, text=line["text"])
            if not isinstance(error, ValueError) or isinstance(error, (EngineNotRunning, SelectModelMissing)):
                self.ws.told, self.ws.last_layout = line, None  # with the buttons that help, as after any job

    # the run that waits behind them ------------------------------------------------------------------------------

    def _no_run(self, why=""):
        """The run that waits does not start. ``why`` is said above its tool."""
        tool, run, self.next, self._run = self.next, self._run, "", None
        if run is not None and why:
            self.ws.tell(why, level="warn", tool=tool)

    def _start_run(self, pc):
        """Start it once PhotoCraft shows what the last pick selected and the tool has taken that in."""
        if self._run is None or self.busy:
            return
        now = time.monotonic()
        self._idle = self._idle or now
        if (self._here(pc) and not self.ws.bar.go.disabled) or now - self._idle >= READY:
            run, self.next, self._run = self._run, "", None
            run()

    # what hangs on the object that was picked last ---------------------------------------------------------------

    def _no_parts(self):
        """The look for it ends, and the offer goes."""
        if self._look is not None:
            self._look.set()
        self.parts = self._look = None
        if self._last is not None:
            self._last.matte = None  # as large as the picture

    def _look_for_parts(self, pc):
        last, bar, now = self._last, self.ws.bar, time.monotonic()
        if last is None or self.busy or (last.matte is None and self.parts is None):
            return
        if last.part:
            self._no_parts()  # a part was meant without what it hangs on
            return
        here = self._here(pc)
        if self.ws.mode != "select" or bar.service.busy() or (not here and now - self.told.at > NEWS):
            self._no_parts()
            return
        if self.told.outcome is last and marked.let_go(bar.service.bridge, pc) is not None:
            return  # the bar asks already whether both are meant: one question at a time
        if not here or self._look is not None or now - self.told.at < REST or not bar.select_view_panel.whole.get():
            return
        over = self._look = threading.Event()

        def found(parts):
            if not over.is_set():
                self.parts, last.matte = parts, None
                self.ws.sync()

        def named(parts, name):
            if self.parts is parts:
                self.parts = parts._replace(name=name)
                self.ws.sync()

        def work():
            try:
                parts = bar.service.parts(last, over.is_set)
            except Exception:  # noqa: BLE001 - nobody asked for them
                parts = None
            bar.call_soon(found, parts)
            if parts is not None:  # the offer does not wait for the name
                with contextlib.suppress(Exception):
                    if name := bar.service.part_name(parts, last.words, over.is_set):
                        bar.call_soon(named, parts, name)

        threading.Thread(target=work, daemon=True, name="Roodini attached parts").start()


def is_pick(ws, state) -> bool:
    """Whether ``state``, the service's job, is a pick's of ``ws.picks``. A pick is no job to the rest of Roodini: no
    progress card, no notice, nothing blocked. Stand-ins of the workspace may lack the line."""
    mine = getattr(getattr(ws, "picks", None), "mine", None)
    return callable(mine) and mine(state) is True


def only_picks(ws) -> bool:
    """Whether picks run or wait and nothing else keeps Roodini busy. A tool can then be opened, and a run waits behind
    them (``PickQueue.then``). Also while one that was stopped is not over yet."""
    waits = getattr(getattr(ws, "picks", None), "busy", False) is True
    service = ws.bar.service
    if not service.busy():
        return waits
    state = service.state.snapshot()
    return is_pick(ws, state) and (waits or state.get("state") == "running")  # else a connection check after a pick
