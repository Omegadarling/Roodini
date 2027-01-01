# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The window before PhotoCraft: one question, then Roodini and PhotoCraft are put in place and opened without another one.
With ``--still`` it is the small window that goes on with the setup while PhotoCraft is closed.

``Before`` does the work, on a thread of its own. It keeps no list of what is done: after every step it looks at the
computer again and takes the first thing that is missing (``next_step``). So the window can be closed at any moment, and
the next one goes on. ``Window`` shows its ``view`` and hands it the buttons. What the AI needs, with its screens and most
of its buttons, belongs to ``setup_run.Setup``; ``setup_draw`` draws the screens of both.

Nothing is loaded before the person said yes, and nothing ends in silence: what goes wrong is a screen with a reason, a
message of Windows at the very least."""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import importlib
import importlib.util
import io
import logging
import os
import queue
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from roodini import setup_plan
from roodini.downloads import PAUSES, DownloadError, part_path
from roodini.setup_state import HOST_LOCK, HOST_WANTED, Wish
from roodini.shared_files import held, hold, read_json

from . import __version__, in_front, install, own_engine, profiles, scale, setup_view, starting
from . import photocraft_files as pf
from . import setup_words as w
from .setup_view import View

ICON = str(Path(__file__).with_name("static") / "joey.ico")
WIDTH = 488  # design pixels
WINDOW_ACTIONS = ("photocraft", "pc_page", "pc_update", "pc_alone", "find")  # setup_run's: buttons for whoever has the window
ENTER_AFTER = 0.5  # seconds: until then a key or a click was meant for the screen before, or for the black window
LOOK_EVERY = 3.0  # seconds between two looks for a PhotoCraft that the person installs ...
LOOK_OFTEN = 1.0  # ... and for one that is being closed
GOES_ON = ("start",)  # "Set it up", "Update": the window stays from here on, and gets no smaller
BUSY_PAUSE = 10.0  # seconds until Windows Installer is asked again when it had another installation to do
NO_WORD = 120.0  # seconds without a word from the program that starts PhotoCraft, until this window says so
SAC_PAGE = "https://support.microsoft.com/en-us/topic/what-is-smart-app-control-285ea03d-fa88-4d56-882e-6698afdb7003"

# Screens that setup_words does not have, in the same manner.
OWN = {
    "older": w.s("A newer Roodini is here", "You have {old}. This download is {new}, which is older. Your settings, computers "
                 "and AI parts stay as they are.", main=w.OPEN_PC, more=[("start", "Go back to {new}")]),
    "close_open": w.s("Please close PhotoCraft", "This download cannot replace Roodini while PhotoCraft is open. Save your work "
                      "and close PhotoCraft. The rest goes on by itself, and PhotoCraft opens again.", more=[("later", "Not now")]),
    "pc_get": w.s("Roodini needs PhotoCraft", "Roodini works in PhotoCraft, a free photo editor, and it is not on this "
                  "computer. It comes from its makers and opens by itself.", main=("start", "Get PhotoCraft"),
                  more=[("find", "Choose where it is")]),
    "pc_new": w.s("Your PhotoCraft is too old for Roodini", "You have {have}, and Roodini needs {need} or newer. The new one "
                  "keeps your settings.", main=("start", "Update PhotoCraft"), more=[("later", "Later")]),
    "no_start": w.s("Roodini did not open", "Roodini could not find out why. A second try often helps. Your settings and "
                    "photos were not touched.", main=w.AGAIN, links=[w.DETAILS]),
}
COPY_REASON = {  # {reason} of "copy"
    "room": "Drive {drive} is full.",
    "held": "Another program is holding one of its files. Restart the computer once, then try again.",
    "taken": "Another Roodini on this computer has the same icons. Remove that one first, with its own uninstaller, then try again.",
    "damaged": "A file is missing in the download. Please download Roodini again.",
    "settings": "Your settings from before could not be copied.",
    "scanner": "One of its files was taken away at once. Virus scanners do that by mistake with new files.",
    "unknown": "Roodini could not find out why.",
}


def page(key: str, details: str = "", **blanks: Any) -> View:
    """One of the screens this window owns, with its words filled in."""
    screen = OWN.get(key) or w.S[key]
    done = blanks.get("done", "")
    blanks.setdefault("so_far", f" The {done} you have are kept." if done not in ("", "0 MB") else "")

    def fill(text: str) -> str:
        return setup_view.fill(text, blanks)

    def button(one: tuple[str, str]) -> tuple[str, str]:
        return one[0], fill(one[1])

    return View(key, fill(screen.title), [line for line in map(fill, screen.lines) if line.strip()], [], None,
                button(screen.main) if screen.main else None, tuple(map(button, screen.more)),
                tuple(map(button, screen.links)), details)


def without(view: View, *actions: str) -> View:
    """``view`` without buttons that would lead nowhere at this moment."""
    return replace(view, more=tuple(b for b in view.more if b[0] not in actions),
                   links=tuple(b for b in view.links if b[0] not in actions))


# what comes next: pure rules ------------------------------------------------------------------------------------------


def first_page(wish: Wish | None, old: str, new: str) -> str:
    """What the window begins with. ``old``: the version that is installed, or ""; ``new``: this one.

    "update" and "older" ask before they change what is installed; "open": all is done, PhotoCraft with Roodini opens;
    "getting": a setup that was cut off goes on without asking again; "ask": the one question."""
    if old and old != new:
        return "older" if pf.numbers(old) > pf.numbers(new) else "update"
    if wish is not None and wish.finished:
        return "open"
    return "getting" if wish is not None and wish.made else "ask"


@dataclass(frozen=True)
class Here:
    """One look at this computer."""

    installed: bool  # this version of Roodini is in its place, whole
    answered: bool = False  # the question was answered in this window ...
    noted: bool = False  # ... and setup.json has the answer
    photocraft: pf.Found | None = None
    running: bool = False  # PhotoCraft is open without Roodini, or with OpenFill
    open: bool = False  # PhotoCraft with Roodini is open


def next_step(here: Here) -> str:
    """The first line that is true."""
    if not here.installed:
        return "close_open" if here.open else "copy"
    if here.answered and not here.noted:
        return "note"
    if here.open:
        return "show"
    if here.photocraft is None:
        return "photocraft"
    if here.running:
        return "close_pc"  # also before an update of PhotoCraft: the files of an open one could not be replaced
    if pf.too_old(here.photocraft):
        return "pc_old" if here.photocraft.everyone else "photocraft"
    return "open"


# the work --------------------------------------------------------------------------------------------------------------


class Closed(Exception):
    """The window closes: the work stops where it is, and the next window goes on from there."""


class _Io:
    """What ``roodini.app.App`` needs of an image editor before there is one."""

    def __init__(self, profile: Path) -> None:
        self._profile = profile

    def profile_dir(self) -> str:
        return str(self._profile)

    def message(self, text: str) -> None:
        print(text)


def make_app(profile: Path) -> Any:
    from roodini.app import App

    return App(interactive=False, io=_Io(profile), runner_cls=object)


def make_setup(app: Any, profile: Path) -> Any:
    from .setup_run import Setup

    return Setup(app, profile, window=True)


class Before:
    """Everything the window does, without a window. ``view`` may be asked at any time; ``on_change`` tells about a new one."""

    def __init__(self, mode: str = "", *, make_app: Callable[[Path], Any] = make_app,
                 make_setup: Callable[[Any, Path], Any] = make_setup) -> None:
        # "", "still", or "trouble": the icon was opened, and the companion could not start PhotoCraft. That one becomes
        # "icon": nothing is asked but what helps.
        self.mode = mode
        self.home = install.windows_home()
        self.program = self.home / "app"
        self.profile = profiles.default_profile()
        self.base = self.profile / "roodini"
        self.new, self.old = __version__, install.installed_version(self.program)
        self.no_program, self.no_profile = not self.program.exists(), not self.profile.exists()
        # The window's own, called on its thread or, on_change, on any.
        self.on_change: Callable[[], None] = lambda: None
        self.choose_file: Callable[[], str] = lambda: ""
        self.show_details: Callable[[str], None] = lambda _text: None
        self.log_in_view = False  # Details open under the screen (View.log), not in a window of their own
        self.app: Any = None
        self.setup: Any = None
        # What the person said yes to in this window.
        self.answered = False  # the one question: everything it names may be loaded
        self.update = False  # this version in place of the one that is here
        self.photocraft = False  # PhotoCraft alone
        self.keep_old = False  # an older download was opened, and the newer Roodini that is here stays
        self.over = False  # the work ended, the window can go
        self.opened = False  # ... because PhotoCraft with Roodini is open
        self.handed_over = False  # ... because another window goes on
        self.copying = False  # in the one step that must not be cut off
        self.portable = False  # this computer allows no installers
        self._make_app, self._make_setup = make_app, make_setup
        self._page: View | None = page("look")  # None: Setup's own
        self._details = ""  # the key of the page whose details are open
        self._presses: queue.SimpleQueue[str] = queue.SimpleQueue()
        self._closing, self._paused = threading.Event(), threading.Event()
        self._went_on = False  # "Go on" was pressed; setup.json may not say so yet
        self._may_load = threading.Event()  # PhotoCraft's last byte is here: the AI's parts may use the line
        self._asked = threading.Event()  # another window of Roodini shows the setup from now on
        self._looking = threading.Lock()
        self._nudges = 0.0
        self._failed_installs = self._empty_starts = 0
        self._photocraft_there = False
        self._loaded = (0, 0)  # PhotoCraft's bytes: here, in all
        self._rate: deque[tuple[float, int]] = deque()
        self._said_first = ("", 0.0)
        self._breaks, self._cut_since = 0, 0.0
        self._refusals = 0  # how often Windows' own question was answered with No
        self._turn: Any = None  # own_engine.TURN, while it is ours
        self._thread: threading.Thread | None = None

    # what the window shows and answers -----------------------------------------------------------------------------------

    def view(self) -> View:
        """The screen to show now."""
        if self._paused.is_set():
            here, total = self._loaded
            view = page("paused", done=setup_view.human(here), get=setup_view.human(total or setup_plan.PHOTOCRAFT_BYTES))
            return replace(view, more=(), links=())
        shown = self._page
        if shown is not None:
            return replace(shown, log=tuple(_details(shown).splitlines())) if self._details == shown.key else shown
        view = self.setup.view()
        return without(view, "demo") if view is not None else page("look")  # a removal needs PhotoCraft, which is closed

    def title(self) -> str:
        """The window's name in the taskbar: how long the small window still takes."""
        view = self.view() if self.mode == "still" else None
        if view is None or view.key != "still":
            return "Roodini"
        left = shortly(self.setup.until(""))
        return f"{left} left · Roodini" if left else f"{100 * (view.fraction or 0):.0f}% · Roodini"

    def act(self, action: str, part: str = "") -> None:
        """A button was pressed, on the window's thread. Returns at once."""
        shown = self._page
        ours = shown is not None
        if action == "find":
            chosen = self.choose_file()
            if chosen:
                try:
                    pf.choose(self.profile, Path(chosen))
                except OSError:  # a full drive: the next look says what is missing
                    traceback.print_exc()
                self._presses.put("found")
        elif action == "pc_page":
            webbrowser.open(pf.PAGE)
        elif action in ("pause", "go_on") and (ours or self._paused.is_set()):
            self._went_on = action == "go_on"
            (self._paused.clear if self._went_on else self._paused.set)()
            wish = self.wish()
            if wish is not None and wish.made:
                self._ask_setup(action)  # it stays paused when this window is closed
            self._nudge()
            self.on_change()
        elif action in ("close", "later", "hide"):
            if not ours:
                self.setup.act(action, part)
            self.close()
        elif ours and action == "details" and not self.log_in_view:
            self.show_details(_details(shown))
        elif ours and action == "details":
            self._details = "" if self._details else shown.key
            self.on_change()
        elif ours and action == "now":
            self._nudge()
        elif ours and action in ("browser", "storage", "sac"):
            self._ask_setup(action)
        elif ours or action in ("start", *WINDOW_ACTIONS):
            self._presses.put(action)
        else:
            self._ask_setup(action, part)

    def _ask_setup(self, action: str, part: str = "") -> None:
        if self.setup is not None:
            self.setup.act(action, part)
        elif action == "sac":
            webbrowser.open(SAC_PAGE)

    def _answer(self, action: str, part: str = "") -> bool:
        """Buttons on Setup's screens that this window answers."""
        if action not in WINDOW_ACTIONS:
            return False
        self.act(action, part)
        return True

    def close(self) -> None:
        self._closing.set()
        self._nudge()
        self.on_change()

    def _nudge(self) -> None:
        self._nudges += 1.0  # a wait for the line ends at once

    # the thread ----------------------------------------------------------------------------------------------------------

    def start(self) -> None:
        self._thread = threading.Thread(target=self.run, name="Roodini before PhotoCraft", daemon=True)
        self._thread.start()

    def run(self) -> None:
        while True:
            try:
                self._work()
                break
            except Closed:
                break
            except Exception as err:  # noqa: BLE001 - nothing may end in silence
                traceback.print_exc()
                try:
                    self._stopped("no_start", details="".join(traceback.format_exception(err)))
                except Closed:
                    break
        if self._turn is not None:
            self._turn.close()
        self.over = True
        if self.setup is not None:
            with self._looking:
                self.setup.leave()
        self.on_change()

    def finish(self, patience: float = 5.0) -> None:
        """The window is gone: wait for the one step that must not be cut off, then tidy up."""
        self.close()
        if self._thread is not None:
            end = time.monotonic() + patience
            while self._thread.is_alive() and (self.copying or time.monotonic() < end):
                self._thread.join(0.1)
        at_work = self._thread is not None and self._thread.is_alive()
        if self.handed_over:
            from .__main__ import running_companion  # not at the top of this: it needs Pillow, which Windows may refuse

            if running_companion(self.profile) is None:
                return  # the other window may run from the same files; the one in PhotoCraft does not
        if self.no_program and not (self.answered or self.program.exists()):
            if not at_work:
                self._leave_nothing()
        elif install.installed_version(self.program) == self.new and install.complete(self.program):
            # Opened inside the zip, the starter unpacked the download here: everything is in its place now.
            install.remove_after([self.home / "setup", self.home / "setup.new"])
            if _there() and not at_work:  # one that was closed during the installation left PhotoCraft's installer
                pf.tidy(self.home / "downloads")
        elif not (at_work or self.update) and install.installed_version(self.program) not in ("", self.new):
            # The update was declined: what came only to ask goes again. From 0.54 on Roodini runs with the Python in runtime.
            names = ("setup", "setup.new") if (self.program / install.SETUP_BOOT).is_file() else ("setup", "setup.new", "runtime")
            install.remove_after([self.home / name for name in names])

    def _leave_nothing(self) -> None:
        """The question was not answered: what was brought only to ask it goes again."""
        # Not OpenFill's folder: ready_profile hands that one out when its settings could not be copied.
        if self.no_profile and self.profile == profiles.default_profile() and self.profile.is_dir():
            core = logging.getLogger("roodini")
            for handler in list(core.handlers):
                handler.close()
                core.removeHandler(handler)
            shutil.rmtree(self.profile, ignore_errors=True)
        install.remove_after([self.home / name for name in install.OWN_FOLDERS], self.home)

    def _work(self) -> None:
        if self.setup is None:
            if not self.mode and first_page(None, self.old, self.new) == "older" and self._newer_stays():
                return
            self._begin()
        if self.mode == "still":
            return self._still()
        if self.mode == "trouble":
            self.mode = "icon"
            self._after_a_start()
        elif not self.mode and not self.answered and not self.update:
            self._question()
        self._steps()

    def _newer_stays(self) -> bool:
        """This download is older than the Roodini that is installed. It asks before it opens that one's settings: whatever it does
        not know in them would be gone at the first save. True: the newer one stays, and opens."""
        self._show(page("older", old=self.old, new=self.new))
        press = ""
        while press not in ("start", "photocraft"):
            press = self._wait(60.0)
        self.update = press == "start"
        if not self.update:
            self.launch(watched=False)
            self.opened = True
        return not self.update

    def _my_turn(self) -> None:
        """One window at a time changes something here. The one before this gave the setup away at once, but it may still copy
        Roodini or wait for Windows Installer: neither is cut off, and neither is done twice at the same time."""
        lock = self.profile / own_engine.TURN
        while self._turn is None:
            self._turn = hold(lock, 0.1)
            if self._turn is None:
                if not held(lock):  # it cannot be made, on a full drive for example: the next step says so
                    return
                self._getting("install" if install.complete(self.program) else "copy")
                self._wait(0.4)

    def _steps(self) -> None:
        self._my_turn()
        while not self.opened:
            self._check()
            while self._paused.is_set():
                self._wait(0.5)
            step = next_step(self._look())
            print(time.strftime("%H:%M:%S"), "next:", step)
            if step not in ("copy", "note", "photocraft"):
                self._line_is_free(True)
            getattr(self, f"_do_{step}")()

    def _check(self) -> None:
        """Between two steps: does this window still show the setup?"""
        if self._closing.is_set():
            raise Closed
        if self._wanted_elsewhere():
            self.handed_over = True
            raise Closed

    def _wanted_elsewhere(self) -> bool:
        return self._asked.is_set() or (self.setup is not None and self.setup.host.asked())

    def _line_is_free(self, free: bool) -> None:
        """Whether the AI's parts may load: PhotoCraft comes first, and what loads them runs from the installed copy."""
        self.setup.scene.hold = not free
        (self._may_load.set if free else self._may_load.clear)()

    def _wait(self, seconds: float) -> str:
        """The next button, or "" after ``seconds``."""
        end = time.monotonic() + seconds
        while True:
            self._check()
            try:
                return self._presses.get(timeout=max(0.01, min(0.1, end - time.monotonic())))
            except queue.Empty:
                if time.monotonic() >= end:
                    return ""

    def _show(self, view: View | None) -> None:
        """Show one of this window's screens, or Setup's (None)."""
        if (view.key if view else "") != (self._page.key if self._page else ""):
            while not self._presses.empty():
                self._presses.get()  # they were meant for the screen before
            self._details = ""
        self._page = view
        self.on_change()

    def _stopped(self, key: str, details: str = "", looks: Callable[[], bool] | None = None,
                 answers: tuple[str, ...] = ("again", "found"), every: float | None = None, **blanks: Any) -> str:
        """A step cannot go on: say why, and wait for the button that helps, or until ``looks`` finds that it is over ("")."""
        print(time.strftime("%H:%M:%S"), "stopped:", key, blanks or "")
        self._show(without(page(key, details, **blanks), "pause"))
        while True:
            press = self._wait(every or LOOK_EVERY)
            if press in answers:
                return press
            if looks is not None and looks():
                return ""

    # the look and the question ---------------------------------------------------------------------------------------------

    def _begin(self) -> None:
        """Roodini's core on this person's settings, and the setup in this window."""
        from .__main__ import core_settings

        while True:
            try:
                # Settings of a copy installed as OpenFill come over before anything is written.
                self.profile, moved = profiles.ready_profile()
                core_settings(self.profile)
                break
            except OSError as err:
                self._stopped("copy", str(err), reason=COPY_REASON["settings"])
        if moved.line():
            print(moved.line())
        self.app = self._make_app(self.profile)
        self.base = Path(self.app.paths.base)
        self._name_helper()
        setup = self._make_setup(self.app, self.profile)
        setup.on_change = lambda: self.on_change()
        setup.on_action, setup.on_asked = self._answer, self._asked.set
        setup.scene.hold = self.mode != "still"  # nothing is loaded before the person said yes, and PhotoCraft first
        self._forget_an_old_request()
        if self.mode == "still" and held(self.base / HOST_LOCK):
            self.handed_over = True
            raise Closed  # another window shows the setup, an update for example: this one does not take it away
        while not setup.start() and getattr(setup, "offered", True):  # not: this person's tools all work on another computer
            if not held(self.base / HOST_LOCK):
                self._until_it_can_write()
                continue
            if self.mode == "still":
                self.handed_over = True
                raise Closed  # another window goes on with it
            self._show(page("elsewhere"))
            self._wait(1.0)
            self._forget_an_old_request()
        self.setup = setup
        threading.Thread(target=self._looks, name="Roodini setup looks", daemon=True).start()

    def _until_it_can_write(self) -> None:
        """Nobody has the setup, and this window cannot get it: its folder takes no file. Say why, and wait for the end of it."""
        probe = self.base / "setup-try.tmp"
        while True:
            try:
                probe.write_bytes(bytes(4096))
                probe.unlink()
                (self.base / HOST_LOCK).open("a+b").close()
                return
            except OSError as err:
                full = _full(err)
                self._show(without(self._trouble("room", str(err), n=setup_view.human(1 << 29)), "pause") if full else
                           page("copy", str(err), reason=copy_reason(err, self.home)))
            self._wait(LOOK_EVERY)

    def _forget_an_old_request(self) -> None:
        """A window that was killed while it asked another one to let go has left its note. Whoever shows the setup next would
        take it for a new one and close at once, every time."""
        if not held(self.base / HOST_LOCK):
            try:
                (self.base / HOST_WANTED).unlink(missing_ok=True)
            except OSError:
                pass

    def _name_helper(self) -> None:
        """What loads the AI runs from the installed copy: the unzipped folder may be deleted at any time."""
        script = self.program / "roodini" / "supervisor.py"
        if script.is_file():
            self.app.server.helper_script = script

    def _looks(self) -> None:
        """Setup looks after its parts every second, but not while PhotoCraft needs the line."""
        while not self.over and not self._closing.is_set():
            if self._may_load.wait(1.0):
                self._setup_looks()
                time.sleep(1.0)

    def _setup_looks(self) -> None:
        with self._looking:
            if not self.over:
                try:
                    self.setup.look()
                except Exception:  # noqa: BLE001 - the next look may do better
                    traceback.print_exc()

    def wish(self) -> Wish | None:
        return Wish.load(self.base)

    def _question(self) -> None:
        """Ask what has to be asked, once."""
        first = first_page(self.wish(), self.old, self.new)
        if first in ("update", "older"):
            self._show(page(first, old=self.old, new=self.new))
            press = ""
            while press not in ("start", "photocraft"):
                press = self._wait(60.0)
            self.update, self.keep_old = press == "start", press == "photocraft"
        elif first == "ask":
            self._ask()

    def _ask(self) -> None:
        """The one question, in Setup's words. There may be nothing to ask: an artist who has all of it already, or whose
        tools work on another computer."""
        while True:
            self._setup_looks()
            view, wish = self.setup.view(), self.wish()
            if view is None or view.key == "adopt" or (wish is not None and wish.made):
                return
            self._show(None)
            if self._wait(0.3 if view.key == "look" else 2.0) == "start":
                if view.key != "sac_first":
                    self.answered = True
                    return
                self.setup.act("start")  # "Try it here anyway": the question itself comes after it

    def _open_without_roodini(self) -> bool:
        """PhotoCraft is open, and it was started by its own icon or by OpenFill (0.48)."""
        from .__main__ import legacy_profile, plain_photocraft_running, running_companion

        old = legacy_profile(self.profile)
        return plain_photocraft_running() or (old is not None and running_companion(old) is not None)

    def _look(self) -> Here:
        from .__main__ import running_companion

        wish, found = self.wish(), pf.find()
        self.old = install.installed_version(self.program)
        self._photocraft_there = found is not None and not pf.too_old(found)
        return Here(installed=self.keep_old or (self.old == self.new and install.complete(self.program)),
                    answered=self.answered, noted=bool(wish and wish.made), photocraft=found,
                    running=self._open_without_roodini(), open=running_companion(self.profile) is not None)

    # one step each ---------------------------------------------------------------------------------------------------------

    def _getting(self, step: str, pause: bool = False, **blanks: Any) -> None:
        """"Getting things ready", with what happens just now."""
        view = page("getting", first=self._first(step), step=w.STEP[step].format(**blanks))
        wish = self.wish()
        if not (wish.lesson.get("sky", "") in ("", "going") if wish and wish.made else self.answered):
            view.lines[0] = view.lines[0].replace(", with a sample picture to try", "")  # no lesson waits for this person
        self._show(view if pause else without(view, "pause"))

    def _first(self, step: str) -> str:
        """When PhotoCraft opens, as people say it; another word at most every five seconds."""
        here, total = self._loaded
        if step == "install":
            left: float = setup_plan.OPENING
        elif step == "open" or self._photocraft_there:
            left = 30.0
        else:
            rest = max(0, (total or setup_plan.PHOTOCRAFT_BYTES) - here)
            speed = self._speed() if step == "photocraft" else 0.0
            left = (rest / speed if speed else setup_plan.seconds(rest, 50)) + setup_plan.OPENING
        words, since = self._said_first
        if not words or step != "photocraft" or time.monotonic() - since > 5.0:
            words = setup_plan.say(left)
            self._said_first = (words, time.monotonic())
        return words

    def _speed(self) -> float:
        """Bytes a second, of the last minute."""
        now, here = time.monotonic(), self._loaded[0]
        self._rate.append((now, here))
        while now - self._rate[0][0] > 60.0:
            self._rate.popleft()
        began, first = self._rate[0]
        return (here - first) / (now - began) if now - began > 3.0 and here > first else 0.0

    def _do_copy(self) -> None:
        """Roodini itself and its icons. From now on the icon can go on with a setup that was cut off."""
        self._getting("copy")
        self.copying = True
        try:
            install.lay_down(sys.executable, shared_desktop=True)
            self._name_helper()
            if install.complete(self.program):
                return
            reason, details = COPY_REASON["scanner"], f"A file is missing in {self.program}."
        except Exception as err:  # noqa: BLE001 - each is a reason for the screen
            traceback.print_exc()
            reason, details = copy_reason(err, self.home), "".join(traceback.format_exception(err))
        finally:
            self.copying = False
        self._stopped("copy", details, reason=reason)

    def _do_close_open(self) -> None:
        """PhotoCraft with the installed Roodini is open. That one loads some of its parts only when they are needed: it would find
        those of this version, which do not fit it, and its toolbars would go."""
        from .__main__ import running_companion

        self._stopped("close_open", answers=(), looks=lambda: running_companion(self.profile) is None, every=LOOK_OFTEN)

    def _do_note(self) -> None:
        """Setup writes down what was agreed to, and names the folder of the AI."""
        self.setup.act("start")
        end = time.monotonic() + 15.0
        while time.monotonic() < end:
            self._wait(0.2)
            wish = self.wish()
            if wish is not None and wish.made:
                return
        print("no setup.json within 15 seconds")
        self.answered = False  # it could not be done any more, for example because the drive has filled up: Setup says why
        self._ask()

    def _do_show(self) -> None:
        """PhotoCraft with Roodini is open already."""
        from .__main__ import hand_over, running_companion

        if self.update:
            self.update = False
            self._stopped("updated", answers=("photocraft",), new=self.new)
        info = running_companion(self.profile)
        if info is not None:  # else it was closed meanwhile, and opens anew
            hand_over(info, [], None)
            self.opened = True

    def _do_close_pc(self) -> None:
        self._stopped("close_pc", answers=(), looks=lambda: not self._open_without_roodini(), every=LOOK_OFTEN)

    def _do_pc_old(self) -> None:
        """An old PhotoCraft that was installed for everyone: Windows asks for an administrator, and the screen says so."""
        found = pf.find()
        if found is None or not pf.too_old(found):
            return
        if self.portable:  # nobody may do that on this computer: a copy of Roodini's own beside it
            self._get(everyone=False)
        elif self._stopped("pc_old", answers=("pc_update",), looks=_there, have=pf.words(found.version),
                           need=pf.words(pf.OLDEST)):
            self._get(everyone=True)

    def _do_photocraft(self) -> None:
        wish = self.wish()
        if not (self.answered or self.photocraft or (wish and wish.made and not wish.finished)):
            # Nobody was asked in this setup. Perhaps PhotoCraft was taken off on purpose, so nothing is loaded in silence.
            found = pf.find()
            press = (self._stopped("pc_get", answers=("start", "found"), looks=_there) if found is None else
                     self._stopped("pc_new", answers=("start",), looks=_there, have=pf.words(found.version),
                                   need=pf.words(pf.OLDEST)))
            if press != "start":
                return
            self.photocraft = True
        self._get(everyone=False)

    def _get(self, everyone: bool) -> None:
        """Load PhotoCraft and install it."""
        self._line_is_free(False)
        try:
            file = self._load()
        except DownloadError as err:
            self._line_is_free(True)
            self._stopped("changed" if err.code == "hash" else "pc_failed", str(err), looks=_there)
            return
        self._check()  # nothing is installed any more once the window was closed
        self._line_is_free(True)  # its last byte is here: the AI's parts load while Windows installs
        self._getting("install", pause=True)
        try:
            self._put_in(file, everyone)
        except OSError as err:
            traceback.print_exc()
            self._stopped("pc_failed", str(err), looks=_there)

    def _load(self) -> Path:
        """PhotoCraft's newest installer, in Roodini's downloads. As patient as the line needs it to be."""
        folder = self.home / "downloads"
        self._breaks, self._cut_since = 0, 0.0
        while True:
            self._check()
            self._go_on()
            self._getting("photocraft", pause=True, percent=self._percent())
            try:
                release = self._newest(folder)
                have = part_path(folder / release.file)
                self._loaded = (have.stat().st_size if have.is_file() else 0, release.size)
                self._room(folder, release)
                return pf.fetch(release, folder, self._arrived, **self._patience())
            except DownloadError as err:
                if err.code == "cancelled":  # Pause, or the window closes: the next round sees which
                    continue
                if err.code in ("hash", "notfound", "auth", "exists", "scanner", "write"):
                    raise
                why, text = {"size": "network"}.get(err.code, err.code), str(err)
            except PermissionError as err:
                why, text = "held", str(err)
            except OSError as err:  # no answer from the line, or no room for the file
                why, text = "disk" if _full(err) else "network", str(err)
            pause = PAUSES[min(self._breaks, len(PAUSES) - 1)]
            nudge, end = self._nudges, time.monotonic() + pause
            self._waits(why=why, until=time.time() + pause, detail=text)
            while time.monotonic() < end and nudge == self._nudges:
                self._wait(0.25)

    def _newest(self, folder: Path) -> pf.Release:
        try:
            return pf.newest(self.portable)
        except OSError:
            # The patient download finds out what is wrong with the line (a page to sign in, a filter), so it gets the small
            # list of checksums. When that is here, the question has an answer again.
            pf.wait_for_line(folder, **self._patience())
            return pf.newest(self.portable)

    def _patience(self) -> dict[str, Any]:
        return {"cancel": self._stop_loading, "waiting": self._waits, "nudged": lambda: self._nudges}

    def _stop_loading(self) -> bool:
        return self._closing.is_set() or self._paused.is_set() or self._wanted_elsewhere()

    def _go_on(self) -> None:
        """Rest while the setup is paused: by a button here, or before in another window."""
        wish = self.wish()
        if wish is not None and wish.paused and not self._went_on:
            self._paused.set()
            self.on_change()
        while self._paused.is_set():
            self._wait(0.5)

    def _room(self, folder: Path, release: pf.Release) -> None:
        """Wait until Windows' drive has room for PhotoCraft: its installer would only say that something failed."""
        while True:
            try:
                free = shutil.disk_usage(self.home if self.home.exists() else self.home.anchor).free
            except OSError:
                return  # not knowing never forbids
            more = setup_plan.PHOTOCRAFT_ROOM - self._loaded[0] - free
            if more <= 0:
                return
            self._show(without(self._trouble("room", n=setup_view.human(more)), "pause"))
            self._wait(5.0)

    def _percent(self) -> str:
        here, total = self._loaded
        return f"{100 * here / total:.0f}%" if total else "0%"

    def _arrived(self, here: int, total: int) -> None:
        if here > self._loaded[0]:
            self._breaks, self._cut_since = 0, 0.0
        self._loaded = (here, total)
        self._getting("photocraft", pause=True, percent=self._percent())

    def _waits(self, why: str = "", until: float = 0.0, have: int = 0, host: str = "", detail: str = "", need: int = 0,
               **_more: Any) -> None:
        """The download rests (downloads.patient). The first short break is not worth a screen."""
        if not why:
            return
        self._breaks += 1
        self._cut_since = self._cut_since or time.monotonic()
        if why in ("network", "held") and self._breaks < 2 and until - time.time() < 8.0:
            return
        key = setup_view.SOFT.get(why, "offline")
        if why == "network" and time.monotonic() - self._cut_since > setup_view.LONG:
            key = "blocked"
        kept = have or self._loaded[0]
        self._show(without(self._trouble(
            key, detail, host=host or "github.com", at=time.strftime("%H:%M", time.localtime(until or None)),
            so_far=f" The {setup_view.human(kept)} you have are kept." if kept else "",
            n=setup_view.human(need or setup_plan.PHOTOCRAFT_ROOM)), "ways"))

    def _trouble(self, key: str, detail: str = "", **blanks: Any) -> View:
        return page(key, detail, drive=(self.home.drive or "C")[0], **blanks)

    def _put_in(self, file: Path, everyone: bool) -> None:
        """Install what was loaded, or unpack it, but only when its makers signed it."""
        log = file.with_suffix(".log")
        portable = file.suffix == ".zip"

        def theirs(program: Path) -> bool:
            signer = pf.signed_by(program)
            if not program.is_file():
                raise OSError(f"{program.name} is gone again. A virus scanner may have taken it away.")
            return signer == pf.SIGNER

        if not (pf.unpack_portable(file, pf.own_folder(), theirs) if portable else theirs(file)):
            file.unlink(missing_ok=True)
            self._stopped("pc_signer", looks=_there)
            return
        code = pf.DONE[0] if portable else self._run_installer(file, log, everyone)
        if code in pf.DONE and _there():
            pf.tidy(file.parent)
        elif code in pf.NOT_ALLOWED:
            self.portable = True  # the copy that needs no installer, by itself
        elif code == pf.CANCELLED:
            # Windows' question was answered with No: the screen before comes back. After the second No the copy that needs
            # no installer comes: whoever knows no administrator's password would never get further.
            self._refusals += 1
            self.portable = self.portable or self._refusals > 1
        else:
            self._failed_installs += 1
            details = f"Windows Installer ended with {code}.\n\n{pf.why_not(log)}"
            print(details)
            if self._failed_installs > 1 and not portable:
                self.portable = True  # the second time as well
            else:
                self._stopped("pc_failed", details, looks=_there)

    def _run_installer(self, file: Path, log: Path, everyone: bool) -> int:
        end = time.monotonic() + 300.0
        while True:
            code = pf.install(file, log, everyone)
            print("Windows Installer ended with", code)
            if code != pf.BUSY or time.monotonic() > end:
                return code
            self._wait(BUSY_PAUSE)  # another installation runs, Windows' own updates for example

    def _do_open(self) -> None:
        """Start PhotoCraft with Roodini and stay until it answers, so there is never a moment without a window."""
        self._getting("open")
        began = time.time()
        self._watch(self.launch(), began)

    def launch(self, watched: bool = True) -> subprocess.Popen:
        """Start PhotoCraft with Roodini. ``watched``: this window says what happens, not the program itself."""
        python = Path(sys.executable).with_name("pythonw.exe")
        return subprocess.Popen([str(python if python.is_file() else sys.executable), str(self.program / install.BOOT),
                                 *(["--from-setup"] if watched else [])], cwd=str(Path.home()), close_fds=True)

    def _watch(self, companion: Any, began: float) -> None:
        """Follow a start of PhotoCraft with Roodini. ``companion``: its process, None when its icon started it."""
        from roodini.supervisor import pid_is_python

        from .__main__ import START_FILE, running_companion

        quiet = time.monotonic() + NO_WORD
        while running_companion(self.profile) is None:
            said = read_json(self.profile / START_FILE)
            if companion is not None and said.get("pid") != companion.pid and float(said.get("at") or 0) < began:
                said = {}  # of a start before this one
            state = str(said.get("state") or "")
            ended = companion.poll() is not None if companion is not None else not pid_is_python(int(said.get("pid") or 0))
            if ended:
                return self._ended(state, said, companion)
            slow = state == "slow" or (not state and time.monotonic() > quiet)
            if slow and (self._page is None or self._page.key != "pc_slow"):
                self._show(page("pc_slow", self._photocraft_log(said) if said else _tail(self.profile / "companion.log")))
            if self._wait(0.5) == "again" and slow:
                return self._end_start(said, companion)  # and the next step starts it again
        self.opened = True

    def _ended(self, state: str, said: dict[str, Any], companion: Any = None) -> None:
        """A start ended without PhotoCraft."""
        if state == "there":  # it was open, and is closed again already
            self.opened = True
            return
        if state in ("none", "open"):  # there is none, or it is open without Roodini: the next look sees that
            self._empty_starts += 1
            if self._empty_starts < 3:
                return
        if state != "quits":
            self._empty_starts = 0
            code = getattr(companion, "returncode", None)
            self._stopped("no_start", (f"It ended with {code}.\n\n" if code is not None else "")
                          + _tail(self.profile / "companion.log"))
            return
        from .__main__ import launch_env, plain_photocraft_running

        press, details = "pc_alone", self._photocraft_log(said)
        while press == "pc_alone":
            press = self._stopped("pc_quits", details, answers=("again", "pc_alone"), looks=plain_photocraft_running,
                                  every=LOOK_OFTEN)
            found = pf.find() if press == "pc_alone" else None
            if found is not None:  # by itself it shows what is wrong; started for Roodini it only writes it down
                subprocess.Popen([str(found.path)], cwd=str(found.path.parent), env=launch_env(), close_fds=True)

    def _after_a_start(self) -> None:
        """The icon was opened, and the companion could not start PhotoCraft: say so first."""
        from .__main__ import START_FILE

        said = read_json(self.profile / START_FILE)
        if said.get("state") == "slow":
            self._watch(None, 0.0)
        elif said.get("state") in ("quits", "failed") and abs(time.time() - float(said.get("at") or 0)) < 600:
            self._ended(str(said["state"]), said)

    def _photocraft_log(self, said: dict[str, Any]) -> str:
        """What PhotoCraft wrote since this start began."""
        try:
            with open(self.profile / "photocraft.log", "rb") as f:
                f.seek(int(said.get("log") or 0))
                text = f.read()[-20000:].decode("utf-8", "replace").strip()
        except (OSError, ValueError):
            text = ""
        code = said.get("code")
        return (f"PhotoCraft ended with {code}.\n\n" if code is not None else "") + (text or "PhotoCraft wrote nothing.")

    def _end_start(self, said: dict[str, Any], companion: Any) -> None:
        """Give up a start that hangs. A PhotoCraft that shows a window is asked to close, as with its ×: it may hold work."""
        from roodini.supervisor import pid_alive, pid_is_python, process_name

        self._getting("open")
        if companion is not None:
            companion.kill()
        elif pid_is_python(int(said.get("pid") or 0)):
            _kill(int(said["pid"]))
        pid = int(said.get("photocraft") or 0)
        if pid and pid_alive(pid) and "photocraft" in (process_name(pid) or ""):
            asked = _close_windows(pid)
            end = time.monotonic() + (30.0 if asked else 0.0)
            while pid_alive(pid) and time.monotonic() < end:
                self._wait(0.5)
            if not asked:
                _kill(pid)

    # the small window --------------------------------------------------------------------------------------------------------

    def _still(self) -> None:
        """PhotoCraft was closed while parts are missing: go on with them, in a small window."""
        from .__main__ import running_companion

        self._setup_looks()
        if not self.setup.missing():
            return
        self._line_is_free(True)
        self._show(None)
        while running_companion(self.profile) is None:
            if self._wait(4.0) == "photocraft":
                self.keep_old = True  # what is installed is opened
                return self._steps()
            self.on_change()
        self.opened = True


