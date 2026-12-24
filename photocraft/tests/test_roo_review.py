# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The review of the rename to Roodini (0.49), second round: Roodini's shortcuts replaced or removed only where they
are this copy's (another copy of Roodini in another folder keeps its own), an old shortcut retired or changed in place
only when its label and its target are OpenFill's, a change in place that does not check out put back; on Linux an
entry removed only when it runs the installers' command, and another program's command or link of the same name never
written over; on macOS the signed app OpenFill installed kept on uninstall too; and the companion's start when the
artist's settings cannot be copied (a message, nothing started, nothing changed).

Everything happens in temporary folders. No real profile, shortcut, Start menu or installed runtime is touched; no
network, no PhotoCraft, no ComfyUI."""

import contextlib
import hashlib
import io
import json
import os
import plistlib
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import key_ring  # noqa: E402, F401  (no test asks for real keys)
from roodini_photocraft import __main__ as companion  # noqa: E402
from roodini_photocraft import install, places, profiles  # noqa: E402

from roodini.config import Paths  # noqa: E402


def tree(folder):
    """Every file under ``folder`` with its SHA-256 (the snapshot that must not change)."""
    folder = Path(folder)
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()} if folder.is_dir() else {}


def home_name():
    """The name of the program folder on Windows."""
    return places.TITLE


class Folders(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Roodini review ")))


# Windows shortcuts: only this copy's are replaced or removed; old ones by label and target --------------------------


class Shortcuts(Folders):
    """Shortcuts are JSON files here; make_shortcut and read_shortcut stand in for PowerShell (the description is the
    one make_shortcut would write)."""

    def setUp(self):
        super().setUp()
        self.home = self.root / "user" / home_name()
        self.enterContext(patch.object(install, "windows_home", return_value=self.home))
        self.old_home = install.legacy_windows_homes()[0]          # the copy installed as OpenFill, beside it
        self.other = self.root / "elsewhere" / home_name()        # another copy of Roodini, in another folder
        for home in (self.home, self.old_home, self.other):
            (home / "app").mkdir(parents=True)
        (self.home / "app" / "joey.ico").write_bytes(b"ico")
        self.start, self.desktop, self.common = (self.root / name for name in ("Start", "Desktop", "Common"))
        for folder in (self.start, self.desktop, self.common):
            folder.mkdir()
        venv = self.root / "venv" / "Scripts"
        venv.mkdir(parents=True)
        self.python = venv / "python.exe"
        self.python.write_bytes(b"")
        (venv / "pythonw.exe").write_bytes(b"")
        self.enterContext(patch.object(install, "make_shortcut", self.make))
        self.enterContext(patch.object(install, "read_shortcut", self.read))
        self.enterContext(patch.object(install, "windows_shortcut_paths", return_value=[
            self.start / f"{install.WINDOWS_NAME}.lnk", self.desktop / f"{install.WINDOWS_NAME}.lnk"]))
        self.enterContext(patch.object(install, "common_shortcut_folders", return_value=[self.common]))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def info(self, home, boot, description=None, workdir=None):
        app = home / "app"
        return {"target": str(self.python.with_name("pythonw.exe")), "arguments": f'"{app / boot}"',
                "workdir": str(workdir or app), "icon": "",
                "description": install.DESCRIPTION if description is None else description}

    def put(self, link, info):
        link.write_text(json.dumps(info), encoding="utf-8")
        return link.read_bytes()

    @staticmethod
    def make(link, target, arguments, workdir, icon):
        link.parent.mkdir(parents=True, exist_ok=True)
        link.write_text(json.dumps({"target": target, "arguments": arguments, "workdir": str(workdir), "icon": icon,
                                    "description": install.DESCRIPTION}), encoding="utf-8")

    @staticmethod
    def read(link):
        try:
            return json.loads(link.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def new_links(self):
        return [*install.windows_shortcut_paths(), install.windows_uninstall_shortcut()]

    def test_installing_never_replaces_another_copys_shortcut_of_the_same_name(self):
        link = install.windows_shortcut_paths()[0]
        raw = self.put(link, self.info(self.other, install.BOOT))
        with self.assertRaises(OSError) as caught:
            install.windows_shortcuts(self.home, str(self.python))
        self.assertIn(str(link), str(caught.exception))
        self.assertEqual(link.read_bytes(), raw)
        self.assertFalse(install.windows_shortcut_paths()[1].exists())     # nothing made before it stopped
        self.assertFalse(install.windows_uninstall_shortcut().exists())

    def test_installing_never_replaces_someone_elses_shortcut_of_the_same_name(self):
        link = install.windows_uninstall_shortcut()
        raw = self.put(link, {"target": r"C:\Tools\cleanup.exe", "arguments": "", "workdir": "", "icon": "",
                              "description": "mine"})
        with self.assertRaises(OSError):
            install.windows_shortcuts(self.home, str(self.python))
        self.assertEqual(link.read_bytes(), raw)

    def test_the_plain_installer_stops_before_copying_when_a_name_is_taken(self):
        link = install.windows_shortcut_paths()[1]
        raw = self.put(link, self.info(self.other, install.BOOT))
        shutil.rmtree(self.home)
        with patch.object(install, "copy_app") as copy, \
                patch("roodini_photocraft.__main__.find_photocraft", return_value=["PhotoCraft"]), \
                patch.object(sys, "path", sys.path.copy()):
            self.assertEqual(install.install_windows(str(self.python)), 1)
        copy.assert_not_called()
        self.assertEqual(link.read_bytes(), raw)
        self.assertFalse(self.home.exists())

    def test_this_copys_own_shortcuts_are_replaced(self):
        install.windows_shortcuts(self.home, str(self.python))
        made = install.windows_shortcuts(self.home, str(self.python))     # a second install over the first
        self.assertEqual(len(made["shortcuts"]), 2)
        for link in self.new_links():
            self.assertEqual(install.shortcut_kind(link, [self.home]),
                             "uninstall" if link == install.windows_uninstall_shortcut() else "start")

    def test_uninstalling_leaves_another_copys_shortcuts(self):
        raws = {link: self.put(link, self.info(self.other, install.UNINSTALL_BOOT
                                               if link == install.windows_uninstall_shortcut() else install.BOOT))
                for link in self.new_links()}
        install.uninstall_windows()
        for link, raw in raws.items():
            self.assertEqual(link.read_bytes(), raw, link)
        self.assertFalse((self.home / "app").exists())                  # this copy is removed all the same

    def test_uninstalling_removes_this_copys_shortcuts(self):
        install.windows_shortcuts(self.home, str(self.python))
        install.uninstall_windows()
        for link in self.new_links():
            self.assertFalse(link.exists(), link)

    def test_uninstalling_leaves_the_old_copys_own_shortcut(self):
        link = self.start / f"{install.LEGACY_WINDOWS_NAMES[0]}.lnk"
        raw = self.put(link, self.info(self.old_home, "OpenFill for PhotoCraft.pyw",
                                       description=install.LEGACY_DESCRIPTIONS[0]))
        install.uninstall_windows()
        self.assertEqual(link.read_bytes(), raw)                        # it still starts the copy that stays

    def test_an_old_shortcut_whose_label_does_not_match_its_target_stays(self):
        # Named as OpenFill's uninstall shortcut, but it starts OpenFill: not one OpenFill's installer made.
        link = self.start / f"{install.LEGACY_UNINSTALL_NAMES[0]}.lnk"
        raw = self.put(link, self.info(self.old_home, "OpenFill for PhotoCraft.pyw",
                                       description=install.LEGACY_DESCRIPTIONS[0]))
        made = install.windows_shortcuts(self.home, str(self.python))
        self.assertEqual(link.read_bytes(), raw)
        (row,) = [r for r in made["retired"] if Path(r["link"]) == link]
        self.assertTrue(row["action"].startswith("left"), row)

    def locked(self, link):
        real = Path.unlink

        def unlink(path, missing_ok=False):
            if path == link:
                raise PermissionError("the Start menu for all users")
            return real(path, missing_ok=missing_ok)

        return patch.object(Path, "unlink", unlink)

    def test_an_old_all_users_shortcut_is_changed_in_place_only_with_openfills_label(self):
        link = self.common / f"{install.LEGACY_WINDOWS_NAMES[0]}.lnk"
        raw = self.put(link, self.info(self.old_home, "OpenFill for PhotoCraft.pyw", description="My PhotoCraft"))
        with self.locked(link):
            made = install.windows_shortcuts(self.home, str(self.python))
        self.assertEqual(link.read_bytes(), raw)
        (row,) = [r for r in made["retired"] if Path(r["link"]) == link]
        self.assertTrue(row["action"].startswith("left"), row)
        # With OpenFill's own description it is OpenFill's: pointed at Roodini in place.
        self.put(link, self.info(self.old_home, "OpenFill for PhotoCraft.pyw",
                                 description=install.LEGACY_DESCRIPTIONS[0]))
        with self.locked(link):
            made = install.windows_shortcuts(self.home, str(self.python))
        (row,) = [r for r in made["retired"] if Path(r["link"]) == link]
        self.assertEqual(row["action"], "pointed at Roodini (could not be removed)")
        self.assertEqual(install.shortcut_kind(link, [self.home]), "start")

    def test_a_change_in_place_that_does_not_check_out_is_put_back(self):
        link = self.common / f"{install.LEGACY_WINDOWS_NAMES[0]}.lnk"
        raw = self.put(link, self.info(self.old_home, "OpenFill for PhotoCraft.pyw",
                                       description=install.LEGACY_DESCRIPTIONS[0]))
        make = self.make

        def wrong(path, target, arguments, workdir, icon):   # the new shortcut comes out with another folder
            make(path, target, arguments, self.root if path == link else workdir, icon)

        with self.locked(link), patch.object(install, "make_shortcut", wrong):
            made = install.windows_shortcuts(self.home, str(self.python))
        self.assertEqual(link.read_bytes(), raw)
        (row,) = [r for r in made["retired"] if Path(r["link"]) == link]
        self.assertTrue(row["action"].startswith("left"), row)


# Linux menu entries and commands --------------------------------------------------------------------------------


class Linux(Folders):
    def setUp(self):
        super().setUp()
        self.data, self.bin = self.root / "share", self.root / "bin"
        self.apps = self.data / "applications"
        self.apps.mkdir(parents=True)
        self.bin.mkdir()
        for target, value in (("data_home", self.data), ("bin_dir", self.bin)):
            self.enterContext(patch.object(install, target, return_value=value))
        self.enterContext(patch.object(install, "refresh_menus"))
        self.enterContext(patch.object(install, "desktop_sources", return_value=[]))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.app = self.root / "app"
        self.app.mkdir()

    def symlink(self, link, target):
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError) as err:
            self.skipTest(f"this computer makes no symbolic links: {err}")

    def test_uninstalling_checks_an_old_entrys_command_as_the_upgrade_does(self):
        old = "X-OpenFill-Launcher=true"
        others = {
            # OpenFill's marker line, but another program's command: not OpenFill's entry.
            "openfill-photocraft.desktop": f"[Desktop Entry]\nName=Mine\nExec=/opt/tools/viewer %F\n{old}\n",
            "openfill-photocraft-uninstall.desktop": f"[Desktop Entry]\nName=Mine\nExec=/opt/tools/clean\n{old}\n",
        }
        for name, text in others.items():
            (self.apps / name).write_text(text, encoding="utf-8")
        install.uninstall()
        for name, text in others.items():
            self.assertEqual((self.apps / name).read_text(encoding="utf-8"), text, name)

    def test_uninstalling_still_removes_the_entries_that_run_its_commands(self):
        install.write_command(self.app, "/usr/bin/python3")
        install.install_entry(self.bin / install.COMMAND, None, True)
        install.install_uninstall_entry()
        (self.apps / "openfill-photocraft.desktop").write_text(
            f'[Desktop Entry]\nName=PhotoCraft with OpenFill\nExec="{self.bin / "openfill-photocraft"}" %F\n'
            "X-OpenFill-Launcher=true\n", encoding="utf-8")
        install.uninstall()
        for name in (install.SEPARATE_ID, install.UNINSTALL_ID, "openfill-photocraft.desktop"):
            self.assertFalse((self.apps / name).exists(), name)

    def test_another_programs_command_of_the_same_name_is_never_written_over(self):
        theirs = self.bin / install.COMMAND
        theirs.write_text("#!/bin/sh\nexec /opt/tools/roodini-photocraft \"$@\"\n", encoding="utf-8")
        raw = theirs.read_bytes()
        with self.assertRaises(FileExistsError):
            install.write_command(self.app, "/usr/bin/python3")
        self.assertEqual(theirs.read_bytes(), raw)
        self.assertFalse((self.bin / install.UNINSTALL_COMMAND).exists())
        with patch.object(install.sys, "platform", "linux"), patch.object(install, "copy_app") as copy, \
                patch("roodini_photocraft.__main__.find_photocraft", return_value=["/usr/bin/photocraft"]), \
                patch.object(sys, "path", sys.path.copy()):
            self.assertEqual(install.install(False, False, "/usr/bin/python3"), 1)
        copy.assert_not_called()
        self.assertEqual(theirs.read_bytes(), raw)

    def test_a_link_with_the_command_name_is_never_written_through(self):
        program = self.root / "other" / "tool"
        program.parent.mkdir()
        program.write_text("#!/bin/sh\necho another program\n", encoding="utf-8")
        raw = program.read_bytes()
        self.symlink(self.bin / install.COMMAND, program)
        with self.assertRaises(FileExistsError):
            install.write_command(self.app, "/usr/bin/python3")
        self.assertEqual(program.read_bytes(), raw)

    def test_a_link_with_openfills_command_name_is_never_written_through(self):
        # A link named as OpenFill's command, to a file that reads like one of OpenFill's: never followed.
        program = self.root / "other" / "openfill-photocraft"
        program.parent.mkdir()
        program.write_text(
            "#!/bin/sh\n"
            "# OpenFill for PhotoCraft (written by its installer; remove with: openfill-photocraft-uninstall)\n"
            'exec "/usr/bin/python3" -m openfill_photocraft "$@"\n', encoding="utf-8")
        raw = program.read_bytes()
        self.symlink(self.bin / "openfill-photocraft", program)
        self.assertEqual(install.forward_legacy_commands(), [])
        install.uninstall()
        self.assertEqual(program.read_bytes(), raw)
        self.assertTrue((self.bin / "openfill-photocraft").is_symlink())


# macOS: the signed app OpenFill installed stays as the fallback --------------------------------------------------


class Mac(Folders):
    def test_uninstalling_keeps_the_signed_openfill_app(self):
        source = self.root / "release"
        (source / "roodini_photocraft" / "static").mkdir(parents=True)
        (source / "roodini_photocraft" / "static" / "joey.icns").write_bytes(b"icns")
        (source / "roodini").mkdir()
        (source / "models").mkdir()
        for name in ("catalog.json", "comfy_setup.json"):
            (source / "models" / name).write_text("{}", encoding="utf-8")
        apps = self.root / "Applications"
        signed = apps / "PhotoCraft with OpenFill.app"
        (signed / "Contents" / "MacOS").mkdir(parents=True)
        (signed / "Contents" / "MacOS" / "openfill-photocraft").write_bytes(bytes.fromhex("cffaedfe") + b"signed")
        (signed / "Contents" / "Info.plist").write_bytes(plistlib.dumps(
            {"CFBundleIdentifier": "com.openfill.photocraft", "CFBundleExecutable": "openfill-photocraft"}))
        before = tree(signed)
        with patch.object(install, "source_root", return_value=source), \
                patch("roodini_photocraft.__main__.find_photocraft", return_value=["PhotoCraft"]), \
                patch.object(install, "mac_home", return_value=self.root / "support"), \
                patch.object(install, "mac_app", return_value=apps / f"{install.MAC_NAME}.app"), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(install.install_mac(sys.executable), 0)
            self.assertEqual(tree(signed), before)
            install.uninstall_mac()
            self.assertEqual(tree(signed), before)
            self.assertFalse(install.mac_app().exists() or install.mac_uninstall_app().exists())


# The companion's start when the artist's settings cannot be copied ---------------------------------------------


class StartWithoutTheSettings(Folders):
    def setUp(self):
        super().setUp()
        self.old = self.root / "old profile"
        (self.old / "openfill").mkdir(parents=True)
        (self.old / "openfill" / "config.json").write_text('{"hf_token": "hf_REVIEWSENTINEL"}', encoding="utf-8")
        (self.old / "bar.json").write_text('{"prompts": ["a kangaroo"]}', encoding="utf-8")
        self.new = self.root / "new profile"
        self.before = tree(self.old)
        self.told = []
        for name, value in (("default_profile", lambda: self.new), ("legacy_profile", lambda profile: self.old),
                            ("find_photocraft", lambda explicit: ["photocraft"]),
                            ("running_companion", lambda profile, *_patience: None), ("_keep_output", lambda profile: None),
                            ("tell", lambda title, text, ask=False: self.told.append((title, text)))):
            self.enterContext(patch.object(companion, name, value))
        self.start = self.enterContext(patch.object(companion, "_start", return_value=0))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))

    def assert_told_and_stopped(self, code):
        self.assertEqual(code, 1)
        self.start.assert_not_called()                          # nothing starts: never with blank defaults
        ((title, text),) = self.told
        self.assertEqual(title, "Roodini did not start")
        self.assertIn("could not copy your OpenFill settings", text)
        self.assertIn("Nothing was changed", text)
        self.assertIn("start Roodini again", text)
        self.assertNotIn("hf_REVIEWSENTINEL", text)
        self.assertEqual(tree(self.old), self.before)
        self.assertFalse((self.new / "roodini" / "config.json").exists())

    def test_a_failed_copy_of_the_core_settings_is_told_and_nothing_starts(self):
        from roodini import legacy

        with patch.object(legacy, "_copy_verified", side_effect=OSError(28, "No space left on device")):
            code = companion.main(["--no-bar"])
        self.assert_told_and_stopped(code)
        self.assertIn("No space left on device", self.told[0][1])
        # The next start, with the problem gone, copies them and starts.
        self.told.clear()
        self.assertEqual(companion.main(["--no-bar"]), 0)
        self.assertEqual(self.told, [])
        # Copied byte for byte, then the Hugging Face key moved into the key store: only its value is blanked.
        self.assertEqual(Paths.for_profile(self.new).config.read_bytes(),
                         (self.old / "openfill" / "config.json").read_bytes().replace(b"hf_REVIEWSENTINEL", b""))
        from roodini import key_store

        self.assertEqual(key_store.KeyStore(self.new / "roodini").get(key_store.HUGGING_FACE), "hf_REVIEWSENTINEL")

    def test_a_failed_merge_into_an_existing_profile_is_told_and_nothing_starts(self):
        self.new.mkdir()
        (self.new / "bar.json").write_text('{"prompts": ["newer"]}', encoding="utf-8")
        with patch.object(profiles, "_copy_checked", side_effect=OSError("copy differs")):
            code = companion.main(["--no-bar"])
        self.assert_told_and_stopped(code)
        self.assertEqual((self.new / "bar.json").read_text(encoding="utf-8"), '{"prompts": ["newer"]}')


if __name__ == "__main__":
    unittest.main()
