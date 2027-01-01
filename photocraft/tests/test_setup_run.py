# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The setup at work (setup_run.Setup): every button once, whole evenings, two windows of Roodini, everything that can break on the way,
and a random person who presses whatever is there.

The real App, wish, queue and catalog, in a throw-away folder. Only the computer and the worker are made up: the files are a millionth
of their size, and nothing is loaded from anywhere, started or installed."""

import errno
import hashlib
import inspect
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import suppress
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_setup_view as t  # noqa: E402
from roodini_photocraft import photocraft_files, setup_run  # noqa: E402
from roodini_photocraft import setup_view as v  # noqa: E402
from roodini_photocraft import setup_words as w  # noqa: E402
from roodini_photocraft.setup_run import ACTIONS, LESSON_ACTIONS, WINDOW_ACTIONS, Setup  # noqa: E402

from roodini import app as app_module  # noqa: E402
from roodini import catalog, comfy_setup, computer, engine_doctor, engine_removal, setup_state, uninstall_plan  # noqa: E402
from roodini.config import ENGINE_FOLDER, comfy_layout  # noqa: E402
from roodini.setup_plan import GB, PART_OF, Drive, Facts  # noqa: E402
from roodini.setup_state import ENGINE, Wish, key_of  # noqa: E402
from roodini.shared_files import drop, hold, read_json, write_json  # noqa: E402

SMALL, PEOPLE, SELECT, CHANGE = ALL = ("lama-big", "rorem-sdxl", "wevisone-vl-2b-bf16", "dreamshaper-8-inpainting")
SELECT_SMALL = "wevisone-vl-2b-int8"
CARD, DRIVER = "NVIDIA GeForce RTX 4060", (591, 44)
DEVICE = f"cuda:0 {CARD} : cudaMallocAsync"
CORE = str(Path(setup_state.__file__).resolve().parents[1])
OTHER_WINDOW = """
import sys, time; sys.path.insert(0, sys.argv[1])
from pathlib import Path; from roodini.setup_state import Host
host = Host(Path(sys.argv[2])); print('has' if host.take() else 'no', flush=True)
while sys.argv[3] == 'stubborn' or not host.asked(): time.sleep(0.05)
host.leave(); print('left', flush=True)
"""


def tiny(entry):
    """The same model with files of a millionth of their size."""
    files = []
    for f in entry.files:
        data = body(f.dest, max(1, (f.size or 10**6) // 10**6))
        files.append(replace(f, size=len(data), sha256=hashlib.sha256(data).hexdigest()))
    return replace(entry, files=tuple(files))


def body(name, size):
    return (name.encode() * (size // len(name) + 1))[:size]


class World(unittest.TestCase):
    """A computer with an 8 GB card, and a worker that does what a test tells it."""

    window = False

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.profile, self.place = self.root / "profile", self.root / "Roodini" / "ComfyUI"
        self.comfy = self.place / ENGINE_FOLDER
        for name in ("person", "roaming"):
            (self.root / name).mkdir()
        env = {k: x for k, x in os.environ.items() if not k.startswith(("ROODINI_", "OPENFILL_"))}
        env.update(LOCALAPPDATA=str(self.root), APPDATA=str(self.root / "roaming"), USERPROFILE=str(self.root / "person"), HOME=str(self.root / "person"))
        self.patch(patch.dict(os.environ, env, clear=True))
        self.free, self.wakes, self.opened_pages = 400 * GB, 0, []
        self.facts = Facts(vendor="nvidia", card=CARD, vram=8188 / 1024, ram=16.0, capability=8.9, driver=DRIVER, home=str(self.place),
                           drives=(Drive(str(self.place)[:3], self.free, True),),  # as setup_plan tells one: by the first three letters of a path
                           photocraft=not self.window, battery=False, unpacks=True)
        self.driver, self.runtime, self.card = DRIVER, False, None  # what they say when they are asked again
        for name, answer in (("look", lambda: self.facts), ("drives", lambda *_: list(self.facts.drives)), ("power", lambda: (self.facts.plugged, self.facts.battery)),
                             ("metered", lambda *_: False), ("driver_now", lambda: self.driver), ("free_on", lambda _p: self.free), ("system", lambda: "win32"),
                             ("runtime", lambda: self.runtime), ("card", lambda *_: self.card), ("_can_write", lambda _p: True)):
            self.patch(patch.object(computer, name, answer))
        self.theirs = []  # folders with a ComfyUI of her own
        self.patch(patch.object(comfy_setup, "detect_comfy", lambda: [comfy_setup.Candidate(Path(p), "") for p in self.theirs]))
        self.patch(patch.object(engine_doctor, "look_at", lambda folder: engine_doctor.Found("good", str(folder), "0.45.0") if comfy_layout(folder) else
                                engine_doctor.Found("nothing")))
        self.patch(patch.object(photocraft_files, "find", lambda *_: None))
        self.patch(patch.object(setup_run.downloads, "download_file", Mock(side_effect=AssertionError("a test never loads anything"))))
        self.patch(patch.object(setup_run.subprocess, "run", Mock(side_effect=AssertionError("a test never starts anything"))))
        self.patch(patch.object(setup_run, "_open_page", self.opened_pages.append))
        self.patch(patch.object(setup_run, "_open_folder", lambda p: self.opened_pages.append(str(p))))
        self.app = self.make_app()
        self.bad_views = []

    def patch(self, patcher):
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_app(self):
        io = SimpleNamespace(profile_dir=lambda: str(self.profile), message=lambda *_: None)
        app = app_module.App(interactive=False, io=io, runner_cls=object)
        app.catalog = [tiny(e) if e.id in PART_OF else e for e in app.catalog]
        app.server.ensure_task_worker = self.wake
        app.server.request_stop = Mock(return_value=True)
        app.server.send_worker_home = Mock(return_value=True)  # there is none, and a lock held by a test is nobody who could go
        self.addCleanup(self.close_log, app.log)
        return app

    @staticmethod
    def close_log(log):
        """Every App adds a file to the one logger; it must not outlive the folder it lies in."""
        for handler in list(log.handlers):
            log.removeHandler(handler)
            handler.close()

    def wake(self):
        self.wakes += 1

    def make(self, app=None, **k):
        """A Setup whose every view is looked at."""
        setup = Setup(app or self.app, self.profile, window=k.pop("window", self.window))
        setup.ask_folder = lambda _title, _begin: self.chosen
        setup.heard = []

        def heard(action, part):
            setup.heard.append((action, part))
            task = setup.view().key.partition(".")[0] if setup.view() else ""
            if action == "skip" and task in ("sky", "person"):  # what the lesson's own code does with it
                setup.lesson(task, "skipped")

        setup.on_action = heard

        def changed():
            view = setup.view()
            if view is not None and re.search(r"\{\w+\}", t.said(view)):
                self.bad_views.append(t.said(view))

        setup.on_change = changed
        for name, value in {"sample": True, **k}.items():
            setattr(setup.scene, name, value)
        self.addCleanup(setup.leave)
        return setup

    chosen = ""

    def tearDown(self):
        self.assertEqual(self.bad_views, [], "a blank was left empty on a screen")

    # ---- what a person sees and does

    def key(self, setup):
        """The screen, once everything that was pressed or asked has its answer."""
        self.assertTrue(setup.settle(20), (setup._asking, setup._jobs.unfinished_tasks, setup._shown))
        setup.look()
        self.assertTrue(setup.settle(20), (setup._asking, setup._jobs.unfinished_tasks, setup._shown))
        view = setup.view()
        return view.key if view else ""

    def press(self, setup, action, part=""):
        setup.act(action, part)
        return self.key(setup)

    def rows(self, setup):
        return {row[0]: row[2] for row in setup.view().rows}

    def buttons(self, view):
        return [b for b in ((view.main,) if view.main else ()) + view.more + view.links]

    def begin(self, *, lesson="done", **k):
        """A setup that has just been asked for."""
        setup = self.make(**k)
        self.assertTrue(setup.start(0))
        self.assertEqual(self.key(setup), "plan")
        self.press(setup, "start")
        if lesson:
            for task in ("sky", "person", "own"):
                setup.lesson(task, lesson)
        self.assertTrue(setup.settle(20))
        return setup

    # ---- what the worker does

    @property
    def base(self):
        return self.app.paths.base

    def queued(self):
        return [key_of(read_json(p)) for p in sorted((self.base / "tasks").glob("*.json"))]

    def result(self, key, state="done", code="", message=""):
        status = read_json(self.base / "tasks-status.json")
        said = {"state": state, "code": code, "message": message, "finished": time.time() + 0.05}
        wish = Wish.load(self.base)
        if wish and hasattr(wish, "press_for"):
            said["asked"] = wish.press_for(key)
        results = {**(status.get("results") or {}), key: said}
        write_json(self.base / "tasks-status.json", {**status, "current": None, "results": results, "updated": time.time()})

    def take(self, key):
        """The worker takes this task out of the queue."""
        for p in (self.base / "tasks").glob("*.json"):
            if key_of(read_json(p)) == key:
                drop(p)  # Setup's own thread may have it open, or have been quicker

    def fails(self, key, code, message=""):
        self.take(key)
        self.result(key, "error", code, message)
        time.sleep(0.06)

    def engine(self, step="done", where=None, **said):
        where = where or self.place
        for name in ("python_embeded/python.exe", "ComfyUI/main.py", "ComfyUI/custom_nodes/comfyui-inpaint-nodes/.roodini-commit"):
            path = where / ENGINE_FOLDER / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x")
        wish = Wish.load(self.base) or Wish()
        lock = hold(where / setup_state.ENGINE_LOCK, 1.0)  # as the worker does: Setup's thread may write there too
        comfy_setup.set_engine(where, folder=ENGINE_FOLDER, step=step, fresh=wish.fresh,
                               **{"cpu": False, "why": "", "device": DEVICE, "memory": 8188, "driver": "591.44", "tested": time.time() + 0.05, **said})
        if lock is not None:  # else the test holds it itself
            lock.close()
        self.take(ENGINE)
        self.result(ENGINE)
        time.sleep(0.06)

    def model(self, model, comfy=None, share=1.0):
        """The files of a part. When it is in the queue the worker has loaded it, else it was there before."""
        entry, loaded = catalog.by_id(self.app.catalog, model), model in self.queued()
        for f in entry.files:
            path = catalog.default_models_root(comfy or self.comfy) / (f.dest + ("" if share == 1 else ".part"))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body(f.dest, int(f.size * share)))
            if loaded and share == 1:
                uninstall_plan.note(self.base, path)
        if share == 1:
            self.take(model)
            self.result(model)

    def at_work(self, key, state="downloading", done=0, total=100, **waiting):
        lock = hold(self.base / setup_state.WORKER_LOCK)
        task = {"type": "setup_comfy"} if key == ENGINE else {"type": "download", "model_id": key}
        status = read_json(self.base / "tasks-status.json")
        write_json(self.base / "tasks-status.json", {**status, "updated": time.time(), "current": {**task, "state": state, "done": done, "total": total, "waiting": waiting or None}})
        self.addCleanup(lock.close)
        return lock

    def everything(self, *models):
        self.engine()
        for model in models or ALL:
            self.model(model)

    def stored(self):
        return Wish.load(self.base)

    def forget(self, setup):
        """As if nobody had ever asked for a setup here: for the next round of a test."""
        setup.leave()
        if self.place.exists():
            comfy_setup.set_engine(self.place, folder=ENGINE_FOLDER)
            engine_removal.take_off(self.place, engine_removal.part_files(self.app.catalog))
        for path in (self.base / setup_state.WISH_FILE, self.base / "tasks-status.json", *(self.base / "tasks").glob("*.json")):
            path.unlink(missing_ok=True)


@unittest.skipUnless(sys.platform == "win32", "Roodini puts an engine of its own in place on Windows only")
class Windows(World):
    pass


class Buttons(unittest.TestCase):
    def test_every_action_has_its_own_answer(self):
        have = {name[4:] for name in dir(Setup) if name.startswith("_do_")}
        self.assertEqual(have, set(ACTIONS))
        self.assertEqual(have & {*WINDOW_ACTIONS, *LESSON_ACTIONS}, set())
        self.assertLessEqual({*setup_run.READS, *setup_run.OF_A_PART}, set(ACTIONS))
        self.assertEqual(set(setup_run.READS) & set(setup_run.OF_A_PART), set())

    def test_the_names_the_others_rely_on(self):
        """The window before PhotoCraft, the card in it, the tools' tests and the uninstaller are built against these."""
        for found, args in ((Setup.start, "self wait"), (Setup.notice, "self"), (Setup.size, "self part"), (Setup.untested, "self"), (Setup.beginner, "self"),
                            (Setup.want, "self model_id"), (Setup.leave_out, "self model_id removal"), (Setup.settle, "self timeout"),
                            (v.screen, "key blanks drop warn note"), (engine_removal.take_off, "install_dir parts say wait going_on"),
                            (engine_removal.part_files, "entries comfy_dir")):
            self.assertEqual(" ".join(inspect.signature(found).parameters), args, found)

    def test_every_link_of_what_gets_installed_leads_somewhere(self):
        entries = {e.id: e for e in catalog.load_merged(base=Path("does/not/exist"))}
        for key, *_rest in (*w.WHAT_ROWS, *w.WHAT_NEEDED.values()):
            pages = [(entries[m].page, entries[m].license_url) for m in v.PARTS[key]] if key in v.PARTS else [setup_run.LINKS[key]]
            for page in (p for pair in pages for p in pair):
                self.assertTrue(page.startswith("https://"), (key, page))