def _there() -> bool:
    """A PhotoCraft that is new enough is on this computer."""
    found = pf.find()
    return found is not None and not pf.too_old(found)


def _full(err: BaseException) -> bool:
    return getattr(err, "winerror", None) in (39, 112) or getattr(err, "errno", None) == 28 or any(
        sign in str(err) for sign in ("WinError 112", "WinError 39", "Errno 28"))


def copy_reason(err: BaseException, home: Path) -> str:
    """Why Roodini could not be put in its place, in a sentence."""
    if isinstance(err, (install.ShortcutsTaken, RuntimeError)):
        key = "taken"
    elif _full(err):
        key = "room"
    elif isinstance(err, FileNotFoundError):
        key = "damaged"
    elif isinstance(err, PermissionError) or any(sign in str(err) for sign in ("WinError 32", "WinError 5]", "Errno 13")):
        key = "held"
    else:
        key = "unknown"
    return COPY_REASON[key].format(drive=(home.drive or "C")[0])


def shortly(left: str) -> str:
    """"about 20 minutes" as the taskbar says it: "20 min". "" for "a while"."""
    words = left.removeprefix("about ").replace(" and a half hours", ".5 hours").replace("an hour and a half", "1.5 hours")
    number, _, unit = words.replace("an hour", "1 hours").replace("a minute", "1 minutes").partition(" ")
    if not number.replace(".", "").isdigit():
        return ""
    return f"{number} {'min' if unit.startswith('minute') else 'h'}"


