# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The rename to Roodini (0.49), the companion's side: the artist's OpenFill folder is copied into Roodini's once and
nothing is lost; a running companion of either name takes the files; PhotoCraft's menu entry, helper tabs and History
steps are written with the new name and recognised with the old; OpenFill's Automatic ids read as Roodini's.

Everything runs in temporary folders with fake keys: never the real profile, never port 7878, no PhotoCraft."""

import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import key_ring  # noqa: E402, F401  (no test asks for real keys)
from roodini_photocraft import __main__ as start  # noqa: E402
from roodini_photocraft import brand, keep_order, menu, profiles, selection  # noqa: E402
from roodini_photocraft.bridge import helper_name, helper_tab  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402

FAKE_KEY = "fake-hf-token-0000"
FAKE_CLOUD = "AQAAANCMnd8BFdERjHoAwE-fake-protected"

# What an artist's OpenFill folder (0.48, Windows) holds: the artist's files, and a session's.
DURABLE = {
    "bar.json": json.dumps({"prompts": ["a red fox", "openfill-auto"], "generateModel": "openfill-auto-generate",
                            "removalGuide": "Automatic", "seenVersion": "0.48.0", "canvasPins": {"x": [1, 2]}}),
    "bar-models.json": json.dumps({"rows": [{"id": "flux3"}]}),
    "cloud-services.json": json.dumps({"providers": {"fal": {"enabled": True, "protected": FAKE_CLOUD}}}),
    "cloud-automatic.json": json.dumps({"allow_automatic": True}),
    "cloud-models.json": json.dumps({"models": ["cloud:fal/x"]}),
    "engine-routing.json": json.dumps({"enabled": True, "routes": {"edit": "studio", "remove": "studio"}}),
    "selection-engine.json": json.dumps({"url": "http://studio:8188"}),
    "selection-settings.json": json.dumps({"grow_pixels": 6}),
    "panel-options.json": json.dumps({"layerAndBelow": True}),
    "uncover.json": json.dumps({"edges": {"bounds": [1, 2, 3, 4], "document": "photo.png"}}),
    "edit-choices.jsonl": '{"t": 1, "kept": "Qwen", "offered": ["Qwen", "H3"], "automatic": true}\n'
                          '{"t": 2, "kept": "openfill-auto-edit", "offered": ["openfill-auto-edit"]}\n',
    "removal-choices.jsonl": '{"t": 3, "kept": "RORem", "offered": ["RORem"], "automatic": true}\n',
    "canvas-reviews/0a1b.json": json.dumps({"time": 1, "operation": "remove", "kind": "remove:1",
                                            "results": {"1": {"method": "openfill-auto", "rating": 5,
                                                              "note": "good"}}}),
    "canvas-reviews/0c2d.json": json.dumps({"time": 2, "operation": "fill",
                                            "results": {"2": {"method": "Qwen", "rating": 2, "note": "soft"}}}),
    "engine-cache/studio/config.json": json.dumps({"comfy_dir": "D:/ComfyUI"}),
    "openfill/config.json": json.dumps({"hf_token": FAKE_KEY, "comfy_dir": "C:/AI/ComfyUI"}),
    "openfill/config.before-20261028-175510.json": json.dumps({"hf_token": FAKE_KEY}),
    "openfill/hub-selected.json": json.dumps({"entries": [1]}),
    "openfill/models-cache.json": json.dumps({"models": []}),
}
SESSION = {
    "companion.json": json.dumps({"pid": 4321, "base": "http://127.0.0.1:1", "key": "k"}),
    "control.token": "session-token",
    "page-url.txt": "http://127.0.0.1:1/?key=k\n",
    "companion.log": "started\n",
    "photocraft.log": "log\n",
    "studio-ssh.log": "ssh\n",
    "selection-engine.log": "log\n",
    "exchange/OpenFill layer.png": "png",
    "exchange/My own picture.pcraft": "doc",
    "openfill/openfill.log": "log\n",
    "openfill/server-state.json": json.dumps({"pid": 1}),
    "openfill/supervisor.lock": "",
    "openfill/tmp/x.png": "tmp",
    "openfill/tasks/1.json": "{}",
    "openfill/watchers/77": "",
    "engine-cache/studio/server-state.json": "{}",
    "engine-cache/studio/openfill.log": "log\n",
}


def write_tree(root: Path, files: dict) -> None:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def snapshot(root: Path) -> dict:
    """Every file and folder under ``root``: its bytes' hash and modification time (a folder: its name only)."""
    out = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_dir():
            out[rel + "/"] = None
        else:
            out[rel] = (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns)
    return out


