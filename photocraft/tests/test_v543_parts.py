# SPDX-License-Identifier: Apache-2.0
"""The setup and the files it does not own: a part that could not be deleted, a file that only looks like a part's, and the models the
person has already. The real App and the real worker's words, with files of a millionth of their size (test_setup_run.World)."""

import json
import shutil
import struct
import sys
import threading
import time
import unittest
from contextlib import suppress
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]
import test_setup_run as r  # noqa: E402
from roodini_photocraft import guide_card  # noqa: E402

from roodini import catalog, downloads, engine_removal, local_models, server, supervisor, uninstall_plan  # noqa: E402
from roodini.config import ENGINE_FOLDER, comfy_layout  # noqa: E402
from roodini.shared_files import read_json  # noqa: E402

UNET = "unet/RORem-unet.safetensors"
HELD = ["RORem-unet.safetensors"]
STILL = "“Remove people and large things” is still here. "


class TakenOff(r.World):
    def setUp(self):
        super().setUp()
        self.setup = self.begin()
        self.everything()
        for model in r.ALL:
            self.setup.worked(model, 1.0)
        self.setup.open()
        self.assertEqual(self.key(self.setup), "ready")
        self.models = catalog.default_models_root(self.comfy)

    def works(self, held=()):
        """The real worker does what waits in the queue. ``held``: the files that another program has open."""
        self.app.server.settings.save(self.app.paths.config)
        with (patch.object(catalog, "load_catalog", lambda *_a, **_k: list(self.app.catalog)), patch.object(supervisor.downloads, "HELD_FOR", 0.1),
              patch.object(supervisor.TaskWorker, "_is_held", staticmethod(lambda path: path.name in held))):
            worker = supervisor.TaskWorker(self.base, self.app.paths.config, supervisor.Logger(self.base / "worker.log", "test"))
            while [t for t in map(read_json, (self.base / "tasks").glob("*.json")) if t.get("type") == "remove"]:
                self.assertTrue(worker._next())
        return worker.status["history"][0]

    def row(self, part="people"):
        return next(row for row in self.setup.view().rows if row[0] == part)

    def said(self):
        return " ".join(self.setup.view().lines)

    def uninstalls(self, setup=None, app=None):
        """Manage models: the trash can, and yes (Service.uninstall)."""
        app, now = app or self.app, time.time()
        app.remove_model(r.PEOPLE, app.uninstall_plan(r.PEOPLE).goes)
        (setup or self.setup).leave_out(r.PEOPLE, now)
        self.key(setup or self.setup)

    def looks(self, times=3):
        for _ in range(times):
            self.key(self.setup)

    def test_it_could_not_be_deleted(self):
        """Another program had it open for longer than half a minute. In 0.54.2 the card said "not installed" from then on."""
        self.press(self.setup, "remove", "people")
        self.assertEqual((self.row()[2], guide_card._works(self.stored(), "people")), ("not installed", False))
        self.assertEqual(self.works(held=["RORem-unet.safetensors"])["code"], "held")
        self.key(self.setup)
        self.key(self.setup)
        self.assertTrue(guide_card._works(self.stored(), "people"))
        self.assertNotIn(r.PEOPLE, self.stored().left_out)
        self.assertEqual(self.row()[3][0], "remove", "It is here, and can be taken off again")
        self.assertIn(STILL + "RORem-unet.safetensors could not be changed.", self.said())
        self.assertEqual(self.setup.untested(), [], "It worked, so nobody has to try it out")
        self.press(self.setup, "remove", "people")
        self.assertNotIn("RORem-unet.safetensors", self.said())
        self.assertEqual(self.works()["state"], "done")
        for _ in range(3):
            self.key(self.setup)
        self.assertEqual((self.row()[2], (self.models / UNET).exists(), self.queued()), ("not installed", False, []))

    def test_whoever_comes_back_later_finds_it_there_too(self):
        self.press(self.setup, "remove", "people")
        self.setup.leave()
        self.works(held=["RORem-unet.safetensors"])
        self.setup = self.make()
        self.setup.start(0)
        self.key(self.setup)  # it looks before anybody opens the card
        self.setup.open()
        self.looks(2)
        self.assertEqual((self.row()[3][0], self.queued()), ("remove", []))
        self.assertIn(STILL, self.said())

    def test_the_reason_waits_until_somebody_opens_the_card(self):
        """The worker tries for half a minute. By then the card, which said "not installed", is closed. It says why once."""
        for pressed_in in ("the card", "Manage models"):
            with self.subTest(pressed_in):
                self.setup.open()
                self.key(self.setup)
                if pressed_in == "the card":
                    self.press(self.setup, "remove", "people")
                    self.press(self.setup, "close")
                else:
                    self.press(self.setup, "close")
                    self.uninstalls()
                self.works(held=HELD)
                self.looks(2)
                self.setup.open()
                self.key(self.setup)
                self.assertEqual(self.row()[3][0], "remove")
                self.assertIn(STILL, self.said())
                self.press(self.setup, "close")
                self.setup.open()
                self.key(self.setup)
                self.assertNotIn(STILL, self.said())

    def test_what_another_window_could_not_delete(self):
        """That window does not show the setup, and the part is wanted all the time. Its failure says nothing about a later press here."""
        app = self.make_app()
        second = self.make(app)
        self.assertFalse(second.start(0), "the first one shows the setup")
        for press in ("remove", "without"):
            with self.subTest(press):
                self.uninstalls(second, app)
                self.assertEqual(self.works(held=HELD)["code"], "held")
                self.looks(2)
                self.assertNotIn(r.PEOPLE, self.stored().left_out)
                time.sleep(0.02)
                self.press(self.setup, press, "people")
                self.looks()
                self.assertIn(r.PEOPLE, self.stored().left_out)
                self.assertNotIn(STILL, self.said())
                if press == "remove":
                    self.assertEqual(self.works()["state"], "done")
                    self.looks()
                    self.assertEqual((self.row()[2], (self.models / UNET).exists()), ("not installed", False))
                    self.assertNotIn(STILL, self.said(), "it was deleted")
                    self.press(self.setup, "get", "people")
                    self.model(r.PEOPLE)
                    self.setup.worked(r.PEOPLE, 1.0)
                    self.key(self.setup)

    def test_one_that_was_left_out_before_stays_out(self):
        """She goes on without the card, and deletes the large part later, for the room. That fails, and nothing else is different."""
        self.engine(cpu=True, why="nocard")
        self.assertEqual(self.key(self.setup), "nocard")
        self.press(self.setup, "no_card")
        self.engine(cpu=True, why="")  # tested once more, on the processor
        self.looks()
        self.setup.worked(r.SMALL, 9.0)
        before = (self.key(self.setup), sorted(self.stored().left_out), self.row(), self.setup.untested())
        self.assertIn(r.PEOPLE, before[1])
        self.uninstalls()
        self.setup.keep(r.PEOPLE)
        self.looks()
        self.assertIn(r.PEOPLE, self.stored().left_out, "Stop: it is not deleted, and that is all")
        self.uninstalls()
        self.assertEqual(self.works(held=HELD)["code"], "held")
        self.looks()
        self.assertEqual((self.key(self.setup), sorted(self.stored().left_out), self.row(), self.setup.untested()), before)

    def test_what_a_try_has_said_is_over_when_it_is_taken_off(self):
        """A tool that did not work is tried again, should its files stay. One that worked is not."""
        self.setup.tried(r.PEOPLE, {"ok": False, "seconds": 0.0, "why": ""})
        self.setup.open()
        self.key(self.setup)
        self.press(self.setup, "remove", "people")
        self.works(held=HELD)
        self.looks(2)
        self.assertEqual(self.setup.untested(), [r.PEOPLE])

    def test_wanted_again_while_the_worker_is_at_it(self):
        """The wrong line was pressed, and Get it at once. The worker reads 6 GB before it deletes anything, and stops."""
        (self.base / uninstall_plan.NOTES).unlink()
        self.press(self.setup, "remove", "people")
        real = uninstall_plan.is_the_listed

        def reads(path, spec, cancel=None, reading=None):
            if path.name in HELD:
                self.press(self.setup, "get", "people")
                time.sleep(0.25)  # the worker asks five times a second whether it has to stop
            return real(path, spec, cancel, reading)

        with patch.object(uninstall_plan, "is_the_listed", reads):
            self.assertEqual(self.works()["state"], "cancelled")
        self.looks()
        self.assertEqual(((self.models / UNET).exists(), self.queued(), self.setup.untested()), (True, [], [r.PEOPLE]))
        self.assertNotIn(r.PEOPLE, self.stored().left_out)

    def test_wanted_again_while_the_worker_is_at_another_one(self):
        self.press(self.setup, "remove", "people")
        r.write_json(self.base / "tasks-status.json", {"current": {"type": "remove", "model_id": r.CHANGE}, "history": []})
        self.press(self.setup, "get", "people")
        self.assertFalse((self.base / "tasks/cancel").exists(), "that one goes on")
        self.assertEqual(self.stored().leaving, {}, "and what becomes of the first press is no matter any more")

    def test_pressed_twice(self):
        """In the card, and in Manage models while the worker still tries. It was wanted until the first press."""
        self.press(self.setup, "remove", "people")
        self.uninstalls()
        self.works(held=HELD)
        self.looks(2)
        self.assertNotIn(r.PEOPLE, self.stored().left_out)
        self.assertIn(STILL, self.said())

    def test_going_on_without_the_card_is_an_answer_too(self):
        """It waits for the worker, and she finds out that the card does not do."""
        self.press(self.setup, "remove", "people")
        self.engine(cpu=True, why="nocard")
        self.assertEqual(self.key(self.setup), "nocard")
        self.press(self.setup, "no_card")
        self.engine(cpu=True, why="")
        self.assertEqual(self.works(held=HELD)["code"], "held")
        self.looks()
        self.assertIn(r.PEOPLE, self.stored().left_out)
        self.assertNotIn(STILL, self.said())

    def test_set_up_again_after_somebody_deleted_the_engine(self):
        """All of it is loaded again, so all of it is tried again."""
        shutil.rmtree(self.place)
        self.setup.open()
        self.looks(2)
        self.assertEqual(self.key(self.setup), "plan")
        self.press(self.setup, "start")
        self.everything()
        self.looks(2)
        self.assertEqual(sorted(self.setup.untested()), sorted(r.ALL))

    def test_going_on_without_it_afterwards_is_an_answer_of_its_own(self):
        """What the worker said before that is over, however long it stays in its history."""
        self.press(self.setup, "remove", "people")
        self.works(held=["RORem-unet.safetensors"])
        self.key(self.setup)
        self.press(self.setup, "without", "people")
        for _ in range(3):
            self.key(self.setup)
        self.assertIn(r.PEOPLE, self.stored().left_out)

    def test_uninstalled_in_manage_models(self):
        """The same worker, and the same half minute."""
        self.uninstalls()
        self.assertIn(r.PEOPLE, self.stored().left_out)
        self.works(held=HELD)
        self.key(self.setup)
        self.assertNotIn(r.PEOPLE, self.stored().left_out)
        self.uninstalls()
        self.setup.keep(r.PEOPLE)
        self.key(self.setup)
        self.assertNotIn(r.PEOPLE, self.stored().left_out, "Stop, before it began")

    def test_an_answer_about_another_comfyui_or_about_nothing(self):
        self.press(self.setup, "remove", "people")
        self.works(held=["RORem-unet.safetensors"])
        said = read_json(self.base / "tasks-status.json")
        for change, why in (({"models_root": str(self.root / "elsewhere" / "models")}, "another ComfyUI"), ({"type": "download"}, "a download"),
                            ({"finished": "soon"}, "no time"), ({"finished": time.time() - 60}, "an older one")):
            with self.subTest(why):
                r.write_json(self.base / "tasks-status.json", {**said, "history": [{**said["history"][0], **change}]})
                self.key(self.setup)
                self.assertIn(r.PEOPLE, self.stored().left_out)
        r.write_json(self.base / "tasks-status.json", said)
        unet = self.models / UNET
        unet.rename(unet.with_suffix(".away"))
        self.key(self.setup)
        self.assertIn(r.PEOPLE, self.stored().left_out, "It is not here: its drive may be away")
        unet.with_suffix(".away").rename(unet)
        r.write_json(self.base / "tasks-status.json", {**said, "history": [{**said["history"][0], "state": "cancelled"}]})
        self.key(self.setup)
        self.assertNotIn(r.PEOPLE, self.stored().left_out, "Somebody has stopped it, and it is here")
        self.assertNotIn(STILL, self.said(), "and knows why")
        self.press(self.setup, "remove", "people")
        r.write_json(self.base / "tasks-status.json", {**said, "history": [{**said["history"][0], "state": "done", "finished": time.time() + 1}]})
        self.looks(2)
        self.assertEqual((r.PEOPLE in self.stored().left_out, self.stored().leaving), (True, {}), "it was deleted")

    def test_a_file_of_the_same_name_and_size_is_not_taken_off(self):
        """"Take it off" asks nothing. Somebody has trained RORem further and saved it over the listed one, and nothing of that is noted."""
        (self.base / uninstall_plan.NOTES).unlink()
        unet = self.models / UNET
        unet.write_bytes(unet.read_bytes()[::-1])
        self.press(self.setup, "remove", "people")
        self.assertEqual(self.works()["code"], "kept")
        self.key(self.setup)
        self.key(self.setup)
        self.assertTrue(unet.exists())
        self.assertEqual(self.row()[3][0], "remove")
        self.assertIn(f"{STILL}Nothing was deleted: {unet} has the name and the size", self.said())
        self.press(self.setup, "remove", "change")
        self.assertEqual(self.works()["state"], "done", "What an older version has loaded goes")

    def test_nor_deleted_with_the_engine(self):
        """It goes into the folder with what may be hers. The card has a bar for the time it takes to read the files."""
        (self.base / uninstall_plan.NOTES).unlink()
        unet, seen = self.models / UNET, []
        unet.write_bytes(unet.read_bytes()[::-1])
        real, real_off, steps, tries = uninstall_plan.not_the_listed, engine_removal.take_off, [], []

        def watched(*args):
            reading = args[-1]
            out = real(*args[:-1], lambda done, total: (reading(done, total), steps.append(self.setup._progress)))
            seen.extend([out, len(steps)])
            return out

        def take_off(place, parts, say, **more):
            def told(done, total):
                say(done, total)
                steps.append(self.setup._progress)
            tries.append(1)
            if len(tries) == 1:  # another program holds a file for longer than half a minute: it begins once more
                told(0, 100), told(50, 100)
                raise engine_removal.Busy("held")
            return real_off(place, parts, told, **more)

        with patch.object(uninstall_plan, "not_the_listed", watched), patch.object(engine_removal, "take_off", take_off), patch.object(r.setup_run.time, "sleep"):
            self.press(self.setup, "off_yes")
        self.assertEqual((self.key(self.setup), seen[0], len(tries)), ("gone", {UNET}, 2))
        reads, goes = steps[:seen[1]], steps[seen[1]:]
        self.assertEqual(steps, sorted(steps), "the bar never goes back")
        self.assertTrue(len(set(reads)) > 3 and max(reads) <= 0.8 <= min(goes), steps)
        self.assertGreater(max(reads), 0.4, "of small files only the beginning is told")
        kept = sorted(p.relative_to(self.place / "kept/models").as_posix() for p in (self.place / "kept/models").rglob("*") if p.is_file())
        self.assertEqual(kept, sorted([UNET, "clip/clip_l.safetensors", "vae_approx/taesdxl_decoder.pth", "vae_approx/taesd_decoder.pth"]))