def plain(text: str) -> str:
    """Technical text without the name of the person's folder."""
    home = str(Path.home())
    return text.replace(home, "%USERPROFILE%").replace(home.replace("\\", "\\\\"), "%USERPROFILE%")


def _details(view: View) -> str:
    return plain(view.details).strip() or "There is nothing more to say about this."


def _tail(path: Path, lines: int = 200) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 60000))
            return "\n".join(f.read().decode("utf-8", "replace").splitlines()[-lines:])
    except OSError:
        return ""


def _kill(pid: int) -> None:
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass


def _close_windows(pid: int) -> bool:
    """Ask each window of a program to close (WM_CLOSE). False when it shows none."""
    if sys.platform != "win32":
        return False
    from ctypes import wintypes

    user, found = ctypes.windll.user32, []

    def each(window: int, _extra: int) -> bool:
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(owner))
        if owner.value == pid and user.IsWindowVisible(wintypes.HWND(window)):
            found.append(window)
        return True

    user.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(each), 0)
    for window in found:
        user.PostMessageW(wintypes.HWND(window), 0x10, 0, 0)
    return bool(found)


# the window ---------------------------------------------------------------------------------------------------------------

# The toolbars' colours (canvas_strip.py, which needs Pillow).
BG, BAR, LINE, FACE, TEXT, DIM, MINT, DARK = (
    "#152127", "#0b1216", "#49575f", "#2b3942", "#f3f7f9", "#c1cdd3", "#8af1dd", "#102b2b")


