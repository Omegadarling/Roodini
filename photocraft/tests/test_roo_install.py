# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The rename to Roodini (0.49), installer side: the plain installer puts Roodini for PhotoCraft in its own folder
beside the copy OpenFill for PhotoCraft left, which stays untouched and is not offered for going back; in a versioned
layout, going back from 0.49 to a 0.48 runtime kept in the folder used before the rename (with its own packages and
profile) and staying; shortcuts, menu entries, commands and macOS apps replaced only where provably OpenFill's; the
renamed install scripts.

Everything happens in temporary folders laid out as the old installs left them. No real profile, shortcut, Start menu
or installed runtime is touched; no network, no PhotoCraft, no ComfyUI."""

import contextlib
import hashlib
import io
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]
SRC = ROOT / "photocraft"

from roodini_photocraft import install, places, versions  # noqa: E402

OLDEST, OLD, NEW = "0.47.0", "0.48.0", "0.49.0"
# The launcher of a versioned 0.48 layout (versions.py), as it was written before the rename, byte for byte.
OLD_LAUNCHER = """import sys
from pathlib import Path

app = Path(__file__).resolve().parent
runtime = app / ".versions" / "{version}"
previous = app / '.versions/{previous}'
sys.path.insert(0, str(runtime if (runtime / "openfill_photocraft" / "__init__.py").is_file() else previous))
from openfill_photocraft.__main__ import main
raise SystemExit(main(sys.argv[1:]))
"""
# Each fake version's main says which package, file and profile it ran with, and exits 7.
FAKE_MAIN = """import json, os, sys
from pathlib import Path


def main(argv):
    Path(os.environ["ROO_TEST_OUT"]).write_text(json.dumps({
        "package": __package__, "file": __file__, "argv": argv, "argv0": sys.argv[0],
        "profile": os.environ.get("OPENFILL_PHOTOCRAFT_PROFILE"),
        "roodini_profile": os.environ.get("ROODINI_PHOTOCRAFT_PROFILE")}), encoding="utf-8")
    return 7
