# SPDX-License-Identifier: Apache-2.0
"""What is wanted and where it stands (roodini.setup_state): worked out from the drive, the queue and the worker's last word."""

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from roodini import catalog, comfy_setup, setup_state, supervisor
from roodini.config import ENGINE_FOLDER
from roodini.setup_state import (
    ENGINE,
    Host,
    Looks,
    Wish,
    blocked,
    clear_queue,
    go_without_card,
    press,
    send_worker_home,
    standing,
    task_for,
)
from roodini.shared_files import hold, read_json, write_json

CORE = str(Path(setup_state.__file__).resolve().parents[1])
OLD_WINDOW = """
import sys, time; sys.path.insert(0, sys.argv[1])
from pathlib import Path; from roodini.setup_state import Host
host = Host(Path(sys.argv[2])); print('has' if host.take() else 'no', flush=True)
while not host.asked(): time.sleep(0.1)
host.leave()
"""


def entry(model, *files):
    """A made-up catalog entry; only its files matter here."""
    return SimpleNamespace(id=model, files=tuple(
        catalog.FileSpec("checkpoint", "https://example.invalid/" + name, name, size) for name, size in files))


class SetupCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base, self.place = Path(folder.name) / "roodini", Path(folder.name) / "engine"
        (self.base / "tasks").mkdir(parents=True)
        self.place.mkdir()
        self.comfy = self.place / ENGINE_FOLDER
        self.models = self.comfy / "ComfyUI/models"
        self.entries = [entry("lama-big", ("inpaint/lama.pt", 4)), entry("rorem-sdxl", ("unet/r.safetensors", 6))]
        self.wish = Wish(made=100.0, engine_dir=str(self.place), build="nvidia", models=["lama-big", "rorem-sdxl"])
        self.queued, self.woken = [], 0

    def engine(self, step="done", **more):
        for name in ("python_embeded/python.exe", "ComfyUI/main.py"):
            path = self.comfy / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("")
        comfy_setup.set_engine(self.place, folder=ENGINE_FOLDER, step=step, **more)

    def model(self, name, size, part=False):
        path = self.models / (name + (".part" if part else ""))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)

    def worker(self, current=None, results=None):
        """A worker that runs (it holds the lock) and says this."""
        lock = hold(self.base / setup_state.WORKER_LOCK)
        self.addCleanup(lock.close)
        write_json(self.base / "tasks-status.json", {"current": current, "results": results or {}})
        return lock

    def stands(self):
        return {i.key: i.state for i in standing(self.wish, self.base, self.entries, str(self.comfy))}

    def look(self, looks):
        def queue(task):
            self.queued.append(task)
            write_json(self.base / "tasks" / f"{task['id']}.json", task)

        def wake():
            self.woken += 1

        return {i.key: i for i in looks.go_on(self.wish, self.base, self.entries, str(self.comfy), queue, wake)}

    def queue_all(self):
        """As a look does it that found every part missing."""
        for key in self.wish.items():
            write_json(self.base / "tasks" / f"{key}.json", {**task_for(self.wish, key), setup_state.IF_MISSING: True})


class TheWish(SetupCase):
    def test_kept_whole(self):
        self.wish.lesson["sky"] = "done"
        self.wish.save(self.base)
        self.assertEqual(Wish.load(self.base), self.wish)

    def test_nothing_or_ruined_is_no_wish(self):
        self.assertIsNone(Wish.load(self.base))
        (self.base / setup_state.WISH_FILE).write_text("{", encoding="utf-8")
        self.assertIsNone(Wish.load(self.base))

    def test_a_field_that_makes_no_sense_is_left_out(self):
        write_json(self.base / setup_state.WISH_FILE, {"made": 5, "models": "lama-big", "paused": 1, "got": {"engine": 1}, "new": 3})
        wish = Wish.load(self.base)
        self.assertEqual((wish.made, wish.models, wish.paused, wish.got), (5, [], False, {"engine": 1}))

    def test_a_press_begins_anew(self):
        self.wish.paused, self.wish.finished = True, 9.0
        self.wish.got, self.wish.left_out = {"rorem-sdxl": 1.0}, ["rorem-sdxl"]
        press(self.wish, self.base, "rorem-sdxl", "dreamshaper-8-inpainting")
        stored = Wish.load(self.base)
        self.assertEqual((stored.paused, stored.finished, stored.got, stored.left_out), (False, 0.0, {}, []))
        self.assertEqual(stored.items(), [ENGINE, "lama-big", "rorem-sdxl", "dreamshaper-8-inpainting"])
        self.assertGreater(stored.asked["rorem-sdxl"], 1.0)

    def test_without_the_card_only_the_small_part_stays(self):
        go_without_card(self.wish, self.base)
        self.assertEqual(Wish.load(self.base).items(), [ENGINE, "lama-big"])

    def test_a_task_names_only_its_part_and_keeps_the_order(self):
        tasks = [task_for(self.wish, key) for key in self.wish.items()]
        self.assertEqual([t["id"] for t in tasks], sorted(t["id"] for t in tasks))
        self.assertEqual([sorted(t) for t in tasks], [["fresh", "id", "plan", "type"]] + [["id", "model_id", "plan", "type"]] * 2)