class Plain:
    """A screen drawn with Tk alone: for the moment when Windows refuses Pillow, or setup_draw cannot draw."""

    def __init__(self, parent: Any, view: View, act: Callable[[str, str], None], width: int) -> None:
        import tkinter as tk

        self.act, self.width, self.view = act, width, view
        self.frame = tk.Frame(parent, bg=BG)
        self._draw()

    def _draw(self) -> None:
        import tkinter as tk

        px, view, face = scale.px, self.view, "Segoe UI" if sys.platform == "win32" else "TkDefaultFont"
        for child in self.frame.winfo_children():
            child.destroy()
        for number, text in enumerate((view.title, *view.lines)):
            tk.Label(self.frame, text=text, bg=BG, fg=TEXT, justify="left", wraplength=px(self.width - 48), bd=0, padx=0,
                     font=(face, -px(13)) if number else (face, -px(20), "bold")).pack(
                         anchor="w", padx=px(24), pady=(0, px(6)) if number else (px(18), px(8)))
        for buttons in ((view.main,) if view.main else (), view.more, view.links):
            bright = buttons == (view.main,)
            row = tk.Frame(self.frame, bg=BG)
            row.pack(anchor="w", padx=px(24), pady=(px(6), 0))
            for action, words in buttons:
                tk.Button(row, text=words, bg=MINT if bright else FACE, fg=DARK if bright else TEXT, relief="flat", bd=0,
                          activebackground=MINT if bright else LINE, activeforeground=DARK if bright else TEXT,
                          font=(face, -px(13)), padx=px(12), pady=px(6),
                          command=lambda action=action: self.act(action, "")).pack(side="left", padx=(0, px(8)))
        tk.Frame(self.frame, bg=BG, height=px(20)).pack()

    def update(self, view: View) -> bool:
        anew, self.view = view != self.view, view
        if anew:
            self._draw()
        return anew

    def press(self) -> None:
        if self.view.main:
            self.act(self.view.main[0], "")


