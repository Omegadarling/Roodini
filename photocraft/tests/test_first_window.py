# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The window before PhotoCraft (first_window): which screen for which facts, one question and nothing loaded before its
answer, what each trouble says and does, and a setup that is broken off at every step and goes on.

The setup itself (setup_run.Setup) is a stand-in with prepared screens. The computer is made up: folders in a temporary
one, a PhotoCraft that is a text file, and stand-ins for its download, for Windows Installer and for the companion."""

import contextlib
import gc
import json
import os
import re
import shutil
import sys
import threading
import time
import unittest
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "src" if (ROOT / "src").is_dir() else ROOT
CORE = APP if (APP / "roodini").is_dir() else ROOT.parent / "gimp-roodini"
sys.path[:0] = [str(APP), str(CORE), str(Path(__file__).parent)]

import roodini_photocraft.__main__ as companion  # noqa: E402
from roodini_photocraft import __version__, install, setup_view, setup_words  # noqa: E402
from roodini_photocraft import first_window as fw  # noqa: E402
from roodini_photocraft import photocraft_files as pf  # noqa: E402
from test_photocraft_files import MadeUpComputer  # noqa: E402

from roodini.setup_state import HOST_LOCK, HOST_WANTED, Host, Wish  # noqa: E402

OLD, NEW = "0.51.0", __version__
RELEASE = pf.Release((0, 25, 0), "photocraft-0.25.0-windows-x64.msi", "https://example.invalid/x.msi", 1000, "0" * 64)
PORTABLE = pf.Release((0, 25, 0), "photocraft-0.25.0-windows-x64-portable.zip", "https://example.invalid/x.zip", 900, "1" * 64)


class FakeSetup:
    """setup_run.Setup with prepared screens. Like the real one it gives the setup away at once when another window asks for it,
    on a thread of its own, whatever this window does then."""

    made = []
    offered = True
    on_asked = staticmethod(lambda: None)

    def __init__(self, app, profile, *, question="plan"):
        self.app, self.base = app, Path(app.paths.base)
        self.host, self.scene = Host(self.base), SimpleNamespace(hold=False)
        self.screen = fw.page(question) if question else None
        self.pressed, self.held_at_look, self.left = [], [], False
        self.wants = []  # answers of ``missing``, the last one stays
        self.writes = True
        self.made.append(self)

    def start(self):
        ours = self.offered and self.host.take(0.3)
        if ours:
            threading.Thread(target=self.gives_way, daemon=True).start()
        return ours

    def gives_way(self):
        while not self.left:
            if self.host.asked():
                self.host.leave()
                self.on_asked()
                return
            time.sleep(0.01)

    def look(self):
        self.held_at_look.append(self.scene.hold)

    def view(self):
        return self.screen

    def act(self, action, part=""):
        self.pressed.append(action)
        wish = Wish.load(self.base) or Wish()
        if action == "start" and self.writes:
            wish.made = time.time()
            wish.save(self.base)
            self.screen = fw.page("still")
        elif action in ("pause", "go_on"):
            wish.paused = action == "pause"
            wish.save(self.base)
        elif action in fw.WINDOW_ACTIONS:
            self.on_action(action, part)

    def missing(self):
        return self.wants.pop(0) if len(self.wants) > 1 else self.wants[0] if self.wants else True

    def until(self, _part):
        return "about 20 minutes"

    def leave(self):
        self.left = True
        self.host.leave()


class Companion:
    """The process that starts PhotoCraft with Roodini."""

    pid = 424242

    def __init__(self, computer, code=None):
        self.computer, self.returncode, self.killed = computer, code, False

    def poll(self):
        return self.returncode

    def kill(self):
        self.killed, self.returncode = True, 1


@unittest.skipUnless(sys.platform == "win32", "the window before PhotoCraft is there for Windows")
class Case(MadeUpComputer):
    def setUp(self):
        super().setUp()
        self.where = self.local / "Roodini for PhotoCraft"
        self.profile = self.roaming / "Roodini for PhotoCraft"
        self.mine = self.local / "Programs" / "ArtCraft" / "PhotoCraft"
        self.done = []  # what was done to the computer, in this order
        self.seen = []  # the screens, each once in a row
        self.plain = False  # PhotoCraft is open without Roodini
        self.running = None  # what companion.json says while PhotoCraft with Roodini is open
        self.codes = []  # what Windows Installer ends with; then 0
        self.starts = []  # what a start of PhotoCraft with Roodini does; then it works
        self.signer, self.brings = pf.SIGNER, "0.25.0"
        self.loading = lambda _say, _more: None  # what happens while PhotoCraft loads
        self.windows = []
        FakeSetup.made = []
        inside = pf.candidates
        for target, name, value in (
                (pf, "candidates", lambda chosen=None: [p for p in inside(chosen) if self.root in p.parents]),
                (pf, "newest", lambda portable=False: PORTABLE if portable else RELEASE), (pf, "fetch", self.fetch),
                (pf, "signed_by", lambda _path: self.signer), (pf, "install", self.windows_installer),
                (pf, "unpack_portable", self.unpack), (install, "lay_down", self.lay_down),
                (install, "complete", lambda app: install.installed_version(app) == NEW),
                (companion, "plain_photocraft_running", lambda: self.plain),
                (companion, "running_companion", lambda _profile: self.running),
                (companion, "hand_over", lambda *_args: self.done.append("shown")),
                (fw, "LOOK_EVERY", 0.05), (fw, "LOOK_OFTEN", 0.05), (fw, "BUSY_PAUSE", 0.05), (fw, "PAUSES", (0.05,)),
                (fw.setup_plan, "PHOTOCRAFT_ROOM", 1000), (fw.Before, "launch", self.launch),
                (sys, "stdout", open(os.devnull, "w", encoding="utf-8")), (sys, "stderr", open(os.devnull, "w", encoding="utf-8"))):  # noqa: SIM115
            self.system(patch.object(target, name, value))
        self.addCleanup(sys.stdout.close)
        self.addCleanup(sys.stderr.close)
        self.addCleanup(self._close_all)

    def _close_all(self):
        for window in self.windows:
            window.finish()

    # the computer's side

    def lay_down(self, _python, shared_desktop=False):
        self.done.append("copy")
        self.assertTrue(shared_desktop)
        package = self.where / "app" / "roodini_photocraft"
        package.mkdir(parents=True, exist_ok=True)
        (package / "__init__.py").write_text(f'__version__ = "{NEW}"\n', encoding="utf-8")
        helper = self.where / "app" / "roodini" / "supervisor.py"
        helper.parent.mkdir(exist_ok=True)
        helper.write_text("", encoding="utf-8")

    def fetch(self, release, to, say, cancel=None, **more):
        self.done.append("load")
        self.assertFalse(self.windows[-1]._may_load.is_set(), "the AI's parts wait for PhotoCraft")
        self.assertTrue(FakeSetup.made[-1].scene.hold)
        file = to / release.file
        to.mkdir(parents=True, exist_ok=True)
        say(release.size // 2, release.size)
        self.loading(say, {"cancel": cancel, **more})
        if cancel():
            raise pf.DownloadError("cancelled", "paused")
        say(release.size, release.size)
        file.write_bytes(b"signed")
        return file

    def windows_installer(self, msi, log, everyone=False):
        self.assertTrue(any(window._may_load.is_set() for window in self.windows), "they load while Windows installs")
        self.done.append("install for everyone" if everyone else "install")
        code = self.codes.pop(0) if self.codes else 0
        log.write_text(f"it ended with {code}. Return value 3.", encoding="utf-8")
        if not code:
            self.put(self.programs / "ArtCraft" / "PhotoCraft" if everyone else self.mine, self.brings)
        return code

    def unpack(self, _archive, to, theirs):
        self.done.append("unpack")
        program = self.put(to, self.brings)
        return program if theirs(program) else None

    def launch(self, watched=True):
        self.done.append("open" if watched else "open alone")
        begin = self.starts.pop(0) if self.starts else self.it_works
        return begin()

    def it_works(self):
        self.running = {"pid": 1}
        return Companion(self)

    def it_ends(self, state, **more):
        def begin():
            self.report(state, **more)
            return Companion(self, 2)

        return begin

    def report(self, state, **more):
        self.profile.mkdir(parents=True, exist_ok=True)
        (self.profile / companion.START_FILE).write_text(
            json.dumps({"state": state, "at": time.time(), "pid": Companion.pid, **more}), encoding="utf-8")

    # the person's side

    def app(self, profile):
        base = Path(profile) / "roodini"
        base.mkdir(parents=True, exist_ok=True)
        return SimpleNamespace(paths=SimpleNamespace(base=base), server=SimpleNamespace(helper_script=None))

    def open(self, mode="", question="plan", **more):
        window = fw.Before(mode, make_app=self.app, make_setup=more.pop("make_setup", lambda app, profile: FakeSetup(
            app, profile, question=question)))
        self.windows.append(window)

        def changed():
            key = window.view().key
            if not self.seen or self.seen[-1] != key:
                self.seen.append(key)

        window.on_change = changed
        window.start()
        return window

    def comes(self, true, seconds=60.0):
        end = time.monotonic() + seconds
        while not true():
            self.assertLess(time.monotonic(), end, "it did not come")
            time.sleep(0.005)

    def screen(self, window, key, seconds=60.0):
        """Wait until the window shows ``key``; its view."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            view = window.view()
            if view.key == key:
                return view
            time.sleep(0.005)
        self.fail(f"{key} did not come. It shows {window.view()}, and {self.done} was done")

    def ends(self, window, seconds=60.0):
        window._thread.join(seconds)
        self.assertFalse(window._thread.is_alive(), f"it still shows {window.view()}")
        self.assertTrue(window.over)

    def finished_wish(self, **more):
        base = self.profile / "roodini"
        base.mkdir(parents=True, exist_ok=True)
        wish = Wish()
        wish.made = time.time()
        for key, value in more.items():
            setattr(wish, key, value)
        wish.save(base)

    def installed(self, version=NEW):
        self.lay_down("", shared_desktop=True)
        (self.where / "app" / "roodini_photocraft" / "__init__.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")
        self.done.clear()


