# SPDX-License-Identifier: Apache-2.0
"""What can happen while Roodini sets itself up, one situation at a time: a window that shows the setup, the worker, a line
that breaks and an engine of a few files (setup_world.py)."""

import shutil
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from roodini import catalog, comfy_setup, downloads, setup_state, supervisor
from roodini.config import ENGINE_STATE_FILE, UNPACK_MARKERS, comfy_layout, engine_state, raw_layout
from roodini.setup_state import ENGINE, Host, Looks, Wish, clear_queue, go_without_card, press
from roodini.shared_files import hold
from tests.setup_world import ARCHIVE, DREAM, LAMA, LIB_FILES, MB, MODELS, ROREM, SELECT, Stage, finished, make_stock

ALL_MODELS = sum(MODELS.values()) * MB


def setUpModule():
    global STOCK, _folder
    _folder = tempfile.TemporaryDirectory()
    STOCK = make_stock(Path(_folder.name) / "stock")


def tearDownModule():
    _folder.cleanup()


class SituationCase(unittest.TestCase):
    def stage(self, **facts):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.archive = (STOCK / ARCHIVE).stat().st_size
        return Stage(self, STOCK, Path(folder.name) / "Zofia Węgłowska", **facts)

    def wait_for(self, reached, limit=60.0):
        end = time.monotonic() + limit
        while not reached():
            self.assertLess(time.monotonic(), end, "never happened")
            time.sleep(0.02)

    def loaded(self, stage, most, twice=1.05, under_way=0.3 * MB):
        """At most ``most`` bytes came over the line, apart from what was ``under_way`` at a cut."""
        self.assertLessEqual(stage.line.sent, most * twice + under_way)