class Window:
    """The Tk window around ``Before``: 488 pixels wide, dark, with Windows' own title bar."""

    def __init__(self, before: Before, *, draw: Callable[..., Any] | None = None, quiet: bool = False) -> None:
        import tkinter as tk

        self.before, self._draw, self._quiet = before, draw, quiet  # quiet: it does not take the keyboard
        if draw is None:
            with contextlib.suppress(Exception):  # ``show`` finds out what is wrong with it
                importlib.import_module(f"{__package__}.setup_draw")  # takes its time: better while "One moment…" still shows
        starting.close()  # one Tk after the other
        scale.screen_aware()  # the same sharp pixels as the toolbars, before the first Tk window of this process
        in_front.taskbar_button()
        self.root = tk.Tk(className="Roodini")
        self.root.withdraw()
        self.root.configure(bg=BG)
        self.root.resizable(False, False)
        scale.setup(self.root, read_json(before.profile / "bar.json"))
        with contextlib.suppress(tk.TclError):  # the window works without an icon
            self.root.iconbitmap(default=ICON)
        self.drawn: Any = None
        self.details: Any = None
        self.placed = False
        self._least = 0  # the window gets no lower than this: a press that leads on must not leave the second click for what lies under it
        self._key, self._since = "", 0.0
        self._changed = threading.Event()
        self._changed.set()
        before.on_change = self._changed.set
        before.choose_file, before.show_details = self.choose_file, self.show_details
        self.root.report_callback_exception = self._fault
        self.root.protocol("WM_DELETE_WINDOW", before.close)
        self.root.bind("<Return>", self._enter)
        self.root.bind("<Escape>", self._escape)
        self.root.after(0, self._tick)

    def run(self) -> None:
        self.root.mainloop()

    def _tick(self) -> None:
        if self.before.over or self.before._closing.is_set():
            self.root.destroy()
            return
        self.root.after(60, self._tick)
        if self._changed.is_set():
            self._changed.clear()
            self.show(self.before.view())

    def show(self, view: View) -> None:
        self.root.title(self.before.title())
        if self.drawn is None:
            self.drawn = self._first(view)
            self.drawn.frame.pack(fill="both", expand=True)
            anew = True
        else:
            anew = self.drawn.update(view)
        if view.key != self._key:
            self._key, self._since = view.key, time.monotonic()
        if anew:
            self._place()

    def _first(self, view: View) -> Any:
        if self._draw is None:
            from .setup_draw import draw

            self._draw = draw
        self.before.log_in_view = self._draw is not Plain and hasattr(view, "log")
        return self._draw(self.root, view, self.act, width=WIDTH)

    def _place(self) -> None:
        """In the middle of the screen, a little above. Later it stays where it is, as long as it fits on the screen."""
        root = self.root
        root.update_idletasks()
        wide, high = max(scale.px(WIDTH), root.winfo_reqwidth()), max(self._least, root.winfo_reqheight())
        first, self.placed = not self.placed, True
        x, y = root.winfo_x(), root.winfo_y()
        if first:
            x, y = (root.winfo_screenwidth() - wide) // 2, (root.winfo_screenheight() - high) // 3
        y = max(0, min(y, root.winfo_screenheight() - high - scale.px(80)))  # its title bar and the taskbar
        root.geometry(f"{wide}x{high}+{x}+{y}")
        if first:
            _dark_title(root)
            root.deiconify()
            with contextlib.suppress(Exception):
                root.iconbitmap(ICON)  # the default comes too late once a Tk has been here before ("One moment…")
            if self._quiet:
                root.attributes("-topmost", True)  # over what is open, once
                root.after(200, lambda: root.attributes("-topmost", False))
            else:
                in_front.rise(root)  # the folder window it was opened from must not come before it
                root.focus_force()

    def act(self, action: str, part: str = "") -> None:
        """A button. Not in the first moment of a screen: that click or key was meant for the one before."""
        if time.monotonic() - self._since >= ENTER_AFTER:
            if action in GOES_ON:
                self._least = self.root.winfo_height()
            self.before.act(action, part)

    def _enter(self, _event: Any) -> str:
        focus = self.root.focus_get()
        if focus is None or focus is self.root:
            self.drawn.press()
        elif focus.winfo_class() == "Button":  # reached with Tab
            focus.invoke()
        elif not focus.bind("<Return>"):
            self.drawn.press()
        return "break"

    def _escape(self, _event: Any) -> str:
        view = self.before.view()
        if any(button[0] == "back" for button in ((view.main,) if view.main else ()) + view.more + view.links):
            self.act("back")
        else:
            self.before.close()
        return "break"

    def choose_file(self) -> str:
        from tkinter import filedialog

        return filedialog.askopenfilename(parent=self.root, title="Where is PhotoCraft?",
                                          filetypes=[("PhotoCraft", pf.EXE)]) or ""

    def show_details(self, text: str) -> None:
        """The technical text of a trouble, to copy for whoever helps. Nothing is sent."""
        import tkinter as tk

        px = scale.px
        self.details = top = tk.Toplevel(self.root, bg=BG)
        top.withdraw()
        top.title("Details")
        top.transient(self.root)
        box = tk.Text(top, width=88, height=22, bg=BAR, fg=TEXT, relief="flat", wrap="word", padx=px(10), pady=px(8),
                      font=("Consolas" if sys.platform == "win32" else "TkFixedFont", -px(12)))
        box.insert("1.0", text)
        box.configure(state="disabled")
        row = tk.Frame(top, bg=BG)
        row.pack(side="bottom", anchor="e", padx=px(12), pady=(px(4), px(12)))
        box.pack(fill="both", expand=True, padx=px(12), pady=(px(12), px(4)))

        def copy() -> None:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)

        for words, command in (("Copy", copy), ("Close", top.destroy)):
            tk.Button(row, text=words, command=command, bg=FACE, fg=TEXT, activebackground=LINE, activeforeground=TEXT,
                      relief="flat", bd=0, padx=px(14), pady=px(6), font=("Segoe UI", -px(13))).pack(side="left", padx=(px(8), 0))
        top.bind("<Escape>", lambda _event: top.destroy())
        top.geometry(f"+{self.root.winfo_x() + px(20)}+{max(0, self.root.winfo_y() - px(20))}")
        _dark_title(top)
        top.deiconify()
        top.focus_set()

    def _fault(self, kind: Any, value: Any, trace: Any) -> None:
        """A fault while drawing or answering. It is noted, and a plain window goes on when the other one cannot draw."""
        traceback.print_exception(kind, value, trace)
        if self._draw is not Plain:
            self._draw = Plain
            self.before.log_in_view = False
            if self.drawn is not None:
                self.drawn.frame.destroy()
                self.drawn = None
            self._changed.set()


