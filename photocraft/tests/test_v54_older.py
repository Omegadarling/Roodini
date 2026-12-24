"""An engine that an older Roodini has put in place, on the cards of the setup, and models that lie behind a link."""
import os
import subprocess
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]
import test_setup_run as world  # noqa: E402

from roodini import catalog, comfy_setup, engine_doctor, engine_folder, supervisor  # noqa: E402
from roodini.config import ENGINE_FOLDER, Settings  # noqa: E402
from roodini.setup_state import ENGINE  # noqa: E402
from roodini.shared_files import read_json  # noqa: E402

SMALL, PEOPLE, SELECT, CHANGE = world.ALL
REAL_LOOK_AT = engine_doctor.look_at


class Old(world.Windows):
    def version(self, version, comfy=None):
        (Path(comfy or self.comfy) / "ComfyUI" / "comfyui_version.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")

    def old(self, *models, cpu=False, version="0.45.0"):
        """What 0.53 or older leaves: an engine without a state file, and the settings its worker has written."""
        self.engine()
        (self.place / "roodini-engine.json").unlink()
        self.version(version)
        for model in models:
            self.model(model)
        (self.base / "tasks-status.json").unlink(missing_ok=True)
        s = self.app.settings
        s.comfy_dir = str(self.comfy)
        s.extra_server_args, s.cpu_comfy_dir = ("--cpu", str(self.comfy)) if cpu else ("", "")
        s.save(self.app.paths.config)
        self.app = self.make_app()
        setup = self.make(self.app)
        setup.start(0)
        return setup

    def started_with(self):
        server, got = self.app.server, []
        server.settings.url = "http://127.0.0.1:48937"

        class Enough(Exception):
            pass

        def spawn(cmd):
            got.append(cmd)
            raise Enough

        with patch.object(server, "_spawn_detached", spawn):
            try:
                server.start()
            except Enough:
                pass
        return supervisor.engine_command(supervisor.build_parser().parse_args(got[0][2:]))


class ForTheProcessor(Old):
    CARDS = (("intel", "Intel(R) Arc(TM) B580 Graphics"), ("amd", "AMD Radeon RX 7800 XT"))

    def test_set_it_up_brings_the_build_for_the_card(self):
        """0.53 put NVIDIA's archive there for the processor. An Arc or a Radeon needs another one: NVIDIA's never finds that card."""
        for vendor, card in self.CARDS:
            with self.subTest(vendor):
                self.facts = replace(self.facts, vendor=vendor, card=card, vram=12.0, capability=None, driver=None)
                setup = self.old(cpu=True)
                self.assertEqual(self.key(setup), "plan")
                self.press(setup, "start")
                self.key(setup)
                self.key(setup)
                wish = self.stored()
                self.assertIn(ENGINE, self.queued())
                self.assertTrue(wish.fresh, "only NVIDIA's archive is tested once more, and never finds this card")
                self.forget(setup)
                (self.base / "config.json").unlink(missing_ok=True)

    def test_set_it_up_on_an_nvidia_card_loads_no_byte(self):
        setup = self.old(cpu=True)
        self.assertEqual(self.key(setup), "plan")
        self.press(setup, "start")
        self.key(setup)
        self.key(setup)
        self.assertEqual((self.queued()[0], self.stored().fresh), (ENGINE, ""))
        self.engine(cpu=False)
        self.key(setup)
        self.assertNotIn("--cpu", self.started_with())

    def test_one_more_part_on_the_card_of_an_artist(self):
        """Engine and LaMa from 0.53 on the processor, a card is there now: the card offers RORem, for the graphics card."""
        nvidia = self.facts
        for vendor, card in (("nvidia", ""), *self.CARDS):
            with self.subTest(vendor):
                self.facts = nvidia if vendor == "nvidia" else replace(nvidia, vendor=vendor, card=card, vram=12.0, capability=None, driver=None)
                setup = self.old(SMALL, cpu=True)
                setup.open()
                self.key(setup)
                self.key(setup)
                {row[0]: (row[2], row[3]) for row in setup.view().rows}
                self.press(setup, "get", "people")
                self.key(setup)
                self.key(setup)
                queued, fresh = self.queued(), bool(self.stored().fresh)
                if ENGINE in queued:
                    self.engine(cpu=False)
                self.model(PEOPLE)
                self.key(setup)
                cmd = self.started_with()
                self.forget(setup)
                (self.base / "config.json").unlink(missing_ok=True)
                self.assertEqual(fresh, vendor != "nvidia", "NVIDIA's archive is there already")
                self.assertNotIn("--cpu", cmd, "6.5 GB for the graphics card, and the processor computes with them")

    def test_two_more_parts_renew_it_once(self):
        """The second Get it comes while the engine for the card is still on its way."""
        vendor, card = self.CARDS[0]
        self.facts = replace(self.facts, vendor=vendor, card=card, vram=12.0, capability=None, driver=None)
        setup = self.old(SMALL, cpu=True)
        setup.open()
        self.key(setup)
        self.key(setup)
        self.press(setup, "get", "people")
        first = self.stored().fresh
        self.key(setup)
        comfy_setup.set_engine(self.place, folder=ENGINE_FOLDER, step="done", coming="x")  # as the worker notes it while the archive loads
        self.press(setup, "get", "change")
        self.assertTrue(first)
        self.assertEqual(self.stored().fresh, first, "the engine would be loaded twice")
        self.key(setup)
        self.assertEqual(sorted(self.queued()), sorted([ENGINE, PEOPLE, CHANGE]))

    def test_only_small_things_need_no_card(self):
        setup = self.old(PEOPLE, cpu=True)
        setup.open()
        self.key(setup)
        self.key(setup)
        self.press(setup, "get", "small")
        self.key(setup)
        self.key(setup)
        self.assertEqual(self.queued(), [SMALL])