class TheQuestion(Windows):
    def test_nothing_happens_before_the_press(self):
        """Every page is opened, and still not one byte is wanted."""
        setup = self.make()
        self.assertTrue(setup.due())
        setup.start(0)
        self.assertEqual(self.key(setup), "plan")
        self.theirs = [self.root / "AI" / ENGINE_FOLDER]
        for action, page in (("what", "what"), ("back", "plan"), ("ways", "ways"), ("back", "plan"), ("place", "place"), ("back", "plan")):
            self.assertEqual(self.press(setup, action), page)
        self.assertEqual((self.queued(), self.wakes, self.stored(), self.app.settings.comfy_dir), ([], 0, None, self.make_app().settings.comfy_dir))
        self.assertFalse(self.place.exists())

    def test_what_it_proposes(self):
        setup = self.make()
        setup.start(0)
        self.key(setup)
        view = setup.view()
        self.assertIn(w.KIND["all"], view.lines)
        self.assertTrue(any(line.startswith("1.9 GB to download") or " to download, about " in line for line in view.lines))
        self.assertFalse(any("PhotoCraft, the free" in line for line in view.lines), "it is open right now")

    def test_two_more_publishers_are_named_where_they_are_needed(self):
        """The unpacker of Windows 10, and Microsoft's runtime, for which Windows asks: said before the press, not afterwards."""
        for unpacks, runtime, more in ((True, True, []), (None, None, []), (False, True, ["unpacker"]), (False, False, ["unpacker", "runtime"])):
            self.facts = replace(self.facts, unpacks=unpacks, runtime=runtime)
            setup = self.make()
            setup.start(0)
            self.key(setup)
            self.press(setup, "what")
            rows = {row[0]: row for row in setup.view().table}
            self.assertEqual([key for key in rows if key in w.WHAT_NEEDED], more)
            self.assertEqual([rows[key][2] for key in more], ["586 KB", "18 MB"][:len(more)])
            setup.leave()

    def test_the_sum_is_the_one_that_taking_it_off_gives_back(self):
        """Somebody added the rows up to 13.7 GB, was told 15.6 GB on another card, and asked which is true. Both are: said in one sentence."""
        def said(setup, page):
            self.press(setup, page)
            return " ".join((*setup.view().lines, *setup.view().below))

        def on_drive(words):
            return re.search(r"then takes ([\d.,]+ [GM]B)", words)[1]

        setup = self.make()
        setup.start(0)
        self.key(setup)
        before = said(setup, "what")
        rows = sum(float(size.split()[0]) * {"GB": 1, "MB": 1 / 1024, "KB": 0}[size.split()[1]] for _key, _name, size, *_rest in setup.view().table if size)
        load = re.search(r"Together ([\d.]+) GB to download", before)
        self.assertAlmostEqual(float(load[1]), rows, delta=0.2)
        self.assertIn(str(self.app.paths.base.parent.name), before, "and where the settings are")
        setup.leave()
        setup = self.begin()
        self.engine()
        for model in ALL:
            self.model(model)
        self.key(setup)
        after = said(setup, "what")
        self.assertEqual(on_drive(after), on_drive(before))
        self.press(setup, "back")
        self.press(setup, "service")
        service = " ".join(setup.view().lines)
        self.assertIn("Uninstall Roodini for PhotoCraft", service)
        self.assertIn(f"your settings in {setup_run.short_path(self.base.parent)}", service, "what stays, and where")
        self.assertIn(f"frees {on_drive(before)}", setup.view().tips["off"], "somebody did not dare press Take the AI off: how much, and does it ask?")
        self.assertIn("asks once more", setup.view().tips["off"])
        self.assertIn(on_drive(before), said(setup, "off"))

    def test_what_is_said_of_the_first_part(self):
        """"Remove uses it from now on": two people took out something large at once, and got fog."""
        setup = self.begin()
        self.assertEqual(setup.small_is_here(), "Small things: ready. People and large things: in a while.")
        with patch.object(setup, "until", return_value="about 3 minutes"):
            self.assertEqual(setup.small_is_here(), "Small things: ready. People and large things: in about 3 minutes.")
        setup.wish.got["rorem-sdxl"] = 1.0
        self.assertEqual(setup.small_is_here(), w.ONCE["small"])

    def test_set_it_up_queues_everything_in_order(self):
        setup = self.begin(lesson="")
        self.assertEqual(self.queued(), [ENGINE, *ALL])
        self.assertGreater(self.wakes, 0)
        wish = self.stored()
        self.assertEqual((wish.way, wish.engine_dir, wish.build, wish.models), ("here", str(self.place), "nvidia", list(ALL)))
        self.assertEqual(self.app.settings.comfy_dir, str(self.comfy), "named at once, so that the parts can be queued with it")
        self.assertEqual(self.key(setup), "sky.paint")
        self.assertEqual(json.loads(next((self.base / "tasks").glob("*-engine.json")).read_text()).keys() & {"url", "size", "sha256"}, set())

    def test_roodini_starts_the_engine_whatever_was_chosen_before(self):
        """Somebody who had switched that off read "The AI engine on this computer is not running" at the first removal."""
        self.app.settings.autostart = False
        self.app._save_settings()
        self.begin(lesson="")
        self.assertTrue(self.app.settings.autostart)
        self.assertTrue(read_json(self.app.paths.config)["autostart"], "stored, for the window that comes next")

    def test_closed_without_an_answer_it_does_not_come_again(self):
        setup = self.make()
        setup.start(0)
        self.assertEqual(self.key(setup), "plan")
        self.assertEqual(self.press(setup, "close"), "")
        self.assertFalse(setup.due())
        self.assertEqual((self.stored().made, self.stored().hidden, self.queued()), (0, True, []))
        setup.open()
        self.assertEqual(self.key(setup), "plan")

    def test_it_says_that_it_looks_only_when_she_waits_for_it(self):
        self.patch(patch.object(Setup, "_aside", lambda *_a, **_k: None))  # the answer takes its time
        setup = self.make()
        self.assertEqual(self.key(setup), "")
        setup.opened = True
        self.assertEqual(self.key(setup), "look")

    def test_another_drive(self):
        other = Drive("D:\\", 900 * GB)
        self.facts = replace(self.facts, drives=(*self.facts.drives, other))
        setup = self.make()
        setup.start(0)
        self.key(setup)
        self.assertEqual(self.press(setup, "place"), "place")
        self.assertEqual([(c[1], c[3], c[4]) for c in setup.view().choices], [(f"Drive {self.place.anchor[0]}", True, f"Use drive {self.place.anchor[0]}"), ("Drive D", False, "Use drive D")])
        self.assertEqual(self.press(setup, "use", r"D:\Roodini\ComfyUI"), "plan")
        self.assertIn("It goes on drive D, which has 900 GB free.", setup.view().lines)

    def test_a_folder_of_her_own(self):
        setup = self.make()
        setup.start(0)
        self.key(setup)
        with patch.object(computer, "check_place", return_value=("cloud", {"path": "X", "name": "OneDrive"})):
            self.chosen = "X"
            self.press(setup, "place")
            self.assertEqual(self.press(setup, "folder"), "place")
        self.assertIn("This folder is copied to the internet by OneDrive.", " ".join(setup.view().lines))
        where = str(self.root / "elsewhere" / "Roodini" / "ComfyUI")
        with patch.object(computer, "check_place", return_value=("", {"path": where})):
            self.assertEqual(self.press(setup, "folder"), "plan")
        self.press(setup, "start")
        self.assertEqual(self.stored().engine_dir, where)

    def test_a_folder_without_room_says_how_much_it_takes(self):
        setup = self.make()
        setup.start(0)
        self.key(setup)
        self.press(setup, "place")
        self.chosen, self.free = "Q:\\", 3 * GB
        with patch.object(computer, "check_place", return_value=("", {"path": "Q:\\Roodini\\ComfyUI"})):
            self.assertEqual(self.press(setup, "folder"), "place")
        self.assertRegex(" ".join(setup.view().lines), r"This drive has 3.0 GB free, and the AI needs \d+(\.\d)? GB")

    def test_the_folder_window_closed_without_a_choice_changes_nothing(self):
        setup = self.make()
        setup.start(0)
        self.key(setup)
        self.press(setup, "place")
        self.assertEqual(self.press(setup, "folder"), "place")
        self.assertEqual(setup._question.place, "")

    def test_a_double_click_keeps_the_drive_she_chose(self):
        """The second click comes before the question has gone from the screen. It must not answer a new one with what is usual."""
        self.facts = replace(self.facts, drives=(*self.facts.drives, Drive("D:\\", 900 * GB)))
        setup = self.make()
        setup.start(0)
        self.key(setup)
        self.press(setup, "place")
        self.press(setup, "use", r"D:\Roodini\ComfyUI")
        setup.act("start")
        setup.act("start")
        self.key(setup)
        self.assertEqual(self.stored().engine_dir, r"D:\Roodini\ComfyUI")

    def test_the_drive_she_chose_has_filled_up_since(self):
        """Its own page says so. "No drive has that much" would be wrong: another one has."""
        self.facts = replace(self.facts, drives=(*self.facts.drives, Drive("D:\\", 900 * GB)))
        setup = self.make()
        setup.start(0)
        self.key(setup)
        self.press(setup, "place")
        self.press(setup, "use", r"D:\Roodini\ComfyUI")
        self.facts = replace(self.facts, drives=(self.facts.drives[0], Drive("D:\\", 1 * GB)))
        setup._asked.clear()  # five seconds later
        self.key(setup)
        self.assertEqual(self.key(setup), "place")
        self.assertRegex(" ".join(setup.view().lines), r"Drive D has only 1.0 GB free now, and the AI needs [\d.]+ GB")
        self.assertEqual(self.press(setup, "back"), "plan")

    def test_how_long_a_part_takes_that_nobody_has_asked_for(self):
        setup = self.begin()
        self.everything(SMALL, SELECT, CHANGE)
        self.press(setup, "without", "people")
        self.assertEqual(setup.until("people"), "a while", "nothing was loaded in this session, so nobody knows how fast the line is")
        setup._seen.rate = 1e6
        self.assertRegex(setup.until("people"), "about .* minutes?|about a minute")

    def test_a_card_that_wakes_up_slowly(self):
        """The first look has three seconds. What the card says a little later still decides about the engine and the driver's line."""
        self.facts = replace(self.facts, card="NVIDIA GeForce GTX 1060", vram=6.0, capability=None, driver=None)
        setup = self.make()
        setup.start(0)
        self.key(setup)
        self.assertNotIn(w.LINE["driver"], setup.view().lines)
        self.card = computer.Card("nvidia", "NVIDIA GeForce GTX 1060", 6.0, 6.1, (400, 10))
        setup._asked.clear()
        self.key(setup)
        self.key(setup)
        self.assertIn(w.LINE["driver"], setup.view().lines)
        self.press(setup, "start")
        self.assertEqual(self.stored().build, "cu126")

    def test_drives_that_have_not_answered_yet_are_not_full(self):
        self.facts, there = replace(self.facts, drives=()), self.facts
        setup = self.make()
        setup.start(0)
        setup.open()
        self.assertEqual(self.key(setup), "look")
        self.facts = there
        setup._asked.clear()
        self.key(setup)
        self.assertEqual(self.key(setup), "plan")

    def test_windows_would_block_it(self):
        self.facts = replace(self.facts, sac=1)
        setup = self.make()
        setup.start(0)
        self.assertEqual(self.key(setup), "sac_first")
        self.assertEqual(self.press(setup, "start"), "plan", "first she sees how much it is")
        self.assertEqual(self.queued(), [])
        self.press(setup, "start")
        self.assertEqual(self.queued()[0], ENGINE)

    def test_no_room_goes_on_by_itself(self):
        full = replace(self.facts, drives=(replace(self.facts.drives[0], free=2 * GB),))
        self.facts, roomy = full, self.facts
        setup = self.make()
        setup.start(0)
        self.assertEqual(self.key(setup), "no_room")
        self.facts = roomy
        setup._asked.clear()  # five seconds later
        self.key(setup)
        self.assertEqual(self.key(setup), "plan")

    def test_an_engine_that_lies_there_is_not_loaded_again(self):
        self.engine()
        setup = self.make()
        setup.start(0)
        self.assertEqual(self.key(setup), "plan")
        self.press(setup, "start")
        self.assertEqual(self.queued(), list(ALL))

    def test_an_engine_an_older_version_left_half_unpacked(self):
        self.engine()
        (self.place / "roodini-engine.json").unlink()
        (self.place / ".openfill-unpacking").write_text("")
        self.model(SMALL)
        setup = self.make()
        self.assertTrue(setup.due())
        setup.start(0)
        self.key(setup)
        self.press(setup, "start")
        self.assertEqual(self.queued(), [ENGINE, PEOPLE, SELECT, CHANGE], "the model in it stays")


