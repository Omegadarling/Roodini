# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The setup's card inside PhotoCraft (``Workspace.guide``): the question, how far the setup is, what is in its way, and the first
removal. What it says comes from ``setup_run.Setup``, how it looks from ``setup_draw``; here it gets its place and its time.

It has a slot of its own at the top left of the canvas (``canvas_layout.corner``): it stays while the tools change, waits out of
sight while another card is open or PhotoCraft asks something, and never covers a result.

**What it shows belongs to what is seen.** ``follow`` tells Setup at every layout what PhotoCraft and the running job look like
(``Setup.scene``); a thread of its own asks for a look as soon as any of it has changed. Until that look has answered, the card stays
as it is: so it is a moment late at the most, and never says something that belongs to the moment before."""

from __future__ import annotations

import threading
import time
import tkinter as tk
from dataclasses import replace
from typing import Any

from PIL import Image

from roodini.setup_plan import PARTS

from . import canvas_start, howto, letters, setup_draw, ui
from . import setup_words as w
from .canvas_card import FIELDS, Card
from .canvas_strip import BG
from .first_lesson import KEPT, Lesson, is_sample
from .pick_queue import is_pick
from .removal_advice import TEXTURE_REMOVAL
from .removal_plan import SHORT
from .scale import px

LESSONS = ("sky", "person")
# What setup_view has to say between two steps of a lesson. While one runs it is no more than a gap: a job of the person's own, a
# question of PhotoCraft's.
BETWEEN = ("waiting", "paused", "own", "part")
STILL = 4.0  # seconds without a stroke, a press or a word before the lesson goes on by itself with the person
SILENT = 2.0  # seconds that PhotoCraft may not answer before the card goes
PICTURES = {"Select": "select", "Edit": "edit", "Expand": "expand", "Generate": "generate"}  # of the pages about the other tools
DID_NOT_WORK = " ".join((w.S["fault"].title + ".", *w.S["fault"].lines))
# In place of "That is all there is to it" for whoever has not taken the balloon out: skipped it, or PhotoCraft could not show it.
MEANWHILE = "While the AI is on its way", "Small things in plain places, such as a sky, can be removed without it. People and busy places need it. Its first part will be here in {soon}."


def setup_of(ws: Any) -> Any | None:
    """The companion's own Setup (``Service.setup``), or None where there is none: a stand-in of a test, the private build."""
    from .setup_run import Setup

    found = getattr(getattr(getattr(ws, "bar", None), "service", None), "setup", None)
    return found if isinstance(found, Setup) else None


def follow(ws: Any, pc: dict) -> None:
    """Called at the beginning of every layout, also while PhotoCraft asks something: what the setup and the lesson have to know."""
    _guarded(ws, "follow", pc)


def offer(ws: Any, *, calm: bool) -> None:
    """Called at every layout, on Tk's thread: ``ws.guide`` is made, kept or dropped here. ``calm``: no job runs, no results wait,
    and the tool's computer answers."""
    _guarded(ws, "offer", calm)


def open_card(ws: Any, page: str = "") -> None:
    """The person asked for it: Settings, the Computer bar's second line, its menu. ``page``: one of Setup's pages."""
    _guarded(ws, "open", page)


def build(card: Any) -> Any:
    """``panel:guide`` for ``Card``: draws the screen into ``card.body`` and returns its refresh."""
    keeper = _keeper(card.ws)
    return keeper.build(card) if keeper is not None and keeper.view is not None else lambda: None


def close(card: Any) -> None:
    """The cross, or Esc on it."""
    keeper = _keeper(card.ws)
    if keeper is None or keeper.drawn is None:
        card.ws._drop("guide")
    else:
        keeper.drawn.escape()


def has_to_come(ws: Any) -> bool:
    """The person has opened the card, or it leads them: in a small window it then covers PhotoCraft's panels sooner than to wait. So does
    the one that comes right after a lesson, with the button that opens a photo of theirs. It is taller than those before it, and somebody
    with larger letters who had just pressed Keep saw no card at all."""
    keeper = _keeper(ws)
    if keeper is None:
        return False
    lesson, view = keeper.lesson, keeper.view
    return bool(keeper.setup.opened or (lesson.run is not None and not keeper.setup.scene.own_photo)
                or (view is not None and view.key in ("waiting", "own") and lesson.over))