def _dark_title(window: Any) -> None:
    """Windows' title bar in this window's colours (Windows 11), or just dark (10)."""
    try:
        window.update_idletasks()
        handle = ctypes.windll.user32.GetParent(window.winfo_id())
        for attribute, value in ((20, 1), (35, _colour(BAR)), (36, _colour(DIM))):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(handle), attribute,
                                                       ctypes.byref(ctypes.c_int(value)), 4)
    except (AttributeError, OSError):
        pass


def _colour(name: str) -> int:
    red, green, blue = (int(name[at:at + 2], 16) for at in (1, 3, 5))
    return red | green << 8 | blue << 16


# the start -----------------------------------------------------------------------------------------------------------------

# WinError: Smart App Control or another Application Control policy, a rule of the computer, a signature that is no good.
REFUSED = (4551, 1260, 577)


def refused(module: str) -> str:
    """Why ``module`` cannot be used: "" (it can), "sac" (Windows refuses its file) or "damaged"."""
    try:
        importlib.import_module(module)
        return ""
    except ImportError as err:
        print(module, err)
    try:
        found = importlib.util.find_spec(module)
        if found is not None and found.origin:
            ctypes.WinDLL(found.origin)
    except OSError as err:  # Windows' words are in the person's language; the number is not
        return "sac" if getattr(err, "winerror", 0) in REFUSED else "damaged"
    except (ImportError, AttributeError, ValueError):
        pass
    return "damaged"


