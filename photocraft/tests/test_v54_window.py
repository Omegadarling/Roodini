"""The window before PhotoCraft, the installer and the uninstaller: what they must leave alone, say, or take away again."""
import ctypes
import json
import os
import sys
import threading
import time
import unittest
import zipfile
from ctypes import wintypes
from pathlib import Path
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).parent)]
from roodini_photocraft import photocraft_files as _pf  # noqa: E402

REAL_UNPACK, REAL_NEWEST, REAL_FETCH = _pf.unpack_portable, _pf.newest, _pf.fetch
import test_first_window as tfw  # noqa: E402
import test_install_unix as tiu  # noqa: E402
import test_install_windows as tiw  # noqa: E402
from roodini_photocraft import own_engine  # noqa: E402
from test_first_window import companion, fw, install, pf  # noqa: E402

from roodini import downloads  # noqa: E402

Window, Removes, Unix = tfw.Case, tiw.Uninstalls, tiu.Case
for module in (tfw, tiw, tiu):
    for name in [n for n, v in vars(module).items() if isinstance(v, type) and issubclass(v, unittest.TestCase)]:
        delattr(module, name)


def without_tests(case):  # only what it sets up
    return type(case.__name__, (case,), {n: None for n in dir(case) if n.startswith("test_")})


Removes = without_tests(Removes)


def nobody_may_open(path):
    k = ctypes.WinDLL("kernel32")
    k.CreateFileW.restype = wintypes.HANDLE
    handle = k.CreateFileW(str(path), 0x80000000, 0, None, 3, 0, None)
    assert handle not in (None, 0, wintypes.HANDLE(-1).value)
    return lambda: k.CloseHandle(wintypes.HANDLE(handle))


class OpenFill(Window):
    NAMES = ("bar.json", "cloud-services.json", "ratings.jsonl", "openfill/config.json")

    def old(self):
        old = self.roaming / "OpenFill for PhotoCraft"
        (old / "openfill").mkdir(parents=True)
        for name in self.NAMES:
            (old / name).write_text("{}", encoding="utf-8")
        return old

    def test_settings_whose_copy_failed_stay(self):
        old = self.old()
        for why in ("held", "full"):
            with self.subTest(why):
                let_go = nobody_may_open(old / "ratings.jsonl") if why == "held" else lambda: None
                full = patch.object(fw.profiles, "_copy_checked", side_effect=OSError(28, "No space left on device")) if why == "full" else None
                if full:
                    full.start()
                try:
                    window = self.open()
                    self.screen(window, "plan")
                    self.assertEqual(window.profile, old)
                    window.close()
                    self.ends(window)
                finally:
                    let_go()
                    if full:
                        full.stop()
                window.finish()
                self.assertEqual([name for name in self.NAMES if not (old / name).is_file()], [])

    def test_settings_whose_copy_worked_stay_too(self):
        old = self.old()
        window = self.open()
        self.screen(window, "plan")
        self.assertEqual(window.profile, self.profile)
        window.close()
        self.ends(window)
        window.finish()
        self.assertEqual(([name for name in self.NAMES if not (old / name).is_file()], self.profile.exists()), ([], False))


class Scanner(Window):
    def test_it_is_told_and_not_loaded_for_ever(self):
        for code in ("scanner", "write"):
            with self.subTest(code):
                loads = []

                def fetch(_release, _to, _say, cancel=None, code=code, loads=loads, **_more):
                    loads.append(1)
                    raise pf.DownloadError(code, "x.part was taken away as soon as it was here, most likely by a virus scanner")

                self.system(patch.object(pf, "fetch", fetch))
                window = self.open()
                self.screen(window, "plan" if code == "scanner" else "pc_failed")
                window.act("start" if code == "scanner" else "again")
                view = self.screen(window, "pc_failed")
                time.sleep(0.5)
                self.assertIn("virus scanner", view.details)
                self.assertLessEqual(len(loads), 2)
                window.close()
                self.ends(window)


