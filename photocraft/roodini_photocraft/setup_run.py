# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The setup at work: one ``Setup`` in each process that can show it (the window before PhotoCraft, the companion, the small
window). It looks, keeps the wish, queues what is missing and answers every button.

**Threads.** Everything happens on one thread of Setup's own: the presses one after the other, and a look every second while the setup
is shown, every four seconds while it is not. ``view``, ``bar_line`` and ``until`` answer from the last look and wait for nothing, so
Tk may call them at any time. ``look`` may also be called by the owner, on any thread but Tk's. What a press has to wait for (another
window that lets go, a folder on a drive that sleeps) comes before it takes the lock, so nobody else waits with it. What takes longer
than a moment (asking the computer, reading every file, taking the engine off) runs beside it and tells the next look what it found.

**What it never does:** load a byte before "Set it up" was pressed; touch the internet by itself; touch a ComfyUI that is not Roodini's.
An exception never ends in silence: it becomes a screen."""

from __future__ import annotations

import ctypes
import errno
import hashlib
import os
import queue
import re
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from roodini import (
    catalog,
    comfy_setup,
    computer,
    downloads,
    engine_doctor,
    engine_removal,
    hardware,
    setup_plan,
    setup_state,
    uninstall_plan,
)
from roodini.config import ENGINE_FOLDER, comfy_layout, engine_state
from roodini.log import redact
from roodini.server import strip_ansi
from roodini.setup_plan import GB, PART_OF, PARTS, THEIRS, Drive, Facts, Proposal, room
from roodini.setup_state import ENGINE, SMALL, Host, Item, Looks, Wish, press, standing
from roodini.shared_files import held, hold, read_json

from . import brand, gimp_side, photocraft_files, places, setup_view
from . import setup_words as w
from .setup_view import OTHER_WAYS, View, fill, human, join

# Buttons whose own window answers them, through ``Setup.on_action``: the window before PhotoCraft, and the lesson in it.
WINDOW_ACTIONS = ("photocraft", "pc_page", "pc_update", "pc_alone", "find")
LESSON_ACTIONS = ("show", "skip", "restart", "go", "sample", "activate", "remove_tool", "own", "demo", "tools", "next",
                  "start_engine")
# Every other button of setup_words is answered here.
ACTIONS = (
    "start", "place", "folder", "use", "ways", "what", "theirs", "back", "service", "pause", "go_on", "now", "again",
    "retest", "get", "more", "first", "redo", "repair", "other_build", "remove", "without", "no_card", "off", "off_yes",
    "check", "stop", "computer", "paid", "runtime", "nvidia", "sac", "browser", "storage", "open_folder", "release",
    "comfy_page", "guide", "details", "later", "hide", "close", "link",
)
# Those that only turn a page or open one elsewhere. Every other one writes the wish, and only the window that shows the setup may.
READS = ("place", "folder", "use", "ways", "what", "theirs", "back", "service", "off", "stop", "nvidia", "sac", "browser", "storage", "open_folder", "release", "comfy_page",
         "guide", "details", "later", "hide", "close", "link")
# Those that mean one of the parts, so they need an engine that is there or wanted.
OF_A_PART = ("again", "retest", "get", "first", "remove", "without", "check", "off_yes", "repair", "redo", "other_build", "no_card", "pause", "go_on", "now")
PAGES = {  # what a button opens in the browser, or in Windows' settings
    "nvidia": "https://www.nvidia.com/en-us/drivers/",
    "sac": "https://support.microsoft.com/en-us/topic/what-is-smart-app-control-285ea03d-fa88-4d56-882e-6698afdb7003",
    "browser": "http://www.msftconnecttest.com/redirect",  # Windows' own address for a network's sign-in page
    "storage": "ms-settings:storagesense",
    "release": "https://github.com/Omegadarling/Roodini/releases/latest",
    "comfy_page": "https://www.comfy.org/download",
}
LINKS = {  # "What gets installed": the page of each thing, and of its license; those of the parts stand in the catalog
    "photocraft": ("https://github.com/storytold/photocraft", "https://github.com/storytold/photocraft/blob/main/LICENSE-MIT"),
    ENGINE: ("https://github.com/Comfy-Org/ComfyUI", "https://github.com/Comfy-Org/ComfyUI/blob/master/LICENSE"),
    "add-ons": ("https://github.com/Acly/comfyui-inpaint-nodes", "https://github.com/Acly/comfyui-inpaint-nodes/blob/main/LICENSE"),
    "unpacker": ("https://github.com/ip7z/7zip", "https://www.7-zip.org/license.txt"),
    "runtime": ("https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist", "https://visualstudio.microsoft.com/license-terms/vs2026-ga-visualcpp-v14-redist-runtime/"),
    "python": ("https://www.python.org/", "https://docs.python.org/3/license.html"),
}
UNPACKER_BYTES = 600_064  # 7zr.exe, which only Windows 10 needs
# Microsoft's runtime. The address is pinned; the name of its folder looks like the file's SHA-256, but only the signature decides.
RUNTIME = ("https://download.visualstudio.microsoft.com/download/pr/c5d455ba-0384-409f-a5c4-c8faba4b0205/"
           "7ACA0477C32519E54D888102ECF02495C8C05F83D61858A73BF75958DDC29835/VC_redist.x64.exe")
RUNTIME_BYTES, RUNTIME_SIGNER = 18_863_152, "Microsoft Corporation"
# The worker's words for its steps, and the ones a row knows (GIMP's Roodini shows the worker's own).
STEPS = {"downloading": "loading", "loading": "loading", "verifying": "checking", "checking": "checking", "unpacking": "unpacking", "nodes": "parts", "packages": "parts",
         "parts": "parts", "installing": "parts", "trying": "trying", setup_state.ASIDE: setup_view.ASIDE}
SHOWN, RESTING, IDLE = 1.0, 4.0, 60.0  # seconds between two looks: a screen is shown, something is on its way, all is over
TICK = 0.5  # and between two glances at the queue of presses
RETRY = 5.0  # seconds until a press that a full drive or a held file has stopped is tried again
SLOW = 8.0  # seconds for one small removal from which the first notice says how long it takes
PATIENT = 15.0  # seconds a graphics card has to answer when it did not in the first three: many a laptop's card sleeps
A_MINUTE, LITTLE_WHILE, OVERDUE = "about a minute", "a little while", 75.0  # so many seconds the first of them is true
LOG_LINES = 200
LESSONS = ("sky", "person", "own")
BEFORE = 1.0  # in ``Wish.got``: a part that lay in the person's own ComfyUI before Roodini came
AGAIN = "again"  # in the engine's state file: it works, and is to be tested once more (setup_state.there)
ABOUT_THE_CARD = ("card", "memory", "slow")  # of ``Wish.not_planned``: what the engine's own test can change
# The pages that have something to say before "Set it up", on the card of an artist who came before the setup, and afterwards.
ASKING, ADOPTING = ("ways", "place", "what", THEIRS, "gone", "fault"), ("what", "service", "off", "gone", "fault")
RUNNING = ("ways", "what", THEIRS, "service", "off", "check", "checked", "tools", "more_now", "fault")


@dataclass
class Scene:
    """What only the window that shows the setup can know. Its owner fills it in before each ``look``."""

    connected: bool = True
    dialog: bool = False  # PhotoCraft asks something itself
    busy: bool = False  # a job runs or results wait
    step: str = ""  # first_lesson.step: "sky.paint" ...
    own_photo: bool = False
    sample: bool = False  # the sample picture can be shown
    local: bool | None = None  # one of the tools works on this computer; None: Setup reads it from the routes
    hold: bool = False  # nothing is queued yet: PhotoCraft's own download comes first, and Roodini has to be in its place
    patched: bool = False  # results made without AI wait on the card: + More would try the same spot
    asleep: bool = False  # tools are still to be tried, but the engine does not run and nobody may start it (try_out)
    starts: bool = False  # the engine is starting
    blanks: dict = field(default_factory=dict)  # words only the owner knows: {step}, {tool}, {old} ...


@dataclass
class _Question:
    """The one question before "Set it up": what was chosen on its pages so far. Nothing of it is stored."""

    way: str = "here"
    place: str = ""  # a folder the person chose
    no: tuple[str, dict[str, str]] = ("", {})  # why the last one cannot work
    anyway: bool = False  # Smart App Control is on, and it is to be tried here all the same


@dataclass
class _Check:
    """"Check everything": the files, then the engine's own test, then every tool's."""

    phase: str = "files"  # files, engine, tools
    read: int = 0
    total: int = 1
    stop: threading.Event = field(default_factory=threading.Event)


class _Speed:
    """Bytes a second over the last minute, told in steps of five seconds, and how long nothing has come."""

    def __init__(self) -> None:
        self.rate = 0.0
        self._seen: deque[tuple[float, int]] = deque()
        self._have = -1
        self._told, self._moved = float("-inf"), time.monotonic()

    def note(self, have: int, state: str) -> None:
        """``state``: loading, waiting (for the line, a full drive ...) or "" (nothing is to load right now)."""
        now = time.monotonic()
        if have != self._have or not state:
            self._moved = now
        if state != "loading" or have < self._have:
            self._seen.clear()  # a pause says nothing about the line, and neither does putting the engine in place
        self._have = have
        if state != "loading":
            return
        self._seen.append((now, have))
        while len(self._seen) > 2 and now - self._seen[1][0] > 60:
            self._seen.popleft()
        since, before = self._seen[0]
        if now - since >= 5 and now - self._told >= 5:
            self.rate, self._told = (have - before) / (now - since), now

    @property
    def quiet(self) -> float:
        return time.monotonic() - self._moved


class Setup:
    """One per process. Everything that waits for the computer runs on a thread of its own; ``view`` is ready at once."""

    def __init__(self, app: Any, profile: Path, *, window: bool = False) -> None:
        self.app, self.profile, self.window = app, Path(profile), window
        self.base: Path = app.paths.base
        self.host = Host(self.base)
        self.wish: Wish | None = Wish.load(self.base)
        self.scene = Scene(connected=not window)
        self.opened = False  # the person opened the card
        self.on_change: Callable[[], None] = lambda: None  # a new view is ready (called on Setup's thread)
        self.on_action: Callable[[str, str], bool] = lambda _action, _part: False  # WINDOW_ACTIONS, LESSON_ACTIONS; computer, paid, close
        self.on_asked: Callable[[], None] = lambda: None  # another window shows the setup from now on (Setup's thread): close this one
        self.ask_folder: Callable[[str, str], str] = _ask_folder  # (title, where to begin) -> a folder or ""; on Tk's thread
        self._lock = threading.RLock()  # one look or one press at a time; never taken on Tk's thread, never held while something waits
        self._starting, self._hosting = threading.Lock(), threading.Lock()
        self._jobs: queue.Queue[tuple[Callable[..., None], Callable[[], Any] | None]] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._closing = False  # nothing new is begun any more
        self._left = False
        self._stands = False  # the engine on this computer waits for a press of Start (``_power``)
        self._here = False  # this window shows the setup, and has read what the one before it wrote
        self._unsaved = False  # a look has changed the wish, and could not store it
        self._enough: str | None = None  # the ComfyUI folder in which nothing is missing: its drive is left alone until somebody asks
        self._given = 0.0  # until then the lock is not asked for again: somebody else has just got it
        self._looks = Looks()
        self._looked = float("-inf")
        self._misses = 0  # looks in a row that failed
        self._gave_add_ons = False
        # what was seen last
        self._view: View | None = None
        self._bar = ""
        self._seen: setup_view.Look | None = None
        self._minute: dict[str, float] = {}  # part: since when it is said to come in about a minute
        self._load = 0  # bytes: the sum of the sizes in "What gets installed"
        self._speed = _Speed()
        # what the person has opened and chosen
        self._page, self._back = "", []
        self._question: _Question | None = None
        self._note, self._log = "", ()
        self._stayed: dict[str, str] = {}  # why a part could not be deleted: said until the card is closed or something else is pressed
        self._shown = ""  # the screen a press came from
        # a press that did not work
        self._again: list[tuple[Callable[..., None], Callable[[], Any] | None]] = []
        self._again_at = 0.0  # when it is tried once more by itself; 0: only when she says so
        self._fault = ""  # the screen meanwhile: room, file_held
        self._trace: tuple[str, ...] = ()
        # what was asked on the side
        self._facts: Facts | None = None
        self._old_photocraft = False
        self._found: engine_doctor.Found | None = None  # somebody's own ComfyUI
        self._sort: str | None = None  # computer.system()
        self._asked: dict[str, float] = {}  # question: when it was asked last
        self._asking: set[str] = set()
        self._driver: tuple[int, int] | None = None
        self._tried_driver: tuple[int, int] | None = None
        self._old_driver = False  # the engine waits for a newer one
        self._tried_runtime = False  # Microsoft's runtime came by itself, or needs a restart first
        # what takes a while
        self._progress: float | None = None
        self._checking: _Check | None = None
        self._removing = False
        self._removed = engine_removal.Removed()
        # what the engine's own test has changed, and what is to be told
        self._more: tuple[str, ...] = ()
        self._ready: set[str] | None = None
        self._came_back = 0.0  # when this window took up a setup of another evening, until that is said
        self._notices: deque[str] = deque()
        # the two lists that come with Roodini
        self._shipped: list | None = None
        self._list: comfy_setup.SetupManifest | None = None

    # ================================================== for its owner ==================================================

    @property
    def offered(self) -> bool:
        """"Set up Roodini" has a place in Settings. Not where this profile works on another computer as a whole."""
        return not self.app.settings.remote_fibo

    def start(self, wait: float = 5.0) -> bool:
        """Show the setup from now on. False: another window of Roodini does (it is asked to let go for ``wait`` seconds, so not on Tk's
        thread). Either way Setup looks by itself from now on, until ``leave``."""
        self._closing = self._left = False
        ours = self._take_host(wait) if self.offered else False
        self._go()
        return ours

    def leave(self) -> None:
        """This window closes: another one may show the setup now. What was pressed until now is still done, for three seconds at most."""
        self._closing, end = True, time.monotonic() + 3.0
        if self._checking is not None:
            self._checking.stop.set()
        other = self._thread is not None and self._thread is not threading.current_thread()
        while other and self._jobs.unfinished_tasks and self._thread.is_alive() and time.monotonic() < end:
            time.sleep(0.01)
        self._left = True
        self._jobs.put((lambda: None, None))
        if other:
            self._thread.join(max(0.1, end - time.monotonic()))
        self.host.leave()
        self._here = False
        while True:  # what was not done by now is not done later either
            try:
                self._jobs.get_nowait()
            except queue.Empty:
                break
            self._jobs.task_done()

    def look(self) -> None:
        """One look at everything, never on the Tk thread. Queues what is missing and wakes the worker."""
        if self._again_at and time.monotonic() >= self._again_at:
            self._once_more()
        with self._lock:
            try:
                view, bar = self._see()
                self._misses = 0
            except Exception as err:  # noqa: BLE001 - the next look may do better; three in a row are a reason
                self._misses += 1
                self._keep_trace("a look failed", err)
                view, bar = self._view, self._bar
                if view is None and self.window:  # it takes None for "nothing to ask" and goes on
                    view = setup_view.view(None, replace(self._scene_look(True), due=True, looking=True))
                if self._misses >= 3 and (self.window or self.opened or self._would_open()):
                    self._fault = _goes_on_with(err)
                    view = self._say_why(setup_view.view(None, replace(self._scene_look(True), page="fault")))
            changed = view != self._view or bar != self._bar
            self._view, self._bar, self._looked = view, bar, time.monotonic()
        if changed:
            self.on_change()

    def view(self) -> View | None:
        """The screen of the last look. None: there is nothing to show or to ask."""
        return self._view

    def bar_line(self) -> str:
        """The second line of the Computer bar, "" for its usual one."""
        return self._bar

    def act(self, action: str, part: str = "") -> None:
        """A button was pressed, on Tk's thread. Returns at once; only Windows' folder window is waited for."""
        shown = self._view.key if self._view else ""
        if action == "close" and shown.startswith(("sky.", "person.")):
            action = "skip"
        if action in WINDOW_ACTIONS or action in LESSON_ACTIONS:
            self.on_action(action, part)
            return
        choices = self._view.choices if self._view else ()
        if action == "use" and choices and part not in [c[0] for c in choices]:
            part = next((c[0] for c in choices if c[3]), "")  # the one that has the dot
        # Nothing was found: "I already have ComfyUI" begins with the question where it is.
        to_find = self._found is None and (action == "theirs" or (action == "use" and shown == "ways" and part == THEIRS))
        if action == "folder" or to_find:
            hers = shown == THEIRS or to_find
            part = self.ask_folder(w.S[THEIRS if hers else "place"].title, self._found.path if hers and self._found else "")
            if not part:
                return
            action, shown = "folder", THEIRS if hers else shown
        if action == "close" and shown == "intel_mac" and self.window:
            action, part = "use", "none"  # "Go on without AI"
        self._pressed(action, part, shown)
        if action == "close" and self.window:
            self.on_action("close", "")
        elif not self.window and (action in ("computer", "paid") or (action == "use" and shown == "ways" and part in ("computer", "paid"))):
            self.on_action(part or action, "")

    def open(self, page: str = "") -> None:
        """The person opened the card (Settings, the Computer bar), on ``page`` or where it stands."""

        def do() -> None:
            self._turn_to(page)
            self.opened, self._back = True, []

        self._do(do)

    def due(self) -> bool:
        """At the companion's start: something to show without being asked."""
        wish = self.wish
        if not self.offered:
            return False
        if wish is None or not wish.made:
            return not (wish and wish.hidden) and self._used_here() and self._lacks()
        return wish.way in ("here", THEIRS) and not wish.finished and not wish.hidden

    def _would_open(self) -> bool:
        try:
            return self.due()
        except OSError:
            return False

    def missing(self) -> bool:
        """Parts are wanted that are not here yet, and nobody paused: the small window has something to do."""
        wish = self.wish
        if not wish or not wish.made or wish.paused or wish.finished or wish.way not in ("here", THEIRS):
            return False
        try:
            return any(i.state not in ("done", "removed") for i in standing(wish, self.base, self._entries(), self._comfy_dir(wish)))
        except OSError:
            return True

    def until(self, part: str) -> str:
        """When ``part`` is here: "about 15 minutes", "a while"."""
        look = self._seen
        if look is None:
            return "a while"
        seconds = setup_view.until(part, look)
        if seconds is not None and all(i.part != part for i in look.items):  # nobody has asked for it yet
            seconds = seconds + look.sizes.get(part, 0) / look.rate if look.rate > 0 else None
        said = f"about {setup_plan.say(seconds)}" if seconds is not None else "a while"
        if said != A_MINUTE:
            self._minute.pop(part, None)
            return said
        # It stood there for more than a minute, twice, in one waiting.
        return said if time.monotonic() - self._minute.setdefault(part, time.monotonic()) < OVERDUE else LITTLE_WHILE

    def on_its_way(self, part: str) -> str:
        """How it stands with a ``part`` that is wanted and not here yet, as the last look saw it: "coming" while this setup
        is getting it, "paused", "needs" where nothing goes on without the person, "" for any other part."""
        wish, look = self.wish, self._seen
        if look is None or wish is None or not wish.made or wish.finished or wish.way not in ("here", THEIRS):
            return ""
        item = next((i for i in look.items if i.part == part and i.state not in ("done", "removed")), None)
        if item is None:
            return ""
        if wish.paused:
            return "paused"
        kind, _key, about = setup_view.trouble(wish, look)
        # Another part that could not be loaded does not keep this one. The engine does, and so does what only she can end.
        held = kind == "hard" and (about is None or about.part in (part, setup_view.ENGINE) or about.state != "failed")
        return "needs" if held or item.state == "failed" else "coming"

    def size(self, part: str) -> str:
        """What loading ``part`` takes: "6.5 GB"."""
        return human(self._bytes_of(self._model(part)))

    def beginner(self) -> bool:
        """A lesson runs, or parts are still on their way: notes that only confuse then stay away."""
        wish = self.wish
        return wish is not None and ("going" in wish.lesson.values() or (wish.made > 0 and not wish.finished and wish.way in ("here", THEIRS)))

    def untested(self) -> list[str]:
        """The models that are here and that nobody has tried on this computer yet, in their order (for try_out). None while the engine
        is put in place, tested itself or taken off: whoever started it then would hold its files."""
        wish, look = self.wish, self._seen
        if not wish or not wish.made or look is None or not self.host.ours or self._removing:
            return []
        here = {i.part for i in look.items if i.state == "done"}
        return [m for part in PARTS if part in here and ENGINE in here for m in PARTS[part] if m in wish.models and m not in wish.proven]

    def worked(self, model_id: str, seconds: float) -> None:
        """A job of the person's own used this model on this computer and came back well."""
        wish = self.wish
        if wish and model_id in wish.models and not (wish.proven.get(model_id) or {}).get("ok"):
            self.tried(model_id, {"ok": True, "seconds": seconds, "why": ""})

    def tried(self, model_id: str, found: dict[str, Any]) -> None:
        """What the test of a tool said: ``{"ok", "seconds", "why"}`` (try_out.run)."""
        self._change(lambda wish: wish.proven.__setitem__(model_id, {**found, "at": time.time()}))

    def lesson(self, task: str, state: str) -> None:
        """Note where a lesson stands: ``sky``, ``person`` or ``own``; going, kept, done, skipped."""
        self._change(lambda wish: wish.lesson.__setitem__(task, state))

    def once(self, key: str) -> bool:
        """True the first time ``key`` is asked for: a notice that comes only once."""
        if (self.wish and key in self.wish.once) or not self.host.ours:
            return False
        if self.wish is None:
            self.wish = Wish()
        self.wish.once.append(key)  # at once, the next question may come before it is stored
        self._change(lambda _wish: None)
        return True

    def notice(self) -> str:
        """The words of a notice that is due beside the bar, "" for none. Each comes once, and only while the card is closed."""
        return self._notices.popleft() if self._notices else ""

    def small_is_here(self) -> str:
        """What is said once the first part has come: what works now, and when the rest does. Asked for when it is said, not when it came."""
        wish = self.wish
        waits = wish is not None and any(m in wish.items() and m not in wish.got for m in PARTS["people"])
        return w.SMALL_FIRST.format(soon=self.until("people")) if waits else w.ONCE["small"]

    def next_card(self) -> str:
        """"computer" or "paid", once: chosen before PhotoCraft was there, it still needs its address or its key. The card for that
        opens as soon as the first removal is over."""
        wish, s = self.wish, self.scene
        if self.window or not wish or not wish.made or wish.way not in ("computer", "paid") or s.busy or s.dialog or not s.connected:
            return ""
        over = wish.lesson.get("sky") in ("done", "skipped") or not s.sample
        return wish.way if over and self.once("address") else ""

    def engine_failed(self) -> bool:
        """Roodini's own engine did not start for a job. True: the setup looks into it. The engine is tested once more, and what stops
        it gets its screen. False: there is no setup here, and its owner says it as before."""
        wish = self.wish
        if not wish or not wish.made or wish.way != "here" or not wish.engine_dir or not self.host.ours:
            return False
        self._do(lambda: self._press(ENGINE, herself=False))
        return True

    def want(self, model_id: str) -> bool:
        """Manage models: Download was pressed. True when the model belongs to the setup, which loads it then."""
        wish = self.wish
        if not wish or not wish.made or model_id not in wish.models or wish.way not in ("here", THEIRS):
            return False
        self._pressed("get", model_id, "")
        return True

    def leave_out(self, model_id: str, removal: float = 0.0) -> None:
        """Manage models: Stop or Remove was pressed. The setup must not bring it back. ``removal``: when its removal was asked for."""
        self._change(lambda wish: self._goes(wish, model_id, removal))

    def _goes(self, wish: Wish, model: str, removal: float) -> None:
        """It is taken out. Should its files stay after all (``_did_not_go``), it comes back only when it was wanted until now: whoever
        goes on without it may still delete it for the room."""
        wanted = model in wish.items() or model in wish.leaving
        wish.leaving.pop(model, None)
        self._stayed.pop(model, None)
        if removal and wanted:
            wish.leaving[model] = removal
        if model in wish.models and model not in wish.left_out:
            wish.left_out.append(model)

    def keep(self, model_id: str) -> None:
        """Manage models: a removal was stopped before it began. A part that is whole belongs to the setup again. Half a download
        does not go on by itself: somebody has stopped it."""
        def back(wish: Wish) -> None:
            if wish.leaving.pop(model_id, 0) and model_id in wish.left_out and model_id in wish.got:
                wish.left_out.remove(model_id)

        self._change(back)

    def settle(self, timeout: float = 5.0) -> bool:
        """Wait until everything that was pressed is done and looked at. For tests, and for a window that is about to close."""
        end = time.monotonic() + timeout
        while self._jobs.unfinished_tasks or self._asking:
            if time.monotonic() > end:
                return False
            time.sleep(0.005)
        return True

    # ================================================== its thread ==================================================

    def _go(self) -> None:
        with self._starting:
            if self._thread is None or not self._thread.is_alive():
                thread = threading.Thread(target=self._run, name="Roodini setup", daemon=True)
                thread.start()
                self._thread = thread  # not before it runs: ``leave`` waits for it

    def _run(self) -> None:
        while not self._left:
            job = None
            try:
                job = self._jobs.get(timeout=TICK)
            except queue.Empty:
                pass
            try:
                if self.host.asked():
                    self._give_way()
                if job is not None and not self._left:
                    self._try(*job)
                if job is not None or time.monotonic() - self._looked >= self._pace():
                    self.look()
            except Exception as err:  # noqa: BLE001 - its owner's callback failed; the setup goes on
                self._keep_trace("the setup's window failed", err)
            finally:
                if job is not None:
                    self._jobs.task_done()

    def _pace(self) -> float:
        """Seconds from one look to the next."""
        if self.window or self.opened or self._view:
            return SHOWN
        over = self.wish is not None and self.wish.finished and not (self._checking or self._removing or self._unsaved or self._again_at or self._old_driver)
        return IDLE if over and self._here else RESTING

    def _do(self, job: Callable[..., None], first: Callable[[], Any] | None = None) -> None:
        """Do something on Setup's thread, then look. ``first`` is what it has to wait for; the job gets its answer. After ``leave``
        nothing is done any more."""
        if not self._closing:
            self._jobs.put((job, first))
            self._go()

    def _pressed(self, action: str, part: str, shown: str) -> None:
        """A button of the screen ``shown``, or one of another card ("")."""
        self._do(lambda ready: self._perform(action, part, shown, ready), lambda: self._prepare(action, part, shown))

    def _try(self, job: Callable[..., None], first: Callable[[], Any] | None = None) -> None:
        try:
            ready = (first(),) if first else ()  # before the lock: whoever looks meanwhile does not wait with it
            with self._lock:
                job(*ready)
        except Exception as err:  # noqa: BLE001 - every press ends in a screen
            with self._lock:
                self._failed(job, first, err)

    def _failed(self, job: Callable[..., None], first: Callable[[], Any] | None, err: Exception) -> None:
        """A press did not work: say why, and try it again by itself where that can help."""
        self._keep_trace("a press failed", err)
        self._turn_to("fault")
        self._fault = _goes_on_with(err)
        self._again.append((job, first))
        self._again_at = time.monotonic() + RETRY if self._fault else 0.0

    def _once_more(self) -> None:
        """What has failed, in its order."""
        with self._lock:
            if not self._again_at:
                return  # another thread was faster
            jobs = list(self._again)
            self._turn_to("")
            self._misses = 0
        for job in jobs:
            self._try(*job)

    def _keep_trace(self, what: str, err: BaseException) -> None:
        """For the log, and for Details."""
        text = "".join(traceback.format_exception(type(err), err, err.__traceback__))
        self._trace = tuple(_lines([text]))
        self.app.log.warning("setup: %s: %s", what, text)

    def _aside(self, name: str, work: Callable[[], Any], then: Callable[[Any], None], every: float = 0.0) -> None:
        """Ask something that takes its time on a thread of its own, one at a time and not more often than ``every`` seconds;
        ``then(answer)`` is done on Setup's thread. An answer that fails is None."""
        if name in self._asking or (name in self._asked and time.monotonic() - self._asked[name] < every):
            return
        self._asking.add(name)
        self._asked[name] = time.monotonic()

        def run() -> None:
            answer = None
            try:
                answer = work()
            except Exception as err:  # noqa: BLE001 - not knowing something never forbids it
                self._keep_trace(f"{name} did not answer", err)
            self._do(lambda: then(answer))
            self._asking.discard(name)

        threading.Thread(target=run, name=f"Roodini setup: {name}", daemon=True).start()

    # ================================================== who shows it ==================================================

    def _take_host(self, wait: float) -> bool:
        """Show the setup from now on, if the window that does lets go within ``wait`` seconds. Not under ``_lock``: whoever looks
        meanwhile would wait too."""
        with self._hosting:  # one thread at a time: a second one is turned away by the first one's lock, and would forget that it is ours
            self._here = self._here and self.host.ours
            self.host.take(wait)
            if self._left:  # this window was closed while it waited
                self.host.leave()
        with self._lock:
            return self._keep_host()

    def _keep_host(self) -> bool:
        """Whether this window shows the setup. A lock that somebody else has is looked at again every time."""
        if not self.host.ours and time.monotonic() >= self._given and not self._left and self._hosting.acquire(blocking=False):
            try:
                if not held(self.base / setup_state.HOST_LOCK):
                    self.host.take(0)
            finally:
                self._hosting.release()
        if not self.host.ours:
            self._here = False
            self.wish = Wish.load(self.base)
        elif not self._here:
            self._here = True
            self._begin_here()
        return self._here

    def _begin_here(self) -> None:
        """This window has the lock now: what another one has written since is the truth, and the queue is made from it anew. Whatever
        cannot be tidied up now does not keep the setup from going on."""
        self.wish = wish = Wish.load(self.base)
        self._looks, self._ready, self._gave_add_ons = Looks(), None, False
        try:
            setup_state.clear_queue(self.base)
            if wish is not None and wish.made:
                self._go_on_with(wish)
        except Exception as err:  # noqa: BLE001 - see above
            self._keep_trace("the start of the setup", err)

    def _go_on_with(self, wish: Wish) -> None:
        """A setup that an earlier window has begun."""
        known = {e.id for e in self._entries()}
        if known and any(m not in known for m in wish.models):  # a part of another version of Roodini
            wish.models = [m for m in wish.models if m in known]
            self._save()
        folder, settings = setup_state.engine_folder(wish), self.app.settings
        if folder is not None and _same_path(read_json(self.app.paths.config).get("comfy_dir"), folder):
            settings.comfy_dir = str(folder)  # that window has named the engine's folder, and this one was open before
        if wish.engine_dir and engine_removal.begun(wish.engine_dir):
            self._take_off(True)  # it was being taken off when the computer went off
        elif not self.window and not wish.finished and not wish.paused and wish.way in ("here", THEIRS):
            last = _number(read_json(self.base / "tasks-status.json").get("updated"))
            self._came_back = time.monotonic() if last and time.time() - last > 60 else 0.0  # it is said with a look, which knows how far it is

    def _give_way(self) -> None:
        """Another window wants to show it: let go at once, whatever this one does then."""
        self.host.leave()
        self._here, self._given = False, time.monotonic() + 2.0
        self.on_asked()

    def _save(self) -> None:
        if self.wish is not None and self.host.ours:
            self.wish.save(self.base)

    def _note_down(self) -> None:
        """Store what a look has found out. When that does not work right now (a full drive), a later look does it."""
        try:
            self._save()
            self._unsaved = False
        except OSError as err:
            if not self._unsaved:  # once is enough for the log
                self._keep_trace("the setup could not be stored", err)
            self._unsaved = True

    def _change(self, change: Callable[[Wish], Any]) -> None:
        """Change the wish on Setup's thread and store it, now or as soon as that works: no card opens for a mere note."""

        def do() -> None:
            if not self._keep_host():
                return  # the window that shows the setup writes it
            if self.wish is None:
                self.wish = Wish()
            change(self.wish)
            self._note_down()

        self._do(do)

    # ================================================== one look ==================================================

    def _see(self) -> tuple[View | None, str]:
        """The screen and the Computer bar's line. Files and memory only, so it is over in a few milliseconds."""
        if not self.offered:
            return None, ""
        ours = self._keep_host()
        if self._removing:  # nothing else is true meanwhile
            look = self._scene_look(ours)
            look.page, look.progress = "taking", self._progress or 0.0
            return setup_view.view(setup_view.Wish(), look) if self.opened or self.window else None, ""
        if ours and self._unsaved:
            self._note_down()
        if ours and self.wish is not None and self.wish.made and self._chose_another(self.wish):
            self._go_with_theirs()
        wish = self.wish
        made = wish is not None and wish.made > 0
        look, told, bar = self._scene_look(ours), None, ""
        if made:
            items = self._items(ours)
            told = self._of_the_wish(look, items)
            bar, self._seen = "" if self._checking else setup_view.bar_line(told, look), look
            if ours:
                self._follow(wish, look, items)
                look.page, look.note, look.log = self._page, self._notes(), self._log  # what has happened may have turned the page
            if self._question is None and self.opened and any(i.part == ENGINE and i.state == "removed" for i in look.items):
                self._question = self._new_question()  # somebody deleted the engine: only the question can bring it back
        if made and self._question is None:
            self._page_of_the_wish(look, wish)
            view = setup_view.view(told, look)
            if ours:
                self._tell(view, told, look)
            return self._say_why(view), bar
        look = self._scene_look(ours)
        look.hidden = bool(wish and wish.hidden) and not made
        self._ask_the_question(look, made)
        return self._say_why(setup_view.view(None, look)), bar

    def _say_why(self, view: View | None) -> View | None:
        """A press that waits for room or for a file says so, instead of "Roodini could not find out why"."""
        if view is None or view.key != "fault" or not self._fault:
            return view
        why = setup_view.screen(self._fault, {"drive": self._drive_name(str(self.base)), "n": "0.5 GB"}, drop=("pause", *_not_here()))
        why.log = view.log
        return why

    def _scene_look(self, ours: bool) -> setup_view.Look:
        s = self.scene
        return setup_view.Look(window=self.window, connected=s.connected, dialog=s.dialog, busy=s.busy, step=s.step, own_photo=s.own_photo, sample=s.sample, page=self._page,
                               opened=self.opened or self.window, elsewhere=not ours, note=self._notes(), log=self._log, progress=self._progress, blanks=dict(s.blanks), drop=_not_here(),
                               asleep=s.asleep, power=self._power())

    def _power(self) -> str:
        """Whether the tools find an engine: "starting", "off" where nothing runs and only a press starts it, else ""."""
        server = self.app.server
        if self.window or server.may_start or self.app.settings.remote_fibo:
            self._stands = False
        else:
            self._aside("does the engine run", lambda: isinstance(server.own_engine(), dict) and not server.is_healthy(), self._engine_stands, 2.0)
        return "starting" if self.scene.starts and not self.window else "off" if self._stands else ""

    def _engine_stands(self, still: bool | None) -> None:
        self._stands = still is True

    def _notes(self) -> str:
        return " ".join([*self._stayed.values(), *([self._note] if self._note else [])])

    def _chose_another(self, wish: Wish) -> bool:
        """The person has named a ComfyUI of their own in Settings since, and it works: the tools use that one from then on. Not while a
        new engine is on its way to take the place of an old one (``previous``)."""
        folder, now = setup_state.engine_folder(wish), self.app.settings.comfy_dir
        if folder is None or wish.previous or not now or _same_path(now, folder) or comfy_layout(now) is None:
            return False
        return _same_path(read_json(self.app.paths.config, tries=2).get("comfy_dir"), now)  # it is stored, not only what this process remembers

    def _go_with_theirs(self) -> None:
        """What was wanted for Roodini's own engine is not wanted any more, and nothing is asked: the card shows what is there."""
        old, now, there = self.wish, time.time(), list(self._present(self.app.settings.comfy_dir).values())
        # Without one of Roodini's models in it there is nothing to be ready: then the card asks about that one, to whoever opens it.
        self.wish = Wish(made=now if there else 0.0, way=THEIRS, models=there, got=dict.fromkeys(there, BEFORE), finished=now, lesson=dict(old.lesson), once=list(old.once), hidden=True)
        self._question, self._more, self._ready = None, (), None
        self._note_down()
        self._drop_unwanted(self.wish)

    def _items(self, ours: bool) -> list[Item]:
        """Where each part stands. While this window shows the setup, what is missing is queued and a worker is woken."""
        wish = self.wish
        if ours and not self.scene.hold and wish.way in ("here", THEIRS) and not self._theirs_is_gone(wish):
            self._drop_unwanted(wish)
            self._give_add_ons(wish)
            return self._looks.go_on(wish, self.base, self._entries(), self._comfy_dir(wish), self.app.server.queue_task,
                                     self.app.server.ensure_task_worker)
        return standing(wish, self.base, self._entries(), self._comfy_dir(wish))

    def _theirs_is_gone(self, wish: Wish) -> bool:
        """The ComfyUI of the person's own is not in its folder any more, although the drive is there: nothing is loaded into the
        folder it was in. A drive that is not there is waited for."""
        place = self.app.settings.comfy_dir or ""
        return wish.way == THEIRS and comfy_layout(place) is None and os.path.exists(Path(place).anchor or "/")

    def _drop_unwanted(self, wish: Wish) -> None:
        """Tasks of an earlier wish: nobody waits for them any more."""
        wanted = set(wish.items())
        for path in (self.base / "tasks").glob("*.json"):
            if not path.name.endswith(".running.json"):
                task = read_json(path, tries=2)
                if task.get("plan") and setup_state.key_of(task) not in wanted:
                    engine_removal.quietly(path.unlink)  # the worker may read it just now: then at the next look

    def _of_the_wish(self, look: setup_view.Look, items: list[Item]) -> setup_view.Wish:
        """Fill in what the wish says: its parts instead of its models, sizes, times, and the blanks of every reason."""
        wish = self.wish
        by_part = [setup_view.Item(ENGINE if i.key == ENGINE else PART_OF[i.key], i.state, i.here, i.done, i.total, STEPS.get(i.step, "loading") if i.step else "", i.why, i.detail)
                   for i in items if i.key == ENGINE or i.key in PART_OF]
        first = PART_OF.get(wish.first)
        by_part.sort(key=lambda i: (i.part != ENGINE, i.state not in ("running", "waiting"), i.part != first))  # as the worker takes them
        tested = next((i for i in by_part if i.part == ENGINE and i.state != "done"), None)
        if tested and wish.engine_dir and str((said := engine_state(wish.engine_dir)).get("fresh") or "") >= wish.fresh:
            whole = comfy_layout(self._comfy_dir(wish)) is not None
            if whole:
                tested.here = self._engine_bytes(wish.build)  # it lies there and is only tested once more: nothing of it is to come
            if tested.state != "running" and (whole or said.get("step") in ("parts", "trying")):
                tested.step = "trying" if whole else said["step"]  # its files are in place: the worker goes on there (comfy_setup._first_step)
        if wish.way == THEIRS:
            gone = self._theirs_is_gone(wish)
            by_part = [setup_view.Item(ENGINE, "removed" if gone else "done"), *(replace(i, state="removed") if gone else i for i in by_part)]
        look.items = by_part
        look.sizes = {ENGINE: 0 if wish.way == THEIRS else self._engine_bytes(wish.build), **{part: self._bytes_of(self._model(part)) for part in PARTS}}
        look.engine = self._engine(wish)
        look.told, look.hidden = tuple(wish.told), wish.hidden
        look.not_planned = self._not_planned(wish, look)
        look.stays = tuple(PARTS) if wish.previous else tuple(PART_OF[m] for m in wish.got if m in PART_OF and not self._ours(m))
        have, _total = setup_view.done_bytes(look)
        at_work = next((i for i in items if i.state in ("running", "waiting")), None)
        loads = at_work is not None and STEPS.get(at_work.step, "loading") == "loading"  # reading a file once more says nothing about the line
        self._speed.note(have, "waiting" if at_work and at_work.state == "waiting" else "loading" if loads else "")
        look.rate, look.quiet = self._speed.rate, self._speed.quiet if at_work and at_work.state == "waiting" else 0.0
        look.blanks.update(self._blanks_of_reasons(wish, items))
        proven = {PART_OF[m]: p for m, p in wish.proven.items() if m in PART_OF and m in wish.models}
        return setup_view.Wish(True, wish.way, wish.paused, proven, wish.lesson)

    def _engine(self, wish: Wish) -> dict[str, Any]:
        said = engine_state(wish.engine_dir) if wish.engine_dir else {}
        if not said:  # one of 0.52 or older, or somebody's own: its settings are all that is known
            return {"cpu": "--cpu" in self.app.settings.extra_server_args.split()}
        if said.get("step") != "done":
            return {}
        name = setup_plan.card_name(str(said.get("device") or ""))
        words = {"device_words": f"your {name.removeprefix('NVIDIA ')}"} if name else {}
        return {"cpu": bool(said.get("cpu")), "why": "" if wish.cpu else str(said.get("why") or ""), **words}

    def _not_planned(self, wish: Wish, look: setup_view.Look) -> dict[str, str]:
        """Why a part is not among the wanted ones. Room can have been made since."""
        wanted, out = {i.part for i in look.items}, {}
        for part in PARTS:
            # "Go on without the card" was an answer to a trouble. Once that is over, "Try again" on the row takes the card into use.
            why = "nocard" if wish.cpu and part != "small" else wish.not_planned.get(part, "")
            if part in wanted or not why:
                continue
            if why == "old":
                if not self._still_too_old(wish):
                    continue  # it was updated since, or a repair has brought the newer one
                why = "renew" if wish.engine_dir else why
            if why == "room":
                short = self._short(look.sizes.get(part, 0) + _still_to_come(look))
                if not short:
                    continue
                look.blanks[f"room.{part}"] = room(short, needed=True)
            out[part] = why
        return out

    def _still_too_old(self, wish: Wish) -> bool:
        """The ComfyUI is still one that cannot run Select: a repair, or its owner, may have renewed it."""
        place = self._comfy_dir(wish)
        return bool(self._too_old_for(place)) if wish.engine_dir else engine_doctor.look_at(place).kind != "good"

    def _short(self, needed: int) -> int:
        """Bytes that are missing on the engine's drive for ``needed`` more."""
        place = self._comfy_dir(self.wish)
        free = computer.free_on(place)
        keep = setup_plan.KEEP_WINDOWS if place[:3].upper() == computer.system_drive() or not computer.WINDOWS else setup_plan.KEEP_OTHER
        return max(0, needed + keep - free) if free is not None else 0

    def _blanks_of_reasons(self, wish: Wish, items: list[Item]) -> dict[str, str]:
        """Whatever a reason's screen has to name: the drive, the driver, the time of the next try."""
        out: dict[str, Any] = {"drive": self._drive_name(self._comfy_dir(wish)), "keep": w.KEEP["laptop" if computer.power()[1] else "desktop"]}
        said = engine_state(wish.engine_dir) if wish.engine_dir else {}
        have = self._driver or _pair(said.get("driver")) or (self._facts.driver if self._facts else None)
        need = self._manifest().min_driver(wish.build) or self._manifest().min_driver("nvidia")
        out["have"], out["need"], out["unread"] = _dotted(have) if have else None, _dotted(need) if need else None, "" if have or not need else w.DRIVER_UNREAD
        if self._facts and self._facts.card:
            out["card"] = setup_plan.card_name(self._facts.card).removeprefix("NVIDIA ")
        item = next((i for i in items if i.state in ("failed", "waiting")), None)
        if item is not None:
            size, unpacked = setup_plan.archive_of(wish.build, self._manifest()) if item.key == ENGINE else (self._bytes_of(item.key), 0)
            free = computer.free_on(self._comfy_dir(wish)) or 0
            # The worker may say how much it is. Else all that is still to come, and a little more.
            out["n"] = room(getattr(item, "need", 0) or max(GB // 10, max(0, size - item.here) + unpacked + GB - free), needed=True)
            out["at"] = time.strftime("%H:%M", time.localtime(item.until or time.time() + 60))
            if item.host:
                out["host"] = item.host
            if item.why == "exists":  # for the engine it is a folder: somebody's ComfyUI lies where this one would go
                spot = Path(item.detail or ENGINE_FOLDER) if item.key == ENGINE else self._stranger(item.key)
                out["file"] = spot.name if spot else "A file"
                if spot and os.path.lexists(spot) and not spot.exists():
                    out["file"] += ", a link to a place that is not there right now,"
        if any(i.why == "oldcard" for i in items) or said.get("why") == "oldcard":
            out["size"] = human(self._engine_bytes("cu126"))  # "Get the other one": its size, not that of the one that is there
        return out

    def _follow(self, wish: Wish, look: setup_view.Look, items: list[Item]) -> None:
        """What has happened since the last look, and what follows from it."""
        self._did_not_go(wish)
        done = {i.key for i in items if i.state == "done"}
        if ENGINE in done and wish.engine_dir:
            if wish.previous and not self.scene.busy:
                self._use_the_new_engine(wish)
            self._after_its_test(wish, look)
        engine = next((i for i in items if i.key == ENGINE), None)
        failed = engine.why if engine is not None and engine.state == "failed" else ""
        self._old_driver = failed == "driver" or (ENGINE in done and look.engine.get("why") == "driver")
        if self._old_driver:
            self._know()  # the card's name: NVIDIA's page asks for it
            self._aside("the driver", computer.driver_now, self._driver_is, 5.0 if self.opened or self._view else 60.0)
        if failed == "runtime" and not self._tried_runtime and computer.runtime():
            self._tried_runtime = True  # it is there now: the computer was started again, or another program has brought it
            self._do(lambda: self._press(ENGINE, herself=False))
        if self._checking is not None:
            self._check_goes_on(wish, engine, done)

    def _did_not_go(self, wish: Wish) -> None:
        """A part was taken off, here or in Manage models, and the worker could not delete it: another program holds its file, for
        instance. It is still here, so it belongs to the setup again, and the card says why."""
        if not wish.leaving:
            return
        comfy_dir = self._comfy_dir(wish)
        history = catalog.told_of(catalog.default_models_root(comfy_dir), setup_state.worker_said(self.base)["history"])
        for model, pressed in list(wish.leaving.items()):
            said = next((task for task in history if task.get("type") == "remove" and task.get("model_id") == model), {})
            if _number(said.get("finished")) <= pressed:
                continue  # it still waits for its turn, and what is said there is about an earlier one
            if said.get("state") in ("error", "cancelled"):
                if not setup_state.there(wish, model, self._entries(), comfy_dir):
                    continue  # its drive is not connected, or somebody has deleted it by hand
                wish.left_out = [m for m in wish.left_out if m != model]
                if said["state"] == "error" and model in PART_OF:  # else somebody has stopped it, and knows
                    self._stayed[model] = w.NOTE["stayed"].format(name=w.ABILITY[PART_OF[model]], reason=said.get("message") or "").strip()
            wish.leaving.pop(model, None)
            self._note_down()

    def _use_the_new_engine(self, wish: Wish) -> None:
        """The engine that replaces another one has started: from now on the tools work on it."""
        self.app.expect_engine(Path(wish.engine_dir))
        self.app.server.request_stop()  # the old one would go on answering, without the new parts
        wish.previous = ""
        self._note_down()

    def _after_its_test(self, wish: Wish, look: setup_view.Look) -> None:
        """The engine has named the card and its memory: that is the truth now. Parts that do not suit it leave the wish; parts that do
        although nobody planned them are offered, never loaded without a word: the person agreed to a size."""
        said = engine_state(wish.engine_dir)
        at, cpu, before = _number(said.get("tested")), bool(said.get("cpu")), wish.proven.get(ENGINE) or {}
        if not at or (before.get("at") == at and before.get("cpu") == cpu):
            if before.get("more") and not self._more:  # found on an earlier evening, and not answered yet
                self._more = tuple(m for m in before["more"] if m not in wish.models)
            return
        if before and before.get("cpu") != cpu:
            wish.proven.clear()  # what worked with the card says nothing about the processor, and the other way round
        note: dict[str, Any] = {"ok": True, "at": at, "cpu": cpu}
        if not cpu and _number(said.get("memory")):
            ram = hardware.system_ram()
            facts = setup_plan.tested(self._facts or Facts(ram=ram / GB if ram else None), str(said.get("device") or ""), int(_number(said["memory"])))
            less, more = setup_plan.after_test(facts, wish.build, wish.models, self._entries())
            for model in [m for m in wish.models if PART_OF.get(m) in less]:
                if wish.asked.get(model, 0) <= wish.made + 1 and model not in wish.got:  # not what was asked for by itself, or is there already
                    wish.models.remove(model)
                    wish.not_planned[PART_OF[model]] = less[PART_OF[model]]
            # Only what the card was said to be too weak for is news. What had no room, or was never asked for, is not about the card.
            more = [m for m in more if wish.not_planned.get(PART_OF[m]) in ABOUT_THE_CARD]
            for model in more:
                del wish.not_planned[PART_OF[model]]
            to_come, fits = _still_to_come(look), []
            for model in more:
                if model not in wish.left_out and not self._short(to_come + self._bytes_of(model)):
                    to_come += self._bytes_of(model)
                    fits.append(model)
            self._more = tuple(fits)
            note["more"] = fits
        wish.proven[ENGINE] = note
        self._note_down()

    def _driver_is(self, version: tuple[int, int] | None) -> None:
        """The driver that runs now. A new one is one more test of the engine; nothing is loaded for it."""
        self._driver, wish = version or self._driver, self.wish
        if not version or not self._old_driver or not wish or not wish.engine_dir or version == self._tried_driver or not self._keep_host():
            return
        need = self._manifest().min_driver(wish.build)
        if need and version >= need and version != _pair(engine_state(wish.engine_dir).get("driver")):
            self._tried_driver = version  # once: when it still does not help, only a press tries it again
            self._press(ENGINE, herself=False)

    def _tell(self, view: View | None, told: setup_view.Wish, look: setup_view.Look) -> None:
        """Notices beside the bar for what has become ready while the card is closed. Each once."""
        wish = self.wish
        ready = {p for p in PARTS if setup_view.ready(p, told, look)}
        new, self._ready = ready - (self._ready or set()), ready
        if self._came_back and (view is None or time.monotonic() - self._came_back > 10):
            self._came_back = 0.0  # not at the first look: it does not know yet that a photo of the person's own is open, where no card comes
            if view is None:
                self._notices.append(w.ONCE["back"].format(percent=setup_view.percent(setup_view.done_share(look))))
        keys = [p for p in PARTS if p in new]
        came_before = all(wish.lesson.get(k) == "skipped" for k in LESSONS)  # an artist who has only got one more part
        if wish.finished and not came_before and len(ready) == len([i for i in look.items if i.part != ENGINE]):
            keys.append("all")
        for key in [k for k in keys if k not in wish.once]:
            wish.once.append(key)
            self._note_down()
            seconds = _number((told.proven.get("small") or {}).get("seconds"))
            words = "more" if key == "small" and self.scene.patched else "slow" if key == "small" and seconds > SLOW else key
            if view is None and not self.window and self._tool_here(key):
                self._notices.append(w.ONCE[words].format(seconds=round(seconds)))

    # ================================================== the pages ==================================================

    def _page_of_the_wish(self, look: setup_view.Look, wish: Wish) -> None:
        """What the page that is open has to say. ``more_now`` opens by itself, but never into a lesson."""
        own = wish.way == "here" and bool(wish.engine_dir)
        self._only(look, RUNNING if own else tuple(p for p in RUNNING if p not in ("service", "off")))
        if not own:
            look.drop += ("service", "repair", "off", "redo")
        if self._more and not self._page and "more_now" not in wish.told and "going" not in wish.lesson.values() and wish.lesson.get("sky"):
            look.page = "more_now"
        page = look.page = look.page or ("ways" if wish.way in OTHER_WAYS and self.opened else "")
        if page == "more_now":
            memory = _number(engine_state(wish.engine_dir).get("memory")) / 1024
            look.blanks.update(memory=f"{memory:.1f} GB", names=join([w.TOOL[PART_OF[m]] for m in self._more]), size=human(sum(map(self._bytes_of, self._more))))
        elif page == "ways":
            look.choices = self._ways(wish.way)
            if not self._page:
                look.drop += ("back",)  # there is nothing under it: she has chosen another way before
        elif page == THEIRS:
            self._their_page(look)
        elif page == "what":
            models = [m for m in wish.models if m not in wish.left_out]
            look.blanks["folder"] = short_path(wish.engine_dir or self._comfy_dir(wish)) if own or models else None  # nothing goes there
            look.table = self._what([ENGINE] if own else [], models)
            self._together(look, self._size_on_drive(wish, models) if own else sum(map(self._bytes_of, models)))
        elif page == "service":
            look.blanks.update(size=human(self._engine_bytes(self._build_now(wish))), all=self._remove_all(), n=human(self._size_on_drive(wish)))
        elif page == "off":
            look.blanks.update(n=human(self._size_on_drive(wish)), gimp=self._gimp_too(wish.engine_dir))
        elif page == "check":
            check = self._checking
            total = sum(self._bytes_of(m) for m in wish.models if m in wish.got)
            look.blanks["time"] = setup_plan.say(total / 400e6 + 45 + 20 * len(wish.models))
            look.progress = 0.0 if check is None else {"files": 0.7 * check.read / check.total, "engine": 0.72, "tools": 0.82}[check.phase]

    def _only(self, look: setup_view.Look, pages: tuple[str, ...]) -> None:
        """A page that has nothing to say any more, or not yet, makes room for what stands under it."""
        if look.page and look.page not in pages:
            self._turn_to("")
            look.page = ""

    def _ask_the_question(self, look: setup_view.Look, made: bool) -> None:
        """Everything before "Set it up": what this computer can do, and what was chosen on the pages. Also the card of an artist who has
        an engine and parts already and opens it from Settings (``adopt``)."""
        look.due = False
        if look.page == "gone":
            kept = self._removed.kept
            look.blanks.update(n=human(self._removed.freed), kept=fill(w.KEPT_HERE, {"folder": kept}) if kept else "")
            look.drop += () if kept else ("open_folder",)
            return
        if not self.opened and (not self._used_here() or (look.hidden and not self.window)):
            look.opened = False  # not even the window before PhotoCraft has anything to say
            return
        engine = self.app.settings.comfy_dir
        if not made and not self.opened and not self.window and engine == self._enough:
            return
        lacks = made or self._lacks()
        self._enough = None if lacks else engine
        if not lacks and not self.opened and not self.window:
            return
        look.due = lacks
        q = self._question = self._question or self._first_question()
        look.way, look.system = q.way, self._system(q)
        facts = self._know(refresh=lacks)
        look.looking = facts is None or not facts.drives  # one that has not named a drive yet is not full
        if look.system != "win32" and q.way == "here":
            self._aside("their ComfyUI", self._find_theirs, self._theirs_is, 4.0)  # its own app was just installed: it goes on by itself
        self._only(look, ASKING if lacks else ADOPTING)
        if not lacks:
            self._what_is_there(look, facts)
            return
        if look.looking:
            look.page = "fault" if look.page == "fault" else ""  # the others speak of this computer
            return
        p = self._propose(facts, q)
        if q.place and not p.models and q.way == "here":  # the drive she chose has filled up since: not a word about the others
            q.no, q.place = ("filled", {"drive": p.drive, "free": room(p.free), "n": room(p.need + setup_plan.KEEP_LEAST, needed=True)}), ""
            p = self._propose(facts, q)
            self._turn_to("place")
            look.page = "place"
        look.stop = p.stop if p.stop != "sac" or not q.anyway else "" if p.models else "room"
        look.blanks.update(self._blanks_of_plan(p, facts, q))
        look.sizes = {ENGINE: self._engine_bytes(p.build)}
        if q.way != "here":
            look.drop += ("place",) if self._sort == "win32" or look.page == THEIRS else ("place", "folder")  # only Windows gets an engine
        if look.page == "ways":
            look.choices = self._ways(q.way)
        elif look.page == "place":
            look.choices = self._places(facts, p, q)
            look.drop += () if look.choices else ("use",)
            key, blanks = q.no
            look.blanks.update(no=fill(w.PLACE_NO[key], blanks) if key else "", n=room(p.need, needed=True))
        elif look.page == THEIRS:
            self._their_page(look)
        elif look.page == "what":
            models = [] if q.way in OTHER_WAYS else list(p.models)
            look.blanks["folder"] = look.blanks["folder"] if models else None  # nothing goes there
            look.table = self._what([ENGINE] if p.engine and models else [], models)
            self._together(look, (setup_plan.archive_of(p.build, self._manifest())[1] if p.engine and models else 0) + sum(map(self._bytes_of, models)))

    def _first_question(self) -> _Question:
        """The way that suits what is there: somebody who works with a ComfyUI of their own is asked about that one."""
        now = self.app.settings.comfy_dir
        if comfy_layout(now) is None or engine_removal.ours(now):
            return self._new_question()
        found = engine_doctor.look_at(now)
        self._found = found if found.kind in ("good", "old") else engine_doctor.Found("good", str(now))
        return _Question(way=THEIRS)

    def _new_question(self) -> _Question:
        """The question about this computer. Roodini's engine, or what has come of it, may lie on another drive than the usual one."""
        now = self.app.settings.comfy_dir
        place = str(Path(now).parent) if now and engine_removal.ours(now) else ""
        usual = self._facts.home if self._facts and self._facts.home else comfy_setup.default_install_dir()
        return _Question(place="" if _same_path(place, usual) else place)

    def _propose(self, facts: Facts, q: _Question) -> Proposal:
        manifest, entries = self._manifest(), self._entries()
        if q.way == THEIRS and self._found is not None:
            here = {**self._here_already(self._found.path), ENGINE: -1}
            return setup_plan.decide(replace(_with_drive_of(facts, self._found.path), here=here), manifest, entries, place=self._found.path, build=THEIRS,
                                     skip=self._too_old_for())
        home = q.place or facts.home
        build = self._build_for(facts, home)
        here = self._here_already(str(Path(home) / ENGINE_FOLDER), build) if home else {}
        facts = _with_drive_of(facts, q.place)
        p = setup_plan.decide(replace(facts, here=here), manifest, entries, place=q.place, build=build)
        if here and not _same_path(p.engine_dir, home):  # what lies in the usual folder counts nowhere else
            p = setup_plan.decide(replace(facts, here={}), manifest, entries, place=q.place)
        return p

    def _too_old_for(self, own: str = "") -> tuple[str, ...]:
        """The parts that the ComfyUI cannot run, however good the card is. They would be loaded for nothing. ``own``: Roodini's engine;
        the one that came before 0.48 is ComfyUI 0.39, and a repair brings the new one."""
        if own:
            return ("select",) if engine_doctor.too_old_for_select(own) else ()
        return ("select",) if self._usable() and (self._found.kind == "old" or not self._found.version) else ()

    @staticmethod
    def _build_for(facts: Facts, install_dir: str) -> str:
        """The engine's build that suits the card. An NVIDIA card that did not say what it can keeps the one that is there: it may
        have been chosen because the other one did not work."""
        there = str(engine_state(install_dir).get("build") or "") if install_dir else ""
        unsure = facts.vendor == "nvidia" and facts.capability is None
        return there if unsure and there in comfy_setup.BUILDS else setup_plan.build_for(facts)

    def _made_for_the_processor(self, engine_dir: str) -> bool:
        """0.53 or older put this engine there on a computer without a card it knew: NVIDIA's archive, started with --cpu. It noted no build,
        and this version has not tested it yet."""
        return bool(engine_dir) and not engine_state(engine_dir).get("tested") and _same_path(self.app.settings.cpu_comfy_dir, Path(engine_dir) / ENGINE_FOLDER)

    def _here_already(self, comfy_dir: str, build: str = "") -> dict[str, int]:
        """The bytes of every part that lie in this engine already, whole or in part; -1 for an engine that works. One of another
        ``build`` does not count: the computer has got another card since."""
        place = Wish(engine_dir=str(Path(comfy_dir).parent))
        out = {m: setup_state.bytes_there(place, m, self._entries(), comfy_dir) for m in PART_OF}
        there = "cpu" if self._made_for_the_processor(place.engine_dir) else str(engine_state(place.engine_dir).get("build") or "")
        if comfy_layout(comfy_dir) is None:
            out[ENGINE] = setup_state.bytes_there(place, ENGINE, self._entries(), comfy_dir)
        elif not build or ((not there or setup_plan.same_archive(there, build)) and not self._too_old_for(comfy_dir)):
            out[ENGINE] = -1
        return {k: n for k, n in out.items() if n}

    def _blanks_of_plan(self, p: Proposal, facts: Facts, q: _Question) -> dict[str, Any]:
        all_of_it, first = setup_plan.times(p)
        least = setup_plan.KEEP_LEAST + (0 if facts.photocraft else setup_plan.PHOTOCRAFT_ROOM)
        blanks: dict[str, Any] = {
            "can": w.KIND[p.kind], "get": human(p.load) if p.load else None, "time": all_of_it, "first": first, "drive": p.drive or None, "free": room(p.free),
            "folder": short_path(p.engine_dir), "version": setup_plan.PHOTOCRAFT_VERSION, "pc": "", "n": room(p.need + least, needed=True)}
        if not facts.photocraft:
            blanks["pc"] = w.NEW_PC if self._old_photocraft else w.WITH_PC
        says = {"names": join([w.TOOL[part] for part, why in p.not_planned.items() if why == "room"]), "brand": {"amd": "AMD", "intel": "Intel"}.get(facts.vendor, "these"),
                "full": computer.system_drive()[:1], "drive": p.drive, "folder": blanks["folder"]}
        amber = [*([w.THEIRS_TOO_OLD] if "old" in p.not_planned.values() else []), *(fill(w.LINE[key], says) for key in p.lines)]
        blanks["amber"] = "\n".join(amber[:2])
        if q.way in OTHER_WAYS:  # nothing of the AI is loaded here: only PhotoCraft, where it is missing
            only = replace(p, load=p.first, engine=False)
            blanks.update(way=w.WAY[q.way][0], says=" ".join(filter(None, (w.WAY[q.way][1], w.WAY_THEN.get(q.way)))), get=human(p.first) if p.first else None,
                          time=setup_plan.times(only)[0], amber="\n".join(w.LINE[k] for k in p.lines if k in ("costs", "plug")))
        return blanks

    def _what_is_there(self, look: setup_view.Look, facts: Facts | None) -> None:
        """An artist who came before the setup: which parts are here, which can be had, and which do not suit this computer."""
        comfy_dir = self.app.settings.comfy_dir
        own, there = engine_removal.ours(comfy_dir), self._present(comfy_dir)
        if not own:  # its version says whether Select can be had
            self._aside("this ComfyUI", lambda: engine_doctor.look_at(comfy_dir), self._this_is, 60.0)
        fits, left = list(there), {}
        if facts is not None and facts.drives:
            place = str(Path(comfy_dir).parent)
            p = setup_plan.decide(replace(_with_drive_of(facts, place), here={**self._here_already(comfy_dir), ENGINE: -1}), self._manifest(), self._entries(), place=place,
                                  build=setup_plan.build_for(facts) if own else THEIRS, skip=self._too_old_for(comfy_dir if own else ""))
            fits, left = [PART_OF[m] for m in p.models], {k: "renew" if own and why == "old" else why for k, why in p.not_planned.items() if k not in there}
        look.items = [setup_view.Item(ENGINE, "done"), *(setup_view.Item(part, "done" if part in there else "missing") for part in PARTS if part in there or part not in left)]
        look.sizes = {ENGINE: 0, **{part: self._bytes_of(there.get(part) or self._model(part)) for part in PARTS}}
        look.not_planned = left
        for part, why in left.items():
            if why == "room":
                look.blanks[f"room.{part}"] = room(self._short(look.sizes[part]) or look.sizes[part], needed=True)
        older = own and (left.get("select") == "renew" or ("select" in there and bool(self._too_old_for(comfy_dir))))
        look.blanks["works"] = w.WORKS["older" if older else "all" if all(part in there for part in fits) else "some"]
        look.stays = tuple(part for part, model in there.items() if not self._ours(model))
        look.blanks["click"] = w.CLICK_A_LINE if (own and set(there) - set(look.stays)) or any(left.get(part, "none") in ("none", "slow") for part in PARTS if part not in there) else ""
        look.blanks["size"] = human(self._engine_bytes(setup_plan.build_for(facts) if facts else "nvidia"))
        if not own:
            look.drop += ("service",)
        on_drive = setup_plan.archive_of(setup_plan.build_for(facts) if facts else "nvidia", self._manifest())[1] + sum(map(self._bytes_of, there.values()))
        if look.page == "what":
            look.blanks["folder"] = short_path(comfy_dir)
            look.table = self._what([ENGINE] if own else [], list(there.values()))
            self._together(look, on_drive if own else sum(map(self._bytes_of, there.values())))
        elif look.page == "service":
            look.blanks.update(all=self._remove_all(), n=human(on_drive))
        elif look.page == "off":
            look.blanks.update(n=human(on_drive), gimp=self._gimp_too(Path(comfy_dir).parent))

    def _ways(self, now: str) -> tuple:
        self._system(None)
        self._aside("their ComfyUI", self._find_theirs, self._theirs_is, 30.0)
        out = []
        for key, (name, says) in w.WAY.items():
            if (key == "here" and self._sort != "win32") or (key == THEIRS and self._sort == "intel_mac"):
                continue
            if key == "here" and self._facts is not None and self._facts.sac == 1:
                says = w.HERE_BLOCKED
            if key == THEIRS:
                says = fill(says, {"path": short_path(self._found.path)}) if self._usable() else w.THEIRS_UNFOUND
            out.append((key, name, says, key == now, ""))
        return tuple(out)

    def _places(self, facts: Facts, p: Proposal, q: _Question) -> tuple:
        """The drives with room for the engine at least, and the folder the person chose."""
        out = []
        for drive, where in setup_plan.places(facts):
            if where != q.place and self._propose(facts, _Question(place=where)).models:
                blanks = {"drive": drive.said, "free": room(drive.free)}
                out.append((where, fill(w.DRIVE[0], blanks), fill(w.DRIVE[1], blanks), where == p.engine_dir, fill(w.S["place"].main[1], blanks)))
        if q.place:
            drive = setup_plan.drive_of(_with_drive_of(facts, q.place), q.place)
            blanks = {"drive": drive.said, "free": room(drive.free)}
            out.append((q.place, q.place, fill(w.DRIVE[1], blanks), True, fill(w.S["place"].main[1], blanks)))
        return tuple(out)

    def _usable(self) -> bool:
        """There is a ComfyUI of the person's own that Roodini can work with."""
        return self._found is not None and self._found.kind in ("good", "old")

    def _their_page(self, look: setup_view.Look) -> None:
        found = self._found or engine_doctor.Found("nothing")
        usable, facts = self._usable(), self._facts
        says = w.THEIRS[found.kind if found.kind in w.THEIRS else "nothing"]
        blanks = {"path": short_path(found.path) if usable else None, "version": found.version, "card": "computer"}
        if usable and facts:
            if facts.card and facts.vram:
                blanks["card"] = setup_plan.card_name(facts.card).removeprefix("NVIDIA ")
            p = self._propose(facts, _Question(way=THEIRS))
            blanks["n"] = human(p.load - p.first)  # PhotoCraft's own bytes are no part of it
            if found.kind == "good" and p.load == p.first:
                says = w.THEIRS["complete"]
        if usable and not found.version:
            says = w.THEIRS["unknown"]
        look.blanks.update(blanks, says=says if "{n}" not in says or "n" in blanks else "")
        if found.kind != "good" or not found.version:
            look.warn += ("says",)
        if not usable:
            look.drop += ("use",)

    def _what(self, engine: list[str], models: list[str]) -> tuple:
        """The rows of "What gets installed": only what this computer gets."""
        parts, facts = {PART_OF[m]: m for m in models if m in PART_OF}, self._facts
        build = self.wish.build if self.wish and self.wish.build else setup_plan.build_for(facts) if facts else "nvidia"
        sizes = {"photocraft": facts.photocraft_bytes if facts else setup_plan.PHOTOCRAFT_BYTES, ENGINE: self._engine_bytes(build), **{p: self._bytes_of(m) for p, m in parts.items()}}
        there = {"photocraft": self.window and not (facts and facts.photocraft), ENGINE: bool(engine), "add-ons": bool(engine or parts), "python": computer.WINDOWS, **dict.fromkeys(PARTS, False), **dict.fromkeys(parts, True)}
        out, self._load = [], sum(size for key, size in sizes.items() if there[key])
        for key, name, source, license_ in w.WHAT_ROWS:
            if there[key]:
                out.append((key, name.format(version=setup_plan.PHOTOCRAFT_VERSION), human(sizes[key]) if key in sizes else "", source, license_))
            if key == ENGINE and engine and facts is not None:
                for also, missing, size in (("unpacker", facts.unpacks is False, f"{UNPACKER_BYTES // 1024} KB"), ("runtime", facts.runtime is False, human(RUNTIME_BYTES))):
                    if missing:
                        out.append((*w.WHAT_NEEDED[also][:2], size, *w.WHAT_NEEDED[also][2:]))
        return tuple(out)

    def _remove_all(self) -> str:
        return fill(w.REMOVE_SHORT, {"settings": short_path(self.base.parent)})

    def _together(self, look: setup_view.Look, on_drive: int) -> None:
        """Over the rows their sizes' sum, and what it takes once unpacked: the number that "Take the AI off" gives back. Somebody added
        the rows up, got another one than that, and asked which is true."""
        look.blanks.update(load=human(self._load) if on_drive else None, n=human(on_drive))
        look.blanks["besides"] = fill(w.BESIDES, {"settings": short_path(self.base.parent), "program": short_path(places.windows_home())})

    # ================================================== asked on the side ==================================================

    def _know(self, refresh: bool = False) -> Facts | None:
        """What this computer is, None while it is being asked. ``refresh``: room and plug change while the question is on the screen."""
        if self._facts is None:
            self._aside("this computer", self._look_at_the_computer, self._facts_are, 20.0)
        elif refresh:
            self._aside("the drives", lambda: (computer.drives(), computer.power()), self._drives_are, 5.0)
            if self._facts.metered is None:
                self._aside("the connection", computer.metered, self._line_is, 600.0)
            if self._facts.vendor in ("nvidia", "") and self._facts.driver is None:  # it did not answer at once; the build depends on what it says
                self._aside("the graphics card", lambda: computer.card(PATIENT), self._card_is, 30.0)
        return self._facts

    def _look_at_the_computer(self) -> tuple[Facts, bool]:
        facts, old = computer.look(), False
        if self.window:  # inside PhotoCraft it is there
            found = None
            try:
                found = photocraft_files.find()
            except Exception as err:  # noqa: BLE001 - then it is installed once more, which harms nothing
                self._keep_trace("PhotoCraft could not be looked for", err)
            old = found is not None and bool(found.version) and found.version < photocraft_files.OLDEST
            facts = replace(facts, photocraft=found is not None and not old)
        return facts, old

    def _facts_are(self, answer: tuple[Facts, bool] | None) -> None:
        self._facts, self._old_photocraft = answer or (Facts(vendor="", sac=None), False)

    def _card_is(self, card: computer.Card | None) -> None:
        if card and card.vendor and self._facts:
            self._facts = replace(self._facts, vendor=card.vendor, card=card.name, vram=card.vram, capability=card.capability, driver=card.driver)

    def _drives_are(self, answer: tuple | None) -> None:
        if answer and answer[0] and self._facts:
            self._facts = replace(self._facts, drives=tuple(answer[0]), plugged=answer[1][0], battery=answer[1][1])

    def _line_is(self, costs: bool | None) -> None:
        if self._facts:
            self._facts = replace(self._facts, metered=costs)

    def _find_theirs(self) -> engine_doctor.Found | None:
        """A ComfyUI of the person's own on this computer. Named, never used by itself."""
        for path in (*gimp_side.gimp_comfy_dirs(), *(candidate.path for candidate in comfy_setup.detect_comfy())):  # first the one Roodini in GIMP works with
            if not engine_removal.ours(path):
                found = engine_doctor.look_at(path)
                if found.kind in ("good", "old"):
                    return found if found.path else replace(found, path=str(path))
        return None

    def _theirs_is(self, found: engine_doctor.Found | None) -> None:
        if found is None:
            return
        self._found = self._found if self._usable() else found
        if self._question and self._question.way == "here" and self._sort != "win32":
            self._question.way = THEIRS  # the app of its makers was installed and started once: this is what it waited for

    def _this_is(self, found: engine_doctor.Found | None) -> None:
        self._found = found or self._found

    def _system(self, q: _Question | None) -> str:
        """win32 also where another system has a ComfyUI already: then the question is the same as on Windows."""
        if self._sort is None:
            self._sort = computer.system()
        ready = q is not None and q.way == THEIRS and self._usable()
        return "win32" if ready or comfy_layout(self.app.settings.comfy_dir) is not None else self._sort

    # ================================================== facts of a moment ==================================================

    def _entries(self) -> list:
        """The catalog; the shipped one where the app keeps none."""
        if self.app.catalog:
            return self.app.catalog
        if self._shipped is None:
            self._shipped = catalog.load_merged(plugin_dir=getattr(self.app, "plugin_dir", None), base=self.base)
        return self._shipped

    def _manifest(self) -> comfy_setup.SetupManifest:
        if self._list is None:
            self._list = comfy_setup.load_manifest()
        return self._list

    def _comfy_dir(self, wish: Wish) -> str:
        folder = setup_state.engine_folder(wish)
        return str(folder) if folder is not None else self.app.settings.comfy_dir

    def _bytes_of(self, model: str) -> int:
        return next((e.total_size for e in self._entries() if e.id == model), 0)

    def _engine_bytes(self, build: str) -> int:
        return setup_plan.archive_of(build, self._manifest())[0]

    def _model(self, part: str) -> str:
        """The model a part has here: the one of the wish, else the better one this computer runs, else the smaller."""
        if part not in PARTS:
            return part
        wish = self.wish
        for model in PARTS[part]:
            if wish and model in wish.models:
                return model
        if self._facts is not None:
            for model in setup_plan.models_for(self._facts, setup_plan.build_for(self._facts), self._entries())[0]:
                if PART_OF[model] == part:
                    return model
        return PARTS[part][-1]

    def _present(self, comfy_dir: str) -> dict[str, str]:
        """part: the model of it that is here, whole."""
        root, by_id = catalog.default_models_root(comfy_dir), {e.id: e for e in self._entries()}
        out = {}
        for part, models in PARTS.items():
            for model in models:
                entry = by_id.get(model)
                if entry and part not in out and all(catalog.file_installed(root, f) for f in entry.files if f.role != catalog.PREVIEW_ROLE):
                    out[part] = model
        return out

    def _ours(self, model: str) -> bool:
        """Roodini has brought this part, so it may take it off without a question. Manage models asks one, and can delete the others."""
        wish = self.wish or Wish()
        comfy_dir, entry = self._comfy_dir(wish), next((e for e in self._entries() if e.id == model), None)
        engine = "" if wish.got.get(model) == BEFORE else comfy_dir  # it lay there already: then a note has to say so
        return entry is not None and uninstall_plan.brought(entry, catalog.default_models_root(comfy_dir), self.base, engine)

    def _lacks(self) -> bool:
        """Roodini's tools have no engine on this computer, or not one model for it."""
        if comfy_layout(self.app.settings.comfy_dir) is None:
            return True
        return not self._present(self.app.settings.comfy_dir) and not self.app.installed_models("remove")

    def _used_here(self) -> bool:
        """One of the tools works on this computer (engine_routes)."""
        if self.scene.local is not None:
            return self.scene.local
        said, paid = read_json(self.profile / "engine-routing.json", tries=2), read_json(self.profile / "cloud-services.json", tries=2)
        if said.get("shared", "managed") != "managed":
            return False
        services = paid.get("providers")
        if paid.get("enabled") and isinstance(services, dict) and any(isinstance(row, dict) and row.get("enabled") for row in services.values()):
            return False  # somebody who works with a paid service has chosen already; the card stays in Settings
        routes = said.get("routes")
        return not said.get("enabled") or not isinstance(routes, dict) or "shared" in routes.values()

    def _tool_here(self, part: str) -> bool:
        """The tool that a notice about ``part`` speaks of works on this computer, and not on another one (engine_routes)."""
        said = read_json(self.profile / "engine-routing.json", tries=2)
        routes, tool = said.get("routes") if said.get("enabled") else None, {"select": "select", "change": "edit", "all": ""}.get(part, "remove")
        return not tool or not isinstance(routes, dict) or routes.get(tool, "shared") == "shared"

    def _drive_name(self, place: str) -> str:
        if computer.WINDOWS:
            return place[:1].upper() or "C"
        return setup_plan.drive_of(_with_drive_of(self._facts, place), place).said if self._facts else "/"

    def _size_on_drive(self, wish: Wish, models=None) -> int:
        """What the AI takes: with the parts that are there, or with ``models`` once they are."""
        there = self._present(self._comfy_dir(wish)).values() if models is None else models
        return setup_plan.archive_of(wish.build, self._manifest())[1] + sum(map(self._bytes_of, there))

    def _stranger(self, model: str) -> Path | None:
        """The file that has the name of one of a model's, but is not it. Or a link of the person's, for that file or its folder, to a place
        that is not there right now."""
        entry = next((e for e in self._entries() if e.id == model), None)
        if entry is None or self.wish is None:
            return None
        root = catalog.default_models_root(self._comfy_dir(self.wish))
        for f in (f for f in entry.files if f.role != catalog.PREVIEW_ROLE):
            path = root / f.dest
            if away := downloads.leads_nowhere(path):
                return away
            if path.is_file() and not catalog.file_installed(root, f):
                return path
        return None

    # ================================================== every button ==================================================

    def _prepare(self, action: str, part: str, shown: str) -> Any:
        """What a press has to wait for: another window of Roodini that lets go, a folder that lies on a disk which sleeps or on a
        computer which is away, this computer's card."""
        if action not in READS and not self.host.ours:
            self._take_host(5.0)
        if action == "folder":
            return engine_doctor.look_at(Path(part)) if shown == THEIRS else computer.check_place(part, 0)
        if action in OF_A_PART and self._facts is None and not (self.wish and self.wish.made):
            return self._look_at_the_computer()  # the wish for what is here begins with it
        return None

    def _perform(self, action: str, part: str, shown: str, ready: Any) -> None:
        if action not in READS and not self._keep_host():
            self.opened = True  # another window of Roodini shows the setup and does not let go: say so
            return
        if action in OF_A_PART and ready is not None and self._facts is None:
            self._facts_are(ready)
        if action in OF_A_PART and shown != "fault" and not (self.wish and self.wish.made) and comfy_layout(self.app.settings.comfy_dir) is None:
            self.opened = True  # no engine, and nobody was asked yet: the question comes first
            self._turn_to("")
            return
        self._shown = shown
        if action != "details":
            self._log = ()
            self._stayed.clear()
        self._note = ""
        if action == "folder":
            self._do_folder(part, ready)
        else:
            getattr(self, "_do_" + action)(part)

    def _turn_to(self, page: str) -> None:
        """Open a page, or with "" what stands under all of them."""
        if page and self._page != page:
            self._back.append(self._page)
        elif not page:
            self._back = []
        self._page = page
        self._note, self._log = "", ()
        if page != "fault":
            self._again, self._again_at, self._fault = [], 0.0, ""

    def _do_ways(self, _part: str) -> None:
        self._turn_to("ways")

    def _do_what(self, _part: str) -> None:
        self._turn_to("what")

    def _do_place(self, _part: str) -> None:
        self._asking_now().no = ("", {})
        self._turn_to("place")

    def _do_theirs(self, _part: str) -> None:
        self._turn_to(THEIRS)

    def _do_service(self, _part: str) -> None:
        self._turn_to("service")

    def _do_off(self, _part: str) -> None:
        self._turn_to("off")

    def _do_back(self, _part: str) -> None:
        self._page = self._back.pop() if self._back else ""
        if not self._page and self.wish and self.wish.made and self._question == self._new_question():
            self._question = None  # nothing was chosen: the setup that is there goes on

    def _asking_now(self) -> _Question:
        self._question = self._question or self._new_question()
        return self._question

    def _do_folder(self, _folder: str, answer: Any) -> None:
        """Windows' folder window was closed with a folder: is it one to use? ``answer``: what ``_prepare`` found there."""
        if self._shown == THEIRS:
            self._found = answer
            self._turn_to(THEIRS)
            return
        q = self._asking_now()
        why, blanks = answer
        if not why and self._facts is not None:
            p = self._propose(self._facts, _Question(place=blanks["path"]))
            if not p.models:  # not even the smallest set fits
                why, blanks = "room", {**blanks, "free": room(p.free), "n": room(p.need + setup_plan.KEEP_LEAST, needed=True)}
        if why:
            q.no = why, blanks
            self._turn_to("place")
            return
        q.way, q.place, q.no = "here", blanks["path"], ("", {})
        self._turn_to("")

    def _do_use(self, part: str) -> None:
        """The bright button of "place", "ways" and "theirs"."""
        if self._shown == "place":
            q = self._asking_now()
            usual = self._propose(self._facts, _Question()).engine_dir if self._facts else ""
            q.place, q.no = "" if part == usual else part, ("", {})
            self._turn_to("")
        elif self._shown == THEIRS:
            if self._usable():
                self._asking_now().way = THEIRS
                self._turn_to("")
        elif part == THEIRS:
            self._turn_to(THEIRS)
        elif part in OTHER_WAYS:
            if self.window:  # PhotoCraft still has to come: the same question, with less to load
                self._asking_now().way = part
                self._turn_to("")
            else:
                self._go_another_way(part)
        elif part == "here":
            wish = self.wish
            self._turn_to("")
            if wish and wish.made and wish.way == "here" and os.path.exists(Path(wish.engine_dir).anchor or "/"):
                self._question = None
                failed = [i.key for i in standing(wish, self.base, self._entries(), self._comfy_dir(wish)) if i.state == "failed"]
                if failed and self._keep_host():
                    self._press(*failed)  # she comes from a trouble, and stays with this computer: once more
                if failed or not self._engine(wish).get("cpu"):
                    return
                # The AI does without a graphics card so far. There may be a new one, or a new driver: the question is asked again.
                self._facts = None
                self._asked.pop("this computer", None)
            q = self._asking_now()
            q.way, q.anyway = "here", True  # its row said that Windows will probably block it

    def _go_another_way(self, way: str) -> None:
        """The AI does not run on this computer, or not now. What is here stays, and what is on its way comes to rest."""
        if not self._keep_host():
            return
        old = self.wish or Wish()
        told = [k for k in old.once if k != "address"]
        if not self.window:
            told.append("address")  # its card opens with this press; chosen before PhotoCraft it waits until that is there (``next_card``)
        self.wish = Wish(made=time.time(), way=way, lesson=dict(old.lesson), once=told, hidden=old.hidden and bool(old.made))
        self._question, self._more = None, ()
        self._save()
        self._drop_unwanted(self.wish)
        self.opened = False
        self._turn_to("")

    def _do_computer(self, _part: str) -> None:
        self._go_another_way("computer")

    def _do_paid(self, _part: str) -> None:
        self._go_another_way("paid")

    def _do_start(self, _part: str) -> None:
        """"Set it up". Nothing has been loaded before this press, and everything is wanted from now on."""
        q = self._question
        if q is None:
            return  # the second click of a double click: the question is answered, and what was chosen is on its way
        if self._shown == "sac_first":  # "Try it here anyway": first she sees how much that is, and where it goes
            q.anyway = True
            self._turn_to("")
            return
        if q.way in OTHER_WAYS:
            self._go_another_way(q.way)
            return
        if self._facts is None:
            return
        p, old = self._propose(self._facts, q), self.wish or Wish()
        if not p.models:
            return  # no drive has room any more: the next look says so
        own = q.way == "here"
        if own and p.engine and not computer._can_write(Path(p.engine_dir)):  # the root of a drive, on a computer that somebody else looks after
            q.no = "write", {}
            self._turn_to("place")
            return
        if not self.app.settings.autostart:  # Roodini starts the engine from now on, whatever was chosen in Settings before
            self.app.settings.autostart = True
            self.app._save_settings()
        same = own and _same_path(old.engine_dir, p.engine_dir)
        wish = Wish(way=q.way, engine_dir=p.engine_dir if own else "", build=p.build if own else "", models=list(p.models), not_planned=dict(p.not_planned),
                    lesson=dict(old.lesson), once=list(old.once),
                    proven={k: said for k, said in old.proven.items() if k == ENGINE or setup_state.there(old, k, self._entries(), self._comfy_dir(old))} if same else {})
        if own:
            self._name_the_engine(wish)
            if self._engine(wish).get("cpu") and wish.build != "cpu":
                self._want_a_test(wish)  # it works without the card so far
        elif not _same_path(self.app.settings.comfy_dir, self._found.path):
            self._work_with(self._found.path)
            self.app.server.request_stop()  # the one that runs now is another one
        self._take_off_no_more(*wish.models)
        wish.made = time.time()  # not before: what is asked for later than this was asked for by itself (_after_its_test)
        # An engine for another card lies there and works: it does, until the right one is here.
        press(wish, self.base, *wish.items(), fresh=own and p.engine and comfy_layout(self._comfy_dir(wish)) is not None)
        self.wish, self._question, self._more, self._ready = wish, None, (), None
        self._speed, self._looks = _Speed(), Looks()
        self.opened = False
        self._turn_to("")
        self._drop_unwanted(wish)
        self._gave_add_ons = False
        if not own:  # what is there already is hers, and is never offered to be taken off
            wish.got = {m: BEFORE for m in self._present(self.app.settings.comfy_dir).values() if m in wish.models}
            self._save()
        if not self.scene.hold:
            self._items(self.host.ours)  # the first of the two looks that find everything missing

    def _work_with(self, folder: str) -> None:
        """The tools use this ComfyUI from now on. The person's own models in it are looked for beside everything else, because that
        reads something of each."""
        self.app.use_comfy_dir(folder)
        self._aside(f"the models in {folder}", self.app.look_for_own_files, lambda _nothing: None)

    def _name_the_engine(self, wish: Wish) -> None:
        """The tools go on with the engine they have until its successor has started. Without one the new folder is named at once, so that
        the parts can be queued together with it."""
        folder, now = Path(wish.engine_dir) / ENGINE_FOLDER, self.app.settings.comfy_dir or ""
        self._stop_taking_off(wish)
        if _same_path(now, folder):
            return
        if comfy_layout(now) is not None:
            wish.previous = now
        else:
            self.app.expect_engine(Path(wish.engine_dir))

    def _give_add_ons(self, wish: Wish) -> None:
        """A ComfyUI of the person's own gets the add-ons that small removals need, where it has not got them. The worker puts them in.
        Asked for once: what fails there must not begin again for ever."""
        if (wish.way == THEIRS and not self._gave_add_ons and not wish.paused and not wish.finished and SMALL in wish.items()
                and comfy_layout(self.app.settings.comfy_dir) is not None):
            self._gave_add_ons = True
            self.app.queue_node_install(SMALL, opencv=False)  # no Python package into what is hers

    @staticmethod
    def _stop_taking_off(wish: Wish) -> None:
        """It was being taken off, and is wanted again."""
        if engine_removal.begun(wish.engine_dir):
            comfy_setup.set_engine(Path(wish.engine_dir), off=0)

    def _want_a_test(self, wish: Wish) -> None:
        """An engine that is there and works is to prove itself once more, without loading a byte: its state file says so, as after a
        test that had to do without the card, until the next one is over. So the wish outlives a restart, and a test that fails leaves
        its reason."""
        place = Path(wish.engine_dir)
        if comfy_layout(place / ENGINE_FOLDER) is None or engine_state(place).get("why"):
            return
        lock = hold(place / engine_removal.LOCK, 0.3)
        if lock is None:
            raise PermissionError(errno.EACCES, "another Roodini works on the engine", str(place))
        try:
            comfy_setup.set_engine(place, folder=ENGINE_FOLDER, step="done", why=AGAIN)
        finally:
            lock.close()

    # ---- how it goes on

    def _do_pause(self, _part: str) -> None:
        self._end_check()
        self._stored().paused = True
        self._save()

    def _do_go_on(self, _part: str) -> None:
        self._stored().paused = False
        self._save()

    def _do_now(self, _part: str) -> None:
        """The worker ends a wait when the wish was written."""
        self._speed = _Speed()
        self._stored()
        self._save()

    def _stored(self) -> Wish:
        """The wish; for an artist who came before the setup, one for what is here."""
        if self.wish is None or not self.wish.made:
            self.wish, self._question = self._wish_for_what_is_here(), None
            self._save()
        return self.wish

    def _wish_for_what_is_here(self) -> Wish:
        """What an artist has who came before the setup. One more part does not make a beginner: no lesson, and nothing opens by itself."""
        old, now, comfy_dir = self.wish or Wish(), time.time(), self.app.settings.comfy_dir
        own, there = engine_removal.ours(comfy_dir), self._present(comfy_dir)
        self._facts = facts = self._facts or computer.look()
        build = setup_plan.build_for(facts)
        left = {**dict.fromkeys(self._too_old_for(comfy_dir if own else ""), "old"), **setup_plan.models_for(facts, build if own else THEIRS, self._entries())[1]}
        models = list(there.values())
        return Wish(made=now, way="here" if own else THEIRS, engine_dir=str(Path(comfy_dir).parent) if own else "", build=build if own else "", models=models,
                    not_planned={p: why for p, why in left.items() if p not in there}, got=dict.fromkeys([*([ENGINE] if own else []), *models], now if own else BEFORE), finished=now,
                    lesson=dict.fromkeys(LESSONS, "skipped"), once=[*old.once, *(p for p in there if p not in old.once)], hidden=True)

    def _take_off_no_more(self, *models: str) -> None:
        """She has taken a part off and wants it again at once: a file that still lies there need not go, also when the worker is at it
        already. It may read 6 GB before, or wait for a program that holds the file. The same when all of it goes."""
        for path in (self.base / "tasks").glob("*.json"):
            if not path.name.endswith(".running.json"):
                task = read_json(path, tries=2)
                if task.get("type") == "remove" and task.get("model_id") in models:
                    engine_removal.quietly(path.unlink)
        now = setup_state.worker_said(self.base)["current"]
        if now.get("type") == "remove" and now.get("model_id") in models:
            engine_removal.quietly(lambda: (self.base / "tasks" / "cancel").write_text(str(time.time()), encoding="utf-8"))

    def _press(self, *keys: str, fresh: bool = False, herself: bool = True) -> None:
        """Whatever is wanted (again): by a button, or because what it waited for has come (``herself`` False: no card opens for it)."""
        wish = self._stored()
        wish.told = [k for k in wish.told if k == "more_now"]  # a trouble that comes again is a new one, an answer is an answer
        if herself and wish.lesson.get("sky") != "skipped":
            wish.hidden = False
        for key in keys:
            if key != ENGINE:
                wish.proven.pop(key, None)
            wish.not_planned.pop(PART_OF.get(key, ""), None)
        if ENGINE not in (*keys, *wish.asked) and wish.build != "cpu" and self._made_for_the_processor(wish.engine_dir) and any(k != SMALL for k in keys):
            keys, fresh = (ENGINE, *keys), not setup_plan.same_archive("cpu", wish.build)  # the large parts need the card that is there now
        if fresh:  # a new engine: what failed on the old one says nothing about it
            wish.proven = {k: p for k, p in wish.proven.items() if k == ENGINE or p.get("ok")}
        self._take_off_no_more(*keys)
        if ENGINE in keys and wish.engine_dir:
            self._stop_taking_off(wish)
            if not fresh:
                self._want_a_test(wish)
        press(wish, self.base, *keys, fresh=fresh)
        if SMALL in keys:
            self._gave_add_ons = False

    def _key(self, part: str) -> str:
        return ENGINE if part in ("", ENGINE) else self._model(part)

    def _do_again(self, part: str) -> None:
        if self._shown == "fault":
            self._again_at = time.monotonic()  # the look that follows does it
            return
        self._press(self._key(part))

    def _do_retest(self, part: str) -> None:
        wish, key = self._stored(), self._key(part)
        if wish.cpu:  # she went on without the graphics card, and wants to know whether it works by now
            wish.cpu = False
            key = (ENGINE, key)
        self._press(*((key,) if isinstance(key, str) else key))

    def _do_get(self, part: str) -> None:
        self._press(self._key(part))

    def _do_more(self, _part: str) -> None:
        more, self._more = self._more, ()
        (self.wish.proven.get(ENGINE) or {}).pop("more", None)
        self._turn_to("")
        self._press(*more)

    def _do_first(self, part: str) -> None:
        self._stored().first = self._key(part)
        self._press(self._key(part))

    def _do_redo(self, _part: str) -> None:
        self._press(ENGINE, fresh=True)
        self._turn_to("")

    def _do_repair(self, _part: str) -> None:
        wish = self._stored()
        wish.build = self._build_now(wish)
        self._do_redo("")

    def _build_now(self, wish: Wish) -> str:
        """The build a repair gets: the one for the card that is in this computer now, as far as that is known."""
        return self._build_for(self._facts, wish.engine_dir) if self._facts else wish.build

    def _do_other_build(self, _part: str) -> None:
        self._stored().build = "cu126"
        self._do_redo("")

    def _do_no_card(self, _part: str) -> None:
        wish = self._stored()
        setup_state.go_without_card(wish, self.base)
        if comfy_layout(self._comfy_dir(wish)) is None or not engine_state(wish.engine_dir).get("cpu"):
            self._press(ENGINE)  # it has not run without the card yet: once more, on the processor from the beginning

    def _do_without(self, part: str) -> None:
        """Go on without this part. Nothing is deleted. Without the engine there is no AI here: then the other ways are the answer."""
        wish, model = self._stored(), self._key(part)
        if model == ENGINE:
            self._turn_to("ways")
        else:
            self._goes(wish, model, 0.0)
            self._save()

    def _do_remove(self, part: str) -> None:
        """Take a part off: its files go, and it does not come back by itself."""
        wish, model = self._stored(), self._key(part)
        if model == ENGINE or not self._ours(model):
            return
        self._goes(wish, model, time.time())
        if not (wish.proven.get(model) or {}).get("ok"):  # else it still works, should its files not go. One that comes again is tried again
            wish.proven.pop(model, None)
        self._save()
        if not self.scene.busy:
            self.app.server.request_stop()  # the engine holds the file of a model it has loaded; the next job starts it again
        self.app.remove_model(model)

    # ---- closing

    def _do_later(self, _part: str) -> None:
        self._close()

    def _do_hide(self, _part: str) -> None:
        self._close()

    def _do_close(self, _part: str) -> None:
        self._close()

    def _close(self) -> None:
        """A trouble that was closed does not open by itself again; a calm card that came by itself says once where it is to be found."""
        self._stayed.clear()
        wish, shown, by_itself, fault = self.wish, self._shown, not self.opened, self._page == "fault"
        if fault and shown == "room" and wish and wish.made:
            fault = False  # the drive is as full for the setup as it was for the press: she has been told
        self.opened = False
        self._turn_to("")
        if self.window or not shown or fault or shown in ("adopt", "elsewhere", "fault", "taking") or not self.host.ours:
            return  # a window itself closes, and leaves everything as it was
        if wish and wish.made:
            self._question = None
            if shown in (*setup_view.HARD.values(), *(setup_view.SOFT[k] for k in setup_view.ASKS), "part", "more_now"):
                wish.told = list(dict.fromkeys([*wish.told, shown]))
                if self._bar == w.BAR["needs"] and "needs" not in wish.once:
                    wish.once.append("needs")
                    self._notices.append(w.ONCE["needs"])
            elif shown in ("own", "tools"):
                wish.lesson["own"] = "skipped" if shown == "own" else "done"
            elif by_itself or shown == "paused":  # that one would come back at once by itself, and look as if nothing had happened
                wish.hidden = True
                said = "rests" if wish.paused else "closed"
                if said not in wish.once and not wish.finished:
                    wish.once.append(said)
                    self._notices.append(w.ONCE[said])
        else:
            self.wish = wish = wish or Wish()
            wish.hidden = True  # the question was closed: it does not come by itself again, and Settings keeps it
        self._note_down()  # a full drive must not hold the card open

    # ---- pages of others

    def _do_link(self, key: str) -> None:
        """A name or a license of "What gets installed". The address comes from here or from the catalog, never from the screen."""
        name, _, license_ = key.partition(".")
        entry = next((e for e in self._entries() if name in PARTS and e.id == self._model(name)), None)
        page, terms = (entry.page, entry.license_url) if entry else LINKS.get(name, ("", ""))
        _open_page(terms or page if license_ else page)

    def _do_nvidia(self, _part: str) -> None:
        _open_page(PAGES["nvidia"])

    def _do_sac(self, _part: str) -> None:
        _open_page(PAGES["sac"])

    def _do_browser(self, _part: str) -> None:
        _open_page(PAGES["browser"])

    def _do_storage(self, _part: str) -> None:
        _open_page(PAGES["storage"])

    def _do_release(self, _part: str) -> None:
        _open_page(PAGES["release"])

    def _do_comfy_page(self, _part: str) -> None:
        _open_page(PAGES["comfy_page"])

    def _do_guide(self, _part: str) -> None:
        _open_page(brand.install_guide())

    def _do_open_folder(self, part: str) -> None:
        if self._shown == "gone":
            _open_folder(Path(self._removed.kept))
            return
        wish, key = self.wish or Wish(), self._key(part)
        spot = self._stranger(key)
        _open_folder(spot.parent if spot else Path(wish.engine_dir) if key == ENGINE and wish.engine_dir else catalog.default_models_root(self._comfy_dir(wish)))

    def _do_details(self, _part: str) -> None:
        """The last lines of the log that names the reason. They stay on this computer; Copy is up to the person."""
        failed = self._shown == "fault" or bool(self._fault)
        self._log = () if self._log else (self._trace if failed else self._read_log()) or (w.NOTE["nothing"],)

    def _read_log(self) -> tuple[str, ...]:
        engine = self._shown in {screen for code, screen in setup_view.HARD.items() if code not in ("hash", "notfound", "exists")}
        tool = self._shown == "part" and bool(self.wish) and any(p.get("ok") is False for p in self.wish.proven.values())
        for name in ("engine-test.log", "comfyui.log", "roodini.log") if engine else ("comfyui.log", "roodini.log") if tool else ("roodini.log",):
            try:
                with open(self.base / name, "rb") as f:
                    f.seek(max(0, f.seek(0, os.SEEK_END) - 256 * 1024))
                    lines = _lines([f.read().decode("utf-8", "replace")])
            except OSError:
                continue
            if lines:
                return tuple(lines[-LOG_LINES:])
        return ()

    # ---- check everything

    def _do_check(self, _part: str) -> None:
        wish = self._stored()
        root, files = catalog.default_models_root(self._comfy_dir(wish)), []
        for entry in (e for e in self._entries() if e.id in wish.models and e.id not in wish.left_out):
            files += [(entry.id, root / f.dest, f.sha256, f.size or 0) for f in entry.files if f.sha256 and (root / f.dest).is_file()]
        if self._checking is not None:
            self._checking.stop.set()
        self._checking = check = _Check(total=max(1, sum(f[3] for f in files)))
        self._turn_to("check")
        self.opened = True
        self._aside(f"the files {id(check)}", lambda: self._read_files(files, check), lambda bad: self._files_are(check, bad or []))

    @staticmethod
    def _read_files(files: list, check: _Check) -> list[tuple[str, Path]]:
        """The files whose contents are not what the catalog says, or cannot be read any more."""
        bad = []
        for model, path, sha256, size in files:
            digest, before = hashlib.sha256(), check.read
            try:
                with open(path, "rb") as f:
                    while block := f.read(4 << 20):
                        if check.stop.is_set():
                            return []
                        digest.update(block)
                        check.read += len(block)
                right = digest.hexdigest() == sha256
            except (PermissionError, FileNotFoundError):  # held for the moment, or taken off meanwhile: that says nothing about it
                right = True
            except OSError:
                right = False
            check.read = before + size
            if not right:
                bad.append((model, path))
        return bad

    def _files_are(self, check: _Check, bad: list) -> None:
        if self._checking is not check or check.stop.is_set():
            return
        if bad:
            self._end_check()
            self._aside("the damaged files", lambda: self._put_away(bad), lambda renamed: self._load_again(bad, renamed or []))
            return
        check.phase = "engine"
        if self.wish.engine_dir:
            if not self.scene.busy:
                self.app.server.request_stop()  # one that runs may fill the card's memory, and its test needs some too
            self._press(ENGINE, herself=False)  # it is there, so it is only tested
        else:
            self._test_the_tools(check)

    def _put_away(self, bad: list) -> list[str]:
        """Damaged files make room for whole ones. Only what Roodini has loaded itself is deleted. Any other one may be a file of the
        person's with the same name: it is only renamed. Returns the new names."""
        renamed: list[str] = []
        while self.scene.busy and not self._left:
            time.sleep(0.5)
        if self._left:
            return renamed  # the next check finds them again
        self.app.server.request_stop()  # the engine holds the file of a model it has loaded
        end = time.monotonic() + 30
        for _model, path in bad:
            if uninstall_plan.loaded(self.base, path):
                engine_removal.patiently(lambda path=path: path.unlink(missing_ok=True), path, end)
            else:
                new = _free_name(path)
                engine_removal.patiently(lambda path=path, new=new: os.replace(path, new), path, end)
                renamed.append(new.name)
        return renamed

    def _load_again(self, bad: list, renamed: list[str]) -> None:
        self._press(*dict.fromkeys(model for model, _path in bad), herself=False)
        self._note = w.NOTE["damaged"].format(names=join([w.TOOL[PART_OF[m]] for m, _path in bad]))
        if renamed:
            self._note += " " + w.NOTE["renamed"].format(files=join(renamed))

    def _test_the_tools(self, check: _Check) -> None:
        check.phase = "tools"
        self.wish.proven = {k: p for k, p in self.wish.proven.items() if k == ENGINE}
        self._note_down()

    def _check_goes_on(self, wish: Wish, engine: Item | None, done: set[str]) -> None:
        """The engine's test is over, or every tool has answered."""
        check, tools = self._checking, [m for m in done if m != ENGINE]
        if check.phase == "engine":
            if engine is None or engine.state == "done":
                self._test_the_tools(check)
            elif engine.state in ("failed", "removed"):
                self._end_check()  # its reason has a screen
        elif check.phase == "tools" and all(m in wish.proven for m in tools):
            self._end_check()
            if all(wish.proven[m].get("ok") for m in tools):
                self._turn_to("checked")

    def _end_check(self) -> None:
        self._checking = None
        if self._page == "check":
            self._turn_to("")

    def _do_stop(self, _part: str) -> None:
        if self._checking is not None:
            self._checking.stop.set()
        self._end_check()

    # ---- take the AI off

    def _do_off_yes(self, _part: str) -> None:
        self._stored()
        self._take_off()

    def _take_off(self, going_on: bool = False) -> None:
        if not self.wish.engine_dir or self._removing:
            return
        self.wish.finished = time.time()  # nothing of it is wanted any more, also when the computer goes off in the middle
        self._note_down()
        self._end_check()
        self._removing, self._progress = True, 0.0
        self._drop_unwanted(Wish())  # nothing of the setup is wanted any more
        self._take_off_no_more(*PART_OF)
        self._turn_to("")
        self.opened = True
        place = Path(self.wish.engine_dir)
        parts = uninstall_plan.with_the_engine(self._entries(), place / ENGINE_FOLDER, self.base)

        read = 0.0  # the share of the bar for files that have to be read before

        def reading(done: int, total: int) -> None:
            nonlocal read
            read = 0.8
            self._progress = max(self._progress or 0.0, read * done / max(1, total))

        def say(done: int, total: int) -> None:  # after a file that was held it begins again, and the bar does not
            self._progress = max(self._progress or 0.0, read + (1 - read) * (done / total if total else 1.0))

        def work() -> engine_removal.Removed | bool:
            nonlocal parts
            server = self.app.server
            if not going_on:
                engine_removal.begin(place)  # before the minutes it may take to read its files
            server.request_stop()
            end = time.monotonic() + 40
            while server.read_state() and time.monotonic() < end and not self._left:
                time.sleep(0.2)
            server.send_worker_home()
            # Nobody is asked about each file, so one that nobody has noted is read first: it may be the person's.
            parts -= uninstall_plan.not_the_listed(self._entries(), place / ENGINE_FOLDER, self.base, parts, lambda: self._left, reading)
            while True:
                try:
                    # Another Roodini may have put a new engine there since. Nobody has asked for that one to go.
                    return engine_removal.take_off(place, parts, say, going_on=going_on) or False
                except engine_removal.Busy as err:  # it goes on by itself while this window is open, else at the next start
                    self._keep_trace("the engine is still held", err)
                    self._note = w.S["file_held"].lines[0]
                    if self._left:
                        raise
                    time.sleep(2.0)

        self._aside("taking the engine off", work, self._is_off)

    def _is_off(self, removed: engine_removal.Removed | bool | None) -> None:
        self._removing, self._progress, self._note = False, None, ""
        self._stayed.clear()
        if removed is False:
            self.opened = False
            return
        if removed is None:  # its trace is kept: Details shows it, and Try again goes on where it stopped
            self._turn_to("fault")
            self._again = [(self._take_off, None)]
            return
        old, self._removed = self.wish, removed
        self.wish = Wish(hidden=True, once=list(old.once), lesson=dict(old.lesson))
        self._save()
        setup_state.clear_queue(self.base)  # the worker has put back what it was at, and may start again
        self._question, self._more, self._ready, self._seen = None, (), None, None
        self._turn_to("gone")
        if old.previous and comfy_layout(old.previous) is not None:
            self._work_with(old.previous)

    @staticmethod
    def _gimp_too(engine_dir: str | Path) -> str:
        """GIMP's Roodini may work with the same engine, and would stand there without one."""

        try:
            return w.GIMP_TOO if any(_same_path(Path(used).parent, engine_dir) for used in gimp_side.gimp_comfy_dirs()) else ""
        except OSError:
            return ""

    # ---- Microsoft's runtime

    def _do_runtime(self, _part: str) -> None:
        if "Microsoft's runtime" not in self._asking:
            self._progress = 0.0
            self._aside("Microsoft's runtime", self._install_runtime, self._runtime_is)

    def _install_runtime(self) -> str | int:
        """The exit code of its installer, or a key of NOTE. Windows asks for its permission by itself."""
        spot = self.app.paths.temp / "VC_redist.x64.exe"

        def tell(done: int, _total: int | None, _speed: float) -> None:
            self._progress = 0.9 * done / RUNTIME_BYTES

        try:
            spot.parent.mkdir(parents=True, exist_ok=True)
            downloads.download_file(RUNTIME, spot, RUNTIME_BYTES, None, progress=tell)
        except downloads.DownloadError as err:
            self._keep_trace("Microsoft's runtime did not arrive", err)
            return "offline"
        self._progress = 0.95
        try:
            if photocraft_files.signed_by(spot) != RUNTIME_SIGNER:
                return "signer"
            return subprocess.run([str(spot), "/install", "/passive", "/norestart"], stdin=subprocess.DEVNULL, check=False).returncode
        except OSError as err:
            self._keep_trace("Microsoft's installer did not start", err)
            return getattr(err, "winerror", None) or err.errno or -1
        finally:
            engine_removal.quietly(spot.unlink)

    def _runtime_is(self, code: str | int | None) -> None:
        self._progress = None
        if code in (0, 1638):  # 1638: a newer one is there already
            self._press(ENGINE)
        elif code in (3010, 1641):
            self._note, self._tried_runtime = w.NOTE["restart"], True  # the files are there, but only the next start of Windows uses them
        elif isinstance(code, str):
            self._note = w.NOTE[code]
        elif code != 1602:  # 1602: she said no, and knows it
            self._note = w.NOTE["installer"].format(code=-1 if code is None else code)


# ================================================== helpers ==================================================


def _goes_on_with(err: BaseException | None) -> str:
    """The screen of a fault that ends by itself: a full drive, or a file another program holds. "" for every other one. The core puts
    some of them into sentences of its own, with what Windows said behind them."""
    while err is not None:
        if getattr(err, "errno", None) == errno.ENOSPC or getattr(err, "winerror", None) in (39, 112):
            return "room"
        if isinstance(err, PermissionError):
            return "file_held"
        err = err.__cause__
    return ""


def _not_here() -> tuple[str, ...]:
    """Buttons that lead nowhere on this system: only Windows has a page of its own for what takes room."""
    return () if computer.WINDOWS else ("storage",)


def _number(value: Any) -> float:
    """What another process wrote down as a number, 0 for anything else."""
    return float(value) if isinstance(value, (int, float)) else 0.0


def _same_path(one: str | Path | None, other: str | Path | None) -> bool:
    return bool(one and other) and os.path.normcase(os.path.abspath(one)) == os.path.normcase(os.path.abspath(other))


def _still_to_come(look: setup_view.Look) -> int:
    """Bytes of the wanted parts that are not on the drive yet."""
    return sum(max(0, look.sizes.get(i.part, 0) - setup_view.loaded(i, look.sizes.get(i.part, 0))) for i in look.items if i.state not in ("done", "removed"))


def _with_drive_of(facts: Facts, place: str) -> Facts:
    """The facts with the drive of ``place``, when it is one that Roodini does not propose by itself."""
    if place and not computer.WINDOWS:  # "/" is the beginning of every folder there, also of one on another disk
        disk = replace(computer.whole_disk(Path(place).resolve()), windows=False)
        if not place.startswith(disk.root):  # a link leads to that disk
            disk = replace(disk, root=place)
        return facts if disk.root in [d.root for d in facts.drives] else replace(facts, drives=(*facts.drives, disk))
    if not place or any(place.upper().startswith(d.root.upper()) for d in facts.drives):
        return facts
    return replace(facts, drives=(*facts.drives, Drive(Path(place).anchor or place, computer.free_on(place) or 0, usable=False)))


def _ask_folder(title: str, begin: str) -> str:
    """Windows' own folder window."""
    from tkinter import filedialog

    return filedialog.askdirectory(title=title, initialdir=begin or None, mustexist=True) or ""


def _open_page(address: str) -> None:
    if address.startswith("ms-settings:"):
        os.startfile(address)  # type: ignore[attr-defined]
    elif address.startswith(("https://", "http://")):
        webbrowser.open(address, new=2)


def _open_folder(folder: Path) -> None:
    folder = next((p for p in (folder, *folder.parents) if p.is_dir()), folder)
    if sys.platform == "win32":
        os.startfile(folder)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)])


