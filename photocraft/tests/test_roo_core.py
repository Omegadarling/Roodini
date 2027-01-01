# SPDX-License-Identifier: Apache-2.0
"""Roodini rename, core: what the shared core carries over from OpenFill (and Stable Boy) and still recognises.

Every fixture is a real old layout in a temporary folder. No profile of the artist's, no ComfyUI, no network, no port.
"""

import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]
CORE = ROOT / "gimp-roodini" / "roodini"

from roodini import catalog, comfy_setup, downloads, engine_files, legacy, png, workflow  # noqa: E402
from roodini.backend import InpaintRequest, ModelSpec, Sampling  # noqa: E402
from roodini.backends.comfy import ComfyBackend  # noqa: E402
from roodini.comfy_api import ComfyClient  # noqa: E402
from roodini.config import LOG_FILENAME, Paths, Settings  # noqa: E402
from roodini.log import get_logger  # noqa: E402
from roodini.server import ServerManager  # noqa: E402

TOKEN = "hf_sentinelTOKENnot4real0123456789"  # a fake secret: it must arrive intact and never be printed
OLD_CONFIG = {"hf_token": TOKEN, "comfy_dir": "D:/AI/ComfyUI_windows_portable", "active_model": "lama",
              "comfy_servers": [{"id": "studio", "label": "Studio", "url": "http://127.0.0.1:8190"}],
              "an_unknown_future_field": {"kept": True}}
DURABLE = {"config.json": json.dumps(OLD_CONFIG, indent=2) + "\n",
           "hub-selected.json": '{"models": [{"id": "live-x"}]}\n',
           "models-cache.json": '{"checkpoints": ["a.safetensors"]}\n',
           "hub-cache.json": '{"fetched": 1}\n',
           "local-models.json": '{"found": []}\n'}
LIVE = {"server-state.json": '{"supervisor_pid": 1, "server_pid": 2}', "supervisor.lock": "1",
        "tasks-status.json": "{}", "tasks-worker.json": '{"pid": 1}', "tasks/123-download.json": "{}",
        "watchers/4242": "python", "openfill.log": "old log line\n", "comfyui.log": "old comfy log\n",
        "supervisor-stderr.log": "", "tmp/debug-x/request.json": "{}", "cpu-warned-77": "cpu",
        "config.json.corrupt-20261201-101010": "{broken"}


def write(path, text, age=0.0):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")
    if age:
        stamp = time.time() - age
        os.utime(path, (stamp, stamp))
    return path


def snapshot(folder):
    """Every file under ``folder``: relative path -> (sha256, mtime_ns)."""
    out = {}
    for path in sorted(Path(folder).rglob("*")):
        if path.is_file():
            out[path.relative_to(folder).as_posix()] = (hashlib.sha256(path.read_bytes()).hexdigest(),
                                                        path.stat().st_mtime_ns)
    return out


def old_layout(profile, name="openfill", durable=None, live=True):
    folder = Path(profile) / name
    for rel, text in (durable or DURABLE).items():
        write(folder / rel, text, age=86400 * 3)
    for rel, text in LIVE.items() if live else ():
        write(folder / rel, text)
    return folder


class TempCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        legacy._previous.clear()
        legacy._notes.clear()
        self.addCleanup(legacy._previous.clear)
        self.addCleanup(legacy._notes.clear)


# ----------------------------------------------------------------------------------- the settings folder -----------


