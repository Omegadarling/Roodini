# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Setting Roodini up (0.52.0): the installers take a Python of any version and add Pillow to it; every address in the
program leads to the right page, "How to install" to Roodini's own guide; RORem's name says what it removes; a Check
that works ends "not answering"; the hints offer only addresses a computer can be saved with.

The installers run for real, on a made-up computer: its folders, its registry, its py launcher, its Pythons and the
Roodini they install are stand-ins in a temporary folder. Nothing is downloaded or installed, and nothing outside that
folder is changed."""

import hashlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
# The private tree keeps the program in src/. The public one keeps it beside tests/, the core in gimp-roodini/ and the
# guide in docs/.
APP = ROOT / "src" if (ROOT / "src").is_dir() else ROOT
CORE = APP if (APP / "roodini").is_dir() else ROOT.parent / "gimp-roodini"
GUIDE = ROOT.parent / "docs" / "install.md"
sys.path[:0] = [str(APP), str(CORE), str(Path(__file__).parent)]

from roodini_photocraft import bar, brand, engine_link, names, tips, web  # noqa: E402
from roodini_photocraft.service import Service  # noqa: E402
from roodini_photocraft.wevisone import SelectModelMissing  # noqa: E402
from test_guide import anchors  # noqa: E402

from roodini import sources  # noqa: E402
from roodini.backend import HealthStatus  # noqa: E402
from roodini.config import Settings  # noqa: E402
from roodini.remote_models import LAMA_ID, ROREM_ID  # noqa: E402

PYTHON_ORG = "https://www.python.org/downloads/"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# the made-up computer ------------------------------------------------------------------------------------------------

# What every stand-in Python imports as it starts: it says it is another version, with or without Tk and Pillow, a
# virtual environment or not, and writes down what it was started with. The real Python that runs these tests is
# behind it.
STANDIN = '''
import json, os, sys, sysconfig, types
from pathlib import Path

if os.environ.get("STANDIN"):
    sys.executable = os.path.join(os.environ["STANDIN"], "python3")
folder = Path(sys.executable).parent
if (folder / "standin.json").is_file():
    me = json.loads((folder / "standin.json").read_text("utf-8"))
    sys.standin = folder
    sys.version_info = (*me["version"], 0, "final", 0)
    sysconfig.get_path = lambda name, *args, **kw: str(folder)
    sys.prefix, sys.base_prefix = str(folder), str(folder.parent if me["venv"] else folder)
    for name, there in (("tkinter", me["tk"]), ("PIL", me["pillow"]), ("PIL.Image", me["pillow"])):
        sys.modules[name] = types.ModuleType(name) if there else None
    if isinstance(me["tk"], float):
        sys.modules["tkinter"].TkVersion = me["tk"]
    if me["pillow"]:
        sys.modules["PIL"].ImageMath = types.ModuleType("PIL.ImageMath")
        if me["pillow"] != "old":
            sys.modules["PIL"].ImageMath.lambda_eval = None
    with open(os.environ["STANDIN_LOG"], "a", encoding="utf-8") as log:
        log.write(json.dumps([me["name"], sys.orig_argv[1:]]) + "\\n")
'''
STANDIN_PIP = '''
import json, sys

file = sys.standin / "standin.json"
me = json.loads(file.read_text("utf-8"))
if (sys.standin / "EXTERNALLY-MANAGED").exists():
    raise SystemExit("error: externally-managed-environment")
if me["venv"]:
    raise SystemExit("ERROR: Can not perform a '--user' install. User site-packages are not visible here.")
if not me["pip"]:
    raise SystemExit("ERROR: No matching distribution found for pillow")
me["pillow"] = True
file.write_text(json.dumps(me), "utf-8")
'''
STANDIN_WINDOW = '''
import json, os, sys

with open(os.environ["STANDIN_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(["opened", sys.argv[1:], os.path.dirname(os.path.realpath(__file__))]) + "\\n")
'''
STANDIN_ROODINI = '''
import json, os, sys
from pathlib import Path


def main(args):
    with open(os.environ["STANDIN_LOG"], "a", encoding="utf-8") as log:
        log.write(json.dumps(["installed", args, str(Path(__file__).resolve().parents[1])]) + "\\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
'''


class MadeUpComputer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """``real`` is the Python behind the stand-ins, ``base`` its folder. PYTHONPATH is what makes them stand-ins, and one
        with a python3xx._pth beside it, as Roodini's own on Windows, reads none: then it is a copy without that file."""
        super().setUpClass()
        cls.real, cls.base = Path(sys.executable), Path(sys.base_prefix)
        if any(cls.base.glob("python3*._pth")):
            import _winapi

            temp = tempfile.TemporaryDirectory(prefix="roodini python ")
            cls.addClassCleanup(temp.cleanup)
            copy = Path(temp.name)
            for file in (*cls.base.glob("*.exe"), *cls.base.glob("*.dll")):
                shutil.copy2(file, copy)
            for name in ("DLLs", "Lib", "tcl"):
                _winapi.CreateJunction(str(cls.base / name), str(copy / name))
            cls.real, cls.base = copy / "python.exe", copy

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="roodini setup ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.log = self.root / "started.jsonl"
        self.site = self.root / "site"
        (self.site / "pip").mkdir(parents=True)
        (self.site / "sitecustomize.py").write_text(STANDIN, encoding="utf-8")
        (self.site / "pip" / "__init__.py").write_text("", encoding="utf-8")
        (self.site / "pip" / "__main__.py").write_text(STANDIN_PIP, encoding="utf-8")

    def unzipped(self, folder, script):
        """A Roodini download unzipped into ``folder``: the real ``script`` beside a stand-in program."""
        package = folder / "roodini_photocraft"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("", encoding="utf-8")
        (package / "install.py").write_text(STANDIN_ROODINI, encoding="utf-8")
        (folder / "Roodini setup.pyw").write_text(STANDIN_WINDOW, encoding="utf-8")
        shutil.copy2(APP / script, folder / script)
        return folder / script

    def describe(self, folder, name, version, *, tk=True, pillow=False, pip=True, venv=False, managed=False):
        """``managed``: something else looks after its packages, and pip refuses (PEP 668). ``tk`` may be its version, and
        ``pillow`` "old": one without what Remove needs."""
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "standin.json").write_text(json.dumps(
            {"name": name, "version": version, "tk": tk, "pillow": pillow, "pip": pip, "venv": venv}),
            encoding="utf-8")
        if managed:
            (folder / "EXTERNALLY-MANAGED").write_text("[externally-managed]\n", encoding="utf-8")

    def started(self):
        """[(the Python's name, how it was started)], and at the end ("installed" by the installer in the terminal or
        "opened" the setup's window, args, folder) when it came to it."""
        text = self.log.read_text(encoding="utf-8") if self.log.exists() else ""
        return [json.loads(line) for line in text.splitlines()]

    def installed_with(self):
        """The name of the Python Roodini was installed with, or None."""
        rows = self.started()
        return rows[-2][0] if rows and rows[-1][0] in ("installed", "opened") else None

    def pips(self):
        """[(the Python's name, what its pip was asked for)]: "python -m pip", or the same as install.sh starts it."""
        rows = [(row[0], row[1][1 + (row[1][:1] == ["-c"]):]) for row in self.started()]
        return [(name, args[1:]) for name, args in rows if args[:1] == ["pip"]]