def leads(ws: Any) -> bool:
    """The first removal is under way: it sets PhotoCraft's view itself. While it waits in its own tab, a photo of the person's has room
    made for it as always."""
    keeper = _keeper(ws)
    if keeper is None:
        return False
    lesson = keeper.lesson
    return lesson.opening or lesson.leaving or (lesson.run is not None and is_sample(ws.bar.watcher.snapshot().get("document")))


def ring(ws: Any) -> tuple[str, bool]:
    """(the button the lesson points to: "add", "go", "keep" or "", whether it shines now)."""
    keeper = _keeper(ws)
    return keeper.ring() if keeper is not None else ("", False)


def bar_line(ws: Any) -> str:
    """The Computer bar's second line while a setup is open, "" for its usual one. It belongs to the engine on this computer."""
    keeper = _keeper(ws)
    return keeper.setup.bar_line() if keeper is not None else ""


def tour_is_due(ws: Any) -> bool:
    """Whether the first result has just been kept in a photo of the person's own: its line (canvas_save.kept) offers the pages
    about the other tools, this once."""
    keeper = _keeper(ws)
    return keeper is not None and keeper.tour_is_due()


def tour(ws: Any) -> None:
    """Show me the other tools, on that line."""
    keeper = _keeper(ws)
    if keeper is not None:
        keeper.answer("tools", "")


def _keeper(ws: Any) -> Keeper | None:
    setup = setup_of(ws)
    if setup is None:
        return None
    found = getattr(ws, "_setup_card", None)
    if found is None or found.setup is not setup:
        found = ws._setup_card = Keeper(ws, setup)
    return found


def _guarded(ws: Any, name: str, *args: Any) -> None:
    """The bars matter more than this card: an error here is written down, and the card goes and comes anew."""
    keeper = _keeper(ws)
    if keeper is None:
        return
    try:
        getattr(keeper, name)(*args)
    except Exception as err:  # noqa: BLE001 - see above
        keeper.failed(name, err)
        ws._drop("guide")