class Folders(unittest.TestCase):
    """A Windows home with OpenFill's folder; Roodini's default folder beside it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "home"
        self.old = self.home / "AppData" / "Roaming" / "OpenFill for PhotoCraft"
        self.new = self.home / "AppData" / "Roaming" / "Roodini for PhotoCraft"
        write_tree(self.old, {**DURABLE, **SESSION})
        past = time.time() - 86400 * 30
        for path in self.old.rglob("*"):
            if path.is_file():
                os.utime(path, (past, past))
        self.before = snapshot(self.old)
        self.env = patch.dict(os.environ, {}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        for name in ("ROODINI_PHOTOCRAFT_PROFILE", "OPENFILL_PHOTOCRAFT_PROFILE"):
            os.environ.pop(name, None)

    def assertSame(self, rel):
        self.assertEqual((self.new / rel).read_bytes(), (self.old / rel).read_bytes(), rel)

    def assertOldUntouched(self):
        self.assertEqual(snapshot(self.old), self.before, "OpenFill's folder must stay exactly as it was")


class TheLocations(Folders):
    def test_each_platform_has_its_new_and_old_folder(self):
        home = Path("/h")
        roaming = home / "AppData" / "Roaming"
        self.assertEqual(profiles.default_location(home, "win32"), roaming / "Roodini for PhotoCraft")
        self.assertEqual(profiles.legacy_locations(home, "win32"), [roaming / "OpenFill for PhotoCraft"])
        mac = home / "Library" / "Application Support"
        self.assertEqual(profiles.default_location(home, "darwin"), mac / "Roodini for PhotoCraft")
        self.assertEqual(profiles.legacy_locations(home, "darwin"), [mac / "OpenFill for PhotoCraft"])
        env = {"XDG_CONFIG_HOME": "/x"}
        self.assertEqual(profiles.default_location(home, "linux", env), Path("/x") / "roodini-photocraft")
        self.assertEqual(profiles.legacy_locations(home, "linux", env), [Path("/x") / "openfill-photocraft"])
        self.assertEqual(profiles.default_location(home, "linux", {}), home / ".config" / "roodini-photocraft")

    def test_the_old_folder_counts_only_for_roodinis_default_one(self):
        self.assertEqual(profiles.legacy_profile(self.new, self.home, "win32", {}), self.old)
        self.assertIsNone(profiles.legacy_profile(self.home / "elsewhere", self.home, "win32", {}))
        shutil.rmtree(self.old)
        self.assertIsNone(profiles.legacy_profile(self.new, self.home, "win32", {}))

    def test_a_chosen_folder_stays_where_the_artist_put_it(self):
        chosen = self.home / "my profile"
        for name in ("ROODINI_PHOTOCRAFT_PROFILE", "OPENFILL_PHOTOCRAFT_PROFILE"):
            env = {name: str(chosen)}
            self.assertEqual(profiles.default_profile(env), chosen.resolve(), name)
            self.assertIsNone(profiles.legacy_profile(self.new, self.home, "win32", env), name)
        both = {"ROODINI_PHOTOCRAFT_PROFILE": str(chosen), "OPENFILL_PHOTOCRAFT_PROFILE": str(self.old)}
        self.assertEqual(profiles.default_profile(both), chosen.resolve())  # the new variable wins
        with patch.dict(os.environ, {"OPENFILL_PHOTOCRAFT_PROFILE": str(chosen)}):
            from roodini_photocraft.bridge import default_profile

            self.assertEqual(default_profile(), chosen.resolve())
        self.assertOldUntouched()

    def test_environment_variables_prefer_the_new_name(self):
        with patch.dict(os.environ, {"OPENFILL_NO_BROWSER": "1"}):
            os.environ.pop("ROODINI_NO_BROWSER", None)
            self.assertEqual(brand.env("NO_BROWSER"), "1")
            os.environ["ROODINI_NO_BROWSER"] = "yes"
            self.assertEqual(brand.env("NO_BROWSER"), "yes")
            os.environ["ROODINI_NO_BROWSER"] = ""
            self.assertEqual(brand.env("NO_BROWSER"), "1")  # empty counts as unset, as before
        self.assertEqual(brand.env("SURELY_UNSET_NAME", "d"), "d")


class TheCopy(Folders):
    def test_first_start_copies_the_artists_files_and_nothing_of_a_session(self):
        moved = profiles.migrate(self.old, self.new)
        self.assertEqual(moved.status, "copied")
        self.assertEqual(moved.files, len(DURABLE))
        for rel in DURABLE:
            a, b = self.old / rel, self.new / rel
            self.assertEqual(a.read_bytes(), b.read_bytes(), rel)
            self.assertAlmostEqual(a.stat().st_mtime, b.stat().st_mtime, delta=0.01, msg=rel)
        for rel in SESSION:
            self.assertFalse((self.new / rel).exists(), rel)
        self.assertFalse((self.new / "exchange").exists())
        self.assertTrue((self.new / profiles.MARKER).is_file())
        self.assertEqual(list(self.new.parent.glob(".*staging*")), [])
        self.assertOldUntouched()
        record = (self.new / profiles.MARKER).read_text(encoding="utf-8")
        self.assertNotIn(FAKE_KEY, record + moved.line())
        self.assertNotIn(FAKE_CLOUD, record + moved.line())

    def test_a_migrated_profile_keeps_its_core_settings_byte_for_byte(self):
        from roodini.config import Paths
        from roodini.legacy import previous_profiles

        used, moved = profiles.prepare(self.new, self.old)
        self.assertEqual((used, moved.status), (self.new, "copied"))
        self.assertEqual(previous_profiles(self.new), (self.old,))  # told before the first Paths.for_profile
        paths = Paths.for_profile(used)
        self.assertTrue(str(paths.config).startswith(str(self.new)))
        self.assertEqual(paths.config.read_bytes(), (self.old / "openfill/config.json").read_bytes())
        self.assertIn(FAKE_KEY, paths.config.read_text(encoding="utf-8"))
        self.assertOldUntouched()

    def test_a_second_start_copies_nothing_and_brings_back_nothing(self):
        profiles.migrate(self.old, self.new)
        (self.new / "cloud-services.json").unlink()  # the artist forgot the key in Roodini
        shutil.rmtree(self.new / "canvas-reviews")
        (self.new / "bar.json").write_text('{"prompts": ["newer"]}', encoding="utf-8")
        again = profiles.migrate(self.old, self.new)
        self.assertEqual(again.status, "done before")
        self.assertFalse((self.new / "cloud-services.json").exists())
        self.assertFalse((self.new / "canvas-reviews").exists())
        self.assertEqual((self.new / "bar.json").read_text(encoding="utf-8"), '{"prompts": ["newer"]}')
        self.assertOldUntouched()

    def test_merging_into_a_newer_profile_keeps_automatic_cloud_off(self):
        # The old profile opted in. The new profile explicitly saved cloud settings with Automatic off.
        current = '{"enabled": true, "allow_images": true, "providers": {}}'
        write_tree(self.new, {"cloud-services.json": current})
        for _ in range(2):
            used, _moved = profiles.prepare(self.new, self.old)
            self.assertEqual(used, self.new)
            self.assertEqual((used / "cloud-services.json").read_text(encoding="utf8"), current)
            self.assertFalse((used / "cloud-automatic.json").exists())
        self.assertOldUntouched()

    def test_merge_failure_does_not_fall_back_to_more_permissive_cloud_settings(self):
        write_tree(self.new, {"cloud-services.json": '{"enabled": false}'})
        with patch.object(profiles, "_copy_checked", side_effect=OSError("disk full")), self.assertRaises(OSError):
            profiles.prepare(self.new, self.old)
        self.assertFalse((self.new / profiles.MARKER).exists())
        used, _moved = profiles.prepare(self.new, self.old)
        self.assertEqual(used, self.new)
        self.assertFalse((used / "cloud-automatic.json").exists())
        self.assertOldUntouched()

    def test_an_interrupted_copy_publishes_nothing_and_the_next_start_copies_it_all(self):
        real, calls = profiles._copy_checked, []

        def fails_on_the_fifth(src, dst):
            calls.append(src)
            if len(calls) == 5:
                raise OSError("disk full")
            real(src, dst)

        with patch.object(profiles, "_copy_checked", fails_on_the_fifth):
            used, moved = profiles.prepare(self.new, self.old)
        self.assertEqual(moved.status, "failed")
        self.assertEqual(used, self.old)  # this start keeps using OpenFill's folder: nothing missing
        self.assertFalse(self.new.exists())
        self.assertEqual(list(self.new.parent.glob(".*staging*")), [])
        self.assertNotIn(FAKE_KEY, moved.line())
        used, moved = profiles.prepare(self.new, self.old)
        self.assertEqual((used, moved.status, moved.files), (self.new, "copied", len(DURABLE)))
        self.assertOldUntouched()

    def test_a_crash_mid_copy_leaves_a_staging_folder_that_the_next_start_removes(self):
        staging = self.new.parent / f".{self.new.name}.staging-99999"
        write_tree(staging, {profiles.STAGING: "x", "bar.json": "{}"})
        long_ago = time.time() - 2 * profiles.STALE_S
        os.utime(staging / profiles.STAGING, (long_ago, long_ago))
        someone_elses = self.new.parent / f".{self.new.name}.staging-1"
        write_tree(someone_elses, {"bar.json": "{}"})  # no mark: not ours, never removed
        moved = profiles.migrate(self.old, self.new)
        self.assertEqual(moved.status, "copied")
        self.assertFalse(staging.exists())
        self.assertTrue(someone_elses.exists())
        self.assertEqual((self.new / "bar.json").read_bytes(), (self.old / "bar.json").read_bytes())

    def test_a_crash_while_adding_leaves_part_files_that_the_next_start_replaces(self):
        write_tree(self.new, {"bar.json": "{}", "cloud-services.json" + profiles.PART: "half"})
        part = self.new / ("cloud-services.json" + profiles.PART)
        long_ago = time.time() - 2 * profiles.STALE_S
        os.utime(part, (long_ago, long_ago))
        moved = profiles.migrate(self.old, self.new)
        self.assertEqual(moved.status, "added")
        self.assertFalse(part.exists())
        self.assertSame("cloud-services.json")

    def test_what_roodinis_folder_already_has_wins(self):
        write_tree(self.new, {"bar.json": '{"prompts": ["mine"]}', "exchange/x.png": "x", "companion.log": "new\n",
                              "openfill/config.json": '{"comfy_dir": "E:/New"}'})
        moved = profiles.migrate(self.old, self.new)
        self.assertEqual(moved.status, "added")
        self.assertEqual(moved.kept, 2)
        self.assertEqual(moved.files, len(DURABLE) - 2)
        self.assertEqual((self.new / "bar.json").read_text(encoding="utf-8"), '{"prompts": ["mine"]}')
        self.assertEqual((self.new / "openfill/config.json").read_text(encoding="utf-8"), '{"comfy_dir": "E:/New"}')
        self.assertSame("cloud-services.json")
        self.assertEqual((self.new / "companion.log").read_text(encoding="utf-8"), "new\n")
        self.assertTrue((self.new / profiles.MARKER).is_file())
        self.assertEqual(profiles.migrate(self.old, self.new).status, "done before")
        self.assertOldUntouched()

    def test_a_file_where_a_folder_would_go_is_left_alone(self):
        write_tree(self.new, {"canvas-reviews": "not a folder"})
        moved = profiles.migrate(self.old, self.new)
        self.assertEqual(moved.status, "added")
        self.assertEqual((self.new / "canvas-reviews").read_text(encoding="utf-8"), "not a folder")

    def test_no_old_folder_means_nothing_to_do(self):
        shutil.rmtree(self.old)
        self.assertEqual(profiles.migrate(self.old, self.new).status, "none")
        self.assertFalse(self.new.exists())
        self.assertEqual(profiles.prepare(self.new, None), (self.new, profiles.Moved("none")))

    def test_links_are_never_followed(self):
        outside = self.home / "outside"
        write_tree(outside, {"secret.txt": "s"})
        try:
            os.symlink(outside, self.old / "linked", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("no symbolic links here")
        self.before = snapshot(self.old)
        moved = profiles.migrate(self.old, self.new)
        self.assertEqual(moved.status, "copied")
        self.assertIn("linked", moved.skipped)
        self.assertFalse((self.new / "linked").exists())

    def test_an_installer_writing_defaults_gets_the_copied_folder_first(self):
        if sys.platform != "win32":
            self.skipTest("the fixture is the Windows layout")
        roaming = str(self.home / "AppData" / "Roaming")  # %APPDATA% names the profile's folder on Windows
        with patch("pathlib.Path.home", return_value=self.home), patch.dict(os.environ, {"APPDATA": roaming}):
            used, moved = profiles.ready_profile()
            again = profiles.ready_profile()
        self.assertEqual((used, moved.status), (self.new, "copied"))
        self.assertEqual((again[0], again[1].status), (self.new, "done before"))
        self.assertSame("openfill/config.json")
        self.assertOldUntouched()

    def test_the_launcher_copies_before_anything_is_made_and_starts_on_the_new_folder(self):
        started = {}

        def fake_start(args, profile, exchange, command, legacy=None):
            started.update(profile=profile, exchange=exchange, legacy=legacy)
            return 0

        with patch.object(start, "default_profile", return_value=self.new), \
                patch.object(start, "legacy_profile", return_value=self.old), \
                patch.object(start, "find_photocraft", return_value=["photocraft"]), \
                patch.object(start, "running_companion", return_value=None), \
                patch.object(start, "_start", side_effect=fake_start), \
                patch.object(start, "_keep_output"):
            self.assertEqual(start.main(["--no-bar"]), 0)
        self.assertEqual(started, {"profile": self.new, "exchange": self.new / "exchange", "legacy": self.old})
        self.assertTrue((self.new / profiles.MARKER).is_file())
        self.assertEqual((self.new / "bar.json").read_bytes(), (self.old / "bar.json").read_bytes())
        self.assertOldUntouched()


class Handover(Folders):
    def test_a_running_openfill_takes_the_files_and_nothing_is_copied(self):
        old_session = {"pid": 4321, "base": "http://127.0.0.1:1", "key": "k"}
        seen = []

        def running(profile, *_patience):
            seen.append(profile)
            return old_session if profile == self.old else None

        with patch.object(start, "default_profile", return_value=self.new), \
                patch.object(start, "legacy_profile", return_value=self.old), \
                patch.object(start, "find_photocraft", return_value=["photocraft"]), \
                patch.object(start, "running_companion", side_effect=running), \
                patch.object(start, "hand_over", return_value=0) as over, \
                patch.object(start, "_start") as fresh, patch.object(start, "_keep_output"):
            self.assertEqual(start.main(["--no-bar", "a.png"]), 0)
        self.assertEqual(seen, [self.new, self.old])
        over.assert_called_once_with(old_session, ["a.png"], ["photocraft"])
        fresh.assert_not_called()
        self.assertFalse(self.new.exists())  # copied later, once OpenFill has closed
        self.assertOldUntouched()

    def test_a_photocraft_openfill_started_is_reached_with_its_own_token_and_folder(self):
        with patch.object(start, "ControlClient") as made:
            made.return_value.call.return_value = {}
            client, exchange = start.attach_legacy(1, self.old)
        made.assert_called_once_with(1, self.old / "control.token")
        self.assertIs(client, made.return_value)
        self.assertEqual(exchange, self.old / "exchange")
        with patch.object(start, "ControlClient") as made:
            made.return_value.call.side_effect = ControlError("refused")
            self.assertIsNone(start.attach_legacy(1, self.old))
        self.assertIsNone(start.attach_legacy(1, None))
        self.assertIsNone(start.attach_legacy(1, self.home))  # no token there
        self.assertOldUntouched()

    def test_each_companion_gets_the_header_it_reads(self):
        old = start._req({"base": "http://127.0.0.1:1", "key": "k"}, "/api/ping")
        new = start._req({"base": "http://127.0.0.1:1", "key": "k", "header": "X-Roodini-Key"}, "/api/ping")
        self.assertEqual(old.get_header("X-openfill-key"), "k")
        self.assertIsNone(old.get_header("X-roodini-key"))
        self.assertEqual(new.get_header("X-roodini-key"), "k")
        self.assertIsNone(new.get_header("X-openfill-key"))

    def test_a_launcher_of_048_finds_roodini_running_in_openfills_folder(self):
        session = {"pid": os.getpid(), "base": "http://127.0.0.1:2", "key": "k2"}
        (self.old / "companion.json").unlink()
        self.assertTrue(start._tell_legacy(self.old, session))
        self.assertEqual(json.loads((self.old / "companion.json").read_text(encoding="utf-8")), session)
        start._untell_legacy(self.old)
        self.assertFalse((self.old / "companion.json").exists())
        start._tell_legacy(self.old, session)
        (self.old / "companion.json").write_text(json.dumps({"pid": 1, "base": "b", "key": "x"}), encoding="utf-8")
        start._untell_legacy(self.old)  # 0.48 wrote its own since: left alone
        self.assertEqual(json.loads((self.old / "companion.json").read_text(encoding="utf-8"))["pid"], 1)
        self.assertFalse(start._tell_legacy(None, session))
        self.assertFalse(start._tell_legacy(self.home / "missing", session))


class ThePage(unittest.TestCase):
    """The page's key, in either header, on a real local server (a free port, never 7878)."""

    def setUp(self):
        from roodini_photocraft import web

        self.web = web
        api = SimpleNamespace(key="the-key")
        self.server, url = web.serve(api, 0)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = url.split("/?key=")[0]

    def ask(self, headers):
        request = urllib.request.Request(self.base + "/api/ping", headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=10) as reply:
                return reply.status, reply.headers.get("Server", "")
        except urllib.error.HTTPError as err:
            return err.code, ""

    def test_either_header_with_the_key_is_let_in(self):
        status, server = self.ask({"X-Roodini-Key": "the-key"})
        self.assertEqual(status, 200)
        self.assertIn("RoodiniPhotoCraft", server)
        self.assertEqual(self.ask({"X-OpenFill-Key": "the-key"})[0], 200)  # a launcher of 0.48 handing over
        self.assertEqual(self.ask({"X-Roodini-Key": "the-key", "X-OpenFill-Key": "the-key"})[0], 200)

    def test_a_missing_wrong_or_conflicting_key_is_refused(self):
        self.assertEqual(self.ask({})[0], 403)
        self.assertEqual(self.ask({"X-Roodini-Key": "nope"})[0], 403)
        self.assertEqual(self.ask({"X-OpenFill-Key": "nope"})[0], 403)
        self.assertEqual(self.ask({"X-Roodini-Key": "the-key", "X-OpenFill-Key": "nope"})[0], 403)
        self.assertEqual(self.ask({"X-Roodini-Key": "nope", "X-OpenFill-Key": "the-key"})[0], 403)

    def test_the_page_sends_the_new_header_and_ids(self):
        page = (ROOT / "photocraft" / "roodini_photocraft" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn('"X-Roodini-Key":KEY', page)
        self.assertNotIn("openfill-auto", page)
        self.assertNotIn("X-OpenFill-Key", page)


class AutomaticIds(unittest.TestCase):
    def test_the_new_ids(self):
        from roodini_photocraft import edit_plan, generate, removal_plan

        self.assertEqual((removal_plan.AUTO_REMOVAL, edit_plan.AUTO_EDIT, generate.AUTO),
                         ("roodini-auto", "roodini-auto-edit", "roodini-auto-generate"))

    def test_old_ids_read_as_new_and_nothing_else_changes(self):
        saved = json.loads(DURABLE["bar.json"])
        read = brand.method_ids(saved)
        self.assertEqual(read["generateModel"], "roodini-auto-generate")
        self.assertEqual(read["prompts"], ["a red fox", "openfill-auto"])  # a prompt is the artist's words
        self.assertEqual(saved["generateModel"], "openfill-auto-generate")  # the record read is not changed
        request = {"model": "openfill-auto-edit", "removal": "openfill-auto", "prompt": "openfill-auto-edit"}
        self.assertEqual(brand.method_ids(request), {"model": "roodini-auto-edit", "removal": "roodini-auto",
                                                     "prompt": "openfill-auto-edit"})
        same = {"model": "openfill-auto-generate-v2", "removal": "LaMa (Big-LaMa)"}
        self.assertIs(brand.method_ids(same), same)
        self.assertEqual(brand.method_ids(None), None)

    def test_the_bar_reads_old_choices_as_new(self):
        from roodini_photocraft.bar import Bar

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bar.json"
            path.write_text(DURABLE["bar.json"], encoding="utf-8")
            prefs = Bar._load_prefs(SimpleNamespace(settings_file=path))
        self.assertEqual(prefs["generateModel"], "roodini-auto-generate")
        self.assertEqual(prefs["seenVersion"], "0.48.0")

    def test_ratings_and_kept_choices_read_as_new(self):
        with tempfile.TemporaryDirectory() as folder:
            write_tree(Path(folder), DURABLE)
            rows = keep_order._rows(Path(folder) / "edit-choices.jsonl")
            ratings = keep_order._ratings(Path(folder) / "canvas-reviews")
        self.assertEqual(rows[1]["kept"], "roodini-auto-edit")
        self.assertEqual(rows[1]["offered"], ["roodini-auto-edit"])
        self.assertEqual(rows[0]["offered"], ["Qwen", "H3"])
        self.assertIn({"kind": "remove:1", "operation": "remove", "method": "roodini-auto", "rating": 5}, ratings)
        self.assertIn({"kind": None, "operation": "fill", "method": "Qwen", "rating": 2}, ratings)

    def test_the_page_and_a_service_start_read_old_ids_as_new(self):
        from roodini_photocraft.service import Service
        from roodini_photocraft.web import Api

        seen = {}
        api = SimpleNamespace(service=SimpleNamespace(app=None), cloud=lambda body: seen.setdefault("cloud", body))
        Api.post(api, "/api/cloud", {"model": "openfill-auto-generate"})
        self.assertEqual(seen["cloud"], {"model": "roodini-auto-generate"})
        lock = Mock()
        lock.acquire.return_value = True
        svc = SimpleNamespace(_operation_lock=lock, _start=lambda kind, params: seen.setdefault("start", params))
        Service.start(svc, "fill", {"model": "openfill-auto-edit", "prompt": "x"})
        self.assertEqual(seen["start"], {"model": "roodini-auto-edit", "prompt": "x"})


class PhotoCraftNames(unittest.TestCase):
    def test_the_menu_entry_is_roodinis_and_openfills_goes(self):
        removed, installed = [], []

        def run(command, **params):
            if command == "plugin.remove":
                removed.append(params["id"])
                raise ControlError("no such plug-in")
            installed.append(params)
            return {}

        client = Mock()
        client.run.side_effect = run
        self.assertEqual(menu.install(client), ["Roodini"])
        for plugin_id in ("app.openfill.panel", "app.openfill.fill", "app.openfill.txt2img", "app.roodini.fill"):
            self.assertIn(plugin_id, removed)
        self.assertNotIn("app.roodini.panel", removed)
        self.assertTrue(all(plugin_id.startswith(("app.roodini.", "app.openfill.")) for plugin_id in removed))
        data = menu.manifest("panel", "Roodini")
        self.assertEqual((data["id"], data["name"], data["author"]), ("app.roodini.panel", "Roodini", "Roodini"))
        self.assertEqual(len(installed), 1)

    def test_a_pick_of_either_entry_opens_the_bar(self):
        from roodini_photocraft.service import MENU_LABELS

        self.assertEqual(menu.LABEL_ACTION, {"Roodini": "panel", "OpenFill": "panel"})
        self.assertEqual(MENU_LABELS, {"Roodini", "OpenFill"})
        self.assertTrue({"Roodini", "OpenFill"} <= selection.PICK_STEPS)

    def test_helper_tabs_are_written_as_roodini_and_known_by_either_name(self):
        for prefix in ("Roodini", "OpenFill"):
            for name in (f"{prefix} mask.png", f"{prefix} mask 2.png", f"{prefix} mask 4108-7.png"):
                self.assertTrue(helper_tab(name, "mask"), name)
                self.assertTrue(menu.SCRATCH_NAME.fullmatch(name), name)
            for name in (f"{prefix} export", f"{prefix} mask"):
                self.assertTrue(helper_name(name) and menu.SCRATCH_NAME.fullmatch(name), name)
        for name in ("My Roodini layer.png", "Roodini layer.psd", "roodini export", "Roodini exports",
                     "OpenFill results", "Roodini results", "Roodini result", "Roodini layer 2.png.psd"):
            self.assertFalse(menu.SCRATCH_NAME.fullmatch(name), name)
            self.assertFalse(helper_name(name), name)
        self.assertFalse(menu.SCRATCH_NAME.fullmatch("Roodini picture.png"))  # a helper, but not one the watcher skips
        self.assertTrue(helper_tab("Roodini picture.png"))
        self.assertEqual(selection.COPY_NAME, "Roodini export")
        tabs = {0: {"name": "photo.png"}, 3: {"name": "OpenFill export"}, 2: {"name": "Roodini export"},
                4: {"name": "Roodini exports"}}
        self.assertEqual(selection.copies(tabs), [2, 3])

    def test_history_and_scratch_names(self):
        self.assertEqual(brand.RESULT_STEP, "Roodini result")
        self.assertEqual((brand.EXPORT_TAB, brand.MASK_TAB, brand.SELECTION_CHANNEL, brand.SAMPLES_CHANNEL),
                         ("Roodini export", "Roodini mask", "Roodini selection", "Roodini texture samples"))
        from roodini_photocraft import wevisone

        self.assertEqual(wevisone.SELECTION_UPLOADS, "roodini/selection")

    def test_gimps_settings_are_found_under_either_name(self):
        from roodini_photocraft.gimp_side import gimp_comfy_dirs

        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            if sys.platform == "win32":
                gimp, env = base / "GIMP", {"APPDATA": str(base)}
            elif sys.platform == "darwin":
                gimp, env = base / "Library" / "Application Support" / "GIMP", {"HOME": str(base)}
            else:
                gimp, env = base / "GIMP", {"XDG_CONFIG_HOME": str(base)}
            write_tree(gimp, {"3.0/openfill/config.json": json.dumps({"comfy_dir": "C:/Old"}),
                              "3.2/roodini/config.json": json.dumps({"comfy_dir": "C:/New"})})
            with patch.dict(os.environ, env):
                found = gimp_comfy_dirs()
        self.assertEqual(found[:2], ["C:/New", "C:/Old"])


if __name__ == "__main__":
    unittest.main()
