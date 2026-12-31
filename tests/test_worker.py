# SPDX-License-Identifier: Apache-2.0
"""The task worker (supervisor.TaskWorker, run_tasks_only) and the engine's process, which does no tasks any more: what
runs next, what is refused, one worker at a time, how it goes home, and that nothing it started outlives it."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.request import urlopen

from roodini import catalog, comfy_setup, downloads, setup_state, supervisor
from roodini.config import ENGINE_FOLDER, Settings
from roodini.setup_state import ENGINE, IF_MISSING, Wish, press, task_for
from roodini.shared_files import held, hold, read_json, write_json
from roodini.supervisor import Awake, TaskWorker, WorkerCaller
from tests import setup_world
from tests.setup_world import DREAM, LAMA, MB, MODELS, ROREM, SELECT, Line, Stage, finished, make_stock

HIDDEN = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
REAL_SLEEP = time.sleep


def setUpModule():
    global STOCK, _folder
    _folder = tempfile.TemporaryDirectory()
    STOCK = make_stock(Path(_folder.name) / "stock")


def tearDownModule():
    _folder.cleanup()


def wait_for(case, reached, limit=60.0):
    end = time.monotonic() + limit
    while not reached():
        case.assertLess(time.monotonic(), end, "never happened")
        REAL_SLEEP(0.02)


class WorkerCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.base = self.root / "roodini"
        (self.base / "tasks").mkdir(parents=True)
        self.log = supervisor.Logger(self.base / "roodini.log", "test")

    def worker(self, **facts):
        return TaskWorker(self.base, self.base / "config.json", self.log, **facts)

    def queue(self, name, **task):
        write_json(self.base / "tasks" / f"{name}.json", {"id": name, **task})

    def names(self):
        return sorted(p.name for p in (self.base / "tasks").iterdir())

    def wait_for(self, reached):
        wait_for(self, reached)


class WhatRunsNext(WorkerCase):
    def setUp(self):
        super().setUp()
        self.place = self.root / "engine"
        self.place.mkdir()
        self.wish = Wish(made=100.0, engine_dir=str(self.place), build="nvidia", models=[LAMA, SELECT, ROREM])
        for key in self.wish.items():
            task = task_for(self.wish, key)
            write_json(self.base / "tasks" / f"{task['id']}.json", task)
        self.host = hold(self.base / setup_state.HOST_LOCK)
        self.addCleanup(self.host.close)

    def engine(self, **more):
        for name in ("python_embeded/python.exe", "ComfyUI/main.py"):
            path = self.place / ENGINE_FOLDER / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")
        comfy_setup.set_engine(self.place, folder=ENGINE_FOLDER, step="done", **more)

    def next_ones(self):
        self.wish.save(self.base)
        return [setup_state.key_of(read_json(p)) for p in self.worker().pending()]

    def test_hers_then_first_then_the_wish(self):
        self.assertEqual(self.next_ones(), [ENGINE])  # no model before the engine has proven itself
        self.engine()
        self.assertEqual(self.next_ones(), [ENGINE, LAMA, SELECT, ROREM])
        self.queue("999-download", type="download", model_id=DREAM)
        self.queue("998-remove", type="remove", model_id="old")
        self.wish.first = ROREM
        self.assertEqual(self.next_ones(), ["old", DREAM, ROREM, ENGINE, LAMA, SELECT])

    def test_nothing_of_the_setup_while_it_is_paused_or_not_shown_or_not_asked_for(self):
        self.engine()
        self.queue("999-download", type="download", model_id=DREAM)
        self.wish.paused = True
        self.assertEqual(self.next_ones(), [DREAM])
        self.wish.paused, self.wish.made = False, 0.0
        self.assertEqual(self.next_ones(), [DREAM])
        self.wish.made = 100.0
        self.host.close()
        self.assertEqual(self.next_ones(), [DREAM])
        with mock.patch.object(setup_state, "WORK_WITHOUT_WINDOW", True):  # the artist's choice
            self.assertEqual(self.next_ones(), [DREAM, ENGINE, LAMA, SELECT, ROREM])

    def test_without_a_card_only_the_small_part_until_she_has_said_how_to_go_on(self):
        self.engine(cpu=True, why="nocard")
        self.assertEqual(self.next_ones(), [ENGINE, LAMA])
        self.engine(cpu=True, why="driver")
        self.assertEqual(self.next_ones(), [ENGINE, LAMA, SELECT, ROREM])

    def test_hers_waits_only_for_an_engine_that_is_still_being_put_in_place(self):
        write_json(self.base / "config.json", {"comfy_dir": str(self.place / ENGINE_FOLDER)})
        comfy_setup.set_engine(self.place, folder=ENGINE_FOLDER, step="unpacking")
        self.wish.models = []
        self.queue("999-download", type="download", model_id=DREAM)
        self.queue("998-remove", type="remove", model_id="old")
        self.assertEqual(self.next_ones(), ["old", ENGINE])
        self.engine()
        self.assertEqual(self.next_ones(), ["old", DREAM, ENGINE])

    def test_nothing_at_all_when_it_is_sent_home(self):
        self.engine()
        (self.base / "tasks/quit").write_text("", encoding="utf-8")
        self.assertEqual(self.next_ones(), [])

    def test_a_look_reads_no_file_twice(self):
        self.engine()
        self.wish.save(self.base)
        worker = self.worker()
        self.assertEqual(len(worker.pending()), 4)
        with mock.patch.object(supervisor, "read_json", side_effect=AssertionError("read again")):
            self.assertEqual(len(worker.pending()), 4)


class WhatIsRefused(unittest.TestCase):
    """A task of the setup names only its part. What else stands in it is not looked at, and one that names nothing that is
    wanted is thrown out."""

    def stage(self, **facts):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Stage(self, STOCK, Path(folder.name), **facts)

    def test_a_forged_task_leads_nowhere_else(self):
        s = self.stage(own=False, models=[LAMA])
        evil = s.base.parent / "evil"
        s.queue({
            **task_for(s.wish, LAMA), "models_root": str(evil), "comfy_dir": str(evil), "install_dir": str(evil), "use_token": True,
            "files": [{"url": s.line.url + ROREM, "dest": "../../evil.safetensors", "sha256": None}],
        })
        with mock.patch.object(TaskWorker, "_token", side_effect=AssertionError("nobody here needs the key")):
            s.until(finished)
        self.assertFalse(evil.exists())
        self.assertEqual(s.line.sent, s.world.facts[LAMA][0])
        self.assertTrue((s.models / f"checkpoints/{LAMA}.safetensors").is_file())

    def test_a_forged_engine_goes_where_the_wish_says(self):
        s = self.stage(models=[])
        evil = s.base.parent / "evil"
        s.queue({**task_for(s.wish, ENGINE), "install_dir": str(evil), "cpu": True, "amd": True})
        s.until(finished)
        self.assertFalse(evil.exists())
        self.assertEqual(s.world.tests, [False])

    def test_what_nobody_wants_is_thrown_out(self):
        s = self.stage(own=False, models=[LAMA])
        s.queue({"id": "1-x", "plan": True, "type": "download", "model_id": ROREM})
        s.queue({"id": "2-x", "plan": True, "type": "install_nodes", "model_id": LAMA, "nodes": []})
        s.queue({"id": "3-x", "plan": True, "type": "setup_comfy"})
        s.start()  # the worker alone: a window would have tidied the queue already
        wait_for(self, lambda: len(s.status().get("history") or []) == 3)
        said = {h["task_id"]: (h["state"], h["message"]) for h in s.status()["history"]}
        self.assertEqual({said[i] for i in ("1-x", "2-x", "3-x")}, {("cancelled", "not a part of the setup")})
        self.assertEqual(s.line.seen, [])
        s.until(finished)
        self.assertEqual(s.line.sent, s.world.facts[LAMA][0])

    def test_a_build_and_a_folder_that_make_no_sense(self):
        for changes in ({"build": "https://evil.example/x.7z"}, {"engine_dir": "engine"}):
            with self.subTest(changes):
                s = self.stage(models=[])
                for name, value in changes.items():
                    setattr(s.wish, name, value)
                s.wish.save(s.base)
                items = s.until(lambda i: i[ENGINE].state == "failed")
                self.assertEqual(s.line.seen, [])
                self.assertTrue(items[ENGINE].detail)

    def test_her_own_task_is_still_checked_as_before(self):
        s = self.stage(own=False, models=[LAMA])
        s.until(finished)
        for change in ({"models_root": str(s.base)}, {"files": [{"url": "https://evil.example/x", "dest": "x.pt"}]}):
            s.queue({**s.world.download_task(ROREM, s.models, task_id="9-forged"), **change})
            wait_for(self, lambda: any(h["task_id"] == "9-forged" for h in s.status()["history"]))
            last = s.status()["history"][0]
            self.assertEqual((last["task_id"], last["state"]), ("9-forged", "error"))
            s.worker.status["history"].clear()
        self.assertEqual(s.line.sent, s.world.facts[LAMA][0])


class WhatIsHers(unittest.TestCase):
    """The setup never takes a file of the person's away, not even one that has the name of a model's file."""

    def stage(self, **facts):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Stage(self, STOCK, Path(folder.name), **facts)

    def test_nor_does_manage_models(self):
        s = self.stage(own=False, models=[LAMA])
        s.until(finished)
        hers = s.models.joinpath(*s.world.entry(ROREM).files[0].dest.split("/"))
        hers.parent.mkdir(parents=True, exist_ok=True)
        hers.write_bytes(b"her own model")
        s.queue(s.world.download_task(ROREM, s.models, task_id="9-hers"))
        wait_for(self, lambda: any(h["task_id"] == "9-hers" for h in s.status()["history"]))
        last = s.status()["history"][0]
        self.assertEqual((last["state"], last["code"]), ("error", "exists"))
        self.assertIn(f"{hers.name} is already in", last["message"])
        self.assertEqual(hers.read_bytes(), b"her own model")

    def test_a_file_with_the_same_name_stays_and_is_named(self):
        s = self.stage(own=False, models=[LAMA])
        hers = s.models / f"checkpoints/{LAMA}.safetensors"
        hers.parent.mkdir(parents=True, exist_ok=True)
        hers.write_bytes(b"her own model")
        items = s.until(lambda i: i[LAMA].state == "failed")
        self.assertEqual((items[LAMA].why, hers.read_bytes(), s.line.seen), ("exists", b"her own model", []))
        self.assertIn(hers.name, items[LAMA].detail)
        hers.rename(hers.with_name("mine.safetensors"))
        press(s.wish, s.base, LAMA)
        s.until(finished)
        self.assertTrue(hers.with_name("mine.safetensors").is_file())

    def test_also_one_that_another_model_may_have_brought(self):
        s = self.stage(own=False, models=[ROREM])
        clip = catalog.FileSpec("clip1", s.line.url + LAMA, "clip/clip_l.safetensors", *s.world.facts[LAMA], optional=True)
        for entry in s.world.entries:
            if entry.id == ROREM:
                object.__setattr__(entry, "files", (*entry.files, clip))
        hers = s.models / clip.dest
        hers.parent.mkdir(parents=True)
        hers.write_bytes(b"another one")
        items = s.until(lambda i: i[ROREM].state == "failed")
        self.assertEqual((items[ROREM].why, hers.read_bytes(), s.line.seen), ("exists", b"another one", []), "said before gigabytes are loaded")
        hers.write_bytes((STOCK / LAMA).read_bytes())  # the right one, whoever brought it
        came = hers.stat().st_mtime_ns
        press(s.wish, s.base, ROREM)
        s.until(finished)
        self.assertEqual(hers.stat().st_mtime_ns, came)


class AnotherChoice(unittest.TestCase):
    """What the running task was begun for can change under it."""

    def stage(self, **facts):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Stage(self, STOCK, Path(folder.name), **facts)

    def test_the_drive_went_and_she_chose_another_one(self):
        s, gone = self.stage(models=[LAMA], rate=1), []
        old, new = s.place, s.place.with_name("another drive")
        with mock.patch.object(downloads, "drive_gone", side_effect=lambda p: bool(gone) and str(p).startswith(str(old))):
            s.until(lambda i: s.current().get("done", 0) > 0.3 * MB)
            gone.append(1)
            s.line.down = True
            s.until(lambda i: (s.current().get("waiting") or {}).get("why") == "drive")
            s.line.down, s.line.rate = False, 200 * MB
            s.wish = Wish(made=s.wish.made + 1, engine_dir=str(new), build="nvidia", models=[LAMA])
            s.wish.save(s.base)
            s.comfy = new / ENGINE_FOLDER
            s.until(finished)
        self.assertTrue((new / ENGINE_FOLDER / "ComfyUI/main.py").is_file())
        self.assertFalse((old / ENGINE_FOLDER).exists())

    def test_another_build_while_the_engine_loads(self):
        s = self.stage(models=[], rate=1)
        s.until(lambda i: s.current().get("done", 0) > 0.3 * MB)
        with mock.patch.object(comfy_setup, "set_up_engine", side_effect=comfy_setup.set_up_engine) as again:
            s.wish.build = "cu126"
            s.wish.save(s.base)
            wait_for(self, lambda: again.call_count == 1)
            s.line.rate = 200 * MB
            s.until(finished)

    def test_another_roodini_replaces_the_engine_while_a_model_loads(self):
        # It moves the models out of the old engine, and cannot as long as this worker has a file in there open.
        for whose in ("plan", "hers"):
            with self.subTest(whose):
                s = self.stage(models=[ROREM] if whose == "plan" else [], rate=2)
                s.until(lambda i: i[ENGINE].state == "done")
                if whose == "hers":
                    s.queue(s.world.download_task(ROREM, s.models, task_id="1-hers"))
                part = s.models / f"checkpoints/{ROREM}.safetensors.part"
                wait_for(self, lambda s=s, part=part: s.look() and s.current().get("model_id") == ROREM and part.exists()
                         and part.stat().st_size > 0.3 * MB)
                comfy_setup.set_engine(s.place, step="unpacking")
                wait_for(self, lambda s=s: not s.current())
                self.assertTrue(part.is_file(), "it gave way in the middle of it")
                s.models.rename(s.models.with_name("kept"))
                REAL_SLEEP(0.6)
                self.assertEqual(s.current(), {})
                s.models.with_name("kept").rename(s.models)
                sent, s.line.rate = s.line.sent, 200 * MB
                comfy_setup.set_engine(s.place, step="done")
                wait_for(self, lambda s=s: (s.models / f"checkpoints/{ROREM}.safetensors").is_file())
                self.assertLess(s.line.sent - sent, s.world.facts[ROREM][0] - 0.2 * MB)  # it goes on where it was

    def test_a_pause_in_the_wish_is_felt_within_half_a_second(self):
        s, took = self.stage(own=False, models=[ROREM], rate=1.5), []
        while not took or (min(took) >= 0.5 and len(took) < 3):  # this computer may be busy for a moment
            s.wish.paused = False
            s.wish.save(s.base)
            s.until(lambda i: i[ROREM].state == "running" and i[ROREM].here > 0)
            s.wish.paused = True
            s.wish.save(s.base)
            began = time.monotonic()
            wait_for(self, lambda: not s.current())
            took.append(time.monotonic() - began)
        self.assertLess(min(took), 0.5)


class WhatIsRemembered(WorkerCase):
    def test_the_last_word_and_the_history_outlive_the_worker(self):
        write_json(self.base / "tasks-status.json", {
            "worker_pid": 1, "current": {"type": "download"}, "history": [{"state": "done", "model_id": "a"}] * 40,
            "results": {"a": {"state": "error", "code": "hash", "finished": 5.0}}, "runs": 3,
        })
        worker = self.worker()
        self.assertEqual((worker.status["current"], len(worker.status["history"])), (None, 30))
        self.assertEqual(worker.status["results"]["a"]["code"], "hash")
        self.assertNotIn("worker_pid", worker.status)  # the lock tells whether one runs
        worker.start()
        self.addCleanup(worker.stop)
        self.assertEqual(read_json(self.base / "tasks-status.json")["runs"], 4)
        worker.go_home()
        self.assertFalse(worker.alive())

    def test_a_ruined_status_is_an_empty_one(self):
        for text in ("{", "[]", '{"history": 5, "results": [], "runs": "x"}', '{"history": ["x"], "results": {"a": 1}}'):
            (self.base / "tasks-status.json").write_text(text, encoding="utf-8")
            with self.subTest(text):
                worker = self.worker()
                self.assertEqual((worker.status["history"], worker.status["results"]), ([], {}))

    def test_numbers_are_written_twice_a_second_and_news_at_once(self):
        worker, written = self.worker(), []
        with mock.patch.object(supervisor, "write_json", side_effect=lambda _p, data, **_k: written.append(json.dumps(data))), \
                mock.patch.object(supervisor.time, "monotonic", return_value=1000.0):
            worker._set_current(state="downloading", done=0)
            for done in range(200):
                worker._set_current(state="downloading", done=done, speed=1.0 * done)
            self.assertEqual(len(written), 1)
            worker._set_current(state="verifying", done=200)
            self.assertEqual(len(written), 2)
            worker._wait("network", until=5, host="x")
            worker._wait()
            worker._wait()
            self.assertEqual(len(written), 4)

    def test_a_download_for_another_comfyui_is_no_answer_to_the_wish(self):
        # Until the setup's own engine works, the tools and Manage models go on with the one that was in use.
        place = self.root / "engine"
        Wish(made=100.0, engine_dir=str(place), models=["a"]).save(self.base)
        worker = self.worker()
        for root, counts in ((self.root / "previous/models", False), (place / ENGINE_FOLDER / "ComfyUI/models", True)):
            task = {"id": "1", "type": "download", "model_id": "a", "models_root": str(root)}
            worker._finish(task, "error", "no", code="hash")
            self.assertEqual("a" in worker.status["results"], counts)
            self.assertEqual(worker.status["history"][0]["state"], "error")  # Manage models tells it either way
        worker._finish({"id": "2", "type": "download", "model_id": "b", "models_root": "\0"}, "error")
        self.assertNotIn("b", worker.status["results"])

    def test_nobody_waits_for_a_write_that_waits(self):
        worker, begun, go_on = self.worker(), threading.Event(), threading.Event()

        def write(*_a, **_k):  # Windows refuses it for a second, while somebody reads the old one
            begun.set()
            go_on.wait(30)

        with mock.patch.object(supervisor, "write_json", write):
            writer = threading.Thread(target=worker._set_current, kwargs={"state": "downloading"}, daemon=True)
            writer.start()
            begun.wait(30)
            asker = threading.Thread(target=worker.busy, daemon=True)
            asker.start()
            asker.join(10)
            self.assertFalse(asker.is_alive())
            go_on.set()
            writer.join(30)

    def test_settings_that_are_being_replaced_are_read_again(self):
        write_json(self.base / "config.json", {"comfy_dir": "C:/her ComfyUI"})
        real, refused = Path.read_text, []

        def read(path, *a, **k):
            if path.name == "config.json" and len(refused) < 3:
                refused.append(1)
                raise PermissionError(13, "in use")
            return real(path, *a, **k)

        with mock.patch.object(Path, "read_text", read):
            self.assertEqual(self.worker()._comfy_dir(), "C:/her ComfyUI")
        self.assertNotEqual(Settings().comfy_dir, "C:/her ComfyUI")

    def test_a_status_that_cannot_be_written_stops_nothing(self):
        worker = self.worker()
        with mock.patch.object(supervisor, "write_json", side_effect=OSError(28, "No space left")):
            worker._set_current(state="downloading")
            worker._finish({"id": "1", "type": "download", "model_id": "a"}, "done")
        self.assertEqual(worker.status["results"]["a"]["state"], "done")


class Troubles(WorkerCase):
    """What must not stop the worker for good."""

    def run_worker(self, **facts):
        worker = self.worker(**facts)
        self.addCleanup(worker.stop)
        worker.start()
        return worker

    def history(self):
        return {h["task_id"]: h for h in read_json(self.base / "tasks-status.json").get("history") or []}

    def test_an_error_of_any_kind_is_the_tasks_last_word(self):
        errors = {"1-a": RuntimeError("boom"), "2-b": PermissionError(13, "in use"), "3-c": comfy_setup.StepError("sac", "blocked"),
                  "4-d": downloads.DownloadError("hash", "wrong"), "5-e": KeyError("files"), "6-f": comfy_setup.SetupError("no")}
        for name in errors:
            self.queue(name, type="download", model_id=name)

        def fails(_worker, task):
            raise errors[task["id"]]

        with mock.patch.object(TaskWorker, "_download", fails):
            self.run_worker()
            self.wait_for(lambda: len(self.history()) == len(errors))
        self.assertEqual({k: (h["state"], h.get("code", "")) for k, h in self.history().items()}, {
            "1-a": ("error", ""), "2-b": ("error", "held"), "3-c": ("error", "sac"), "4-d": ("error", "hash"),
            "5-e": ("error", ""), "6-f": ("error", "setup")})
        self.assertIn("RuntimeError: boom", self.history()["1-a"]["message"])
        self.wait_for(lambda: self.names() == [])

    def test_a_file_that_says_nothing_is_no_end(self):
        (self.base / "tasks/1-broken.json").write_text("{", encoding="utf-8")
        self.queue("2-unknown", type="format_drive")
        self.queue("3-fine", type="download", model_id="x")
        with mock.patch.object(TaskWorker, "_download", lambda w, task: w._finish(task, "done")):
            self.run_worker()
            self.wait_for(lambda: "3-fine" in self.history())
        self.assertIn("unknown task type", self.history()["2-unknown"]["message"])
        self.assertEqual(self.names(), [])

    def test_a_queue_that_cannot_be_read_for_a_moment(self):
        real, bad = TaskWorker.pending, [True] * 3

        def pending(worker):
            if bad:
                bad.pop()
                raise OSError(5, "the drive is asleep")
            return real(worker)

        self.queue("1-fine", type="download", model_id="x")
        with mock.patch.object(TaskWorker, "pending", pending), \
                mock.patch.object(TaskWorker, "_download", lambda w, task: w._finish(task, "done")):
            self.run_worker()
            self.wait_for(lambda: "1-fine" in self.history())

    def test_one_that_cannot_be_put_back_at_once_is_put_back_later(self):
        self.queue("1-hers", type="download", model_id="x")
        real, tried, ran = supervisor.move, [], []

        def move(src, dst, tries=40):
            tried.append(src)
            if len(tried) == 1:
                raise PermissionError(5, "in use")
            real(src, dst)

        def download(worker, task):
            ran.append(task["id"])
            if len(ran) == 1:
                worker._back = True
                raise downloads.DownloadError("cancelled", "stepped back")
            worker._finish(task, "done")

        with mock.patch.object(supervisor, "move", move), mock.patch.object(TaskWorker, "_download", download):
            worker = self.run_worker()
            self.wait_for(lambda: "1-hers" in self.history())
        self.assertEqual((ran, self.history()["1-hers"]["state"], len(self.history())), (["1-hers"] * 2, "done", 1))
        self.assertFalse(worker.busy())

    def test_a_preview_whose_address_is_blocked_does_not_keep_its_model_waiting(self):
        folder, blocked = tempfile.TemporaryDirectory(), Line(STOCK)
        self.addCleanup(folder.cleanup)
        self.addCleanup(blocked.close)
        blocked.down = True
        s = Stage(self, STOCK, Path(folder.name), own=False, models=[LAMA])
        entry = s.world.entry(LAMA)
        small = catalog.FileSpec(catalog.PREVIEW_ROLE, blocked.url + SELECT, "vae_approx/small.pth", *s.world.facts[SELECT], optional=True)
        object.__setattr__(entry, "files", (small, *entry.files))
        with mock.patch.object(TaskWorker, "PAUSES", (0.01, 5.0)):  # the first wait that is worth a word
            s.start()
            wait_for(self, lambda: s.look()[LAMA].state == "done" and s.status()["history"], 20)
        self.assertEqual((s.status()["history"][0]["state"], (s.models / small.dest).exists()), ("done", False))

    def test_a_part_that_has_no_folder_to_go_to(self):
        """Its files would come into whatever folder this process was started in."""
        Settings(comfy_dir="").save(self.base / "config.json")
        with self.assertRaisesRegex(ValueError, "no ComfyUI folder is set"):
            self.worker()._files_of_part(LAMA)

    def test_a_model_that_the_engine_holds_a_moment_longer_is_removed(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        s = Stage(self, STOCK, Path(folder.name), own=False, models=[LAMA])
        s.until(finished)
        file = f"checkpoints/{LAMA}.safetensors"
        patient = mock.patch.object(downloads, "HELD_FOR", 30.0)  # until the answer is there: the worker may be between two looks
        patient.start()
        self.addCleanup(patient.stop)
        with open(s.models / file, "rb"):
            s.queue({"id": "1-hers", "type": "remove", "model_id": LAMA, "models_root": str(s.models), "files": [file]})
            REAL_SLEEP(1.5)
        wait_for(self, lambda: s.status()["history"][0]["task_id"] == "1-hers")
        self.assertEqual((s.status()["history"][0]["state"], (s.models / file).exists()), ("done", False))

    def test_what_a_killed_worker_was_at_is_the_first_again(self):
        write_json(self.base / "tasks/1-hers.running.json", {"id": "1-hers", "type": "download", "model_id": "x"})
        self.queue("2-hers", type="download", model_id="y")
        with mock.patch.object(TaskWorker, "_download", lambda w, task: w._finish(task, "done")):
            self.run_worker()
            self.wait_for(lambda: len(self.history()) == 2)
        self.assertEqual(list(self.history()), ["2-hers", "1-hers"])  # the newest one stands first

    def test_a_part_that_is_there_when_its_turn_comes_is_not_done_twice(self):
        # Two looks fell into the moment between two names, or a worker was killed between its last byte and its word.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        s = Stage(self, STOCK, Path(folder.name), models=[LAMA])
        s.until(finished)
        tests, asked = len(s.world.tests), len(s.line.seen)
        for key in (ENGINE, LAMA):
            s.queue({**task_for(s.wish, key), IF_MISSING: True})
        wait_for(self, lambda: not list((s.base / "tasks").glob("*.json")))
        self.assertEqual((s.order(), len(s.world.tests), len(s.line.seen)), ([ENGINE, LAMA], tests, asked))
        s.queue(task_for(s.wish, ENGINE))  # Check everything: somebody asked for it
        wait_for(self, lambda: len(s.world.tests) == tests + 1 and len(s.order()) == 3)

    def test_a_task_that_cannot_be_read_when_it_begins(self):
        self.queue("1-hers", type="download", model_id="x")
        real = supervisor.read_json

        def read(path, *a, **k):  # a virus scanner looks at it, now that it has a new name
            return {} if path.name.endswith(setup_state.RUNNING) else real(path, *a, **k)

        with mock.patch.object(supervisor, "read_json", read), \
                mock.patch.object(TaskWorker, "_download", lambda w, task: w._finish(task, "done", task["model_id"])):
            self.run_worker()
            self.wait_for(lambda: "1-hers" in self.history())
        self.assertEqual(self.history()["1-hers"]["message"], "x")

    def test_stop_is_the_persons_word(self):
        self.queue("1-hers", type="download", model_id="x")

        def download(worker, _task):
            while not worker.cancel_requested():
                REAL_SLEEP(0.01)
            raise downloads.DownloadError("cancelled", "download cancelled")

        with mock.patch.object(TaskWorker, "_download", download):
            worker = self.run_worker()
            self.wait_for(lambda: worker.status["current"] is None and self.names() == ["1-hers.running.json"])
            (self.base / "tasks/cancel").write_text("", encoding="utf-8")
            self.wait_for(lambda: self.names() == [])
        self.assertEqual(self.history()["1-hers"]["state"], "cancelled")


class Programs(WorkerCase):
    SLEEPER = [sys.executable, "-B", "-c", "import time; print('here', flush=True); time.sleep(60)"]

    def test_run_through_it_like_subprocess_run(self):
        worker = self.worker()
        done = worker._runner([sys.executable, "-B", "-c", "print('ł'); raise SystemExit(3)"], capture_output=True, text=True,
                              encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        self.assertEqual((done.returncode, done.stdout.strip()), (3, "ł"))
        with self.assertRaises(subprocess.TimeoutExpired):
            worker._runner(self.SLEEPER, capture_output=True, timeout=0.5)
        self.assertIsNotNone(worker._children[-1][0].poll())

    def test_nothing_of_a_task_runs_on_after_it(self):
        worker = self.worker()
        child = worker._popen(self.SLEEPER, stdout=subprocess.PIPE)
        self.assertIn(b"here", child.stdout.readline())
        worker._end_children()
        self.assertIsNotNone(child.poll())
        child.stdout.close()

    @unittest.skipUnless(os.name == "nt", "a job object is Windows' own")
    def test_nor_after_a_worker_that_is_killed(self):
        code = ("import sys, time; sys.path[:0] = sys.argv[1:2]\n"
                "from pathlib import Path; from roodini import supervisor\n"
                "base = Path(sys.argv[2])\n"
                "w = supervisor.TaskWorker(base, base / 'config.json', supervisor.Logger(base / 'l.txt', 'w'))\n"
                "print(w._popen([sys.executable, '-c', 'import time; time.sleep(60)']).pid, flush=True); time.sleep(60)")
        worker = subprocess.Popen([sys.executable, "-B", "-c", code, str(Path(supervisor.__file__).parents[1]), str(self.base)],
                                  stdout=subprocess.PIPE, text=True, **HIDDEN)
        self.addCleanup(worker.stdout.close)
        self.addCleanup(worker.wait, 10)
        self.addCleanup(worker.kill)
        pid = int(worker.stdout.readline())
        self.assertTrue(supervisor.pid_alive(pid))
        worker.kill()
        self.wait_for(lambda: not supervisor.pid_alive(pid))

    @unittest.skipUnless(os.name == "nt", "Windows' own words for it")
    def test_they_have_no_window_and_let_the_person_go_first(self):
        with mock.patch.object(supervisor.subprocess, "Popen") as popen, \
                mock.patch.object(supervisor, "_job_object_for_child", return_value=None):
            self.worker()._popen(["x"], cwd="c", creationflags=0x200)
        flags = popen.call_args.kwargs["creationflags"]
        self.assertEqual(flags, 0x200 | subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)


class WhosePort(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "only Windows is asked")
    def test_which_ports_a_program_listens_on(self):
        me = supervisor._program_of(os.getpid())
        with setup_world.socket.socket() as mine:
            mine.bind(("127.0.0.1", 0))
            port = mine.getsockname()[1]
            self.assertNotIn(port, supervisor.ports_of(me))
            mine.listen(1)
            self.assertIn(port, supervisor.ports_of(me))
            self.assertIn(port, supervisor.ports_of(str(me).upper()))
            self.assertNotIn(port, supervisor.ports_of(me.with_name("other") / me.name))
        self.assertNotIn(port, supervisor.ports_of(me))
        self.assertIsNone(supervisor._program_of(999999))

    def test_nobody_can_tell_elsewhere(self):
        with mock.patch.object(supervisor, "IS_WINDOWS", False):
            self.assertEqual(supervisor.ports_of(sys.executable), [])

    @unittest.skipIf(sys.platform == "darwin", "macOS has no such table")
    def test_who_listens_on_a_port(self):
        with setup_world.socket.socket() as mine:
            mine.bind(("127.0.0.1", 0))
            port = mine.getsockname()[1]
            self.assertEqual(supervisor.listener(port), 0)
            mine.listen(1)
            self.assertEqual(supervisor.listener(port), os.getpid())
            with setup_world.socket.create_connection(("127.0.0.1", port)):
                self.assertEqual(supervisor.listener(port), os.getpid())
        self.assertEqual(supervisor.listener(port), 0)

    def test_no_table_names_nobody(self):
        with mock.patch.object(supervisor, "IS_WINDOWS", False), mock.patch.object(supervisor.Path, "read_text", side_effect=FileNotFoundError(2, "gone")):
            self.assertEqual(supervisor.listener(7878), 0)
        rows = [(supervisor.ANY, 7878, 5), (supervisor.LOOPBACK, 7878, 7), (supervisor.LOOPBACK, 7879, 9)]
        with mock.patch.object(supervisor, "IS_WINDOWS", True), mock.patch.object(supervisor, "_listeners", return_value=rows):
            self.assertEqual([supervisor.listener(port) for port in (7878, 7879, 7880)], [7, 9, 0])  # Windows lets both have it


class AddOnsForHerOwn(WorkerCase):
    """An add-on for a ComfyUI of the person's own comes over the same lines as everything else."""

    def setUp(self):
        super().setUp()
        self.line = Line(STOCK)
        self.addCleanup(self.line.close)
        self.node = catalog.NodeSpec("https://github.com/x/y", "y-nodes", "a" * 40)
        self.nodes, self.put = self.root / "her ComfyUI/custom_nodes", []

        def here(request, timeout=0):  # its address leads to the made-up server
            answer = urlopen(self.line.url + LAMA, timeout=timeout)
            answer.url = request.full_url
            return answer

        def install(repo, folder, commit, nodes_dir, *_a):
            self.put.append(downloads.node_archive(repo, folder, commit, nodes_dir)[1].stat().st_size)

        for target, name, value in (
            (TaskWorker, "OPENER", staticmethod(here)), (TaskWorker, "PAUSES", (0.05, 4.0)), (TaskWorker, "_ensure_opencv", mock.Mock()),
            (TaskWorker, "checked_node_install", lambda _w, _t: (self.nodes, Path("py"), [self.node])),
            (downloads, "install_custom_node", install), (downloads, "NOT_TOLD", 3.0),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.queue("1-nodes", type="install_nodes", model_id=LAMA)

    def history(self):
        return [(h["state"], h.get("code")) for h in read_json(self.base / "tasks-status.json").get("history") or []]

    def run_worker(self):
        worker = self.worker()
        worker.start()
        self.addCleanup(self.end, worker)

    def end(self, worker):
        (self.base / "tasks/quit").write_text("", encoding="utf-8")
        worker.go_home()

    def test_the_setup_waits_for_the_line_and_says_so(self):
        Wish(made=time.time(), way="theirs", models=[LAMA]).save(self.base)
        self.line.down = True
        self.run_worker()
        self.wait_for(lambda: ((read_json(self.base / "tasks-status.json").get("current") or {}).get("waiting") or {}).get("why"))
        self.assertEqual(self.history(), [])
        self.line.down = False
        Wish(made=time.time(), way="theirs", models=[LAMA]).save(self.base)  # Try now
        self.wait_for(lambda: self.history())
        self.assertEqual((self.history(), self.put), ([("done", None)], [(STOCK / LAMA).stat().st_size]))

    def test_a_python_package_only_where_it_is_wanted(self):
        for wanted in (True, False):
            self.queue(f"2-{wanted}", type="install_nodes", model_id=LAMA, opencv=wanted)
        self.run_worker()
        self.wait_for(lambda: len(self.history()) == 3)
        self.assertEqual([call.args[1]["id"] for call in TaskWorker._ensure_opencv.call_args_list], ["1-nodes", "2-True"])

    def test_gimp_is_told_when_there_is_none(self):
        self.line.down = True  # its window has no words for a wait of an add-on
        self.run_worker()
        self.wait_for(lambda: self.history())
        self.assertEqual((self.history(), self.put), ([("error", "network")], []))


class AwakeTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows' own way")
    def test_windows_stays_awake_while_it_is_plugged_in(self):
        said, power = [], [True]
        with mock.patch.object(supervisor.ctypes.windll.kernel32, "SetThreadExecutionState", side_effect=said.append), \
                mock.patch.object(supervisor, "plugged_in", side_effect=lambda: power[0]), \
                mock.patch.object(supervisor.time, "monotonic", side_effect=lambda: now[0]):
            now, awake = [1000.0], Awake()
            awake.keep(False)
            awake.keep(True)
            awake.keep(True)
            self.assertEqual(said, [0x80000001])
            power[0], now[0] = False, 1021.0  # the plug was pulled
            awake.keep(True)
            self.assertEqual(said, [0x80000001, 0x80000000])
            power[0], now[0] = True, 1042.0
            awake.keep(True)
            awake.keep(False)
            self.assertEqual(said, [0x80000001, 0x80000000] * 2)

    def test_whether_it_is_plugged_in_is_known_here(self):
        self.assertIn(supervisor.plugged_in(), (True, False))

    def test_elsewhere_a_tool_of_the_system_does_it(self):
        with mock.patch.object(supervisor, "IS_WINDOWS", False), \
                mock.patch.object(Awake, "_command", staticmethod(lambda: Programs.SLEEPER)):
            awake = Awake()
            awake.keep(True)
            helper = awake._helper
            self.assertIsNone(helper.poll())
            awake.keep(False)
            self.assertIsNotNone(helper.poll())

    def test_which_tool_and_that_it_ends_with_the_worker(self):
        with mock.patch.object(supervisor.sys, "platform", "darwin"):
            self.assertEqual(Awake._command(), ["caffeinate", "-i", "-w", str(os.getpid())])
        with mock.patch.object(supervisor.sys, "platform", "linux"):
            with mock.patch.object(supervisor.shutil, "which", return_value="/usr/bin/systemd-inhibit"):
                self.assertEqual((Awake._command()[0], f"--pid={os.getpid()}" in Awake._command()), ("systemd-inhibit", True))
            with mock.patch.object(supervisor.shutil, "which", return_value=None):
                self.assertEqual(Awake._command(), [])

    def test_only_while_a_part_of_the_setup_moves(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        s, said = Stage(self, STOCK, Path(folder.name), own=False, models=[LAMA], rate=0.8), []
        with mock.patch.object(Awake, "keep", lambda _a, on: said.append(on)):
            s.until(lambda i: i[LAMA].state == "running" and i[LAMA].here > 0.3 * MB)
            self.assertIn(True, said)
            s.line.portal, s.line.rate = True, 200 * MB  # only the person can end that
            s.line.down = True
            REAL_SLEEP(0.1)
            s.line.down = False
            s.until(lambda i: i[LAMA].why == "signin")
            wait_for(self, lambda: not said[-1])
            s.line.portal = False
            s.until(finished)
            wait_for(self, lambda: not said[-1])


class OneWorker(WorkerCase):
    """The worker as a process of its own."""

    def go(self, **patches):
        patches = {"WORKER_IDLE": 0.4, **patches}
        for name, value in patches.items():
            patch = mock.patch.object(supervisor, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        return supervisor.run_tasks_only(
            self.base, self.base / "tasks-worker.json", self.base / "server-state.json", self.base / "config.json", self.log)

    def test_five_that_start_at_once(self):
        wish = Wish(made=time.time(), models=[LAMA, SELECT])
        write_json(self.base / "config.json", {"comfy_dir": str(self.root / "ComfyUI")})
        wish.save(self.base)
        host = hold(self.base / setup_state.HOST_LOCK)
        self.addCleanup(host.close)
        line = Line(STOCK, rate=4 * MB)
        self.addCleanup(line.close)
        for key in wish.items():
            task = task_for(wish, key)
            write_json(self.base / "tasks" / f"{task['id']}.json", task)
        errors = open(self.root / "errors.txt", "ab")  # noqa: SIM115 - five processes write into it
        self.addCleanup(errors.close)
        five = [subprocess.Popen([sys.executable, "-B", setup_world.__file__, str(self.base), str(STOCK), str(line.port)],
                                 stdout=subprocess.DEVNULL, stderr=errors, **HIDDEN) for _ in range(5)]
        for p in five:
            self.addCleanup(p.wait, 10)
            self.addCleanup(p.kill)
        self.assertEqual([p.wait(120) for p in five], [0] * 5)
        said = read_json(self.base / "tasks-status.json")
        self.assertEqual(said["runs"], 1, (self.root / "errors.txt").read_text("utf-8"))
        self.assertEqual([(h["model_id"], h["state"]) for h in said["history"]], [(SELECT, "done"), (LAMA, "done")])
        self.assertEqual(line.sent, sum((STOCK / m).stat().st_size for m in (LAMA, SELECT)))

    def test_it_goes_home_when_nothing_is_left_and_tells_older_versions_its_number(self):
        seen = {}

        def busy(worker, _real=TaskWorker.busy):
            seen.update(read_json(self.base / "tasks-worker.json"), held=held(self.base / setup_state.WORKER_LOCK))
            return _real(worker)

        with mock.patch.object(TaskWorker, "busy", busy):
            self.assertEqual(self.go(), 0)
        self.assertEqual((seen["pid"], seen["lock"], seen["held"]), (os.getpid(), True, True))
        self.assertFalse((self.base / "tasks-worker.json").exists())
        self.assertFalse(held(self.base / setup_state.WORKER_LOCK))
        self.assertEqual(read_json(self.base / "tasks-status.json")["runs"], 1)

    def test_it_goes_at_once_when_it_is_sent_home(self):
        threading.Timer(0.5, lambda: (self.base / "tasks/quit").write_text("", encoding="utf-8")).start()
        began = time.monotonic()
        self.go(WORKER_IDLE=30.0)
        self.assertLess(time.monotonic() - began, 15)
        began = time.monotonic()
        self.go(WORKER_IDLE=30.0)  # and nobody comes back while the files are replaced
        self.assertLess(time.monotonic() - began, 15)
        os.utime(self.base / "tasks/quit", (time.time() - 200,) * 2)
        self.go()  # that note was left behind
        self.assertEqual(self.names(), [])

    def test_a_drive_that_is_full_to_the_last_byte_does_not_end_it(self):
        real = supervisor.write_json

        def write(path, *a, **k):
            if path.name == "tasks-worker.json":
                raise OSError(28, "No space left on device")
            real(path, *a, **k)

        self.queue("1-hers", type="download", model_id="x")
        with mock.patch.object(supervisor, "write_json", write), \
                mock.patch.object(TaskWorker, "_download", lambda w, task: w._finish(task, "done")):
            self.assertEqual(self.go(), 0)
        self.assertEqual(self.names(), [])

    def test_not_beside_an_old_one(self):
        with mock.patch.object(setup_state, "old_worker", return_value=4242), \
                mock.patch.object(supervisor, "_serve", side_effect=AssertionError("must not begin")):
            self.assertEqual(self.go(), 0)
        self.assertFalse(held(self.base / setup_state.WORKER_LOCK))

    def test_a_task_that_comes_while_it_leaves_is_not_forgotten(self):
        real, late = TaskWorker.go_home, []

        def go_home(worker):
            real(worker)
            if not late:  # whoever queues it sees that somebody still has the lock, and starts nobody
                late.append(held(self.base / setup_state.WORKER_LOCK))
                self.queue("1-late", type="download", model_id="x")

        with mock.patch.object(TaskWorker, "go_home", go_home), \
                mock.patch.object(TaskWorker, "_download", lambda w, task: w._finish(task, "done")):
            self.go()
        self.assertEqual((late, self.names()), ([True], []))
        self.assertEqual(read_json(self.base / "tasks-status.json")["history"][0]["task_id"], "1-late")

    def test_a_task_that_began_in_the_last_moment_is_done_first(self):
        started = threading.Event()

        def download(worker, task):
            started.set()
            REAL_SLEEP(1.0)
            worker._finish(task, "done")

        self.queue("1-late", type="download", model_id="x")
        with mock.patch.object(TaskWorker, "_download", download):
            worker = self.worker()
            worker.start()
            started.wait(60)
            worker.go_home()
        self.assertEqual((worker.status["history"][0]["state"], self.names()), ("done", []))


class LeftOver(WorkerCase):
    def test_somebody_is_called_for_tasks_that_nobody_is_at(self):
        started, now = [], [1000.0]
        caller = WorkerCaller(self.base, lambda: started.append(1))
        with mock.patch.object(supervisor.time, "monotonic", side_effect=lambda: now[0]):
            caller.look("")
            self.assertEqual(len(started), 0)
            self.queue("1-plan", type="download", model_id="x", plan=True)
            caller.look("")
            self.assertEqual(len(started), 0)  # the setup's own window looks after those
            self.queue("2-hers.running", type="download", model_id="x")
            for second in range(0, 600, 5):  # a worker that dies each time
                now[0] = 1000.0 + second
                caller.look("")
            self.assertEqual(len(started), 3)
            self.queue("3-hers", type="download", model_id="y")
            now[0] += 60
            caller.look("")
            self.assertEqual(len(started), 4)

    def test_nobody_while_one_is_at_work_or_the_files_are_replaced(self):
        started = []
        self.queue("2-hers", type="download", model_id="x")
        with hold(self.base / setup_state.WORKER_LOCK):
            WorkerCaller(self.base, lambda: started.append(1)).look("")
        (self.base / "tasks/quit").write_text("", encoding="utf-8")
        WorkerCaller(self.base, lambda: started.append(1)).look("")
        self.assertEqual(started, [])


class FakeBackend:
    """ComfyUI, as far as its process knows it."""

    made = None

    def __init__(self, cmd, cwd, log_path, log, extra_env=None):
        self.cmd, self.child, self.starts, self.code = cmd, None, [], None
        self.extra_env, self.envs, self.log_from = extra_env or {}, [], 0
        FakeBackend.made = self

    def start(self):
        self.child = SimpleNamespace(returncode=None)
        self.starts.append(list(self.cmd))
        self.envs.append(dict(self.extra_env))
        self.log_from += 1000

    def stop(self):
        self.child = None

    pid = property(lambda self: 1000 + len(self.starts))

    def alive(self):
        if self.child:
            self.child.returncode = self.code
        return self.child is not None and self.code is None


class TheEnginesProcess(WorkerCase):
    def setUp(self):
        super().setUp()
        self.place = self.root / "engine"
        self.place.mkdir()
        self.args = supervisor.build_parser().parse_args([
            "--base", str(self.base), "--config", str(self.base / "config.json"), "--python", "py.exe",
            "--main", str(self.place / ENGINE_FOLDER / "ComfyUI/main.py"), "--cwd", str(self.place / ENGINE_FOLDER),
            "--port", "8191", "--idle-minutes", "0"])
        self.busy, self.spawned = False, []
        for target, name, value in (
            (supervisor, "Backend", FakeBackend), (supervisor, "server_busy", lambda _url: self.busy),
            (supervisor.downloads, "ensure_bundled_nodes", lambda *a: False), (supervisor.hardware, "rocm_env", dict),
            (supervisor, "popen_detached", lambda cmd, **_k: self.spawned.append(cmd)),
            (supervisor.time, "sleep", lambda s: REAL_SLEEP(min(s, 0.02))),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def run_it(self):
        state = self.base / "server-state.json"
        thread = threading.Thread(
            target=supervisor.run_backend, args=(self.args, self.base, state, self.base / "config.json", self.log), daemon=True)
        thread.start()
        self.wait_for(lambda: read_json(state).get("status") == "ready")
        return thread, state

    def stop(self, thread, state):
        end = time.monotonic() + 60
        while thread.is_alive() and time.monotonic() < end:
            if said := read_json(state):  # it may be writing its own words into it at this very moment
                write_json(state, {**said, "stop": True}, shared=True)
            thread.join(0.3)
        self.assertFalse(thread.is_alive())

    def test_what_somebody_asks_for_while_the_engine_is_asked_is_not_lost(self):
        # The engine can take seconds for its answer. What is written into the file meanwhile must still be there afterwards.
        state, real = self.base / "server-state.json", supervisor.read_json
        for before in ({}, {"status": "ready", "restart_backend": True}):
            with self.subTest(before):
                told = []

                def asked(_url, told=told, before=before):
                    if not told:
                        told.append(1)
                        write_json(state, {**read_json(state), "stop": True}, shared=True)
                    return False

                def read(path, *a, before=before, told=told, **k):  # what stands there when the look begins
                    said = real(path, *a, **k)
                    return {**said, **before} if path == state and said and not told else said

                with mock.patch.object(supervisor, "server_busy", asked), mock.patch.object(supervisor, "read_json", read):
                    thread = threading.Thread(target=supervisor.run_backend, daemon=True, args=(
                        self.args, self.base, state, self.base / "config.json", self.log))
                    thread.start()
                    thread.join(60)
                self.assertFalse(thread.is_alive())
                self.assertEqual(read_json(self.base / supervisor.EXIT_FILE)["reason"], "stop requested")

    def test_a_job_that_comes_after_all_is_not_cut_off(self):
        """The worker has asked an idle engine to end because it holds the file of a model that goes. Then somebody presses Remove."""
        thread, state = self.run_it()
        for busy, used in ((False, time.time() + 60), (True, 0.0), (None, 0.0)):  # None: it has no time to answer
            with self.subTest(busy=busy):
                self.busy = busy
                write_json(state, {**read_json(state), "last_used": used, "stop": "idle"}, shared=True)
                self.wait_for(lambda: "stop" not in read_json(state))
                self.assertTrue(thread.is_alive())
        self.busy = False
        write_json(state, {**read_json(state), "last_used": 0.0, "stop": "idle"}, shared=True)
        thread.join(20)
        self.assertFalse(thread.is_alive())
        self.assertEqual(read_json(self.base / supervisor.EXIT_FILE)["reason"], "stop requested")

    def test_a_full_drive_does_not_end_it(self):
        thread, state = self.run_it()
        engine, real, tried = FakeBackend.made, supervisor.write_json, []

        def write(path, *a, **k):
            if path == state and len(tried) < 3:
                tried.append(1)
                raise OSError(28, "No space left on device")
            real(path, *a, **k)

        with mock.patch.object(supervisor, "write_json", write):
            write_json(state, {**read_json(state), "restart_backend": True}, shared=True)
            self.wait_for(lambda: len(engine.starts) == 2)
        self.assertEqual(len(tried), 3)
        self.stop(thread, state)

    def test_it_does_no_tasks_but_calls_a_worker_for_those_nobody_is_at(self):
        self.queue("1-hers", type="download", model_id="x")
        with mock.patch.object(supervisor, "TaskWorker", side_effect=AssertionError("a download would end with the engine")):
            thread, state = self.run_it()
            self.wait_for(lambda: self.spawned)
            self.stop(thread, state)
        self.assertEqual(len(self.spawned), 1)
        self.assertEqual(self.spawned[0][2:], ["--mode", "tasks", "--base", str(self.base), "--config",
                                               str(self.base / "config.json")])
        self.assertEqual(self.names(), ["1-hers.json"])

    def test_how_it_ended_is_written_down(self):
        thread, state = self.run_it()
        FakeBackend.made.code = 3221225781
        thread.join(60)
        said = read_json(self.base / supervisor.EXIT_FILE)
        self.assertEqual((said["code"], said["supervisor_pid"]), (3221225781, os.getpid()))
        thread, state = self.run_it()
        self.stop(thread, state)
        said = read_json(self.base / supervisor.EXIT_FILE)
        self.assertEqual((said["code"], said["reason"]), (None, "stop requested"))

    def test_a_restart_waits_for_the_job_and_takes_the_card_back(self):
        comfy_setup.set_engine(self.place, folder=ENGINE_FOLDER, step="done", cpu=True, why="driver")
        thread, state = self.run_it()
        engine, self.busy = FakeBackend.made, True
        self.assertIn("--cpu", engine.starts[0])
        comfy_setup.set_engine(self.place, cpu=False, why="")
        write_json(state, {**read_json(state), "restart_backend": True}, shared=True)
        REAL_SLEEP(0.3)
        self.assertEqual(len(engine.starts), 1)
        self.busy = False
        self.wait_for(lambda: len(engine.starts) == 2)
        self.assertNotIn("--cpu", engine.starts[1])
        self.wait_for(lambda: read_json(state).get("status") == "ready")
        self.assertNotIn("restart_backend", read_json(state))
        self.stop(thread, state)

    def test_on_the_processor_it_gets_half_of_the_threads(self):
        command, env = supervisor.engine_command, supervisor.threads_env
        with mock.patch.dict(os.environ):
            os.environ.pop("OMP_NUM_THREADS", None)
            self.assertEqual(env(command(self.args)), {})
            self.args.extra_args = "--cpu"
            for threads, half in ((4, "2"), (8, "4"), (24, "8"), (1, "2"), (None, "2")):
                with mock.patch.object(supervisor.os, "cpu_count", return_value=threads):
                    self.assertEqual(env(command(self.args)), {"OMP_NUM_THREADS": half}, threads)
            os.environ["OMP_NUM_THREADS"] = "3"  # somebody has decided that already
            self.assertEqual(env(command(self.args)), {})

    def test_and_all_of_them_again_when_its_card_is_found(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("OMP_NUM_THREADS", None)
            comfy_setup.set_engine(self.place, folder=ENGINE_FOLDER, step="done", cpu=True, why="driver")
            thread, state = self.run_it()
            engine = FakeBackend.made
            comfy_setup.set_engine(self.place, cpu=False, why="")
            write_json(state, {**read_json(state), "restart_backend": True}, shared=True)
            self.wait_for(lambda: len(engine.starts) == 2)
            self.assertEqual(["OMP_NUM_THREADS" in env for env in engine.envs], [True, False])
            self.wait_for(lambda: read_json(state).get("log_from") == 2000)  # and its log begins anew
            self.stop(thread, state)
        self.assertEqual(read_json(self.base / supervisor.EXIT_FILE)["log_from"], 2000)

    def test_one_that_windows_does_not_let_start_says_so(self):
        error = OSError(22, "An Application Control policy has blocked this file")
        error.winerror = 4551
        with mock.patch.object(FakeBackend, "start", side_effect=error):
            code = supervisor.run_backend(self.args, self.base, self.base / "server-state.json", self.base / "config.json", self.log)
        said = read_json(self.base / supervisor.EXIT_FILE)
        self.assertEqual((code, said["refused"], said["code"]), (1, "sac", None))
        self.assertFalse((self.base / "server-state.json").exists())
        self.assertFalse((self.base / supervisor.START_LOCK_FILENAME).exists())

    def test_the_processor_only_for_roodinis_own_engine(self):
        command = supervisor.engine_command
        self.assertNotIn("--cpu", command(self.args))
        comfy_setup.set_engine(self.place, folder=ENGINE_FOLDER, step="done", cpu=True, why="nocard")
        self.assertEqual(command(self.args)[-1], "--cpu")
        self.args.extra_args = "--cpu --verbose INFO"
        self.assertEqual(command(self.args).count("--cpu"), 1)
        self.args.extra_args, self.args.cwd = "", str(self.place / "her ComfyUI")
        self.assertNotIn("--cpu", command(self.args))

    def test_a_worker_that_asks_for_a_restart_makes_sure_that_it_was_heard(self):
        state, lost = self.base / "server-state.json", []
        write_json(state, {"supervisor_pid": os.getpid(), "server_pid": 1})
        real = supervisor.write_json

        def write(path, data, **more):
            real(path, data, **more)
            if not lost:  # the companion writes "last_used" from what it read before
                lost.append(1)
                real(path, {"supervisor_pid": os.getpid(), "server_pid": 1, "last_used": 5})
            elif len(lost) == 1:
                lost.append(2)
                real(path, {"supervisor_pid": os.getpid(), "server_pid": 2})  # it was followed

        with mock.patch.object(supervisor, "write_json", write):
            supervisor.ask_backend_restart(state, self.log)
        self.assertEqual(len(lost), 2)

    def test_nobody_is_asked_when_nobody_is_there(self):
        state = self.base / "server-state.json"
        supervisor.ask_backend_restart(state, self.log)
        write_json(state, {"supervisor_pid": 999999})
        supervisor.ask_backend_restart(state, self.log)
        self.assertNotIn("restart_backend", read_json(state))


class TheEngineInUse(WorkerCase):
    """One that runs is asked to end before its files are replaced, never during a job."""

    def test_it_is_asked_once_its_job_is_done(self):
        folder, state, busy = self.root / "engine" / ENGINE_FOLDER, self.base / "server-state.json", [True]
        write_json(state, {"supervisor_pid": os.getpid(), "command": [str(folder / "python_embeded/python.exe"), "-s", "x"]})
        worker, ended = self.worker(), []
        thread = threading.Thread(target=lambda: (worker._end_engine(folder), ended.append(1)), daemon=True)
        with mock.patch.object(supervisor, "server_busy", side_effect=lambda _url: busy[0]):
            thread.start()
            REAL_SLEEP(0.8)
            self.assertNotIn("stop", read_json(state))
            busy[0] = False
            self.wait_for(lambda: read_json(state).get("stop"))
            self.assertEqual(ended, [])
            state.unlink()  # it has ended
            thread.join(60)
        self.assertEqual(ended, [1])

    def test_a_repair_asks_it_to_end_before_its_files_go(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        s, state = Stage(self, STOCK, Path(folder.name), models=[]), {}
        s.until(finished)
        path = s.base / "server-state.json"
        write_json(path, {"supervisor_pid": os.getpid(), "command": [str(s.comfy / "python_embeded/python.exe"), "-s"]})

        def ends():
            while not read_json(path).get("stop"):
                REAL_SLEEP(0.02)
            state.update(there=(s.comfy / "ComfyUI/main.py").is_file(), loaded=s.line.sent)
            path.unlink()

        s.line.sent = 0
        thread = threading.Thread(target=ends, daemon=True)
        thread.start()
        press(s.wish, s.base, ENGINE, fresh=True)
        with mock.patch.object(supervisor, "server_busy", return_value=False):
            s.until(finished)
        self.assertEqual(state, {"there": True, "loaded": s.world.facts[setup_world.ARCHIVE][0]})

    def test_only_the_engine_that_was_tested_is_started_anew(self):
        # The tools still work with another ComfyUI while the setup's own finds out that it has no card.
        for mine, restarts in ((False, 0), (True, 1)):
            with self.subTest(mine):
                folder = tempfile.TemporaryDirectory()
                self.addCleanup(folder.cleanup)
                s, asked = Stage(self, STOCK, Path(folder.name), models=[], card="driver"), []
                python = (s.comfy if mine else s.base / "her ComfyUI") / "python_embeded/python.exe"
                write_json(s.base / "server-state.json", {"supervisor_pid": os.getpid(), "command": [str(python), "-s"]})
                s.start()
                s.worker.on_restart_backend = lambda asked=asked: asked.append(1)
                with mock.patch.object(TaskWorker, "_end_engine"):
                    s.until(finished)
                self.assertEqual(len(asked), restarts)

    def test_another_engine_is_nobodys_business(self):
        write_json(self.base / "server-state.json", {"supervisor_pid": os.getpid(), "command": ["C:/her ComfyUI/python.exe"]})
        self.worker()._end_engine(self.root / "engine" / ENGINE_FOLDER)
        self.assertNotIn("stop", read_json(self.base / "server-state.json"))


class WhatCanWait(WorkerCase):
    """A part the engine works without is tried again by the next worker that has nothing else to do."""

    def setUp(self):
        super().setUp()
        self.place = self.root / "engine"
        self.place.mkdir()
        comfy_setup.set_engine(self.place, folder=ENGINE_FOLDER, step="done", later=["opencv"])
        Wish(made=100.0, engine_dir=str(self.place), build="nvidia").save(self.base)
        self.host = hold(self.base / setup_state.HOST_LOCK)
        self.addCleanup(self.host.close)
        self.asked = []

    def run_worker(self, later, until=lambda _worker: True):
        with mock.patch.object(comfy_setup, "later_parts", later, create=True):
            worker = self.worker()
            worker.start()
            self.addCleanup(worker.stop)
            self.wait_for(lambda: until(worker))
            REAL_SLEEP(1.3)  # it has the time to do it twice, or although it must not
            worker.go_home()
        return worker

    def test_once_for_each_worker(self):
        def later(manifest, place, *, fetch_once, cancel, log, popen):
            self.asked.append((manifest.archive_name, place, held(place / supervisor.ENGINE_LOCK), cancel()))
            raise OSError("no line")

        self.run_worker(later, lambda _worker: len(self.asked) == 1)
        self.run_worker(later, lambda _worker: len(self.asked) == 2)
        name = comfy_setup.load_manifest().archive_name
        self.assertEqual(self.asked, [(name, self.place, True, False)] * 2)
        self.assertFalse(held(self.place / supervisor.ENGINE_LOCK))
        self.assertEqual(read_json(self.base / "tasks-status.json")["history"], [])

    def test_an_address_that_is_blocked_does_not_hold_it_up(self):
        line = Line(STOCK)
        self.addCleanup(line.close)
        line.down, told = True, []
        for name, value in (("OPENER", staticmethod(setup_world.urlopen)), ("PAUSES", (0.01, 5.0))):
            patch = mock.patch.object(TaskWorker, name, value)
            patch.start()
            self.addCleanup(patch.stop)

        def later(_manifest, place, *, fetch_once, **_more):
            began = time.monotonic()
            try:
                fetch_once(line.url + LAMA, place / "wheel.whl", 5, "0" * 64)
            except downloads.DownloadError as err:
                told.append((err.code, time.monotonic() - began < 4))
            self.asked.append(1)

        worker = self.run_worker(later, lambda _worker: self.asked)
        self.assertEqual((told, worker.status["current"]), ([("network", True)], None))

    def test_what_a_cut_left_behind_is_cleared_up(self):
        # A worker was killed between "the engine works" and the clearing up. Its task finds the engine there and does nothing
        # more, and an archive of two gigabytes would stay for good.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        s = Stage(self, STOCK, Path(folder.name), models=[])
        s.until(finished)
        s.leave()
        rest = s.place / ".download" / s.world.manifest.archive_name
        rest.parent.mkdir()
        rest.write_bytes(b"x")
        s.queue({**task_for(s.wish, ENGINE), IF_MISSING: True})
        s.start()
        wait_for(self, lambda: not rest.parent.exists())
        self.assertEqual((len(s.world.tests), s.order()), (1, [ENGINE]))

    def test_not_while_the_setup_rests_or_another_one_is_at_the_engine(self):
        def later(*_a, **_k):
            self.asked.append(1)

        with hold(self.place / supervisor.ENGINE_LOCK):
            self.run_worker(later)
        self.host.close()
        self.run_worker(later)
        self.assertEqual(self.asked, [])

    def test_whatever_comes_goes_before_it(self):
        def later(*_a, cancel, **_k):
            self.asked.append("later")
            self.queue("1-hers", type="download", model_id="x")
            while not cancel():
                REAL_SLEEP(0.02)
            raise downloads.DownloadError("cancelled", "stepped back")

        with mock.patch.object(TaskWorker, "_download", lambda w, task: w._finish(task, "done")):
            worker = self.run_worker(later, lambda worker: worker.status["history"])
        self.assertEqual((self.asked, [h["task_id"] for h in worker.status["history"]]), (["later"], ["1-hers"]))


class LinuxTests(unittest.TestCase):
    def test_when_a_process_began(self):
        texts = {"stat": "4242 (python (x) y) S 1 " + " ".join(["0"] * 17) + " 500 0 0", "all": "cpu 1\nbtime 1700000000\n"}

        def read(path, **_kw):
            return texts["all"] if path == Path("/proc/stat") else texts["stat"]

        with mock.patch.object(supervisor, "IS_WINDOWS", False), mock.patch.object(Path, "read_text", read), \
                mock.patch.object(supervisor.os, "sysconf", return_value=100, create=True):
            self.assertEqual(supervisor.process_started(4242), 1700000005.0)
            texts["all"] = ""
            self.assertIsNone(supervisor.process_started(4242))

    def test_this_process_began_a_moment_ago(self):
        began = supervisor.process_started(os.getpid())
        if began is not None:  # not on a Mac
            self.assertTrue(time.time() - 3600 < began <= time.time() + 1)


class TheWishesTrace(WorkerCase):
    def test_the_answer_names_its_press(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        s = Stage(self, STOCK, Path(folder.name), own=False, models=[LAMA])
        s.line.script[:] = ["missing"] * 2
        s.until(lambda i: i[LAMA].state == "failed")
        self.assertEqual(s.status()["results"][LAMA]["asked"], s.wish.made)
        press(s.wish, s.base, LAMA)
        s.until(finished)
        self.assertEqual(s.status()["results"][LAMA]["asked"], s.wish.asked[LAMA])
        self.assertEqual(len(MODELS), 4)


if __name__ == "__main__":
    unittest.main()