def _venv_launcher(windowed=False):
    """The small python.exe (``windowed``: pythonw.exe) a venv starts Python with, or None (not on Windows, or a Python
    without venv)."""
    nt = Path(sys.base_prefix) / "Lib" / "venv" / "scripts" / "nt"
    names = ("pythonw.exe", "venvwlauncher.exe") if windowed else ("python.exe", "venvlauncher.exe")
    return next((nt / name for name in names if (nt / name).is_file()), None)


@unittest.skipUnless(sys.platform == "win32" and _venv_launcher(), "the Windows installer, and a Python with venv")
class WindowsInstaller(MadeUpComputer):
    """Where Roodini's own Python cannot be had (test_starter.py), the installer takes one that is on the computer. Here
    that is a Windows before 1803, which cannot unpack it."""

    SCRIPT = "Install Roodini for PhotoCraft.cmd"
    TOO_OLD = "Roodini needs Windows 10 version 1803 or newer. Please install the Windows updates first."
    STORE = "Microsoft/WindowsApps/PythonSoftwareFoundation.Python.3.13_qbz5n2kfra8p0"

    def setUp(self):
        super().setUp()
        self.home = self.root / "Users" / self.named("Jörg & Änne's 100% PC!^ (x)")
        self.local = self.home / "AppData" / "Local"
        self.programs, self.programs86 = self.root / "Program Files", self.root / "Program Files (x86)"
        self.drive = self.root / "C"  # stands for C:, where ComfyUI may lie
        self.tools = self.root / "tools"
        self.path = [self.tools]
        for folder in (self.local, self.programs, self.programs86, self.drive, self.tools):
            folder.mkdir(parents=True)
        # Windows' reg and the py launcher answer from these two files.
        (self.tools / "reg.cmd").write_text('@if "%~1 %~2"=="query HKCU\\Software\\Python" type "%~dp0reg.txt" 2>nul\n',
                                            encoding="ascii")
        (self.tools / "py.cmd").write_text('@if "%~1"=="-0p" type "%~dp0py.txt" 2>nul\n', encoding="ascii")
        self.script = self.unzipped(self.home / "Downloads" / "Roodini für Jörg's Fotos! 0.52", self.SCRIPT)
        text = self.script.read_bytes()
        self.assertEqual(text.count(b"\n"), text.count(b"\r\n"))  # cmd loses its place in a file without them
        self.assertEqual(text.count(b'"C:'), 2)  # the two places on C: are the made-up computer's too
        self.assertGreaterEqual(text.count(b"%SYS%\\tar.exe"), 3)
        text = text.replace(b'"C:', b'"%STANDIN_C%').replace(b"https://", b"http://127.0.0.1:9/")  # nobody answers there
        self.script.write_bytes(text.replace(b"%SYS%\\tar.exe", b"%SYS%\\no-tar.exe"))

    def python(self, folder, name, version, **has):
        self.describe(folder, name, version, **has)
        shutil.copy2(_venv_launcher(), folder / "python.exe")
        shutil.copy2(_venv_launcher(windowed=True), folder / "pythonw.exe")
        (folder / "pyvenv.cfg").write_text(f"home = {self.base}\n", encoding="utf-8")
        return folder / "python.exe"

    def python_org(self, version, **has):
        name = "Python" + "".join(map(str, version))
        return self.python(self.local / "Programs" / "Python" / name, name, version, **has)

    @staticmethod
    def named(text):
        """``text``, without its umlauts where a console's code page (oem) has none: they would come back as others."""
        try:
            text.encode("oem")
        except UnicodeEncodeError:
            text = text.translate(str.maketrans("äöüÄÖÜ", "aouAOU"))
        return text

    def install(self, *args, script=None, **env):
        """Start the installer as Explorer does for a double-click; its exit code and what it says. Without arguments a
        window opens at the end, which is waited for."""
        environment = {key: value for key, value in os.environ.items() if key.upper() in (
            "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATHEXT", "TEMP", "TMP")}
        system = Path(os.environ["SYSTEMROOT"]) / "System32"
        environment.update({
            "PATH": os.pathsep.join(map(str, [*self.path, system])), "USERPROFILE": str(self.home),
            "LOCALAPPDATA": str(self.local), "APPDATA": str(self.home / "AppData" / "Roaming"),
            "ProgramFiles": str(self.programs),
            "ProgramFiles(x86)": str(self.programs86), "STANDIN_C": str(self.drive), "STANDIN_LOG": str(self.log),
            "PYTHONPATH": str(self.site), "PYTHONDONTWRITEBYTECODE": "1", **env})
        line = f'"{script or self.script}" {subprocess.list2cmdline(args)}'
        done = subprocess.run(f'cmd /d /s /c "{line}"', env=environment, cwd=self.root, stdin=subprocess.DEVNULL,
                              capture_output=True, creationflags=NO_WINDOW, timeout=300)
        end = time.monotonic() + 120
        while not done.returncode and not self.installed_with() and time.monotonic() < end:
            time.sleep(0.05)
        return done.returncode, (done.stdout + done.stderr).decode("oem", "replace")

    def registry(self, python):
        """Put ``python`` into the made-up registry, as Python's installers do (PEP 514)."""
        (self.tools / "reg.txt").write_text(
            "\nHKEY_CURRENT_USER\\Software\\Python\\PythonCore\\3.14\\InstallPath\n"
            f"    ExecutablePath    REG_SZ    {python}\n\nEnd of search: 1 match(es) found.\n", encoding="oem")

    def assert_installs_with(self, name, *args):
        code, out = self.install(*args)
        self.assertEqual((code, self.installed_with()), (0, name), out)
        kind, given, folder = self.started()[-1]
        self.assertEqual((given, Path(folder)), (list(args), self.script.parent))
        self.assertEqual((kind, "Using Python:" in out), ("installed", True) if args or "browser" in out else
                         ("opened", False))
        return out

    def test_a_new_python_of_any_version_gets_pillow(self):
        python = self.python_org((3, 15))
        out = self.assert_installs_with("Python315")
        self.assertEqual([(name, "--user" in argv, argv[-1]) for name, argv in self.pips()],
                         [("Python315", True, "pillow")])
        self.assertIn(f"Adding Pillow, which opens pictures, to {python} ...", out)
        self.assertNotIn("GIMP", out)
        self.assertIn(f"Using Python: {python}", self.assert_installs_with("Python315", "--separate-icon"))

    def test_every_place_python_installs_to(self):
        places = {
            "for all users": self.programs / "Python314",
            "32-bit for all users": self.programs86 / "Python313-32",
            "the install manager": self.local / "Python" / "pythoncore-3.14-64",
            "the Store": self.local / self.STORE,
        }
        for name, folder in places.items():
            with self.subTest(name):
                self.python(folder, name, (3, 14))
                self.assert_installs_with(name)
                shutil.rmtree(folder)
                self.log.unlink()

    def test_the_stores_python_comes_last_whoever_lists_it(self):
        """Windows keeps what it writes to AppData in a private folder: the Start menu would not get its entry."""
        store = self.python(self.local / self.STORE, "the Store", (3, 14))
        (self.tools / "py.txt").write_text(f" -V:3.14 *        {store}\n", encoding="oem")
        self.path.append(store.parent)
        self.python_org((3, 12))
        self.assert_installs_with("Python312")
        shutil.rmtree(self.local / "Programs")
        self.log.unlink()
        self.assert_installs_with("the Store")

    def test_the_registry_the_launcher_and_the_path(self):
        folder = self.root / self.named("Künstler Programme!") / "Python 3.14"
        with self.subTest("the registry"):
            self.registry(self.python(folder, "registry", (3, 14)))
            self.assert_installs_with("registry")
            (self.tools / "reg.txt").unlink()
        self.log.unlink()
        with self.subTest("the py launcher"):
            one = self.python(self.root / "My Pythons" / "3.12", "older", (3, 12))
            two = self.python(self.root / "My Pythons" / "3.16", "default", (3, 16))
            (self.tools / "py.txt").write_text(f" -V:3.16 *        {two}\n -V:3.12          {one}\n",
                                               encoding="oem")
            self.assert_installs_with("default")
            (self.tools / "py.txt").unlink()
        self.log.unlink()
        with self.subTest("the PATH"):
            self.path.append(folder)
            self.assert_installs_with("registry")

    def test_words_instead_of_a_path_do_not_stop_it(self):
        """Without a Python, the py launcher answers with the first of these. Words with quotes and signs in them, as
        another version of it may have, are no path either."""
        for words in ("No installed Pythons found!", ' * No Python here. Use "py install <version>" & run this again.'):
            with self.subTest(words):
                (self.tools / "py.txt").write_text(words + "\n", encoding="oem")
                code, out = self.install()
                self.assertEqual((code, self.started()), (1, []), out)
                self.assertIn(self.TOO_OLD, out)

    def test_one_with_pillow_comes_first_then_the_newest(self):
        self.python_org((3, 9), pillow=True)  # too old
        self.python_org((3, 11), pillow=True)
        self.python_org((3, 12), pillow=True)
        self.python_org((3, 15))
        self.python_org((3, 16), tk=False, pillow=True)  # cannot show the toolbar
        self.assert_installs_with("Python312")
        self.assertEqual(self.pips(), [])
        for name in ("Python311", "Python312"):  # now without Pillow: the newest gets it
            shutil.rmtree(self.local / "Programs" / "Python" / name)
        self.log.unlink()
        self.python_org((3, 13))
        self.assert_installs_with("Python315")

    def test_one_with_the_tk_roodini_was_tried_on_comes_first(self):
        """python.org's Pythons for Windows bring Tk 9 since 3.14.7."""
        self.python_org((3, 15), tk=9.0, pillow=True)
        self.python_org((3, 13), tk=8.6, pillow=True)
        self.python_org((3, 12), tk=8.6, pillow=True)
        self.assert_installs_with("Python313")
        for name in ("Python312", "Python313"):
            shutil.rmtree(self.local / "Programs" / "Python" / name)
        self.log.unlink()
        self.assert_installs_with("Python315")  # better than none

    def test_where_pillow_cannot_be_added_the_next_one_gets_it(self):
        self.python_org((3, 13))
        first = self.python_org((3, 16), pip=False)  # Pillow is not made for it yet
        out = self.assert_installs_with("Python313")
        self.assertEqual([name for name, _argv in self.pips()], ["Python316", "Python313"])
        self.assertLess(out.index(str(first)), out.index("Python313"))

    def test_pillow_is_added_only_where_pip_may_add_it(self):
        """Not to a Python another program looks after (uv enters its own in the registry), nor to a virtual
        environment. Neither is a matter of the internet connection."""
        self.registry(self.python(self.home / "AppData/Roaming/uv/python/cpython-3.16", "uv", (3, 16), managed=True))
        self.path.append(self.python(self.home / "My project/.venv/Scripts", "a project", (3, 15), venv=True).parent)
        code, out = self.install()
        self.assertEqual((code, self.installed_with(), self.pips()), (1, None, []), out)
        self.assertIn(self.TOO_OLD, out)
        self.assertNotIn("Pillow", out)
        self.python_org((3, 13))
        self.assert_installs_with("Python313")

    def test_without_the_internet_it_says_so(self):
        """Neither Roodini's own Python nor Pillow for another one can be had then."""
        text = self.script.read_bytes().replace(b"no-tar.exe", b"tar.exe").replace(b' --proto "=https"', b"")
        self.script.write_bytes(text)
        self.python_org((3, 15), pip=False)
        code, out = self.install()
        self.assertEqual((code, self.installed_with(), len(self.pips())), (1, None, 1), out)
        self.assertIn("Roodini could not reach the internet. Please check the connection and open this file again. "
                      "Press any key to close this window.", " ".join(out.split()))

    def test_without_a_python_it_says_what_is_missing(self):
        self.python_org((3, 9))
        self.python_org((3, 14), tk=False)
        code, out = self.install()
        self.assertEqual((code, self.installed_with(), self.pips()), (1, None, []), out)
        said = " ".join(out.split("Looking for another Python on this computer ...")[1].split())
        self.assertEqual(said, f"{self.TOO_OLD} Press any key to close this window.")
        self.assertNotRegex(out, "GIMP|ComfyUI|Pillow|ROODINI_PYTHON")

    def test_the_store_stub_is_never_started(self):
        store = self.local / "Microsoft" / "WindowsApps"
        self.python(store, "stub", (3, 14), pillow=True)
        self.path.append(store)
        code, out = self.install()
        self.assertEqual((code, self.started()), (1, []), out)
        self.assertIn(self.TOO_OLD, out)
        self.python_org((3, 13))
        self.assert_installs_with("Python313")

    def test_comfyuis_python_is_the_last_resort_and_it_says_what_that_means(self):
        portable = "ComfyUI_windows_portable/python_embeded"
        for folder in (self.local / "Roodini" / "ComfyUI", self.drive / "AI" / "ComfyUI", self.drive, self.home,
                       self.home / "Downloads"):
            with self.subTest(str(folder.relative_to(self.root))):
                self.python(folder / portable, "ComfyUI", (3, 13), tk=False, pillow=True)
                out = self.assert_installs_with("ComfyUI")
                self.assertIn("Roodini opens in your browser, with ComfyUI's own Python.", out)
                shutil.rmtree(folder / "ComfyUI_windows_portable")
                self.log.unlink()
        self.python(self.drive / portable, "ComfyUI", (3, 13), tk=False, pillow=True)
        self.python_org((3, 12))
        out = self.assert_installs_with("Python312")
        self.assertNotIn("browser", out)

    def test_roodini_python_still_wins_even_without_tk(self):
        self.python_org((3, 15), pillow=True)
        mine = self.python(self.home / "My ComfyUI!" / "python_embeded", "mine", (3, 11), tk=False, pillow=True)
        for name in ("ROODINI_PYTHON", "OPENFILL_PYTHON"):
            with self.subTest(name):
                code, out = self.install("--test", "a path with spaces", **{name: str(mine)})
                self.assertEqual((code, self.installed_with()), (0, "mine"), out)
                self.assertEqual(self.started()[-1][1], ["--test", "a path with spaces"])
        code, out = self.install(ROODINI_PYTHON=str(self.root / "gone.exe"), OPENFILL_PYTHON=str(mine))
        self.assertEqual(code, 1, out)
        self.assertIn("ROODINI_PYTHON must point to Python 3.10 or newer with Pillow.", out)

    def test_started_inside_the_zip_it_asks_to_unzip_first(self):
        self.python_org((3, 15), pillow=True)
        alone = self.root / "Temp1_roodini.zip"  # Windows takes only this one file out of an open zip
        alone.mkdir()
        shutil.copy2(self.script, alone)
        code, out = self.install(script=alone / self.SCRIPT)
        self.assertEqual((code, self.started()), (1, []), out)
        self.assertIn("Please unzip the whole folder first: right-click the zip file, Extract All.", out)