"""


def tree(folder):
    """Every file under ``folder`` with its SHA-256 (the snapshot that must not change)."""
    folder = Path(folder)
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts}


def runtime(folder, packages):
    for package in packages:
        (folder / package).mkdir(parents=True)
        (folder / package / "__init__.py").write_text("", encoding="utf-8")
    (folder / packages[0] / "__main__.py").write_text(FAKE_MAIN, encoding="utf-8")
    return folder


def old_install(root, *, start=OLD):
    """A versioned folder from before the rename: app/OpenFill for PhotoCraft.pyw starting 0.48.0,
    app/.versions/{0.47,0.48}, a release backup and installation.json."""
    home = Path(root) / places.LEGACY_TITLES[0]
    app = home / "app"
    for version in (OLDEST, OLD):
        runtime(app / ".versions" / version, versions.LEGACY_PACKAGES)
    previous = OLDEST if start == OLD else OLD
    (app / versions.LEGACY_LAUNCHERS[0]).write_text(OLD_LAUNCHER.format(version=start, previous=previous),
                                                    encoding="utf-8")
    backup = home / "backups" / f"before-{OLD}-20261218-140000"
    backup.mkdir(parents=True)
    (backup / versions.LEGACY_LAUNCHERS[0]).write_text(OLD_LAUNCHER.format(version=OLDEST, previous=OLDEST),
                                                       encoding="utf-8")
    (backup / versions.RECEIPT).write_text(json.dumps({"version": OLDEST}), encoding="utf-8")
    (home / versions.RECEIPT).write_text(json.dumps({"version": OLD, "backup": str(backup)}), encoding="utf-8")
    return home


def new_install(root):
    """Roodini's folder as a versioned 0.49 release leaves it: its launcher falls back to the 0.48 runtime in the old
    one."""
    home = Path(root) / places.TITLE
    app = home / "app"
    live = runtime(app / ".versions" / NEW, versions.PACKAGES)
    fallback = Path(root) / places.LEGACY_TITLES[0] / "app" / ".versions" / OLD
    (app / versions.LAUNCHER).write_text(versions.launcher_text(NEW, fallback), encoding="utf-8")
    return live


class Folders(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Roodini rename "))).resolve()  # a Mac's is a link
        self.out = self.root / "ran.json"

    def run_launcher(self, launcher, **env):
        """Start a launcher as the shortcut does (another Python process) and return what its main recorded."""
        self.out.unlink(missing_ok=True)
        environment = {k: v for k, v in os.environ.items()
                       if k not in ("PYTHONPATH", *places.PROFILE_ENV)}
        environment.update(ROO_TEST_OUT=str(self.out), **env)
        done = subprocess.run([sys.executable, "-B", str(launcher), "a picture.png"], env=environment,
                              capture_output=True, timeout=120, cwd=self.root)
        self.assertEqual(done.returncode, 7, done.stderr.decode("utf-8", "replace")[-1500:])
        return json.loads(self.out.read_text(encoding="utf-8"))


# going back across the rename ------------------------------------------------------------------------------------


class GoingBackAcrossTheRename(Folders):
    def setUp(self):
        super().setUp()
        self.old_home = old_install(self.root)
        self.live = new_install(self.root)
        self.launcher = self.live.parents[1] / versions.LAUNCHER
        self.old_launcher = self.old_home / "app" / versions.LEGACY_LAUNCHERS[0]
        self.before = tree(self.old_home)

    def tearDown(self):
        if self.old_home.is_dir():
            self.assertEqual(tree(self.old_home), self.before, "the old folder changed")

    def test_the_release_launcher_starts_roodini_and_falls_back_to_the_old_runtime_with_its_own_packages(self):
        ran = self.run_launcher(self.launcher)
        self.assertEqual(ran["package"], "roodini_photocraft")
        self.assertEqual(ran["argv"], ["a picture.png"])
        aside = self.live.with_name("moved aside")
        self.live.rename(aside)                       # the new runtime is missing
        ran = self.run_launcher(self.launcher)
        self.assertEqual(ran["package"], "openfill_photocraft")
        self.assertTrue(Path(ran["file"]).is_relative_to(self.old_home / "app" / ".versions" / OLD))
        aside.rename(self.live)

    def test_the_layout_offers_the_version_before_the_rename(self):
        where = versions.layout(self.live)
        self.assertEqual((where.running, where.starts, where.previous), (NEW, NEW, OLD))
        self.assertEqual((where.backup, where.before_rename, where.name), (None, self.old_launcher, versions.LAUNCHER))
        self.assertFalse(where.gone_back)

    def test_going_back_starts_the_old_launcher_untouched_and_stay_undoes_it(self):
        raw = self.launcher.read_bytes()
        where = versions.layout(self.live)
        kept = versions.go_back(where)
        ran = self.run_launcher(self.launcher)
        self.assertEqual(ran["package"], "openfill_photocraft")     # 0.48's own package names
        self.assertTrue(Path(ran["file"]).is_relative_to(self.old_home / "app" / ".versions" / OLD))
        self.assertEqual(Path(ran["argv0"]), self.old_launcher)       # as if its own shortcut had started it
        self.assertEqual(ran["argv"], ["a picture.png"])
        now = versions.layout(self.live)
        self.assertEqual((now.starts, now.previous, now.gone_back), (OLD, OLD, True))
        self.assertEqual(versions.last_going_back(now), kept)
        note = json.loads((kept / "going-back.json").read_text(encoding="utf-8"))
        self.assertEqual((note["from"], note["to"], note["receipt_restored"]), (NEW, OLD, False))
        self.assertEqual(Path(note["before_rename"]), self.old_launcher)
        self.assertEqual(tree(self.old_home), self.before)
        versions.stay(now, kept)
        self.assertEqual(self.launcher.read_bytes(), raw)
        self.assertEqual(self.run_launcher(self.launcher)["package"], "roodini_photocraft")
        self.assertIsNone(versions.last_going_back(versions.layout(self.live)))
        self.assertEqual(sorted(p.name for p in self.launcher.parent.iterdir() if p.is_file()), [versions.LAUNCHER])

    def test_going_back_again_after_staying(self):
        first = versions.go_back(versions.layout(self.live))
        versions.stay(versions.layout(self.live), first)
        with patch.object(versions, "datetime") as clock:
            clock.now.return_value.strftime.return_value = "20991231-235959"
            second = versions.go_back(versions.layout(self.live))
        self.assertNotEqual(first, second)
        self.assertEqual(versions.last_going_back(versions.layout(self.live)), second)
        self.assertEqual(self.run_launcher(self.launcher)["package"], "openfill_photocraft")

    def test_after_going_back_a_removed_old_folder_starts_roodini_again(self):
        versions.go_back(versions.layout(self.live))
        self.old_home.rename(self.root / "removed")
        self.assertEqual(self.run_launcher(self.launcher)["package"], "roodini_photocraft")
        self.old_home = self.root / "removed"
        self.before = tree(self.old_home)

    def test_the_old_versions_own_going_back_is_followed(self):
        versions.go_back(versions.layout(self.live))
        # 0.48's Help card went back once more (to 0.47): it changes only its own launcher, which this one runs.
        self.old_launcher.write_text(OLD_LAUNCHER.format(version=OLDEST, previous=OLD), encoding="utf-8")
        self.before = tree(self.old_home)
        ran = self.run_launcher(self.launcher)
        self.assertTrue(Path(ran["file"]).is_relative_to(self.old_home / "app" / ".versions" / OLDEST))

    def test_a_custom_profile_stays_where_the_artist_put_it(self):
        custom = self.root / "my profile"
        custom.mkdir()
        versions.go_back(versions.layout(self.live))
        ran = self.run_launcher(self.launcher, OPENFILL_PHOTOCRAFT_PROFILE=str(custom))
        self.assertEqual((ran["package"], ran["profile"], ran["roodini_profile"]),
                         ("openfill_photocraft", str(custom), None))
        self.assertEqual(list(custom.iterdir()), [])

    def test_no_going_back_to_an_incomplete_or_unknown_old_version(self):
        (self.old_home / "app" / ".versions" / OLD / "openfill" / "__init__.py").unlink()
        self.assertIsNone(versions.layout(self.live).previous)   # 0.47 is there, but the old launcher starts 0.48
        with self.assertRaises(ValueError):
            versions.go_back(versions.layout(self.live))
        self.before = tree(self.old_home)
        self.old_launcher.write_text("import openfill_photocraft\n", encoding="utf-8")   # a launcher of another form
        self.before = tree(self.old_home)
        self.assertIsNone(versions.layout(self.live).previous)

    def test_a_newer_version_kept_beside_this_one_comes_first(self):
        runtime(self.live.parent / "0.48.5", versions.PACKAGES)
        where = versions.layout(self.live)
        self.assertEqual((where.previous, where.before_rename), ("0.48.5", None))

    def test_a_launcher_that_changed_since_is_left_by_stay(self):
        where = versions.layout(self.live)
        kept = versions.go_back(where)
        self.launcher.write_text(versions.launcher_text("0.50.0", f".versions/{NEW}"), encoding="utf-8")
        with self.assertRaises(ValueError):
            versions.stay(versions.layout(self.live), kept)
        self.assertIn("0.50.0", self.launcher.read_text(encoding="utf-8"))


class StagedInTheOldFolder(Folders):
    """Should a release stage 0.49 in the old folder itself, going back stays inside it with each version's names."""

    def test_going_back_inside_the_old_folder(self):
        home = old_install(self.root)
        app = home / "app"
        live = runtime(app / ".versions" / NEW, versions.PACKAGES)
        launcher = app / versions.LEGACY_LAUNCHERS[0]
        launcher.write_text(versions.launcher_text(NEW, f".versions/{OLD}"), encoding="utf-8")
        raw = launcher.read_bytes()
        self.assertEqual(self.run_launcher(launcher)["package"], "roodini_photocraft")
        where = versions.layout(live)
        self.assertEqual((where.name, where.previous, where.before_rename), (launcher.name, OLD, None))
        kept = versions.go_back(where)
        ran = self.run_launcher(launcher)
        self.assertEqual(ran["package"], "openfill_photocraft")
        self.assertTrue(Path(ran["file"]).is_relative_to(app / ".versions" / OLD))
        versions.stay(versions.layout(live), kept)
        self.assertEqual(launcher.read_bytes(), raw)

    def test_the_launcher_forms(self):
        text = versions.launcher_text(NEW, f".versions/{OLD}")
        compile(text, versions.LAUNCHER, "exec")
        self.assertIn(f"previous = app / '.versions/{OLD}'", text)
        self.assertEqual(versions._RUNTIME.search(text).group(1), NEW)
        elsewhere = versions.launcher_text(NEW, self.root / "old" / OLD)
        compile(elsewhere, versions.LAUNCHER, "exec")
        self.assertIn(f"previous = Path({str(self.root / 'old' / OLD)!r})", elsewhere)
        before = versions._BEFORE_RENAME.format(launcher=str(self.root / "x's" / "OpenFill for PhotoCraft.pyw"),
                                                version=OLD, running=NEW)
        compile(before, versions.LAUNCHER, "exec")
        self.assertEqual(versions._BEFORE.search(before).group(1), OLD)
        self.assertEqual(versions.version_key(NEW) > versions.version_key(OLD), True)