class TheEngine(SituationCase):
    def test_all_of_it_in_its_order(self):
        s = self.stage()
        s.until(finished)
        self.assertEqual(s.order(), [ENGINE, *MODELS])
        self.assertIn("RTX 4060", engine_state(s.place)["device"])
        self.assertEqual(s.world.tests, [False])
        self.loaded(s, self.archive + ALL_MODELS, 1.0)
        self.assertGreater(Wish.load(s.base).finished, 0)
        self.assertEqual(list((s.base / "tasks").glob("*.json")), [])
        self.assertEqual(sorted(p.name for p in s.place.iterdir()), [".roodini.lock", s.comfy.name, ENGINE_STATE_FILE])
        self.assertEqual(catalog.default_models_root(str(s.comfy)), s.models)

    def test_a_scanner_that_takes_a_file(self):
        s = self.stage()
        s.world.after_unpacking = lambda comfy: (comfy / "ComfyUI/lib/f007.txt").unlink()
        items = s.until(lambda i: i[ENGINE].state == "failed")
        time.sleep(0.5)
        self.assertEqual(items[ENGINE].why, "scanner")
        self.assertIn("f007", items[ENGINE].detail)
        self.assertEqual({items[m].state for m in MODELS}, {"held"})
        self.loaded(s, self.archive, 1.0)
        s.world.after_unpacking = lambda comfy: None
        press(s.wish, s.base, ENGINE)
        s.until(finished)
        self.assertEqual(engine_state(s.place)["step"], "done")
        self.assertTrue((s.comfy / "ComfyUI/lib/f007.txt").is_file())

    def test_one_that_does_not_start_is_found_out_before_the_large_models(self):
        s = self.stage(card="sac")
        items = s.until(lambda i: i[ENGINE].state == "failed")
        time.sleep(0.5)
        self.assertEqual((items[ENGINE].why, items[ROREM].state), ("sac", "held"))
        self.assertEqual(s.world.tests, [False])  # blocked with the card is blocked without it
        self.loaded(s, self.archive, 1.0)
        self.assertIsNone(comfy_layout(s.comfy))
        s.close()  # the next start: only the files are left
        shown = setup_state.standing(Wish.load(s.base), s.base, s.world.entries, str(s.comfy))[0]
        self.assertEqual((shown.state, shown.why), ("failed", "sac"))

    def test_one_that_an_older_roodini_left_half_unpacked(self):
        s = self.stage()
        s.engine_there(lib=20)
        mine = s.models / "checkpoints/mine.safetensors"
        mine.parent.mkdir(parents=True)
        mine.write_bytes(b"4 GB")
        (s.place / UNPACK_MARKERS[0]).write_text("unpacking\n", encoding="utf-8")
        self.assertIsNotNone(raw_layout(s.comfy))
        self.assertIsNone(comfy_layout(s.comfy))
        s.until(finished)
        self.assertEqual(mine.read_bytes(), b"4 GB")
        self.assertTrue((s.comfy / f"ComfyUI/lib/f{LIB_FILES - 1:03d}.txt").is_file())
        self.assertFalse((s.place / UNPACK_MARKERS[0]).exists())

    def test_a_whole_one_from_before_is_used(self):
        s = self.stage()
        s.engine_there()
        s.until(finished)
        self.loaded(s, ALL_MODELS, 1.0)

    def test_the_part_of_another_version_is_not_continued(self):
        s = self.stage(models=[LAMA])
        (s.place / ".download").mkdir(parents=True)
        (s.place / ".download" / (ARCHIVE + ".part")).write_bytes(b"old" * 1000)
        comfy_setup.set_engine(s.place, step="loading", folder=s.comfy.name, sha256="0" * 64)
        s.until(finished)
        self.assertEqual(s.line.seen[0], ("", 0))
        self.loaded(s, self.archive + MODELS[LAMA] * MB, 1.0)

    def test_a_state_file_that_a_power_cut_ruined(self):
        s = self.stage(models=[LAMA])
        s.engine_there(lib=20)
        (s.place / ENGINE_STATE_FILE).write_bytes(b"\0" * 200)
        self.assertIsNone(comfy_layout(s.comfy))
        s.until(finished)
        self.assertEqual(engine_state(s.place)["step"], "done")
        self.assertTrue((s.comfy / f"ComfyUI/lib/f{LIB_FILES - 1:03d}.txt").is_file())

    def test_a_repair_and_an_update_in_the_middle_of_it(self):
        s = self.stage(models=[LAMA])
        s.until(finished)
        own = {"output/mine.png": b"1", "user/default/workflow.json": b"2", "models/loras/own.safetensors": b"3"}
        for name, data in own.items():
            (s.comfy / "ComfyUI" / name).parent.mkdir(parents=True, exist_ok=True)
            (s.comfy / "ComfyUI" / name).write_bytes(data)
        (s.comfy / "ComfyUI/lib/f007.txt").unlink()
        s.line.rate, s.line.sent, s.line.crawls_from = 1.5 * MB, 0, 1.2 * MB
        press(s.wish, s.base, ENGINE, fresh=True)
        s.until(lambda i: s.current().get("state") == "downloading" and s.current().get("done", 0) > 1.1 * MB)
        self.assertIsNotNone(comfy_layout(s.comfy), "it works until its successor is here")
        # The files the worker runs from are replaced: it is sent home.
        (s.base / "tasks/quit").write_text("", encoding="utf-8")
        self.wait_for(lambda: not s.current())
        self.assertEqual(s.worker.pending(), [])
        s.leave()
        self.assertGreater(setup_state.bytes_there(s.wish, ENGINE, s.world.entries, ""), 1.1 * MB)
        clear_queue(s.base)  # the new version starts
        self.assertEqual(list((s.base / "tasks").glob("*")), [])
        s.wish, s.looks, s.line.rate, s.line.crawls_from = Wish.load(s.base), Looks(), 200 * MB, float("inf")
        s.until(finished)
        self.assertEqual(engine_state(s.place)["fresh"], s.wish.fresh)
        self.loaded(s, self.archive, under_way=0.6 * MB)  # a Mac's sockets hold up to 0.5 MB; from the beginning it would be 1.1 more
        self.assertTrue((s.comfy / "ComfyUI/lib/f007.txt").is_file())
        self.assertEqual({n: (s.comfy / "ComfyUI" / n).read_bytes() for n in own}, own)
        self.assertTrue((s.models / f"checkpoints/{LAMA}.safetensors").is_file())

    def test_a_repair_that_is_cut_off_while_the_new_engine_is_unpacked(self):
        """Whoever goes on with it knows that this is the engine that was asked for. Else a sound one would stand there as if a virus
        scanner had taken it away."""
        s = self.stage(models=[LAMA])
        s.until(finished)
        s.world.unpack_pause, s.line.sent = 0.2, 0
        press(s.wish, s.base, ENGINE, fresh=True)
        s.until(lambda i: s.current().get("state") == "unpacking")
        (s.base / "tasks/quit").write_text("", encoding="utf-8")
        self.wait_for(lambda: not s.current())
        s.leave()
        self.assertEqual(engine_state(s.place)["step"], "unpacking")
        s.world.unpack_pause = 0.0
        clear_queue(s.base)
        s.wish, s.looks = Wish.load(s.base), Looks()
        s.until(finished)
        self.assertEqual((engine_state(s.place)["step"], engine_state(s.place)["fresh"]), ("done", s.wish.fresh))
        self.loaded(s, self.archive)

    def test_a_repair_that_gimps_roodini_has_done_since_is_not_done_again(self):
        s = self.stage(models=[])
        s.until(finished)
        press(s.wish, s.base, ENGINE, fresh=True)
        comfy_setup.set_engine(s.place, fresh=f"{float(s.wish.fresh) + 5:.3f}")  # both share it, and that one was later
        sent = s.line.sent
        s.queue(setup_state.task_for(s.wish, ENGINE))  # Check everything
        self.wait_for(lambda: len(s.world.tests) == 2 and not s.busy())
        self.assertEqual((s.look()[ENGINE].state, s.line.sent), ("done", sent))

    def test_do_it_again_needs_no_second_download(self):
        s = self.stage(models=[LAMA], card="damaged")
        s.until(lambda i: i[ENGINE].state == "failed")
        s.world.card, s.line.sent = "", 0
        press(s.wish, s.base, ENGINE, fresh=True)
        s.until(finished)
        self.loaded(s, MODELS[LAMA] * MB, 1.0)
        self.assertFalse((s.place / ".download").exists())

    def test_another_roodini_sets_up_the_same_one(self):
        s = self.stage(models=[LAMA])
        s.place.mkdir(parents=True)
        other = hold(s.place / ".roodini.lock")
        items = s.until(lambda i: i[ENGINE].state == "waiting")
        self.assertEqual(items[ENGINE].why, "other")
        self.assertEqual(s.line.sent, 0)
        s.engine_there()  # that is what the other one did meanwhile
        other.close()
        s.until(finished)
        self.loaded(s, MODELS[LAMA] * MB, 1.0)

    def test_a_drive_that_is_not_there_yet(self):
        s, gone = self.stage(models=[LAMA]), [True]
        with mock.patch.object(downloads, "drive_gone", side_effect=lambda _p: gone[0]):
            items = s.until(lambda i: i[ENGINE].state == "waiting")
            self.assertEqual(items[ENGINE].why, "drive")
            gone[0] = False
            s.until(finished)

    def test_a_drive_that_goes_when_the_engine_was_there_already(self):
        s, gone = self.stage(models=[LAMA, ROREM], rate=3), [False]
        aside = s.place.with_name("away")
        with mock.patch.object(downloads, "drive_gone", side_effect=lambda _p: gone[0]):
            s.until(lambda i: i[ROREM].state == "running" and i[ROREM].here > MB)
            s.leave()  # PhotoCraft was closed, and the drive is not there when it opens again
            s.place.rename(aside)
            gone[0], s.looks = True, Looks()
            for _ in range(3):
                items = s.look()
            self.assertEqual([(i.state, i.why) for i in items.values()], [("waiting", "drive"), ("held", ""), ("held", "")])
            aside.rename(s.place)
            gone[0], sent, s.line.rate = False, s.line.sent, 200 * MB
            s.until(finished)
        self.assertLess(s.line.sent - sent, (MODELS[ROREM] - 0.5) * MB)
        self.assertEqual(s.world.tests, [False])

    def test_a_file_of_it_that_a_program_holds(self):
        s, held = self.stage(models=[LAMA]), [True]

        def scanned(_comfy):
            if held[0]:
                raise PermissionError(13, "used by another process")

        s.world.after_unpacking = scanned
        s.until(lambda i: s.current().get("state") == "unpacking")
        items = s.until(lambda i: i[ENGINE].state == "waiting")  # not told at once: a scanner is done in a moment
        self.assertEqual(items[ENGINE].why, "held")
        held[0] = False
        s.until(finished)
        self.loaded(s, self.archive + MODELS[LAMA] * MB, 1.0)

    def test_a_drive_that_gets_full_while_it_is_unpacked(self):
        s, full, usage = self.stage(models=[LAMA]), [True], shutil.disk_usage

        def no_room(_comfy):
            if full[0]:
                raise OSError(28, "No space left on device")

        def left(path):
            now = usage(path)
            return SimpleNamespace(total=now.total, used=now.used,
                                   free=1000 if full[0] and s.current().get("state") == "unpacking" else now.free)

        s.world.after_unpacking = no_room
        with mock.patch.object(shutil, "disk_usage", left):
            items = s.until(lambda i: i[ENGINE].state == "waiting")
            self.assertEqual(items[ENGINE].why, "disk")
            self.assertGreater(items[ENGINE].need, 0)
            full[0] = False
            s.until(finished)
        self.loaded(s, self.archive + MODELS[LAMA] * MB, 1.0)