def _sh():
    """A POSIX shell: the system's, or the one of Git for Windows."""
    if sys.platform != "win32":
        return shutil.which("sh")
    git = Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Git" / "usr" / "bin" / "sh.exe"
    return str(git) if git.is_file() else None


@unittest.skipUnless(_sh(), "a POSIX shell")
class ShellInstaller(MadeUpComputer):
    """install.sh, for Linux and macOS."""

    def setUp(self):
        super().setUp()
        self.home = self.root / "home" / "Jörg Müller!"
        self.bin, self.system = self.root / "bin", self.root / "system"
        self.home.mkdir(parents=True)
        self.bin.mkdir()
        self.script = self.unzipped(self.home / "Roodini 0.52", "install.sh")
        # The system's own folders are the made-up computer's too.
        text = re.sub(r'"?(/(?:usr|Library|opt)/[^\s"]+)"?', r'"$STANDIN_ROOT\1"', self.script.read_text("ascii"))
        self.script.write_text(text, encoding="ascii", newline="\n")

    @staticmethod
    def posix(path):
        text = Path(path).as_posix()
        return f"/{text[0].lower()}{text[2:]}" if text[1:2] == ":" else text

    def command(self, path, lines):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\n" + lines + "\n", encoding="utf-8", newline="\n")
        path.chmod(0o755)

    def python(self, path, name, version, **has):
        me = self.root / "standins" / name
        self.describe(me, name, version, **has)
        self.command(path, f'STANDIN="{self.posix(me)}" PYTHONPATH="{self.posix(self.site)}:$PYTHONPATH" '
                           f'exec "{self.posix(self.real)}" "$@"')

    def install(self, *args, system="Linux", machine="unknown", **env):
        self.command(self.bin / "uname", f'if [ "$1" = -m ]; then echo {machine}; else echo {system}; fi')
        environment = {key: value for key, value in os.environ.items() if key.upper() in ("SYSTEMROOT", "TEMP", "TMP")}
        environment.update({
            "PATH": str(self.tools()), "STANDIN_PATH": f"{self.posix(self.bin)}:{self.posix(self.system)}/usr/bin",
            "HOME": self.posix(self.home), "STANDIN_ROOT": self.posix(self.system), "STANDIN_LOG": str(self.log),
            "PYTHONDONTWRITEBYTECODE": "1", **env})
        # The system's own folder is on the PATH, as on any computer (set in the shell: Git's would respell it).
        start = 'PATH="$STANDIN_PATH:$PATH"; . "$0"'
        done = subprocess.run([_sh(), "-c", start, self.posix(self.script), *args], env=environment, cwd=self.root,
                              stdin=subprocess.DEVNULL, capture_output=True, creationflags=NO_WINDOW, timeout=300)
        return done.returncode, (done.stdout + done.stderr).decode("utf-8", "replace")

    def tools(self):
        """The folder of the commands install.sh uses, where there is no Python."""
        if sys.platform == "win32":
            return Path(_sh()).parent
        tools = self.root / "tools"
        if not tools.exists():
            tools.mkdir()
            for name in ("cat", "cp", "cut", "dirname", "gzip", "mkdir", "mv", "rm", "rmdir", "sed", "sha256sum", "shasum", "tar"):
                if shutil.which(name):  # sha256sum or shasum: what this system has
                    (tools / name).symlink_to(shutil.which(name))
        return tools

    def assert_installs_with(self, name, *args, **env):
        code, out = self.install(*args, **env)
        self.assertEqual((code, self.installed_with()), (0, name), out)
        self.assertEqual(self.started()[-1][1], list(args))
        self.log.unlink()
        return out

    def test_a_newer_python_beside_an_old_one(self):
        self.python(self.bin / "python3", "old", (3, 9), pillow=True)
        self.python(self.bin / "python3.12", "3.12", (3, 12), pillow=True)
        self.python(self.bin / "python3.15", "3.15", (3, 15))
        self.assertNotIn("Adding", self.assert_installs_with("3.12", "--separate-icon"))
        (self.bin / "python3.12").unlink()
        self.assertIn("Adding Pillow, which opens pictures, to ", self.assert_installs_with("3.15"))

    def test_the_systems_python_comes_first_but_not_on_a_mac(self):
        """On a Mac, /usr/bin/python3 may only open a window that offers Apple's developer tools. On a new one it is
        the python3 on the PATH."""
        self.python(self.system / "usr/bin/python3", "system", (3, 13), pillow=True)
        self.assert_installs_with("system")
        code, out = self.install(system="Darwin")
        self.assertEqual((code, self.started()), (1, []), out)
        self.assertIn(f"{PYTHON_ORG}macos/", out)
        self.python(self.system / "Library/Frameworks/Python.framework/Versions/3.16/bin/python3", "python.org",
                    (3, 16))
        self.install(system="Darwin")
        self.assertEqual((self.installed_with(), {row[0] for row in self.started()}),
                         ("python.org", {"python.org", "installed"}))

    def test_pillow_is_added_only_where_pip_may_add_it(self):
        self.python(self.bin / "python3", "managed", (3, 13), managed=True)
        self.python(self.home / "ComfyUI/venv/bin/python3", "ComfyUI", (3, 12), venv=True)
        code, out = self.install()
        self.assertEqual((code, self.pips()), (1, []), out)
        self.assertIn("sudo apt install python3-tk python3-pil", out)
        self.assertIn("sudo dnf install python3-tkinter python3-pillow", out)
        self.assertNotIn("Adding", out)

    def test_where_pillow_cannot_be_added_the_next_one_gets_it(self):
        self.python(self.bin / "python3", "3.16", (3, 16), pip=False)
        self.python(self.bin / "python3.13", "3.13", (3, 13))
        self.assert_installs_with("3.13")

    def test_a_pillow_that_is_too_old(self):
        """10.3 is the first that Remove can work with. Debian 12 has 9.4 and Ubuntu 24.04 has 10.2."""
        self.python(self.bin / "python3", "3.13", (3, 13), pillow="old")
        self.assertIn("Adding Pillow", self.assert_installs_with("3.13"))
        self.python(self.bin / "python3", "3.13", (3, 13), pillow="old")
        self.install()
        self.assertEqual([args[-1] for _name, args in self.pips()], ["pillow>=10.3"])
        self.log.unlink()
        self.own_python()
        self.python(self.bin / "python3", "Ubuntu", (3, 12), pillow="old", managed=True)
        self.assertIn("no Python with Tk and Pillow 10.3 or newer", self.assert_installs_with("own", machine="x86_64"))

    def test_without_the_internet_it_says_so(self):
        self.python(self.bin / "python3", "3.13", (3, 13), pip=False)
        self.python(self.bin / "python3.13", "3.13", (3, 13), pip=False)  # the same one under its other name
        code, out = self.install()
        self.assertEqual((code, len(self.pips())), (1, 1), out)
        self.assertIn("Pillow could not be added to Python. Check the internet connection, then run this again.", out)

    def test_a_mac_without_a_python_is_told_where_to_get_one(self):
        code, out = self.install(system="Darwin")
        self.assertEqual((code, self.started()), (1, []), out)
        self.assertEqual(" ".join(out.split()), "Roodini needs Python 3.10 or newer, which is free. Install it from "
                                                f"{PYTHON_ORG}macos/ and run this again.")

    def test_without_tk_it_opens_in_the_browser_and_says_so(self):
        self.python(self.home / "ComfyUI/venv/bin/python3", "ComfyUI", (3, 12), tk=False, pillow=True)
        out = self.assert_installs_with("ComfyUI")
        self.assertIn("Until then Roodini opens in your browser, because this Python has no Tk", out)

    def own_python(self, works=True):
        """The files of pins.json as stand-ins, and a curl that gets them from a folder. "Roodini's own Python" is a script
        that starts the real one, which says it is a stand-in called "own" when Roodini is started with it."""
        me = self.root / "standins" / "own"
        self.describe(me, "own", (3, 13), pillow=True)
        self.packages = self.root / "packages"  # never those of the Python that runs the tests
        script = (f'#!/bin/sh\ncase "$1 $3" in\n  "-I "*sysconfig*) echo "{self.posix(self.packages)}"; exit ;;\n'
                  f'  "-I "*) exec "{self.posix(self.real)}" "$@" ;;\nesac\nSTANDIN="{self.posix(me)}" PYTHONPATH="{self.posix(self.site)}:$PYTHONPATH" exec "{self.posix(self.real)}" "$@"\n')
        served = self.root / "served"
        served.mkdir()
        with tarfile.open(served / "python.tar.gz", "w:gz") as tar:
            info = tarfile.TarInfo("python/bin/python3")
            data = (script if works else "#!/bin/sh\nexit 1\n").encode()
            info.size, info.mode = len(data), 0o755
            tar.addfile(info, io.BytesIO(data))
        with zipfile.ZipFile(served / "pillow.whl", "w") as wheel:
            wheel.writestr("PIL/__init__.py", "")
        pins = json.loads((APP / "pins.json").read_text(encoding="utf-8"))
        text = (APP / "pins.json").read_text(encoding="utf-8")
        self.computers = [kind for kind, pin in pins["standalone"].items() if isinstance(pin, dict)]
        for kind in self.computers:
            for name, file in (("python", "python.tar.gz"), ("pillow", "pillow.whl")):
                pin = pins["standalone"][kind][name]
                text = text.replace(pin["sha256"], hashlib.sha256((served / file).read_bytes()).hexdigest())
                text = text.replace(pin["url"], f"https://example.invalid/{kind}/{file}")
        (self.script.parent / "pins.json").write_text(text, encoding="utf-8", newline="\n")
        # Its last two words are the file and the address; what was asked for is written down.
        self.command(self.bin / "curl", 'while [ $# -gt 2 ]; do shift; done\n'
                     f'echo "$2" >>"{self.posix(self.root)}/asked.txt"\ncp "{self.posix(served)}/${{2##*/}}" "$1"')
        return served

    def asked(self):
        file = self.root / "asked.txt"
        return file.read_text(encoding="utf-8").split() if file.exists() else []

    def test_it_brings_its_own_python(self):
        self.own_python()
        homes = {"Linux": self.home / ".local/share/roodini-photocraft",
                 "Darwin": self.home / "Library/Application Support/Roodini for PhotoCraft"}
        for system, machine, kind in (("Linux", "x86_64", "linux-x86_64"), ("Linux", "aarch64", "linux-aarch64"),
                                      ("Darwin", "arm64", "macos-arm64"), ("Darwin", "x86_64", "macos-x86_64")):
            with self.subTest(kind):
                out = self.assert_installs_with("own", "--separate-icon", system=system, machine=machine)
                self.assertIn("40 MB from", out)
                self.assertEqual(self.asked(), [f"https://example.invalid/{kind}/python.tar.gz",
                                                f"https://example.invalid/{kind}/pillow.whl"])
                self.assertEqual([path.name for path in homes[system].iterdir()], ["runtime"])
                self.assertTrue((self.packages / "PIL" / "__init__.py").is_file())
                (self.root / "asked.txt").unlink()
                self.assertNotIn("40 MB", self.assert_installs_with("own", system=system, machine=machine))  # it is there
                self.assertEqual(self.asked(), [])
                shutil.rmtree(homes[system])
                shutil.rmtree(self.packages)

    def test_the_ways_that_were_tried_come_first(self):
        """The system's Python, and Pillow for one that has Tk. Then Roodini's own; once that is there, it is used."""
        self.own_python()
        self.python(self.bin / "python3", "managed", (3, 13), managed=True)
        self.assert_installs_with("own", machine="x86_64")
        self.python(self.bin / "python3.13", "without Pillow", (3, 13))
        self.assertNotIn("Adding", self.assert_installs_with("own", machine="x86_64"))
        self.python(self.bin / "python3.12", "3.12", (3, 12), pillow=True)
        self.assert_installs_with("3.12", machine="x86_64")
        (self.bin / "python3.12").unlink()
        shutil.rmtree(self.home / ".local/share/roodini-photocraft")
        (self.root / "asked.txt").unlink()
        self.assertIn("Adding Pillow", self.assert_installs_with("without Pillow", machine="x86_64"))
        self.assertEqual(self.asked(), [])

    def test_files_that_are_not_the_publishers(self):
        served = self.own_python()
        (served / "pillow.whl").write_bytes(b"something else")
        code, out = self.install(machine="x86_64")
        self.assertEqual((code, self.started()), (1, []), out)
        self.assertIn("It is not the file its publisher lists, so it was deleted.", out)
        self.assertFalse((self.home / ".local/share/roodini-photocraft/runtime").exists())

    def test_a_computer_it_does_not_run_on(self):
        self.own_python(works=False)
        code, out = self.install(machine="x86_64")
        self.assertEqual(code, 1, out)
        self.assertIn("Roodini's own Python does not run on this computer.", out)
        self.assertIn("sudo apt install python3-tk python3-pil", out)
        self.assertEqual(list((self.home / ".local/share/roodini-photocraft").iterdir()), [])

    def test_nothing_is_loaded_only_to_remove_roodini(self):
        self.own_python()
        code, out = self.install("--uninstall", machine="x86_64")
        self.assertEqual((code, self.asked()), (1, []), out)

    def test_roodini_python_still_wins_even_without_tk(self):
        self.python(self.bin / "python3", "system", (3, 13), pillow=True)
        mine = self.root / "My Pythons!" / "python3"
        self.python(mine, "mine", (3, 11), tk=False, pillow=True)
        self.assert_installs_with("mine", "--test", "a path with spaces", ROODINI_PYTHON=self.posix(mine))
        code, out = self.install(ROODINI_PYTHON="/not/an/interpreter")
        self.assertEqual(code, 1, out)
        self.assertIn("ROODINI_PYTHON must point to Python 3.10 or newer with Pillow 10.3 or newer.", out)