class WhereItStands(SetupCase):
    def test_nothing_there(self):
        self.assertEqual(self.stands(), {ENGINE: "missing", "lama-big": "missing", "rorem-sdxl": "missing"})

    def test_from_the_files_alone(self):
        self.engine()
        self.model("inpaint/lama.pt", 4)
        self.model("unet/r.safetensors", 2, part=True)
        items = standing(self.wish, self.base, self.entries, str(self.comfy))
        self.assertEqual([(i.state, i.here) for i in items], [("done", 0), ("done", 0), ("missing", 2)])

    def test_a_file_of_another_size_is_not_it(self):
        self.engine()
        self.model("inpaint/lama.pt", 3)
        self.assertEqual(self.stands()["lama-big"], "missing")

    def test_models_in_the_queue_wait_for_the_engine(self):
        for key in self.wish.items():
            write_json(self.base / "tasks" / f"{key}.json", task_for(self.wish, key))
        self.assertEqual(self.stands(), {ENGINE: "queued", "lama-big": "held", "rorem-sdxl": "held"})
        self.engine()
        self.assertEqual(self.stands(), {ENGINE: "done", "lama-big": "queued", "rorem-sdxl": "queued"})

    def test_what_the_worker_says_counts_while_it_runs(self):
        lock = self.worker({"type": "setup_comfy", "state": "downloading", "done": 5, "total": 9,
                            "waiting": {"why": "network", "until": 7, "host": "github.com"}})
        item = standing(self.wish, self.base, self.entries, str(self.comfy))[0]
        self.assertEqual((item.state, item.why, item.until, item.host, item.done), ("waiting", "network", 7.0, "github.com", 5))
        lock.close()  # it was killed: its last words are old
        self.assertEqual(self.stands()[ENGINE], "missing")

    def test_a_failure_stays_until_the_next_press(self):
        write_json(self.base / "tasks-status.json",
                   {"results": {ENGINE: {"state": "error", "code": "runtime", "message": "x.dll", "finished": 200.0}}})
        item = standing(self.wish, self.base, self.entries, str(self.comfy))[0]
        self.assertEqual((item.state, item.why, item.detail), ("failed", "runtime", "x.dll"))
        press(self.wish, self.base, ENGINE)
        self.assertEqual(self.stands()[ENGINE], "missing")

    def test_what_was_deleted_does_not_come_back(self):
        self.engine()
        self.wish.got = {"lama-big": 1.0}
        self.assertEqual(self.stands()["lama-big"], "removed")

    def test_a_repair_wants_the_engine_once_more(self):
        self.engine()
        press(self.wish, self.base, ENGINE, fresh=True)
        self.assertEqual(self.stands()[ENGINE], "missing")
        comfy_setup.set_engine(self.place, fresh=self.wish.fresh)
        self.assertEqual(self.stands()[ENGINE], "done")

    def test_an_engine_without_its_card_is_there_until_somebody_asks_again(self):
        self.engine(cpu=True, why="driver", tested=time.time() - 5)
        self.assertEqual(self.stands()[ENGINE], "done")
        press(self.wish, self.base, ENGINE)
        self.assertEqual(self.stands()[ENGINE], "missing")

    def test_a_press_is_told_by_its_name_not_by_the_clock(self):
        # The worker noted the press beside its answer. The clock was wrong then, and is right now.
        self.wish.asked[ENGINE] = 5000.0
        for asked, state in ((5000.0, "failed"), (4000.0, "missing"), (6000.0, "missing")):
            write_json(self.base / "tasks-status.json",
                       {"results": {ENGINE: {"state": "error", "code": "runtime", "finished": 1.0, "asked": asked}}})
            self.assertEqual(self.stands()[ENGINE], state, asked)
        with mock.patch.object(setup_state.time, "time", return_value=10.0):  # set back a long way
            press(self.wish, self.base, ENGINE)
        self.assertGreater(self.wish.asked[ENGINE], 5000.0)

    def test_a_download_the_person_stopped_does_not_begin_again_by_itself(self):
        self.engine()
        write_json(self.base / "tasks-status.json",
                   {"results": {"lama-big": {"state": "cancelled", "finished": 1.0, "asked": self.wish.press_for("lama-big")}}})
        self.assertEqual(self.stands()["lama-big"], "removed")
        press(self.wish, self.base, "lama-big")
        self.assertEqual(self.stands()["lama-big"], "missing")

    def test_a_card_that_is_not_seen_holds_what_needs_one(self):
        self.engine(cpu=True, why="nocard", asked=0.0)
        self.queue_all()
        self.assertEqual(self.stands(), {ENGINE: "done", "lama-big": "queued", "rorem-sdxl": "held"})
        comfy_setup.set_engine(self.place, why="driver")  # only a matter of time
        self.assertEqual([blocked(self.wish, key) for key in self.wish.items()], ["", "", ""])
        self.wish.engine_dir = ""  # a ComfyUI of her own: no engine of ours to wait for
        self.assertEqual(blocked(self.wish, "rorem-sdxl"), "")

    def test_models_put_aside_while_the_engine_is_replaced_are_not_removed(self):
        self.engine(step="unpacking")
        self.wish.got = {ENGINE: 1.0, "lama-big": 1.0}
        self.assertEqual(self.stands()["lama-big"], "held")
        # Nor is an old word about it news: its small preview file could not be loaded months ago, for instance.
        error = {"state": "error", "code": "network", "finished": 1.0, "asked": self.wish.press_for("lama-big")}
        write_json(self.base / "tasks-status.json", {"results": {"lama-big": error}})
        item = standing(self.wish, self.base, self.entries, str(self.comfy))[1]
        self.assertEqual((item.state, item.step), ("held", setup_state.ASIDE))
        self.wish.got = {ENGINE: 1.0}  # wanted anew since: then the word counts
        self.assertEqual(self.stands()["lama-big"], "failed")

    def test_a_repair_that_gimp_made_since_counts_too(self):
        self.engine()
        press(self.wish, self.base, ENGINE, fresh=True)
        first = self.wish.fresh
        comfy_setup.set_engine(self.place, fresh=f"{float(first) + 60:.3f}")
        self.assertEqual(self.stands()[ENGINE], "done")
        with mock.patch.object(setup_state.time, "time", return_value=10.0):  # and a clock that was set back
            press(self.wish, self.base, ENGINE, fresh=True)
        self.assertGreater(float(self.wish.fresh), float(first))

    def test_what_came_and_was_gone_before_anybody_saw_it_has_a_reason(self):
        # A virus scanner took it. Without a word it would be loaded, and taken, again and again.
        self.engine()
        done = {"state": "done", "finished": 1.0, "asked": self.wish.press_for("lama-big")}
        write_json(self.base / "tasks-status.json", {"results": {"lama-big": done, "rorem-sdxl": {**done, "asked": 5.0}}})
        item = standing(self.wish, self.base, self.entries, str(self.comfy))[1]
        self.assertEqual((item.state, item.why), ("failed", "scanner"))
        self.assertEqual(self.stands()["rorem-sdxl"], "missing")  # that answer belongs to an earlier press
        self.wish.got = {"lama-big": 1.0}  # somebody saw it here: then it was deleted
        self.assertEqual(self.stands()["lama-big"], "removed")
        self.engine(step="unpacking")
        self.wish.got = {}
        self.assertEqual(self.stands()["lama-big"], "held")  # put aside while the engine is replaced

    def test_an_engine_that_has_lost_a_file_has_a_reason_too(self):
        self.engine()
        self.wish.got = {ENGINE: 1.0}
        python = self.comfy / "python_embeded/python.exe"
        python.unlink()
        for state in (True, False):  # with its state file, and one from before that file
            item = standing(self.wish, self.base, self.entries, str(self.comfy))[0]
            self.assertEqual((item.state, item.why, item.detail), ("failed", "scanner", "python_embeded/python.exe"), state)
            (self.place / "roodini-engine.json").unlink(missing_ok=True)
        press(self.wish, self.base, ENGINE, fresh=True)  # Put it back
        self.assertEqual(self.stands()[ENGINE], "missing")
        self.wish.got = {ENGINE: 1.0}
        shutil.rmtree(self.comfy)  # the person deleted it
        self.wish.asked, self.wish.fresh = {}, ""
        self.assertEqual(self.stands()[ENGINE], "removed")

    def test_when_somebody_is_at_work_on_an_engine(self):
        self.assertFalse(setup_state.under_construction(""))
        self.assertFalse(setup_state.under_construction(str(self.comfy)))
        for step in ("loading", "unpacking", "parts", "trying"):
            comfy_setup.set_engine(self.place, folder=ENGINE_FOLDER, step=step)
            self.assertTrue(setup_state.under_construction(str(self.comfy)), step)
        self.engine()
        self.assertFalse(setup_state.under_construction(str(self.comfy)))
        (self.comfy / "python_embeded/python.exe").unlink()  # nobody will put that back by himself
        self.assertFalse(setup_state.under_construction(str(self.comfy)))
        (self.place / ".roodini-unpacking").write_text("")  # one of 0.52 was cut off here
        self.assertTrue(setup_state.under_construction(str(self.comfy)))

    def test_a_drive_that_is_away_is_not_an_engine_that_was_deleted(self):
        self.engine()
        self.wish.got = {ENGINE: 1.0, "lama-big": 1.0}
        self.queue_all()
        looks = Looks()
        with mock.patch.object(setup_state.downloads, "drive_gone", return_value=True), \
                mock.patch.object(setup_state, "comfy_layout", return_value=None):
            for _ in range(4):
                items = self.look(looks)
            self.assertEqual([(i.state, i.why) for i in items.values()], [("waiting", "drive"), ("held", ""), ("held", "")])
            self.assertEqual((self.queued, self.woken), ([], 0))  # there is nothing for a worker to do
            self.wish.engine_dir = ""  # a ComfyUI of her own, on a drive of its own
            self.assertEqual(list(self.stands().values()), ["waiting", "held"])
            self.worker({"type": "download", "model_id": "rorem-sdxl", "waiting": {"why": "drive", "until": 5}})
            self.assertEqual(list(self.stands().values()), ["held", "waiting"])  # one at a time says it

    def test_another_roodini_at_the_engine_is_no_engine_that_was_deleted_either(self):
        self.engine(step="unpacking")
        self.wish.got = {ENGINE: 1.0, "lama-big": 1.0}
        looks = Looks()
        with hold(self.place / setup_state.ENGINE_LOCK):
            for _ in range(3):
                item = self.look(looks)[ENGINE]
            self.assertEqual((item.state, item.why, self.woken), ("waiting", "other", 0))
            self.assertEqual([t["type"] for t in self.queued], ["download"])  # the engine is not wanted twice
            self.engine()  # it is through
            self.assertEqual(self.stands()[ENGINE], "done")
            # A Repair is queued whoever holds the engine: often it is this Roodini's own worker, which gives way to it.
            press(self.wish, self.base, ENGINE, fresh=True)
            self.look(looks)
            self.assertEqual((self.look(looks)[ENGINE].state, self.queued[-1]["type"]), ("missing", "setup_comfy"))

    def test_the_bytes_that_are_missing_reach_the_screen(self):
        self.worker({"type": "download", "model_id": "lama-big", "waiting": {"why": "disk", "until": 5, "need": 7_000_000}})
        self.engine()
        item = standing(self.wish, self.base, self.entries, str(self.comfy))[1]
        self.assertEqual((item.state, item.why, item.need), ("waiting", "disk", 7_000_000))

    def test_a_part_the_catalog_does_not_know_is_no_crash(self):
        self.wish.models.append("from-a-newer-version")
        self.assertEqual(self.stands()["from-a-newer-version"], "missing")