class Portable(Window):
    def test_refused_copy_leaves_the_one_that_was_there(self):
        self.system(patch.object(pf, "unpack_portable", REAL_UNPACK))
        old = pf.own_folder()
        (old / "PhotoCraftData").mkdir(parents=True)
        for name, text in (("photocraft.exe", "old"), ("portable.txt", ""), ("PhotoCraftData/brushes.json", "mine")):
            (old / name).write_text(text, encoding="utf-8")
        for inside in ("", "photocraft-0.25.0-windows-x64/"):
            for signer, shown_then, exe in (("Somebody Else Inc", ["pc_signer"], "old"), (pf.SIGNER, [], "new")):
                with self.subTest(signer, inside=inside):
                    (old / "photocraft.exe").write_text("old", encoding="utf-8")
                    archive = self.where / "downloads" / "photocraft-0.25.0-windows-x64-portable.zip"
                    archive.parent.mkdir(parents=True, exist_ok=True)
                    with zipfile.ZipFile(archive, "w") as z:
                        z.writestr(inside + "photocraft.exe", "new")
                        z.writestr(inside + "portable.txt", "")
                    window = fw.Before("", make_app=self.app, make_setup=lambda app, profile: tfw.FakeSetup(app, profile))
                    self.windows.append(window)
                    shown = []
                    window._stopped = lambda key, *_a, shown=shown, **_k: shown.append(key)
                    self.signer = signer
                    window._put_in(archive, False)
                    self.assertEqual((shown, (old / "photocraft.exe").read_text(), (old / "PhotoCraftData" / "brushes.json").read_text()),
                                     (shown_then, exe, "mine"))
                    self.assertFalse(old.with_name(old.name + ".new").exists())

    def test_one_that_a_scanner_takes_leaves_the_one_that_was_there(self):
        old = pf.own_folder()
        old.mkdir(parents=True)
        (old / "photocraft.exe").write_text("old", encoding="utf-8")
        archive = self.where / "x-portable.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("photocraft.exe", "new")

        def theirs(program):
            program.unlink()
            raise OSError("gone again")

        with self.assertRaises(OSError):
            REAL_UNPACK(archive, old, theirs)
        self.assertEqual((old / "photocraft.exe").read_text(), "old")
        self.assertFalse(old.with_name(old.name + ".new").exists())


class Leftovers(Window):
    def unzipped(self):
        (self.where / "setup" / "files").mkdir(parents=True)
        (self.where / "setup" / "files" / "x").write_text("x", encoding="utf-8")

    def test_the_unzipped_download_goes_when_photocrafts_roodini_takes_over(self):
        self.installed()
        self.put(self.mine)
        self.finished_wish()
        self.unzipped()

        def begin():  # it answers, and has asked for the setup before this window looks again
            self.running = {"pid": 1}
            return tfw.Companion(self)

        self.starts = [begin]
        window = self.open()
        self.comes(lambda: "open" in self.done)
        window._asked.set()
        self.ends(window)
        window.handed_over = True
        window.finish()
        self.comes(lambda: not (self.where / "setup").exists())

    def test_it_stays_under_a_second_window_of_the_download(self):
        self.installed()
        self.unzipped()
        window = self.open()
        self.comes(lambda: tfw.FakeSetup.made and tfw.FakeSetup.made[-1].host.ours)
        window._asked.set()
        self.ends(window)
        self.assertTrue(window.handed_over)
        window.finish()
        time.sleep(1.0)
        self.assertTrue((self.where / "setup" / "files" / "x").exists())


class WithoutPillow(Window):
    def test_the_window_that_says_pillow_is_refused_can_close(self):
        """Smart App Control: whatever needs Pillow cannot be loaded, also at the end."""
        hidden = {name: None for name in list(sys.modules) if name == "PIL" or name.startswith("PIL.")}
        gone = [name for name in sys.modules if name in ("roodini_photocraft.__main__", "roodini_photocraft.bridge")]
        with patch.dict(sys.modules, hidden):
            for name in gone:
                del sys.modules[name]
            with patch.object(fw, "Window") as window:
                self.assertEqual(fw._say_refused("sac", "PIL._imaging"), 1)
            window.assert_called_once()