class TheCard(SituationCase):
    def test_a_driver_that_is_too_old_and_then_a_new_one(self):
        s = self.stage(card="driver")
        s.until(finished)
        said = engine_state(s.place)
        self.assertEqual((said["step"], said["cpu"], said["why"]), ("done", True, "driver"))
        self.assertEqual(s.order(), [ENGINE, *MODELS])  # the rest is loaded while the person gets the driver
        s.world.card, s.line.sent, used = "", 0, []
        press(s.wish, s.base, ENGINE)

        def again(items):
            used.append(comfy_layout(s.comfy) is not None)
            return engine_state(s.place).get("why") == "" and finished(items)

        s.until(again)
        self.assertEqual((engine_state(s.place)["cpu"], all(used), s.line.sent), (False, True, 0))
        self.assertEqual(s.world.tests, [False, True, False])

    def test_the_same_answer_a_second_time_is_an_answer(self):
        s = self.stage(models=[LAMA], card="driver")
        s.until(finished)
        with mock.patch.object(setup_state.time, "time", return_value=time.time() - 86400):  # also when the clock is set back
            press(s.wish, s.base, ENGINE)
            s.until(lambda i: len(s.world.tests) == 4 and finished(i))
            time.sleep(0.5)
            self.assertTrue(finished(s.look()))
        self.assertEqual(len(s.world.tests), 4)  # and nobody tests it a third time

    def test_a_card_that_is_not_seen(self):
        s = self.stage(card="nocard")
        s.until(lambda i: i[LAMA].state == "done")
        time.sleep(0.6)
        items, sent = s.look(), s.line.sent
        self.assertEqual({items[m].state for m in (SELECT, DREAM, ROREM)}, {"held"})
        self.loaded(s, self.archive + MODELS[LAMA] * MB, 1.0)
        go_without_card(s.wish, s.base)
        s.until(finished)
        self.assertGreater(s.wish.finished, 0)
        self.assertEqual(s.line.sent, sent)
        self.wait_for(lambda: not list((s.base / "tasks").glob("*.json")))

    def test_a_computer_without_one(self):
        for how in ("build", "word"):
            with self.subTest(how):
                s = self.stage(models=[LAMA], card="nocard")
                if how == "build":
                    s.wish.build = "cpu"
                else:
                    s.wish.cpu = True
                s.wish.save(s.base)
                s.until(finished)
                said = engine_state(s.place)
                self.assertEqual((said["cpu"], said["why"], s.world.tests), (True, "", [True]))