class WhileItReads(TakenOff):
    """The AI goes, and the files that nobody has noted are read before: up to 13 GB."""

    def setUp(self):
        super().setUp()
        (self.base / uninstall_plan.NOTES).unlink()
        self.reading, self.go_on, self.stopped, real = threading.Event(), threading.Event(), threading.Event(), downloads._sha256_of
        self.addCleanup(self.go_on.set)

        def slow(path, cancel=None, checking=None):
            self.reading.set()
            while not self.go_on.is_set():
                if cancel and cancel():
                    self.stopped.set()
                    raise downloads.DownloadError("cancelled", "cancelled during verification")
                time.sleep(0.01)
            return real(path, cancel, checking)

        self.patch(patch.object(downloads, "_sha256_of", slow))
        self.setup.act("off_yes")
        self.assertTrue(self.reading.wait(20))

    def test_no_job_starts_the_engine(self):
        """Remove is pressed meanwhile. The engine would start, and go under the job."""
        started, srv = [], self.app.server
        with (patch.object(srv, "is_healthy", Mock(return_value=False)), patch.object(server, "port_answers", Mock(return_value=False)),
              patch.object(server, "port_free", Mock(return_value=True)), patch.object(srv, "_runs_already", Mock(return_value="")),
              patch.object(srv, "_launch", Mock(side_effect=lambda *_: started.append(1))), suppress(Exception)):
            srv.ensure_running()
        self.assertEqual((started, comfy_layout(self.comfy)), ([], None))
        self.go_on.set()
        self.assertEqual((self.key(self.setup), self.comfy.exists()), ("gone", False))

    def test_photocraft_is_closed(self):
        """The next start goes on."""
        began = time.monotonic()
        self.setup.leave()
        self.assertLess(time.monotonic() - began, 5, "nobody waits until all of it is read")
        self.assertTrue(self.stopped.wait(5), "nor is it read any further")
        self.assertTrue(self.comfy.exists())
        self.go_on.set()
        self.setup = self.make()
        self.setup.start(0)
        self.looks()
        self.assertFalse(self.comfy.exists())