class Declined(Window):
    def brought(self):
        for name in ("setup", "runtime"):
            (self.where / name).mkdir(parents=True, exist_ok=True)
            (self.where / name / "x").write_text("x", encoding="utf-8")

    def left(self):
        time.sleep(0.2)
        return sorted(name for name in ("setup", "runtime") if (self.where / name).exists())

    def test_an_update_that_was_declined_leaves_nothing_of_the_download(self):
        for version, runs_with_it in (("0.53.0", False), ("0.54.0", True)):
            with self.subTest(version), patch.object(fw, "__version__", "0.99.0"):
                self.installed(version)
                self.put(self.mine)
                if runs_with_it:
                    (self.where / "app" / install.SETUP_BOOT).write_text("", encoding="utf-8")
                self.brought()
                window = self.open()
                self.screen(window, "update")
                window.close()
                self.ends(window)
                window.finish()
                self.assertEqual(self.left(), ["runtime"] if runs_with_it else [])
                self.assertEqual(install.installed_version(self.where / "app"), version)

    def test_an_update_that_failed_keeps_the_python_the_installed_one_runs_with(self):
        """The real lay_down takes the last mark of the installed copy away before it copies. The drive is full, the person gives
        up: the icon must still open what was there."""
        for closes in ("after the failure", "and opens the download again, and closes it at the question"):
            with self.subTest(closes), patch.object(fw, "__version__", "0.99.0"):
                self.installed("0.54.0")
                self.put(self.mine)
                app = self.where / "app"
                (app / install.SETUP_BOOT).write_text("", encoding="utf-8")
                (app / install.LAID_DOWN).write_text(install.LAID_DOWN_TEXT, encoding="utf-8")
                self.brought()

                def lay_down(_python, shared_desktop=False, app=app):
                    (app / install.LAID_DOWN).unlink(missing_ok=True)  # as in install.lay_down
                    raise OSError(28, "No space left on device")

                self.running = None
                with patch.object(install, "lay_down", lay_down):
                    window = self.open()
                    self.screen(window, "update")
                    window.act("start")
                    self.assertIn("is full", self.screen(window, "copy").lines[0])
                    window.close()
                    self.ends(window)
                    window.finish()
                if "again" in closes:
                    window = self.open()
                    self.screen(window, "update")
                    window.close()
                    self.ends(window)
                    window.finish()
                self.assertIn("runtime", self.left())

    def test_what_was_loaded_after_yes_stays(self):
        self.brought()
        window = self.open()
        self.screen(window, "plan")
        window.answered = True
        window.close()
        self.ends(window)
        window.finish()
        self.assertEqual(self.left(), ["runtime", "setup"])


class Older(Window):
    def app(self, profile):
        return fw.make_app(profile)

    def test_newer_setup_is_only_looked_at(self):
        self.installed("99.0.0")
        self.put(self.mine)
        base = self.profile / "roodini"
        base.mkdir(parents=True, exist_ok=True)
        newer = {"version": 2, "made": 1000.0, "way": "here", "engine_dir": str(self.local / "Roodini/ComfyUI"), "build": "nvidia",
                 "models": ["lama-big", "upscale-of-99"], "schedule": {"night": True}}
        (base / "setup.json").write_text(json.dumps(newer), encoding="utf-8")
        for press in ("", "photocraft"):
            window = self.open(make_setup=fw.make_setup)
            self.screen(window, "older")
            time.sleep(1)
            window.act(press) if press else window.close()
            self.ends(window)
            window.finish()
            self.assertEqual(json.loads((base / "setup.json").read_text("utf-8")), newer)
        self.assertEqual(self.done, ["open alone"])


class InATerminal(Removes):
    def test_it_asks_to_close_photocraft_first(self):
        self.full_install()
        before = sorted(p.as_posix() for p in self.app.rglob("*"))
        with patch.object(own_engine, "photocraft_is_open", return_value=True), patch.object(companion, "find_photocraft", return_value=["x"]):
            for words in (["--uninstall"], []):
                self.said.truncate(0)
                self.said.seek(0)
                self.assertEqual(install.main(words), 1, words)
                self.assertEqual(self.said.getvalue().strip(), "PhotoCraft is open with Roodini. Please close it first, then run this again.")
        self.assertEqual(sorted(p.as_posix() for p in self.app.rglob("*")), before)


class Linux(Unix):
    SYSTEM = "linux"

    def test_it_asks_to_close_photocraft_first(self):
        app = (install.share_dir() if self.SYSTEM == "linux" else install.mac_home()) / "app"
        app.mkdir(parents=True)
        (app / "old").write_text("x")
        with patch.object(own_engine, "photocraft_is_open", return_value=True), patch.object(companion, "find_photocraft", return_value=["/x/photocraft"]):
            for words in ([], ["--uninstall"]):
                self.said.truncate(0)
                self.said.seek(0)
                self.assertEqual(install.main(words), 1, words)
                self.assertIn("PhotoCraft is open with Roodini. Please close it first", self.said.getvalue())
                self.assertEqual([p.name for p in app.iterdir()], ["old"])


class Mac(Linux):
    SYSTEM = "darwin"


