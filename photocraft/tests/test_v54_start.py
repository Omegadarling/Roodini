"""PhotoCraft's Roodini starts on what the window before PhotoCraft, an older version or a lost file has left."""
import errno
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]
import test_setup_run as world  # noqa: E402
from roodini_photocraft import service  # noqa: E402
from roodini_photocraft.bridge import PhotoCraftBridge  # noqa: E402

from roodini import comfy_setup, engine_doctor, setup_state  # noqa: E402
from roodini.config import ENGINE_FOLDER, Settings  # noqa: E402
from roodini.setup_state import ENGINE, Wish  # noqa: E402
from roodini.shared_files import read_json  # noqa: E402

SMALL, PEOPLE, SELECT, CHANGE = world.ALL
REAL_LOOK_AT = engine_doctor.look_at


class Start(world.Windows):
    def gimps(self, *models):
        """GIMP's Roodini works with a ComfyUI of the person's own."""
        where = self.root / "AI"
        self.engine(where=where)
        (where / "roodini-engine.json").unlink()
        for m in models:
            self.model(m, comfy=where / ENGINE_FOLDER)
        (self.base / "tasks-status.json").unlink(missing_ok=True)
        config = self.root / "roaming" / "GIMP" / "3.2" / "roodini" / "config.json"
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(json.dumps({"comfy_dir": str(where / ENGINE_FOLDER)}), encoding="utf-8")
        return where / ENGINE_FOLDER

    def companion(self):
        app = self.make_app()
        with patch.object(service, "App", lambda **_k: app):
            svc = service.Service(Mock(), PhotoCraftBridge(Mock(), self.root / "exchange", self.profile))
        svc.setup.scene.sample = True
        self.addCleanup(svc.setup.leave)
        self.app = app
        return svc

    def config(self):
        return read_json(self.base / "config.json")

    def asked_for(self):
        """Set it up was pressed in the window before PhotoCraft, nothing has come yet."""
        window = self.make(window=True, hold=True)
        self.assertTrue(window.start(0))
        self.assertEqual(self.key(window), "plan")
        self.press(window, "start")
        window.leave()
        return self.stored()


class WhoseComfyUI(Start):
    def test_wish_is_never_swapped_for_gimps(self):
        self.gimps(PEOPLE)
        wish = self.asked_for()
        svc = self.companion()
        self.assertEqual(svc.app.settings.comfy_dir, str(self.comfy))
        svc.setup.start(0)
        for _ in range(4):
            self.key(svc.setup)
        now = self.stored()
        self.assertEqual((now.way, now.models, now.made), ("here", list(world.ALL), wish.made))
        self.assertEqual(self.queued(), [ENGINE, *world.ALL])

    def test_the_other_answers_start_nothing(self):
        hers = self.gimps(PEOPLE)
        for way in ("none", "paid", "computer"):
            with self.subTest(way):
                Wish(made=time.time(), way=way).save(self.base)
                (self.base / "config.json").unlink(missing_ok=True)
                svc = self.companion()
                svc.app.catalog = [world.tiny(e) if e.id in world.PART_OF else e for e in svc.app.catalog]
                svc.tester, svc.start_engine = None, Mock()
                svc.warm_up()
                self.assertNotEqual(svc.app.settings.comfy_dir, str(hers))
                self.assertFalse(svc.start_engine.called)
                svc.setup.leave()

    def test_nobody_was_asked_yet(self):
        """PLAN 13.1: at a first start the one GIMP's Roodini uses is taken, as ever."""
        hers = self.gimps(PEOPLE)
        svc = self.companion()
        self.assertEqual(svc.app.settings.comfy_dir, str(hers))

    def test_her_own_one_has_gone(self):
        """"I already have ComfyUI" was answered with one that is not there any more. GIMP's is another one."""
        hers = self.gimps(PEOPLE)
        gone = self.root / "gone" / ENGINE_FOLDER
        s = Settings.load(self.base / "config.json")
        s.comfy_dir = str(gone)
        s.save(self.base / "config.json")
        Wish(made=time.time(), way="theirs", models=[SMALL]).save(self.base)
        svc = self.companion()
        self.assertNotEqual(svc.app.settings.comfy_dir, str(hers))

    def test_the_start_on_a_full_drive(self):
        """The engine is still to come and the drive is full: that has a screen of its own ("Drive C is full"). PhotoCraft's Roodini
        has to open for it."""
        self.asked_for()
        for name, err in (("full", OSError(errno.ENOSPC, "No space left on device")), ("held", PermissionError(errno.EACCES, "held"))):
            with self.subTest(name):
                with patch.object(Settings, "save", Mock(side_effect=err)):
                    try:
                        svc = self.companion()
                    except Exception:  # noqa: BLE001
                        self.fail("PhotoCraft opens without Roodini's toolbar")
                self.assertEqual(svc.app.settings.comfy_dir, str(self.comfy))
                svc.setup.leave()

    def test_the_first_start_with_gimps_on_a_full_drive(self):
        """Nobody was asked yet, GIMP's ComfyUI is taken, and config.json cannot be written."""
        hers = self.gimps()
        with patch.object(Settings, "save", Mock(side_effect=OSError(errno.ENOSPC, "No space left on device"))):
            try:
                svc = self.companion()
            except Exception:  # noqa: BLE001
                self.fail("PhotoCraft opens without Roodini's toolbar")
        self.assertEqual(svc.app.settings.comfy_dir, str(hers))

    def test_the_settings_reach_the_drive_before_they_take_the_place_of_the_old_ones(self):
        done, sync, replace = [], os.fsync, os.replace
        with patch.object(os, "fsync", lambda f: (done.append("written through"), sync(f))[1]), patch.object(os, "replace", lambda a, b, **k: (done.append("replaced"), replace(a, b, **k))[1]):
            Settings().save(self.base / "config.json")
        self.assertEqual(done, ["written through", "replaced"], "a power cut now leaves an empty config.json")

    def test_the_settings_were_lost(self):
        """config.json is gone, or full of zeros after a power cut. setup.json names the engine on another drive."""
        other = self.root / "D" / "Roodini" / "ComfyUI"
        self.engine(where=other)
        now = time.time()
        for name, data in (("gone", None), ("zeros", b"\0" * 900), ("empty", b"")):
            with self.subTest(name):
                Wish(made=now - 900, engine_dir=str(other), build="nvidia", got={ENGINE: now}, finished=now - 500).save(self.base)
                path = self.base / "config.json"
                path.unlink(missing_ok=True)
                if data is not None:
                    path.write_bytes(data)
                svc = self.companion()
                self.assertEqual(svc.app.settings.comfy_dir, str(other / ENGINE_FOLDER))
                self.assertEqual(self.config().get("comfy_dir"), str(other / ENGINE_FOLDER), "not stored: the worker refuses her own downloads")
                svc.setup.leave()