class Rules(unittest.TestCase):
    def test_the_first_page(self):
        made, finished = Wish(), Wish()
        made.made = finished.made = finished.finished = 1.0
        for wish, old, page in ((None, "", "ask"), (Wish(), "", "ask"), (made, NEW, "getting"), (made, "", "getting"),
                                (finished, NEW, "open"), (None, NEW, "ask"), (None, OLD, "update"), (finished, OLD, "update"),
                                (made, "99.0.0", "older"), (None, "0.9.9", "update")):
            with self.subTest(old=old, page=page):
                self.assertEqual(fw.first_page(wish, old, NEW), page)

    def test_the_next_step(self):
        new, old = pf.Found(Path("x"), (0, 24, 6)), pf.Found(Path("x"), (0, 23, 0))
        everyones = pf.Found(Path("x"), (0, 23, 0), True)
        for here, step in (
                (fw.Here(False, True, True, new), "copy"), (fw.Here(False, True, True, new, open=True), "close_open"), (fw.Here(True, True, False), "note"),
                (fw.Here(True, open=True, photocraft=old), "show"), (fw.Here(True, True, True), "photocraft"),
                (fw.Here(True, photocraft=old), "photocraft"), (fw.Here(True, photocraft=everyones), "pc_old"),
                (fw.Here(True, photocraft=everyones, running=True), "close_pc"), (fw.Here(True, photocraft=new, running=True), "close_pc"),
                (fw.Here(True, photocraft=new), "open"), (fw.Here(True, photocraft=pf.Found(Path("x"))), "open")):
            with self.subTest(step, here=here):
                self.assertEqual(fw.next_step(here), step)
                self.assertTrue(callable(getattr(fw.Before, f"_do_{step}")))

    def test_the_same_buttons_as_setups(self):
        from roodini_photocraft import setup_run

        self.assertEqual(fw.WINDOW_ACTIONS, setup_run.WINDOW_ACTIONS)

    def test_every_screen_has_its_words_and_buttons_somebody_answers(self):
        ours = {"start", "photocraft", "again", "pause", "go_on", "details", "close", "later", "now", "browser", "storage", "sac",
                *fw.WINDOW_ACTIONS}
        keys = [*fw.OWN, "look", "getting", "elsewhere", "close_pc", "update", "updated", "pc_failed", "pc_signer",
                "pc_old", "pc_quits", "pc_slow", "copy", "sac_self", "changed", "offline", "signin", "busy", "room", "file_held"]
        for key in keys:
            with self.subTest(key):
                view = fw.page(key, old="1", new="2", have="0.9", need="0.24.0", reason="Why.", first="5 minutes", step="Now", n="1 GB",
                               drive="C", done="1 MB", so_far=" The 1 MB you have are kept.", host="github.com", at="20:15", get="2 MB")
                self.assertNotRegex(" ".join((view.title, *view.lines)), r"[{}]")
                buttons = {action for action, _words in ((view.main,) if view.main else ()) + view.more + view.links}
                self.assertLessEqual(buttons - {"ways"}, ours)

    def test_the_new_sentences_are_plain(self):
        for key, screen in fw.OWN.items():
            self.assertNotIn(key, setup_words.S)
            for line in (screen.title, *screen.lines):
                self.assertTrue(line.isascii(), line)
                self.assertNotRegex(line, r"(?i)error|failed|download manager|python|profile|\bexe\b|!")
        for reason in fw.COPY_REASON.values():
            self.assertTrue(reason.endswith("."))

    def test_the_time_in_the_taskbar(self):
        for text, short in (("about 20 minutes", "20 min"), ("about a minute", "1 min"), ("about an hour", "1 h"),
                            ("about an hour and a half", "1.5 h"), ("about 2 and a half hours", "2.5 h"), ("about 3 hours", "3 h"),
                            ("a while", ""), ("", "")):
            self.assertEqual(fw.shortly(text), short, text)
        for seconds in (30, 90, 700, 3700, 5400, 9000, 20000):  # whatever the plan says about a time is understood here
            self.assertRegex(fw.shortly(f"about {fw.setup_plan.say(seconds)}"), r"^[\d.]+ (min|h)$")

    def test_why_roodini_could_not_be_copied(self):
        full, held = OSError(28, "No space left"), PermissionError(13, "Permission denied")
        moved = shutil.Error([("a", "b", "[WinError 32] The process cannot access the file")])
        for error, words in ((full, "Drive D is full."), (shutil.Error([("a", "b", "[WinError 112] There is not enough space")]), "full"),
                             (held, "Another program is holding"), (moved, "Another program is holding"),
                             (install.ShortcutsTaken(["x.lnk"]), "the same icons"), (RuntimeError(".versions"), "the same icons"),
                             (FileNotFoundError(2, "gone"), "download Roodini again"), (ValueError("?"), "could not find out why")):
            with self.subTest(repr(error)):
                self.assertIn(words, fw.copy_reason(error, PureWindowsPath("D:/x")))

    def test_details_do_not_name_the_person(self):
        home = str(Path.home())
        self.assertEqual(fw.plain(f"in {home}\\x and {home!r}"), "in %USERPROFILE%\\x and '%USERPROFILE%'")