def say_by_windows(*lines: str) -> None:
    """The last way to say something: a message of Windows itself."""
    print(*lines)
    starting.close()
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, "\n\n".join(lines), "Roodini", 0x40 | 0x10000)


def _say_refused(why: str, module: str) -> int:
    """Windows refuses a part of Roodini itself, or a file of it is gone."""
    if why == "damaged":
        for mark in Path(sys.base_prefix).glob("roodini-runtime-*.txt"):
            mark.unlink(missing_ok=True)  # the next time the starter makes Roodini's Python anew
        say_by_windows(w.CONSOLE_FAILS["damaged"])
        return 1
    before = Before()
    before._page = view = page("sac_self", f"Smart App Control, or a rule of this computer, refused the file of {module}.")
    try:
        Window(before, draw=Plain).run()
    except Exception:  # noqa: BLE001 - Tk is what it refuses
        traceback.print_exc()
        say_by_windows(view.title, *view.lines)
    before.finish()
    return 1


class _Words(io.TextIOBase):
    """What would go to a terminal goes into the profile's setup.log, as soon as there is a profile."""

    def __init__(self, profile: Path) -> None:
        self._folder, self._file, self._kept = profile, None, ""

    def write(self, text: str) -> int:
        if self._file is None and self._folder.is_dir():
            path = self._folder / "setup.log"
            try:
                anew = path.is_file() and path.stat().st_size > 2_000_000
                self._file = open(path, "w" if anew else "a", buffering=1, encoding="utf-8")  # noqa: SIM115
                self._file.write(self._kept)
            except OSError:
                self._file = None
        if self._file is None:
            self._kept = (self._kept + text)[-100_000:]
        else:
            try:
                self._file.write(text)
            except (OSError, ValueError):  # a full drive: no reason to stop, and what is said here may be about just that
                pass
        return len(text)

    def close(self) -> None:
        if self._file is not None:
            try:
                self._file.close()
            except OSError:
                pass


