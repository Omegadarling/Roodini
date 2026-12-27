# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Installing on Linux and macOS (install): PhotoCraft comes with its size and only after a question, a Mac is led to its
page, and the Python that install.sh may bring keeps to itself and goes with Roodini.

No Linux and no Mac is needed: the folders are made up, and the commands are read, not run."""

import contextlib
import hashlib
import io
import os
import sys
import tarfile
import tempfile
import time
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "src" if (ROOT / "src").is_dir() else ROOT
CORE = APP if (APP / "roodini").is_dir() else ROOT.parent / "gimp-roodini"
sys.path[:0] = [str(APP), str(CORE)]

import roodini_photocraft.__main__ as companion  # noqa: E402
from roodini_photocraft import install  # noqa: E402
from roodini_photocraft import photocraft_files as pf  # noqa: E402

from roodini.setup_state import WISH_FILE, Wish  # noqa: E402


class Case(unittest.TestCase):
    SYSTEM = "linux"

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="roodini unix ")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve() / "Jörg"
        self.home.mkdir()
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.enter = stack.enter_context
        self.enter(patch.dict(os.environ, {"HOME": str(self.home), "USERPROFILE": str(self.home),
                                           "XDG_CONFIG_HOME": str(self.home / ".config"), "XDG_DATA_DIRS": str(self.home / "usr")}))
        os.environ.pop("XDG_DATA_HOME", None)
        self.enter(patch.object(install.sys, "platform", self.SYSTEM))
        self.enter(patch.object(install, "refresh_menus"))
        self.said = io.StringIO()
        self.enter(contextlib.redirect_stdout(self.said))
        self.enter(patch.object(sys, "path", sys.path.copy()))

    def terminal(self, answer):
        """Somebody sits in front of it and types ``answer``; None: nobody does."""
        stdin = io.StringIO()
        stdin.isatty = lambda: answer is not None
        self.enter(patch.object(install.sys, "stdin", stdin))
        self.asked = []
        self.enter(patch("builtins.input", lambda question: self.asked.append(question) or answer))


class Linux(Case):
    def setUp(self):
        super().setUp()
        self.enter(patch.object(companion, "find_photocraft", return_value=None))
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w:gz") as tar:
            info = tarfile.TarInfo("photocraft-0.25.0/bin/photocraft")
            info.size, info.mode = 4, 0o755
            tar.addfile(info, io.BytesIO(b"prog"))
        self.archive = archive.getvalue()
        self.release = pf.Release((0, 25, 0), "photocraft-0.25.0-linux-x86_64.tar.gz", "https://example.invalid/", 208_252_657,
                                  hashlib.sha256(self.archive).hexdigest())
        self.enter(patch.object(pf, "newest", lambda: self.release))
        self.loaded = []

        def fetch(release, to, say, **_more):
            self.loaded.append(release.file)
            Path(to, release.file).write_bytes(self.archive)
            say(len(self.archive), len(self.archive))
            return Path(to) / release.file

        self.enter(patch.object(pf, "fetch", fetch))

    @unittest.skipIf(sys.platform == "win32", "a link to the program, which Windows lets no ordinary user make")
    def test_photocraft_comes_along_when_the_person_agrees(self):
        self.terminal("")
        kept = install.share_dir() / install.UPDATE / "previous"  # of an update before this version was installed by hand
        kept.mkdir(parents=True)
        self.assertEqual(install.install(False, False, "/usr/bin/python3"), 0)
        self.assertEqual(self.loaded, [self.release.file])
        self.assertFalse(kept.parent.exists())

    def test_the_question_names_the_size(self):
        self.terminal("n")
        self.assertEqual(install.install(False, False, "/usr/bin/python3"), 1)
        self.assertEqual(self.asked, ["Download PhotoCraft 0.25.0, 199 MB, and install it for you, no admin rights needed? [Y/n] "])
        self.assertEqual(self.loaded, [])
        self.assertIn("Install PhotoCraft (https://github.com/storytold/photocraft/releases), then run this again.", self.said.getvalue())
        self.assertFalse((self.home / ".local").exists())

    def test_nobody_to_ask(self):
        self.terminal(None)
        self.assertEqual(install.install(False, False, "/usr/bin/python3"), 1)
        self.assertEqual(self.loaded, [])

    def test_what_is_loaded_is_unpacked_beside_roodini(self):
        program = install.install_photocraft(self.release)
        self.assertEqual(program, install.share_dir() / "photocraft-0.25.0-linux-x86_64" / "bin" / "photocraft")
        self.assertEqual(program.read_bytes(), b"prog")
        self.assertEqual([path.name for path in install.share_dir().iterdir()], ["photocraft-0.25.0-linux-x86_64"])
        self.assertEqual(install.install_photocraft(self.release), program)  # it is there
        self.assertEqual(self.loaded, [self.release.file])

    def test_a_python_that_knows_no_filters_for_archives(self):
        """Debian 12's, 3.11.2: what the installing page says for Debian leads to it."""
        extractall, known = tarfile.TarFile.extractall, getattr(tarfile, "data_filter", None)
        if known is not None:
            del tarfile.data_filter
            self.addCleanup(setattr, tarfile, "data_filter", known)

        def older(archive, path=".", members=None, *, numeric_owner=False):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)  # this Python asks for a filter
                extractall(archive, path, members, numeric_owner=numeric_owner)

        with patch.object(tarfile.TarFile, "extractall", older):
            self.assertEqual(install.install_photocraft(self.release).read_bytes(), b"prog")

    def test_without_an_answer_it_says_what_to_do(self):
        self.terminal("y")
        for error in (OSError("no such host"), pf.DownloadError("hash", "not the file its publisher lists")):
            with self.subTest(repr(error)), patch.object(pf, "newest", side_effect=error):
                self.assertEqual(install.install(True, False, "/usr/bin/python3"), 1)
                self.assertIn(f"PhotoCraft could not be downloaded: {error}", self.said.getvalue())
                self.assertIn("then run this again.", self.said.getvalue())


