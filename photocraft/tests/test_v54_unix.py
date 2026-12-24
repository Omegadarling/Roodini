# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.54 on Linux and on a Mac: nothing runs that merely lies in the folder of an opened picture, a Pillow that is too old is
noticed before anything is installed with it, and the letters are not too wide for the toolbar."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "gimp-roodini")]

from roodini_photocraft import install, ui  # noqa: E402

SCRIPTS = Path(install.__file__).resolve().parents[1]

STARTED = """import json, os, sys, tkinter, xml.dom
with open(os.environ["STARTED"], "w", encoding="utf-8") as told:
    told.write(json.dumps({"name": __name__, "args": sys.argv[1:], "folder": os.getcwd(), "file": sys.argv[0]}))
"""
PLANTED = "import os\nopen(os.environ['PLANTED'], 'a').write(__name__ + ' ')\n"


@unittest.skipUnless(os.name == "posix" and shutil.which("sh"), "Linux/macOS shell launchers")
class InTheFolderOfAPicture(unittest.TestCase):
    """KDE and Xfce start the program for a picture in the picture's own folder, which can be anybody's download."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="roodini unix ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.app, self.photos, self.home = self.root / "app it's", self.root / "photos", self.root / "home"
        package = self.app / "roodini_photocraft"
        for folder in (package, self.photos, self.home):
            folder.mkdir(parents=True)
        (package / "__init__.py").write_text("", encoding="utf-8")
        for name in ("__main__.py", "install.py"):
            (package / name).write_text(STARTED, encoding="utf-8")
        self.stand_ins(self.app, new=True)
        for name in ("json", "tkinter", "runpy", "PIL", "pkgutil", "importlib", "roodini_photocraft", "xml", "sitecustomize"):
            (self.photos / f"{name}.py").write_text(PLANTED, encoding="utf-8")
        self.told, self.planted = self.root / "started.json", self.root / "planted.txt"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "ROODINI_", "OPENFILL_"))}
        self.env.update(STARTED=str(self.told), PLANTED=str(self.planted), HOME=str(self.home), PYTHONDONTWRITEBYTECODE="1")

    def stand_ins(self, folder, new):
        """Tk and Pillow, which need not be in the Python that runs this: only whether they are there is asked."""
        (folder / "tkinter.py").write_text("", encoding="utf-8")
        (folder / "PIL").mkdir(exist_ok=True)
        for name, text in (("__init__", ""), ("Image", ""), ("ImageMath", "def lambda_eval(): pass\n" if new else "")):
            (folder / "PIL" / f"{name}.py").write_text(text, encoding="utf-8")

    def start(self, command, *args, **env):
        done = subprocess.run([*command, *args], cwd=self.photos, env={**self.env, **env}, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=60)
        self.assertFalse(self.planted.exists(), "ran from the folder: " + (self.planted.read_text() if self.planted.exists() else ""))
        return done

    def assert_started(self, done, *args):
        self.assertEqual(done.returncode, 0, done.stderr)
        told = json.loads(self.told.read_text(encoding="utf-8"))
        self.assertEqual((told["name"], told["args"], Path(told["folder"])), ("__main__", list(args), self.photos))
        self.assertEqual(Path(told["file"]).parent, self.app / "roodini_photocraft")

    def test_the_command_the_installer_writes(self):
        with patch.object(Path, "home", return_value=self.home):
            command = install.write_command(self.app, sys.executable)
            self.assertTrue(install._our_command(command))
        self.assert_started(self.start([str(command)], "a picture.png", "--port", "7"), "a picture.png", "--port", "7")
        self.told.unlink()
        remove = command.with_name(install.UNINSTALL_COMMAND)
        self.assert_started(self.start([str(remove)], "--yes"), "--uninstall", "--yes")

    def test_the_scripts_of_the_download(self):
        for script in ("install.sh", "roodini-photocraft.sh"):
            shutil.copy2(SCRIPTS / script, self.app / script)
            for env in ({"ROODINI_PYTHON": sys.executable}, {"PATH": f"{self.python()}{os.pathsep}{self.env['PATH']}"}):
                with self.subTest(script, env=list(env)):
                    self.told.unlink(missing_ok=True)
                    self.assert_started(self.start(["sh", str(self.app / script)], "--one", "two words", **env), "--one", "two words")

    def python(self):
        """A folder for the PATH in which this Python has the usual name."""
        folder = self.root / "bin"
        if not folder.exists():
            folder.mkdir()
            (folder / "python3").write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
            (folder / "python3").chmod(0o755)
        return folder

    def test_a_pillow_that_is_too_old(self):
        """Ubuntu 24.04 has 10.2 and Debian 12 has 9.4: Remove would leave out a step, and say so only in its log."""
        self.stand_ins(self.app, new=False)
        for script in ("install.sh", "roodini-photocraft.sh"):
            shutil.copy2(SCRIPTS / script, self.app / script)
            with self.subTest(script):
                done = self.start(["sh", str(self.app / script)], ROODINI_PYTHON=sys.executable)
                self.assertEqual(done.returncode, 1)
                self.assertIn("ROODINI_PYTHON must point to Python 3.10 or newer with Pillow 10.3 or newer.", done.stderr)
                self.assertFalse(self.told.exists())


class Letters(unittest.TestCase):
    """The toolbar's words were measured in Windows' letters. DejaVu Sans is wider, and most Linux desktops have better."""

    def test_the_first_that_is_there(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        for system, there, chosen in (("linux", ("DejaVu Sans", "Ubuntu", "Liberation Sans"), "Ubuntu"), ("linux", ("DejaVu Sans",), "DejaVu Sans"),
                                      ("linux", ("Noto Sans", "Ubuntu"), "Noto Sans"), ("darwin", ("Liberation Sans", "Ubuntu"), None),
                                      ("win32", ("Noto Sans", "Segoe UI"), "Segoe UI")):
            with (self.subTest(system, there=there), patch.object(ui.sys, "platform", system),
                  patch.object(ui.tkfont, "families", lambda _root, there=there: there)):
                usual = ui.tkfont.nametofont("TkDefaultFont").actual("family")
                self.assertEqual(ui.Fonts(root).family, chosen or usual)


class TheLastLines(unittest.TestCase):
    def test_other_versions_know_the_file(self):
        """0.51.2's installer takes a command for Roodini's by a line of this form. It must, to go back to it."""
        for module, args in (("roodini_photocraft", '"$@"'), ("roodini_photocraft.install", '--uninstall "$@"')):
            first, last = install.run_lines('"/usr/bin/python3"', module, args).splitlines()
            self.assertEqual(last, f'exec "/usr/bin/python3" -m {module} {args}')
            self.assertTrue(first.startswith("exec \"/usr/bin/python3\" -c 'import sys; sys.path[:] = [p for p in sys.path if p]; "))
            self.assertTrue(first.endswith(f"' {args}"))
            self.assertEqual(first.count("'"), 2)  # the shell reads the program as one word


if __name__ == "__main__":
    unittest.main()