class ANewComputer(Case):
    def test_one_question_then_everything(self):
        window = self.open()
        view = self.screen(window, "plan")
        self.assertEqual(view.main, ("start", "Set it up"))
        time.sleep(0.2)
        self.assertEqual(self.done, [])  # not a byte before the press
        self.assertEqual(set(FakeSetup.made[0].held_at_look), {True})
        self.assertFalse((self.where / "app").exists())
        window.act("start")
        self.ends(window)
        self.assertTrue(window.opened)
        self.assertEqual(self.done, ["copy", "load", "install", "open"])
        self.assertEqual(self.seen, ["look", "plan", "getting"] if self.seen[0] == "look" else ["plan", "getting"])
        setup = FakeSetup.made[0]
        self.assertEqual(setup.pressed, ["start"])
        self.assertTrue(Wish.load(self.profile / "roodini").made)
        self.assertEqual(setup.app.server.helper_script, self.where / "app" / "roodini" / "supervisor.py")
        self.assertTrue(setup.left)  # the companion shows the setup from now on
        self.assertFalse((self.where / "downloads").exists())

    def test_what_it_says_meanwhile(self):
        said, halfway = [], threading.Event()

        def loading(_say, _more):
            halfway.set()
            time.sleep(0.05)

        self.loading = loading
        window = self.open()
        self.screen(window, "plan")
        change = window.on_change

        def changed():
            said.append(window.view())
            change()

        window.on_change = changed
        window.act("start")
        self.ends(window)
        lines = list(dict.fromkeys(view.lines[-1] for view in said if view.key == "getting"))
        self.assertEqual(lines, ["Installing Roodini", "Downloading PhotoCraft, 0%", "Downloading PhotoCraft, 50%", "Downloading PhotoCraft, 100%",
                                 "Installing PhotoCraft", "Opening PhotoCraft"])
        for view in said:
            if view.key == "getting":
                self.assertRegex(view.lines[0], r"^PhotoCraft, the photo editor, opens by itself in about [\w ]+, with a sample picture to try\.$")
                loads = view.lines[-1].startswith(("Downloading", "Installing PhotoCraft"))
                self.assertEqual(view.more, (("pause", "Pause"),) if loads else (), view.lines)

    def test_closing_the_question_leaves_nothing(self):
        for name in ("runtime", "setup", "downloads"):  # what the starter brought to ask it
            (self.where / name).mkdir(parents=True)
            (self.where / name / "file").write_text("x", encoding="utf-8")
        window = self.open()
        self.screen(window, "plan")
        self.assertTrue(self.profile.is_dir())
        window.act("close")
        self.ends(window)
        window.finish()
        self.assertFalse(self.profile.exists())
        end = time.monotonic() + 60
        while self.where.exists() and time.monotonic() < end:
            time.sleep(0.05)
        self.assertFalse(self.where.exists())
        self.assertEqual(self.done, [])

    def test_settings_from_before_stay(self):
        (self.profile / "roodini").mkdir(parents=True)
        (self.profile / "bar.json").write_text("{}", encoding="utf-8")
        window = self.open()
        self.screen(window, "plan")
        window.close()
        window.finish()
        self.assertTrue((self.profile / "bar.json").exists())

    def test_broken_off_at_every_step(self):
        """The window is closed, or the computer goes off, in the middle of each step. The next window goes on, asks nothing
        that was answered, and does nothing twice."""
        for at, before, after in (("lay_down", ["copy"], ["load", "install", "open"]),
                                  ("fetch", ["copy", "load"], ["load", "install", "open"]),
                                  ("windows_installer", ["copy", "load", "install"], ["open"]),
                                  ("launch", ["copy", "load", "install", "open"], ["open"])):
            with self.subTest(at):
                self.break_off(at, before, after)
            self._close_all()
            self.done.clear()
            self.seen.clear()
            self.running, self.starts = None, []
            for folder in (self.where, self.profile, self.mine):
                shutil.rmtree(folder, ignore_errors=True)

    def break_off(self, at, before, after):
        cuts = []

        def hook(step):
            def run(*args, **more):
                out = step(*args, **more)
                if step.__name__ == at and not cuts:
                    cuts.append(at)
                    self.windows[-1].close()
                return out

            return run

        if at == "launch":
            self.starts = [lambda: Companion(self)]  # PhotoCraft is still starting then
        with patch.object(install, "lay_down", hook(self.lay_down)), patch.object(pf, "fetch", hook(self.fetch)), \
                patch.object(pf, "install", hook(self.windows_installer)), patch.object(fw.Before, "launch", hook(self.launch)):
            window = self.open()
            self.screen(window, "plan")
            window.act("start")
            self.ends(window)
            window.finish()
            self.assertEqual((self.done, cuts, window.opened), (before, [at], False))
            self.done.clear()
            self.seen.clear()
            window = self.open()
            if at == "lay_down":  # a second after the press: it is not written down yet, so it is asked once more
                self.screen(window, "plan")
                window.act("start")
            self.ends(window)
        self.assertEqual((self.done, window.opened, "plan" in self.seen), (after, True, at == "lay_down"))

    def test_a_copy_is_finished_before_the_window_goes(self):
        slow, copied = threading.Event(), []

        def lay_down(*args, **more):
            slow.set()
            time.sleep(0.5)
            self.lay_down(*args, **more)
            copied.append(True)

        self.system(patch.object(install, "lay_down", lay_down))
        window = self.open()
        self.screen(window, "plan")
        window.act("start")
        self.assertTrue(slow.wait(60))
        window.finish(patience=0.0)
        self.assertEqual(copied, [True])

    def test_smart_app_control_is_asked_about_first(self):
        window = self.open(question="sac_first")
        self.screen(window, "sac_first")
        setup = FakeSetup.made[0]
        setup.writes = False
        window.act("start")  # "Try it here anyway" shows how much it is
        end = time.monotonic() + 60
        while setup.pressed != ["start"] and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual((setup.pressed, self.done), (["start"], []))
        setup.screen, setup.writes = fw.page("plan"), True
        self.screen(window, "plan")
        window.act("start")
        self.ends(window)
        self.assertEqual(self.done, ["copy", "load", "install", "open"])

    def test_an_answer_that_cannot_be_kept_is_asked_again(self):
        """The drive filled up between the question and its answer: Setup's screen says so."""
        window = self.open()
        self.screen(window, "plan")
        setup = FakeSetup.made[0]
        setup.writes = False
        clock = time.monotonic
        window.act("start")
        end = time.monotonic() + 60
        while not setup.pressed and time.monotonic() < end:
            time.sleep(0.01)
        setup.screen = fw.page("no_room", n="20 GB")
        with patch.object(fw.time, "monotonic", lambda: clock() + 20):
            self.screen(window, "no_room")
        self.assertEqual(self.done, ["copy"])

    def test_nothing_to_ask_where_the_tools_work_on_another_computer(self):
        self.put(self.mine)
        window = self.open(question="")
        self.ends(window)
        self.assertEqual((self.done, FakeSetup.made[0].pressed), (["copy", "open"], []))

    def test_a_profile_without_a_setup(self):
        """Where all of it works on another computer, Setup never shows itself. That is no other window that has it."""
        self.installed(OLD)
        self.put(self.mine)
        with patch.object(FakeSetup, "offered", False):
            window = self.open(question="")
            self.screen(window, "update")
            window.act("start")
            self.ends(window)
        self.assertEqual((self.done, window.opened, "elsewhere" in self.seen), (["copy", "open"], True, False))