# Windows shortcuts -------------------------------------------------------------------------------------------------


def plain_old_install(root):
    """The folder OpenFill for PhotoCraft's own installer (0.48) left: its packages straight in app/ beside its
    starters, no .versions."""
    home = Path(root) / places.LEGACY_TITLES[0]
    app = runtime(home / "app", versions.LEGACY_PACKAGES)
    for boot in install.LEGACY_BOOTS:
        (app / boot).write_text("# OpenFill's starter\n", encoding="utf-8")
    return home


class PlainInstallBesideOpenFill(Folders):
    """The installer here keeps no earlier version: over a copy installed as OpenFill, Roodini goes into its own
    folder, the old one stays as it was, and Go back stays greyed (versions.layout is None)."""

    def test_the_new_copy_cannot_go_back_and_the_old_one_is_untouched(self):
        old_home = plain_old_install(self.root)
        before = tree(old_home)
        home = self.root / places.TITLE
        source = self.root / "release"
        runtime(source, versions.PACKAGES)
        (source / "roodini_photocraft" / "static").mkdir()
        (source / "models").mkdir()
        for name in ("catalog.json", "comfy_setup.json"):
            (source / "models" / name).write_text("{}", encoding="utf-8")
        python = self.root / "Python" / "python.exe"
        python.parent.mkdir()
        python.write_bytes(b"")
        with patch.object(install, "source_root", return_value=source), \
                patch.object(install, "windows_home", return_value=home), \
                patch.object(install, "windows_shortcuts", return_value={"shortcuts": [], "retired": []}), \
                patch.object(install, "taken_shortcuts", return_value=[]), \
                patch("roodini_photocraft.__main__.find_photocraft", return_value=["PhotoCraft"]), \
                patch.object(sys, "path", sys.path.copy()), contextlib.redirect_stdout(io.StringIO()):
            # The computer's own Start menu (it may hold a real Roodini's shortcuts) is not this test's business.
            self.assertEqual(install.install_windows(str(python)), 0)
        app = home / "app"
        self.assertTrue((app / "roodini_photocraft" / "__init__.py").is_file())
        self.assertTrue((app / install.BOOT).is_file())
        self.assertFalse((app / ".versions").exists())
        self.assertIsNone(versions.layout(app))
        self.assertEqual(tree(old_home), before)
        self.assertEqual(install.legacy_windows_homes()[0].name, "OpenFill for PhotoCraft")