# addresses ------------------------------------------------------------------------------------------------------------


class Addresses(unittest.TestCase):
    """Every web address in the program."""

    SYSTEMS = ("win32", "linux", "darwin")

    def files(self):
        public = [CORE.parent / name for name in ("install.ps1", "install.sh")] if CORE != APP else []
        models = next(folder for folder in (APP / "models", CORE.parent / "models") if folder.is_dir())
        found = [*APP.glob("*.sh"), *APP.glob("*.cmd"), *(APP / "roodini_photocraft").rglob("*"), *CORE.rglob("*.py"),
                 *models.glob("*.json"), *public]
        return sorted({f for f in found if f.suffix in (".py", ".html", ".sh", ".cmd", ".ps1", ".json", ".js")})

    def test_none_leads_to_the_program_roodini_came_from(self):
        read = 0
        for file in self.files():
            text = file.read_text(encoding="utf-8")
            for address in re.findall(r"https?://[^\s\"'`<>]+", text):
                read += 1
                self.assertNotRegex(address.casefold(), "openfill|beckettharriman", file.name)
                if re.search(r"github\.com/.*\.md\b", address) and "/Comfy-Org/" not in address:  # a page of a guide
                    self.assertTrue(address.startswith("https://github.com/Omegadarling/Roodini/"), file.name)
        self.assertGreater(read, 50)

    def test_how_to_install_opens_roodinis_guide_at_a_section_that_is_there(self):
        sections = {(system, amd): brand.install_guide(amd, system).partition("#")
                    for system in self.SYSTEMS for amd in (False, True)}
        self.assertEqual({page for page, _hash, _section in sections.values()},
                         {"https://github.com/Omegadarling/Roodini/blob/main/docs/install.md"})
        self.assertEqual({key: section for key, (_page, _hash, section) in sections.items()}, {
            ("win32", False): "what-download-comfyui-does-windows", ("win32", True): "amd-on-windows",
            ("linux", False): "set-up-comfyui-yourself-linux-macos", ("linux", True): "amd-on-linux",
            ("darwin", False): "set-up-comfyui-yourself-linux-macos",
            ("darwin", True): "set-up-comfyui-yourself-linux-macos"})
        if GUIDE.is_file():  # in the public repository, with the program
            for _page, _hash, section in sections.values():
                self.assertIn(section, anchors(GUIDE))

    def test_the_setup_card_opens_it(self):
        for vendor in ("nvidia", "amd", None):
            shown = SimpleNamespace(refresher=SimpleNamespace(get=lambda vendor=vendor: {"gpu_vendor": vendor}))
            with patch.object(bar.webbrowser, "open") as browser:
                bar.Bar._comfy_help(shown)
            browser.assert_called_once_with(brand.install_guide(vendor == "amd"))

    def test_the_browser_page_opens_it(self):
        server, url = web.serve(SimpleNamespace(key=secrets.token_hex(20)))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with build_opener(ProxyHandler({})).open(url, timeout=5) as response:
            page = response.read().decode("utf-8")
        self.assertEqual(re.findall(r'window\.open\("([^"]*)"', page), [brand.install_guide()])
        self.assertNotIn("__INSTALL_GUIDE__", page)