class Looking(SetupCase):
    def test_a_part_is_queued_when_two_looks_missed_it(self):
        looks = Looks()
        self.look(looks)
        self.assertEqual(self.queued, [])
        self.look(looks)
        self.assertEqual([t["id"][-6:] for t in self.queued], ["engine", "ma-big", "m-sdxl"])
        self.look(looks)
        self.assertEqual(len(self.queued), 3)
        self.assertGreaterEqual(self.woken, 1)

    def test_a_paused_or_unasked_wish_queues_nothing(self):
        for field, value in (("paused", True), ("made", 0.0)):
            with self.subTest(field):
                self.wish = Wish(made=100.0, engine_dir=str(self.place), models=["lama-big"])
                setattr(self.wish, field, value)
                looks = Looks()
                self.look(looks)
                self.look(looks)
                self.assertEqual((self.queued, self.woken), ([], 0))

    def test_what_arrives_is_noted_and_the_end_too(self):
        self.engine()
        self.model("inpaint/lama.pt", 4)
        self.model("unet/r.safetensors", 6)
        self.look(Looks())
        stored = Wish.load(self.base)
        self.assertEqual(set(stored.got), {ENGINE, "lama-big", "rorem-sdxl"})
        self.assertGreater(stored.finished, 0)

    def test_no_second_worker_is_woken(self):
        self.worker()
        looks = Looks()
        self.look(looks)
        self.look(looks)
        self.assertEqual(self.woken, 0)

    def test_the_queue_is_made_from_the_wish_again(self):
        write_json(self.base / "tasks/1-engine.json", {"type": "setup_comfy", "plan": True})
        write_json(self.base / "tasks/2-hers.json", {"type": "download", "model_id": "x"})
        clear_queue(self.base)
        self.assertEqual([p.name for p in (self.base / "tasks").iterdir()], ["2-hers.json"])
        write_json(self.base / "tasks/1-engine.json", {"type": "setup_comfy", "plan": True})
        self.worker()
        clear_queue(self.base)
        self.assertTrue((self.base / "tasks/1-engine.json").exists(), "a worker runs: its queue is left alone")


    def test_a_part_that_falls_between_two_names_is_not_queued_twice(self):
        looks = Looks()
        self.look(looks)
        self.look(looks)
        first = {t["id"] for t in self.queued}
        real, gone = Path.glob, self.base / "tasks" / f"{self.queued[0]['id']}.json"

        def between(folder, pattern):  # the worker renames it while this look lists the folder
            return [p for p in real(folder, pattern) if p != gone]

        with mock.patch.object(Path, "glob", between):
            self.assertEqual(self.look(looks)[ENGINE].state, "missing")
        self.assertEqual(self.look(looks)[ENGINE].state, "queued")
        self.assertEqual({t["id"] for t in self.queued}, first)
        self.assertEqual(len(self.queued), 3)

    def test_a_task_that_is_renamed_before_it_could_be_read_is_found_under_its_other_name(self):
        looks = Looks()
        self.look(looks)
        self.look(looks)
        waits = self.base / "tasks" / f"{self.queued[0]['id']}.json"
        runs = waits.with_name(waits.name.replace(".json", setup_state.RUNNING))
        real, renamed = setup_state.read_json, []

        def read(path, *a, **k):  # each look falls into a rename: the worker begins the task, or puts it back
            for name, other in ((waits, runs), (runs, waits)):
                if path == name and len(renamed) < self.renames:
                    renamed.append(name)
                    name.rename(other)
                    break
            return real(path, *a, **k)

        with mock.patch.object(setup_state, "read_json", read):
            for self.renames in range(1, 6):
                self.assertEqual(self.look(looks)[ENGINE].state, "queued", self.renames)
        self.assertEqual((len(renamed), len(self.queued)), (5, 3))

    def test_what_was_taken_out_leaves_the_queue(self):
        looks = Looks()
        self.queue_all()
        self.wish.left_out = ["rorem-sdxl"]
        self.look(looks)
        self.assertFalse((self.base / "tasks/rorem-sdxl.json").exists())
        self.assertTrue((self.base / "tasks/lama-big.json").exists())

    def test_what_has_come_by_another_way_leaves_it_too(self):
        self.engine()
        self.model("inpaint/lama.pt", 4)  # she pressed Download in Manage models
        self.queue_all()
        write_json(self.base / "tasks/rorem-sdxl.running.json", task_for(self.wish, "rorem-sdxl"))
        self.look(Looks())
        self.assertEqual(sorted(p.name for p in (self.base / "tasks").iterdir()),
                         ["rorem-sdxl.json", "rorem-sdxl.running.json"])

    def test_what_a_worker_was_at_when_it_was_killed_leaves_it_when_all_is_there(self):
        # Killed between its last byte and its last word. All is done, so nobody would ever be woken for it again.
        self.engine()
        self.model("inpaint/lama.pt", 4)
        self.wish.models = ["lama-big"]
        running = self.base / "tasks/1-lama-big.running.json"
        write_json(running, {**task_for(self.wish, "lama-big"), setup_state.IF_MISSING: True})
        with hold(self.base / setup_state.WORKER_LOCK):
            self.look(Looks())
            self.assertTrue(running.exists(), "a worker that lives says so itself in a moment")
        self.look(Looks())
        self.assertEqual((running.exists(), self.wish.finished > 0, self.woken), (False, True, 0))

    def test_but_not_a_test_that_somebody_asked_for(self):
        self.engine()
        write_json(self.base / "tasks/1-engine.json", task_for(self.wish, ENGINE))  # Check everything
        self.look(Looks())
        self.assertTrue((self.base / "tasks/1-engine.json").exists())

    def test_nobody_is_woken_for_what_waits_for_the_persons_word(self):
        self.engine(cpu=True, why="nocard", asked=0.0)
        self.model("inpaint/lama.pt", 4)
        self.queue_all()
        items = self.look(Looks())
        self.assertEqual((items["rorem-sdxl"].state, self.woken), ("held", 0))

    def test_a_queue_that_cannot_be_written_has_a_reason(self):
        looks = Looks()
        self.look(looks)
        for error, why in ((OSError(28, "No space left"), "disk"), (PermissionError(13, "in use"), "held")):
            def refuses(_task, _error=error):
                raise _error

            items = looks.go_on(self.wish, self.base, self.entries, str(self.comfy), refuses, lambda: None)
            self.assertEqual((items[0].state, items[0].why), ("waiting", why))

    def test_a_task_whose_worker_windows_does_not_start_is_queued_all_the_same(self):
        def refused(task=None):
            if task:  # as App's server does it: the file first, then the worker
                write_json(self.base / "tasks" / f"{task['id']}.json", task)
            error = OSError(22, "An Application Control policy has blocked this file")
            error.winerror = 4551
            raise error

        looks, seen = Looks(), []
        for _ in range(4):
            item = looks.go_on(self.wish, self.base, self.entries, str(self.comfy), refused, refused)[0]
            seen.append((item.state, item.why))
        self.assertEqual(seen, [("missing", ""), ("queued", ""), ("failed", "sac"), ("failed", "sac")])

    def test_a_wish_that_cannot_be_written_is_no_crash(self):
        self.engine()
        self.model("inpaint/lama.pt", 4)
        self.model("unet/r.safetensors", 6)
        looks = Looks()
        with mock.patch.object(Wish, "save", side_effect=OSError(28, "No space left")):
            self.look(looks)
        self.assertEqual(self.wish.finished, 0.0)
        self.look(looks)
        self.assertGreater(Wish.load(self.base).finished, 0)