class PhotoCraft(Case):
    """Loading and installing it."""

    def go(self):
        window = self.open()
        self.screen(window, "plan")
        window.act("start")
        return window

    def test_one_that_is_there_is_used(self):
        self.put(self.mine)
        self.ends(self.go())
        self.assertEqual(self.done, ["copy", "open"])

    def test_an_old_one_of_this_person_is_brought_up_to_date(self):
        self.put(self.mine, "0.23.0")
        self.ends(self.go())
        self.assertEqual(self.done, ["copy", "load", "install", "open"])

    def test_an_old_one_for_everyone_needs_windows_question(self):
        self.put(self.programs / "ArtCraft" / "PhotoCraft", "0.23.0")
        self.codes = [pf.CANCELLED]  # "No" at Windows' question
        window = self.go()
        view = self.screen(window, "pc_old")
        self.assertIn("You have 0.23.0, and Roodini needs 0.24.0 or newer.", view.lines[0])
        window.act("pc_update")
        end = time.monotonic() + 60
        while "install for everyone" not in self.done and time.monotonic() < end:
            time.sleep(0.01)
        self.screen(window, "pc_old")
        window.act("pc_update")
        self.ends(window)
        self.assertEqual(self.done, ["copy", "load", "install for everyone", "load", "install for everyone", "open"])

    def test_whoever_answers_no_twice_gets_the_copy_that_needs_no_administrator(self):
        """Without the password of one there would be no way on: PhotoCraft's installer refuses a second copy beside that one."""
        self.put(self.programs / "ArtCraft" / "PhotoCraft", "0.23.0")
        self.codes = [pf.CANCELLED, pf.CANCELLED]
        window = self.go()
        for times in (1, 2):
            self.screen(window, "pc_old")
            window.act("pc_update")
            self.comes(lambda times=times: self.done.count("install for everyone") == times)
        self.ends(window)
        self.assertEqual(self.done, ["copy", "load", "install for everyone", "load", "install for everyone", "load", "unpack", "open"])

    def test_it_is_closed_first(self):
        self.put(self.mine)
        self.plain = True
        window = self.go()
        self.screen(window, "close_pc")
        self.assertEqual(self.done, ["copy"])
        self.plain = False
        self.ends(window)
        self.assertEqual(self.done, ["copy", "open"])

    def test_another_installation_runs(self):
        self.codes = [pf.BUSY, pf.BUSY]
        self.ends(self.go())
        self.assertEqual(self.done, ["copy", "load", "install", "install", "install", "open"])

    def test_a_computer_that_allows_no_installers(self):
        for code in pf.NOT_ALLOWED:
            with self.subTest(code):
                self.codes = [code]
                window = self.go()
                self.ends(window)
                self.assertEqual(self.done, ["copy", "load", "install", "load", "unpack", "open"])
                self.assertTrue((self.where / "PhotoCraft" / "photocraft.exe").is_file())
                self.running = None
                self.done.clear()
                for folder in (self.where, self.profile):
                    shutil.rmtree(folder)

    def test_an_installation_that_fails(self):
        self.codes = [1603, 1603]
        window = self.go()
        view = self.screen(window, "pc_failed")
        self.assertIn("Windows Installer ended with 1603.", view.details)
        self.assertIn("Return value 3.", view.details)
        said = []
        window.show_details = said.append
        window.act("details")
        self.assertIn("1603", said[0])
        if hasattr(view, "log"):  # drawn under the screen, as on Setup's own; a second press closes it
            window.log_in_view = True
            window.act("details")
            self.assertIn("Windows Installer ended with 1603.", window.view().log)
            window.act("details")
            self.assertEqual(window.view().log, ())
            window.act("details")
        window.act("again")
        self.ends(window)  # the second time the copy without an installer comes by itself
        self.assertEqual(self.done, ["copy", "load", "install", "load", "install", "load", "unpack", "open"])

    def test_an_installer_that_says_it_worked_and_did_not(self):
        self.codes = [3010]
        window = self.go()
        self.screen(window, "pc_failed")
        self.put(self.mine)  # the person got it from its page
        self.ends(window)
        self.assertEqual(self.done, ["copy", "load", "install", "open"])

    def test_a_file_of_somebody_else(self):
        self.signer = "Somebody"
        window = self.go()
        self.screen(window, "pc_signer")
        self.assertEqual(self.done, ["copy", "load"])  # never started
        self.assertEqual([p.name for p in (self.where / "downloads").iterdir()], [])
        self.put(self.mine)
        self.ends(window)
        self.assertEqual(self.done, ["copy", "load", "open"])

    def test_a_scanner_that_takes_the_installer(self):
        """That is not the same as an installer of somebody else, and is not said."""
        taken = []

        def signed_by(path):
            if not taken:
                taken.append(path)
                path.unlink()
                return ""
            return pf.SIGNER

        self.system(patch.object(pf, "signed_by", signed_by))
        window = self.go()
        self.assertIn("is gone again. A virus scanner may have taken it away.", self.screen(window, "pc_failed").details)
        window.act("again")
        self.ends(window)
        self.assertNotIn("pc_signer", self.seen)
        self.assertEqual(self.done, ["copy", "load", "load", "install", "open"])

    def test_an_installation_that_outlived_its_window(self):
        """Windows Installer goes on when the window is closed. What was loaded for it goes with the next start; what the
        starter has in the same folder stays."""
        self.installed()
        self.finished_wish()
        self.put(self.mine)
        downloads = self.where / "downloads"
        downloads.mkdir()
        for name in (RELEASE.file, "photocraft-0.25.0-windows-x64.log", "python-3.13.17-amd64.zip.part"):
            (downloads / name).write_text("x", encoding="utf-8")
        window = self.open()
        self.ends(window)
        window.finish()
        self.assertEqual((self.done, [path.name for path in downloads.iterdir()]), (["open"], ["python-3.13.17-amd64.zip.part"]))

    def test_closed_while_windows_installs(self):
        """Windows Installer may still read the file: it stays for the next start."""
        go_on = threading.Event()

        def windows_installer(_msi, _log, _everyone=False):
            self.put(self.mine, self.brings)  # its program is there already, and it goes on
            go_on.wait(60)
            return 0

        self.system(patch.object(pf, "install", windows_installer))
        window = self.go()
        self.comes(lambda: (self.mine / "photocraft.exe").is_file())
        window.finish(patience=0.1)
        self.assertEqual([path.name for path in (self.where / "downloads").iterdir()], [RELEASE.file])
        go_on.set()
        self.ends(window)

    def test_a_choice_that_cannot_be_kept(self):
        """The drive is full. The button does not end in a fault; the screen stays."""
        self.codes = [1603]
        window = self.go()
        self.screen(window, "pc_failed")
        window.choose_file = lambda: "C:/x/photocraft.exe"
        with patch.object(pf, "choose", side_effect=OSError(28, "No space left")):
            window.act("find")
        self.put(self.mine)
        self.ends(window)
        self.assertTrue(window.opened)

    def test_chosen_by_hand(self):
        self.codes = [1603]
        window = self.go()
        self.assertIn(("find", "Choose where it is"), self.screen(window, "pc_failed").more)
        window.choose_file = lambda: ""
        window.act("find")
        chosen = self.put(self.root / "somewhere")
        window.choose_file = lambda: str(chosen)
        window.act("find")
        self.ends(window)
        self.assertEqual(pf.chosen_before(self.profile), chosen)

    def test_one_that_is_gone_again_is_not_loaded_without_a_word(self):
        self.installed()
        self.finished_wish(finished=time.time())
        window = self.open()
        view = self.screen(window, "pc_get")
        self.assertEqual(view.main, ("start", "Get PhotoCraft"))
        time.sleep(0.2)
        self.assertEqual(self.done, [])
        window.act("start")
        self.ends(window)
        self.assertEqual(self.done, ["load", "install", "open"])
        self.assertEqual(FakeSetup.made[0].pressed, [])  # agreed to PhotoCraft, not to the AI

    def test_nor_an_old_one_replaced(self):
        self.installed()
        self.finished_wish(finished=time.time())
        self.put(self.mine, "0.23.0")
        window = self.open()
        self.assertEqual(self.screen(window, "pc_new").main, ("start", "Update PhotoCraft"))
        self.assertEqual(self.done, [])
        window.act("start")
        self.ends(window)
        self.assertEqual(self.done, ["load", "install", "open"])

    def test_a_drive_without_room(self):
        room = SimpleNamespace(free=0)
        self.system(patch.object(fw.shutil, "disk_usage", lambda _path: room))
        real = fw.Before._wait
        self.system(patch.object(fw.Before, "_wait", lambda window, seconds: real(window, min(seconds, 0.05))))
        window = self.go()
        view = self.screen(window, "room")
        self.assertEqual((view.title, view.main[0]), ("Drive C is full" if self.where.drive == "C:" else view.title, "storage"))
        window.act("storage")
        self.assertIn("storage", FakeSetup.made[0].pressed)
        self.assertEqual(self.done, ["copy"])
        room.free = 5000
        self.ends(window)