class OtherWays(Windows):
    def ways(self):
        setup = self.make()
        setup.start(0)
        self.key(setup)
        self.press(setup, "ways")
        self.key(setup)
        return setup

    def test_another_computer_and_a_paid_service_open_their_cards(self):
        for way in ("computer", "paid"):
            with self.subTest(way):
                setup = self.ways()
                self.assertEqual([c[0] for c in setup.view().choices], ["here", "theirs", "computer", "paid", "none"])
                self.press(setup, "use", way)
                self.assertEqual((setup.heard, self.stored().way, self.queued()), ([(way, "")], way, []))
                self.assertFalse(setup.due())
                setup.leave()
                (self.base / setup_state.WISH_FILE).unlink()

    def test_no_ai_for_now(self):
        setup = self.ways()
        self.press(setup, "use", "none")
        self.assertEqual((self.key(setup), self.stored().way), ("sky.paint", "none"))
        setup.lesson("sky", "done")
        self.assertEqual(self.key(setup), "own")
        setup.open()
        self.assertEqual(self.key(setup), "ways", "and from there back")
        self.assertEqual(self.press(setup, "use", "here"), "plan")
        self.press(setup, "start")
        self.assertEqual((self.stored().way, self.queued()[0], self.stored().lesson), ("here", ENGINE, {"sky": "done"}))

    def own_engine(self):
        """A ComfyUI of her own with a model in it, found on this computer."""
        where = self.root / "AI"
        self.engine(where=where)
        (where / "roodini-engine.json").unlink()
        self.theirs = [where / ENGINE_FOLDER]
        return where / ENGINE_FOLDER

    def test_her_own_comfyui_gets_only_what_it_lacks(self):
        hers = self.own_engine()
        self.model(PEOPLE, comfy=hers)
        setup = self.ways()
        self.assertIn(str(hers), next(c for c in setup.view().choices if c[0] == "theirs")[2])
        self.assertEqual(self.press(setup, "use", "theirs"), "theirs")
        self.assertRegex(" ".join(setup.view().lines), r"It is version 0.45.0, on your GeForce RTX 4060. It still needs \d+ MB")
        self.assertEqual(self.press(setup, "use"), "plan")
        self.app.queue_node_install = Mock()
        self.press(setup, "start")
        wish = self.stored()
        self.assertEqual((wish.way, wish.engine_dir, self.app.settings.comfy_dir), ("theirs", "", str(hers)))
        self.assertEqual(self.queued(), [SMALL, SELECT, CHANGE])
        self.app.queue_node_install.assert_called_once_with(SMALL, opencv=False)
        setup.open("service")
        self.assertNotIn("repair", [b[0] for b in self.buttons(setup.view())])

    def test_a_part_of_hers_is_not_offered_to_be_taken_off(self):
        hers = self.own_engine()
        self.model(PEOPLE, comfy=hers)
        setup = self.ways()
        self.press(setup, "use", "theirs")
        self.press(setup, "use")
        self.app.queue_node_install = Mock()
        self.press(setup, "start")
        self.model(SMALL, comfy=hers)
        for model in (SMALL, PEOPLE):
            setup.worked(model, 1.0)
        setup.open()
        self.key(setup)
        self.assertEqual({row[0]: row[3] and row[3][0] for row in setup.view().rows}, {"engine": None, "small": "remove", "people": None, "select": "first", "change": "first"})
        self.press(setup, "remove", "people")
        self.assertNotIn(PEOPLE, self.stored().left_out)
        self.assertFalse(any(read_json(p).get("type") == "remove" for p in (self.base / "tasks").glob("*.json")))

    def test_another_try_does_not_make_it_roodinis(self):
        """One press on "Take it off" deletes, and nobody is asked. In 0.54.1 it was offered at her own model once its try-out had failed."""
        hers = self.own_engine()
        self.model(PEOPLE, comfy=hers)
        setup = self.ways()
        self.press(setup, "use", "theirs")
        self.press(setup, "use")
        self.app.queue_node_install = Mock()
        self.press(setup, "start")
        for model in (SMALL, SELECT, CHANGE):
            self.model(model, comfy=hers)
            setup.worked(model, 1.0)
        setup.open()
        self.key(setup)
        setup.tried(PEOPLE, {"ok": False, "seconds": 0.0, "why": ""})
        self.key(setup)
        self.press(setup, "retest", "people")
        setup.worked(PEOPLE, 1.0)
        self.key(setup)
        self.assertEqual({row[0]: row[3] and row[3][0] for row in setup.view().rows},
                         {"engine": None, "small": "remove", "people": None, "select": "remove", "change": "remove"})
        self.press(setup, "remove", "people")
        self.assertFalse(any(read_json(p).get("type") == "remove" for p in (self.base / "tasks").glob("*.json")))

    def test_the_add_ons_come_when_photocraft_is_there(self):
        """The first window holds everything back until PhotoCraft has come. Her ComfyUI still gets its add-ons then."""
        hers = self.own_engine()
        self.app.settings.comfy_dir = str(hers)
        self.app.queue_node_install = Mock()
        setup = self.make(hold=True)
        setup.start(0)
        self.key(setup)
        self.press(setup, "start")
        self.app.queue_node_install.assert_not_called()
        setup.scene.hold = False
        self.key(setup)
        self.key(setup)
        self.app.queue_node_install.assert_called_once_with(SMALL, opencv=False)

    def test_choosing_it_by_hand(self):
        setup = self.ways()
        self.chosen = str(self.own_engine())
        self.theirs = []
        self.assertEqual(self.press(setup, "use", "theirs"), "theirs", "nothing was found, so the folder window comes first")
        self.assertIn(self.chosen, " ".join(setup.view().lines))
        self.chosen = str(self.root / "person")
        self.assertEqual(self.press(setup, "folder"), "theirs")
        self.assertIn(w.THEIRS["nothing"], setup.view().lines)
        self.assertNotIn("use", [b[0] for b in self.buttons(setup.view())])

    def test_a_folder_without_one_was_not_found(self):
        setup = self.ways()
        self.chosen = str(self.root / "person")
        self.press(setup, "use", "theirs")
        self.assertEqual(self.press(setup, "back"), "ways")
        self.assertEqual(next(c for c in setup.view().choices if c[0] == "theirs")[2], w.THEIRS_UNFOUND)
        self.theirs = [self.own_engine()]
        setup._asked.clear()
        self.key(setup)
        self.key(setup)
        self.assertIn(str(self.theirs[0]), next(c for c in setup.view().choices if c[0] == "theirs")[2], "and one that turns up later is")

    def test_one_that_is_too_old_for_select_does_not_load_it(self):
        hers = self.own_engine()
        self.patch(patch.object(engine_doctor, "look_at", lambda folder: engine_doctor.Found("old", str(folder), "0.40.0")))
        setup = self.ways()
        self.press(setup, "use", "theirs")
        self.assertIn(w.THEIRS["old"].format(version="0.40.0"), setup.view().lines)
        self.assertEqual(self.press(setup, "use"), "plan")
        self.assertIn(w.THEIRS_TOO_OLD, setup.view().lines)
        self.app.queue_node_install = Mock()
        self.press(setup, "start")
        self.assertEqual((self.stored().models, self.app.settings.comfy_dir), ([SMALL, PEOPLE, CHANGE], str(hers)))
        setup.open()
        self.key(setup)
        self.assertEqual(next(row[2:4] for row in setup.view().rows if row[0] == "select"), (w.STATE["old"], None), "nor is it offered")

    def test_an_artist_with_an_older_one_is_not_offered_select_either(self):
        hers = self.own_engine()
        self.model(SMALL, comfy=hers)
        self.app.settings.comfy_dir = str(hers)
        self.patch(patch.object(engine_doctor, "look_at", lambda folder: engine_doctor.Found("old", str(folder), "0.40.0")))
        setup = self.make()
        setup.start(0)
        setup.open()
        self.key(setup)
        self.assertEqual(self.key(setup), "adopt")
        rows = {row[0]: (row[2], row[3]) for row in setup.view().rows}
        self.assertEqual((rows["select"], rows["people"][1][0]), ((w.STATE["old"], None), "get"))
        self.app.queue_node_install = Mock()
        self.press(setup, "get", "people")
        self.assertEqual((self.stored().not_planned, self.stored().models), ({"select": "old"}, [SMALL, PEOPLE]))

    def test_who_came_before_the_setup_is_offered_to_take_off_only_what_roodini_has_loaded(self):
        """One press deletes, and nobody is asked."""
        hers = self.own_engine()
        self.app.settings.comfy_dir = str(hers)
        self.model(SMALL, comfy=hers)
        self.model(PEOPLE, comfy=hers)
        for f in catalog.by_id(self.app.catalog, SMALL).files:
            uninstall_plan.note(self.base, catalog.default_models_root(hers) / f.dest)
        setup = self.make()
        setup.start(0)
        setup.open()
        self.key(setup)
        self.assertEqual(self.key(setup), "adopt")
        rows = {row[0]: row[3] and row[3][0] for row in setup.view().rows}
        self.assertEqual((rows["small"], rows["people"]), ("remove", None))
        self.press(setup, "remove", "people")
        self.assertEqual(self.queued(), [])

    def test_her_comfyui_is_not_there_any_more(self):
        """Nothing is loaded into the folder it was in, and the card asks again."""
        hers = self.own_engine()
        self.app.settings.comfy_dir = str(hers)
        self.app.queue_node_install = Mock()
        setup = self.make()
        setup.start(0)
        self.key(setup)
        self.press(setup, "start")
        self.assertEqual(self.stored().way, "theirs")
        shutil.rmtree(hers)
        for p in (self.base / "tasks").glob("*.json"):
            p.unlink()
        self.key(setup)
        self.key(setup)
        self.assertEqual((self.queued(), setup.bar_line()), ([], ""), "nothing is being set up any more, so nothing says so")
        setup.open()
        self.key(setup)
        self.assertEqual(self.key(setup), "plan")

    def test_another_one_named_in_settings(self):
        """The tools work with that one from then on, so the card speaks of it, and nothing more is loaded for Roodini's own."""
        setup = self.begin()
        self.engine()
        self.key(setup)
        hers = self.own_engine()
        self.model(CHANGE, comfy=hers)
        self.app.use_comfy_dir(str(hers))
        self.key(setup)
        self.assertEqual((self.stored().way, self.stored().models, self.queued(), setup.due()), ("theirs", [CHANGE], [], False))
        setup.open()
        self.key(setup)
        self.assertEqual({row[0]: (row[2], row[3]) for row in setup.view().rows}["change"][1], None, "it is hers")
        self.assertEqual(self.rows(setup)["people"], "not installed")

    def test_the_address_is_asked_for_when_the_first_removal_is_over(self):
        """Chosen before PhotoCraft was there. The words of that question promise it."""
        first = self.make(window=True)
        first.start(0)
        self.key(first)
        self.press(first, "ways")
        self.press(first, "use", "computer")
        self.assertIn(w.WAY_THEN["computer"], " ".join(first.view().lines))
        self.press(first, "start")
        first.leave()
        setup = self.make()
        setup.start(0)
        self.assertEqual((self.key(setup), setup.next_card()), ("sky.paint", ""))
        setup.lesson("sky", "done")
        self.key(setup)
        self.assertEqual((setup.next_card(), setup.next_card()), ("computer", ""))
        setup.leave()
        later = self.make()
        later.start(0)
        self.key(later)
        self.assertEqual(later.next_card(), "", "once is enough")

    def test_back_from_another_computer_to_the_engine_in_the_folder_she_chose(self):
        """It lies there, whole. Nobody loads it a second time only because the question proposes the usual place."""
        away = self.root / "D" / "Roodini" / "ComfyUI"
        away.mkdir(parents=True)
        self.patch(patch.object(computer, "check_place", lambda folder, _n: ("", {"path": folder})))
        setup = self.make()
        setup.start(0)
        self.key(setup)
        self.press(setup, "place")
        self.chosen = str(away)
        self.press(setup, "folder")
        self.press(setup, "start")
        self.assertEqual(self.stored().engine_dir, str(away))
        self.engine(where=away)
        for model in ALL:
            self.model(model, comfy=away / ENGINE_FOLDER)
        self.key(setup)
        for back_when in ("whole", "half loaded"):
            with self.subTest(back_when):
                setup.open("ways")
                self.key(setup)
                self.press(setup, "use", "computer")
                self.assertEqual(self.stored().way, "computer")
                if back_when == "half loaded":
                    shutil.rmtree(away / ENGINE_FOLDER)
                    (away / ".download").mkdir()
                    (away / ".download" / "engine.7z.part").write_bytes(b"x" * 100)
                setup.open("ways")
                self.key(setup)
                self.assertEqual(self.press(setup, "use", "here"), "plan")
                self.assertEqual(any("to download" in line for line in setup.view().lines), back_when == "half loaded", setup.view().lines)
                self.press(setup, "start")
                self.assertEqual(self.stored().engine_dir, str(away))

    def test_who_works_with_her_own_already_is_asked_about_that_one(self):
        hers = self.own_engine()
        self.app.settings.comfy_dir = str(hers)
        setup = self.make()
        setup.start(0)
        self.assertEqual(self.key(setup), "plan")
        self.app.queue_node_install = Mock()
        self.press(setup, "start")
        self.assertEqual((self.stored().way, self.queued()), ("theirs", list(ALL)))


class AnEvening(Windows):
    def test_from_the_press_to_ready(self):
        setup = self.begin(lesson="")
        self.assertEqual(self.key(setup), "sky.paint")
        setup.lesson("sky", "going")
        setup.scene.step = "sky.press"
        self.assertEqual(self.key(setup), "sky.press")
        lock = self.at_work(ENGINE, done=1_000_000_000, total=2_071_479_423)
        self.assertRegex(setup.view().foot[0], "The AI: first part in a while")
        self.assertEqual(self.key(setup), "sky.press")
        self.assertRegex(setup.bar_line(), r"setting up · \d+%")
        lock.close()
        setup.lesson("sky", "done")
        setup.scene.step = ""
        self.assertEqual(self.key(setup), "waiting")
        self.engine()
        self.model(SMALL)
        self.key(setup)
        self.assertEqual(setup.untested(), [SMALL])
        setup.tried(SMALL, {"ok": True, "seconds": 0.6, "why": ""})
        self.assertEqual(self.key(setup), "person.paint")
        self.assertEqual(setup.notice(), "", "the card is open and says it itself")
        setup.lesson("person", "done")
        setup.lesson("own", "done")
        self.assertEqual(self.key(setup), "")
        for model in (PEOPLE, SELECT, CHANGE):
            self.model(model)
            setup.worked(model, 9.0)
            self.key(setup)
        self.assertEqual([setup.notice() for _ in range(5)], [w.ONCE["people"], w.ONCE["select"], w.ONCE["change"], w.ONCE["all"], ""])
        self.assertEqual((setup.bar_line(), setup.missing(), setup.beginner()), ("", False, False))
        self.assertGreater(self.stored().finished, 0)
        setup.open()
        self.assertEqual(self.key(setup), "ready")
        self.assertIn("the AI runs on your GeForce RTX 4060, and every part worked", " ".join(setup.view().lines))
        self.assertEqual(self.press(setup, "close"), "")

    def test_what_arrives_while_she_is_away_waits_for_her(self):
        setup = self.begin()
        self.everything()
        setup.leave()
        later = self.make()
        later.start(0)
        self.assertEqual(self.key(later), "")
        self.assertFalse(later.due())
        self.assertEqual(later.untested(), list(ALL))

    def test_welcome_back(self):
        setup = self.begin()
        self.engine()
        self.key(setup)
        setup.leave()
        status = read_json(self.base / "tasks-status.json")
        write_json(self.base / "tasks-status.json", {**status, "updated": time.time() - 3600})
        later = self.make()
        self.assertFalse(later.due() and later.wish.hidden)
        later.start(0)
        self.key(later)
        self.assertRegex(later.notice(), r"Welcome back. The setup goes on where it stopped, at \d+%.")
        self.key(later)
        self.assertEqual(self.queued(), list(ALL))

    def another_evening(self):
        setup = self.begin(lesson="skipped")
        setup.lesson("own", "")
        self.key(setup)
        setup.leave()
        status = read_json(self.base / "tasks-status.json")
        write_json(self.base / "tasks-status.json", {**status, "updated": time.time() - 3600})
        later = self.make()
        later.start(0)
        self.assertEqual(self.key(later), "waiting", "nobody has told it yet which picture is open")
        return later

    def test_welcome_back_beside_a_photo_of_her_own(self):
        """The first look comes before the toolbars have said that one is open: no card comes, and so the words must."""
        later = self.another_evening()
        later.scene.own_photo = True
        self.assertEqual(self.key(later), "")
        self.assertRegex(later.notice(), r"Welcome back. The setup goes on where it stopped, at \d+%.")
        self.key(later)
        self.assertEqual(later.notice(), "")

    def test_the_card_has_said_it(self):
        later = self.another_evening()
        later._came_back -= 11  # it has stood there for some seconds
        self.assertEqual(self.key(later), "waiting")
        later.scene.own_photo = True
        self.assertEqual((self.key(later), later.notice()), ("", ""))

    def told_of(self, **elsewhere):
        """The notices of an evening on which everything comes. Only Edit works on this computer, or what ``elsewhere`` leaves."""
        studio = "http://studio:8188"
        write_json(self.profile / "engine-routing.json", {"enabled": True, "routes": {"generate": studio, "select": studio, "remove": studio, "edit": "shared", **elsewhere}})
        setup = self.begin(lesson="skipped", own_photo=True)
        setup.lesson("person", "done")
        self.engine()
        out = []
        for model in (SMALL, PEOPLE, SELECT, CHANGE):
            self.model(model)
            self.key(setup)
            setup.tried(model, {"ok": True, "seconds": 0.6, "why": ""})
            self.key(setup)
            while words := setup.notice():
                out.append(words)
        return out

    def test_only_of_the_tools_that_work_here(self):
        self.assertEqual(self.told_of(), [w.ONCE["change"], w.ONCE["all"]])

    def test_of_every_tool_where_all_work_here(self):
        self.assertEqual(self.told_of(remove="shared", select="shared", generate="shared"), [w.ONCE[k] for k in ("small", "people", "select", "change", "all")])

    def test_pause_and_go_on(self):
        setup = self.begin()
        setup.open()
        self.assertEqual(self.key(setup), "run")
        self.assertEqual(self.press(setup, "pause"), "paused")
        self.assertTrue(self.stored().paused)
        self.assertFalse(setup.missing())
        self.assertRegex(setup.bar_line(), "paused")
        for p in (self.base / "tasks").glob("*.json"):
            p.unlink()
        self.key(setup)
        self.key(setup)
        self.assertEqual(self.queued(), [], "nothing is queued during a pause")
        self.assertEqual(self.press(setup, "go_on"), "run")
        self.key(setup)
        self.assertEqual(self.queued(), [ENGINE, *ALL])

    def test_a_pause_that_is_closed_stays_closed(self):
        setup = self.begin(lesson="")
        setup.lesson("sky", "done")
        setup.open()
        self.key(setup)
        self.assertEqual(self.press(setup, "pause"), "paused")
        self.assertEqual(self.press(setup, "close"), "")
        self.assertEqual(setup.notice(), w.ONCE["rests"])

    def test_a_part_first_off_and_again(self):
        setup = self.begin()
        self.engine()
        setup.open()
        self.key(setup)
        self.assertEqual(self.rows(setup)["select"].split(",")[0], "later")
        self.press(setup, "first", "select")
        self.assertEqual(self.stored().first, SELECT)
        self.assertEqual(self.rows(setup)["select"].split(",")[0], "next")
        self.model(SMALL)
        setup.worked(SMALL, 1.0)
        self.assertEqual(self.key(setup), "run")
        self.assertEqual(self.rows(setup)["small"], "ready")
        self.press(setup, "remove", "small")
        self.assertIn(SMALL, self.stored().left_out)
        task = next(read_json(p) for p in (self.base / "tasks").glob("*.json") if read_json(p).get("type") == "remove")
        self.assertEqual((task["model_id"], task["files"]), (SMALL, [f.dest for f in catalog.by_id(self.app.catalog, SMALL).files]))
        self.app.server.request_stop.assert_called()  # the engine holds the file
        self.assertEqual(self.rows(setup)["small"], "not installed")
        self.press(setup, "get", "small")
        self.assertNotIn(SMALL, self.stored().left_out)

    def test_taken_off_and_wanted_again_at_once(self):
        """The worker has not come to it yet. Its file stays, instead of going after she has asked for it."""
        setup = self.begin()
        self.everything()
        setup.open()
        self.key(setup)
        self.press(setup, "remove", "people")
        self.press(setup, "get", "people")
        self.assertEqual([p.name for p in (self.base / "tasks").glob("*") if read_json(p).get("type") == "remove"], [])
        self.key(setup)
        self.assertNotEqual(self.rows(setup)["people"], "not installed")

    def test_a_part_taken_off_and_then_all_of_it(self):
        """What the worker has not come to must not go later either, when a new setup has brought it again."""
        setup = self.begin()
        self.everything()
        setup.open()
        self.key(setup)
        self.press(setup, "remove", "people")
        self.press(setup, "off_yes")
        self.key(setup)
        self.assertEqual(self.queued(), [])

    def test_a_part_she_deleted_does_not_come_back(self):
        setup = self.begin()
        self.everything()
        self.key(setup)
        (catalog.default_models_root(self.comfy) / catalog.by_id(self.app.catalog, CHANGE).files[0].dest).unlink()
        for _ in range(3):
            self.key(setup)
        self.assertEqual(self.queued(), [])
        setup.open()
        self.key(setup)
        self.assertEqual(self.rows(setup)["change"], "not installed")

    def test_somebody_deleted_the_engine(self):
        setup = self.begin()
        self.everything()
        self.key(setup)
        engine_removal.take_off(self.place, set())
        self.assertEqual(self.key(setup), "", "nothing opens by itself")
        setup.open()
        self.key(setup)
        self.assertEqual(self.key(setup), "plan")

    def test_a_job_of_hers_is_not_cut_off_by_the_new_engine(self):
        setup = self.begin()
        setup.wish.previous = str(self.root / "old" / ENGINE_FOLDER)
        setup.scene.busy = True
        self.engine()
        self.key(setup)
        self.app.server.request_stop.assert_not_called()
        setup.scene.busy = False
        self.key(setup)
        self.app.server.request_stop.assert_called_once()

    def test_a_better_engine_takes_over_only_when_it_runs(self):
        old = self.root / "old"
        self.engine(where=old)
        self.app.settings.comfy_dir = str(old / ENGINE_FOLDER)
        setup = self.make()
        setup.start(0)
        setup.open()
        self.key(setup)
        setup._question = setup_run._Question()  # "This computer does it all" on the page of other ways
        self.press(setup, "start")
        self.assertEqual((self.app.settings.comfy_dir, self.stored().previous), (str(old / ENGINE_FOLDER),) * 2)
        self.engine()
        self.key(setup)
        self.assertEqual((self.app.settings.comfy_dir, self.stored().previous), (str(self.comfy), ""))
        self.app.server.request_stop.assert_called_once()

    def test_until(self):
        setup = self.begin()
        self.assertEqual(setup.until("small"), "a while")
        setup._speed.rate = 5.6e6
        self.key(setup)
        self.assertRegex(setup.until("small"), "^about .* minutes$")
        self.assertRegex(setup.size("people"), r"^\d+ MB$")  # a millionth, and then rounded up

    def test_a_look_is_quick(self):
        setup = self.begin()
        self.engine()
        setup.open()
        self.key(setup)
        took = []
        for _ in range(30):
            before = time.perf_counter()
            setup.look()
            took.append(time.perf_counter() - before)
        self.assertLess(sorted(took)[3], 0.02)  # the quicker ones: a busy computer holds the others up


