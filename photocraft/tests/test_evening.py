# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""A whole evening with the setup: from the question over the balloon, the person and a photo of one's own to "Roodini is ready". Once
straight, and once with each thing that can cut it off, in the middle of it.

The card, the lesson, Setup, the wish, the queue and the files are the real ones. PhotoCraft, the person, the worker and the clock are made
up: four hours pass in a few seconds, and nothing is loaded from anywhere, started or installed. The person reads the card and presses its
bright button, nothing else. However the evening goes, it ends with every part here and tried."""

import os
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_first_window  # noqa: E402
import test_setup_run  # noqa: E402
from roodini_photocraft import guide_card, setup_run  # noqa: E402
from roodini_photocraft import setup_words as w  # noqa: E402
from test_first_lesson import GOOD, PERSON, around  # noqa: E402
from test_guide_card import OK, InPhotoCraft  # noqa: E402
from test_setup_run import ALL, SMALL  # noqa: E402

from roodini import setup_state  # noqa: E402
from roodini.config import ENGINE_FOLDER, comfy_layout  # noqa: E402
from roodini.setup_plan import GB  # noqa: E402
from roodini.setup_state import ENGINE, ENGINE_LOCK, WORKER_LOCK, Wish  # noqa: E402
from roodini.shared_files import hold, read_json, write_json  # noqa: E402

LOADING, UNPACKING, TRYING = 4, 3, 1  # how many pieces the worker makes of each step
FINDS_PHOTOCRAFT = test_first_window.pf.find  # the real one: most tests say that there is none


class Worker:
    """The other process. It takes the parts in their order, one piece at each ``work``, and says what stops it as the real one does."""

    def __init__(self, evening):
        self.evening, self.lock = evening, None
        self.piece = {}  # part: the pieces that are done
        self.stopped = {}  # the reason it waits for, as the real one tells it
        self.dies = 0  # so many times it comes and is gone again without having done a thing

    @property
    def base(self):
        return self.evening.base

    def say(self, **said):
        status = read_json(self.base / "tasks-status.json")
        write_json(self.base / "tasks-status.json", {**status, "updated": self.evening.clock.time(), **said})

    def wake(self):
        if self.lock is None:
            self.say(runs=read_json(self.base / "tasks-status.json").get("runs", 0) + 1)
            if self.dies:
                self.dies -= 1
            else:
                self.lock = hold(self.base / WORKER_LOCK)

    def end(self):
        """It is gone, by itself or not: what it was at is still in the queue, and its bytes are still there."""
        if self.lock is not None:
            self.lock.close()
            self.lock = None

    def next(self):
        wish, queued = Wish.load(self.base), self.evening.queued()
        return next((key for key in wish.items() if key in queued and not setup_state.blocked(wish, key)), None) if wish and not wish.paused else None

    def work(self):
        if self.lock is None:
            return
        key = self.next()
        if key is None:
            self.say(current=None)
            self.end()
            return
        task = {"type": "setup_comfy"} if key == ENGINE else {"type": "download", "model_id": key}
        done = self.piece.get(key, 0)
        steps = [("downloading", LOADING), *([("unpacking", UNPACKING), ("trying", TRYING)] if key == ENGINE else [])]
        if self.stopped:
            self.say(current={**task, "state": "downloading", "done": done, "total": LOADING, "waiting": self.stopped})
            return
        for state, pieces in steps:
            if done < pieces:
                self.piece[key] = self.piece.get(key, 0) + 1
                self.say(current={**task, "state": state, "done": done + 1, "total": pieces, "waiting": None})
                return
            done -= pieces
        self.say(current=None)
        self.evening.engine() if key == ENGINE else self.evening.model(key)


class Evening(InPhotoCraft):
    def setUp(self):
        super().setUp()
        for module in (setup_run, setup_state, test_setup_run):
            self.patch(patch.object(module, "time", self.clock))
        self.worker = Worker(self)
        self.addCleanup(self.worker.end)
        self.app.server.ensure_task_worker = self.worker.wake
        self.app.server.send_worker_home = lambda *_a: self.worker.end() or True
        self.seen, self.serial, self.window_open, self.mended = [], 0, None, lambda: None

    # ---- time

    def passes(self, seconds=1, step=1):
        """So much time, in which everybody does what is theirs."""
        for _ in range(0, seconds, step):
            self.clock.now += step
            self.worker.work()
            for model in self.setup.untested():  # try_out, while nobody works
                self.setup.tried(model, OK)
            if self.window_open is not None:
                self.key(self.window_open)
                self.note(self.window_open.view())
            else:
                self.setup.look()
                self.settle()
                self.note(self.keeper.view if self.ws.guide is not None else None)

    def note(self, view):
        """What stands on the screen. There is always a way on: something to press, or it goes on by itself."""
        key = view.key if view is not None else ""
        if not self.seen or self.seen[-1] != key:
            self.seen.append(key)
        if view is not None:
            self.assertTrue(view.main or view.more or view.links or w.S[key].auto, f"{key}: nothing to press, and nothing goes on")
        elif self.window_open is None and self.setup.wish and self.setup.wish.made and not self.setup.wish.finished:
            self.assertTrue(self.setup.bar_line(), "neither a card nor a word on the bar")

    def finished(self):
        wish = self.setup.wish
        return bool(wish and wish.finished and all((wish.proven.get(m) or {}).get("ok") for m in wish.models if m not in wish.left_out))

    # ---- the person

    def removes(self, thing):
        """Paints over it, presses the green button, keeps the result."""
        self.paint(thing)
        self.serial += 1
        said = self.run_job(self.serial)
        self.seen += [s for s in said if s]

    def answers(self):
        """What somebody does who reads the card: the lesson as it says, and else the bright button."""
        view = self.keeper.view if self.ws.guide is not None else None
        if view is None:
            return
        task, _, step = view.key.partition(".")
        if step:
            self.tap("show") if step not in ("paint", "press", "keep", "again") else self.removes(GOOD if task == "sky" else around(PERSON["box"]))
        elif view.key == "own":
            self.tap("later")
        elif view.key != "waiting":
            self.mended()  # she has made some room, signed in, plugged it in again ...
            self.tap(view.main[0] if view.main else view.more[0][0])

    def to_the_end(self):
        """Until everything is here and tried. Then "Set up Roodini" says so."""
        for _ in range(90):
            if self.finished():
                break
            self.passes(5)
            self.answers()
        self.assertTrue(self.finished(), (self.seen, self.setup.bar_line(), self.setup.wish))
        self.passes(3)
        self.assertEqual(self.setup.wish.lesson.get("sky"), "done")
        for _ in range(4):
            self.answers()
            self.passes(1)
        guide_card.open_card(self.ws)
        self.passes(1)
        self.assertEqual((self.shown(), self.setup.bar_line(), sorted(self.setup.wish.models)), ("ready", "", sorted(ALL)))
        self.tap("close")
        self.assertEqual(self.shown(), "")

    # ---- the processes come and go

    def companion(self):
        """PhotoCraft opens with Roodini."""
        self.setup = self.service.setup = self.make(self.new_app())
        self.come()

    def new_app(self):
        app = self.make_app()
        app.server.ensure_task_worker, app.server.send_worker_home = self.worker.wake, lambda *_a: self.worker.end() or True
        self.app = app
        return app

    def photocraft_closes(self, saying=True):
        """``saying`` False: the process is gone without a word."""
        self.setup.leave() if saying else self.setup.host.leave()
        self.setup._left = True
        self.ws._drop("guide")
        self.editor.tabs[:], self.editor.active, self.editor.tool = [], None, "Move"
        self.job = {"serial": self.serial, "state": "idle", "variations": []}
        self.service.lent.use = ""

    def small_window(self):
        self.window_open = self.make(self.new_app(), window=True)
        self.window_open.start(0)

    def small_window_closes(self):
        self.window_open.leave()
        self.window_open = None

    # ---- the evening up to its middle

    def begins(self, until="balloon"):
        """Up to a moment in the middle: the balloon is not gone yet and the engine loads (balloon), the engine is being put in place
        (unpacking), the first part works and the others load (parts)."""
        self.come()
        self.passes(1)
        self.tap("start")
        self.passes(3)
        self.assertIn("downloading", str(read_json(self.base / "tasks-status.json").get("current")))
        if until == "balloon":
            return
        self.answers()
        self.wait(lambda: self.worker.piece.get(ENGINE, 0) > LOADING)
        if until == "unpacking":
            return
        self.wait(lambda: SMALL in self.setup.wish.proven)
        self.wait(lambda: self.shown() == "person.paint")
        self.answers()
        self.passes(2)

    def closes_what_she_opened(self):
        if self.shown() in ("run", "paused"):
            self.tap("close")

    def wait(self, for_it):
        for _ in range(60):
            if for_it():
                return
            self.passes(1)
        self.fail(f"it never came: {self.seen}, {self.setup.bar_line()}")


class Straight(Evening):
    def test_from_the_question_to_ready(self):
        self.begins()
        self.to_the_end()
        self.assertEqual(self.seen, ["plan", "sky.paint", "sky.working", "sky.keep", "waiting", "person.paint", "person.working", "person.keep", "own", "",
                                     "ready"])
        self.assertEqual(self.setup.wish.lesson, {"sky": "done", "person": "done", "own": "skipped"})

    def test_a_beginner_who_comes_from_the_first_window(self):
        """"Set it up" was pressed there: PhotoCraft opens with the balloon, and nobody is asked again."""
        self.small_window()
        self.window_open.scene.hold = True  # PhotoCraft's own installation comes first
        self.assertEqual(self.key(self.window_open), "plan")
        self.press(self.window_open, "start")
        self.passes(5)
        self.assertEqual(self.queued(), [], "nothing is loaded before Roodini is in its place")
        self.small_window_closes()
        self.companion()
        self.passes(2)
        self.assertEqual(self.shown(), "sky.paint")
        self.to_the_end()
        self.assertNotIn("plan", self.seen[self.seen.index("sky.paint"):])


class CutOff(Evening):
    """Every row of the plan's table "Every interruption"."""

    def test_the_question_is_closed(self):
        self.come()
        self.passes(1)
        self.tap("close")
        self.passes(5)
        self.assertEqual((self.shown(), self.queued(), self.worker.lock), ("", [], None), "nothing was begun")
        guide_card.open_card(self.ws)
        self.passes(1)
        self.assertEqual(self.shown(), "plan", "the same question again")
        self.tap("start")
        self.to_the_end()

    def test_the_first_window_is_closed_while_things_are_made_ready(self):
        """Also in the middle of PhotoCraft's own installation. The next start goes on without asking."""
        for _ in range(2):
            self.small_window()
            self.window_open.scene.hold = True
            if self.key(self.window_open) == "plan":
                self.press(self.window_open, "start")
            self.passes(2)
            self.small_window_closes()
        self.companion()
        self.passes(1)
        self.assertEqual(self.shown(), "sky.paint")
        self.to_the_end()

    def test_the_line_drops(self):
        """An amber line under the lesson. After ten minutes the card says what usually helps, to whoever opens it."""
        self.begins()
        self.worker.stopped = {"why": "network", "until": self.clock.time() + 60, "host": "github.com"}
        self.passes(3)
        self.assertEqual((self.shown(), self.keeper.view.foot[0], self.keeper.view.foot[2]), ("sky.paint", "Waiting: no internet right now", True))
        self.assertRegex(self.setup.bar_line(), "waiting")
        self.answers()
        self.passes(700, step=20)
        self.assertEqual(self.shown(), "waiting", "nobody is disturbed: it goes on by itself")
        guide_card.open_card(self.ws)
        self.passes(1)
        self.assertEqual(self.shown(), "blocked")
        self.worker.stopped = {}
        self.tap("now")
        self.closes_what_she_opened()
        self.to_the_end()

    def test_a_network_that_wants_a_sign_in(self):
        self.begins("unpacking")
        self.worker.piece[ENGINE] = 2
        self.worker.stopped = {"why": "signin", "host": "github.com"}
        self.mended = lambda: self.worker.stopped.clear()
        self.passes(2)
        self.assertEqual(self.shown(), "signin", "only she can end it, so it comes by itself")
        self.to_the_end()
        self.assertIn(setup_run.PAGES["browser"], self.opened_pages)

    def test_a_filter_that_refuses_the_address(self):
        """A school's or an office's network. She may have another one, so the card names it to whoever opens it, and goes on by itself."""
        self.begins()
        self.worker.stopped = {"why": "blocked", "host": "github.com"}
        self.passes(3)
        self.assertEqual((self.shown(), self.keeper.view.foot[2], self.setup.bar_line().split()[0]), ("sky.paint", True, "waiting"))
        self.answers()
        guide_card.open_card(self.ws)
        self.passes(1)
        self.assertEqual((self.shown(), self.keeper.view.main), ("blocked", w.S["blocked"].main))
        self.worker.stopped = {}
        self.passes(3)
        self.assertNotEqual(self.shown(), "blocked", "in another network: it goes on without a press")
        self.closes_what_she_opened()
        self.to_the_end()

    @unittest.skipUnless(sys.platform == "win32", "the window before PhotoCraft is there for Windows")
    def test_windows_installer_is_cut_off(self):
        """With the real window before PhotoCraft (first_window.py). The power goes while Windows installs PhotoCraft: at the next start it
        is not there, so it is installed again, and nobody is asked a second time."""
        here = {name: os.environ[name] for name in ("LOCALAPPDATA", "APPDATA", "USERPROFILE", "HOME")}
        before = test_first_window.Case()
        self.addCleanup(before.doCleanups)
        before.setUp()
        os.environ.update(here)  # one computer for both
        before.root, before.where, before.profile = self.root, self.root / "Roodini for PhotoCraft", self.root / "roaming" / "Roodini for PhotoCraft"
        before.mine, begun, power = self.root / "Programs" / "ArtCraft" / "PhotoCraft", threading.Event(), threading.Event()

        def installs(_msi, _log, _everyone=False):
            begun.set()
            power.wait(30)
            return 1

        def make_setup(app, _profile):
            test_first_window.FakeSetup.made.append(self.make(app, window=True))  # the made-up download looks at it there
            return test_first_window.FakeSetup.made[-1]

        def opens():
            return before.open(make_setup=make_setup)

        before.app = lambda _profile: self.new_app()
        before.system(patch.object(test_first_window.pf, "find", FINDS_PHOTOCRAFT))

        with patch.object(test_first_window.pf, "install", installs):
            window = opens()
            before.screen(window, "plan")
            window.act("start")
            self.assertTrue(begun.wait(30), (before.done, window.view()))
            window.finish(patience=0.1)
            power.set()
            before.ends(window)
        self.assertEqual((before.done, before.mine.exists()), (["copy", "load"], False))
        self.worker.end()
        window = opens()
        before.ends(window)
        window.finish()
        self.assertEqual(before.done[2:], ["load", "install", "open"], "the real download finds its file there")
        self.assertEqual(before.seen.count("plan"), 1, before.seen)
        before.doCleanups()
        self.companion()
        self.passes(2)
        self.assertEqual(self.shown(), "sky.paint")
        self.to_the_end()

    def test_photocraft_is_closed(self):
        """The small window takes over, and the worker does not even notice."""
        self.begins("parts")
        self.photocraft_closes()
        self.small_window()
        self.passes(3)
        self.assertEqual(self.window_open.view().key, "still")
        self.assertIsNotNone(self.worker.lock)
        self.small_window_closes()
        self.companion()
        self.to_the_end()

    def test_the_small_window_is_closed_too(self):
        """Everything stops with it. The next evening goes on where it was, and says so once."""
        self.begins("parts")
        self.assertEqual(self.shown(), "own")
        self.tap("later")  # else its card would say it all
        there = dict(self.worker.piece)
        self.photocraft_closes()
        self.small_window()
        self.passes(1)
        self.small_window_closes()
        self.worker.end()
        self.clock.now += 20 * 3600
        with patch.object(self.ws, "notice", wraps=self.ws.notice) as said:
            self.companion()
            self.passes(2)
        self.assertRegex(said.call_args_list[0].args[0], r"Welcome back. The setup goes on where it stopped, at \d+%.")
        self.assertEqual({k: self.worker.piece[k] for k in (ENGINE, SMALL)}, {k: there[k] for k in (ENGINE, SMALL)}, "not a byte twice")
        self.to_the_end()

    def test_a_pause_outlives_everything(self):
        self.begins("unpacking")
        guide_card.open_card(self.ws)
        self.passes(1)
        self.tap("pause")
        self.passes(30, step=10)
        self.assertEqual((self.shown(), self.worker.lock), ("paused", None))
        self.photocraft_closes()
        self.clock.now += 3600
        self.companion()
        self.passes(30, step=10)
        self.assertRegex(self.setup.bar_line(), "paused")
        self.assertIsNone(self.worker.lock, "only Go on goes on")
        guide_card.open_card(self.ws)
        self.passes(1)
        self.assertEqual(self.shown(), "paused")
        self.tap("go_on")
        self.passes(3)
        self.assertIsNotNone(self.worker.lock)
        self.closes_what_she_opened()
        self.to_the_end()

    def test_the_lid_is_closed(self):
        """Hours are gone, the connection is broken, and it goes on. She has seen nothing of it."""
        self.begins("parts")
        before = list(self.seen)
        self.clock.now += 8 * 3600
        self.worker.stopped = {"why": "network", "until": self.clock.time() + 2, "host": "huggingface.co"}
        self.passes(2)
        self.worker.stopped = {}
        self.passes(2)
        self.assertEqual([k for k in self.seen[len(before):] if k not in ("", "own", "person.keep", "waiting")], [])
        self.to_the_end()

    def test_the_power_goes(self):
        """Nobody could say goodbye, and the worker's state file is only half written: it counts as not done."""
        for ruined in (False, True):
            with self.subTest(ruined=ruined):
                self.begins()
                self.photocraft_closes(saying=False)
                self.worker.end()
                if ruined:
                    (self.base / "tasks-status.json").write_bytes(b'{"updated": 17')
                self.clock.now += 600
                self.companion()
                self.passes(2)
                self.assertEqual(self.shown(), "sky.paint", "the balloon once more: it is still in the sky")
                self.to_the_end()
            self.doCleanups()
            self.setUp()

    def test_the_power_goes_while_the_engine_is_put_in_place(self):
        """The half folder goes and the step begins anew. The archive is still there."""
        self.begins("unpacking")
        (self.place / ".unpacking").mkdir(parents=True, exist_ok=True)
        self.photocraft_closes(saying=False)
        self.worker.end()
        self.worker.piece[ENGINE] = LOADING
        self.companion()
        self.passes(1)
        self.assertRegex(self.setup.bar_line(), "setting up")
        self.to_the_end()

    def test_the_drive_is_full(self):
        self.begins("parts")
        self.free, self.worker.stopped = GB, {"why": "disk"}

        def room():
            self.free = 400 * GB
            self.worker.stopped = {}

        self.mended = room
        self.passes(2)
        self.assertEqual(self.shown(), "room")
        self.assertEqual(self.setup.bar_line(), "needs you")
        self.to_the_end()

    def test_another_program_holds_a_file(self):
        self.begins()
        self.worker.stopped = {"why": "held", "detail": "torch_cuda.dll"}
        self.passes(2)
        self.assertEqual((self.shown(), self.keeper.view.foot[0]), ("sky.paint", "Waiting: another program is holding a file"))
        self.worker.stopped = {}
        self.to_the_end()

    def test_the_engines_drive_is_gone(self):
        self.begins("unpacking")
        self.worker.stopped = {"why": "drive", "detail": self.place.anchor}
        self.mended = lambda: self.worker.stopped.clear()
        self.passes(2)
        self.assertEqual(self.shown(), "drive_gone")
        self.worker.stopped = {}
        self.passes(3)
        self.assertNotEqual(self.shown(), "drive_gone", "connected again: it goes on without a press")
        self.to_the_end()

    def test_a_virus_scanner_takes_the_engine(self):
        self.begins("parts")
        python = self.comfy / "python_embeded" / "python.exe"
        python.unlink()
        self.mended = lambda: self.worker.piece.pop(ENGINE, None)
        self.passes(3)
        self.assertEqual(self.shown(), "taken")
        self.assertEqual(self.keeper.view.main[1], "Put it back")
        self.to_the_end()
        self.assertTrue(python.exists())

    def test_the_worker_dies(self):
        """Once, and nobody notices. Again and again without a byte, and a card says so."""
        self.begins()
        self.worker.end()
        self.passes(2)
        self.assertIsNotNone(self.worker.lock)
        self.answers()
        self.worker.end()
        self.worker.dies = 100
        self.mended = lambda: setattr(self.worker, "dies", 0)
        self.passes(150, step=10)
        self.assertEqual((self.shown(), self.setup.bar_line()), ("unknown", "needs you"))
        self.to_the_end()

    def test_roodini_is_updated(self):
        """The worker goes home, and the new version makes the queue from the wish: old addresses are nobody's business."""
        self.begins("parts")
        self.photocraft_closes()
        self.worker.end()
        for path in (self.base / "tasks").glob("*.json"):
            write_json(path, {**read_json(path), "url": "https://example.invalid/old"})
        wish = self.stored()
        wish.models.insert(1, "a-part-of-the-version-before")
        wish.save(self.base)
        self.companion()
        self.passes(2)
        self.assertEqual([task for task in map(read_json, (self.base / "tasks").glob("*.json")) if "url" in task], [])
        self.to_the_end()

    def test_photocraft_updates_itself(self):
        """It comes back without Roodini. The small window is there, and one button opens it the right way."""
        self.begins()
        self.photocraft_closes(saying=False)
        self.small_window()
        self.passes(2)
        view = self.window_open.view()
        self.assertEqual((view.key, view.main), ("still", ("photocraft", "Open PhotoCraft")))
        self.small_window_closes()
        self.companion()
        self.to_the_end()

    def test_gimps_roodini_is_at_the_same_engine(self):
        self.begins()
        self.place.mkdir(parents=True, exist_ok=True)
        lock = hold(self.place / ENGINE_LOCK)
        self.addCleanup(lock.close)
        self.worker.stopped = {"why": "other", "detail": str(self.place)}
        self.passes(2)
        self.assertEqual(self.keeper.view.foot[0], "Waiting: another Roodini is setting up the AI")
        self.answers()
        guide_card.open_card(self.ws)
        self.passes(1)
        self.assertEqual(self.shown(), "other")
        self.tap("hide")
        lock.close()
        self.engine()  # it is done, and this one finds it ready
        self.worker.stopped = {}
        self.passes(2)
        self.assertNotIn(ENGINE, self.queued())
        self.to_the_end()

    def test_a_working_engine_is_repaired(self):
        self.begins("parts")
        self.to_the_end()
        guide_card.open_card(self.ws)
        self.passes(1)
        self.tap("service")
        self.worker.piece.clear()
        self.tap("repair")
        self.passes(3)
        self.assertEqual(self.shown(), "run")
        self.assertIsNotNone(comfy_layout(self.place / ENGINE_FOLDER), "the old one works until its successor is here")
        self.photocraft_closes(saying=False)
        self.worker.end()
        self.companion()
        self.passes(2)
        self.to_the_end()


if __name__ == "__main__":
    unittest.main()
