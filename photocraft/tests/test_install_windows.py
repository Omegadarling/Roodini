# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Installing, updating and removing Roodini on Windows (install, own_engine, shell_links): icons on the desktop the person
sees, the worker that loads the AI goes home before its files are replaced, a copy that is cut off, and an uninstaller that
asks about the AI engine, takes everything along that Roodini brought, and leaves what is the person's.

The shortcuts are real ones; everything lies in a temporary folder whose name PowerShell cannot write a shortcut to."""

import contextlib
import ctypes
import dataclasses
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "src" if (ROOT / "src").is_dir() else ROOT
CORE = APP if (APP / "roodini").is_dir() else ROOT.parent / "gimp-roodini"
sys.path[:0] = [str(APP), str(CORE)]

from roodini_photocraft import __version__, install, own_engine, shell_links  # noqa: E402
from roodini_photocraft import photocraft_files as pf  # noqa: E402

from roodini import catalog, uninstall_plan  # noqa: E402
from roodini.config import ENGINE_FOLDER, ENGINE_STATE_FILE  # noqa: E402
from roodini.setup_state import QUIT, WISH_FILE, Host, Wish  # noqa: E402
from roodini.shared_files import hold  # noqa: E402

WINDOWS = sys.platform == "win32"
MODELS = next(folder for folder in (APP / "models", CORE.parent / "models") if folder.is_dir())


class Case(unittest.TestCase):
    """A made-up user of Windows."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="roodini Łucja ", ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.user = self.root / "Łucja"
        self.local, self.roaming = self.user / "AppData" / "Local", self.user / "AppData" / "Roaming"
        self.home, self.profile = self.local / "Roodini for PhotoCraft", self.roaming / "Roodini for PhotoCraft"
        self.app = self.home / "app"
        for folder in (self.local, self.roaming, self.user / "Desktop"):
            folder.mkdir(parents=True)
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.enter = stack.enter_context
        self.enter(patch.dict(os.environ, {
            "USERPROFILE": str(self.user), "HOME": str(self.user), "LOCALAPPDATA": str(self.local), "APPDATA": str(self.roaming),
            "PROGRAMDATA": str(self.root / "all"), "PUBLIC": str(self.root / "public")}))
        for name in ("ROODINI_INSTALL_DIR", "OPENFILL_INSTALL_DIR", "XDG_DATA_HOME", "XDG_CONFIG_HOME"):
            os.environ.pop(name, None)
        self.said = io.StringIO()
        self.enter(contextlib.redirect_stdout(self.said))
        here = Path.cwd()
        self.addCleanup(os.chdir, here)

    def moved(self, desktop):
        """Windows shows another folder as the desktop."""
        folders = {shell_links.PROFILE: self.user, shell_links.DESKTOP: desktop}
        self.enter(patch.object(shell_links, "known_folder", folders.get))

    def installed(self, version=__version__):
        """A light copy: what tells its version, its starters and a file of the core."""
        for name, text in (("roodini_photocraft/__init__.py", f'__version__ = "{version}"\n'), (install.BOOT, ""),
                           (install.UNINSTALL_BOOT, ""), ("roodini/supervisor.py", "")):
            path = self.app / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        shutil.copytree(MODELS, self.app / "models", dirs_exist_ok=True)