class TheWorkerComesAndGoes(SetupCase):
    """Whether somebody works, and what happens when nobody does."""

    def came_and_went(self, runs):
        write_json(self.base / "tasks-status.json", {"runs": runs})

    def test_one_that_is_starting_is_not_joined_by_others(self):
        looks = Looks()
        for _ in range(5):
            self.look(looks)
        self.assertEqual(self.woken, 1)

    def test_one_that_is_gone_is_replaced(self):
        looks = Looks()
        self.look(looks)
        for runs in (1, 2):  # it went home in the moment in which something was queued, or was killed
            self.came_and_went(runs)
            self.look(looks)
            self.assertEqual(self.woken, runs + 1)

    def test_after_three_that_brought_nothing_there_is_a_reason_until_the_next_press(self):
        (self.base / "supervisor-stderr.log").write_text("old\nTraceback\nMemoryError: 5\n", encoding="utf-8")
        looks = Looks()
        self.look(looks)
        for runs in (1, 2):
            self.came_and_went(runs)
            self.assertNotEqual(self.look(looks)[ENGINE].state, "failed")
        self.came_and_went(3)
        for _ in range(2):
            item = self.look(looks)[ENGINE]
            self.assertEqual((item.state, item.why, self.woken), ("failed", "unknown", 3))
        self.assertIn("MemoryError", item.detail)
        press(self.wish, self.base, ENGINE)
        self.assertNotEqual(self.look(looks)[ENGINE].state, "failed")
        self.assertEqual(self.woken, 4)

    def test_never_as_long_as_each_one_brings_something(self):
        looks = Looks()
        self.look(looks)
        (self.place / ".download").mkdir()
        for runs in range(1, 12):
            (self.place / ".download/engine.7z.part").write_bytes(b"x" * runs)
            self.came_and_went(runs)
            self.assertNotEqual(self.look(looks)[ENGINE].state, "failed", runs)
            self.assertEqual(self.woken, runs + 1)

    def test_presses_that_are_all_followed_do_not_add_up(self):
        looks = Looks()
        for runs in range(1, 6):  # the engine is tested again and again: no byte is loaded for that
            press(self.wish, self.base, ENGINE)
            self.assertNotEqual(self.look(looks)[ENGINE].state, "failed", runs)
            self.came_and_went(runs)
        self.assertEqual(self.woken, 5)

    def test_long_ago_does_not_count(self):
        looks, now = Looks(), [1000.0]
        with mock.patch.object(setup_state.time, "monotonic", side_effect=lambda: now[0]):
            self.look(looks)
            for runs in range(1, 6):
                now[0] += 301
                self.came_and_went(runs)
                self.assertNotEqual(self.look(looks)[ENGINE].state, "failed", runs)

    def test_one_that_never_begins_brought_nothing_either(self):
        looks, now = Looks(), [1000.0]
        with mock.patch.object(setup_state.time, "monotonic", side_effect=lambda: now[0]), \
                mock.patch.object(setup_state, "hold", side_effect=lambda path, wait=0: hold(path, 0)):
            for _ in range(4):
                item = self.look(looks)[ENGINE]
                now[0] += 31
        self.assertEqual((item.state, item.why, self.woken), ("failed", "unknown", 3))

    def test_one_that_windows_does_not_let_start_is_told_with_its_reason(self):
        def refused():
            error = OSError(22, "An Application Control policy has blocked this file")
            error.winerror = 4551
            raise error

        looks = Looks()
        for _ in range(3):
            items = looks.go_on(self.wish, self.base, self.entries, str(self.comfy), lambda _t: None, refused)
        self.assertEqual((items[0].state, items[0].why), ("failed", "sac"))
        self.assertIn("Application Control", items[0].detail)

    def test_a_pause_forgets_them(self):
        looks = Looks()
        self.look(looks)
        for runs in (1, 2, 3):
            self.came_and_went(runs)
            self.look(looks)
        self.wish.paused = True
        self.look(looks)
        self.wish.paused = False
        self.assertNotEqual(self.look(looks)[ENGINE].state, "failed")