class TheOrder(SituationCase):
    def test_get_it_first(self):
        s = self.stage(own=False, rate=2)
        s.until(lambda i: i[SELECT].state == "running" and i[SELECT].here > 0.5 * MB)
        half = s.look()[SELECT].here
        s.wish.first = ROREM
        s.wish.save(s.base)
        s.until(lambda i: i[ROREM].state == "running")
        self.assertGreaterEqual(s.look()[SELECT].here, half)
        s.line.rate = 200 * MB
        s.until(finished)
        self.assertEqual(s.order(), [LAMA, ROREM, SELECT, DREAM])
        self.loaded(s, ALL_MODELS)

    def test_but_never_before_the_engine(self):
        s = self.stage(models=[LAMA, SELECT, ROREM], rate=20)
        s.wish.first = ROREM
        s.wish.save(s.base)
        s.until(finished)
        self.assertEqual(s.order(), [ENGINE, ROREM, LAMA, SELECT])

    def test_a_download_of_her_own_goes_before_the_setup(self):
        s = self.stage(own=False, models=[LAMA, SELECT, ROREM], rate=2)
        s.until(lambda i: i[SELECT].state == "running" and i[SELECT].here > 0.3 * MB)
        s.queue(s.world.download_task(DREAM, s.models))
        self.wait_for(lambda: s.current().get("model_id") == DREAM)
        s.line.rate = 200 * MB
        s.until(finished)
        self.assertEqual(s.order(), [LAMA, DREAM, SELECT, ROREM])
        self.loaded(s, ALL_MODELS)

    def test_a_pause_does_not_change_it(self):
        s = self.stage(own=False, rate=0.4)
        s.until(lambda i: i[LAMA].state == "running" and i[LAMA].here > 0)
        s.wish.paused = True
        s.wish.save(s.base)
        self.wait_for(lambda: not s.current())
        self.assertEqual(s.worker.pending(), [])
        s.wish.paused, s.line.rate = False, 200 * MB
        s.wish.save(s.base)
        time.sleep(1.5)  # nobody looks or queues: the worker goes on alone
        s.until(finished)
        self.assertEqual(s.order(), list(MODELS))

    def test_no_window_shows_it_any_more(self):
        s = self.stage(own=False, models=[LAMA, SELECT], rate=0.4)
        s.start(host_gone=0.8)
        s.until(lambda i: i[LAMA].state == "running" and i[LAMA].here > 0.1 * MB)
        s.host.leave()
        self.wait_for(lambda: not s.current())
        time.sleep(0.5)
        self.assertEqual(s.current(), {})
        self.assertEqual(len(list((s.base / "tasks").glob("*.json"))), 2)
        s.line.rate = 200 * MB
        s.queue(s.world.download_task(DREAM, s.models))  # Manage models: not a part of the setup, it goes on
        self.wait_for(lambda: s.order() == [DREAM])
        s.host = Host(s.base)
        self.assertTrue(s.host.take())
        s.until(finished)
        self.assertEqual(s.order(), [DREAM, LAMA, SELECT])

    def test_a_part_that_is_taken_out_while_it_loads(self):
        s = self.stage(own=False, models=[LAMA, ROREM], rate=2)
        s.until(lambda i: i[ROREM].state == "running" and i[ROREM].here > 0.3 * MB)
        s.wish.left_out.append(ROREM)
        s.wish.save(s.base)
        self.wait_for(lambda: not s.current())
        self.assertEqual(list((s.base / "tasks").glob("*.json")), [])
        s.until(finished)
        self.assertTrue((s.models / f"checkpoints/{ROREM}.safetensors.part").is_file())