@unittest.skipUnless(WINDOWS, "Windows' shortcuts")
class LaysDown(Case):
    def links(self):
        return [*install.windows_shortcut_paths(), install.windows_uninstall_shortcut()]

    def test_everything_is_in_its_place(self):
        made = install.lay_down(sys.executable)
        self.assertEqual(install.installed_version(self.app), __version__)
        self.assertTrue(install.complete(self.app))
        for name in (install.BOOT, install.UNINSTALL_BOOT, install.SETUP_BOOT, "pins.json", "models/catalog.json",
                     "roodini/supervisor.py", "roodini_photocraft/first_window.py"):
            self.assertTrue((self.app / name).is_file(), name)
        self.assertFalse(list(self.app.rglob("__pycache__")))
        self.assertEqual(made["shortcuts"], [str(link) for link in self.links()[:2]])
        for link, boot in zip(self.links(), (install.BOOT, install.BOOT, install.UNINSTALL_BOOT), strict=True):
            info = install.read_shortcut(link)
            self.assertEqual(info["arguments"], f'"{self.app / boot}"')
            self.assertEqual(Path(info["workdir"]), self.app)
            self.assertEqual(Path(info["target"]), Path(sys.executable).with_name("pythonw.exe"))
            self.assertEqual(info["icon"], f"{self.app / 'roodini_photocraft' / 'static' / 'joey.ico'},0")
            self.assertEqual(info["description"], install.DESCRIPTION)
        install.lay_down(sys.executable)  # again, over it
        self.assertTrue(install.complete(self.app))

    def test_a_computer_that_goes_off_before_the_icons_are_made(self):
        """All files are there, but it does not count as installed: else the icons and the uninstaller would never come."""
        with patch.object(install, "make_shortcut", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            install.lay_down(sys.executable)
        self.assertEqual(install.installed_version(self.app), __version__)
        self.assertFalse(install.complete(self.app))
        install.lay_down(sys.executable)
        self.assertTrue(install.complete(self.app))
        self.assertTrue(all(link.is_file() for link in self.links()))
        with patch.object(install, "make_shortcut", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            install.lay_down(sys.executable)
        self.assertFalse(install.complete(self.app))  # an update as well
        self.links()[1].unlink()  # an icon that the person has thrown away is no damage
        (self.app / install.LAID_DOWN).write_text(install.LAID_DOWN_TEXT, encoding="utf-8")
        self.assertTrue(install.complete(self.app))

    def test_the_desktop_the_person_sees(self):
        """OneDrive and companies move it. The icon that 0.52 put into the other folder goes."""
        old = self.user / "Desktop" / f"{install.WINDOWS_NAME}.lnk"
        install.lay_down(sys.executable)
        self.assertTrue(old.is_file())
        cloud = self.user / "OneDrive" / "Pulpit"
        cloud.mkdir(parents=True)
        self.moved(cloud)
        install.lay_down(sys.executable)
        self.assertTrue((cloud / old.name).is_file())
        self.assertFalse(old.exists())
        install.uninstall_windows()
        self.assertEqual(list(cloud.iterdir()), [])

    def test_an_icon_of_somebody_else_in_the_old_place_stays(self):
        old = self.user / "Desktop" / f"{install.WINDOWS_NAME}.lnk"
        shell_links.write(old, sys.executable, '"C:\\my own.pyw"', self.user, "", "mine")
        raw = old.read_bytes()
        cloud = self.user / "OneDrive" / "Desktop"
        cloud.mkdir(parents=True)
        self.moved(cloud)
        install.lay_down(sys.executable)
        install.uninstall_windows()
        self.assertEqual(old.read_bytes(), raw)

    def test_a_desktop_that_two_computers_share(self):
        """OneDrive brings the icon of the Roodini on the person's other computer. It starts nothing here, and it is no
        reason not to install; the console installer says so, as before."""
        icon = install.windows_shortcut_paths()[1]
        shell_links.write(icon, "C:\\Users\\Łucja\\x\\pythonw.exe", f'"C:\\Users\\other\\{install.BOOT}"', self.user, "",
                          install.DESCRIPTION)
        raw = icon.read_bytes()
        with self.assertRaises(install.ShortcutsTaken):
            install.lay_down(sys.executable)
        self.assertFalse(self.app.exists())
        made = install.lay_down(sys.executable, shared_desktop=True)
        self.assertEqual((made["shortcuts"], icon.read_bytes()), ([str(install.windows_shortcut_paths()[0])], raw))
        install.uninstall_windows()
        self.assertEqual(icon.read_bytes(), raw)

    def test_an_icon_that_was_never_finished(self):
        """The program was ended, or the power went, just when it was written. It is no icon of somebody else."""
        links = [*install.windows_shortcut_paths(), install.windows_uninstall_shortcut()]
        for shared in (True, False):
            for rest in (b"", bytes(3000)):
                with self.subTest(shared=shared, rest=len(rest)):
                    for link in links:
                        link.parent.mkdir(parents=True, exist_ok=True)
                        link.write_bytes(rest)
                    install.lay_down(sys.executable, shared_desktop=shared)
                    self.assertEqual([install.shortcut_kind(link, [self.home]) for link in links], ["start", "start", "uninstall"])
        links[0].write_bytes(b"of somebody else, whatever it is")
        with self.assertRaises(install.ShortcutsTaken):
            install.lay_down(sys.executable, shared_desktop=True)
        self.assertEqual(links[0].read_bytes(), b"of somebody else, whatever it is")

    def test_the_icons_are_on_the_disk_before_the_note_that_they_are(self):
        events, sync, write = [], os.fsync, Path.write_text

        def noted(path, text, *args, **more):
            if path.name == install.LAID_DOWN:
                events.append("note")
            return write(path, text, *args, **more)

        with patch.object(install.os, "fsync", lambda number: (events.append("icon"), sync(number))), \
                patch.object(Path, "write_text", noted):
            install.lay_down(sys.executable)
        self.assertEqual(events[-4:], ["icon", "icon", "icon", "note"])

    def test_a_desktop_that_nobody_may_write_to(self):
        """Windows' protection against ransomware, or a company's rule. The Start menu has the icon too."""
        icon, real = install.windows_shortcut_paths()[1], shell_links.write

        def write(link, *rest):
            if Path(link) == icon:
                raise PermissionError(13, "Access is denied")
            real(link, *rest)

        denied = subprocess.CalledProcessError(1, "powershell")
        with patch.object(shell_links, "write", write), patch.object(install.subprocess, "run", side_effect=denied):
            with self.assertRaises(subprocess.CalledProcessError):  # the console installer says so, as before
                install.lay_down(sys.executable)
            made = install.lay_down(sys.executable, shared_desktop=True)
        self.assertEqual(made["shortcuts"], [str(install.windows_shortcut_paths()[0])])
        self.assertTrue(install.complete(self.app))
        self.assertTrue(install.windows_uninstall_shortcut().is_file())
        with patch.object(shell_links, "write", side_effect=PermissionError(13, "Access is denied")), \
                patch.object(install.subprocess, "run", side_effect=denied), self.assertRaises(subprocess.CalledProcessError):
            install.lay_down(sys.executable, shared_desktop=True)  # without any icon nobody could open it

    def test_a_desktop_that_belongs_to_another_user_is_never_used(self):
        """A test, or a program that runs with another home folder."""
        self.assertEqual(install.desktop_folder(), self.user / "Desktop")
        self.moved(None)
        self.assertEqual(install.desktop_folder(), self.user / "Desktop")

    def test_a_shortcut_without_the_shell(self):
        """The same by PowerShell, where the names allow it."""
        with patch.object(shell_links, "write", side_effect=OSError("no")), \
                patch.object(install.subprocess, "run") as run:
            install.make_shortcut(self.root / "x.lnk", "python.exe", '"a"', self.root, "i.ico,0")
        self.assertIn("CreateShortcut", run.call_args[0][0][-1])
        self.assertTrue(run.call_args[1]["creationflags"] & 0x08000000)  # no black window
        with self.assertRaises(OSError):
            shell_links.read(self.root / "none.lnk")
        (self.root / "broken.lnk").write_bytes(b"not a shortcut")
        with self.assertRaises(OSError):
            shell_links.read(self.root / "broken.lnk")


class Copies(Case):
    """copy_app: what is installed is replaced whole, or stays. Every system has it, each in folders of its own."""

    def setUp(self):
        super().setUp()
        if sys.platform == "darwin":
            self.home = self.profile = self.user / "Library" / "Application Support" / "Roodini for PhotoCraft"
        elif not WINDOWS:
            self.home, self.profile = (self.user / name / "roodini-photocraft" for name in (".local/share", ".config"))
        self.app = self.home / "app"

    def test_the_worker_goes_home_first(self):
        self.installed("0.51.0")
        (self.profile / "roodini" / "tasks").mkdir(parents=True)
        seen = []

        def home(_manager, wait=40.0):
            seen.append((install.installed_version(self.app), wait >= 30))
            (self.profile / "roodini" / "tasks" / QUIT).write_text("")
            return True

        with patch("roodini.server.ServerManager.send_worker_home", home):
            install.copy_app(self.app)
        self.assertEqual(seen, [("0.51.0", True)])
        self.assertEqual(install.installed_version(self.app), __version__)
        self.assertEqual(list((self.profile / "roodini" / "tasks").iterdir()), [])  # the next one may come

    def test_the_worker_of_another_copy_is_left_alone(self):
        (self.profile / "roodini" / "tasks").mkdir(parents=True)
        with patch("roodini.server.ServerManager.send_worker_home") as home:
            install.copy_app(self.root / "elsewhere" / "app")
        home.assert_not_called()

    def test_a_full_drive_leaves_what_is_installed(self):
        self.installed("0.51.0")
        real = shutil.copytree

        def copytree(source, target, *rest, **more):
            if Path(target).name == "roodini":
                raise OSError(28, "No space left on device")
            return real(source, target, *rest, **more)

        with patch.object(install.shutil, "copytree", copytree), self.assertRaises(OSError):
            install.copy_app(self.app)
        self.assertEqual(install.installed_version(self.app), "0.51.0")
        self.assertEqual([path.name for path in self.home.iterdir()], ["app"])

    def test_a_folder_in_use_gets_the_new_files_one_by_one(self):
        """The version is written last, so a copy that is cut off is known and made again."""
        self.installed("0.51.0")
        real_rename, real_copytree = Path.rename, shutil.copytree

        def rename(path, target):
            if path == self.app:
                raise PermissionError(13, "in use")
            return real_rename(path, target)

        def cut(source, target, *rest, **more):
            if Path(target) == self.app:
                shutil.copy2(Path(source) / "roodini_photocraft" / "install.py", self.app / "roodini_photocraft" / "install.py")
                raise OSError(5, "cut off")
            return real_copytree(source, target, *rest, **more)

        with patch.object(Path, "rename", rename):
            with patch.object(install.shutil, "copytree", cut), self.assertRaises(OSError):
                install.copy_app(self.app)
            self.assertEqual(install.installed_version(self.app), "0.51.0")
            self.assertFalse(install.complete(self.app))
            install.copy_app(self.app)
        self.assertEqual(install.installed_version(self.app), __version__)
        self.assertEqual([path.name for path in self.home.iterdir()], ["app"])

    def test_when_the_new_files_cannot_be_copied_over_the_old_version_comes_back(self):
        """Something holds the new folder, and then the drive fills up: half a copy would start no more."""
        self.installed("0.51.0")
        real_rename, real_copytree = Path.rename, shutil.copytree

        def rename(path, target):
            if path.name == "app.new":
                raise PermissionError(13, "a virus scanner looks at it")
            return real_rename(path, target)

        def cut(source, target, *rest, **more):
            if Path(target) == self.app:
                (self.app / "roodini").mkdir(parents=True)
                raise OSError(28, "No space left on device")
            return real_copytree(source, target, *rest, **more)

        with patch.object(Path, "rename", rename), patch.object(install.shutil, "copytree", cut), self.assertRaises(OSError):
            install.copy_app(self.app)
        self.assertEqual(install.installed_version(self.app), "0.51.0")
        self.assertTrue((self.app / "roodini" / "supervisor.py").is_file())
        with patch.object(Path, "rename", rename):  # with room it is copied over
            install.copy_app(self.app)
        self.assertEqual(install.installed_version(self.app), __version__)

    def test_a_copy_that_is_not_whole(self):
        install.copy_app(self.app)
        self.assertFalse(install.complete(self.app))  # without its starters
        (self.app / install.BOOT).write_text(install.BOOT_TEXT, encoding="utf-8")
        install.write_uninstall_boot(self.app)
        self.assertFalse(install.complete(self.app))  # without its icons
        (self.app / install.LAID_DOWN).write_text(install.LAID_DOWN_TEXT, encoding="utf-8")
        self.assertTrue(install.complete(self.app))
        (self.app / "roodini" / "__pycache__").mkdir()  # what Python makes there is no file of ours
        self.assertTrue(install.complete(self.app))
        for name in ("roodini_photocraft/bar.py", "roodini/supervisor.py", "models/catalog.json", install.SETUP_BOOT, install.BOOT):
            file = self.app / name
            text = file.read_bytes()
            file.write_bytes(text[:100])
            self.assertFalse(install.complete(self.app), name)
            file.write_bytes(bytes(len(text)))  # after a power cut it may have its name and its size, and only zeros
            self.assertFalse(install.complete(self.app), name)
            file.unlink()
            self.assertFalse(install.complete(self.app), name)
            file.write_bytes(text)
        self.assertTrue(install.complete(self.app))

    def test_started_from_itself_there_is_nothing_to_copy(self):
        install.copy_app(self.app)
        with patch.object(install, "source_root", return_value=self.app), patch.object(install.shutil, "copytree") as copy:
            install.copy_app(self.app)
        copy.assert_not_called()


# The core's way to take an engine off (roodini.engine_removal); a small stand-in where the core has none yet.


@dataclasses.dataclass(frozen=True)
class Removed:
    freed: int = 0
    kept: str = ""


class Busy(OSError):
    pass


def take_off(install_dir, parts, say=None, wait=30.0):
    engine, kept = Path(install_dir) / ENGINE_FOLDER, Path(install_dir) / "kept"
    models = engine / "ComfyUI" / "models"
    for path in [p for p in models.rglob("*") if p.is_file()]:
        if path.relative_to(models).as_posix() not in parts:
            target = kept / "models" / path.relative_to(models)
            target.parent.mkdir(parents=True, exist_ok=True)
            path.rename(target)
    shutil.rmtree(engine)
    (Path(install_dir) / ENGINE_STATE_FILE).unlink(missing_ok=True)
    return Removed(1, str(kept) if kept.is_dir() else "")


def removal():
    if importlib.util.find_spec("roodini.engine_removal"):
        import roodini.engine_removal as real

        return real
    from roodini import legacy
    from roodini.setup_plan import PART_OF

    module = types.ModuleType("roodini.engine_removal")
    module.Removed, module.Busy, module.take_off = Removed, Busy, take_off
    module.part_files = lambda entries, _comfy_dir=None: {f.dest for e in entries if e.id in PART_OF for f in e.files}
    module.ours = lambda folder: Path(folder).name == ENGINE_FOLDER and any(
        os.path.normcase(folder.parent) == os.path.normcase(place) for place in legacy.managed_engine_dirs())
    return module


SIZE = 2 * 1024 * 1024  # of every made-up file of an engine, and the listed size of a part


@unittest.skipUnless(WINDOWS, "the uninstaller of Windows")
class Uninstalls(Case):
    def setUp(self):
        super().setUp()
        self.engine = self.local / "Roodini" / "ComfyUI"
        module = removal()
        self.enter(patch.dict(sys.modules, {"roodini.engine_removal": module}))
        import roodini

        self.enter(patch.object(roodini, "engine_removal", module, create=True))
        made_up = {"size": SIZE, "sha256": hashlib.sha256(bytes(SIZE)).hexdigest()}
        real, listed = catalog.load_merged, lambda e: dataclasses.replace(e, files=tuple(dataclasses.replace(f, **made_up) for f in e.files))
        self.enter(patch.object(catalog, "load_merged", lambda *a, **k: [listed(e) for e in real(*a, **k)]))
        self.asked, self.answers = [], []
        self.enter(patch.object(ctypes, "windll", types.SimpleNamespace(user32=types.SimpleNamespace(MessageBoxW=self.message))))

    def message(self, _window, text, title, flags):
        self.asked.append((title, text, flags))
        return self.answers.pop(0) if flags & 0xF == 4 else 1  # Yes or No: 6 or 7

    def make_engine(self, *models):
        comfy = self.engine / ENGINE_FOLDER / "ComfyUI"
        ours = sorted(sys.modules["roodini.engine_removal"].part_files(catalog.load_merged(plugin_dir=MODELS.parent)))
        for path in (comfy / "main.py", self.engine / ENGINE_FOLDER / "python_embeded" / "python.exe",
                     comfy / "models" / ours[0], *(comfy / "models" / name for name in models)):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(bytes(SIZE))
        base = self.profile / "roodini"
        base.mkdir(parents=True, exist_ok=True)
        wish = Wish()
        wish.made = wish.finished = time.time()
        wish.engine_dir = str(self.engine)
        wish.save(base)

    def full_install(self):
        install.lay_down(sys.executable)
        for name in ("runtime", "runtime.old", "setup", "downloads"):
            (self.home / name).mkdir()
            (self.home / name / "file").write_text("x")
        (self.home / "starter.lock").write_text("")
        self.profile.mkdir(parents=True, exist_ok=True)
        (self.profile / "bar.json").write_text("{}")

    def test_everything_roodini_brought_goes_and_the_settings_stay(self):
        """The shortcut starts it in the program's own folder, and Windows removes no folder that somebody works in."""
        self.full_install()
        links = [*install.windows_shortcut_paths(), install.windows_uninstall_shortcut()]
        links[1].write_bytes(b"")  # one that was never finished goes too
        os.chdir(self.app)
        self.answers = [6]
        self.assertEqual(install.uninstall_windows_dialog(), 0)
        self.assertEqual([title for title, _text, _flags in self.asked], ["Remove Roodini?", "Roodini removed"])
        self.assertIn("PhotoCraft, your settings and your photos are still there.", self.asked[-1][1])
        self.assertFalse(self.home.exists())
        self.assertFalse([link for link in links if link.exists()])
        self.assertTrue((self.profile / "bar.json").exists())

    def test_roodini_in_gimp_uses_the_engine_too(self):
        """Its settings lie in GIMP's folder, one for each GIMP. The question says what a Yes would do to it."""
        self.full_install()
        self.make_engine()
        for version, comfy in (("2.99", self.local / "her own ComfyUI"), ("3.2", self.engine / ENGINE_FOLDER)):
            with self.subTest(version):
                config = self.roaming / "GIMP" / version / "roodini" / "config.json"
                config.parent.mkdir(parents=True)
                config.write_text(json.dumps({"comfy_dir": str(comfy)}), encoding="utf-8")
                self.assertEqual("GIMP" in own_engine.question(self.engine, self.app), version == "3.2")
        self.answers = [6, 7]
        self.assertEqual(install.uninstall_windows_dialog(), 0)
        self.assertIn("Roodini in GIMP uses them too, and could no longer work.", self.asked[1][1])
        self.assertTrue((self.engine / ENGINE_FOLDER / "ComfyUI" / "main.py").is_file())
        self.assertEqual(json.loads(config.read_text(encoding="utf-8")), {"comfy_dir": str(self.engine / ENGINE_FOLDER)})

    def test_it_asks_once_about_the_ai_engine(self):
        self.full_install()
        self.make_engine("checkpoints/my own.safetensors")
        self.answers = [6, 7]  # yes, and no
        self.assertEqual(install.uninstall_windows_dialog(), 0)
        title, text, flags = self.asked[1]
        self.assertEqual((title, text), ("Remove Roodini?", "Delete the AI engine and its parts too? That frees 6 MB. "
                                         "It can take a few minutes, and a message says when it is done."))
        self.assertEqual(flags & 0xF00, 0x100)  # Enter presses No
        self.assertTrue((self.engine / ENGINE_FOLDER / "ComfyUI" / "main.py").exists())
        self.assertIn(f"The AI engine and its parts are still in {self.engine}.", self.asked[-1][1])
        self.assertTrue(Wish.load(self.profile / "roodini").made)

    def test_the_engine_goes_and_the_persons_files_stay(self):
        self.full_install()
        noted = ("unet/RORem-unet.safetensors", "vae_approx/taesdxl_decoder.pth")
        self.make_engine("checkpoints/my own.safetensors", "clip/clip_l.safetensors", "clip/RORem-clip-g.safetensors", *noted)
        trained = self.engine / ENGINE_FOLDER / "ComfyUI/models/clip/RORem-clip-g.safetensors"
        trained.write_bytes(bytes(SIZE - 1) + b"x")  # of the listed size, but not the listed one: somebody has worked on it
        for name in noted:  # Roodini has noted what it has loaded, and nothing of the clip_l beside it: that one was there before
            uninstall_plan.note(self.profile / "roodini", self.engine / ENGINE_FOLDER / "ComfyUI/models" / name)
        self.answers, real, begun = [6, 6], own_engine._parts, []

        def reads(engine, app, certain=False):
            begun.append(sys.modules["roodini.engine_removal"].begun(engine) > 0)
            return real(engine, app, certain)

        with patch.object(own_engine, "_parts", reads):
            self.assertEqual(install.uninstall_windows_dialog(), 0)
        self.assertTrue(begun[-1], "GIMP's Roodini starts the engine no more while its files are read")
        self.assertFalse((self.engine / ENGINE_FOLDER).exists())
        kept = sorted(path.name for path in self.engine.rglob("*") if path.is_file())
        self.assertEqual(kept, ["RORem-clip-g.safetensors", "clip_l.safetensors", "my own.safetensors"])
        self.assertIn(f"What may be yours in the AI engine's folder is now in {self.engine / 'kept'}.", self.asked[-1][1])
        self.assertFalse((self.profile / "roodini" / WISH_FILE).exists())  # installed again, it asks again
        self.assertFalse(self.app.exists())

    def test_without_the_list_of_parts_every_model_stays(self):
        self.full_install()
        self.make_engine("checkpoints/my own.safetensors")
        shutil.rmtree(self.app / "models")
        self.answers = [6, 6]
        self.assertEqual(install.uninstall_windows_dialog(), 0)
        self.assertEqual(len([path for path in self.engine.rglob("*") if path.is_file()]), 2)

    def test_whatever_goes_wrong_is_said(self):
        self.installed()
        self.answers = [6]
        with patch.object(own_engine, "folder", side_effect=KeyError("something nobody thought of")):
            self.assertEqual(install.uninstall_windows_dialog(), 1)
        self.assertEqual(self.asked[-1][:2], ("Could not remove Roodini", "'something nobody thought of'"))

    def test_an_engine_at_work_stops_it_before_anything_is_gone(self):
        self.full_install()
        self.make_engine()
        self.answers = [6, 6]
        module = sys.modules["roodini.engine_removal"]
        with patch.object(module, "take_off", side_effect=module.Busy("another program holds python.exe")):
            self.assertEqual(install.uninstall_windows_dialog(), 1)
        title, text, _flags = self.asked[-1]
        self.assertEqual(title, "Could not remove Roodini")
        self.assertTrue(text.startswith("The AI engine is still at work. Close the programs that use it, then try again."), text)
        self.assertTrue(install.complete(self.app))  # so it can be tried again
        self.assertTrue(install.windows_uninstall_shortcut().exists())

    def test_nothing_is_asked_about_an_engine_that_is_not_roodinis(self):
        other = self.user / "ComfyUI_windows_portable" / "ComfyUI"
        other.mkdir(parents=True)
        (other / "main.py").write_text("")
        self.assertIsNone(own_engine.folder())
        old = self.local / "OpenFill" / "ComfyUI" / ENGINE_FOLDER
        old.mkdir(parents=True)
        (self.local / "OpenFill for PhotoCraft").mkdir()  # the copy installed as OpenFill is still there, and may use it
        self.assertIsNone(own_engine.folder())

    def test_a_damaged_one_can_be_removed(self):
        """A virus scanner took a file of the core. The engine stays: nobody can tell what in it is the person's."""
        self.full_install()
        self.make_engine()
        tasks = self.profile / "roodini" / "tasks"
        tasks.mkdir()
        self.answers = [6]
        slept = []
        with (patch.dict(sys.modules, {f"roodini.{name}": None for name in ("config", "server", "setup_state")}),
              patch.object(own_engine.time, "sleep", slept.append)):
            self.assertEqual(install.uninstall_windows_dialog(), 0)
        self.assertEqual([title for title, _text, _flags in self.asked], ["Remove Roodini?", "Roodini removed"])
        self.assertIn(f"The AI engine and its parts are still in {self.engine}.", self.asked[-1][1])
        self.assertFalse(self.home.exists())
        self.assertTrue((self.engine / ENGINE_FOLDER / "ComfyUI" / "main.py").exists())
        self.assertEqual((slept[:1], list(tasks.iterdir())), ([3.0], []))  # one that still loads had a moment to go home

    @contextlib.contextmanager
    def without(self, *names):
        """The program as it is after a virus scanner took these files of the core: nothing can import them any more."""
        import roodini

        with patch.dict(sys.modules, {f"roodini.{name}": None for name in names}), patch.dict(vars(roodini)):
            for name in names:
                vars(roodini).pop(name, None)
            yield

    def test_nor_does_a_damaged_list_of_what_goes_with_the_engine_hold_it_up(self):
        self.full_install()
        self.make_engine()
        self.assertTrue(own_engine._parts(self.engine, self.app))
        with self.without("uninstall_plan"):
            self.assertEqual(own_engine._parts(self.engine, self.app), set(), "All of it stays")

    def test_with_a_damaged_program_the_engine_stays_whatever_is_answered(self):
        self.full_install()
        self.make_engine()
        self.answers = [6, 6]
        with self.without("server"):
            self.assertEqual(install.uninstall_windows_dialog(), 0)
        self.assertEqual([title for title, _text, _flags in self.asked], ["Remove Roodini?", "Roodini removed"])
        self.assertTrue((self.engine / ENGINE_FOLDER / "ComfyUI" / "main.py").exists())
        self.assertFalse(self.home.exists())

    def test_without_an_engine_none_is_named(self):
        self.full_install()
        (self.local / "Roodini" / "ComfyUI").mkdir(parents=True)
        self.answers = [6]
        self.assertEqual(install.uninstall_windows_dialog(), 0)
        self.assertNotIn("AI engine", self.asked[-1][1])

    def test_a_setup_that_was_cut_off_is_forgotten(self):
        """Installed again, Roodini asks again: nothing is loaded because of an answer given before it was taken off."""
        base = self.profile / "roodini"
        for finished in (0.0, time.time()):
            with self.subTest(finished=bool(finished)):
                self.installed()
                (base / "tasks").mkdir(parents=True, exist_ok=True)
                wish = Wish()
                wish.made, wish.finished = time.time(), finished
                wish.save(base)
                (base / "tasks" / "1-engine.json").write_text('{"id": "1-engine", "type": "setup_comfy", "plan": true}')
                (base / "tasks" / "2-mine.json").write_text('{"id": "2-mine", "type": "download", "model_id": "hers"}')
                with patch("roodini.server.ServerManager.send_worker_home", lambda *_args: (base / "tasks" / QUIT).write_text("")):
                    install.uninstall_windows()
                left = [path.name for path in sorted((base / "tasks").iterdir())]
                self.assertEqual(((base / WISH_FILE).exists(), left), (True, ["1-engine.json", "2-mine.json"]) if finished else
                                 (False, ["2-mine.json"]))

    def test_the_window_of_the_setup_closes_first(self):
        """It would go on loading, and put back what is removed here."""
        self.installed()
        base = self.profile / "roodini"
        base.mkdir(parents=True)
        window, turn = Host(base), hold(self.profile / own_engine.TURN, 0)
        self.assertTrue(window.take(0))
        self.answers = [6]
        with patch.object(own_engine, "stop_setup", lambda real=own_engine.stop_setup: real(0.3)):
            self.assertEqual(install.uninstall_windows_dialog(), 1)  # one that does not
        self.assertEqual(self.asked[-1][1], own_engine.AT_WORK)
        self.assertIn("or removed", self.asked[-1][1])  # perhaps it is a second click, and the first one is still deleting
        self.assertTrue(self.app.exists())

        def closes():
            while not window.asked():
                time.sleep(0.01)
            window.leave()
            time.sleep(0.3)  # the copy it was at
            turn.close()

        threading.Thread(target=closes, daemon=True).start()
        self.answers = [6]
        self.assertEqual(install.uninstall_windows_dialog(), 0)
        self.assertEqual(self.asked[-1][0], "Roodini removed")
        self.assertFalse(self.app.exists())

    def test_after_a_fault_the_setup_may_open_again(self):
        """At once, not only when the message about it is closed."""
        self.installed()
        base = self.profile / "roodini"
        base.mkdir(parents=True)
        free, say = [], self.message

        def message(window, text, title, flags):
            if title == "Could not remove Roodini":
                host, turn = Host(base), hold(self.profile / own_engine.TURN, 0)
                free.append((host.take(0), turn is not None))
                host.leave()
                turn.close()
            return say(window, text, title, flags)

        ctypes.windll.user32.MessageBoxW = message
        self.answers = [6]
        with patch.object(install, "uninstall_windows", side_effect=OSError("a file is in use")):
            self.assertEqual(install.uninstall_windows_dialog(), 1)
        self.assertEqual((self.asked[-1][1], free), ("a file is in use", [(True, True)]))

    def test_while_photocraft_is_open_it_asks_to_close_it(self):
        self.installed()
        with patch.object(own_engine, "photocraft_is_open", return_value=True):
            self.assertEqual(install.uninstall_windows_dialog(), 1)
        self.assertEqual([text for _title, text, _flags in self.asked],
                         ["PhotoCraft is open with Roodini. Please close it first, then open this again."])
        self.assertTrue(self.app.exists())

    def test_the_photocraft_roodini_unpacked(self):
        self.installed()
        own = self.home / pf.OWN_FOLDER
        own.mkdir()
        (own / pf.EXE).write_bytes(b"MZ")
        self.answers = [6]
        self.assertEqual(install.uninstall_windows_dialog(), 0)
        self.assertIn("The copy of PhotoCraft that Roodini unpacked goes with it.", self.asked[0][1])
        self.assertTrue(self.asked[-1][1].startswith("Your settings and your photos are still there."))
        self.assertFalse(self.home.exists())

        self.installed()  # one that keeps the person's settings in its own folder stays
        (own / pf.DATA_FOLDER).mkdir(parents=True)
        (own / pf.DATA_FOLDER / "brushes").write_text("mine")
        self.assertIsNone(install._unpacked_photocraft())
        install.uninstall_windows()
        self.assertEqual((own / pf.DATA_FOLDER / "brushes").read_text(), "mine")

    def test_in_a_terminal_only_a_typed_yes_deletes_the_engine(self):
        for typed, there in ((None, True), ("", True), ("n", True), ("y", False)):
            with self.subTest(typed):
                self.installed()
                self.make_engine()
                terminal = io.StringIO(f"{typed}\n")
                terminal.isatty = lambda typed=typed: typed is not None
                with patch.object(sys, "stdin", terminal), patch("builtins.input", return_value=typed or ""):
                    self.assertEqual(install.main(["--uninstall"]), 0)
                self.assertEqual((self.engine / ENGINE_FOLDER).exists(), there)
                self.assertFalse(self.app.exists())

    def test_what_an_earlier_start_could_not_remove_any_more(self):
        """The computer was switched off before the hidden command was done."""
        for name in ("setup.gone-1", "runtime.gone-22"):
            (self.home / name).mkdir(parents=True)
            (self.home / name / "file").write_text("x")
        self.installed()
        install.remove_after([self.home / "setup"])
        end = time.monotonic() + 60
        while len(list(self.home.iterdir())) > 1 and time.monotonic() < end:
            time.sleep(0.1)
        self.assertEqual([path.name for path in self.home.iterdir()], ["app"])
        (self.home / "setup.gone-3").mkdir()
        (self.home / install.UPDATE / "previous").mkdir(parents=True)
        (self.home / install.UPDATED).write_text("{}")
        install.uninstall_windows()
        self.assertFalse(self.home.exists())

    def test_folders_this_program_runs_from_go_after_it(self):
        self.home.mkdir()
        runtime = self.home / "100% & more"
        runtime.mkdir()
        (runtime / "file").write_text("x")
        held = open(runtime / "file", "rb")  # noqa: SIM115 - as Windows holds the files of a running program
        try:
            install.remove_after([runtime, self.home / "never was"], self.home)
            time.sleep(1.5)
            self.assertTrue(self.home.exists())
        finally:
            held.close()
        end = time.monotonic() + 60
        while self.home.exists() and time.monotonic() < end:
            time.sleep(0.1)
        self.assertFalse(self.home.exists())


@unittest.skipUnless(WINDOWS, "Windows runs what the shortcut names")
class Starts(Case):
    def test_the_shortcut_of_the_uninstaller(self):
        """It runs from the copy that it removes, in its folder, without the tests' own path. What it needs after that it
        must have loaded before."""
        install.lay_down(sys.executable)
        (self.profile / "roodini" / "tasks").mkdir(parents=True)
        info = install.read_shortcut(install.windows_uninstall_shortcut())
        code = ("import runpy, sys, types, ctypes; titles = []; real = ctypes.windll\n"
                "def message(_window, text, title, flags):\n"
                "    titles.append(title)\n"
                "    sys.stderr.write(text)\n"
                "    return int(sys.argv[2])\n"
                "ctypes.windll = types.SimpleNamespace(user32=types.SimpleNamespace(MessageBoxW=message), kernel32=real.kernel32)\n"
                "try:\n    runpy.run_path(sys.argv[1], run_name='__main__')\n"
                "finally:\n    sys.stderr.write('titles: ' + '; '.join(titles))\n")
        for answer, titles, there in ((7, "Remove Roodini?", True), (6, "Remove Roodini?; Roodini removed", False)):
            with self.subTest(answer):
                done = subprocess.run([sys.executable, "-I", "-c", code, info["arguments"].strip('"'), str(answer)],
                                      cwd=info["workdir"], capture_output=True, text=True, timeout=120, creationflags=0x08000000)
                self.assertEqual((done.returncode, done.stderr.partition("titles: ")[2]), (0, titles), done.stderr)
                self.assertEqual(((self.app / install.BOOT).exists(), install.windows_uninstall_shortcut().exists()), (there, there))
        end = time.monotonic() + 60  # in a virtual environment its folder goes a moment after it
        while self.home.exists() and time.monotonic() < end:
            time.sleep(0.1)
        self.assertFalse(self.home.exists())
        self.assertEqual(list((self.profile / "roodini" / "tasks").iterdir()), [])

    def test_an_uninstaller_that_cannot_be_loaded_says_so(self):
        install.lay_down(sys.executable)
        (self.app / "roodini_photocraft" / "places.py").write_text("def windows_home(")
        code = ("import runpy, sys, types, ctypes\n"
                "said = lambda _window, text, title, flags: print(title, text, sep=': ')\n"
                "ctypes.windll = types.SimpleNamespace(user32=types.SimpleNamespace(MessageBoxW=said))\n"
                "runpy.run_path(sys.argv[1], run_name='__main__')")
        done = subprocess.run([sys.executable, "-I", "-c", code, str(self.app / install.UNINSTALL_BOOT)],
                              capture_output=True, text=True, timeout=120, creationflags=0x08000000)
        self.assertEqual((done.returncode, done.stdout.strip()), (1, (
            "Could not remove Roodini: A part of Roodini is damaged. Please download Roodini again and open the new file. "
            "After that it can be removed.")), done.stderr)
        self.assertTrue((self.app / install.BOOT).exists())

    def test_whatever_of_the_core_is_damaged_it_removes_the_rest(self):
        """A power cut leaves files that are cut off, empty or full of zeros. In 0.54.2 some of them stopped it, such as downloads.py."""
        code = ("import runpy, sys, types, ctypes; real = ctypes.windll\n"
                "def message(_window, text, title, flags):\n"
                "    sys.stderr.write(title + ': ' + text + '\\n')\n"
                "    return 6\n"
                "ctypes.windll = types.SimpleNamespace(user32=types.SimpleNamespace(MessageBoxW=message), kernel32=real.kernel32)\n"
                "runpy.run_path(sys.argv[1], run_name='__main__')\n")
        engine = self.local / "Roodini" / "ComfyUI"
        cut, empty = lambda text: text[:700] + b"\ndef cut(", lambda _text: b""  # an empty file is Python: what it lacks is missed when it is used
        for damage, damaged in ((cut, ["downloads.py"]), (cut, ["shared_files.py"]), (cut, None), (empty, ["engine_removal.py"]), (empty, ["server.py"])):
            with self.subTest(damaged or "all of them"):
                install.lay_down(sys.executable)
                hers = engine / ENGINE_FOLDER / "ComfyUI/models/loras/mine.safetensors"
                hers.parent.mkdir(parents=True, exist_ok=True)
                hers.write_text("x")
                photocraft = self.home / own_engine.places.PHOTOCRAFT / own_engine.places.PHOTOCRAFT_EXE  # the one Roodini has unpacked
                photocraft.parent.mkdir()
                photocraft.write_text("x")
                for file in (self.app / "roodini").rglob("*.py"):
                    if damaged is None or file.name in damaged:
                        file.write_bytes(damage(file.read_bytes()))
                done = subprocess.run([sys.executable, "-I", "-c", code, str(self.app / install.UNINSTALL_BOOT)], cwd=self.app, capture_output=True,
                                      text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=0x08000000)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn("The copy of PhotoCraft that Roodini unpacked goes with it.", done.stderr)
                self.assertIn("The AI engine and its parts are still in", done.stderr)
                self.assertEqual(((self.app / install.BOOT).exists(), photocraft.exists(), hers.exists()), (False, False, True))
                end = time.monotonic() + 60  # in a virtual environment its folder goes a moment after it, and the next one would go with it
                while self.home.exists() and time.monotonic() < end:
                    time.sleep(0.1)
                self.assertFalse(self.home.exists())

    def test_the_names_it_knows_without_the_core(self):
        self.assertEqual((own_engine.QUIT, own_engine.ENGINE_INSIDE), (QUIT, ENGINE_FOLDER))
        self.assertEqual((pf.OWN_FOLDER, pf.EXE, pf.DATA_FOLDER), ("PhotoCraft", "photocraft.exe", "PhotoCraftData"))


if __name__ == "__main__":
    unittest.main()