class WhatGoesWrong(Windows):
    """Each reason has its screen, each button of it does something, and it is over when it is over."""

    def broken(self, code, key=ENGINE, message="", **k):
        setup = self.begin(**k)
        self.fails(key, code, message)
        return setup

    def test_every_reason_of_the_engine(self):
        for code, screen in v.HARD.items():
            if code in ("notfound", "exists", "hash", "driver", "nocard", "oldcard"):
                continue
            with self.subTest(code):
                setup = self.broken(code, message="torch_python.dll")
                self.assertEqual((self.key(setup), setup.bar_line()), (screen, "needs you"))
                main = setup.view().main[0]
                self.assertIn(main, ("again", "redo", "ways", "runtime"))
                if main in ("again", "redo"):
                    before = self.stored().fresh
                    self.assertNotEqual(self.press(setup, main, setup.view().part), screen)
                    self.key(setup)
                    self.assertEqual((self.queued()[0], self.stored().fresh != before), (ENGINE, main == "redo"))
                self.forget(setup)

    def test_the_card_that_does_not_work(self):
        """It runs, but without its card: small things work at once, and the reason is a trouble with two ways on."""
        for why, screen in (("driver", "driver"), ("nocard", "nocard"), ("oldcard", "oldcard")):
            with self.subTest(why):
                setup = self.begin()
                self.engine(cpu=True, why=why, device="cpu", driver="566.14")
                self.driver = (566, 14)
                self.model(SMALL)
                self.assertEqual(self.key(setup), screen)
                self.assertEqual(setup.view().part, ENGINE)
                if why == "driver":
                    self.assertIn("Yours is 566.14, the AI needs 580.88 or newer.", " ".join(setup.view().lines))
                if why == "oldcard":
                    self.assertEqual(setup.view().main, ("other_build", "Get the other one, 1.8 GB"))
                    self.press(setup, "other_build")
                    self.assertEqual((self.stored().build, bool(self.stored().fresh)), ("cu126", True))
                    self.key(setup)
                    self.assertEqual(self.queued()[0], ENGINE)
                else:
                    self.press(setup, "no_card")
                    self.assertEqual((self.key(setup), self.stored().items()), ("", [ENGINE, SMALL]))
                    self.assertEqual(self.queued(), [])
                    setup.worked(SMALL, 38.0)
                    setup.open()
                    self.assertEqual(self.key(setup), "ready_slow")
                    self.assertIn("38 seconds", " ".join(setup.view().lines))
                    self.assertEqual(self.rows(setup)["people"], "needs the graphics card")
                    self.assertEqual(next(row for row in setup.view().rows if row[0] == "people")[3], ("retest", "Try again"))
                self.forget(setup)

    def test_a_card_that_stops_the_engine_altogether(self):
        """Not even its second start, without the card, has worked: both ways on lead to another try."""
        setup = self.broken("driver")
        self.driver = (566, 14)
        self.assertEqual(self.key(setup), "driver")
        self.press(setup, "no_card")
        self.key(setup)
        self.assertEqual((self.stored().cpu, self.queued()), (True, [ENGINE, SMALL]))
        self.forget(setup)
        setup = self.broken("driver")
        self.driver = DRIVER
        for _ in range(3):
            setup._asked.clear()
            self.key(setup)
        self.assertEqual((self.key(setup), self.queued()[0]), ("", ENGINE))

    def test_a_tool_that_failed_too_does_not_take_the_engines_place(self):
        setup = self.begin()
        self.engine(cpu=True, why="nocard", device="cpu")
        self.model(SMALL)
        setup.tried(SMALL, {"ok": False, "seconds": 1, "why": "wrong"})
        self.assertEqual((self.key(setup), setup.view().part), ("nocard", ENGINE))

    def test_a_new_driver_is_noticed_and_tried_once(self):
        setup = self.begin()
        self.driver = (566, 14)
        self.engine(cpu=True, why="driver", device="cpu", driver="566.14")
        self.assertEqual(self.key(setup), "driver")
        self.assertEqual(self.press(setup, "later"), "")
        self.assertEqual(setup.notice(), w.ONCE["needs"])
        self.driver = (591, 44)
        setup._asked.clear()  # a minute later
        for _ in range(3):
            self.key(setup)
        self.assertEqual(self.queued()[0], ENGINE)
        self.engine(cpu=True, why="driver", device="cpu", driver="")  # it still does not help
        setup._asked.clear()
        asked = self.stored().asked[ENGINE]
        for _ in range(3):
            self.key(setup)
        self.assertEqual(self.stored().asked[ENGINE], asked, "a test every five seconds would never end")

    def test_with_its_card_again_every_tool_is_tried_again(self):
        setup = self.begin()
        self.engine(cpu=True, why="nocard", device="cpu")
        self.model(SMALL)
        self.key(setup)
        setup.worked(SMALL, 38.0)
        self.key(setup)
        self.press(setup, "again")
        self.engine()
        self.key(setup)
        self.assertEqual((setup.untested(), self.stored().proven[ENGINE]["cpu"]), ([SMALL], False))

    def test_the_first_part_does_not_work_here(self):
        setup = self.begin(lesson="")
        setup.lesson("sky", "done")
        self.engine()
        self.model(SMALL)
        setup.tried(SMALL, {"ok": False, "seconds": 9, "why": "wrong"})
        self.assertEqual((self.key(setup), setup.view().part), ("part", "small"))
        self.assertEqual((self.press(setup, "close"), setup.notice()), ("own", ""), "nothing waits for her")
        setup.open()
        self.press(setup, "retest", "small")
        self.assertEqual(setup.untested(), [SMALL])

    def link_to_nowhere(self, place):
        """Windows makes a link to a file only for an administrator or a developer. One to a folder that is gone looks the same."""
        import _winapi

        (self.root / "away").mkdir()
        _winapi.CreateJunction(str(self.root / "away"), str(place))
        (self.root / "away").rmdir()

    def test_a_part_that_cannot_be_loaded(self):
        for code, screen in (("notfound", "moved"), ("hash", "changed"), ("exists", "exists"), ("unknown", "part")):
            with self.subTest(code):
                setup = self.begin()
                self.engine()
                self.model(PEOPLE, share=1.0) if code == "exists" else None
                if code == "exists":
                    entry = catalog.by_id(self.app.catalog, PEOPLE)
                    path = catalog.default_models_root(self.comfy) / entry.files[0].dest
                    path.write_bytes(b"hers")
                    self.result(PEOPLE, "error", "exists")
                self.key(setup)
                self.fails(PEOPLE, code)
                self.assertEqual((self.key(setup), setup.view().part), (screen, "people"))
                if code == "exists":
                    self.assertIn(f"{path.name} is there already", setup.view().lines[0])
                    self.press(setup, "open_folder", "people")
                    self.assertEqual(self.opened_pages[-1], str(path.parent))
                    path.unlink()
                    self.link_to_nowhere(path)
                    self.key(setup)
                    self.assertIn(f"{path.name}, a link to a place that is not there right now, is there already", setup.view().lines[0])
                    os.rmdir(path)
                    path.write_bytes(b"hers")
                    self.key(setup)
                if ("without", "Go on without it") in setup.view().more:
                    self.press(setup, "without", "people")
                    self.assertIn(PEOPLE, self.stored().left_out)
                    self.assertNotEqual(self.key(setup), screen)
                    if code == "exists":
                        self.assertEqual(path.read_bytes(), b"hers")
                self.forget(setup)

    def test_a_folder_that_leads_to_a_drive_that_is_not_there(self):
        """The card names the link, and no file that is right."""
        setup = self.begin()
        self.engine()
        self.model(PEOPLE)
        root = catalog.default_models_root(self.comfy)
        shutil.rmtree(root / "clip")
        self.link_to_nowhere(root / "clip")
        self.result(PEOPLE, "error", "exists")
        self.key(setup)
        self.fails(PEOPLE, "exists")
        self.assertEqual(self.key(setup), "exists")
        self.assertIn("clip, a link to a place that is not there right now, is there already", setup.view().lines[0])
        self.press(setup, "open_folder", "people")
        self.assertEqual(self.opened_pages[-1], str(root))
        os.rmdir(root / "clip")

    def test_this_computer_once_more(self):
        """From the trouble to the other ways, and "This computer does it all" again: that means another try."""
        setup = self.broken("sac")
        self.assertEqual(self.key(setup), "sac")
        self.press(setup, "ways")
        self.press(setup, "use", "here")
        self.key(setup)
        self.assertEqual((self.key(setup), self.queued()[0]), ("", ENGINE))

    def test_an_engine_that_has_moved_leads_to_the_other_ways(self):
        setup = self.broken("notfound")
        self.assertEqual(self.key(setup), "moved")
        self.assertEqual(self.press(setup, "without", ENGINE), "ways")

    def test_the_line_is_gone(self):
        setup = self.begin()
        self.at_work(ENGINE, done=10, why="network", until=time.time() + 60, host="github.com")
        self.assertEqual((self.key(setup), setup.bar_line()), ("", "waiting · 0%"), "it goes on by itself, so nobody is disturbed")
        setup.open()
        self.assertEqual(self.key(setup), "offline")
        setup._speed._moved -= 700  # ten minutes
        self.assertEqual(self.key(setup), "blocked")
        self.assertEqual(setup.view().title, "Still cannot reach github.com")
        before = (self.base / setup_state.WISH_FILE).stat().st_mtime_ns
        time.sleep(0.02)
        self.assertEqual(self.press(setup, "now"), "offline")
        self.assertGreater((self.base / setup_state.WISH_FILE).stat().st_mtime_ns, before, "that ends the worker's wait")

    def test_a_full_drive_names_what_is_enough(self):
        setup = self.begin()
        self.free = 1 * GB
        self.at_work(ENGINE, why="disk")
        self.assertEqual(self.key(setup), "room")
        self.assertRegex(setup.view().lines[0], r"Roodini needs \d+(\.\d)? GB more there")
        self.press(setup, "storage")
        self.assertEqual(self.opened_pages, ["ms-settings:storagesense"])

    def test_while_it_is_tried_again_the_trouble_is_away(self):
        """A screen that stays as it was after "Try again" is pressed again and again."""
        for why in ("nocard", "driver"):
            with self.subTest(why):
                setup = self.begin()
                self.driver = (566, 14)
                self.engine(cpu=True, why=why, device="cpu", driver="")
                self.model(SMALL)
                self.assertEqual(self.key(setup), why)
                before = v.done_bytes(setup._seen)[0]
                self.press(setup, "again", ENGINE)
                self.assertEqual(self.key(setup), "")
                self.assertEqual(self.queued()[0], ENGINE)
                self.assertEqual(v.done_bytes(setup._seen)[0], before, "it lies there: the bar does not fall back")
                self.engine(cpu=True, why=why, device="cpu", driver="")
                self.assertEqual(self.key(setup), why, "and it is back when it has not helped")
                self.forget(setup)

    def test_the_card_can_be_used_again_later(self):
        """"Go on without the card" is an answer to a trouble, not for ever: a new driver or a new card ends that."""
        for by in ("the other ways", "a row"):
            with self.subTest(by):
                setup = self.begin()
                self.driver = (566, 14)
                self.engine(cpu=True, why="driver", device="cpu", driver="")
                self.model(SMALL)
                self.key(setup)
                self.press(setup, "no_card")
                setup.worked(SMALL, 38.0)
                setup.open()
                self.assertEqual(self.key(setup), "ready_slow")
                if by == "a row":
                    self.press(setup, "retest", "people")
                    left = [SELECT, CHANGE]
                else:
                    self.press(setup, "ways")
                    self.assertEqual(self.press(setup, "use", "here"), "plan")
                    self.press(setup, "start")
                    left = []
                self.key(setup)
                self.assertEqual((self.stored().cpu, self.queued()[0], self.stored().left_out), (False, ENGINE, left))
                self.engine()
                self.key(setup)
                self.key(setup)
                self.assertIn(PEOPLE, self.queued())
                self.assertEqual(setup.untested(), [SMALL], "what took 38 seconds is tried once more, with the card")
                self.forget(setup)

    def test_another_card_gets_another_engine(self):
        """An old card was replaced by one that needs the other archive. A repair, or this computer once more, brings the right one."""
        for by in ("repair", "ways"):
            with self.subTest(by):
                old = replace(self.facts, card="NVIDIA GeForce GTX 1060", vram=6.0, capability=6.1, driver=(560, 94))
                self.facts, new = old, self.facts
                setup = self.begin()
                self.engine(cpu=True, why="nocard", build="cu126", device="cpu", driver="")
                self.model(SMALL)
                self.key(setup)
                setup.leave()
                self.facts = new
                setup = self.make()
                setup.start(0)
                setup.open("service" if by == "repair" else "ways")
                self.key(setup)
                if by == "repair":
                    setup._know()
                    self.assertTrue(setup.settle(60))
                    self.assertEqual(self.press(setup, "repair"), "run")
                else:
                    self.assertEqual(self.press(setup, "use", "here"), "plan")
                    self.assertTrue(any(line.startswith("1.9 GB to download") for line in setup.view().lines), setup.view().lines)
                    self.press(setup, "start")
                self.assertEqual((self.stored().build, bool(self.stored().fresh)), ("nvidia", True))
                self.key(setup)
                self.assertIn(ENGINE, self.queued())
                self.assertIsNotNone(comfy_layout(self.comfy), "the old one works until the new one is here")
                self.forget(setup)

    def test_somebody_elses_comfyui_lies_where_the_engine_would_go(self):
        setup = self.broken("exists", message=str(self.comfy))
        self.assertEqual(self.key(setup), "exists")
        self.assertTrue(setup.view().lines[0].startswith(f"{ENGINE_FOLDER} is there already"), setup.view().lines)
        self.press(setup, "open_folder", ENGINE)
        self.assertEqual(self.opened_pages[-1], str(self.place))

    def test_a_card_that_does_not_tell_its_driver(self):
        """No question mark: what is not known is left out."""
        setup = self.begin()
        self.patch(patch.object(computer, "driver_now", lambda: None))
        self.facts = replace(self.facts, driver=None)
        setup._facts = self.facts
        self.engine(cpu=True, why="driver", device="cpu", driver="")
        self.assertEqual(self.key(setup), "driver")
        self.assertEqual(setup.view().lines[0], w.DRIVER_UNREAD.format(need="580.88"))
        setup._driver = (566, 14)
        self.key(setup)
        self.assertIn("Yours is 566.14, the AI needs 580.88 or newer.", setup.view().lines[0])
        self.assertEqual(len(setup.view().lines), 2)

    def test_microsofts_file_is_there_after_the_restart(self):
        """It was installed, Windows wanted to start again, and she opens PhotoCraft: nothing is left for her to press."""
        setup = self.broken("runtime")
        self.assertEqual(self.key(setup), "runtime")
        setup.leave()
        self.runtime = True
        later = self.make()
        later.start(0)
        for _ in range(3):
            self.key(later)
        self.assertEqual((self.key(later), self.queued()[0]), ("", ENGINE))
        self.fails(ENGINE, "runtime")
        for _ in range(3):
            self.key(later)
        self.assertEqual(self.key(later), "runtime", "once: it must not try for ever")

    def test_everything_else_works_only_when_it_does(self):
        setup = self.begin()
        self.everything()
        self.key(setup)
        for model in ALL:
            setup.tried(model, {"ok": model in (SMALL, SELECT), "seconds": 1, "why": "memory"})
        setup.open()
        self.assertEqual(self.key(setup), "part")
        self.assertNotIn(w.OTHERS, " ".join(setup.view().lines))
        setup.tried(CHANGE, {"ok": True, "seconds": 1, "why": ""})
        self.key(setup)
        self.assertIn(w.OTHERS, " ".join(setup.view().lines))

    def test_the_engine_does_not_start_for_a_job(self):
        """Weeks later. The setup looks for the reason and shows it, instead of a sentence with lines of a log."""
        setup = self.begin()
        self.assertTrue(setup.engine_failed())
        self.everything()
        self.key(setup)
        self.assertTrue(setup.engine_failed())
        self.key(setup)
        self.key(setup)
        self.assertEqual(self.queued(), [ENGINE])
        self.fails(ENGINE, "scanner")
        self.assertEqual(self.key(setup), "taken")
        setup.leave()
        (self.base / setup_state.WISH_FILE).unlink()
        artist = self.make()
        artist.start(0)
        self.key(artist)
        self.assertFalse(artist.engine_failed(), "nobody has asked for a setup here")

    def test_only_windows_has_a_page_for_what_takes_room(self):
        self.patch(patch.object(computer, "WINDOWS", False))
        setup = self.begin()
        self.free = 1 * GB
        self.at_work(SMALL, why="disk")
        self.assertEqual((self.key(setup), setup.view().main), ("room", None))

    def test_her_answers_to_the_waits_that_need_her(self):
        for why, screen in (("signin", "signin"), ("drive", "drive_gone")):
            with self.subTest(why):
                setup = self.begin()
                lock = self.at_work(ENGINE, why=why, host="github.com")
                self.assertEqual(self.key(setup), screen)
                self.assertEqual(self.press(setup, "close"), "")
                self.assertEqual(setup.bar_line(), "needs you")
                self.assertEqual(self.stored().told, [screen])
                setup.open()
                self.assertEqual(self.key(setup), screen)
                lock.close()
                self.forget(setup)

    def test_the_engine_goes_on_another_drive_when_its_own_is_gone(self):
        self.facts = replace(self.facts, drives=(*self.facts.drives, Drive("D:\\", 900 * GB)))
        setup = self.begin()
        self.at_work(ENGINE, why="drive")
        self.assertEqual(self.key(setup), "drive_gone")
        with patch.object(setup_run.os.path, "exists", return_value=False):
            self.press(setup, "ways")
            self.assertEqual(self.press(setup, "use", "here"), "plan")
        self.press(setup, "place")
        self.press(setup, "use", r"D:\Roodini\ComfyUI")
        self.press(setup, "start")
        self.assertEqual(self.stored().engine_dir, r"D:\Roodini\ComfyUI")

    @unittest.skipUnless(hasattr(setup_state.Looks, "IN_VAIN"), "the worker's part counts them (setup_state.Looks)")
    def test_the_worker_dies_again_and_again(self):
        setup = self.begin()
        clock = [time.monotonic()]
        with patch.object(setup_state.time, "monotonic", lambda: clock[0]):
            for _ in range(300):
                clock[0] += 1
                setup.look()
        self.assertEqual(setup.view().key, "unknown")
        self.wakes = 0
        self.press(setup, "again", ENGINE)
        self.assertEqual((self.key(setup), self.wakes > 0), ("", True))

    @unittest.skipUnless(hasattr(Wish, "press_for"), "the worker's part names the press it answers (setup_state.Wish.press_for)")
    def test_a_clock_that_was_set_back(self):
        setup = self.begin()
        wish = setup.wish
        wish.made += 86400
        wish.asked = {k: at + 86400 for k, at in wish.asked.items()}
        wish.save(self.base)
        self.key(setup)
        self.fails(ENGINE, "damaged")
        self.assertEqual(self.key(setup), "damaged")
        self.press(setup, "redo", ENGINE)
        self.key(setup)
        self.assertEqual(self.key(setup), "")
        self.assertIn(ENGINE, self.queued())

    def test_details_and_nobodys_name_in_them(self):
        setup = self.broken("damaged")
        home = str(Path.home())
        (self.base / "engine-test.log").write_text(f"\x1b[32m[INFO]\x1b[0m start\r\nFile \"{home}\\x.py\"\nhf_{'a' * 30}\n", encoding="utf-8")
        self.key(setup)
        self.press(setup, "details")
        self.assertEqual(setup.view().log[:2], ("[INFO] start", 'File "%USERPROFILE%\\x.py"'))
        self.assertNotIn("hf_aaaa", " ".join(setup.view().log))
        self.press(setup, "details")
        self.assertEqual(setup.view().log, ())
        with patch.object(setup_run, "_short_name", lambda _home: r"C:\Users\ZOFIAK~1"):
            self.assertEqual(setup_run._lines([f"{home.upper()}\\a, C:/users/zofiak~1/b\n", r"C:\\Users\\ZOFIAK~1\\c"]),
                             ["%USERPROFILE%\\a, %USERPROFILE%/b", r"%USERPROFILE%\\c"])

    @unittest.skipUnless(sys.platform == "win32", "only Windows has them")
    def test_the_short_name_of_a_folder(self):
        folder = self.root / "Zofia Kowalska-Nowak"
        folder.mkdir()
        short = setup_run._short_name(str(folder))
        self.assertTrue(os.path.samefile(short, folder), short)
        self.assertEqual(setup_run._short_name(str(self.root / "is not there")), str(self.root / "is not there"))