class OnTheWay(SituationCase):
    def test_a_model_that_was_deleted_does_not_come_back(self):
        s = self.stage(own=False)
        s.until(lambda i: i[LAMA].state == "done")
        (s.models / f"checkpoints/{LAMA}.safetensors").unlink()
        items = s.until(finished)
        self.assertEqual((items[LAMA].state, items[ROREM].state), ("removed", "done"))

    def test_a_scanner_that_takes_a_model_as_soon_as_it_is_here(self):
        s = self.stage(own=False, models=[LAMA, SELECT])
        real = supervisor.TaskWorker._finish

        def finish(worker, task, *a, **k):  # before anybody could look
            if task.get("model_id") == LAMA:
                (s.models / f"checkpoints/{LAMA}.safetensors").unlink()
            real(worker, task, *a, **k)

        with mock.patch.object(supervisor.TaskWorker, "_finish", finish), mock.patch.object(Looks, "go_on", self.not_seen(LAMA)):
            items = s.until(lambda i: i[SELECT].state == "done")
            time.sleep(0.5)
            items = s.look()
        self.assertEqual((items[LAMA].state, items[LAMA].why), ("failed", "scanner"))
        self.loaded(s, (MODELS[LAMA] + MODELS[SELECT]) * MB, 1.0)  # once, not again and again

    @staticmethod
    def not_seen(model, real=Looks.go_on):
        """The looks of a window that never fell into the moment in which the file was there."""
        def go_on(looks, wish, *a, **k):
            items = real(looks, wish, *a, **k)
            wish.got.pop(model, None)
            return items
        return go_on

    def test_a_full_drive(self):
        s = self.stage(own=False, models=[LAMA])
        with mock.patch.object(downloads.shutil, "disk_usage", return_value=SimpleNamespace(free=1000)):
            items = s.until(lambda i: i[LAMA].state == "waiting")
            self.assertEqual(items[LAMA].why, "disk")
            self.assertGreater(items[LAMA].need, 0.9 * MB)
        s.until(finished)

    def test_try_now(self):
        s = self.stage(own=False, models=[LAMA], faults={"error": 1.0})
        s.start()
        s.worker.PAUSES = (30.0,)
        items = s.until(lambda i: i[LAMA].state == "waiting")
        self.assertEqual((items[LAMA].why, items[LAMA].host), ("network", "127.0.0.1"))
        self.assertAlmostEqual(items[LAMA].until, time.time() + 30, delta=5)
        s.line.faults, began = {}, time.monotonic()
        press(s.wish, s.base, LAMA)
        s.until(finished)
        self.assertLess(time.monotonic() - began, 15)

    def test_what_only_the_person_can_end_is_told_once_and_kept(self):
        s = self.stage(own=False, models=[LAMA, SELECT])
        s.line.script[:] = ["missing", "missing"]
        items = s.until(lambda i: i[LAMA].state == "failed" and i[SELECT].state == "done")
        self.assertEqual(items[LAMA].why, "notfound")
        asked = len(s.line.seen)
        time.sleep(0.6)
        s.look()
        self.assertEqual(len(s.line.seen), asked)  # nobody tries it again behind her back
        press(s.wish, s.base, LAMA)
        s.until(finished)

    def test_a_clock_that_is_set_back(self):
        s = self.stage(own=False, models=[LAMA])
        s.line.script[:] = ["missing", "missing"]
        s.until(lambda i: i[LAMA].state == "failed")
        with mock.patch.object(setup_state.time, "time", return_value=time.time() - 86400):
            press(s.wish, s.base, LAMA)
            self.assertNotEqual(s.look()[LAMA].state, "failed")
            s.until(finished)


if __name__ == "__main__":
    unittest.main()