class TheirOwnPython(Case):
    """install.sh brings one along where the computer has none with Tk and Pillow."""

    def test_only_a_launcher_that_uses_it_shuts_the_others_out(self):
        app = install.share_dir() / "app"
        own = install.share_dir() / "runtime" / "bin" / "python3"
        for python, shut in ((str(own), True), ("/usr/bin/python3", False)):
            with self.subTest(python):
                command = install.write_command(app, python)
                for path in (command, command.with_name(install.UNINSTALL_COMMAND)):
                    lines = path.read_text(encoding="utf-8").splitlines()
                    self.assertEqual("unset PYTHONHOME" in lines and "export PYTHONNOUSERSITE=1" in lines, shut)
                    self.assertEqual(any("SSL_CERT_FILE" in line for line in lines), shut)
                    self.assertTrue(install._our_command(path))  # so an update may write over it
                    self.assertTrue(lines[-1].startswith(f'exec "{python}" -m roodini_photocraft'))

    def test_it_goes_with_roodini(self):
        share = install.share_dir()
        for name in ("app", "runtime", "downloads", install.UPDATE):
            (share / name).mkdir(parents=True)
            (share / name / "file").write_text("x")
        (share / install.UPDATED).write_text("{}")
        settings = self.home / ".config" / "roodini-photocraft"
        settings.mkdir(parents=True)
        self.assertEqual(install.uninstall(), 0)
        self.assertFalse(share.exists())
        self.assertTrue(settings.exists())

    def test_a_setup_that_was_cut_off_is_forgotten(self):
        """Installed again, Roodini asks again. A finished setup stays among the settings."""
        base = self.home / ".config" / "roodini-photocraft" / "roodini"
        for finished in (0.0, time.time()):
            with self.subTest(finished=bool(finished)):
                (install.share_dir() / "app").mkdir(parents=True)
                (base / "tasks").mkdir(parents=True, exist_ok=True)
                wish = Wish()
                wish.made, wish.finished = time.time(), finished
                wish.save(base)
                (base / "tasks" / "1-engine.json").write_text('{"id": "1-engine", "type": "setup_comfy", "plan": true}')
                self.assertEqual(install.uninstall(), 0)
                self.assertEqual((base / WISH_FILE).exists(), bool(finished))
                self.assertEqual([path.name for path in (base / "tasks").iterdir()], ["1-engine.json"] if finished else [])


class Mac(Case):
    SYSTEM = "darwin"

    def test_photocraft_is_got_from_its_own_page(self):
        for answer, opened in ((None, 0), ("", 1)):
            self.terminal(answer)
            with patch.object(companion, "find_photocraft", return_value=None), patch.object(install.webbrowser, "open") as browser:
                self.assertEqual(install.install(False, False, "/usr/bin/python3"), 1)
            self.assertEqual(browser.call_count, opened)
        self.assertIn(f"Get it from its own page, {pf.PAGE}, drag it into Applications, and run this again.", self.said.getvalue())
        self.assertFalse((self.home / "Applications").exists())

    def test_its_apps_and_its_own_python(self):
        own = install.mac_home() / "runtime" / "bin" / "python3"
        own.parent.mkdir(parents=True)
        own.write_text("")
        kept = install.mac_home() / install.UPDATE / "previous"  # of an update before this version was installed by hand
        kept.mkdir(parents=True)
        with patch.object(companion, "find_photocraft", return_value=["/Applications/PhotoCraft.app/Contents/MacOS/PhotoCraft"]):
            self.assertEqual(install.install(False, False, str(own)), 0)
        self.assertFalse(kept.parent.exists())
        for bundle in (install.mac_app(), install.mac_uninstall_app()):
            program = install._mac_executable(bundle).read_text(encoding="utf-8")
            self.assertIn("unset PYTHONHOME\nexport PYTHONNOUSERSITE=1\n", program)
            self.assertNotIn("SSL_CERT_FILE", program)
        self.assertEqual(install.uninstall_mac(), 0)
        self.assertEqual(list((self.home / "Applications").iterdir()), [])
        self.assertFalse((install.mac_home() / "runtime").exists())


if __name__ == "__main__":
    unittest.main()