class Shortcuts(Folders):
    """Shortcuts are JSON files here; make_shortcut and read_shortcut stand in for PowerShell."""

    def setUp(self):
        super().setUp()
        self.old_home = plain_old_install(self.root)
        self.old_app = self.old_home / "app"
        self.home = self.root / places.TITLE
        live = runtime(self.home / "app" / ".versions" / NEW, versions.PACKAGES)
        (live / install.ICON_DIR).mkdir(parents=True)
        (live / install.ICON_DIR / "joey.ico").write_bytes(b"joey")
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
        self.enterContext(patch.object(install, "windows_home", return_value=self.home))
        self.enterContext(patch.object(install, "windows_shortcut_paths", return_value=[
            self.start / f"{install.WINDOWS_NAME}.lnk", self.desktop / f"{install.WINDOWS_NAME}.lnk"]))
        self.enterContext(patch.object(install, "common_shortcut_folders", return_value=[self.common]))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        old_python = self.root / "ComfyUI" / "python_embeded" / "pythonw.exe"
        self.owned = {
            self.common / "PhotoCraft with OpenFill.lnk":
                self.info(old_python, self.old_app / "OpenFill for PhotoCraft.pyw", self.old_app),
            self.desktop / "PhotoCraft with OpenFill.lnk":
                self.info(old_python, self.old_app / "OpenFill for PhotoCraft.pyw", self.old_app),
            self.start / "Uninstall OpenFill for PhotoCraft.lnk":
                self.info(old_python, self.old_app / "Uninstall OpenFill for PhotoCraft.pyw", self.old_app),
        }
        self.theirs = {
            # The artist's own shortcuts: other targets, other folders, or more arguments.
            self.start / "PhotoCraft with OpenFill.lnk": {"target": r"C:\Program Files\PhotoCraft\photocraft.exe",
                                                          "arguments": "", "workdir": "", "icon": ""},
            self.desktop / "Uninstall OpenFill for PhotoCraft.lnk":
                self.info(old_python, self.root / "copy" / "Uninstall OpenFill for PhotoCraft.pyw", self.root / "copy"),
            self.start / "PhotoCraft.lnk": self.info(old_python, self.old_app / "OpenFill for PhotoCraft.pyw",
                                                     self.old_app),
        }
        for link, info in {**self.owned, **self.theirs}.items():
            link.write_text(json.dumps(info), encoding="utf-8")
        self.raw = {link: link.read_bytes() for link in {**self.owned, **self.theirs}}
        self.old_tree = tree(self.old_home)

    @staticmethod
    def info(python, starter, workdir, extra=""):
        return {"target": str(python), "arguments": f'"{starter}"{extra}', "workdir": str(workdir), "icon": "",
                "description": install.LEGACY_DESCRIPTIONS[0]}   # as OpenFill's installer wrote it

    @staticmethod
    def make(link, target, arguments, workdir, icon):
        link.parent.mkdir(parents=True, exist_ok=True)
        link.write_text(json.dumps({"target": target, "arguments": arguments, "workdir": str(workdir), "icon": icon}),
                        encoding="utf-8")

    @staticmethod
    def read(link):
        try:
            return json.loads(link.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def test_new_shortcuts_replace_only_the_ones_openfill_made(self):
        made = install.windows_shortcuts(self.home, str(self.python))
        app = self.home / "app"
        for link in install.windows_shortcut_paths():
            self.assertEqual(self.read(link), {"target": str(self.python.with_name("pythonw.exe")),
                                               "arguments": f'"{app / install.BOOT}"', "workdir": str(app),
                                               "icon": f"{app / 'joey.ico'},0"})
        self.assertEqual((app / "joey.ico").read_bytes(), b"joey")     # outlives the version folder it came from
        uninstall = self.read(install.windows_uninstall_shortcut())
        self.assertEqual(uninstall["arguments"], f'"{app / install.UNINSTALL_BOOT}"')
        compile((app / install.UNINSTALL_BOOT).read_text(encoding="utf-8"), install.UNINSTALL_BOOT, "exec")
        for link in self.owned:
            self.assertFalse(link.exists(), link)
        for link in self.theirs:
            self.assertEqual(link.read_bytes(), self.raw[link], link)
        actions = {Path(item["link"]): item for item in made["retired"]}
        self.assertEqual({link for link, item in actions.items() if item["action"] == "removed"}, set(self.owned))
        for link in self.owned:
            self.assertEqual(Path(actions[link]["backup"]).read_bytes(), self.raw[link])
            self.assertTrue(Path(actions[link]["backup"]).is_relative_to(self.home / "backups"))
        self.assertEqual(tree(self.old_home), self.old_tree)

    def test_an_old_shortcut_that_cannot_be_removed_starts_roodini_instead(self):
        locked = self.common / "PhotoCraft with OpenFill.lnk"
        real = Path.unlink

        def unlink(path, missing_ok=False):
            if path == locked:
                raise PermissionError("the Start menu for all users")
            return real(path, missing_ok=missing_ok)

        with patch.object(Path, "unlink", unlink):
            made = install.windows_shortcuts(self.home, str(self.python))
        app = self.home / "app"
        self.assertEqual(self.read(locked)["arguments"], f'"{app / install.BOOT}"')
        (item,) = [i for i in made["retired"] if Path(i["link"]) == locked]
        self.assertEqual(item["action"], "pointed at Roodini (could not be removed)")
        self.assertEqual(Path(item["backup"]).read_bytes(), self.raw[locked])

    def test_a_second_run_changes_nothing_more(self):
        install.windows_shortcuts(self.home, str(self.python))
        made = install.windows_shortcuts(self.home, str(self.python))
        self.assertEqual({i["action"] for i in made["retired"]}, {"left: not one OpenFill made"})
        for link in self.theirs:
            self.assertEqual(link.read_bytes(), self.raw[link])

    def test_ownership_needs_the_starter_its_folder_and_python(self):
        homes = [self.home, self.old_home]
        python = self.root / "ComfyUI" / "python_embeded" / "pythonw.exe"
        starter = self.old_app / "OpenFill for PhotoCraft.pyw"
        self.assertEqual(install.owned_shortcut(self.info(python, starter, self.old_app), homes), "start")
        self.assertIsNone(install.owned_shortcut(self.info(python, starter, self.root), homes))           # other folder
        self.assertIsNone(install.owned_shortcut(self.info(python, starter, self.old_app, " --x"), homes))  # more
        self.assertIsNone(install.owned_shortcut(self.info(self.root / "photocraft.exe", starter, self.old_app), homes))
        self.assertIsNone(install.owned_shortcut(self.info(python, self.old_app / "other.pyw", self.old_app), homes))
        self.assertIsNone(install.owned_shortcut(None, homes))

    def test_the_plain_installer_and_its_uninstaller(self):
        source = self.root / "release"
        assets = source / "roodini_photocraft" / "static"
        assets.mkdir(parents=True)
        (assets / "joey.ico").write_bytes(b"ico")
        (source / "roodini").mkdir()
        (source / "models").mkdir()
        for name in ("catalog.json", "comfy_setup.json"):
            (source / "models" / name).write_text("{}", encoding="utf-8")
        shutil.rmtree(self.home)     # the plain installer makes its own folder
        with patch.object(install, "source_root", return_value=source), \
                patch("roodini_photocraft.__main__.find_photocraft", return_value=["PhotoCraft"]), \
                patch.object(sys, "path", sys.path.copy()):
            self.assertEqual(install.install_windows(str(self.python)), 0)
        for link in self.owned:
            self.assertFalse(link.exists())
        self.assertEqual(self.read(install.windows_shortcut_paths()[0])["icon"],
                         f"{self.home / 'app' / install.ICON_DIR / 'joey.ico'},0")
        install.uninstall_windows()
        self.assertFalse((self.home / "app").exists())
        for link in [*install.windows_shortcut_paths(), install.windows_uninstall_shortcut()]:
            self.assertFalse(link.exists())
        for link in self.theirs:
            self.assertEqual(link.read_bytes(), self.raw[link])
        self.assertTrue((self.old_app / "OpenFill for PhotoCraft.pyw").is_file())   # the old copy stays

    def test_installing_writes_nothing_in_any_profile_before_the_companion_migrates_it(self):
        """The core copies openfill/ into roodini/ on first use only while roodini/config.json is missing
        (roodini.legacy): the installer must not seed the new profile, nor touch the old one."""
        user = self.root / "user"
        roaming = user / "AppData" / "Roaming"
        old_profile = roaming / places.LEGACY_TITLES[0]
        (old_profile / "openfill").mkdir(parents=True)
        (old_profile / "openfill" / "config.json").write_text('{"fibo_source": "studio"}', encoding="utf-8")
        (old_profile / "bar.json").write_text("{}", encoding="utf-8")
        before = tree(old_profile)
        source = self.root / "release"
        (source / "roodini_photocraft" / "static").mkdir(parents=True)
        (source / "roodini").mkdir()
        (source / "models").mkdir()
        for name in ("catalog.json", "comfy_setup.json"):
            (source / "models" / name).write_text("{}", encoding="utf-8")
        shutil.rmtree(self.home)
        with patch.object(Path, "home", return_value=user), \
                patch.dict(os.environ, {"APPDATA": str(roaming), "LOCALAPPDATA": str(user / "AppData" / "Local")}), \
                patch.object(install, "source_root", return_value=source), \
                patch("roodini_photocraft.__main__.find_photocraft", return_value=["PhotoCraft"]), \
                patch.object(sys, "path", sys.path.copy()):
            self.assertEqual(install.install_windows(str(self.python)), 0)
            install.windows_shortcuts(self.home, str(self.python))
            self.assertFalse(places.windows_profile().exists())
            self.assertEqual(places.windows_profile().parent, roaming)
        self.assertEqual(sorted(p.name for p in roaming.iterdir()), [places.LEGACY_TITLES[0]])
        self.assertEqual(tree(old_profile), before)

    def test_the_uninstall_starter_finds_the_newest_kept_version(self):
        app = self.root / "kept" / "app"
        for version in ("0.49.0", "0.50.0"):
            package = app / ".versions" / version / "roodini_photocraft"
            package.mkdir(parents=True)
            (package / "__init__.py").write_text("", encoding="utf-8")
            (package / "install.py").write_text(
                "import os\nfrom pathlib import Path\n\n\ndef uninstall_windows_dialog():\n"
                f"    Path(os.environ['ROO_TEST_OUT']).write_text({version!r})\n    return 7\n", encoding="utf-8")
        boot = install.write_uninstall_boot(app)
        environment = dict(os.environ, ROO_TEST_OUT=str(self.out))
        environment.pop("PYTHONPATH", None)
        done = subprocess.run([sys.executable, "-B", str(boot)], env=environment, capture_output=True, timeout=120)
        self.assertEqual(done.returncode, 7, done.stderr)
        self.assertEqual(self.out.read_text(), "0.50.0")


@unittest.skipUnless(sys.platform == "win32", "Windows shortcuts")
class RealShortcut(Folders):
    def test_a_shortcut_made_by_powershell_reads_back_as_ours(self):
        home = self.root / places.TITLE
        app = home / "app"
        app.mkdir(parents=True)
        link = self.root / "Start" / f"{install.WINDOWS_NAME}.lnk"
        install.make_shortcut(link, sys.executable, f'"{app / install.BOOT}"', app, f"{app / 'joey.ico'},0")
        info = install.read_shortcut(link)
        self.assertEqual(Path(info["target"]).name.lower(), Path(sys.executable).name.lower())
        self.assertEqual(install.owned_shortcut(info, [home]), "start")
        self.assertEqual(Path(info["workdir"]), app)
        self.assertEqual(info["arguments"], f'"{app / install.BOOT}"')


# Linux menu entries and commands ---------------------------------------------------------------------------------


class LinuxEntries(Folders):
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
        # What OpenFill for PhotoCraft's installer left (0.48 and earlier).
        old_app = self.data / "openfill-photocraft" / "app"
        runtime(old_app, versions.LEGACY_PACKAGES)
        (self.data / "openfill-photocraft" / "photocraft-1.0-linux-x86_64" / "bin").mkdir(parents=True)
        self.old_command = self.bin / "openfill-photocraft"
        self.old_uninstall = self.bin / "openfill-photocraft-uninstall"
        self.old_command.write_text(
            "#!/bin/sh\n"
            "# OpenFill for PhotoCraft (written by its installer; remove with: openfill-photocraft-uninstall)\n"
            f'export PYTHONPATH="{old_app}${{PYTHONPATH:+:$PYTHONPATH}}"\n'
            'exec "/usr/bin/python3" -m openfill_photocraft "$@"\n',
            encoding="utf-8")
        self.old_uninstall.write_text(
            "#!/bin/sh\n# Removes OpenFill for PhotoCraft (written by its installer)\n"
            f'export PYTHONPATH="{old_app}"\nexec "/usr/bin/python3" -m openfill_photocraft.install --uninstall "$@"\n',
            encoding="utf-8")
        self.mine = self.bin / "openfill-photocraft-notes"
        self.mine.write_text("#!/bin/sh\n# my own: runs openfill-photocraft with -m openfill_photocraft\n",
                             encoding="utf-8")
        old = "X-OpenFill-Launcher=true"
        self.original = "[Desktop Entry]\nName=PhotoCraft\nExec=photocraft %F\n"
        (self.apps / (install.DESKTOP_ID + ".openfill-backup")).write_text(self.original, encoding="utf-8")
        (self.apps / install.DESKTOP_ID).write_text(
            f'[Desktop Entry]\nName=PhotoCraft\nExec="{self.old_command}" %F\n{old}\n', encoding="utf-8")
        (self.apps / "openfill-photocraft.desktop").write_text(
            f'[Desktop Entry]\nName=PhotoCraft with OpenFill\nExec="{self.old_command}" %F\n{old}\n', encoding="utf-8")
        escaped = str(self.old_uninstall).replace("\\", "\\\\")
        (self.apps / "openfill-photocraft-uninstall.desktop").write_text(
            f'[Desktop Entry]\nName=Uninstall OpenFill for PhotoCraft\nExec="{escaped}" --uninstall-dialog\n{old}\n',
            encoding="utf-8")
        self.old_app_tree = tree(old_app)
        self.old_app = old_app

    def install(self, separate=False):
        app = install.share_dir() / "app"
        if not app.exists():
            runtime(app, versions.PACKAGES)
        command = install.write_command(app, "/usr/bin/python3")
        entry = install.install_entry(command, None, separate)
        install.install_uninstall_entry()
        return entry, install.retire_legacy_entries(), install.forward_legacy_commands()

    def test_installing_over_openfill_replaces_its_entries_and_forwards_its_commands(self):
        entry, removed, forwarded = self.install()
        text = entry.read_text(encoding="utf-8")
        self.assertIn(install.MARKER, text.splitlines())
        self.assertIn(f'Exec="{self.bin / install.COMMAND}" %F', text)
        self.assertEqual(sorted(p.name for p in removed),
                         ["openfill-photocraft-uninstall.desktop", "openfill-photocraft.desktop"])
        self.assertEqual(sorted(p.name for p in forwarded), ["openfill-photocraft", "openfill-photocraft-uninstall"])
        self.assertIn(f'exec "{self.bin / install.COMMAND}" "$@"', self.old_command.read_text(encoding="utf-8"))
        self.assertTrue(install._our_command(self.old_command))
        self.assertFalse(install._our_command(self.mine))
        self.assertFalse((self.apps / (install.DESKTOP_ID + install.BACKUP)).exists())   # OpenFill's backup is kept
        self.assertEqual((self.apps / (install.DESKTOP_ID + ".openfill-backup")).read_text(encoding="utf-8"),
                         self.original)
        self.assertTrue((self.apps / install.UNINSTALL_ID).is_file())
        self.assertEqual(tree(self.old_app), self.old_app_tree)
        # A second install finds nothing more of OpenFill's to replace.
        _, removed, forwarded = self.install()
        self.assertEqual(removed, [])
        self.assertEqual(sorted(p.name for p in forwarded), ["openfill-photocraft", "openfill-photocraft-uninstall"])

    def test_uninstalling_puts_back_the_artists_entry_and_leaves_their_files(self):
        self.install(separate=True)
        self.assertIn("Name=PhotoCraft with Roodini", (self.apps / install.SEPARATE_ID).read_text(encoding="utf-8"))
        install.uninstall()
        self.assertEqual((self.apps / install.DESKTOP_ID).read_text(encoding="utf-8"), self.original)
        for name in (install.SEPARATE_ID, install.UNINSTALL_ID, "openfill-photocraft.desktop"):
            self.assertFalse((self.apps / name).exists(), name)
        for path in (self.bin / install.COMMAND, self.bin / install.UNINSTALL_COMMAND, self.old_command,
                     self.old_uninstall):
            self.assertFalse(path.exists(), path)
        self.assertTrue(self.mine.is_file())
        self.assertEqual(tree(self.old_app), self.old_app_tree)
        self.assertTrue((self.data / "openfill-photocraft" / "photocraft-1.0-linux-x86_64").is_dir())

    def test_entries_without_openfills_marker_are_the_artists(self):
        own = "[Desktop Entry]\nName=Mine\nExec=openfill-photocraft %F\n"
        for name in ("openfill-photocraft.desktop", "openfill-photocraft-uninstall.desktop"):
            (self.apps / name).write_text(own, encoding="utf-8")
        self.assertEqual(install.retire_legacy_entries(), [])
        install.uninstall()
        for name in ("openfill-photocraft.desktop", "openfill-photocraft-uninstall.desktop"):
            self.assertEqual((self.apps / name).read_text(encoding="utf-8"), own)

    def test_an_artists_entry_is_never_lost_when_a_backup_is_already_kept(self):
        mine = "[Desktop Entry]\nName=PhotoCraft (mine, newer)\nExec=photocraft %F\n"
        (self.apps / install.DESKTOP_ID).write_text(mine, encoding="utf-8")
        self.install()
        kept = [p for p in self.apps.iterdir() if p.name.startswith(install.DESKTOP_ID + install.BACKUP + "-")]
        self.assertEqual([p.read_text(encoding="utf-8") for p in kept], [mine])


# macOS apps --------------------------------------------------------------------------------------------------------


class MacApps(Folders):
    def setUp(self):
        super().setUp()
        source = self.root / "release"
        assets = source / "roodini_photocraft" / "static"
        assets.mkdir(parents=True)
        (assets / "joey.icns").write_bytes(b"icns")
        (source / "roodini").mkdir()
        (source / "models").mkdir()
        for name in ("catalog.json", "comfy_setup.json"):
            (source / "models" / name).write_text("{}", encoding="utf-8")
        self.apps = self.root / "Applications"
        self.enterContext(patch.object(install, "source_root", return_value=source))
        self.enterContext(patch("roodini_photocraft.__main__.find_photocraft", return_value=["PhotoCraft"]))
        self.enterContext(patch.object(install, "mac_home", return_value=self.root / "support"))
        self.enterContext(patch.object(install, "mac_app", return_value=self.apps / f"{install.MAC_NAME}.app"))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def bundle(self, name, bundle_id, executable=b"#!/bin/sh\n"):
        contents = self.apps / name / "Contents"
        (contents / "MacOS").mkdir(parents=True)
        (contents / "MacOS" / "openfill-photocraft").write_bytes(executable)
        (contents / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": bundle_id,
                                                              "CFBundleExecutable": "openfill-photocraft"}))
        return self.apps / name

    def test_openfills_script_apps_are_replaced(self):
        old = self.bundle("PhotoCraft with OpenFill.app", "com.openfill.photocraft")
        old_remove = self.bundle("Uninstall OpenFill for PhotoCraft.app", "com.openfill.photocraft.uninstall")
        self.assertEqual(install.install_mac(sys.executable), 0)
        self.assertFalse(old.exists() or old_remove.exists())
        info = plistlib.loads((install.mac_app() / "Contents/Info.plist").read_bytes())
        self.assertEqual((info["CFBundleIdentifier"], info["CFBundleName"]),
                         ("com.roodini.photocraft", install.MAC_NAME))
        remove = plistlib.loads((install.mac_uninstall_app() / "Contents/Info.plist").read_bytes())
        self.assertEqual(remove["CFBundleIdentifier"], "com.roodini.photocraft.uninstall")
        install.uninstall_mac()
        self.assertFalse(install.mac_app().exists() or install.mac_uninstall_app().exists())

    def test_a_signed_openfill_app_and_someone_elses_app_stay(self):
        signed = self.bundle("PhotoCraft with OpenFill.app", "com.openfill.photocraft", bytes.fromhex("cffaedfe"))
        other = self.bundle("Uninstall OpenFill for PhotoCraft.app", "org.example.other")
        before = tree(signed), tree(other)
        self.assertEqual(install.install_mac(sys.executable), 0)
        self.assertEqual((tree(signed), tree(other)), before)
        install.uninstall_mac()
        self.assertTrue(other.exists())