class SentHome(SetupCase):
    def test_the_worker_is_asked_and_nobody_starts_another(self):
        lock = self.worker()

        def goes():
            while not (self.base / "tasks/quit").exists():
                time.sleep(0.02)
            lock.close()

        worker = threading.Thread(target=goes, daemon=True)
        worker.start()
        self.assertTrue(send_worker_home(self.base, wait=10))
        self.assertTrue(setup_state.sent_home(self.base))
        looks = Looks()
        self.look(looks)
        self.look(looks)
        self.assertEqual((self.woken, self.queued), (0, []))
        setup_state.let_worker_back(self.base)
        self.look(looks)
        self.assertEqual(self.woken, 1)

    def test_one_that_hangs_is_told(self):
        self.worker()
        self.assertFalse(send_worker_home(self.base, wait=0.3))

    def test_nobody_there_is_no_wait(self):
        began = time.monotonic()
        self.assertTrue(send_worker_home(self.base, wait=10))
        self.assertLess(time.monotonic() - began, 8)

    def test_a_note_that_was_left_behind_counts_for_two_minutes(self):
        send_worker_home(self.base, wait=1)
        note = self.base / "tasks/quit"
        for age, home in ((60, True), (130, False), (-600, False)):  # and one from a clock that was wrong
            os.utime(note, (time.time() - age,) * 2)
            self.assertEqual(setup_state.sent_home(self.base), home, age)
        clear_queue(self.base)
        self.assertFalse(note.exists())