class ThePressItself(Windows):
    """A press that does not work ends in a screen, never in silence."""

    def test_a_full_drive_and_on_it_goes(self):
        setup = self.make()
        setup.start(0)
        self.key(setup)
        with patch.object(setup_run, "RETRY", 0.3), patch.object(Wish, "save", side_effect=OSError(errno.ENOSPC, "full")):
            self.assertEqual(self.press(setup, "start"), "room")
        self.assertEqual(self.queued(), [])
        time.sleep(0.35)
        self.assertEqual(self.key(setup), "sky.paint")
        self.key(setup)
        self.assertEqual(self.queued(), [ENGINE, *ALL])

    def test_a_full_drive_while_the_settings_are_written(self):
        """The core puts that into a sentence of its own. She still learns that it is the drive, and it goes on by itself."""
        self.app.settings.comfy_dir = ""
        setup = self.make()
        setup.start(0)
        self.key(setup)
        with patch.object(setup_run, "RETRY", 0.3), patch.object(type(self.app.settings), "save", side_effect=OSError(errno.ENOSPC, "full")):
            self.assertEqual(self.press(setup, "start"), "room")
        time.sleep(0.35)
        self.assertEqual(self.key(setup), "sky.paint")

    def test_a_note_is_stored_later_without_a_word(self):
        """A scanner has the file for a moment, just when the first lesson is over. No card comes for that."""
        setup = self.begin(lesson="")
        self.assertEqual(self.key(setup), "sky.paint")
        with patch.object(Wish, "save", side_effect=PermissionError(13, "held")):
            setup.lesson("sky", "done")
            self.assertEqual(self.key(setup), "waiting")
        self.assertNotIn("sky", self.stored().lesson)
        self.key(setup)
        self.assertEqual(self.stored().lesson["sky"], "done")

    def test_what_a_look_found_out_is_stored_later(self):
        setup = self.begin()
        self.engine(memory=6144)
        with patch.object(Wish, "save", side_effect=OSError(errno.ENOSPC, "full")):
            setup._after_its_test(setup.wish, setup._seen)
            self.assertNotIn(PEOPLE, setup.wish.models)
        self.assertIn(PEOPLE, self.stored().models)
        self.key(setup)
        self.assertNotIn(PEOPLE, self.stored().models)

    def test_a_full_drive_is_told_once(self):
        """A press could not be stored, and she closed what it said. The setup waits for the same drive: that is no news."""
        setup = self.begin()
        setup.open()
        self.key(setup)
        with patch.object(Wish, "save", side_effect=OSError(errno.ENOSPC, "full")):
            self.assertEqual(self.press(setup, "first", "select"), "room")
            lock = self.at_work(SMALL, why="disk")
            self.assertEqual(self.press(setup, "close"), "")
        self.assertEqual((self.key(setup), setup.bar_line()), ("", w.BAR["needs"]))
        lock.close()

    def test_two_threads_try_it_once_more_at_the_same_moment(self):
        """The slower one must not close what the faster one has just opened, or the press would be forgotten."""
        setup = self.make()
        setup.start(0)
        self.key(setup)
        with patch.object(setup_run, "RETRY", 60), patch.object(Wish, "save", side_effect=OSError(errno.ENOSPC, "full")):
            self.assertEqual(self.press(setup, "start"), "room")
            setup._again_at = time.monotonic()
            setup._once_more()
            self.assertEqual(len(setup._again), 1, "it has failed again")
            waits, setup._again_at = setup._again_at, 0.0  # what the slower one finds when it gets the lock
            setup._once_more()
            setup._again_at = waits
            self.assertEqual((len(setup._again), self.key(setup)), (1, "room"))
        setup._again_at = time.monotonic()
        self.assertEqual(self.key(setup), "sky.paint")

    def test_nobody_waits_with_a_press_that_waits(self):
        """She points at a folder on a computer that is away. Whoever looks meanwhile, on another thread, is not held up."""
        setup = self.make()
        setup.start(0)
        self.key(setup)
        self.press(setup, "ways")
        self.chosen, asked = r"\\away\AI", threading.Event()

        def slowly(_folder):
            asked.set()
            time.sleep(0.8)
            return engine_doctor.Found("nothing")

        with patch.object(engine_doctor, "look_at", slowly):
            setup.act("use", "theirs")
            self.assertTrue(asked.wait(5))
            before = time.perf_counter()
            setup.look()
            self.assertLess(time.perf_counter() - before, 0.4)
            self.assertEqual(self.key(setup), "theirs")

    def test_a_held_file(self):
        setup = self.begin()
        setup.open()
        with patch.object(setup_run, "RETRY", 0.3), patch.object(Wish, "save", side_effect=PermissionError(13, "held")):
            self.assertEqual(self.press(setup, "pause"), "file_held")
        time.sleep(0.35)
        self.assertEqual(self.key(setup), "paused")

    def test_what_nobody_has_thought_of(self):
        setup = self.begin()
        setup.open()
        with patch.object(setup_run, "press", side_effect=RuntimeError("no idea")):
            self.assertEqual(self.press(setup, "first", "select"), "fault")
        self.press(setup, "details")
        self.assertIn("RuntimeError: no idea", setup.view().log)
        self.assertEqual(self.press(setup, "again"), "run")
        self.assertEqual(self.stored().first, SELECT)

    def test_a_look_that_fails_and_fails(self):
        setup = self.begin()
        with patch.object(setup_run, "standing", side_effect=RuntimeError("broken")), patch.object(setup._looks, "go_on", side_effect=RuntimeError("broken")):
            for _ in range(3):
                setup.look()
            self.assertEqual(setup.view().key, "fault")
            self.press(setup, "details")
        self.assertEqual(self.press(setup, "again"), "")

    def test_a_look_that_fails_before_anybody_was_asked(self):
        """A newcomer learns of it. An artist whose tools work is left alone."""
        setup = self.make()
        with patch.object(setup_run.setup_plan, "decide", side_effect=RuntimeError("broken")):
            setup.start(0)
            for _ in range(4):
                self.key(setup)
            self.assertEqual(setup.view().key, "fault")
        self.assertEqual(self.press(setup, "again"), "plan")
        setup.leave()
        self.engine()
        self.model(SMALL)
        self.app.settings.comfy_dir = str(self.comfy)
        artist = self.make()
        with patch.object(artist, "_see", side_effect=RuntimeError("broken")):
            artist.start(0)
            for _ in range(4):
                self.key(artist)
            self.assertIsNone(artist.view())

    def test_two_presses_that_wait_for_room_are_both_done(self):
        setup = self.begin()
        setup.open()
        self.key(setup)
        with patch.object(setup_run, "RETRY", 0.2), patch.object(Wish, "save", side_effect=OSError(errno.ENOSPC, "full")):
            setup.act("first", "select")
            setup.act("pause")
            self.assertEqual(self.key(setup), "room")
        self.assertEqual((self.stored().first, self.stored().paused), ("", False))
        time.sleep(0.25)
        self.key(setup)
        self.assertEqual((self.stored().first, self.stored().paused), (SELECT, True))

    def test_a_card_closes_also_on_a_full_drive(self):
        setup = self.broken_engine()
        with patch.object(Wish, "save", side_effect=OSError(errno.ENOSPC, "full")):
            self.assertEqual(self.press(setup, "later"), "")
        self.assertEqual(setup.wish.told, ["damaged"])

    def broken_engine(self):
        setup = self.begin()
        self.fails(ENGINE, "damaged")
        self.assertEqual(self.key(setup), "damaged")
        return setup

    def test_never_over_a_question_of_photocrafts(self):
        setup = self.begin()
        setup.open()
        setup.scene.dialog = True
        with patch.object(setup_run, "press", side_effect=RuntimeError("no idea")):
            self.assertEqual(self.press(setup, "first", "select"), "")
        setup.scene.dialog = False
        self.assertEqual(self.key(setup), "fault")

    def test_a_press_does_not_wait_for_a_look(self):
        """Tk's thread is the one that presses."""
        setup = self.begin()
        with setup._lock:
            before = time.perf_counter()
            setup.act("pause")
            setup.view()
            setup.bar_line()
            setup.until("small")
            self.assertLess(time.perf_counter() - before, 0.1)
        self.key(setup)
        self.assertTrue(self.stored().paused)

    def test_closing_it_ends_the_second_tries(self):
        setup = self.make()
        setup.start(0)
        self.key(setup)
        with patch.object(setup_run, "RETRY", 0.2), patch.object(Wish, "save", side_effect=OSError(errno.ENOSPC, "full")):
            self.press(setup, "start")
            setup.act("close")
            setup.settle()
        time.sleep(0.25)
        self.key(setup)
        self.assertEqual(self.queued(), [])