def nothing_to_ask(before: Before) -> bool:
    """All is set up, this version is installed and PhotoCraft is there: it opens, and that needs no window."""
    return (first_page(Wish.load(before.base), before.old, before.new) == "open" and install.complete(before.program)
            and _there())


def start(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="Roodini setup")
    parser.add_argument("--still", action="store_true", help="the small window that goes on while PhotoCraft is closed")
    parser.add_argument("--trouble", action="store_true", help="the companion could not start PhotoCraft (start.json)")
    args, _others = parser.parse_known_args(argv)
    words = None
    if sys.stderr is None or not sys.stderr.isatty():
        words = sys.stdout = sys.stderr = _Words(profiles.default_profile())
    print(time.strftime("%Y-%m-%d %H:%M:%S"), f"Roodini {__version__}, the setup's window", argv or "")
    for module in ("_tkinter", "PIL._imaging"):
        why = refused(module)
        if why:
            return _say_refused(why, module)
    before = Before("still" if args.still else "trouble" if args.trouble else "")
    if not before.mode and nothing_to_ask(before):
        before.launch(watched=False)
        starting.close()  # that one has a small window of its own
        before.finish()
        return 0
    window = Window(before, quiet=args.still)
    before.start()
    window.run()
    if words is not None:  # its folder may go now
        sys.stdout = sys.stderr = io.StringIO()
        words.close()
    before.finish()
    return 0


if __name__ == "__main__":
    raise SystemExit(start())