class AfterAnUpdate(SetupCase):
    """A worker of 0.52 still runs: it is told by its pid, and knows neither the lock nor a wish."""

    def old(self, started=None, name="tasks-worker.json", key="pid"):
        write_json(self.base / name, {key: 4242})
        for patch in (mock.patch.object(supervisor, "pid_is_python", side_effect=lambda pid: pid == 4242 and self.runs),
                      mock.patch.object(supervisor, "process_started", return_value=started or time.time() - 600)):
            patch.start()
            self.addCleanup(patch.stop)
        self.runs = True

    def test_it_is_found_by_either_file(self):
        self.assertEqual(setup_state.old_worker(self.base), 0)
        self.old(name="tasks-status.json", key="worker_pid")
        self.assertEqual(setup_state.old_worker(self.base), 4242)

    def test_another_program_with_its_number_is_not_it(self):
        self.old(started=time.time() + 3600)
        self.assertEqual(setup_state.old_worker(self.base), 0)

    def test_one_that_holds_the_lock_is_not_old(self):
        self.old()
        write_json(self.base / "tasks-worker.json", {"pid": 4242, "lock": True})
        self.assertEqual(setup_state.old_worker(self.base), 0)

    def test_the_setup_waits_for_it_and_sends_it_home(self):
        self.old()
        write_json(self.base / "tasks/5-hers.running.json", {"id": "5-hers", "type": "download", "model_id": "x"})
        write_json(self.base / "tasks/6-hers.json", {"id": "6-hers", "type": "download", "model_id": "y"})
        looks = Looks()
        for _ in range(3):
            item = self.look(looks)[ENGINE]
        self.assertEqual((item.state, item.why, self.woken, self.queued), ("waiting", "other", 0, []))
        self.assertEqual(sorted(p.name for p in (self.base / "tasks").iterdir()),
                         ["5-hers.json.aside", "5-hers.running.json", "6-hers.json.aside", "cancel"])
        (self.base / "tasks/5-hers.running.json").unlink()  # so it does when it is told to cancel
        self.runs = False
        self.look(looks)
        self.assertEqual(self.woken, 1)
        self.assertEqual(read_json(self.base / "tasks/5-hers.json")["model_id"], "x")  # both go on in the new one
        self.assertTrue((self.base / "tasks/6-hers.json").exists())

    def test_one_that_owns_the_engine_ends_with_it_but_not_during_a_job(self):
        self.old(name="tasks-status.json", key="worker_pid")
        state = self.base / "server-state.json"
        for whose, busy, stops in ((4242, True, False), (17, False, False), (4242, False, True)):
            write_json(state, {"supervisor_pid": whose, "url": "http://127.0.0.1:1", "last_used": 5})
            with mock.patch.object(supervisor, "server_busy", return_value=busy):
                self.look(Looks())
            self.assertEqual(read_json(state), {"supervisor_pid": whose, "url": "http://127.0.0.1:1", "last_used": 5,
                                                **({"stop": True} if stops else {})})

    def test_an_installer_sends_it_home_too(self):
        self.old()
        write_json(self.base / "tasks/6-hers.json", {"id": "6-hers", "type": "download", "model_id": "y"})
        threading.Timer(0.3, lambda: setattr(self, "runs", False)).start()
        self.assertTrue(send_worker_home(self.base, wait=10))
        self.assertTrue((self.base / "tasks/6-hers.json").exists())

    def test_what_it_left_is_found(self):
        write_json(self.base / "tasks/6-hers.running.json", {"id": "6-hers", "type": "download", "model_id": "y"})
        write_json(self.base / "tasks/7-plan.json", {"id": "7-plan", "type": "download", "model_id": "y", "plan": True})
        self.assertEqual(setup_state.left_over(self.base, ""), {"6-hers"})
        lock = self.worker()
        self.assertEqual(setup_state.left_over(self.base, ""), set())
        lock.close()
        comfy_setup.set_engine(self.place, folder=ENGINE_FOLDER, step="unpacking")
        self.assertEqual(setup_state.left_over(self.base, str(self.comfy)), set())  # it would have to wait anyway
        self.engine()
        self.assertEqual(setup_state.left_over(self.base, str(self.comfy)), {"6-hers"})