# the install scripts and the program copy ----------------------------------------------------------------------------


class Scripts(Folders):
    CMD = SRC / "Install Roodini for PhotoCraft.cmd"

    def test_the_scripts_are_renamed_and_prefer_roodini_python(self):
        self.assertFalse((SRC / "Install OpenFill for PhotoCraft.cmd").exists())
        self.assertFalse((SRC / "openfill-photocraft.sh").exists())
        self.assertIn(b"\r\n", self.CMD.read_bytes())
        for name in ("install.sh", "roodini-photocraft.sh"):
            text = (SRC / name).read_text(encoding="utf-8")
            self.assertNotIn("\r", text)
            self.assertIn("WANT=${ROODINI_PYTHON:-$OPENFILL_PYTHON}", text)
            self.assertIn("roodini_photocraft", text)
            self.assertNotIn("openfill_photocraft", text)

    @unittest.skipUnless(sys.platform == "win32", "the Windows installer script")
    def test_the_windows_script_uses_roodini_python_then_openfill_python(self):
        def run(**env):
            environment = {k: v for k, v in os.environ.items() if k not in ("ROODINI_PYTHON", "OPENFILL_PYTHON")}
            environment.update(env)
            done = subprocess.run(f'cmd /d /s /c "call "{self.CMD}" --help"', env=environment, stdin=subprocess.DEVNULL,
                                  capture_output=True, timeout=300)
            return done.returncode, done.stdout.decode("utf-8", "replace") + done.stderr.decode("utf-8", "replace")

        code, out = run(ROODINI_PYTHON=sys.executable, OPENFILL_PYTHON=str(self.root / "gone.exe"))
        self.assertEqual(code, 0, out)
        self.assertIn(f"Using Python: {sys.executable}", out)
        self.assertIn("usage: install", out)
        code, out = run(OPENFILL_PYTHON=sys.executable)
        self.assertEqual(code, 0, out)
        self.assertIn(f"Using Python: {sys.executable}", out)
        code, out = run(ROODINI_PYTHON=str(self.root / "gone.exe"), OPENFILL_PYTHON=sys.executable)
        self.assertEqual(code, 1, out)
        self.assertIn("ROODINI_PYTHON must point to Python 3.10 or newer with Pillow.", out)

    def test_the_plain_installer_never_replaces_a_folder_of_kept_versions(self):
        app = self.root / "app"
        runtime(app / ".versions" / OLD, versions.LEGACY_PACKAGES)
        before = tree(app)
        with self.assertRaises(RuntimeError):
            install.copy_app(app)
        self.assertEqual(tree(app), before)

    def test_the_folders_beside_each_other(self):
        home = self.root / places.TITLE
        self.assertEqual(places.legacy_windows_homes(home), [self.root / "OpenFill for PhotoCraft"])
        self.assertEqual(install.legacy_share_dirs()[0].name, "openfill-photocraft")
        self.assertEqual(install.share_dir().name, "roodini-photocraft")
        with patch.dict(os.environ, {"ROODINI_PHOTOCRAFT_PROFILE": "", "OPENFILL_PHOTOCRAFT_PROFILE": "old"}):
            self.assertEqual(places.env(*places.PROFILE_ENV), "old")
        with patch.dict(os.environ, {"ROODINI_PHOTOCRAFT_PROFILE": "new", "OPENFILL_PHOTOCRAFT_PROFILE": "old"}):
            self.assertEqual(places.env(*places.PROFILE_ENV), "new")


if __name__ == "__main__":
    unittest.main()