class TooOldForSelect(Old):
    def setUp(self):
        super().setUp()
        self.patch(patch.object(engine_doctor, "look_at", REAL_LOOK_AT))

    def row(self, setup, part="select"):
        return next(row[2:4] for row in setup.view().rows if row[0] == part)

    def test_roodinis_own(self):
        setup = self.old(SMALL, version="0.39.0")
        setup.open()
        self.key(setup)
        self.assertEqual(self.key(setup), "adopt")
        state, act = self.row(setup)
        self.assertNotEqual((act or ("",))[0], "get", "4.6 GB for a tool that this engine cannot run")
        self.assertTrue(act, "nobody says what helps")
        self.assertEqual(self.press(setup, act[0], "select"), "service")
        self.press(setup, "repair")
        self.key(setup)
        self.key(setup)
        self.assertEqual(self.queued(), [ENGINE])
        self.assertTrue(self.stored().fresh)
        self.assertEqual(self.row(setup)[0], state, "until the new one is here")
        self.version("0.45.0")
        self.engine(build="nvidia")
        setup.worked(SMALL, 1.0)
        self.key(setup)
        setup.open()
        self.key(setup)
        state, act = self.row(setup)
        self.assertEqual((state, act[0]), ("not installed", "get"))
        self.press(setup, "get", "select")
        self.key(setup)
        self.key(setup)
        self.assertEqual(self.queued(), [SELECT])

    def test_renewed_by_somebody_else(self):
        """GIMP's Roodini, or ComfyUI's own update script."""
        setup = self.old(SMALL, version="0.39.0")
        setup.open()
        self.key(setup)
        self.press(setup, "get", "change")  # there is a wish now, with Select left out as too old
        self.key(setup)
        self.assertEqual(self.stored().not_planned.get("select"), "old")
        self.version("0.46.1")
        self.key(setup)
        setup.open()
        self.key(setup)
        self.assertEqual(self.row(setup)[1][0], "get")

    def test_her_own_updated_by_hand(self):
        """The row says "needs a newer ComfyUI". She updates hers. Then?"""
        where = self.root / "AI"
        self.engine(where=where)
        (where / "roodini-engine.json").unlink()
        hers = where / ENGINE_FOLDER
        self.version("0.40.0", hers)
        self.model(SMALL, comfy=hers)
        (self.base / "tasks-status.json").unlink(missing_ok=True)
        self.app.settings.comfy_dir = str(hers)
        self.app._save_settings()
        self.app.queue_node_install = Mock()
        setup = self.make()
        setup.start(0)
        setup.open()
        self.key(setup)
        self.assertEqual(self.key(setup), "adopt")
        self.row(setup)
        self.press(setup, "get", "people")
        self.key(setup)
        setup.open()
        self.key(setup)
        self.row(setup)
        self.version("0.46.0", hers)
        self.key(setup)
        self.key(setup)
        self.row(setup)
        self.forget_look(setup)
        again = self.make(self.make_app())
        again.app.queue_node_install = Mock()
        again.start(0)
        again.open()
        self.key(again)
        self.key(again)
        later = next(row[2:4] for row in again.view().rows if row[0] == "select")
        self.assertEqual((later[1] or ("",))[0], "get", "she did what it asked for, and it still says so")

    def forget_look(self, setup):
        setup.leave()

    def test_set_it_up(self):
        """Engine 0.39 and no model: the question counts the newer engine in, and it comes first."""
        setup = self.old(version="0.39.0")
        self.assertEqual(self.key(setup), "plan")
        self.press(setup, "start")
        self.key(setup)
        self.key(setup)
        self.assertEqual((self.queued()[0], bool(self.stored().fresh)), (ENGINE, True))