def _lines(pieces: list[str]) -> list[str]:
    """What goes under Details: no colour codes, no keys, and nobody's name in a path."""
    text, home = redact(strip_ansi("".join(pieces))), str(Path.home())
    folders = [home, _short_name(home)] if len(home) > 3 else []
    for spelling in dict.fromkeys(s for f in folders for s in (f, f.replace("\\", "/"), f.replace("\\", "\\\\"))):
        text = re.sub(re.escape(spelling), "%USERPROFILE%", text, flags=re.IGNORECASE)
    return [line.rstrip() for line in text.replace("\r", "\n").split("\n") if line.strip()]


def _short_name(folder: str) -> str:
    """Windows' other name for a folder ("ZOFIAK~1"), in which the way to a temporary file often stands in a log."""
    if sys.platform != "win32":
        return folder
    name = ctypes.create_unicode_buffer(1000)
    return name.value if ctypes.windll.kernel32.GetShortPathNameW(folder, name, 1000) and name.value else folder


def short_path(path: str | Path) -> str:
    """A path as it fits a sentence: without the way to the person's own folder. Outside Windows "~/" stands for that, as everywhere
    there: a Mac has a Library of the whole computer too."""
    home = str(Path.home())
    if not str(path).lower().startswith(home.lower() + os.sep):
        return str(path)
    return ("" if sys.platform == "win32" else "~/") + str(path)[len(home) + 1:]


def _free_name(path: Path) -> Path:
    n = 1
    while (spot := path.with_name(f"{path.name}.damaged{n if n > 1 else ''}")).exists():
        n += 1
    return spot


def _pair(version: Any) -> tuple[int, int] | None:
    """A driver's version as the engine's test noted it: "591.44" or [591, 44]."""
    try:
        major, minor = str(version).split(".")[:2] if isinstance(version, str) else list(version)[:2]
        return int(major), int(minor)
    except (TypeError, ValueError):
        return None


def _dotted(version: tuple[int, int]) -> str:
    return f"{version[0]}.{version[1]:02d}"