class TheLine(Case):
    def go(self, loading):
        self.loading = loading
        window = self.open()
        self.screen(window, "plan")
        window.act("start")
        return window

    def test_what_is_wrong_with_it(self):
        window, seen = None, {}

        def loading(_say, more):
            waits = more["waiting"]
            waits(why="network", until=time.time() + 2, have=1, host="github.com")
            seen["first"] = window.view().key
            for why, wait in (("network", 5), ("signin", 10), ("busy", 60), ("held", 60), ("disk", 5), ("blocked", 60), ("other", 60)):
                waits(why=why, until=time.time() + wait, have=500_000_000, host="objects.example", detail=f"about {why}", need=2_000_000_000)
                seen[why] = window.view()
            waits(why="")
            window._cut_since = time.monotonic() - setup_view.LONG - 1
            waits(why="network", until=time.time() + 60)
            seen["long"] = window.view()
            _say(700, 1000)
            seen["over"] = window.view()

        window = self.go(loading)
        self.ends(window)
        self.assertEqual(seen["first"], "getting")  # one short break is not worth a word
        self.assertEqual({why: view.key for why, view in seen.items() if why != "first"}, {
            "network": "offline", "signin": "signin", "busy": "busy", "held": "file_held", "disk": "room", "blocked": "blocked",
            "other": "other", "long": "blocked", "over": "getting"})
        self.assertIn("The 477 MB you have are kept.", seen["network"].lines[0])
        self.assertEqual(seen["busy"].title, "objects.example is busy")
        self.assertIn("about network", seen["network"].details)
        self.assertNotIn("ways", [action for action, _words in seen["blocked"].more])  # none of them brings PhotoCraft
        self.assertEqual(self.done, ["copy", "load", "install", "open"])

    def test_try_now(self):
        def loading(_say, more):
            before = more["nudged"]()
            for _ in range(2):
                more["waiting"](why="network", until=time.time() + 60)
            window.act("now")
            self.assertNotEqual(more["nudged"](), before)

        window = self.go(loading)
        self.ends(window)
        self.assertEqual(self.done, ["copy", "load", "install", "open"])

    def test_without_an_answer_it_waits_and_goes_on(self):
        self.answers = [OSError("no line"), OSError("no line"), OSError("no line"), None]

        def newest(_portable=False):
            answer = self.answers.pop(0) if self.answers else None
            if answer:
                raise answer
            return RELEASE

        self.system(patch.object(pf, "newest", newest))
        self.system(patch.object(pf, "wait_for_line", lambda _folder, **_more: (_ for _ in ()).throw(pf.DownloadError("network", "cut"))))
        window = self.go(lambda _say, _more: None)
        self.ends(window)
        self.assertIn("offline", self.seen)
        self.assertEqual(self.done, ["copy", "load", "install", "open"])

    def test_closed_while_it_loads(self):
        """It ends at once, and PhotoCraft's page is asked nothing more."""
        asked = []
        self.system(patch.object(pf, "newest", lambda portable=False: asked.append(portable) or RELEASE))

        def loading(_say, more):
            while not more["cancel"]():
                time.sleep(0.01)

        window = self.go(loading)
        self.comes(lambda: "load" in self.done)
        window.finish()
        self.assertFalse(window._thread.is_alive())
        self.assertEqual((asked, self.done), ([False], ["copy", "load"]))

    def test_pause_and_go_on(self):
        loads = []

        def loading(_say, more):
            loads.append(1)
            if len(loads) == 1:
                window.act("pause")
                self.assertTrue(more["cancel"]())

        window = self.go(loading)
        view = self.screen(window, "paused")
        self.assertEqual((view.main, view.more, view.links), (("go_on", "Go on"), (), ()))
        self.comes(lambda: Wish.load(self.profile / "roodini").paused)
        window.finish()  # closed while it rests

        window = self.open()
        self.screen(window, "paused")
        self.assertEqual(self.done, ["copy", "load"])
        window.act("go_on")
        self.ends(window)
        self.assertFalse(Wish.load(self.profile / "roodini").paused)
        self.assertEqual(self.done, ["copy", "load", "load", "install", "open"])

    def test_a_file_that_arrives_damaged_twice(self):
        faults = [pf.DownloadError("hash", "twice")]

        def loading(_say, _more):
            if faults:
                raise faults.pop()

        window = self.go(loading)
        view = self.screen(window, "changed")
        self.assertEqual(view.more, ())
        window.act("again")
        self.ends(window)
        self.assertEqual(self.done, ["copy", "load", "load", "install", "open"])