# names, the light and the hints ---------------------------------------------------------------------------------------


class RORemsName(unittest.TestCase):
    """RORem is the free model for people and other large things: its list name says so everywhere."""

    def test_every_list_says_people_and_objects(self):
        for model_id, mode, shown in ((ROREM_ID, "remove", "RORem · people and objects"),
                                      ("rorem-sdxl", "remove", "RORem · people and objects"),
                                      ("rorem-sdxl", "", "RORem · people and objects"),
                                      (ROREM_ID, "fill", "RORem · removes people and objects")):
            with self.subTest(model_id=model_id, mode=mode):
                self.assertEqual(names.model("RORem (SDXL)", model_id, mode), shown)

    def test_nothing_calls_it_the_one_for_small_objects(self):
        for table in (names.REMOVE, names.CATALOG, names.REMOVES_IN_EDIT, names.EDIT):
            for text in table.values():
                self.assertNotRegex(text, "RORem.*small")
        both = names.menu({"RORem (SDXL)": ROREM_ID, "LaMa (Big-LaMa)": LAMA_ID}, "remove")
        self.assertEqual(list(both.values()), ["RORem · people and objects", "LaMa · wires and patterns, fast"])


class ACheckThatWorks(unittest.TestCase):
    """After the AI engine on this computer failed to start, Check starts it: the light must not go on saying "not
    answering"."""

    FACTS = {"comfy_ok": True, "models": {"remove": [("lama-big", "LaMa")]}}

    def service(self, answer, **app):
        service = Service.__new__(Service)
        service.app = SimpleNamespace(settings=Settings(remote_fibo=False), check_backend=lambda: answer, **app)
        service.app_for = lambda _mode: service.app
        service._operation_lock, service._thread, service._switching = threading.Lock(), None, False
        service.engine = "ComfyUI did not start"  # what the start with PhotoCraft left (Service.warm_up)
        return service

    def light(self, service):
        return engine_link.tool_state(service, "remove", self.FACTS).state

    def test_it_ends_not_answering(self):
        service = self.service(HealthStatus(True, "ComfyUI 0.45.0"))
        self.assertEqual(self.light(service), engine_link.NOT_ANSWERING)
        self.assertTrue(service.check_backend("remove").ok)
        self.assertEqual((service.engine, self.light(service)), ("ready", engine_link.READY))

    def test_so_does_selects_check(self):
        service = self.service(None)
        model = SimpleNamespace(_client=lambda *_args: "client")
        service.selection = SimpleNamespace(model=model)
        with patch("roodini_photocraft.wevisone.encoder", return_value="wevisone.safetensors"):
            self.assertTrue(service.check_backend("select").ok)
        self.assertEqual(self.light(service), engine_link.READY)

    def test_so_does_selects_check_where_only_its_model_is_missing(self):
        """ComfyUI answered: the Check says what Select still needs, and no tool's light says "not answering"."""
        service = self.service(None)
        service.selection = SimpleNamespace(model=SimpleNamespace(_client=lambda *_args: "client"))
        missing = SelectModelMissing("Select's model is not installed: get it in Manage models.")
        with patch("roodini_photocraft.wevisone.encoder", side_effect=missing):
            health = service.check_backend("select")
        self.assertEqual((health.ok, health.detail), (False, str(missing)))
        self.assertEqual((service.engine, self.light(service)), ("ready", engine_link.READY))

    def test_selects_check_of_an_engine_that_does_not_start_changes_nothing(self):
        service = self.service(None)
        client = Mock(side_effect=RuntimeError("ComfyUI did not start"))
        service.selection = SimpleNamespace(model=SimpleNamespace(_client=client))
        self.assertFalse(service.check_backend("select").ok)
        self.assertEqual(self.light(service), engine_link.NOT_ANSWERING)

    def test_a_check_that_fails_changes_nothing(self):
        service = self.service(HealthStatus(False, "ComfyUI did not start"))
        self.assertFalse(service.check_backend("remove").ok)
        self.assertEqual(self.light(service), engine_link.NOT_ANSWERING)

    def test_selects_own_helper_engine_says_nothing_about_this_one(self):
        service = self.service(HealthStatus(True, "ComfyUI 0.45.0"), selection_helper=True)
        service.check_backend("remove")
        self.assertEqual(service.engine, "ComfyUI did not start")


class AddressHints(unittest.TestCase):
    """The public program saves ssh:// addresses, the private one does not: each one's hints offer what it can save."""

    HINTS = " ".join(text for key, text in tips.CONTROLS.items() if key.startswith("servers."))

    def test_every_kind_of_address_the_hints_offer_can_be_saved(self):
        offered = [kind for kind in ("http", "https", "ssh") if re.search(rf"\b{kind}\b", self.HINTS, re.IGNORECASE)]
        for kind in offered:
            with self.subTest(kind):
                self.assertTrue(sources.server_address(f"{kind}://studio:8188"))
        for example in re.findall(r"such as (\S+?),", self.HINTS):
            self.assertEqual(sources.server_address(example), f"http://{example}")

    def test_ssh_addresses_are_offered_where_they_can_be_saved(self):
        try:
            saved = bool(sources.server_address("ssh://studio:8188"))
        except ValueError:
            saved = False
        self.assertEqual("ssh://" in self.HINTS, saved)


if __name__ == "__main__":
    unittest.main()