class TheEnginesOwnTest(Windows):
    def test_a_card_that_can_do_less(self):
        setup = self.begin()
        self.engine(memory=6144)
        self.key(setup)
        self.key(setup)
        wish = self.stored()
        self.assertEqual((wish.models, wish.not_planned), ([SMALL, SELECT, CHANGE], {"people": "slow"}))
        self.assertEqual(self.queued(), [SMALL, SELECT, CHANGE])
        setup.open()
        self.key(setup)
        self.assertEqual(self.rows(setup)["people"], "not installed, slow here")
        self.press(setup, "get", "people")
        self.key(setup)
        self.assertIn(PEOPLE, self.queued())

    def test_a_card_that_can_do_more_is_a_question(self):
        self.facts = replace(self.facts, vram=None)
        setup = self.begin(lesson="")
        self.assertEqual(self.stored().models, [SMALL, SELECT_SMALL, CHANGE])
        self.engine()
        setup.lesson("sky", "going")
        setup.scene.step = "sky.paint"
        self.assertEqual(self.key(setup), "sky.paint", "never into a lesson")
        setup.lesson("sky", "done")
        self.assertEqual(self.key(setup), "more_now")
        self.assertIn("It has 8.0 GB. Roodini can also get: removing people and large things", setup.view().lines[0])
        self.assertNotIn(PEOPLE, self.queued(), "she agreed to a size")
        self.press(setup, "more")
        self.key(setup)
        self.assertIn(PEOPLE, self.queued())
        self.assertNotEqual(self.key(setup), "more_now")

    def test_not_now_is_an_answer(self):
        self.facts = replace(self.facts, vram=None)
        setup = self.begin()
        self.engine()
        self.assertEqual(self.key(setup), "more_now")
        self.assertEqual(self.press(setup, "later"), "")
        setup.leave()
        later = self.make()
        later.start(0)
        self.assertEqual(self.key(later), "")
        self.fails(SMALL, "unknown")
        self.assertEqual(self.key(later), "part")
        self.assertEqual(self.press(later, "retest", "small"), "", "another press does not ask it again")

    def test_only_what_is_news_about_the_card(self):
        """What had no room when she was asked, and what an artist never wanted, is not offered as if the card could do more now."""
        self.free = int(25.5 * GB)
        self.facts = replace(self.facts, drives=(replace(self.facts.drives[0], free=self.free),))
        with patch.object(setup_run.setup_plan, "KEEP_WINDOWS", 24 * GB):
            setup = self.begin()
        self.assertIn("room", self.stored().not_planned.values())
        self.free = 400 * GB
        self.engine()
        self.assertEqual((self.key(setup), setup._more), ("", ()))
        self.forget(setup)
        self.engine()
        self.model(SMALL)
        self.app.settings.comfy_dir = str(self.comfy)
        artist = self.make()
        artist.start(0)
        artist.open("service")
        self.key(artist)
        self.press(artist, "repair")
        self.press(artist, "close")
        self.engine()
        self.assertEqual(self.key(artist), "")

    def test_a_slow_start_is_no_wish_of_its_own(self):
        """Between the press and the queue the settings are written, which takes a while on an old disk. The parts are still those of that
        one press, and leave the wish when the card cannot run them."""
        self.app.settings.comfy_dir, real = "", self.app.expect_engine
        self.app.expect_engine = lambda place: (time.sleep(1.2), real(place))
        setup = self.begin()
        self.engine(memory=6144)
        self.key(setup)
        self.assertEqual(self.stored().models, [SMALL, SELECT, CHANGE])

    def test_only_what_has_room(self):
        self.facts = replace(self.facts, vram=None)
        setup = self.begin()
        self.free = 10 * GB
        self.engine()
        self.assertEqual(self.key(setup), "")


class CheckAndRepair(Windows):
    def ready(self):
        setup = self.begin()
        self.everything()
        self.key(setup)
        for model in ALL:
            setup.worked(model, 1.0)
        setup.open()
        self.assertEqual(self.key(setup), "ready")
        return setup

    def test_everything_is_in_order(self):
        setup = self.ready()
        self.app.server.request_stop.reset_mock()
        self.assertEqual(self.press(setup, "check"), "check")
        self.assertIn(ENGINE, self.queued())
        self.app.server.request_stop.assert_called_once_with()  # the card is free for the test
        self.engine()
        self.assertEqual(self.key(setup), "check")
        self.key(setup)
        self.assertEqual(setup.untested(), list(ALL))
        for model in ALL:
            setup.tried(model, {"ok": True, "seconds": 1, "why": ""})
        self.key(setup)
        self.assertEqual(self.key(setup), "checked")
        self.assertEqual(self.press(setup, "close"), "")

    def test_a_damaged_file_is_loaded_again(self):
        setup = self.ready()
        dest = catalog.default_models_root(self.comfy) / catalog.by_id(self.app.catalog, PEOPLE).files[0].dest
        whole, written = dest.read_bytes(), dest.stat().st_mtime
        dest.write_bytes(b"?" + whole[1:])
        os.utime(dest, (written, written))
        self.press(setup, "check")
        self.assertEqual(self.key(setup), "run")
        self.assertIn("A file for removing people and large things was damaged. Roodini downloads it again.", setup.view().lines)
        self.assertEqual((dest.exists(), dest.with_name(dest.name + ".damaged").exists()), (False, False))
        self.assertEqual(self.queued(), [PEOPLE])

    def test_her_own_file_in_roodinis_engine_is_only_renamed(self):
        """She has put a finer clip_l in the place of the one Roodini had loaded. The check cannot tell it from a damaged one, the note can."""
        setup = self.ready()
        dest = catalog.default_models_root(self.comfy) / catalog.by_id(self.app.catalog, PEOPLE).files[1].dest
        dest.write_bytes(b"a finer one")
        os.utime(dest, (dest.stat().st_mtime + 60,) * 2)
        self.press(setup, "check")
        self.assertEqual(self.key(setup), "run")
        self.assertEqual((dest.exists(), dest.with_name(dest.name + ".damaged").read_bytes()), (False, b"a finer one"))
        self.assertIn(f"Not deleted, only renamed: {dest.name}.damaged. If that is not yours, you can delete it.", " ".join(setup.view().lines))

    def test_nothing_can_be_clicked_when_nothing_is_offered(self):
        """In the place of each of the parts Roodini had loaded lies a file of hers now."""
        self.engine()
        self.app.settings.comfy_dir = str(self.comfy)
        for model in ALL:
            self.model(model)
        setup = self.make()
        setup.start(0)
        setup.open()
        self.key(setup)
        self.assertEqual(self.key(setup), "adopt")
        self.assertIn(w.CLICK_A_LINE.strip(), " ".join(setup.view().lines))
        for model in ALL:
            file = catalog.default_models_root(self.comfy) / catalog.by_id(self.app.catalog, model).files[0].dest
            uninstall_plan.note(self.base, file)
            os.utime(file, (1, 1))
        self.key(setup)
        self.assertEqual({row[3] and row[3][0] for row in setup.view().rows}, {None})
        self.assertNotIn(w.CLICK_A_LINE.strip(), " ".join(setup.view().lines))

    def test_a_file_behind_a_link_is_never_deleted(self):
        """The models folder of Roodini's engine leads to another drive of hers: nobody can tell who brought what lies there."""
        setup = self.ready()
        root, away = catalog.default_models_root(self.comfy), self.root / "big drive"
        root.rename(away)
        if sys.platform == "win32":
            import _winapi

            _winapi.CreateJunction(str(away), str(root))
        else:
            root.symlink_to(away, target_is_directory=True)
        dest = away / catalog.by_id(self.app.catalog, PEOPLE).files[0].dest
        dest.write_bytes(b"?" + dest.read_bytes()[1:])
        self.press(setup, "check")
        self.key(setup)
        self.assertEqual((dest.exists(), dest.with_name(dest.name + ".damaged").exists()), (False, True))
        os.rmdir(root) if sys.platform == "win32" else root.unlink()

    def test_after_her_engine_was_moved_nothing_is_offered(self):
        """The notes name the old place, and the setup knows its parts as ones that were there before: nobody can tell who brought them."""
        setup = self.ready()
        (self.comfy / engine_removal.FILES_NOTE).write_text("main.py\n", encoding="utf-8")
        there = self.root / "large drive" / ENGINE_FOLDER
        there.parent.mkdir()
        shutil.move(str(self.comfy), str(there))
        self.app.settings.comfy_dir = str(there)
        self.app.settings.save(self.app.paths.config)
        for _ in range(3):
            self.key(setup)
        setup.open()
        for model in ALL:
            setup.worked(model, 1.0)
        self.key(setup)
        self.assertTrue(engine_removal.ours(there))
        self.assertEqual({row[0]: row[3] and row[3][0] for row in setup.view().rows}, dict.fromkeys(("engine", "small", "people", "select", "change")))
        self.press(setup, "remove", "people")
        self.assertFalse(any(read_json(p).get("type") == "remove" for p in (self.base / "tasks").glob("*.json")))

    def test_in_her_own_comfyui_a_file_is_never_deleted(self):
        hers = self.root / "AI" / ENGINE_FOLDER
        self.engine(where=hers.parent)
        (hers.parent / "roodini-engine.json").unlink()
        self.app.settings.comfy_dir = str(hers)
        for model in ALL:
            self.model(model, comfy=hers)
        dest = catalog.default_models_root(hers) / catalog.by_id(self.app.catalog, SMALL).files[0].dest
        dest.write_bytes(b"?" * len(dest.read_bytes()))
        self.app.queue_node_install = Mock()
        setup = self.make()
        setup.start(0)
        setup.open()
        self.assertEqual(self.key(setup), "adopt")
        self.press(setup, "check")
        self.key(setup)
        self.assertEqual((dest.exists(), dest.with_name(dest.name + ".damaged").exists()), (False, True))

    def test_stop(self):
        setup = self.ready()
        with patch.object(setup_run.hashlib, "sha256", side_effect=lambda: SimpleNamespace(update=lambda _b: time.sleep(0.2), hexdigest=lambda: "")):
            setup.act("check")
            time.sleep(0.1)
            setup.act("stop")
        self.assertIn(self.key(setup), ("ready", "testing"))
        self.assertTrue(all(catalog.file_installed(catalog.default_models_root(self.comfy), f) for m in ALL for f in catalog.by_id(self.app.catalog, m).files))

    def test_an_engine_that_fails_its_check(self):
        setup = self.ready()
        self.press(setup, "check")
        self.fails(ENGINE, "sac")
        self.key(setup)
        self.assertEqual(self.key(setup), "sac")

    def test_try_again_after_a_failed_check(self):
        """The engine lies there as before, so every way on has to test it. Being told that all is well without a look would be a lie."""
        for code, action in (("pagefile", "again"), ("sac", "again"), ("runtime", "runtime"), ("driver", "no_card")):
            with self.subTest(code), patch.object(Setup, "_install_runtime", lambda _setup: 0):
                setup = self.ready()
                self.driver = (566, 14)
                self.press(setup, "check")
                self.fails(ENGINE, code)
                self.assertEqual(self.key(setup), v.HARD[code])
                self.assertIsNotNone(comfy_layout(self.comfy))
                self.assertNotIn(self.press(setup, action, ENGINE), (v.HARD[code], "ready", "ready_slow"))
                self.key(setup)
                self.assertEqual(self.queued(), [ENGINE])
                self.engine(cpu=action == "no_card", why="")
                self.key(setup)
                self.assertNotEqual(self.key(setup), v.HARD[code])
                self.forget(setup)

    def test_a_clock_that_jumps_during_the_check(self):
        setup, real = self.ready(), time.time
        self.press(setup, "check")
        with patch.object(time, "time", lambda: real() - 7200):
            self.engine()
            self.key(setup)
            self.key(setup)
            self.assertEqual(setup.untested(), list(ALL), "the engine's test is over")

    def test_a_worker_that_dies_in_the_check(self):
        """It is replaced like one of a setup: the engine is wanted, and nobody is at it."""
        setup = self.ready()
        self.press(setup, "check")
        self.key(setup)
        woken = self.wakes
        write_json(self.base / "tasks-status.json", {**read_json(self.base / "tasks-status.json"), "runs": 1, "current": None})  # it had begun, and is gone
        self.key(setup)
        self.assertGreater(self.wakes, woken)
        self.assertEqual(self.press(setup, "stop"), "run")

    def test_pause_ends_the_check_too(self):
        setup = self.ready()
        self.press(setup, "check")
        self.press(setup, "pause")
        self.assertIsNone(setup._checking)

    def test_repair(self):
        setup = self.ready()
        self.assertEqual(self.press(setup, "service"), "service")
        self.assertEqual(self.press(setup, "repair"), "run")
        self.key(setup)
        self.assertEqual(self.queued(), [ENGINE])
        self.assertIsNotNone(comfy_layout(self.comfy), "the old one works until the new one is here")
        # The new one is put in its place, and the parts lie beside it: the card does not say that they are loaded once more.
        self.comfy.rename(self.place / "aside")
        comfy_setup.set_engine(self.place, step="unpacking")
        lock = self.at_work(ENGINE, "unpacking", 5, 100)
        self.assertEqual(self.key(setup), "run")
        self.assertEqual([row[2:4] for row in setup.view().rows[1:]], [(w.STATE["here"], None)] * 4)
        lock.close()
        (self.place / "aside").rename(self.comfy)
        self.engine()
        self.assertEqual(self.key(setup), "ready")


class TakeItOff(Windows):
    def test_the_engine_goes_and_her_files_stay(self):
        setup = self.begin()
        self.everything()
        hers = self.comfy / "ComfyUI/output/evening.png"
        hers.parent.mkdir(parents=True)
        hers.write_text("hers")
        clip = catalog.by_id(self.app.catalog, PEOPLE).files[1].dest  # a finer one of hers in the place of Roodini's
        finer = catalog.default_models_root(self.comfy) / clip
        os.utime(finer, (finer.stat().st_mtime + 60,) * 2)
        setup.open()
        self.key(setup)
        self.press(setup, "service")
        self.assertEqual(self.press(setup, "off"), "off")
        self.assertRegex(setup.view().more[0][1], r"^Delete \d")
        self.assertEqual(self.press(setup, "off_yes"), "gone")
        self.assertFalse(self.comfy.exists())
        self.assertEqual((self.place / "kept/output/evening.png").read_text(), "hers")
        self.assertEqual([p.relative_to(self.place / "kept/models").as_posix() for p in (self.place / "kept/models").rglob("*") if p.is_file()], [clip])
        self.press(setup, "open_folder")
        self.assertEqual(self.opened_pages[-1], str(self.place / "kept"))
        self.assertEqual((self.press(setup, "close"), setup.due(), self.queued()), ("", False, []))
        setup.open()
        self.assertEqual(self.key(setup), "plan")

    def test_cut_off_it_goes_on_at_the_next_start(self):
        setup = self.begin()
        self.everything()
        self.key(setup)
        setup.leave()
        with patch.object(engine_removal, "hers", side_effect=KeyboardInterrupt), suppress(KeyboardInterrupt):
            engine_removal.take_off(self.place, engine_removal.part_files(self.app.catalog))
        self.assertTrue(self.comfy.exists())
        later = self.make()
        later.start(0)
        self.assertEqual(self.key(later), "gone")
        self.assertFalse(self.place.exists())

    def test_a_new_engine_of_gimps_roodini_stays(self):
        setup = self.begin()
        self.everything()
        self.key(setup)
        setup.leave()
        with patch.object(engine_removal, "hers", side_effect=KeyboardInterrupt), suppress(KeyboardInterrupt):
            engine_removal.take_off(self.place, engine_removal.part_files(self.app.catalog))
        busy = hold(self.place / engine_removal.LOCK)  # it is at work there right now
        later = self.make()
        later.start(0)
        time.sleep(0.2)
        self.engine()
        busy.close()
        self.assertTrue(later.settle(20))
        self.assertEqual(self.key(later), "")
        self.assertIsNotNone(comfy_layout(self.comfy))

    def test_the_computer_goes_off_right_after_the_last_file(self):
        """Nothing of the setup is wanted any more from the first moment on, or the next start would load all of it again."""
        setup, seen, real = self.begin(), [], engine_removal.take_off
        self.engine()
        self.model(SMALL)
        setup.open()
        self.key(setup)

        def watched(*args, **more):
            done = real(*args, **more)
            seen.append(self.stored())
            return done

        with patch.object(engine_removal, "take_off", watched):
            self.press(setup, "off_yes")
        setup.leave()
        seen[0].save(self.base)  # as it lay there when the power went
        later = self.make()
        later.start(0)
        for _ in range(3):
            self.key(later)
        self.assertEqual((self.queued(), self.key(later)), ([], ""))

    def test_gimp_works_with_the_same_engine(self):
        """It would stand there without one, so that is said before the press."""
        config = self.root / "roaming" / "GIMP" / "3.2" / "roodini" / "config.json"
        config.parent.mkdir(parents=True)
        for where, said in ((self.comfy, True), (self.root / "elsewhere", False)):
            write_json(config, {"comfy_dir": str(where)})
            setup = self.begin()
            self.everything()
            setup.open("off")
            self.assertEqual(self.key(setup), "off")
            self.assertEqual(w.GIMP_TOO in setup.view().lines, said)
            self.forget(setup)

    def test_never_her_own_comfyui(self):
        hers = self.root / "AI" / ENGINE_FOLDER
        self.engine(where=hers.parent)
        (hers.parent / "roodini-engine.json").unlink()
        self.app.settings.comfy_dir = str(hers)
        self.model(SMALL, comfy=hers)
        setup = self.make()
        setup.start(0)
        setup.open()
        self.assertEqual(self.key(setup), "adopt")
        self.assertNotIn("service", [b[0] for b in self.buttons(setup.view())])
        self.press(setup, "off_yes")
        self.assertTrue((hers / "ComfyUI/main.py").exists())

    @unittest.skipUnless(os.name == "nt", "elsewhere an open file can be deleted")
    def test_a_file_that_is_held(self):
        setup = self.begin()
        self.everything()
        setup.open()
        self.key(setup)
        self.patch(patch.object(engine_removal, "take_off", lambda *a, real=engine_removal.take_off, **k: real(*a, **k, wait=0.1)))
        with open(self.comfy / "python_embeded/python.exe", "rb"):
            setup.act("off_yes")
            time.sleep(0.6)
            setup.look()
            self.assertEqual(setup.view().key, "taking")
            self.assertIn(w.S["file_held"].lines[0], setup.view().lines)
        self.assertTrue(setup.settle(8))
        self.assertEqual(self.key(setup), "gone")