class StartingIt(Case):
    def setUp(self):
        super().setUp()
        self.installed()
        self.finished_wish(finished=time.time())
        self.program = self.put(self.mine)

    def test_it_closes_right_away(self):
        self.profile.mkdir(parents=True, exist_ok=True)
        (self.profile / "photocraft.log").write_text("of an earlier start\nno graphics driver", encoding="utf-8")
        self.starts = [self.it_ends("quits", code=3, log=20)] * 2
        window = self.open()
        view = self.screen(window, "pc_quits")
        self.assertIn("PhotoCraft ended with 3.", view.details)
        self.assertIn("no graphics driver", view.details)
        self.assertNotIn("earlier", view.details)
        with patch.object(fw.subprocess, "Popen") as alone:
            window.act("pc_alone")
            end = time.monotonic() + 60
            while not alone.called and time.monotonic() < end:
                time.sleep(0.01)
        self.assertEqual(alone.call_args[0][0], [str(self.program)])
        self.screen(window, "pc_quits")
        self.plain = True  # it runs, by itself
        self.screen(window, "close_pc")
        self.plain = False
        self.screen(window, "pc_quits")
        window.act("again")
        self.ends(window)
        self.assertEqual(self.done, ["open", "open", "open"])

    def test_it_takes_very_long(self):
        started = []

        def slowly():
            self.report("slow", photocraft=0)
            started.append(Companion(self))
            return started[-1]

        self.starts = [slowly]
        window = self.open()
        self.screen(window, "pc_slow")
        window.act("again")
        self.ends(window)
        self.assertTrue(started[0].killed)
        self.assertEqual(self.done, ["open", "open"])

    def test_it_comes_after_all(self):
        self.starts = [lambda: (self.report("slow"), Companion(self))[1]]
        window = self.open()
        self.screen(window, "pc_slow")
        self.running = {"pid": 1}
        self.ends(window)
        self.assertTrue(window.opened)

    def test_not_a_word(self):
        """The program that starts PhotoCraft hangs before it can say anything."""
        started = []

        def hangs():
            started.append(Companion(self))
            return started[-1]

        self.starts = [hangs]
        self.system(patch.object(fw, "NO_WORD", 0.3))
        (self.profile / "companion.log").write_text("starting", encoding="utf-8")
        window = self.open()
        self.assertEqual(self.screen(window, "pc_slow").details, "starting")
        window.act("again")
        self.ends(window)
        self.assertEqual((started[0].killed, self.done), (True, ["open", "open"]))

    def test_it_was_closed_again_at_once(self):
        self.starts = [self.it_ends("there")]
        window = self.open()
        self.ends(window)
        self.assertEqual((window.opened, self.done, "no_start" in self.seen), (True, ["open"], False))

    def test_roodini_itself_fails(self):
        (self.profile / "companion.log").write_text("Traceback: a part is missing", encoding="utf-8")
        self.starts = [self.it_ends("failed")]
        window = self.open()
        view = self.screen(window, "no_start")
        self.assertIn("a part is missing", view.details)
        window.act("again")
        self.ends(window)
        self.assertEqual(self.done, ["open", "open"])

    def test_it_never_goes_round_in_circles(self):
        self.starts = [self.it_ends("none")] * 3
        window = self.open()
        self.screen(window, "no_start")
        self.assertEqual(self.done, ["open"] * 3)

    def test_the_icon_brings_the_window_when_it_cannot_start_photocraft(self):
        with self.subTest("it closed right away"):
            self.report("quits", code=1)
            window = self.open("trouble", question="plan")
            self.screen(window, "pc_quits")
            window.act("again")
            self.ends(window)
            self.assertEqual((self.done, "plan" in self.seen), (["open"], False))
        with self.subTest("there is none"):
            self.running = None
            self.done.clear()
            self.program.unlink()
            self.report("none")
            window = self.open("trouble")
            self.screen(window, "pc_get")
            self.assertEqual(self.done, [])


class Versions(Case):
    def test_an_update(self):
        self.installed(OLD)
        self.put(self.mine)
        window = self.open()
        view = self.screen(window, "update")
        self.assertIn(f"You have {OLD}. This is {NEW}.", view.lines[0])
        self.assertEqual(self.done, [])
        window.act("start")
        self.ends(window)
        self.assertEqual((self.done, FakeSetup.made[0].pressed), (["copy", "open"], []))
        self.assertNotIn("plan", self.seen)

    def test_an_update_while_photocraft_is_open(self):
        self.installed(OLD)
        self.put(self.mine)
        self.running = {"pid": 1}
        window = self.open()
        self.screen(window, "update")
        window.act("start")
        view = self.screen(window, "close_open")
        self.assertEqual((view.title, view.more), ("Please close PhotoCraft", (("later", "Not now"),)))
        self.assertEqual(self.done, [])  # nothing changes under the open one
        self.running = None
        self.ends(window)
        self.assertEqual(self.done, ["copy", "open"])

    def test_photocraft_is_closed_while_the_update_asks(self):
        """Then its small window comes, which goes on with the setup. It does not take this one's place."""
        self.installed(OLD)
        self.put(self.mine)
        self.finished_wish()
        self.running = {"pid": 1}
        window = self.open()
        self.screen(window, "update")
        self.running = None
        small = self.open("still", question="still")
        self.ends(small)
        self.assertEqual((small.handed_over, self.done), (True, []))
        window.act("start")
        self.ends(window)
        self.assertEqual((window.handed_over, self.done), (False, ["copy", "open"]))

    def test_openfill_is_open(self):
        """The PhotoCraft it started holds no lock of its own, so only OpenFill's folder tells about it."""
        old = self.roaming / "OpenFill for PhotoCraft"
        old.mkdir()
        self.put(self.mine)
        with patch.object(companion, "running_companion", lambda profile: self.running if profile != old else {"pid": 2} if self.plain is None else None):
            self.plain = None
            window = self.open()
            self.screen(window, "plan")
            window.act("start")
            self.screen(window, "close_pc")
            self.assertEqual(self.done, ["copy"])
            self.plain = False
            self.ends(window)
        self.assertEqual(self.done, ["copy", "open"])

    def test_an_older_download(self):
        self.put(self.mine)
        for press, done in (("photocraft", ["open alone"]), ("start", ["copy", "open"])):
            with self.subTest(press):
                self.installed("99.0.0")
                self.running = None
                window = self.open()
                view = self.screen(window, "older")
                self.assertIn("You have 99.0.0.", view.lines[0])
                window.act(press)
                self.ends(window)
                self.assertEqual(self.done, done)
                self.done.clear()

    def test_when_all_is_done_no_window_is_needed(self):
        self.installed()
        self.put(self.mine)
        self.finished_wish(finished=time.time())
        self.assertTrue(fw.nothing_to_ask(fw.Before()))
        with patch.object(fw, "Window") as window, patch.object(fw, "refused", return_value=""):
            self.assertEqual(fw.start([]), 0)
        window.assert_not_called()
        self.assertEqual(self.done, ["open alone"])
        self.finished_wish()  # parts are still missing
        self.assertFalse(fw.nothing_to_ask(fw.Before()))

    def test_a_copy_that_lost_a_file_is_made_again(self):
        self.installed()
        self.put(self.mine)
        self.finished_wish(finished=time.time())
        whole = [False]
        self.system(patch.object(install, "complete", lambda _app: whole[0]))
        real = self.lay_down

        def lay_down(*args, **more):
            real(*args, **more)
            whole[0] = len(self.done) > 1  # a virus scanner takes a file of the first one as well

        self.system(patch.object(install, "lay_down", lay_down))
        window = self.open()
        view = self.screen(window, "copy")
        self.assertIn("Virus scanners do that by mistake", view.lines[0])
        window.act("again")
        self.ends(window)
        self.assertEqual(self.done, ["copy", "copy", "open"])