class LinuxSaysWhy(Unix):
    def test_each_reason_once(self):
        release = pf.Release((0, 25, 0), "photocraft-0.25.0-linux-x86_64.tar.gz", "https://example.invalid/", 1, "0" * 64)

        def fetch(_release, _to, _say, waiting=None, **_more):
            for why in ("network", "network", "network", "disk", "", "network"):
                waiting(why=why, until=0, have=1, host="x", detail="", need=0)
            raise pf.DownloadError("hash", "stop")

        with patch.object(pf, "fetch", fetch), self.assertRaises(pf.DownloadError):
            install.install_photocraft(release)
        said = [line.strip() for line in self.said.getvalue().splitlines() if "by itself" in line]
        self.assertEqual(said, ["No connection. It goes on by itself. Ctrl+C ends it; what is here is kept.",
                                "The drive is full. It goes on by itself. Ctrl+C ends it; what is here is kept.",
                                "No connection. It goes on by itself. Ctrl+C ends it; what is here is kept."])


class Twice(Removes):
    def test_second_click_while_the_first_one_deletes(self):
        self.full_install()
        self.make_engine()
        going, on = threading.Event(), threading.Event()
        real = own_engine.remove

        def slow(*a):
            going.set()
            on.wait(30)
            return real(*a)

        with patch.object(own_engine, "remove", slow), patch.object(own_engine, "stop_setup", lambda real=own_engine.stop_setup: real(0.3)):
            self.answers = [6, 6]
            first = threading.Thread(target=install.uninstall_windows_dialog)
            first.start()
            self.assertTrue(going.wait(30))
            self.assertIn("a message says when it is done", self.asked[-1][1])
            self.answers = [6]
            install.uninstall_windows_dialog()
            said = self.asked[-1][1]
            on.set()
            first.join(60)
        self.assertIn("or removed", said)


class Size(unittest.TestCase):
    def test_the_large_files_are_counted_first(self):
        import shutil
        import tempfile

        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        engine = root / "ComfyUI"
        inner = engine / "ComfyUI_windows_portable"
        for i in range(400):
            (inner / "python_embeded" / f"d{i}").mkdir(parents=True)
            (inner / "python_embeded" / f"d{i}" / "a.py").write_text("x")
        big, mine = inner / "ComfyUI/models/inpaint/big-lama.pt", inner / "ComfyUI/models/checkpoints/mine.safetensors"
        for file, size in ((big, 3 * 1024**3), (mine, 1024**3)):
            file.parent.mkdir(parents=True)
            with open(file, "wb") as f:
                f.truncate(size)
        real = os.scandir

        def slow(place):
            time.sleep(0.012)  # a hard disk
            return real(place)

        quick = own_engine.size(engine, {"inpaint/big-lama.pt"}, 60.0)
        self.assertEqual(quick, 3 * 1024**3 + 400)  # each once, and not hers
        with patch.object(own_engine.os, "scandir", slow):
            self.assertGreaterEqual(own_engine.size(engine, {"inpaint/big-lama.pt"}, 2.0), 3 * 1024**3)


class TheWay(unittest.TestCase):
    """PhotoCraft's page is asked on the way that the patient download has found: here through a proxy that only Windows can name."""

    def test_the_question_goes_through_the_proxy_that_was_found(self):
        import http.server

        asked = []

        class Proxy(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                asked.append((self.command, self.path))
                self.send_response(302 if self.path.endswith("latest") else 200)
                self.send_header("Location", "http://nowhere.invalid/photocraft/releases/tag/v0.25.0")
                self.send_header("Content-Length", "0")
                self.end_headers()

            do_HEAD = do_GET  # noqa: N815

        proxy = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Proxy)
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        self.addCleanup(proxy.server_close)
        self.addCleanup(proxy.shutdown)
        page = "http://nowhere.invalid/photocraft/releases/latest"
        with patch.dict(downloads._WAYS, clear=True):
            downloads._Way.to(page).proxy = f"http://127.0.0.1:{proxy.server_address[1]}"
            status, headers, _body = pf._ask(page, follow=False)
            self.assertEqual((status, headers["Location"].rsplit("/", 1)[-1]), (302, "v0.25.0"))
            self.assertEqual(pf._ask(page + "/x.msi", head=True)[0], 200)
        self.assertEqual(asked, [("GET", page), ("HEAD", page + "/x.msi")])

    def test_and_past_a_companys_certificate(self):
        seen = []

        def build(*handlers):
            seen.append(handlers)
            raise OSError("enough")

        with patch.dict(downloads._WAYS, clear=True), patch.object(downloads, "build_opener", build):
            downloads._Way.to("https://github.com/x").lenient = True
            with self.assertRaises(OSError):
                pf._ask("https://github.com/x", follow=False)
        context = next(h._checked for h in seen[0] if isinstance(h, downloads._Https))
        self.assertFalse(context.verify_flags & __import__("ssl").VERIFY_X509_STRICT)
        self.assertTrue(context.check_hostname)
        self.assertIn(pf._Stay, seen[0])


if __name__ == "__main__":
    unittest.main()
