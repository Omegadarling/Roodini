# SPDX-License-Identifier: Apache-2.0
"""One copy of the Roodini core: gimp-roodini/roodini. The PhotoCraft companion imports it
from there in the repository, and its release zips carry a copy so they work on their own.
The one for Windows also carries Roodini's own Python: exactly the files that photocraft/pins.json
names, which the starter in it names too. No test loads anything: small stand-ins take their place."""

import contextlib
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import make_photocraft_zip  # noqa: E402

CORE = ROOT / "gimp-roodini" / "roodini"


def core_files() -> set[str]:
    return {
        p.relative_to(CORE).as_posix()
        for p in CORE.rglob("*")
        if p.is_file() and not make_photocraft_zip.SKIP_PARTS.intersection(p.parts) and p.suffix not in (".pyc", ".pyo")
    }


class SingleCoreTests(unittest.TestCase):
    def test_no_second_copy_of_the_core_in_the_repository(self):
        skip = {".git", "__pycache__", "dist", "dist-smoke", "docs"}
        copies = [
            p.parent.relative_to(ROOT).as_posix()
            for p in ROOT.rglob("roodini/app.py")
            if not skip & set(p.relative_to(ROOT).parts)
        ]
        self.assertEqual(copies, ["gimp-roodini/roodini"])


class PhotoCraftZipTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.zip = make_photocraft_zip.build(Path(cls.tmp.name))
        cls.top = cls.zip.stem
        assert cls.top.startswith("roodini-photocraft-"), cls.top
        with zipfile.ZipFile(cls.zip) as zf:
            cls.names = {n[len(cls.top) + 1 :] for n in zf.namelist()}
            zf.extractall(cls.tmp.name)
        cls.unpacked = Path(cls.tmp.name) / cls.top

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_carries_the_core_without_the_gimp_only_modules(self):
        want = {f for f in core_files() if Path(f).name not in make_photocraft_zip.GIMP_ONLY}
        have = {n[len("roodini/") :] for n in self.names if n.startswith("roodini/")}
        self.assertEqual(have, want)
        self.assertIn("comfy_nodes/__init__.py", have)  # the LaMa node goes into ComfyUI from here
        self.assertNotIn("gimp_io.py", have)
        self.assertNotIn("registration.py", have)  # the GIMP procedure names
        self.assertIn("legacy.py", have)  # the settings and engine folders from before the rename
        self.assertFalse([n for n in self.names if n.startswith("openfill")])

    def test_the_scripts_can_be_started_after_unzip(self):
        """unzip takes no rights from a ZIP that says MS-DOS, as one built on Windows does by itself."""
        with zipfile.ZipFile(self.zip) as zf:
            self.assertEqual({i.create_system for i in zf.infolist()}, {3})
            may = {i.filename[len(self.top) + 1 :] for i in zf.infolist() if i.external_attr >> 16 == 0o100755}
        self.assertEqual(may, {"install.sh", "roodini-photocraft.sh"})

    def test_needed_files(self):
        for need in (
            "LICENSE",
            "NOTICE",
            "README.md",
            "CHANGELOG.md",
            "install.sh",
            "Install Roodini for PhotoCraft.cmd",
            "Roodini setup.pyw",
            "pins.json",
            "roodini-photocraft.sh",
            "models/catalog.json",
            "models/comfy_setup.json",
            "roodini_photocraft/__main__.py",
        ):
            self.assertIn(need, self.names)
        self.assertFalse([n for n in self.names if "/tests/" in n or "/e2e/" in n or n.endswith(".pyc")])
        self.assertFalse([n for n in self.names if any(part.startswith(".") for part in Path(n).parts)])

    def test_the_core_copy_is_the_repository_core(self):
        for rel in ("app.py", "supervisor.py", "comfy_setup.py"):
            self.assertEqual((self.unpacked / "roodini" / rel).read_bytes(), (CORE / rel).read_bytes())

    def test_imports_from_the_unpacked_folder_alone(self):
        code = (
            "import sys; sys.path.insert(0, sys.argv[1]); "
            "import roodini.app, roodini.comfy_setup, roodini_photocraft.install; "
            "import pathlib; root = pathlib.Path(sys.argv[1]).resolve(); "
            "assert pathlib.Path(roodini.app.__file__).resolve().is_relative_to(root), roodini.app.__file__"
        )
        r = subprocess.run(
            [sys.executable, "-I", "-c", code, str(self.unpacked)],
            cwd=self.tmp.name,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_the_starter_knows_its_version(self):
        starter = make_photocraft_zip.STARTER
        ours, packed = ((folder / starter).read_bytes() for folder in (ROOT / "photocraft", self.unpacked))
        version = make_photocraft_zip.version().encode("ascii")
        self.assertEqual(packed, ours.replace(b'set "VERSION="', b'set "VERSION=' + version + b'"'))
        self.assertEqual(packed.count(b'set "VERSION='), 1)
        self.assertEqual(packed.count(b"\n"), packed.count(b"\r\n"))


class WindowsZipTests(unittest.TestCase):
    """Roodini-for-PhotoCraft-Windows.zip, with small stand-ins for the two files of Roodini's own Python."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.runtime = self.tmp / "runtime"
        self.runtime.mkdir()
        self.pins = make_photocraft_zip.pins()
        self.names = []
        for name, pin in make_photocraft_zip.runtime_pins().items():  # the names stay, their contents are stand-ins
            data = name.encode() * 100
            (self.runtime / name).write_bytes(data)
            for row in self.pins["windows"]["amd64"].values():
                if row["url"] == pin["url"]:
                    row.update(size=len(data), sha256=hashlib.sha256(data).hexdigest())
            self.names.append(name)
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(make_photocraft_zip, "pins", return_value=self.pins))
        self.internet = stack.enter_context(patch("urllib.request.urlopen", side_effect=AssertionError("the internet")))

    def build(self, **more):
        return make_photocraft_zip.build_windows(self.tmp / "out", self.runtime, **more)

    def test_one_thing_to_click(self):
        path = self.build()
        self.assertEqual(path.name, "Roodini-for-PhotoCraft-Windows.zip")  # links to it never change
        version = make_photocraft_zip.version()
        with zipfile.ZipFile(path) as zf:
            self.assertIsNone(zf.testzip())
            names = zf.namelist()
            top = "Roodini for PhotoCraft/"
            self.assertTrue(all(name.startswith(top) for name in names))
            first = {name[len(top):].split("/")[0] for name in names}
            self.assertEqual(first, {"Install Roodini for PhotoCraft.cmd", "Read me.txt", "files"})
            inside = {name[len(top + "files/"):] for name in names if name.startswith(top + "files/")}
            for need in ("Roodini setup.pyw", "pins.json", f"version-{version}.txt", "roodini_photocraft/install.py",
                         "roodini_photocraft/first_window.py", "roodini/app.py", "models/catalog.json", "LICENSE",
                         *(f"runtime/{name}" for name in self.names)):
                self.assertIn(need, inside)
            self.assertFalse([name for name in inside if name.endswith((".cmd", ".sh")) or "/tests/" in name])
            for name in self.names:
                info = zf.getinfo(f"{top}files/runtime/{name}")
                self.assertEqual((info.compress_type, zf.read(info)), (zipfile.ZIP_STORED, (self.runtime / name).read_bytes()))
            starter = zf.read(top + make_photocraft_zip.STARTER)
            self.assertIn(f'set "VERSION={version}"\r\n'.encode(), starter)
            read_me = zf.read(top + "Read me.txt").decode("ascii")
        self.assertIn("1. Open the downloaded file, then the folder in it, and double-click Install Roodini for PhotoCraft.\r\n", read_me)
        self.assertNotIn("Download Roodini", read_me)  # who reads this has done that
        self.assertIn("Python from python.org and Pillow from pypi.org", read_me)
        self.assertIn("tick Unblock, click OK, and open it again.", read_me)
        self.assertEqual([p.name for p in (self.tmp / "out").iterdir()], [path.name])

    def test_the_program_in_it_runs_from_its_folder(self):
        with zipfile.ZipFile(self.build()) as zf:
            zf.extractall(self.tmp)
        files = self.tmp / "Roodini for PhotoCraft" / "files"
        code = ("import sys; sys.path.insert(0, sys.argv[1]); "
                "from roodini_photocraft import first_window, photocraft_files; "
                "sys.platform = 'win32'; "  # the list has no file for a Mac, where people get PhotoCraft from its own page
                "print(photocraft_files.tried().file)")
        done = subprocess.run([sys.executable, "-I", "-c", code, str(files)], cwd=self.tmp, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(done.stdout, r"^photocraft-\d")

    def test_only_the_files_of_the_list_get_in(self):
        python = self.runtime / self.names[0]
        for spoil in (lambda: python.write_bytes(b"x" * python.stat().st_size), lambda: python.write_bytes(b""), python.unlink):
            spoil()
            with self.assertRaises((OSError, ValueError)) as caught:
                self.build()
            self.assertIn(python.name, str(caught.exception))
            self.assertFalse((self.tmp / "out" / make_photocraft_zip.WINDOWS_ZIP).exists())
        self.internet.assert_not_called()

    def test_nothing_is_loaded_without_the_switch(self):
        python = self.runtime / self.names[0]
        data = python.read_bytes()
        python.unlink()
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            self.assertEqual(make_photocraft_zip.main(["--windows", "--runtime", str(self.runtime), "--out", str(self.tmp / "out")]), 1)
        self.internet.assert_not_called()
        self.assertIn("is missing", said.getvalue())
        self.internet.side_effect = lambda *_args, **_more: contextlib.nullcontext(io.BytesIO(data))
        with contextlib.redirect_stdout(said):
            self.assertEqual(make_photocraft_zip.main(["--windows", "--runtime", str(self.runtime), "--download", "--out", str(self.tmp / "out")]), 0)
        self.assertEqual([call[0][0].full_url for call in self.internet.call_args_list], [make_photocraft_zip.runtime_pins()[python.name]["url"]])
        self.assertEqual(sorted(p.name for p in self.runtime.iterdir()), sorted(self.names))
        self.assertTrue((self.tmp / "out" / make_photocraft_zip.WINDOWS_ZIP).is_file())
        for args in (["--windows"], ["--runtime", "x"], ["--download"]):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                make_photocraft_zip.main(args)

    def test_a_starter_that_lost_its_line_ends_is_refused(self):
        """cmd loses its place in such a file, and jumps to somewhere else."""
        root = self.tmp / "root"
        (root / "photocraft").mkdir(parents=True)
        starter = root / "photocraft" / make_photocraft_zip.STARTER
        shutil.copy2(ROOT / "photocraft" / starter.name, starter)
        self.assertIn(b"VERSION=1.2.3", make_photocraft_zip.content(starter, "1.2.3"))
        starter.write_bytes(starter.read_bytes().replace(b"\r\n", b"\n"))
        with self.assertRaises(ValueError):
            make_photocraft_zip.content(starter, "1.2.3")


class Pins(unittest.TestCase):
    """photocraft/pins.json is the one list. The starter is a batch file and cannot read it, so it has the same words."""

    STARTER = (ROOT / "photocraft" / make_photocraft_zip.STARTER).read_text(encoding="ascii")

    def setUp(self):
        self.pins = json.loads((ROOT / "photocraft" / "pins.json").read_text(encoding="utf-8"))

    def test_the_starter_has_the_same_ones(self):
        windows = self.pins["windows"]
        for kind in ("amd64", "arm64"):
            block = self.STARTER.split(f"\n:pins_{kind}\n")[1].split("\nexit /b\n")[0]
            says = dict(re.findall(r'^set "(\w+)=(.*)"$', block, re.M))
            for key, name in (("PY", "python"), ("PIL", "pillow")):
                pin = windows[kind][name]
                self.assertEqual((says[f"{key}_URL"], says[f"{key}_SHA"], says[f"{key}_NAME"]),
                                 (pin["url"], pin["sha256"], pin["url"].rsplit("/", 1)[1]))
        self.assertIn(f"roodini-runtime-{windows['python']}-{windows['pillow']}.txt", self.STARTER)
        self.assertIn(f'set "PTH={windows["pth"]}"', self.STARTER)
        self.assertIn(f"python-{windows['python']}-amd64.zip\" set \"KIND=arm64\"", self.STARTER)
        versions = set(re.findall(r"\b3\.\d+\.\d+\b", self.STARTER))
        self.assertEqual(versions, {windows["python"]})  # none of an earlier list is left over

    def test_each_file_has_a_line_of_its_own_with_all_it_needs(self):
        """install.sh reads them line by line."""
        lines = (ROOT / "photocraft" / "pins.json").read_text(encoding="utf-8").splitlines()
        rows = [line for line in lines if '"sha256"' in line]
        self.assertEqual(len(rows), 4 + 8 + len(self.pins["photocraft"]["files"]))
        for row in rows:
            self.assertRegex(row, r'"sha256": "[0-9a-f]{64}"\}')
            self.assertRegex(row, r'"size": \d+')
        for row in (row for row in rows if '"url"' in row):
            self.assertRegex(row, r'^\s+"(python|pillow)": \{"url": "https://(www\.python\.org|files\.pythonhosted\.org|github\.com/astral-sh)/')


if __name__ == "__main__":
    unittest.main()