class Windows(Case):
    """Two of them, and the small one."""

    def test_the_newer_one_goes_on(self):
        first = self.open()
        self.screen(first, "plan")
        second = self.open()
        self.ends(first)
        self.assertTrue(first.handed_over)
        first.finish()
        self.assertTrue(self.profile.exists())  # nothing is tidied away under the second one
        self.screen(second, "plan")
        second.act("start")
        self.ends(second)
        self.assertEqual(self.done, ["copy", "load", "install", "open"])

    def test_another_one_is_opened_while_photocraft_loads(self):
        """An impatient second double-click. The first window goes, the second one goes on with the same file."""
        rounds = []

        def loading(_say, more):
            rounds.append(1)
            while len(rounds) == 1 and not more["cancel"]():
                time.sleep(0.01)

        self.loading = loading
        first = self.open()
        self.screen(first, "plan")
        first.act("start")
        self.comes(lambda: rounds)
        second = self.open()
        self.ends(first)
        self.assertTrue(first.handed_over)
        self.ends(second)
        self.assertEqual((self.done, second.opened), (["copy", "load", "load", "install", "open"], True))

    def test_never_two_at_work(self):
        """The first one gives the setup away in the middle of a step that must not be cut off: the second one waits for its end,
        and does not do it again."""
        for slow in ("lay_down", "windows_installer"):
            with self.subTest(slow):
                at_work, most, step = [], [], getattr(self, slow)

                def slowly(*args, step=step, at_work=at_work, most=most, **more):
                    at_work.append(1)
                    most.append(len(at_work))
                    try:
                        time.sleep(0.5)
                        return step(*args, **more)
                    finally:
                        at_work.pop()

                with patch.object(*((install, "lay_down") if slow == "lay_down" else (pf, "install")), slowly):
                    first = self.open()
                    self.screen(first, "plan")
                    first.act("start")
                    self.comes(lambda at_work=at_work: at_work)
                    second = self.open()
                    if slow == "lay_down":  # the answer is not written down yet
                        self.screen(second, "plan")
                        second.act("start")
                    self.ends(first)
                    self.ends(second)
                self.assertEqual((most, self.done, first.handed_over, second.opened),
                                 ([1], ["copy", "load", "install", "open"], True, True))
            self._close_all()
            self.done.clear()
            self.running = None
            for folder in (self.where, self.profile, self.mine):
                shutil.rmtree(folder, ignore_errors=True)

    def test_a_request_that_was_left_behind(self):
        """A window was killed while it asked another one to let go. Its note must not close every window from then on."""
        base = self.profile / "roodini"
        base.mkdir(parents=True)
        (base / HOST_WANTED).write_text("", encoding="utf-8")
        window = self.open()
        self.screen(window, "plan")
        time.sleep(0.3)
        self.assertFalse(window.over)
        window.act("start")
        self.ends(window)
        self.assertTrue(window.opened)

    def test_one_that_does_not_let_go(self):
        base = self.profile / "roodini"
        base.mkdir(parents=True)
        other = Host(base)
        self.assertTrue(other.take(0))
        window = self.open()
        self.screen(window, "elsewhere")
        other.leave()
        self.screen(window, "plan")

    def test_the_small_window(self):
        self.installed()
        self.put(self.mine)
        self.finished_wish()
        window = self.open("still", question="still")
        self.screen(window, "still")
        self.assertEqual(window.title(), "20 min left · Roodini")
        self.assertFalse(FakeSetup.made[0].scene.hold)
        end = time.monotonic() + 60
        while False not in FakeSetup.made[0].held_at_look[1:] and time.monotonic() < end:
            time.sleep(0.01)
        self.assertIn(False, FakeSetup.made[0].held_at_look[1:])  # it goes on loading
        self.assertEqual(self.done, [])
        self.running = {"pid": 1}  # PhotoCraft with Roodini was opened
        self.ends(window)
        self.assertTrue(FakeSetup.made[0].left)

        self.running = None
        window = self.open("still", question="still")
        self.screen(window, "still")
        window.act("photocraft")
        self.ends(window)
        self.assertEqual(self.done, ["open"])

    def test_the_small_window_has_nothing_to_do(self):
        self.installed()
        self.finished_wish(finished=time.time())
        FakeSetup.missing, before = lambda _self: False, FakeSetup.missing
        self.addCleanup(setattr, FakeSetup, "missing", before)
        window = self.open("still", question="here")
        self.ends(window)
        self.assertNotIn("here", self.seen)

    def test_the_small_window_does_not_take_the_setup_away(self):
        """Any other window gives it up as soon as it is asked: the small one does not ask."""
        self.finished_wish()
        first = self.open(question="still")
        self.comes(lambda: FakeSetup.made and FakeSetup.made[0].host.ours)
        small = self.open("still", question="still")
        self.ends(small)
        self.assertTrue(small.handed_over)
        time.sleep(0.2)
        self.assertFalse(first.handed_over)

    def test_the_small_window_leaves_another_one_alone(self):
        self.finished_wish()
        other = Host(self.profile / "roodini")
        self.assertTrue(other.take(0))
        self.addCleanup(other.leave)
        window = self.open("still", question="still")
        self.ends(window)
        self.assertNotIn("still", self.seen)


class Silence(Case):
    """Whatever goes wrong becomes a screen or a message of Windows."""

    def test_a_fault_in_the_program(self):
        faults = [ValueError("something nobody thought of")]

        def make_setup(app, profile):
            if faults:
                raise faults.pop()
            return FakeSetup(app, profile)

        window = self.open(make_setup=make_setup)
        view = self.screen(window, "no_start")
        self.assertIn("something nobody thought of", view.details)
        window.act("again")
        self.screen(window, "plan")

    def test_a_fault_in_a_step(self):
        faults = [PermissionError(13, "held", "x"), OSError(22, "nobody knows"), KeyError("strange")]

        def lay_down(*args, **more):
            if faults:
                raise faults.pop(0)
            return self.lay_down(*args, **more)

        self.system(patch.object(install, "lay_down", lay_down))
        window = self.open()
        self.screen(window, "plan")
        window.act("start")
        for words, fault in (("Another program is holding one of its files.", "held"), ("could not find out why", "nobody knows"),
                             ("could not find out why", "strange")):  # two look the same, and a press counts for the one that is shown
            end = time.monotonic() + 60
            view = window.view()
            while not (view.key == "copy" and fault in (view.details or "")) and time.monotonic() < end:
                time.sleep(0.01)
                view = window.view()
            self.assertIn(words, view.lines[0])
            self.assertIn(fault, view.details)
            window._presses.put("again")
        self.ends(window)
        self.assertEqual(self.done, ["copy", "load", "install", "open"])

    def test_settings_that_cannot_be_copied(self):
        faults = [OSError(5, "OpenFill's settings")]

        def ready_profile():
            if faults:
                raise faults.pop()
            return real()

        real = fw.profiles.ready_profile
        self.system(patch.object(fw.profiles, "ready_profile", ready_profile))
        window = self.open()
        view = self.screen(window, "copy")
        self.assertIn("Your settings from before could not be copied.", view.lines[0])
        window.act("again")
        self.screen(window, "plan")

    def test_a_module_windows_refuses(self):
        self.assertEqual(fw.refused("PIL._imaging"), "")
        broken = self.root / "modules"
        broken.mkdir()
        (broken / "taken_away.pyd").write_bytes(b"not a module")
        with patch.object(sys, "path", [str(broken), *sys.path]):
            fw.importlib.invalidate_caches()
            self.assertEqual(fw.refused("taken_away"), "damaged")
            for number, why in ((4551, "sac"), (1260, "sac"), (126, "damaged")):
                error = OSError()
                error.winerror = number
                with patch.object(fw.ctypes, "WinDLL", side_effect=error):
                    self.assertEqual(fw.refused("taken_away"), why, number)
        self.assertEqual(fw.refused("never_was_there"), "damaged")

    def test_a_refused_part_is_told_without_it(self):
        with patch.object(fw, "refused", side_effect=lambda module: "sac" if module.startswith("PIL") else ""), \
                patch.object(fw, "Window") as window:
            self.assertEqual(fw.start([]), 1)
        shown = window.call_args
        self.assertEqual((shown[0][0].view().key, shown[1]["draw"]), ("sac_self", fw.Plain))
        with patch.object(fw, "refused", return_value="sac"), patch.object(fw, "Window", side_effect=RuntimeError("no Tk")), \
                patch.object(fw, "say_by_windows") as said:
            self.assertEqual(fw.start([]), 1)
        self.assertEqual(said.call_args[0][0], "Windows blocks a part of Roodini")

    def test_a_damaged_python_is_made_new_the_next_time(self):
        base = self.root / "runtime"
        base.mkdir()
        mark = base / "roodini-runtime-3.13.17-13.0.0.txt"
        mark.write_text("", encoding="utf-8")
        with patch.object(fw, "refused", return_value="damaged"), patch.object(fw.sys, "base_prefix", str(base)), \
                patch.object(fw, "say_by_windows") as said:
            self.assertEqual(fw.start([]), 1)
        self.assertFalse(mark.exists())
        said.assert_called_once_with(setup_words.CONSOLE_FAILS["damaged"])

    def test_a_drive_without_a_byte_left(self):
        """Not even a lock can be made there. That is no other window, and the log, which cannot be written either, stops nothing."""
        full, real = [True], Path.write_bytes

        def write_bytes(path, data):
            if full and self.profile in path.parents:
                raise OSError(28, "No space left on device")
            return real(path, data)

        self.system(patch.object(Path, "write_bytes", write_bytes))
        self.system(patch.object(fw, "hold", lambda _path, _wait=0.5: None))
        self.system(patch.object(FakeSetup, "start", lambda setup, real=FakeSetup.start: not full and real(setup)))
        window = self.open()
        self.assertEqual(self.screen(window, "room").main[0], "storage")
        self.assertNotIn("elsewhere", self.seen)
        full.clear()
        self.screen(window, "plan")
        window.act("start")
        self.ends(window)
        self.assertTrue(window.opened)

        self.profile.mkdir(parents=True, exist_ok=True)
        words = fw._Words(self.profile)
        words.write("one\n")
        with patch.object(words, "_file", SimpleNamespace(write=lambda _text: (_ for _ in ()).throw(OSError(28, "No space")), close=lambda: None)):
            self.assertEqual(words.write("two\n"), 4)
        words.close()

    def test_a_file_that_nobody_may_open(self):
        """The drive has room, and one file of Roodini's is not to be had: that is no other window either."""
        blocked = self.profile / "roodini" / HOST_LOCK
        blocked.mkdir(parents=True)  # a folder in its place answers as a file of somebody else does
        self.system(patch.object(FakeSetup, "start", lambda setup, real=FakeSetup.start: not blocked.is_dir() and real(setup)))
        window = self.open()
        view = self.screen(window, "copy")
        self.assertIn("Another program is holding one of its files.", " ".join(view.lines))
        blocked.rmdir()
        self.screen(window, "plan")
        self.assertNotIn("elsewhere", self.seen)

    def test_words_wait_for_the_profile(self):
        words = fw._Words(self.profile)
        words.write("before there was a folder\n")
        self.assertFalse(self.profile.exists())
        self.profile.mkdir(parents=True)
        words.write("and after\n")
        words.close()
        self.assertEqual((self.profile / "setup.log").read_text(encoding="utf-8"), "before there was a folder\nand after\n")