class FirstStartTests(TempCase):
    def test_first_start_copies_the_durable_files_and_nothing_live(self):
        profile = self.tmp / "profile"
        old = old_layout(profile)
        before = snapshot(old)
        paths = Paths.for_profile(profile)
        new = profile / "roodini"
        self.assertEqual(paths.base, new)
        self.assertEqual(paths.legacy, old)
        for name in DURABLE:
            self.assertEqual((new / name).read_bytes(), (old / name).read_bytes(), name)  # byte for byte
            self.assertEqual((new / name).stat().st_mtime_ns // 10**6, (old / name).stat().st_mtime_ns // 10**6)
        for rel in LIVE:
            self.assertFalse((new / rel).exists(), rel)
        self.assertEqual(sorted(p.name for p in new.iterdir()), sorted([*DURABLE, legacy.MARKER]))
        self.assertEqual(snapshot(old), before)  # the old folder is only read
        settings = Settings.load(paths.config)
        self.assertEqual(settings.hf_token, TOKEN)
        self.assertEqual(settings.comfy_dir, OLD_CONFIG["comfy_dir"])
        self.assertEqual(settings.comfy_servers, OLD_CONFIG["comfy_servers"])
        self.assertNotIn(TOKEN, repr(settings))
        self.assertIn("carried over", paths.migration)
        self.assertNotIn(TOKEN, paths.migration)
        self.assertNotIn(TOKEN, (new / legacy.MARKER).read_text(encoding="utf-8"))
        self.assertEqual(list(profile.glob(legacy.STAGING_PREFIX + "*")), [])
        # unknown fields of the settings file survive a save by this version
        settings.save(paths.config)
        self.assertEqual(json.loads(paths.config.read_text(encoding="utf-8"))["hf_token"], TOKEN)

    def test_log_goes_to_roodini_log_and_old_logs_stay(self):
        profile = self.tmp / "profile"
        old = old_layout(profile)
        paths = Paths.for_profile(profile).ensure()
        self.assertEqual(paths.log.name, "roodini.log")
        self.assertEqual(LOG_FILENAME, "roodini.log")
        logger = get_logger(paths.log, name="roodini-test-" + str(id(self)))
        logger.info("token %s", TOKEN)
        for handler in list(logger.handlers):
            handler.close()
            logger.removeHandler(handler)
        self.assertNotIn(TOKEN, paths.log.read_text(encoding="utf-8"))
        self.assertEqual((old / "openfill.log").read_text(encoding="utf-8"), "old log line\n")
        self.assertEqual(get_logger.__defaults__[0], "roodini")
        source = (CORE / "supervisor.py").read_text(encoding="utf-8")
        self.assertIn('Logger(base / LOG_FILENAME, "supervisor")', source)
        self.assertNotIn("openfill.log", source)

    def test_a_fresh_profile_gets_nothing_and_no_folder(self):
        profile = self.tmp / "fresh"
        paths = Paths.for_profile(profile)
        self.assertEqual(paths.base, profile / "roodini")
        self.assertIsNone(paths.legacy)
        self.assertFalse(paths.base.exists())
        self.assertEqual(paths.migration, "")
        paths.ensure()
        Settings().save(paths.config)
        self.assertEqual(Paths.for_profile(profile).base, profile / "roodini")


class SecondStartTests(TempCase):
    def test_second_start_neither_redoes_resurrects_nor_overwrites(self):
        profile = self.tmp / "profile"
        old = old_layout(profile)
        paths = Paths.for_profile(profile)
        settings = Settings.load(paths.config)
        settings.active_model = "chosen-after-the-rename"
        settings.save(paths.config)
        (paths.base / "hub-selected.json").unlink()  # the artist removed the live models since
        write(old / "config.json", json.dumps({**OLD_CONFIG, "active_model": "older"}))  # 0.48 ran again meanwhile
        newer = snapshot(paths.base)
        again = Paths.for_profile(profile)
        self.assertEqual(again.base, paths.base)
        self.assertEqual(snapshot(again.base), newer)
        self.assertFalse((again.base / "hub-selected.json").exists())
        self.assertEqual(Settings.load(again.config).active_model, "chosen-after-the-rename")
        self.assertEqual(legacy.migrate_core_folder(profile).state, "done")


class InterruptedCopyTests(TempCase):
    def test_a_copy_cut_short_leaves_only_staging_which_the_next_start_replaces(self):
        profile = self.tmp / "profile"
        old_layout(profile)
        stale = profile / (legacy.STAGING_PREFIX + "999-dead")
        write(stale / legacy.STAGING_SENTINEL, "", age=7200)
        write(stale / "config.json", "{\"hf_tok", age=7200)  # half a file
        paths = Paths.for_profile(profile)
        self.assertEqual(paths.base, profile / "roodini")
        self.assertEqual(json.loads(paths.config.read_text(encoding="utf-8"))["hf_token"], TOKEN)
        self.assertFalse(stale.exists())

    def test_staging_that_is_young_or_holds_anything_else_is_left(self):
        profile = self.tmp / "profile"
        old_layout(profile)
        young = profile / (legacy.STAGING_PREFIX + "1-young")
        write(young / legacy.STAGING_SENTINEL, "")
        odd = profile / (legacy.STAGING_PREFIX + "2-odd")
        write(odd / legacy.STAGING_SENTINEL, "", age=7200)
        write(odd / "artist-notes.txt", "mine", age=7200)
        unmarked = profile / (legacy.STAGING_PREFIX + "3-unmarked")
        write(unmarked / "config.json", "{}", age=7200)
        Paths.for_profile(profile)
        self.assertTrue(young.exists() and odd.exists() and unmarked.exists())
        self.assertEqual((odd / "artist-notes.txt").read_text(encoding="utf-8"), "mine")

    def test_a_failed_copy_uses_the_old_folder_as_it_is_and_tries_again(self):
        profile = self.tmp / "profile"
        old = old_layout(profile)
        before = snapshot(old)
        real = shutil.copy2
        calls = []

        def flaky(src, dst, *a, **k):
            calls.append(Path(src).name)
            if len(calls) == 2:
                raise PermissionError(13, "locked by another program")
            return real(src, dst, *a, **k)

        with patch.object(legacy.shutil, "copy2", flaky), self.assertRaisesRegex(OSError, "could not carry") as raised:
            Paths.for_profile(profile)
        self.assertNotIn(TOKEN, str(raised.exception))
        self.assertFalse((profile / "roodini").exists())
        self.assertEqual(list(profile.glob(legacy.STAGING_PREFIX + "*")), [])
        self.assertEqual(snapshot(old), before)
        again = Paths.for_profile(profile)
        self.assertEqual(again.base, profile / "roodini")
        self.assertEqual(Settings.load(again.config).hf_token, TOKEN)

    def test_interrupted_merge_keeps_the_original_and_retries_missing_files(self):
        profile = self.tmp / "profile"
        old = old_layout(profile)
        before = snapshot(old)
        new = profile / "roodini"
        new.mkdir()
        prior = write(new / ".hub-selected.json.roodini-copy", "another process")
        real = legacy._copy_verified
        calls = []

        def interrupt(src, dst):
            calls.append(src.name)
            if len(calls) == 2:
                raise OSError("disk full")
            real(src, dst)

        with patch.object(legacy, "_copy_verified", interrupt):
            result = legacy.migrate_core_folder(profile)
        self.assertEqual((result.state, result.base, result.source), ("failed", new, old))
        self.assertFalse((new / "config.json").exists())
        self.assertFalse((new / legacy.MARKER).exists())
        self.assertEqual(prior.read_text(encoding="utf-8"), "another process")
        paths = Paths.for_profile(profile)
        for name in DURABLE:
            self.assertEqual((paths.base / name).read_bytes(), (old / name).read_bytes(), name)
        self.assertEqual(snapshot(old), before)
        self.assertEqual(legacy.migrate_core_folder(profile).state, "done")

    def test_a_file_that_changes_while_copied_is_copied_again(self):
        profile = self.tmp / "profile"
        old_layout(profile)
        real = shutil.copy2
        state = {"n": 0}

        def torn(src, dst, *a, **k):
            result = real(src, dst, *a, **k)
            state["n"] += 1
            if state["n"] == 1:
                Path(dst).write_bytes(b"torn")
            return result

        with patch.object(legacy.shutil, "copy2", torn):
            paths = Paths.for_profile(profile)
        self.assertEqual(paths.base, profile / "roodini")
        self.assertEqual(Settings.load(paths.config).hf_token, TOKEN)


class ExistingNewDataTests(TempCase):
    def test_new_settings_win_and_nothing_is_copied(self):
        profile = self.tmp / "profile"
        old_layout(profile)
        write(profile / "roodini" / "config.json", json.dumps({"hf_token": "", "active_model": "new"}))
        before = snapshot(profile / "roodini")
        paths = Paths.for_profile(profile)
        self.assertEqual(snapshot(paths.base), before)
        self.assertEqual(Settings.load(paths.config).active_model, "new")

    def test_a_new_folder_without_settings_gets_what_it_lacks_and_keeps_what_it_has(self):
        profile = self.tmp / "profile"
        old_layout(profile)
        write(profile / "roodini" / "hub-selected.json", '{"models": ["newer"]}')
        write(profile / "roodini" / "tmp" / "x.txt", "scratch")
        paths = Paths.for_profile(profile)
        self.assertEqual((paths.base / "hub-selected.json").read_text(encoding="utf-8"), '{"models": ["newer"]}')
        self.assertEqual(Settings.load(paths.config).hf_token, TOKEN)
        self.assertTrue((paths.base / legacy.MARKER).is_file())
        self.assertEqual(legacy.migrate_core_folder(profile).state, "done")


class SourceOrderTests(TempCase):
    def test_stable_boy_only(self):
        profile = self.tmp / "gimp"
        old_layout(profile, "stable-boy", {"config.json": DURABLE["config.json"],
                                           "hub-selected.json": DURABLE["hub-selected.json"]})
        paths = Paths.for_profile(profile)
        self.assertEqual(paths.base, profile / "roodini")
        self.assertEqual(Settings.load(paths.config).hf_token, TOKEN)
        self.assertTrue((profile / "stable-boy" / "config.json").is_file())

    def test_openfill_wins_over_stable_boy_and_settings_win_over_caches(self):
        profile = self.tmp / "gimp"
        old_layout(profile, "stable-boy", {"config.json": json.dumps({"active_model": "stable-boy"})})
        old_layout(profile, "openfill", {"config.json": json.dumps({"active_model": "openfill"})}, live=False)
        self.assertEqual(Settings.load(Paths.for_profile(profile).config).active_model, "openfill")
        other = self.tmp / "gimp2"
        old_layout(other, "openfill", {"hub-cache.json": "{}"}, live=False)  # an OpenFill folder without settings
        old_layout(other, "stable-boy", {"config.json": json.dumps({"active_model": "stable-boy"})}, live=False)
        self.assertEqual(Settings.load(Paths.for_profile(other).config).active_model, "stable-boy")


class ProfileTests(TempCase):
    def test_a_custom_profile_stays_where_it_is_and_imports_nothing_from_elsewhere(self):
        default_old = self.tmp / "OpenFill for PhotoCraft"
        old_layout(default_old)
        custom = self.tmp / "my own profile"
        paths = Paths.for_profile(custom)
        self.assertEqual(paths.base, custom / "roodini")
        self.assertFalse(paths.base.exists())
        self.assertEqual(Settings.load(paths.config).hf_token, "")
        old_layout(custom)  # a custom profile that held an OpenFill folder migrates inside itself
        legacy._notes.clear()
        self.assertEqual(Settings.load(Paths.for_profile(custom).config).hf_token, TOKEN)
        self.assertFalse((default_old / "roodini").exists())

    def test_a_registered_previous_profile_is_copied_from_and_left_as_it_was(self):
        old_profile = self.tmp / "OpenFill for PhotoCraft"
        old = old_layout(old_profile)
        before = snapshot(old_profile)
        new_profile = self.tmp / "Roodini for PhotoCraft"
        legacy.register_previous_profile(new_profile, old_profile)
        paths = Paths.for_profile(new_profile)
        self.assertEqual(paths.base, new_profile / "roodini")
        self.assertEqual(paths.legacy, old)
        self.assertEqual(Settings.load(paths.config).hf_token, TOKEN)
        self.assertEqual(snapshot(old_profile), before)
        self.assertEqual(legacy.core_config_candidates(new_profile),
                         [new_profile / "roodini" / "config.json", new_profile / "openfill" / "config.json"])


# ----------------------------------------------------------------------------------- a supervisor still running ----


class LegacySupervisorTests(TempCase):
    def manager(self, old_pid):
        profile = self.tmp / "profile"
        old = old_layout(profile, live=False)
        write(old / "server-state.json", json.dumps({"supervisor_pid": old_pid, "server_pid": 1, "url": "http://x"}))
        write(old / "comfyui.log", "line from the ComfyUI the old version started\n")
        paths = Paths.for_profile(profile).ensure()
        sm = ServerManager(Settings(), paths)
        sm.watch_pid, sm.watch_name = os.getpid(), "python"
        return sm, old, paths

    def test_a_live_old_supervisor_is_used_kept_alive_and_stopped_like_our_own(self):
        sm, old, paths = self.manager(os.getpid())  # this test's own Python stands in for the old supervisor
        self.assertEqual(sm.state_path(), old / "server-state.json")
        self.assertEqual(sm.url(), "http://x")
        sm.register_watcher()
        self.assertTrue((old / "watchers" / str(os.getpid())).is_file())
        self.assertFalse((paths.base / "watchers").exists())
        self.assertTrue(sm.request_stop())
        self.assertTrue(json.loads((old / "server-state.json").read_text(encoding="utf-8"))["stop"])
        self.assertFalse(paths.state.exists())
        self.assertIn("the old version started", sm.server_log_tail())

    def test_copied_settings_do_not_hide_the_previous_profiles_supervisor(self):
        previous = self.tmp / "previous"
        old = old_layout(previous, live=False)
        state = write(old / "server-state.json", json.dumps({"supervisor_pid": os.getpid()}))
        profile = self.tmp / "current"
        old_layout(profile, live=False)
        legacy.register_previous_profile(profile, previous)
        paths = Paths.for_profile(profile)
        manager = ServerManager(Settings(), paths)
        self.assertEqual(manager.state_path(), state)
        write(state, '{"supervisor_pid": 0}')
        self.assertEqual(manager.state_path(), paths.state)

    def test_a_dead_old_supervisor_is_ignored(self):
        sm, _old, paths = self.manager(0)
        self.assertEqual(sm.state_path(), paths.state)
        self.assertEqual(sm.read_state(), {})

    def test_our_own_state_wins(self):
        sm, _old, paths = self.manager(os.getpid())
        write(paths.state, json.dumps({"supervisor_pid": os.getpid(), "url": "http://ours"}))
        self.assertEqual(sm.url(), "http://ours")


# ----------------------------------------------------------------------------------- environment -------------------


class EnvTests(unittest.TestCase):
    def test_new_first_old_as_fallback_empty_is_unset(self):
        self.assertEqual(legacy.env("X", {"ROODINI_X": "new", "OPENFILL_X": "old"}), "new")
        self.assertEqual(legacy.env("X", {"OPENFILL_X": "old"}), "old")
        self.assertEqual(legacy.env("X", {"ROODINI_X": "", "OPENFILL_X": "old"}), "old")
        self.assertIsNone(legacy.env("X", {}))
        self.assertEqual(legacy.env("X", {}, "d"), "d")

    def test_debug_dump_reads_both_names(self):
        source = (CORE / "app.py").read_text(encoding="utf-8")
        self.assertIn('legacy.env("DEBUG_DUMP") == "1"', source)
        nodes = (CORE / "comfy_nodes" / "__init__.py").read_text(encoding="utf-8")
        self.assertIn('os.environ.get("ROODINI_LAMA_MAX_MP") or os.environ.get("OPENFILL_LAMA_MAX_MP")', nodes)

    def test_no_fixed_roots_hook_reads_both_names(self):
        for name in ("ROODINI_NO_FIXED_ROOTS", "OPENFILL_NO_FIXED_ROOTS"):
            with tempfile.TemporaryDirectory() as home:
                env = {name: "1", "LOCALAPPDATA": str(Path(home) / "local"), "APPDATA": str(Path(home) / "roam")}
                seen = []
                comfy_setup.detect_comfy(env, Path(home), usable=lambda p, seen=seen: seen.append(p) or False,
                                         fixed_roots=(Path("Z:/never"),), pinokio_roots=(Path("Z:/never2"),))
                self.assertFalse(any("never" in str(p) for p in seen), name)


# ----------------------------------------------------------------------------------- the managed engine -----------


class ManagedEngineTests(TempCase):
    def env(self, **extra):
        return {"LOCALAPPDATA": str(self.tmp / "local"), **extra}

    def test_fresh_installs_go_under_roodini(self):
        self.assertEqual(comfy_setup.default_install_dir(self.env()), self.tmp / "local" / "Roodini" / "ComfyUI")
        home = self.tmp / "home"
        self.assertEqual(legacy.managed_engine_dir({}, home), home / ".roodini" / "ComfyUI")

    def test_an_engine_downloaded_before_the_rename_keeps_working_in_place(self):
        old = self.tmp / "local" / "OpenFill" / "ComfyUI"
        write(old / "ComfyUI_windows_portable" / "ComfyUI" / "main.py", "# ComfyUI")
        before = snapshot(old)
        self.assertEqual(comfy_setup.default_install_dir(self.env()), old)
        self.assertFalse((self.tmp / "local" / "Roodini").exists())  # nothing created, moved or downloaded
        self.assertEqual(snapshot(old), before)
        found = comfy_setup.detect_comfy(self.env(NO_FIXED="1", OPENFILL_NO_FIXED_ROOTS="1"), self.tmp / "home",
                                         usable=lambda p: (p / "ComfyUI" / "main.py").is_file())
        self.assertIn(old / "ComfyUI_windows_portable", [c.path for c in found])
        home = self.tmp / "home"
        write(home / ".openfill" / "ComfyUI" / ".download" / "part", "x")  # a download in progress elsewhere
        self.assertEqual(legacy.managed_engine_dir({}, home), home / ".openfill" / "ComfyUI")

    def test_an_empty_old_folder_does_not_count_and_a_started_new_one_wins(self):
        (self.tmp / "local" / "OpenFill" / "ComfyUI").mkdir(parents=True)
        self.assertEqual(comfy_setup.default_install_dir(self.env()), self.tmp / "local" / "Roodini" / "ComfyUI")
        write(self.tmp / "local" / "OpenFill" / "ComfyUI" / "ComfyUI_windows_portable" / "x", "")
        write(self.tmp / "local" / "Roodini" / "ComfyUI" / ".download" / "part", "")
        self.assertEqual(comfy_setup.default_install_dir(self.env()), self.tmp / "local" / "Roodini" / "ComfyUI")

    def test_install_dir_override_new_then_old(self):
        self.assertEqual(comfy_setup.default_install_dir(self.env(ROODINI_INSTALL_DIR="A", OPENFILL_INSTALL_DIR="B")),
                         Path("A"))
        self.assertEqual(comfy_setup.default_install_dir(self.env(OPENFILL_INSTALL_DIR="B")), Path("B"))

    @unittest.skipUnless(sys.platform == "win32", "the default ComfyUI folder is under LOCALAPPDATA on Windows")
    def test_default_comfy_dir_follows_the_engine_in_use(self):
        from roodini.config import default_comfy_dir

        with patch.dict(os.environ, {"LOCALAPPDATA": str(self.tmp / "local")}):
            self.assertEqual(Path(default_comfy_dir()),
                             self.tmp / "local" / "Roodini" / "ComfyUI" / "ComfyUI_windows_portable")
            write(self.tmp / "local" / "OpenFill" / "ComfyUI" / "ComfyUI_windows_portable" / "x", "")
            self.assertEqual(Path(default_comfy_dir()),
                             self.tmp / "local" / "OpenFill" / "ComfyUI" / "ComfyUI_windows_portable")

    def test_an_unpack_cut_short_before_the_rename_is_started_over_and_nothing_else_goes(self):
        manifest = comfy_setup.load_manifest()
        install = self.tmp / "local" / "OpenFill" / "ComfyUI"
        write(install / manifest.folder / "half.txt", "half")
        write(install / ".openfill-unpacking", "unpacking\n")
        write(install / "artist-stuff" / "keep.txt", "keep")

        class Stop(Exception):
            pass

        room = patch.object(comfy_setup.shutil, "disk_usage", return_value=SimpleNamespace(free=10 ** 12))  # whatever this computer has
        with room, patch.object(downloads, "download_file", side_effect=Stop), self.assertRaises(Stop):
            comfy_setup.run_setup(manifest, install)
        self.assertFalse((install / manifest.folder).exists())
        self.assertFalse((install / ".openfill-unpacking").exists())
        self.assertEqual((install / "artist-stuff" / "keep.txt").read_text(encoding="utf-8"), "keep")
        self.assertEqual(comfy_setup.UNPACK_MARKER, ".roodini-unpacking")


# ----------------------------------------------------------------------------------- the node pack -----------------

COMMIT = "5b7681746fe19e563113d27366ba85236bc1ba5b"


class NodePackTests(TempCase):
    def bundled(self):
        entry = next(e for e in catalog.load_catalog() if any(n.bundled for n in e.requires_nodes))
        return next(n for n in entry.requires_nodes if n.bundled)

    def test_the_catalog_names_the_new_pack_and_reads_the_old_name_as_it(self):
        node = self.bundled()
        self.assertEqual(node.folder, "roodini-nodes")
        data = json.loads((ROOT / "models" / "catalog.json").read_text(encoding="utf-8"))
        text = json.dumps(data).replace('"folder": "roodini-nodes"', '"folder": "openfill-nodes"')
        old = catalog.parse_catalog(json.loads(text))
        folders = {n.folder for e in old for n in e.requires_nodes if n.bundled}
        self.assertEqual(folders, {"roodini-nodes"})

    def test_an_old_pack_of_ours_counts_as_installed_an_unknown_folder_does_not(self):
        node = self.bundled()
        nodes = self.tmp / "custom_nodes"
        self.assertTrue(catalog.node_missing(nodes, node))
        write(nodes / "openfill-nodes" / "__init__.py", "# old")
        self.assertTrue(catalog.node_missing(nodes, node))  # no VERSION: not provably ours
        write(nodes / "openfill-nodes" / "VERSION", node.commit + "\n")
        self.assertFalse(catalog.node_missing(nodes, node))
        shutil.rmtree(nodes / "openfill-nodes")
        downloads.ensure_bundled_nodes(nodes)
        self.assertFalse(catalog.node_missing(nodes, node))

    def test_the_new_pack_is_installed_beside_the_old_one_which_stays(self):
        nodes = self.tmp / "custom_nodes"
        write(nodes / "openfill-nodes" / "__init__.py", "# old pack")
        write(nodes / "openfill-nodes" / "VERSION", "1\n")
        before = snapshot(nodes / "openfill-nodes")
        self.assertTrue(downloads.ensure_bundled_nodes(nodes))
        self.assertTrue((nodes / "roodini-nodes" / "__init__.py").is_file())
        self.assertEqual(snapshot(nodes / "openfill-nodes"), before)
        self.assertEqual(list(nodes.glob("*.roodini-new")), [])

    def test_a_folder_named_like_the_new_pack_that_is_not_ours_is_refused(self):
        nodes = self.tmp / "custom_nodes"
        write(nodes / "roodini-nodes" / "theirs.py", "# someone else's")
        self.assertFalse(downloads.ensure_bundled_nodes(nodes))
        self.assertEqual((nodes / "roodini-nodes" / "theirs.py").read_text(encoding="utf-8"), "# someone else's")

    def test_a_node_installed_before_the_rename_at_the_pin_is_recognised_and_marked_anew(self):
        nodes = self.tmp / "custom_nodes"
        write(nodes / "comfyui-inpaint-nodes" / "nodes.py", "# code")
        write(nodes / "comfyui-inpaint-nodes" / ".openfill-commit", COMMIT + "\n")

        def no_network(*_a, **_k):
            raise AssertionError("nothing may be downloaded")

        downloads.install_custom_node("https://github.com/Acly/comfyui-inpaint-nodes", "comfyui-inpaint-nodes",
                                      COMMIT, nodes, Path(sys.executable), opener=no_network)
        self.assertEqual((nodes / "comfyui-inpaint-nodes" / ".roodini-commit").read_text(encoding="utf-8").strip(),
                         COMMIT)
        self.assertTrue((nodes / "comfyui-inpaint-nodes" / ".openfill-commit").is_file())  # kept for going back

    def test_a_node_of_ours_at_another_commit_is_refused_and_left(self):
        nodes = self.tmp / "custom_nodes"
        write(nodes / "comfyui-inpaint-nodes" / ".openfill-commit", "0" * 40 + "\n")
        with self.assertRaises(RuntimeError):
            downloads.install_custom_node("https://github.com/Acly/comfyui-inpaint-nodes", "comfyui-inpaint-nodes",
                                          COMMIT, nodes, Path(sys.executable),
                                          opener=lambda *a, **k: (_ for _ in ()).throw(AssertionError()))
        self.assertTrue((nodes / "comfyui-inpaint-nodes" / ".openfill-commit").is_file())

    def test_node_ids_new_and_old_unless_the_old_pack_is_beside(self):
        spec = importlib.util.spec_from_file_location("roodini_nodes_under_test",
                                                      CORE / "comfy_nodes" / "__init__.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        alone = self.tmp / "a" / "roodini-nodes" / "__init__.py"
        write(alone, "")
        classes, names = module.node_mappings(str(alone))
        self.assertEqual(set(classes), {"RoodiniLamaNative", "OpenFillLamaNative"})
        self.assertIs(classes["OpenFillLamaNative"], classes["RoodiniLamaNative"])
        self.assertEqual(set(names), set(classes))
        beside = self.tmp / "b" / "roodini-nodes" / "__init__.py"
        write(beside, "")
        write(self.tmp / "b" / "openfill-nodes" / "__init__.py", "")
        classes, _names = module.node_mappings(str(beside))
        self.assertEqual(set(classes), {"RoodiniLamaNative"})


class FakeInfo:
    """A ComfyClient stand-in that advertises some node classes."""

    def __init__(self, *advertised):
        self.advertised = set(advertised)
        self.asked = []

    def object_info(self, node_class=None):
        self.asked.append(node_class)
        return {node_class: {}} if node_class in self.advertised else {}


def removal_request():
    image = png.encode(32, 32, b"\x80" * 32 * 32 * 3, 3)
    mask = png.encode(32, 32, b"\xff" * 32 * 32, 1)
    spec = ModelSpec(arch="inpaint_model", template="inpaint_model", inpaint_model="big-lama.pt")
    return InpaintRequest(image, mask, 32, 32, 32, 32, "", "", spec, Sampling(steps=1, batch=1))


class NativeLamaDispatchTests(unittest.TestCase):
    def node_class(self, *advertised):
        backend = ComfyBackend(client=FakeInfo("INPAINT_ExpandMask", *advertised))
        caps = backend.capabilities()
        graph = workflow.build_removal(removal_request(), "roodini/a.png [temp]", "roodini/m.png [temp]", 1, caps)
        return caps, graph["remove"]["class_type"]

    def test_the_id_the_engine_advertises_is_sent(self):
        caps, sent = self.node_class("RoodiniLamaNative", "OpenFillLamaNative")
        self.assertEqual((caps.native_lama, sent), (True, "RoodiniLamaNative"))
        caps, sent = self.node_class("OpenFillLamaNative")  # an engine whose pack was copied before the rename
        self.assertEqual((caps.native_lama, sent), (True, "OpenFillLamaNative"))
        caps, sent = self.node_class()
        self.assertEqual((caps.native_lama, sent), (False, "INPAINT_InpaintWithModel"))

    def test_default_capabilities_name_the_new_node(self):
        self.assertEqual(workflow.Capabilities(native_lama=True).native_lama_node, "RoodiniLamaNative")
        self.assertEqual(workflow.NATIVE_LAMA_NODE, "RoodiniLamaNative")


# ----------------------------------------------------------------------------------- ComfyUI's folders -------------


class EngineFolderTests(TempCase):
    def folders(self):
        base = self.tmp / "comfy"
        return base, engine_files.Folders(input=base / "input", output=base / "output", temp=base / "temp")

    def test_new_writes_go_to_roodini(self):
        import inspect

        self.assertEqual(engine_files.OWN, "roodini")
        self.assertEqual(inspect.signature(ComfyClient.upload_image).parameters["subfolder"].default, "roodini")
        self.assertTrue(workflow.build_removal.__defaults__[-1].startswith("roodini/"))
        _base, folders = self.folders()
        self.assertEqual(folders.owned("temp"), (folders.temp / "roodini", folders.temp / "openfill"))

    def test_delete_old_empties_both_namespaces_and_nothing_else(self):
        base, folders = self.folders()
        old = 3600.0
        write(base / "output" / "roodini" / "a.png", "a", age=old)
        write(base / "output" / "openfill" / "sub" / "b.png", "b", age=old)
        write(base / "temp" / "openfill" / "queued.png", "q", age=old)
        write(base / "temp" / "openfill" / "young.png", "y")
        write(base / "output" / "theirs" / "c.png", "c", age=old)
        write(base / "output" / "openfill-like" / "d.png", "d", age=old)
        write(base / "input" / "e.png", "e", age=old)
        queue = {"queue_pending": [[0, "id", {"1": {"inputs": {"image": "openfill/queued.png [temp]"}}}]]}
        used = engine_files.in_use(queue)
        self.assertEqual(used, {("temp", "openfill/queued.png")})
        done = engine_files.delete_old(folders, used)
        self.assertEqual(done.files, 2)
        self.assertEqual(done.left, 2)
        for kept in ("temp/openfill/queued.png", "temp/openfill/young.png", "output/theirs/c.png",
                     "output/openfill-like/d.png", "input/e.png"):
            self.assertTrue((base / kept).is_file(), kept)
        self.assertTrue((base / "output" / "openfill").is_dir())  # the folders themselves stay
        self.assertTrue((base / "output" / "roodini").is_dir())

    def test_a_job_cleans_up_its_files_in_either_namespace_only_when_bytes_match(self):
        base, _folders = self.folders()
        url = "http://127.0.0.1:1"
        write(base / "main.py", "# ComfyUI")
        new = write(base / "output" / "roodini" / "r.png", "result")
        old = write(base / "temp" / "openfill" / "u.png", "upload")
        changed = write(base / "temp" / "openfill" / "c.png", "someone else's now")
        outside = write(base / "temp" / "other" / "o.png", "upload")
        job, token = engine_files.begin(here=lambda _url: True)
        try:
            engine_files.note(url, "output", "roodini", "r.png", b"result")
            engine_files.note(url, "temp", "openfill", "u.png", b"upload")
            engine_files.note(url, "temp", "openfill", "c.png", b"what was sent")
            engine_files.note(url, "temp", "other", "o.png", b"upload")
        finally:
            engine_files.end(token)
        engine_files._argv.clear()
        self.addCleanup(engine_files._argv.clear)
        client = SimpleNamespace(queue=lambda: {}, system_stats=lambda: {"system": {"argv": [str(base / "main.py")]}})
        self.assertEqual(engine_files.clean_up(job, client_for=lambda _u: client), 2)
        self.assertFalse(new.exists() or old.exists())
        self.assertTrue(changed.exists() and outside.exists())

    def test_read_back_and_probe(self):
        base, folders = self.folders()
        write(base / "output" / "openfill" / "s.png", "old result")
        client = SimpleNamespace(view=lambda name, sub, kind: (base / kind / sub / name).read_bytes())
        self.assertTrue(engine_files.read_back(client, folders, "output"))  # proven by a file from before the rename
        uploads = []

        def upload_image(name, data, subfolder="x", folder_type="temp"):
            uploads.append((name, subfolder))
            path = base / folder_type / subfolder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            return f"{subfolder}/{name} [temp]"

        self.assertTrue(engine_files.prove_local(SimpleNamespace(upload_image=upload_image), folders))
        self.assertEqual(uploads[0][1], "roodini")
        self.assertTrue(uploads[0][0].startswith(".roodini-probe-"))


class CompanionFilterTests(unittest.TestCase):
    def test_the_new_log_name_is_kept_out_of_what_the_artist_reads(self):
        from roodini_photocraft import outcome

        self.assertIn("roodini.log", outcome.GIMP_WORDS)
        self.assertIn("openfill.log", outcome.GIMP_WORDS)


if __name__ == "__main__":
    unittest.main()