class BehindALink(Old):
    def link(self, link, target):
        target.mkdir(parents=True, exist_ok=True)
        if link.exists():
            for p in sorted(link.rglob("*")):
                if p.is_file():
                    to = target / p.relative_to(link)
                    to.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(p, to)
            engine_folder.delete(link, comfy_setup._Waits(lambda: False, None))
        link.parent.mkdir(parents=True, exist_ok=True)
        done = subprocess._real_run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True) if hasattr(subprocess, "_real_run") else None
        assert done is None or done.returncode == 0, done
        if done is None:
            import _winapi
            _winapi.CreateJunction(str(target), str(link))

    def test_taken_off(self):
        """She has moved a folder of the engine's models to another drive and linked it. "Take it off" for the model in it."""
        setup = self.old(SMALL, PEOPLE)
        files = [f for f in catalog.by_id(self.app.catalog, PEOPLE).files]
        root = catalog.default_models_root(self.comfy)
        top = files[0].dest.split("/")[0]
        shared = self.root / "D" / "models" / top
        self.link(root / top, shared)
        self.assertTrue((root / files[0].dest).is_file())
        setup.open()
        self.key(setup)
        self.assertEqual(self.key(setup), "adopt")
        rows = {row[0]: row[2:4] for row in setup.view().rows}
        if rows["people"][1]:
            self.press(setup, "remove", "people")
            tasks = [read_json(p) for p in (self.base / "tasks").glob("*.json")]
            Settings.load(self.base / "config.json")
            worker = supervisor.TaskWorker(self.base, self.base / "config.json", supervisor.Logger(self.base / "roodini.log", "worker"))
            with patch.object(catalog, "load_merged", lambda *a, **k: list(self.app.catalog)):
                worker._remove(tasks[0])
            for p in (self.base / "tasks").glob("*.json"):
                p.unlink()
            self.key(setup)
            setup.open()
            self.key(setup)
            rows = {row[0]: row[2:4] for row in setup.view().rows}
            there = (root / files[0].dest).is_file()
            self.assertFalse(there, "the card says that it is not installed, and 6.5 GB are still taken")

    def test_what_lies_in_the_engine_itself_can_go(self):
        setup = self.old(SMALL, PEOPLE)
        setup.open()
        self.key(setup)
        self.key(setup)
        self.assertEqual({row[0]: (row[3] or ("",))[0] for row in setup.view().rows}["people"], "remove")
        self.press(setup, "remove", "people")
        self.assertEqual([read_json(p)["type"] for p in (self.base / "tasks").glob("*.json")], ["remove"])


if __name__ == "__main__":
    unittest.main()