class OneWindow(SetupCase):
    def window(self):
        p = subprocess.Popen([sys.executable, "-B", "-c", OLD_WINDOW, CORE, str(self.base)], stdout=subprocess.PIPE, text=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait, 10)
        self.addCleanup(p.kill)
        self.assertEqual(p.stdout.readline().strip(), "has")
        return p

    def test_the_old_window_lets_go_when_a_new_one_asks(self):
        old, new = self.window(), Host(self.base)
        self.assertTrue(new.take())
        self.assertEqual(old.wait(10), 0)
        self.assertFalse((self.base / setup_state.HOST_WANTED).exists())
        self.assertTrue(new.take())
        new.leave()
        self.assertFalse(new.ours)

    def test_a_request_that_was_left_behind(self):
        (self.base / setup_state.HOST_WANTED).write_text("", encoding="utf-8")  # that window was killed while it asked
        new = Host(self.base)
        self.addCleanup(new.leave)
        self.assertTrue(new.take(0))
        self.assertFalse(new.asked())

    def test_one_that_hangs_keeps_it_and_a_killed_one_does_not(self):
        lock = hold(self.base / setup_state.HOST_LOCK)
        new = Host(self.base)
        self.assertFalse(new.take(wait=0.2))
        self.assertFalse(new.asked())
        lock.close()
        self.assertTrue(new.take())
        new.leave()


if __name__ == "__main__":
    unittest.main()