for _name in [n for n in dir(TakenOff) if n.startswith("test_")]:
    setattr(WhileItReads, _name, None)  # these are asked once, there


class HerOwnModels(r.World):
    def test_they_are_in_the_lists_at_once(self):
        """She already has ComfyUI, with a model of her own. In 0.54.2 the lists showed it only when the first part had arrived."""
        where = self.root / "AI"
        self.engine(where=where)
        (where / "roodini-engine.json").unlink()
        hers = where / ENGINE_FOLDER
        self.theirs = [hers]
        head = json.dumps({"model.diffusion_model.input_blocks.0.0.weight": {"dtype": "F16", "shape": [320, 4, 3, 3], "data_offsets": [0, 0]},
                           "model.diffusion_model.label_emb.0.0.weight": {"dtype": "F16", "shape": [1280, 2816], "data_offsets": [0, 0]}}).encode()
        mine = catalog.default_models_root(hers) / "checkpoints/mine.safetensors"
        mine.parent.mkdir(parents=True, exist_ok=True)
        mine.write_bytes(struct.pack("<Q", len(head)) + head)
        self.app.queue_node_install = Mock()
        setup = self.make(sample=False)
        self.assertTrue(setup.start(0))
        self.assertEqual(self.key(setup), "plan")
        self.press(setup, "ways")
        self.press(setup, "use", "theirs")
        self.press(setup, "use")
        own = lambda: [e.files[0].dest for e in self.app.catalog if e.source == local_models.SOURCE]  # noqa: E731
        self.assertEqual(own(), [])
        real, readers = self.app.look_for_own_files, []
        with patch.object(self.app, "look_for_own_files", lambda: (readers.append(threading.current_thread()), real())):
            self.press(setup, "start")
        self.assertEqual((self.app.settings.comfy_dir, own()), (str(hers), ["checkpoints/mine.safetensors"]))
        self.assertNotIn(setup._thread, readers, "it would hold up the card")
        mine.unlink()
        self.app.settings.remote_fibo = True
        self.app.look_for_own_files()
        self.assertEqual(own(), ["checkpoints/mine.safetensors"], "the list of another computer is none of its business")
        self.app.settings.remote_fibo = False
        self.app.look_for_own_files()
        self.assertEqual(own(), [])

    def test_the_comfyui_she_had_before_takes_over_again(self):
        """The AI is taken off, and the tools go back to the one they worked with. Its models come back into the lists, too."""
        setup = self.begin()
        self.everything()
        self.key(setup)
        old = self.root / "AI"
        self.engine(where=old)
        setup.wish.previous = ""
        with patch.object(setup.app, "look_for_own_files", Mock()) as look:
            setup.open()
            self.key(setup)
            setup.wish.previous = str(old / ENGINE_FOLDER)
            with patch.object(setup, "_use_the_new_engine", Mock()):
                self.press(setup, "off_yes")
            self.assertEqual(self.key(setup), "gone")
        self.assertEqual((self.app.settings.comfy_dir, look.call_count), (str(old / ENGINE_FOLDER), 1))


if __name__ == "__main__":
    unittest.main()