class MicrosoftsFile(Windows):
    def install(self, code=0, signer="Microsoft Corporation", error=None):
        setup = self.begin()
        self.fails(ENGINE, "runtime")
        self.assertEqual(self.key(setup), "runtime")
        self.ran = []

        def fetch(url, dest, size, _sha, progress):
            self.assertTrue(url.startswith("https://download.visualstudio.microsoft.com/"))
            if error:
                raise error
            progress(size // 2, size, 0.0)
            dest.write_bytes(b"x")

        def run(command, **_k):
            self.ran.append(command[1:])
            return SimpleNamespace(returncode=code)

        with patch.object(setup_run.downloads, "download_file", fetch), patch.object(photocraft_files, "signed_by", lambda _p: signer), \
                patch.object(setup_run.subprocess, "run", run):
            self.press(setup, "runtime")
        self.assertEqual(list(self.app.paths.temp.glob("*.exe")), [])
        return setup

    def test_installed(self):
        for code in (0, 1638):
            setup = self.install(code)
            self.assertEqual(self.ran, [["/install", "/passive", "/norestart"]])
            self.key(setup)
            self.assertEqual((self.key(setup), self.queued()[0]), ("", ENGINE))
            self.forget(setup)

    def test_a_restart_is_needed(self):
        setup = self.install(3010)
        self.assertEqual((self.key(setup), setup.view().lines[-1]), ("runtime", w.NOTE["restart"]))

    def test_she_said_no(self):
        setup = self.install(1602)
        self.assertEqual((self.key(setup), len(setup.view().lines)), ("runtime", 1))

    def test_what_else_can_happen(self):
        for k, words in (({"code": 1603}, "the number 1603"), ({"signer": "Somebody"}, "does not carry Microsoft's signature"),
                         ({"error": setup_run.downloads.DownloadError("network", "no line")}, "could not be reached")):
            with self.subTest(words):
                setup = self.install(**k)
                self.assertEqual(self.key(setup), "runtime")
                self.assertIn(words, setup.view().lines[-1])
                self.assertEqual(self.ran, [["/install", "/passive", "/norestart"]] if "code" in k else [])
                self.forget(setup)


class WhoCameBefore(Windows):
    """An artist with an engine and parts of an older version."""

    def old(self, *models):
        self.engine()
        (self.place / "roodini-engine.json").unlink()
        for model in models:
            self.model(model)
        (self.base / "tasks-status.json").unlink()
        self.app.settings.comfy_dir = str(self.comfy)
        setup = self.make()
        setup.start(0)
        return setup

    def test_nothing_comes_by_itself(self):
        setup = self.old(SMALL)
        self.assertEqual((setup.due(), self.key(setup), setup.bar_line(), self.stored()), (False, "", "", None))

    def test_the_drive_of_whoever_has_everything_is_left_alone(self):
        """A disk that sleeps, or one in another computer, would be woken every few seconds for ever. Nothing is asked there again until
        the card is opened."""
        setup = self.old(SMALL)
        self.key(setup)
        with patch.object(setup_run, "comfy_layout", side_effect=AssertionError("its drive was asked")), patch.object(setup, "_present", side_effect=AssertionError):
            for _ in range(3):
                self.assertEqual(self.key(setup), "")
            self.assertEqual(setup._misses, 0)
        setup.open()
        self.assertEqual(self.key(setup), "adopt")

    def test_how_often_it_looks(self):
        setup = self.old(SMALL)
        self.key(setup)
        self.assertEqual(setup._pace(), setup_run.RESTING)
        self.press(setup, "get", "people")
        self.assertEqual((self.press(setup, "close"), setup._pace()), ("", setup_run.RESTING))
        self.model(PEOPLE)
        self.key(setup)
        self.assertEqual(setup._pace(), setup_run.IDLE, "everything is here")
        setup.open()
        self.key(setup)
        self.assertEqual(setup._pace(), setup_run.SHOWN)

    def test_the_card_in_settings(self):
        setup = self.old(SMALL, CHANGE)
        setup.open()
        self.assertEqual(self.key(setup), "adopt")
        self.assertEqual(self.rows(setup), {"engine": "ready", "small": "here", "people": "not installed", "select": "not installed", "change": "here"})
        self.assertEqual(self.press(setup, "close"), "")
        self.assertIsNone(self.stored(), "looking changes nothing")

    def test_one_more_part_brings_no_lesson(self):
        setup = self.old(SMALL)
        setup.open()
        self.key(setup)
        self.assertEqual(self.press(setup, "get", "people"), "run")
        self.key(setup)
        self.assertEqual(self.queued(), [PEOPLE])
        self.assertEqual(self.stored().lesson, {"sky": "skipped", "person": "skipped", "own": "skipped"})
        self.assertEqual(self.press(setup, "close"), "")
        self.model(PEOPLE)
        self.key(setup)
        setup.worked(PEOPLE, 8.0)
        setup.worked(SMALL, 1.0)
        self.assertEqual(self.key(setup), "")
        self.assertEqual([setup.notice(), setup.notice()], [w.ONCE["people"], ""], "no word about being completely set up")

    def test_under_a_result(self):
        """"For something this large, one more part does better": nobody has opened the card."""
        setup = self.old(SMALL)
        self.key(setup)
        self.press(setup, "get", "people")
        self.assertEqual(self.key(setup), "")
        self.key(setup)
        self.assertEqual(self.queued(), [PEOPLE])
        self.assertRegex(setup.bar_line(), "setting up")

    def test_a_part_where_there_is_no_engine(self):
        setup = self.make()
        setup.start(0)
        self.key(setup)
        self.press(setup, "close")
        self.assertEqual(self.press(setup, "first", "people"), "plan", "the question comes first")
        self.assertEqual(self.queued(), [])

    def test_a_card_too_small_for_the_rest(self):
        self.facts = replace(self.facts, card="NVIDIA GeForce GTX 1050", vram=2.0, capability=6.1)
        setup = self.old(SMALL)
        setup.open()
        self.key(setup)
        self.assertEqual((self.rows(setup)["people"], setup.view().lines[0].startswith(w.WORKS["all"])), ("needs a stronger graphics card", True))

    def test_all_tools_on_another_computer(self):
        write_json(self.profile / "engine-routing.json", {"enabled": True, "routes": {"remove": "other", "edit": "other"}, "shared": "managed"})
        setup = self.make()
        setup.start(0)
        self.assertEqual((setup.due(), self.key(setup)), (False, ""))
        write_json(self.profile / "engine-routing.json", {"enabled": True, "routes": {"remove": "shared", "edit": "other"}, "shared": "managed"})
        self.assertTrue(setup.due())

    def test_a_profile_that_belongs_to_another_computer(self):
        self.app.settings.remote_fibo = True
        setup = self.make()
        self.assertEqual((setup.offered, setup.start(0), setup.due(), self.key(setup)), (False, False, False, ""))
        self.assertFalse(setup.host.ours)


class TwoWindows(Windows):
    def other(self, kind="kind"):
        process = subprocess.Popen([sys.executable, "-c", OTHER_WINDOW, CORE, str(self.base), kind], stdout=subprocess.PIPE, text=True)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.assertEqual(process.stdout.readline().strip(), "has")
        return process

    def test_the_other_one_lets_go(self):
        self.other()
        setup = self.make()
        self.assertTrue(setup.start(5))
        self.assertEqual(self.key(setup), "plan")

    def test_one_that_hangs(self):
        process = self.other("stubborn")
        setup = self.make()
        self.assertFalse(setup.start(0.5))
        self.assertEqual(self.key(setup), "")
        setup.open()
        self.assertEqual(self.key(setup), "elsewhere")
        self.assertEqual(self.press(setup, "close"), "")
        window = self.make(window=True)
        window.look()
        self.assertEqual(window.view().key, "elsewhere", "a window always says something")
        window.leave()
        process.kill()
        process.wait()
        deadline = time.monotonic() + 3  # Windows frees the lock a moment after the process is gone
        while self.key(setup) != "plan" and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(self.key(setup), "plan", "and goes on by itself")

    def test_this_one_lets_go(self):
        setup = self.begin()
        asked = []
        setup.on_asked = lambda: asked.append(True)
        self.other()
        deadline = time.monotonic() + 3
        while not asked and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual((asked, setup.host.ours), ([True], False))
        setup.lesson("sky", "done")  # the other one writes the wish now
        self.key(setup)
        self.assertNotEqual(self.stored().lesson, {"sky": "done"})

    def test_a_press_takes_over_what_the_other_one_has_written_last(self):
        setup, other = self.begin(), setup_state.Host(self.base)
        setup._give_way()
        self.assertTrue(other.take(1))

        def goes():
            while not other.asked():
                time.sleep(0.01)
            wish = self.stored()
            wish.lesson["sky"] = "told by the other one"
            wish.save(self.base)
            other.leave()

        thread = threading.Thread(target=goes)
        thread.start()
        self.press(setup, "first", "select")
        thread.join()
        self.assertEqual((self.stored().first, self.stored().lesson["sky"]), (SELECT, "told by the other one"))

    def test_nobody_waits_while_the_other_one_is_asked_to_go(self):
        setup, other = self.begin(), setup_state.Host(self.base)
        setup._give_way()
        self.assertTrue(other.take(1))
        self.addCleanup(other.leave)
        setup.act("pause")
        while not other.asked():
            time.sleep(0.01)
        before = time.perf_counter()
        setup.look()
        self.assertLess(time.perf_counter() - before, 0.6)

    def test_what_was_pressed_in_the_last_moment_is_done(self):
        setup = self.begin()
        setup.act("pause")
        setup.leave()
        self.assertTrue(self.stored().paused)

    def test_a_start_that_cannot_tidy_up(self):
        """A status file with nonsense in it, a task file that a scanner holds: it goes on, and an artist sees nothing of it."""
        self.begin().leave()
        write_json(self.base / "tasks-status.json", {"updated": "yesterday", "current": None})
        later = self.make()
        self.assertTrue(later.start(0))
        self.assertEqual(self.key(later), "")
        later.leave()
        (self.base / setup_state.WISH_FILE).unlink()
        self.everything()
        artist = self.make()
        with patch.object(setup_state, "clear_queue", side_effect=PermissionError(13, "held")):
            self.assertTrue(artist.start(0))
        self.assertEqual(self.key(artist), "")

    def test_what_the_other_one_has_written_counts(self):
        setup = self.make()
        setup.start(0)
        self.key(setup)
        setup.leave()
        setup_state.press(Wish(made=time.time(), engine_dir=str(self.place), build="nvidia", models=[SMALL], lesson={"sky": "done"}), self.base, ENGINE, SMALL)
        setup.start(0)
        self.key(setup)
        self.key(setup)
        self.assertEqual((setup.wish.models, self.queued()), ([SMALL], [ENGINE, SMALL]))

    def test_after_leaving_nothing_is_written(self):
        setup = self.begin()
        setup.leave()
        before = self.stored()
        setup.act("pause")
        setup.worked(SMALL, 1.0)
        time.sleep(0.1)
        self.assertEqual((self.stored(), setup.host.ours), (before, False))


class HerOwnDownloadsAndUpdates(Windows):
    def test_manage_models(self):
        setup = self.begin()
        self.engine()
        write_json(self.base / "tasks" / "1-hers.json", {"id": "1-hers", "type": "download", "model_id": "flux1-fill-dev"})
        self.key(setup)
        self.assertIn("flux1-fill-dev", self.queued())
        setup.leave_out(SELECT)
        self.key(setup)
        self.key(setup)
        self.assertNotIn(SELECT, self.queued())
        self.assertFalse(setup.want("flux1-fill-dev"), "the setup has nothing to do with it")
        self.assertTrue(setup.want(SELECT))
        self.key(setup)
        self.key(setup)
        self.assertIn(SELECT, self.queued())

    def test_an_update_in_the_middle(self):
        """The new version makes its queue from the wish: addresses of the version before are nobody's business."""
        setup = self.begin()
        self.model(SMALL, share=0.5)
        setup.leave()
        for p in (self.base / "tasks").glob("*.json"):
            write_json(p, {**read_json(p), "url": "https://example.invalid/old"})
        wish = self.stored()
        wish.models.insert(1, "a-part-of-the-version-before")
        wish.save(self.base)
        later = self.make(self.make_app())
        later.start(0)
        self.key(later)
        self.key(later)
        tasks = [read_json(p) for p in (self.base / "tasks").glob("*.json")]
        self.assertEqual((len(tasks), [x for x in tasks if "url" in x]), (5, []))
        self.assertEqual(self.stored().models, list(ALL))

    def test_a_worker_that_still_runs_keeps_its_queue(self):
        setup = self.begin()
        self.at_work(ENGINE)
        setup.leave()
        before = self.queued()
        later = self.make()
        later.start(0)
        self.assertEqual(self.queued(), before)


class BeforePhotoCraft(Windows):
    window = True

    def test_the_question_counts_photocraft_in(self):
        setup = self.make()
        setup.start(0)
        self.assertEqual(self.key(setup), "plan")
        self.assertIn(w.WITH_PC, setup.view().lines)
        self.press(setup, "what")
        self.assertEqual(setup.view().table[0][0], "photocraft")

    def test_nothing_to_ask(self):
        """An artist who has an engine and a part of an older version, or whose tools all work on another computer. The window goes on then."""
        self.engine()
        self.model(SMALL)
        self.app.settings.comfy_dir = str(self.comfy)
        setup = self.make()
        setup.start(0)
        self.assertEqual((self.key(setup), setup.due(), self.stored()), ("adopt", False, None))
        setup.leave()
        self.app.settings.comfy_dir = ""
        write_json(self.profile / "engine-routing.json", {"enabled": True, "routes": {"remove": "other", "edit": "other"}, "shared": "managed"})
        elsewhere = self.make()
        elsewhere.start(0)
        self.key(elsewhere)
        self.assertIsNone(elsewhere.view())

    def test_a_look_that_fails_does_not_say_that_there_is_nothing_to_ask(self):
        setup = self.make()
        with patch.object(setup, "_see", side_effect=OSError("held")):
            setup.look()
            self.assertEqual(setup.view().key, "look")
            setup.look()
            setup.look()
            self.assertEqual(setup.view().key, "fault")
        setup.start(0)
        self.assertEqual(self.key(setup), "plan")

    def test_an_old_photocraft_is_updated_on_the_way(self):
        self.patch(patch.object(photocraft_files, "find", lambda *_: photocraft_files.Found(Path("x"), (0, 19, 0))))
        setup = self.make()
        setup.start(0)
        self.key(setup)
        self.assertIn(w.NEW_PC, setup.view().lines)

    def test_nothing_is_queued_while_photocraft_comes(self):
        setup = self.make(hold=True)
        setup.start(0)
        self.key(setup)
        self.press(setup, "start")
        self.key(setup)
        self.assertEqual((self.queued(), self.wakes, bool(self.stored().made)), ([], 0, True))
        setup.scene.hold = False
        self.key(setup)
        self.key(setup)
        self.assertEqual(self.queued(), [ENGINE, *ALL])

    def test_another_way_is_the_same_question_with_less(self):
        setup = self.make()
        setup.start(0)
        self.key(setup)
        self.press(setup, "ways")
        self.assertEqual(self.press(setup, "use", "computer"), "plan_way")
        self.assertIn("164 MB to download, about a minute on a normal home line. You can try your first removal after 2 minutes.", setup.view().lines)
        self.press(setup, "start")
        self.assertEqual((self.stored().way, self.queued()), ("computer", []))

    def test_what_gets_installed_when_the_ai_is_elsewhere(self):
        """No folder is named into which nothing goes."""
        setup = self.make()
        setup.start(0)
        self.key(setup)
        self.press(setup, "ways")
        self.press(setup, "use", "paid")
        self.press(setup, "what")
        self.assertEqual([row[0] for row in setup.view().table], ["photocraft", "python"])
        [first], (checked, besides) = setup.view().lines, setup.view().below
        self.assertEqual((first, checked), (w.S["what"].lines[0], w.S["what"].below[0]))
        self.assertTrue(besides.startswith("Roodini itself is in "), "nor a sum of nothing, but where Roodini is")

    def test_the_small_window(self):
        setup = self.begin(window=False)
        setup.leave()
        small = self.make()
        small.start(0)
        self.assertEqual(self.key(small), "still")
        self.assertIn(w.KEEP["desktop"], setup_words_of(small))
        self.fails(ENGINE, "damaged")
        self.assertEqual(self.key(small), "damaged")
        self.press(small, "redo", ENGINE)
        self.everything()
        self.key(small)
        self.assertEqual(self.key(small), "here")
        small.act("close")
        self.assertIn(("close", ""), small.heard)

    def test_closing_leaves_everything_as_it_was(self):
        setup = self.make()
        setup.start(0)
        self.key(setup)
        self.press(setup, "close")
        self.assertIsNone(self.stored())


def setup_words_of(setup):
    return " ".join(setup.view().lines)


class OtherSystems(World):
    """macOS and Linux: the makers' own app is what Roodini waits for."""

    def setUp(self):
        super().setUp()
        self.facts = replace(self.facts, drives=(Drive(self.place.anchor, 400 * GB, True, True, "Macintosh HD"),))

    def test_their_app_is_found_by_itself(self):
        self.patch(patch.object(computer, "system", lambda: "comfy"))
        setup = self.make()
        setup.start(0)
        self.assertEqual(self.key(setup), "comfy_app")
        self.press(setup, "ways")
        self.key(setup)
        self.assertEqual([c[0] for c in setup.view().choices], ["theirs", "computer", "paid", "none"])
        self.press(setup, "back")
        hers = self.root / "ComfyUI"
        (hers / "venv/bin").mkdir(parents=True)
        (hers / "venv/bin/python").write_text("")
        (hers / "main.py").write_text("")
        self.theirs = [hers]
        setup._asked.clear()
        self.key(setup)
        self.assertEqual(self.key(setup), "plan")
        self.app.queue_node_install = Mock()
        self.press(setup, "start")
        self.assertEqual((self.stored().way, self.app.settings.comfy_dir), ("theirs", str(hers)))
        self.assertIn(SMALL, self.queued())

    def named_in_settings(self, disk, link=None):
        """A ComfyUI of her own on ``disk``, where 900 GB are free, or ``link`` that leads there. The disk with her own folder
        has 2 GB."""
        hers = disk / "ComfyUI"
        (hers / "venv/bin").mkdir(parents=True)
        (hers / "venv/bin/python").write_text("")
        (hers / "main.py").write_text("")
        if link:
            link.parent.mkdir()
            if sys.platform == "win32":  # Windows lets no ordinary user make another kind
                import _winapi

                _winapi.CreateJunction(str(hers), str(link))
            else:
                link.symlink_to(hers)
            hers = link
        self.app.settings.comfy_dir = str(hers)
        self.facts = replace(self.facts, drives=(replace(self.facts.drives[0], free=2 * GB),))
        for name, answer in (("system", lambda: "comfy"), ("WINDOWS", False),
                             ("free_on", lambda p: 900 * GB if Path(p) == disk or disk in Path(p).parents else 2 * GB)):
            self.patch(patch.object(computer, name, answer))
        setup = self.make()
        setup.start(0)
        self.key(setup)
        return setup, hers

    def test_hers_on_another_disk(self):
        """Every folder begins with "/" there, also one on a second disk. The room and the name are that disk's."""
        self.on_another_disk()

    def test_hers_behind_a_link_to_another_disk(self):
        self.on_another_disk(self.root / "home" / "ComfyUI")

    def on_another_disk(self, link=None):
        disk = self.root / "AI disk"
        self.patch(patch.object(computer.os.path, "ismount", lambda p: Path(p) == disk or Path(p) == Path(p).parent))
        setup, hers = self.named_in_settings(disk, link)
        self.assertEqual(self.key(setup), "plan")
        self.assertIn("AI disk", " ".join(setup.view().lines))
        self.app.queue_node_install = Mock()
        self.press(setup, "start")
        self.assertEqual((self.stored().way, self.app.settings.comfy_dir), ("theirs", str(hers)))
        self.assertEqual(self.queued(), [SMALL, PEOPLE, SELECT, CHANGE])

    def test_no_room_offers_no_place_for_an_engine(self):
        """"Choose a folder" is for Roodini's own engine, and that one is made for Windows."""
        self.patch(patch.object(computer.os.path, "ismount", lambda p: Path(p) == Path(p).parent))
        setup, _hers = self.named_in_settings(self.root / "home")
        self.assertEqual(self.key(setup), "no_room")
        self.assertEqual([b[0] for b in self.buttons(setup.view())], ["ways"])

    def test_a_mac_without_an_apple_chip(self):
        self.patch(patch.object(computer, "system", lambda: "intel_mac"))
        setup = self.make()
        setup.start(0)
        self.assertEqual(self.key(setup), "intel_mac")
        self.press(setup, "ways")
        self.assertEqual([c[0] for c in setup.view().choices], ["computer", "paid", "none"])


class Anybody(Windows):
    """A person who presses whatever is there, on a computer where everything goes wrong at random. It never ends in silence, nothing of
    hers is lost, and as soon as the world is in order again, the bright buttons lead to the end."""

    FIRST, ROUNDS = (int(os.environ.get("ROODINI_RANDOM_" + name) or usual) for name, usual in (("SEED", 0), ("EVENINGS", 6)))  # 200 before a release

    def test_random_evenings(self):
        for seed in range(self.FIRST, self.FIRST + self.ROUNDS):
            with self.subTest(seed=seed):
                try:
                    self.play(random.Random(seed), 60)
                    self.assertEqual(self.bad_views, [])
                finally:
                    self.doCleanups()
                    self.setUp()

    def test_the_power_goes_after_every_single_file(self):
        """A press writes the settings, the wish, the engine's state and the queue, one after the other. Whatever was written until the
        computer went off: the next start goes on, nothing of hers is lost, and it still gets to the end."""
        for name, pages, action, part, there in (
                ("set it up", (), "start", "", ()), ("in a folder with another engine", (), "start", "", ("old",)), ("another computer", ("ways",), "use", "computer", ALL),
                ("take a part off", (), "remove", "people", ALL), ("take all of it off", ("off",), "off_yes", "", ALL), ("repair", ("service",), "repair", "", ALL),
                ("the card once more", (), "retest", "people", ("cpu",)), ("check everything", (), "check", "", ALL)):
            for cut in range(20):
                with self.subTest(name, cut=cut):
                    whole = self.cut_off(cut, pages, action, part, there)
                self.doCleanups()
                self.setUp()
                if whole:
                    self.assertGreater(cut, 0, "a press that writes nothing")
                    break
            else:
                self.fail(f"{name}: too many files")

    def cut_off(self, cut, pages, action, part, there):
        """One press that ends before file number ``cut`` is in its place. True when it wrote fewer."""
        hers = self.comfy / "ComfyUI/models/checkpoints/hers.safetensors"
        self.app.queue_node_install = Mock()
        if there and there != ("old",):
            setup = self.begin()
            self.engine(cpu=there == ("cpu",), why="driver" if there == ("cpu",) else "", device="cpu" if there == ("cpu",) else DEVICE)
            for model in ALL if there == ALL else (SMALL,):
                self.model(model)
            self.key(setup)
            if there == ("cpu",):
                self.press(setup, "no_card")
            for model in setup.untested():
                setup.worked(model, 1.0)
        elif there:
            self.engine(build="amd")
            self.model(SMALL)
            setup = self.make()
            setup.start(0)
        else:
            setup = self.make()
            setup.start(0)
        hers.parent.mkdir(parents=True, exist_ok=True)
        hers.write_text("hers")
        setup.open(*pages)
        self.key(setup)
        real, count = os.replace, [0]

        def replace_until(src, to, *more, **k):
            count[0] += 1
            if count[0] > cut:
                raise SystemExit  # ends the thread without a word, like a process that is gone
            return real(src, to, *more, **k)

        with patch.object(os, "replace", replace_until):
            setup.act(action, part)
            end = time.monotonic() + 20
            while not setup.settle(0.05) and count[0] <= cut:  # after the cut nobody answers any more
                self.assertLess(time.monotonic(), end)
        setup.host.leave()
        setup.leave()
        self.app = self.make_app()
        self.app.queue_node_install = Mock()
        later = self.make()
        self.assertTrue(later.start(0))
        self.in_order_again(later, [])
        self.assertEqual(sum(p.is_file() and p.stat().st_size == 4 and p.read_bytes() == b"hers" for p in self.root.rglob("*")), 1, "nothing of hers is deleted")
        return count[0] <= cut

    def play(self, r, steps):
        hers = [self.root / "person" / "photo.jpg", self.comfy / "ComfyUI/models/checkpoints/hers.safetensors"]
        for path in hers:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("hers")
        self.app.queue_node_install = Mock()
        self.patch(patch.object(Setup, "_install_runtime", lambda _setup: r.choice((0, 0, 1603, 3010, "offline", "signer"))))
        said, lock = [], None
        setup = self.make()
        setup.start(0)
        self.key(setup)
        for _ in range(steps):
            what = r.random()
            if what < 0.55:
                self.somebody_presses(r, setup, said)
            elif what < 0.9:
                if lock is not None:
                    lock.close()
                    lock = None
                lock = self.the_world_turns(r, setup, said)
            elif what < 0.95:
                setup.open(r.choice(("", "", "ways", "what", "service")))
            else:  # PhotoCraft is closed and opened again
                said.append("restart")
                setup.leave()
                setup = self.make()
                setup.start(0)
            self.key(setup)
            view = setup.view()
            self.assertNotEqual(view.key if view else "", "fault", said[-6:])
            if setup.opened and not (setup.scene.busy or setup.scene.dialog):
                self.assertIsNotNone(view, ("she opened the card and nothing came", said[-6:]))
            if view and not view.main and not view.more:
                self.assertIn(view.key, ("look", "taking", "drive_gone"), said[-6:])
        if lock is not None:
            lock.close()
        self.in_order_again(setup, said)
        found = sorted(p for p in self.root.rglob("*") if p.is_file() and p.stat().st_size == 4 and p.read_bytes() == b"hers")
        self.assertEqual(len(found), 2, "nothing of hers is deleted, wherever it is kept now")

    def somebody_presses(self, r, setup, said):
        view = setup.view()
        if view is None:
            return
        can = [(b[0], view.part) for b in self.buttons(view)] + [(row[3][0], row[0]) for row in view.rows if row[3]] + [("close", "")]
        if view.choices:
            can += [("use", c[0]) for c in view.choices]
        action, part = r.choice([c for c in can if c[0] not in (*WINDOW_ACTIONS, *LESSON_ACTIONS)])
        self.chosen = str(self.root / "person")
        said.append((view.key, action, part))
        asked, before = bool(self.stored() and self.stored().made), self.everything_there_is(setup)
        setup.act(action, part)
        self.key(setup)
        after = setup.view()
        if action not in ("folder", "runtime"):  # the same folder once more is the same answer, and so is the same fault of Microsoft's installer
            self.assertTrue(self.everything_there_is(setup) != before, ("a button that does nothing", said[-4:]))
        if action in ("close", "later", "hide"):
            self.assertFalse(after and after.key == view.key, ("it does not close", said[-4:]))
        if not asked and action != "start" and not (self.stored() and self.stored().made):
            self.assertEqual(self.queued(), [], ("nobody has pressed Set it up", said[-4:]))

    def everything_there_is(self, setup):
        """All that a press can change: the screen, the wish, the queue, a page that opened, what the owner has heard."""
        path = self.base / setup_state.WISH_FILE
        return (setup.view(), setup.opened, path.stat().st_mtime_ns if path.exists() else 0, self.queued(), len(self.opened_pages), len(setup.heard))

    def the_world_turns(self, r, setup, said):
        wish, queue = self.stored(), self.queued()
        said.append(what := r.choice(("load", "load", "load", "fail", "wait", "room", "scene", "lesson", "tried")))
        if what == "room":
            self.free = r.choice((1, 12, 30, 400)) * GB
            self.facts = replace(self.facts, drives=(replace(self.facts.drives[0], free=self.free),))
        elif what == "scene":
            setup.scene.busy, setup.scene.dialog, setup.scene.own_photo = (r.random() < 0.2 for _ in range(3))
        elif what == "lesson":
            setup.lesson(r.choice(("sky", "person", "own")), r.choice(("going", "done", "skipped")))
        elif what == "tried" and setup.untested():
            setup.tried(setup.untested()[0], {"ok": r.random() < 0.8, "seconds": r.random() * 40, "why": "memory"})
        elif wish and queue and what == "fail":
            self.fails(queue[0], r.choice(list(v.HARD)))
        elif wish and queue and what == "wait":
            return self.at_work(queue[0], done=1, why=r.choice(list(v.SOFT)), until=time.time() + 9)
        elif wish and queue and what == "load":
            self.loads(queue[0], r)
        return None

    def loads(self, key, r=None):
        if key == ENGINE:
            why = r.choice(("", "", "driver", "nocard", "oldcard")) if r else ""
            self.engine(where=Path(self.stored().engine_dir), cpu=bool(why), why=why, device="cpu" if why else DEVICE, memory=r.choice((4096, 6144, 8188, 24000)) if r else 8188)
        elif key in PART_OF:
            comfy = setup_state.engine_folder(self.stored()) or self.app.settings.comfy_dir
            task = next(read_json(p) for p in (self.base / "tasks").glob("*.json") if key_of(read_json(p)) == key)
            if task["type"] == "remove":
                for f in task["files"]:
                    (Path(task["models_root"]) / f).unlink(missing_ok=True)
                self.take(key)
            elif comfy_layout(comfy) is not None:
                self.model(key, comfy=comfy)
        else:
            self.take(key)

    def in_order_again(self, setup, said):
        """Everything works from now on; she opens the card and presses what shines."""
        self.free, self.driver = 400 * GB, (999, 0)
        self.facts = replace(self.facts, drives=(replace(self.facts.drives[0], free=self.free),))
        setup.scene.busy = setup.scene.dialog = setup.scene.own_photo = False
        setup.scene.step, met = "", []
        setup._asked.clear()
        for _ in range(60):
            self.assertTrue(setup.settle(60))
            if not setup.opened:
                setup.open()
            key = self.key(setup)
            met.append(key)
            wish = self.stored()
            if key in ("ready", "ready_slow", "adopt") or (key == "ways" and wish and wish.way in v.OTHER_WAYS):
                return
            for queued in self.queued():
                if self.stored():
                    self.loads(queued)
            for model in setup.untested():
                setup.tried(model, {"ok": True, "seconds": 1, "why": ""})
            view = setup.view()
            if view is None:
                continue  # a press that had to wait was done just now, and has closed the card
            if key == "part":
                setup.act("retest" if view.part in {PART_OF[m] for m in self.stored().proven if m in PART_OF} else "again", view.part)
            elif key == "ways":
                setup.act("use", "here")
            elif view.main and view.main[0] not in ("nvidia", "browser", "storage", "open_folder", "release"):
                setup.act(view.main[0], view.part)
            elif key in ("moved", "exists"):
                setup.act("without", view.part)
            elif key == "driver":
                setup.act("no_card")
            elif key == "check":
                setup.act("stop")
            elif any(b[0] == "back" for b in view.more):
                setup.act("back")
        self.fail(f"it does not end: {met[-12:]} after {said[-12:]}")


if __name__ == "__main__":
    unittest.main()
