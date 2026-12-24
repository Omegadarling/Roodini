"""The folder at the root of a drive: whose it is, and what is said when Windows lets nobody write there."""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from roodini import comfy_setup, computer, engine_removal, setup_plan, supervisor
from roodini.config import ENGINE_FOLDER
from roodini.setup_state import ENGINE
from roodini.shared_files import hold
from tests.setup_world import LAMA, Stage, finished, make_stock


def setUpModule():
    global STOCK, _folder
    _folder = tempfile.TemporaryDirectory()
    STOCK = make_stock(Path(_folder.name) / "stock")


def tearDownModule():
    _folder.cleanup()


def icacls(*words):
    return subprocess.run(["icacls", *map(str, words)], capture_output=True, text=True, creationflags=0x08000000).stdout


@unittest.skipUnless(sys.platform == "win32", "Windows' rights")
class Rights(unittest.TestCase):
    def stage(self, place, **more):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        s = Stage(self, STOCK, self.root, models=[LAMA], **more)
        s.place = self.root / place
        s.comfy = s.place / ENGINE_FOLDER
        s.models = s.comfy / "ComfyUI" / "models"
        s.wish.engine_dir = str(s.place)
        s.wish.save(s.base)
        return s

    def of_another_account(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        icacls(folder, "/inheritance:r", "/grant:r", "*S-1-5-18:(OI)(CI)F")
        self.addCleanup(icacls, folder, "/reset", "/T")

    def what_it_says(self, s, seconds=10):
        began, seen = time.monotonic(), []

        def there(items):
            now = (items[ENGINE].state, items[ENGINE].why, items[ENGINE].detail)
            if not seen or seen[-1] != now:
                seen.append(now)
            return items[ENGINE].state == "failed" or time.monotonic() - began > seconds

        s.until(there, 40)
        return seen[-1]

    def test_folder_of_another_account(self):
        s = self.stage("C/Roodini/ComfyUI")
        self.of_another_account(self.root / "C" / "Roodini")
        self.assertEqual(self.what_it_says(s), ("failed", "unknown", f"Windows does not let Roodini write to {s.place}"))

    def test_folder_that_nobody_may_make(self):
        """The root of a drive, on a computer that somebody else looks after."""
        s = self.stage("C/Roodini/ComfyUI")
        real = Path.mkdir

        def mkdir(path, *a, **k):
            if (self.root / "C") in path.parents:
                raise PermissionError(13, "Access is denied", str(path))
            return real(path, *a, **k)

        with mock.patch.object(Path, "mkdir", mkdir):
            self.assertEqual(self.what_it_says(s), ("failed", "unknown", f"Windows does not let Roodini write to {s.place}"))

    def test_another_roodini_is_still_waited_for(self):
        s = self.stage("engine")
        lock = hold(s.place / supervisor.ENGINE_LOCK)
        s.until(lambda i: i[ENGINE].why == "other")
        lock.close()
        s.until(finished)

    def test_full_drive_is_said(self):
        s = self.stage("engine")
        real, full = Path.mkdir, [True]

        def mkdir(path, *a, **k):
            if full[0] and path == s.place:
                raise OSError(28, "No space left on device")
            return real(path, *a, **k)

        with mock.patch.object(Path, "mkdir", mkdir):
            items = s.until(lambda i: i[ENGINE].state == "waiting")
            self.assertEqual(items[ENGINE].why, "disk")
            full[0] = False
            s.until(finished)

    # whose it is

    def test_the_folder_at_the_root_is_for_this_account(self):
        """The whole way, as at the root of C: this temporary folder hands on to everybody what C: does, and is nobody's home."""
        s = self.stage("C/Roodini/ComfyUI")
        top = self.root / "C"
        top.mkdir()
        icacls(top, "/grant", "*S-1-5-11:(OI)(CI)M")
        with mock.patch.object(Path, "home", lambda: Path("Q:/nobody")):
            s.until(finished)
        (top / "plain").mkdir()
        (top / "plain" / "x.exe").write_text("x")
        self.assertIn("Authenticated Users", icacls(top / "plain" / "x.exe"))
        for path in (top / "Roodini", s.comfy / "python_embeded" / "python.exe", s.models / f"checkpoints/{LAMA}.safetensors"):
            said = icacls(path)
            self.assertTrue(path.exists(), path)
            self.assertNotIn("Authenticated Users", said)
            self.assertNotIn("BUILTIN\\Users", said)
        s.leave()
        gone = engine_removal.take_off(s.place, {f"checkpoints/{LAMA}.safetensors"})
        self.assertEqual((gone.kept, (top / "Roodini").exists()), ("", False))

    def test_not_on_another_drive_and_not_at_home(self):
        with mock.patch.dict(os.environ, {"SYSTEMDRIVE": "Q:"}), tempfile.TemporaryDirectory() as folder:
            comfy_setup.only_mine(Path(folder) / "Roodini" / "ComfyUI")
            self.assertEqual(os.listdir(folder), [])
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(Path, "home", lambda: Path(folder)):
            comfy_setup.only_mine(Path(folder) / "Roodini" / "ComfyUI")
            self.assertEqual(os.listdir(folder), [])

    def test_second_account_gets_one_of_its_own(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            root = folder + "\\"
            self.assertEqual(computer.own_folder(root), "Roodini")
            (Path(folder) / "Roodini").mkdir()
            self.assertEqual(computer.own_folder(root), "Roodini")
            icacls(Path(folder) / "Roodini", "/inheritance:r", "/grant:r", "*S-1-5-18:(OI)(CI)F")
            try:
                self.assertEqual(computer.own_folder(root), "Roodini-2")
            finally:
                icacls(Path(folder) / "Roodini", "/reset")
        c = setup_plan.Drive("C:\\", 400 * setup_plan.GB, True, folder="Roodini-2")
        facts = setup_plan.Facts(home="C:\\Users\\Zoë\\AppData\\Local\\Roodini\\ComfyUI", drives=(c, setup_plan.Drive("D:\\", 9)))
        self.assertEqual([place for _drive, place in setup_plan.places(facts)], ["C:\\Roodini-2\\ComfyUI", "D:\\Roodini\\ComfyUI"])


if __name__ == "__main__":
    unittest.main()