class Processor(Start):
    """drop_stale_cpu_flag, on a Settings of its own as GIMP's Roodini has it."""

    def settings(self, args="--cpu", origin=True, **said):
        self.engine(**said)
        s = Settings()
        s.comfy_dir, s.extra_server_args, s.cpu_comfy_dir = str(self.comfy), args, str(self.comfy) if origin else ""
        return s

    def dropped(self, s):
        return s.drop_stale_cpu_flag(comfy_setup.default_install_dir() / ENGINE_FOLDER)

    def test_when_it_goes_and_when_it_stays(self):
        for name, s, goes in (
            ("its test found the card", self.settings(cpu=False), True),
            ("its test found none", self.settings(cpu=True, why="nocard"), False),
            ("the person goes on without the card", self.settings(cpu=True, why=""), False),
            ("typed by hand", self.settings(cpu=False, origin=False), False)):
            with self.subTest(name):
                if name != "typed by hand":
                    self.engine(cpu=not goes)
                self.assertEqual(self.dropped(s), goes)
        s = self.settings(cpu=False)
        (self.place / "roodini-engine.json").unlink()
        self.assertFalse(self.dropped(s), "an engine of 0.53 that nobody has tested stays as it was")
        comfy_setup.set_engine(self.place, folder=ENGINE_FOLDER, step="done", why="again")
        self.assertFalse(self.dropped(s), "asked for, not over yet")

    def test_other_options_stay(self):
        s = self.settings("--lowvram --cpu --fast", cpu=False)
        self.assertTrue(self.dropped(s))
        self.assertEqual((s.extra_server_args, s.cpu_comfy_dir), ("--lowvram --fast", ""))


class AnotherOne(Start):
    def test_comfyui_without_a_model(self):
        """Named in Settings in the middle of a setup, and after it."""
        for over in (False, True):
            with self.subTest(over=over):
                setup = self.begin()
                if over:
                    self.everything()
                    self.key(setup)
                    for m in world.ALL:
                        setup.worked(m, 1.0)
                self.key(setup)
                where = self.root / "AI"
                self.engine(where=where)
                (where / "roodini-engine.json").unlink()
                self.app.use_comfy_dir(str(where / ENGINE_FOLDER))
                self.assertEqual([self.key(setup), self.key(setup)], ["", ""], "nothing opens by itself")
                self.assertEqual((self.queued(), setup.bar_line(), setup.due(), setup.missing(), setup.beginner()), ([], "", False, False, False))
                setup.open()
                self.key(setup)
                key = self.key(setup)
                self.assertEqual(key, "plan")
                self.press(setup, "close")
                self.assertEqual([self.key(setup), self.key(setup)], ["", ""])
                again = self.make(self.make_app())
                self.assertFalse(again.due())
                self.app.settings.comfy_dir = ""
                self.forget(setup)
                (self.base / "config.json").unlink(missing_ok=True)
                self.app = self.make_app()


class Paid(Start):
    def paid(self, **cloud):
        (self.profile / "cloud-services.json").parent.mkdir(parents=True, exist_ok=True)
        (self.profile / "cloud-services.json").write_text(json.dumps(cloud), encoding="utf-8")

    def test_who_is_asked(self):
        on = {"openai": {"enabled": True}}
        for cloud, asked in (({"enabled": True, "providers": on}, False), ({"enabled": False, "providers": on}, True), ({"enabled": True, "providers": {"openai": {"enabled": False}}}, True),
                             ({"enabled": True}, True), ({"enabled": True, "providers": [1]}, True), ({}, True)):
            for window in (False, True):
                with self.subTest(cloud=cloud, window=window):
                    self.paid(**cloud)
                    (self.base / setup_state.WISH_FILE).unlink(missing_ok=True)
                    setup = self.make(self.make_app(), window=window, hold=window)
                    setup.start(0)
                    key = self.key(setup)
                    setup.leave()
                    self.assertEqual(key, "plan" if asked else "")


if __name__ == "__main__":
    unittest.main()