def _tk():
    try:
        import tkinter

        root = tkinter.Tk()
        root.destroy()
        del root
        gc.collect()  # here and now: Tcl ends the program when another thread does it
        return True
    except Exception:  # noqa: BLE001 - no Tk or no desktop
        return False


@unittest.skipUnless(sys.platform == "win32" and _tk(), "a desktop with Tk")
class Drawn(Case):
    """The window itself, with the plain way to draw a screen."""

    def window(self, view, draw=fw.Plain, **more):
        before = fw.Before()
        before._page = view
        before.pressed = []
        before.act = lambda action, part="": before.pressed.append(action)
        window = fw.Window(before, draw=draw, quiet=True)
        self.addCleanup(lambda: self.destroy(window))
        self.pump(window)
        for name, value in more.items():
            setattr(before, name, value)
        return before, window

    @staticmethod
    def destroy(window):
        with contextlib.suppress(Exception):
            window.root.destroy()
        window.__dict__.clear()
        gc.collect()  # on this thread, see _tk

    @staticmethod
    def pump(window, seconds=0.2):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            window.root.update()
            time.sleep(0.01)

    def words(self, widget):
        out = [widget.cget("text")] if widget.winfo_class() in ("Label", "Button") else []
        for child in widget.winfo_children():
            out += self.words(child)
        return out

    def test_every_own_screen_can_be_drawn_without_pillow(self):
        blanks = dict(old="0.51.0", new="0.53.0", have="0.23.0", need="0.24.0", reason="Drive C is full.", first="5 minutes",
                      step="Downloading PhotoCraft, 41%", n="1.2 GB", drive="C", done="130 MB", so_far="", get="163 MB", host="github.com", at="20:15")
        before, window = self.window(fw.page("look"))
        for key in ("sac_self", "getting", *fw.OWN, "pc_failed", "copy", "close_pc", "offline"):
            view = fw.page(key, **blanks)
            before._page = view
            before.on_change()
            self.pump(window)
            words = self.words(window.root)
            for text in (view.title, *view.lines, *(words for _a, words in ((view.main,) if view.main else ()) + view.more)):
                self.assertIn(text, words, key)
            self.assertTrue(window.placed)
            self.assertLessEqual(window.root.winfo_reqwidth(), fw.scale.px(fw.WIDTH), key)

    def test_an_enter_from_the_black_window_does_nothing(self):
        before, window = self.window(fw.page("pc_get"))
        window._since = time.monotonic()
        window._enter(None)
        self.assertEqual(before.pressed, [])
        window._since -= fw.ENTER_AFTER
        window._enter(None)
        self.assertEqual(before.pressed, ["start"])
        before._page = fw.page("pc_failed")  # another screen: the second half of a double-click was not meant for it
        before.on_change()
        self.pump(window)
        window._enter(None)
        self.assertEqual(before.pressed, ["start"])

    def test_the_second_click_of_a_double_click_does_not_go_through(self):
        """"Getting things ready" has fewer lines than the question. The window shrank under a second click on "Set it up", which then
        went to the folder that lay behind it. The pages before that press stay as large as they are."""
        blanks = dict(can="This computer can do all of it.", get="15.3 GB", time="50 minutes", first="2 minutes", pc=fw.w.WITH_PC, amber="",
                      drive="C", free="214 GB", step="Installing Roodini")
        for action, stays in (("start", True), ("ways", False)):
            with self.subTest(action):
                before, window = self.window(fw.page("plan", **blanks))
                question = window.root.winfo_height()
                window._since -= fw.ENTER_AFTER
                window.act(action)
                self.assertEqual(before.pressed, [action])
                before._page = fw.page("getting", **blanks)
                with patch.object(window.root, "geometry") as sized:
                    before.on_change()
                    self.pump(window)
                self.assertLess(window.root.winfo_reqheight(), question, "else this test says nothing")
                high = int(re.match(r"\d+x(\d+)", sized.call_args.args[0])[1])
                self.assertEqual(high, question if stays else window.root.winfo_reqheight())
                self.destroy(window)

    def test_escape_goes_back_or_closes(self):
        closed = []
        before, window = self.window(fw.page("place", n="5 GB", drive="C", no=""), close=lambda: closed.append(True))
        window._since -= 1
        window._escape(None)
        self.assertEqual((before.pressed, closed), (["back"], []))
        before._page = fw.page("pc_get")
        window._escape(None)
        self.assertEqual((before.pressed, closed), (["back"], [True]))

    def test_a_fault_while_drawing_does_not_end_in_silence(self):
        def draw(*_args, **_more):
            raise RuntimeError("no such font")

        _before, window = self.window(fw.page("pc_get"), draw=draw)
        self.pump(window, 0.5)
        self.assertIsInstance(window.drawn, fw.Plain)
        self.assertIn("Roodini needs PhotoCraft", self.words(window.root))
        self.assertTrue(window.placed)

    def test_details_can_be_copied_and_closed(self):
        _before, window = self.window(fw.page("pc_failed"))
        window.show_details("Windows Installer ended with 1603.")
        self.pump(window)
        self.assertIn("Copy", self.words(window.details))
        window.details.destroy()

    def test_it_goes_when_the_work_is_over(self):
        before, window = self.window(fw.page("look"))
        before.over = True
        stayed = []
        window.root.after(30_000, lambda: (stayed.append(True), window.root.quit()))
        window.run()
        self.assertEqual(stayed, [])


if __name__ == "__main__":
    unittest.main()