class Keeper:
    """What outlives the card: the lesson, the last look, and the words that wait for their moment. One for each workspace; on Tk's
    thread, but for ``_look``."""

    def __init__(self, ws: Any, setup: Any) -> None:
        self.ws, self.setup, self.lesson = ws, setup, Lesson(ws, setup)
        self.view: Any = None  # what the card shows now
        self.drawn: setup_draw.Drawn | None = None
        self.picture: tk.Label | None = None  # above the words on the pages about the other tools
        self.page = 0  # of those
        self.words: list[str] = []  # notices that wait until they can be seen
        self._press_more: Any = None  # the one that says "Press + More", as long as it is there
        self.asking = False  # Windows' folder window is open, and hangs on the card
        self._scene: tuple | None = None  # what Setup was told last
        self._asks = self._answered = 0  # the looks asked for, and the last one that is over
        self._heard = float("-inf")  # when PhotoCraft answered last
        self._trace, self._still = None, time.monotonic()  # what the person was at, and since when nothing of it has changed
        self._kept = 0  # the last job whose result was kept: each is looked at once, by the picture that is in front then
        self.tour = False  # the pages about the other tools are due, on the line about the first result of the person's own
        self._said: set[str] = set()  # the errors written down
        setup.on_change = lambda: ws.bar.call_soon(ws.sync)
        setup.on_asked = lambda: ws.bar.call_soon(self._given_away)
        setup.on_action = self.answer
        setup.ask_folder = self._ask_folder
        self._wake = threading.Event()
        threading.Thread(target=self._look, name="Roodini setup card", daemon=True).start()
        self._ask()

    # ---- the looks ----------------------------------------------------------------------------------------------------------------

    def _look(self) -> None:
        """On a thread of its own: one look for every change that Setup has to know at once. Its own looks are a second apart."""
        while True:
            self._wake.wait()
            self._wake.clear()
            asks = self._asks
            try:
                self.setup.look()
            except Exception as err:  # noqa: BLE001 - the next change asks again
                self.failed("look", err)
            self._answered = asks
            self.ws.bar.call_soon(self.ws.sync)

    def _ask(self) -> None:
        self._asks += 1
        self._wake.set()

    def follow(self, pc: dict) -> None:
        ws, scene, now = self.ws, self.setup.scene, time.monotonic()
        connected = bool(pc.get("connected")) and not pc.get("waiting")
        if connected:
            self._heard = now
        elif now - self._heard < SILENT:
            return  # it is busy with something of its own: one look without an answer is no reason to go
        job, front = ws.bar.service.state.snapshot(), pc.get("document")
        scene.connected, scene.dialog = connected, (pc.get("chrome") or {}).get("dialog") is True
        scene.busy, scene.starts = ws._job_view(job) is not None, getattr(ws.bar.service, "engine", "") == "starting"
        said = self.lesson.look(pc, job)
        # The first removal goes on under a card that the person has opened, and is there again when they close it: its own foot tells
        # them to click the Computer bar.
        scene.step = said if scene.busy or not self.setup.opened else ""
        scene.sample, scene.own_photo = self.lesson.usable, bool(front) and not is_sample(front)
        labels = job.get("variationLabels") or ()
        scene.patched = scene.busy and job.get("state") != "running" and bool(labels) and set(labels) == {SHORT[TEXTURE_REMOVAL]}
        self._first_of_her_own(job, scene.own_photo)
        trace = pc.get("stamp"), pc.get("selectionKey"), pc.get("documentKey"), ws.mode, job.get("serial"), job.get("state")
        if trace != self._trace or ws.bar.tether.down(1, 2) is True or ws.pending or pc.get("menuOpen") or is_pick(ws, job) or self._types():
            self._trace, self._still = trace, now
        told = (scene.connected, scene.dialog, scene.busy, scene.starts, scene.step, scene.own_photo, scene.sample, scene.patched, tuple(scene.blanks.items()))
        if told != self._scene:
            self._scene = told
            self._ask()

    def _types(self) -> bool:
        """The person writes, or has begun to: what they want to have made stands in a field."""
        ws = self.ws
        try:
            field = ws.bar.root.focus_get()
        except (KeyError, tk.TclError):  # a list that is open
            return True
        words = ws.drafts.get(ws.mode)
        return (field is not None and field.winfo_class() in FIELDS) or bool(words is not None and words.get().strip())

    def _first_of_her_own(self, job: dict, own_photo: bool) -> None:
        """The first result that was kept in a photo of the person's own: they have done it, and the line about it offers to show them the
        rest. Nobody has to learn it on the sample any more, not on another evening either."""
        wish, serial = self.setup.wish, job.get("serial", 0)
        if job.get("ended") not in KEPT or serial == self._kept:
            return
        self._kept = serial  # one that was kept in the sample is over, and says nothing about the photo that is opened next
        if wish is None or not wish.made or not own_photo:
            return
        first = next((task for task in LESSONS if not wish.lesson.get(task)), "")
        if self.lesson.run is not None or first:
            self.lesson.skip(first)
        if not wish.lesson.get("own"):
            self.setup.lesson("own", "done")
            self.tour = True

    def tour_is_due(self) -> bool:
        ws = self.ws
        front = ws.bar.watcher.snapshot().get("document")
        self._first_of_her_own(ws.bar.service.state.snapshot(), bool(front) and not is_sample(front))
        due, self.tour = self.tour, False
        return due

    # ---- the card -----------------------------------------------------------------------------------------------------------------

    def offer(self, calm: bool) -> None:
        ws = self.ws
        self._go_on()
        self.view = self._shown(self.setup.view())
        if self.view is not None:
            first = self.view.key in letters.FIRST
            asks, keys = letters.offer(ws) if first else (), "\n".join(filter(None, (letters.by_keys(ws), letters.theirs(ws)))) if first else ""
            if (self.view.letters, self.view.keys) != (asks, keys):
                self.view = replace(self.view, letters=asks, keys=keys)
        if self.view is None:
            ws._retire("guide", unseen=True)
        elif ws.guide is None:
            ws.guide = Card(ws, "panel:guide", build)
            ws.last_layout = None
        self._tell()

    def _shown(self, view: Any) -> Any:
        """The screen for this moment, None for no card."""
        lesson, scene = self.lesson, self.setup.scene
        if lesson.leaving:
            return None
        if lesson.choosing or self.asking or lesson.opening or self._answered != self._asks:
            return self.view  # a window hangs on it, or it is about to change
        if view is None:
            return None
        if view.key.startswith(("sky.", "person.")):
            if scene.own_photo and view.main is not None and view.key.endswith((".other_picture", ".closed")):
                view = replace(view, main=None, more=(view.main, *view.more))  # no bright button that calls them away from their own photo
            return view if lesson.run is not None and view.key == scene.step else self.view  # a task begins, or has just ended
        if lesson.run is not None and not self.setup.opened and view.key in BETWEEN:
            return self.view if scene.step else None  # Setup has not noted yet that a task has begun
        if view.key == "waiting" and (self.setup.wish is None or self.setup.wish.lesson.get("sky") != "done"):
            title, line = MEANWHILE
            return replace(view, title=title, lines=[line.format(soon=self.setup.until("small")), *view.lines[1:]], tones=("",) * len(view.lines))
        if view.key == "tools":  # each page is a screen of its own, so that the second click of a double click is not for the next one
            last = {"main": view.more[0], "more": ()} if self.page == len(w.TOOLS) - 1 else {}  # nothing comes next: the bright button closes the card
            return replace(view, key=f"tools.{self.page}", **last)
        return view

    def _go_on(self) -> None:
        """Begin the task of the lesson that is due."""
        lesson, setup, view = self.lesson, self.setup, self.setup.view()
        wish, scene = setup.wish, setup.scene
        if (lesson.run is not None or lesson.opening or lesson.leaving or lesson.choosing or self.asking or wish is None or not setup.host.ours
                or not scene.sample or not scene.connected or scene.dialog or scene.busy or self.ws.side is not None or self.ws.pending
                or self._answered != self._asks or time.monotonic() < lesson.not_before):
            return
        begun = next((t for t in LESSONS if wish.lesson.get(t) == "going" and t not in lesson.over), "")
        if begun:
            lesson.take_up(begun)
        elif view is not None and view.key == "sky.paint" and "sky" not in lesson.over:
            lesson.open("sky")
        elif "person" not in lesson.over and time.monotonic() - self._still >= STILL and (
                (view is not None and view.key == "person.paint") or (lesson.whole and _works(wish, "small"))):
            lesson.open("person")

    def build(self, card: Any) -> Any:
        self.picture = tk.Label(card.body, bg=BG, bd=0)
        self.drawn = setup_draw.draw(card.body, self.view, self._act, width=setup_draw.CARD)
        self.drawn.frame.pack(side="bottom")

        def refresh() -> None:
            if self.view is not None:
                self._show_tool()
                self.drawn.update(self.view)

        refresh()
        return refresh

    def _act(self, action: str, part: str) -> None:
        if not letters.pressed(self.ws, action):
            self.setup.act(action, part)

    def _show_tool(self) -> None:
        """The pages about the other tools have a picture above their words."""
        name = PICTURES.get(self.view.title, "") if self.view.key.startswith("tools.") else ""
        if name == getattr(self.picture, "shows", ""):
            return
        self.picture.shows = name
        if not name:
            self.picture.pack_forget()
            return
        with Image.open(howto.picture(name)) as im:
            wide = px(setup_draw.CARD)
            self.picture.image = ui.photo(im.convert("RGB").resize((wide, round(im.height * wide / im.width)), Image.LANCZOS))
        self.picture.configure(image=self.picture.image)
        self.picture.pack(side="top")

    def ring(self) -> tuple[str, bool]:
        lesson_shows = self.view is not None and self.view.key.startswith(("sky.", "person."))
        return self.lesson.points() if lesson_shows else ("", False)

    # ---- what is pressed ------------------------------------------------------------------------------------------------------------

    def open(self, page: str) -> None:
        ws = self.ws
        if not self.setup.offered:
            ws.panel("engine")  # this profile works on another computer as a whole
            return
        why = ws.not_now()
        if why:
            ws.notice(why)
            return
        if ws.side is not None:
            ws.panel(None)
        self.setup.open(page)
        ws.keys.setup_asked()

    def answer(self, action: str, part: str) -> bool:
        """The buttons that Setup leaves to the window that shows them (setup_run.LESSON_ACTIONS)."""
        lesson, (task, _, step) = self.lesson, (self.view.key if self.view is not None else "").partition(".")
        do = {
            "show": lambda: lesson.show_me(step), "skip": lambda: lesson.skip(task if task in LESSONS else ""), "restart": lesson.restart,
            "go": lesson.go, "sample": lesson.bring_sample, "activate": lesson.activate, "remove_tool": lesson.back_to_remove,
            "own": lesson.own_photo, "demo": lesson.demo, "tools": lambda: self._turn(0), "next": lambda: self._turn(self.page + 1),
            "computer": lambda: self.ws.panel("engine"), "paid": lambda: self.ws.panel("cloud"), "start_engine": lambda: canvas_start.start_engine(self.ws),
        }.get(action)
        if do is None:
            return False
        try:
            do()
        except Exception as err:  # noqa: BLE001 - every press ends in something one can see
            self.failed(action, err)
            self.ws.notice(DID_NOT_WORK)
        return True

    def _turn(self, page: int) -> None:
        """The pages about the other tools, one after the other. The card is closed after the last one."""
        if page >= len(w.TOOLS):
            self.setup.act("close")
            return
        self.page, (tool, does) = page, w.TOOLS[page]
        self.setup.scene.blanks = {**self.setup.scene.blanks, "tool": tool, "does": does}
        self.setup.open("tools")

    def _ask_folder(self, title: str, begin: str) -> str:
        from tkinter import filedialog

        card, self.asking = self.ws.guide, True
        try:
            return filedialog.askdirectory(title=title, mustexist=True, **({"parent": card.window} if card is not None else {}),
                                           **({"initialdir": begin} if begin else {})) or ""
        finally:
            self.asking = False

    def _given_away(self) -> None:
        """Another window of Roodini shows the setup from now on."""
        self.setup.opened = False
        self._ask()

    # ---- beside the bar -------------------------------------------------------------------------------------------------------------

    def _tell(self) -> None:
        """A notice that is due, and the card for another computer or a paid service that was chosen before PhotoCraft was there. Only
        while nothing else is to be read, and PhotoCraft is what the person looks at: a notice does not stay."""
        ws, setup, scene = self.ws, self.setup, self.setup.scene
        if self._press_more is not None and not scene.patched:  # those results were discarded, and there is no + More to press any longer
            if ws.toast is self._press_more:
                ws.notice("")
            self._press_more = None
        while self.view is None and (due := setup.notice()):  # whoever was away reads that all of it is there, and not each part first
            self.words = [due] if due == w.ONCE["all"] else [*self.words, due]
        if ws.side is not None or ws.toast is not None or scene.dialog or self.lesson.run is not None or self.lesson.opening:
            return
        if not scene.busy:
            way = setup.next_card()
            if way:
                ws.panel({"computer": "engine", "paid": "cloud"}[way])
                return
        words, more = self.words[0] if self.words else "", w.ONCE["more"]
        if not words or self.view is not None or (scene.busy and words != more) or not self._looked_at():
            return
        if words == more and (not scene.patched or ws.bar.service.results_wait_for_people()):
            words = w.ONCE["small"]  # those results have gone meanwhile, or this part does no better with something that large
        if words == w.ONCE["small"]:
            words = setup.small_is_here()
        del self.words[0]
        ws.notice(words, tone="warn" if words == w.ONCE["needs"] else "ok")
        self._press_more = ws.toast if words == more else None

    def _looked_at(self) -> bool:
        tether = self.ws.bar.tether
        return tether.available is not True or tether.front() in ("photocraft", "roodini")

    def failed(self, what: str, err: Exception) -> None:
        """For the log, each once."""
        said = f"{what}: {type(err).__name__}: {err}"
        if said not in self._said:
            self._said.add(said)
            self.ws.bar.service.app.log.warning("the setup's card: %s", said, exc_info=err)


def _works(wish: Any, part: str) -> bool:
    """A model of this part has proven itself, and nobody has taken it off since."""
    return any((wish.proven.get(m) or {}).get("ok") for m in PARTS[part] if m in wish.items())
