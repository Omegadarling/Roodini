# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The one file to click in the Windows download, "Install Roodini for PhotoCraft.cmd": it brings Roodini's own Python
and opens the setup window, also inside the zip, without a line, while Roodini runs, and twice at once.

It runs for real, on a made-up computer: python.org's zip and Pillow's wheel are stand-ins made of the Python that runs
these tests, a server on 127.0.0.1 serves them, and every folder of the user is in a temporary one whose name has spaces,
signs that cmd minds, and a letter that Windows' tar.exe cannot follow where the code page has none for it. Nothing comes from
the internet, and nothing outside that folder is changed."""

import contextlib
import hashlib
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "src" if (ROOT / "src").is_dir() else ROOT
CORE = APP if (APP / "roodini").is_dir() else ROOT.parent / "gimp-roodini"
sys.path[:0] = [str(APP), str(CORE)]

from roodini.supervisor import pid_alive  # noqa: E402

SCRIPT = "Install Roodini for PhotoCraft.cmd"
SETUP = "Roodini setup.pyw"
VERSION = "9.8.7"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BASE = Path(sys.base_prefix)
LEFT_OUT = ("Doc/page.html", "Lib/idlelib/idle.py", "Lib/site-packages/pip/__init__.py", "Lib/ensurepip/__init__.py",
            "tcl/nmake/helper.exe", "libs/python.lib")
# The window's stand-in: it writes down what it was started with, each into a file of its own.
WINDOW = '''
import json, os, sys, tkinter
from pathlib import Path
import PIL
tcl = tkinter.Tcl()
row = {"pid": os.getpid(), "exe": sys.executable, "path": sys.path, "isolated": sys.flags.isolated, "args": sys.argv[1:], "here": __file__,
       "tcl": tcl.eval("info library"), "pillow": PIL.__file__, "cwd": os.getcwd()}
del tcl
file = Path(os.environ["LOCALAPPDATA"]) / f"started-{os.getpid()}.json"
file.with_suffix(".tmp").write_text(json.dumps(row), encoding="utf-8")
file.with_suffix(".tmp").replace(file)
'''
INSTALLER = '''
import json, os, sys
from pathlib import Path


def main(args):
    with open(Path(os.environ["LOCALAPPDATA"]) / "installed.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps([sys.executable, args]) + "\\n")
    return 0
'''


def _can():
    return (sys.platform == "win32" and (BASE / "DLLs" / "_tkinter.pyd").is_file() and (BASE / "tcl").is_dir()
            and (Path(os.environ["SYSTEMROOT"]) / "System32" / "tar.exe").is_file())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Server(http.server.ThreadingHTTPServer):
    """Serves the files of a folder with ranges, and writes down what was asked for."""

    daemon_threads = True

    def __init__(self, folder):
        self.folder, self.asked, self.cut = folder, [], {}
        super().__init__(("127.0.0.1", 0), Answers)
        threading.Thread(target=self.serve_forever, args=(0.05,), daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_port}/"

    def handle_error(self, *_args):
        pass  # curl hung up


class Answers(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        name, wanted = self.path.strip("/"), self.headers.get("Range")
        self.server.asked.append((name, wanted))
        file = self.server.folder / name
        if not file.is_file():
            return self.send_error(404)
        data = file.read_bytes()
        start = int(wanted.split("=")[1].split("-")[0]) if wanted else 0
        if start >= len(data) > 0:
            return self.send_error(416)
        self.send_response(206 if wanted else 200)
        if wanted:
            self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
        self.send_header("Content-Length", str(len(data) - start))
        self.end_headers()
        self.wfile.write(data[start:][:self.server.cut.pop(name, None)])
        self.close_connection = True


@unittest.skipUnless(_can(), "Windows with tar.exe, and a Python with Tk to make the stand-ins from")
class Starter(unittest.TestCase):
    USER = "Łucja O'N & S! (1%)"

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="roodini starter ", ignore_cleanup_errors=True)
        cls.addClassCleanup(temp.cleanup)
        cls.made = Path(temp.name)
        text = (APP / SCRIPT).read_bytes()
        assert text.count(b"\n") == text.count(b"\r\n"), "cmd loses its place in a file without them"
        cls.text = text.decode("ascii").replace("\r\n", "\n")
        pins = dict(re.findall(r'^set "((?:PY|PIL)_NAME)=(.+-amd64\.zip|.+-win_amd64\.whl)"$', cls.text, re.M))
        cls.python, cls.wheel = cls.made / pins["PY_NAME"], cls.made / pins["PIL_NAME"]
        with zipfile.ZipFile(cls.python, "w") as z:
            for file in sorted(BASE.rglob("*")):
                parts = file.relative_to(BASE).parts
                if (parts[0] in ("DLLs", "Lib", "tcl", "python.exe", "pythonw.exe") or (len(parts) == 1 and file.suffix == ".dll")
                        ) and file.is_file() and not {"__pycache__", "site-packages"} & set(parts) and parts[:2] != ("Lib", "test"):
                    z.write(file, "/".join(parts))
            for name in LEFT_OUT:
                if name not in z.NameToInfo:
                    z.writestr(name, "not needed")
        import PIL

        with zipfile.ZipFile(cls.wheel, "w") as z:
            for file in sorted(Path(PIL.__path__[0]).rglob("*")):
                if file.is_file() and "__pycache__" not in file.parts:
                    z.write(file, "PIL/" + file.relative_to(PIL.__path__[0]).as_posix())
        cls.sums = {cls.python.name: digest(cls.python), cls.wheel.name: digest(cls.wheel)}

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="roodini ", ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / self.USER
        self.local, self.roaming = self.root / "Local", self.root / "Roaming"
        self.tools, self.files = self.root / "tools", self.root / "server"
        for folder in (self.local, self.roaming, self.tools, self.files / "ours"):
            folder.mkdir(parents=True)
        self.home = self.local / "Roodini for PhotoCraft"
        self.runtime = self.home / "runtime"
        self.profile = self.roaming / "Roodini for PhotoCraft"
        self.server = Server(self.files)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        (self.tools / "reg.cmd").write_text('@if "%~3"=="/v" type "%~dp0reg.txt" 2>nul\n', encoding="ascii")
        # Somebody else's packages, which a Python that is not closed off would load.
        self.foreign = self.root / "foreign"
        (self.foreign / "PIL").mkdir(parents=True)
        for file in (self.foreign / "PIL" / "__init__.py", self.foreign / "tkinter.py"):
            file.write_text("raise RuntimeError('of another program')", encoding="utf-8")
        self.running = []
        self.addCleanup(self._end)

    def _end(self):
        for process in self.running:
            process.kill()
            process.wait()

    def script(self, version=VERSION, sums=None, url=None):
        """The real starter with the stand-ins' checksums; its addresses lead to the server on this computer."""
        text = self.text.replace('set "VERSION="', f'set "VERSION={version}"')
        for name, there in self.sums.items():
            real = re.search(rf'^set "(?:PY|PIL)_NAME={re.escape(name)}"\nset ".+"\nset "(?:PY|PIL)_SHA=(\w+)"$', text, re.M)
            text = text.replace(real[1], (sums or {}).get(name, there))
        url = url or self.server.url
        text = re.sub(r"https://(?:www\.python\.org|files\.pythonhosted\.org)/[^\s\"]+/", lambda _m: url, text)
        text = text.replace("https://github.com/Omegadarling/Roodini/releases/download/photocraft-v%VERSION%/", url + "ours/")
        text = text.replace(' --proto "=https"', "")
        text = text.replace("python313._pth", "python{}{}._pth".format(*sys.version_info))
        self.assertNotIn("https:", text)
        return text

    def download(self, name="Roodini", beside=True, text=None, windows=True):
        """An unzipped download; the starter in it. ``beside``: the two files of Roodini's Python are in it."""
        folder = self.root / name
        files = folder / "files" if windows else folder
        (files / "roodini_photocraft").mkdir(parents=True)
        (files / "roodini_photocraft" / "__init__.py").write_text("", encoding="utf-8")
        (files / "roodini_photocraft" / "install.py").write_text(INSTALLER, encoding="utf-8")
        (files / SETUP).write_text(WINDOW, encoding="utf-8")
        if beside:
            (files / "runtime").mkdir()
            for file in (self.python, self.wheel):
                shutil.copy2(file, files / "runtime")
        return self.write(folder / SCRIPT, text or self.script())

    @staticmethod
    def write(path, text):
        path.write_bytes(text.replace("\n", "\r\n").encode("ascii"))
        return path

    def serve(self, *names, folder=""):
        for file in (self.python, self.wheel):
            if not names or file.name in names:
                shutil.copy2(file, self.files / folder)

    def environment(self, **more):
        env = {key: value for key, value in os.environ.items() if key.upper() in (
            "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATHEXT", "TEMP", "TMP")}
        env.update({
            "PATH": os.pathsep.join([str(self.tools), str(Path(os.environ["SYSTEMROOT"]) / "System32")]),
            "USERPROFILE": str(self.root), "LOCALAPPDATA": str(self.local), "APPDATA": str(self.roaming),
            "ProgramFiles": str(self.root / "Program Files"), "ProgramFiles(x86)": str(self.root / "Program Files (x86)"),
            "PROCESSOR_ARCHITECTURE": "AMD64", "PYTHONPATH": str(self.foreign), "PYTHONHOME": str(self.foreign), **more})
        return {key: value for key, value in env.items() if value is not None}

    def begin(self, script, *args, **env):
        """Start it as Explorer does for a double-click."""
        return subprocess.Popen(f'cmd /d /s /c ""{script}" {subprocess.list2cmdline(args)}"', env=self.environment(**env),
                                cwd=Path(script).parent, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, creationflags=NO_WINDOW)

    def open(self, script, *args, **env):
        """(exit code, what the black window said)."""
        self.server.asked.clear()
        process = self.begin(script, *args, **env)
        try:
            out, _ = process.communicate(timeout=240)
        finally:
            process.kill()
        return process.returncode, out.decode("oem", "replace")

    def windows(self, number=1):
        """What the setup windows that opened were started with. It waits for ``number`` of them."""
        end = time.monotonic() + 120
        while time.monotonic() < end:
            files = list(self.local.glob("started-*.json"))
            if len(files) >= number:
                rows = [json.loads(file.read_text(encoding="utf-8")) for file in files]
                for file in files:
                    file.unlink()
                while any(pid_alive(row["pid"]) for row in rows) and time.monotonic() < end:
                    time.sleep(0.05)
                return rows
            time.sleep(0.05)
        self.fail("no window")

    def assert_opens(self, script, *args, **env):
        code, out = self.open(script, *args, **env)
        self.assertEqual(code, 0, out)
        return self.windows()[0], out

    def sends_home(self, script):
        """It opens (``assert_opens``). True when it asked the one that loads the AI to go home meanwhile: only for that one
        it waits up to twenty rounds instead of three."""
        note, seen, over = self.profile / "roodini" / "tasks" / "quit", threading.Event(), threading.Event()

        def look():
            while not over.wait(0.01):
                if note.exists():
                    seen.set()

        watcher = threading.Thread(target=look, daemon=True)
        watcher.start()
        try:
            self.assert_opens(script)
        finally:
            over.set()
            watcher.join()
        return seen.is_set()

    def assert_says(self, sentence, script, *args, **env):
        code, out = self.open(script, *args, **env)
        self.assertEqual(code, 1, out)
        said = " ".join(out.split())
        self.assertIn(sentence, said)
        self.assertTrue(said.endswith("Press any key to close this window."), said)
        self.assertEqual(list(self.local.glob("started-*")), [])
        return said

    def tidy(self):
        """What lies in Roodini's folder."""
        return sorted(path.name for path in self.home.iterdir()) if self.home.is_dir() else []

    @contextlib.contextmanager
    def scanner(self, seconds):
        """A virus scanner that looks at one of the new files for so long, from the moment it is there."""
        over, seen = threading.Event(), []

        def look():
            while not over.wait(0.005):
                for file in (self.home / "runtime.new").glob("DLLs/_tkinter.pyd"):
                    with contextlib.suppress(OSError), open(file, "rb"):
                        seen.append(file)
                        over.wait(seconds)
                        return

        watcher = threading.Thread(target=look, daemon=True)
        watcher.start()
        try:
            yield
        finally:
            over.set()
            watcher.join()
        self.assertTrue(seen)

    def hold(self, code, *args):
        """A program that runs from Roodini's Python."""
        process = subprocess.Popen([str(self.runtime / "pythonw.exe"), "-c", code, *map(str, args)], creationflags=NO_WINDOW,
                                   env=self.environment(PYTHONPATH=None, PYTHONHOME=None))
        self.running.append(process)
        time.sleep(1.0)
        self.assertIsNone(process.poll())
        return process

    # its own Python ------------------------------------------------------------------------------------------------------

    def test_from_the_windows_download_nothing_is_loaded(self):
        script = self.download()
        window, out = self.assert_opens(script)
        self.assertEqual(out.split("\r\n")[0], "Roodini is getting ready. A window opens in a few seconds.")
        self.assertEqual(len(out.split("\r\n")), 2, out)
        self.assertEqual(self.server.asked, [])
        self.assertEqual(self.tidy(), ["runtime"])
        self.assertEqual(Path(window["exe"]), self.runtime / "pythonw.exe")
        self.assertEqual(Path(window["here"]), script.parent / "files" / SETUP)
        self.assertEqual((window["isolated"], window["args"]), (1, []))
        for path in (*window["path"], window["tcl"], window["pillow"]):
            self.assertTrue(Path(path).is_relative_to(self.runtime), path)
        # Its folder may be deleted while the window is open.
        self.assertFalse(Path(window["cwd"]).is_relative_to(self.root))
        for name in LEFT_OUT:
            self.assertFalse((self.runtime / name).exists(), name)
        self.assertTrue((self.runtime / "DLLs" / "_tkinter.pyd").is_file())

        mark = next(self.runtime.glob("roodini-runtime-*.txt"))
        made = mark.stat().st_mtime_ns
        self.assert_opens(script)  # again: it is there, and is not made anew
        self.assertEqual(mark.stat().st_mtime_ns, made)

        (self.runtime / "DLLs" / "_tkinter.pyd").unlink()  # a virus scanner took it
        self.assert_opens(script)
        self.assertTrue((self.runtime / "DLLs" / "_tkinter.pyd").is_file())
        self.assertEqual(self.tidy(), ["runtime"])

    def test_a_pillow_that_windows_refuses_is_for_the_window_to_explain(self):
        """Smart App Control may refuse Pillow's files. A Python made anew would be refused again, without a word."""
        script = self.download()
        self.assert_opens(script)
        for file in (self.runtime / "Lib" / "site-packages" / "PIL").glob("_imaging.*.pyd"):
            file.write_bytes(b"refused")
        mark = next(self.runtime.glob("roodini-runtime-*.txt"))
        made = mark.stat().st_mtime_ns
        self.assert_opens(script)
        self.assertEqual(mark.stat().st_mtime_ns, made)

    def user(self, name):
        """Another user of this computer."""
        self.root = self.root.parent / name
        self.local, self.roaming = self.root / "Local", self.root / "Roaming"
        for folder in (self.local, self.roaming):
            folder.mkdir(parents=True)
        self.home = self.local / "Roodini for PhotoCraft"
        self.runtime = self.home / "runtime"

    def test_people_of_every_name(self):
        for name in ("Rosa", "Иван 日本"):
            with self.subTest(name):
                self.user(name)
                window, _out = self.assert_opens(self.download())
                self.assertEqual(Path(window["exe"]), self.runtime / "pythonw.exe")
                self.assertTrue(Path(window["tcl"]).is_relative_to(self.runtime))

    def test_a_tar_that_takes_no_file_from_its_input(self):
        """Then it gets the file's name, which does for every name this Windows has the letters for."""
        self.user("Rosa (1)")
        self.zipped(self.root / "Downloads")
        old = [("tar.exe\" -xf - ", "tar.exe\" -xf no-such-file "), ("tar.exe\" -tf - ", "tar.exe\" -tf no-such-file ")]
        script = self.alone()
        text = script.read_bytes().decode("ascii").replace("\r\n", "\n")
        for new, before in old:
            self.assertEqual(text.count(new), 1)
            text = text.replace(new, before)
        window, _out = self.assert_opens(self.write(script, text))
        self.assertEqual(Path(window["here"]), self.home / "setup" / "files" / SETUP)

    def test_a_scanner_that_holds_a_new_file(self):
        """Then the new folder cannot get its name yet. Nobody has PhotoCraft open, so nobody is told to close it."""
        script = self.download()
        with self.scanner(4.0):
            self.assert_opens(script)
        self.assertEqual(self.tidy(), ["runtime"])
        shutil.rmtree(self.runtime)
        script = self.download("two", text=self.script().replace("set /a TRY=60", "set /a TRY=2"))
        with self.scanner(60.0):  # it never lets go
            said = self.assert_says("Another program is holding Roodini's new files, most likely your virus scanner. Please open this "
                                    "file again in a few minutes.", script)
        self.assertNotIn("PhotoCraft", said)
        self.assert_opens(script)  # and then it works
        self.assertEqual(self.tidy(), ["runtime"])

    def test_the_small_download_gets_them_from_their_publishers(self):
        self.serve()
        script = self.download(beside=False, windows=False)
        half = self.home / "downloads" / "photocraft.msi.part"
        half.parent.mkdir(parents=True)
        half.write_bytes(b"half of PhotoCraft")
        _window, out = self.assert_opens(script)
        self.assertEqual(sorted(self.server.asked), [(self.wheel.name, None), (self.python.name, None)])
        self.assertIn("40 MB from python.org and pypi.org", out)  # and waits for a key before it loads anything
        self.assertIn("Press any key to get it. To stop here, close this window.", out)
        self.assertEqual([path.name for path in half.parent.iterdir()], [half.name])

    def test_a_broken_line_goes_on_where_it_was(self):
        self.serve()
        self.server.cut[self.python.name] = 3_000_000
        cache = self.home / "downloads"
        cache.mkdir(parents=True)
        (cache / (self.wheel.name + ".part")).write_bytes(self.wheel.read_bytes()[:1_000_000])  # from an earlier try
        self.assert_opens(self.download(beside=False))
        self.assertEqual(self.server.asked, [(self.python.name, None), (self.python.name, "bytes=3000000-"),
                                             (self.wheel.name, "bytes=1000000-")])
        self.assertEqual(self.tidy(), ["runtime"])

    def test_without_curl_powershell_loads(self):
        self.serve()
        text = self.script().replace("%SYS%\\curl.exe", "%SYS%\\no-curl.exe")
        self.assert_opens(self.download(beside=False, text=text))
        self.assertEqual(len(self.server.asked), 2)

    def test_another_file_than_the_publishers_is_never_used(self):
        for file in (self.python, self.wheel):
            (self.files / file.name).write_bytes(b"something else")
        said = self.assert_says("Roodini could not reach the internet. Please check the connection and open this file again.",
                                self.download(beside=False))
        self.assertNotIn("something else", said)
        self.assertEqual(list(self.home.rglob("*.zip*")), [])
        self.assertNotIn("runtime", self.tidy())
        self.assertIn((f"ours/{self.python.name}", None), self.server.asked)

        self.serve(folder="ours")  # the unchanged copy in Roodini's own release
        self.assert_opens(self.download("again", beside=False))

    def test_a_damaged_download(self):
        script = self.download()
        (script.parent / "files" / "runtime" / self.wheel.name).write_bytes(b"cut off")
        self.server.shutdown()
        self.server.server_close()
        self.assert_says("A part of Roodini is damaged. Please download Roodini again and open the new file.", script)
        self.assertNotIn("runtime", self.tidy())

    def test_the_mark_of_the_web_does_not_get_into_it(self):
        script = self.download()
        for file in (script.parent / "files" / "runtime").iterdir():
            with open(f"{file}:Zone.Identifier", "w", encoding="ascii") as mark:
                mark.write("[ZoneTransfer]\nZoneId=3\n")
        self.assert_opens(script)
        for file in (self.runtime / "python.exe", self.runtime / "DLLs" / "_tkinter.pyd"):
            with self.assertRaises(OSError):
                open(f"{file}:Zone.Identifier", encoding="ascii").close()

    # while Roodini runs -------------------------------------------------------------------------------------------------------

    def newer(self, name):
        return self.download(name, text=self.script().replace("roodini-runtime-3.13", "roodini-runtime-9.99"))

    def test_a_scanner_took_the_file_that_opens_the_window(self):
        script = self.download()
        (script.parent / "files" / SETUP).unlink()
        self.assert_says("A part of Roodini is damaged. Please download Roodini again and open the new file.", script)

    def test_an_update_while_photocraft_is_open(self):
        self.assert_opens(self.download())
        (self.profile / "roodini" / "tasks").mkdir(parents=True)
        (self.profile / "companion.json").write_text("{}", encoding="utf-8")
        open_one = self.hold("import time, tkinter, PIL; time.sleep(600)")
        script = self.newer("newer")
        self.assertFalse(self.sends_home(script))  # it opens with the old Python, which is as good for the window
        self.assertIsNone(open_one.poll())
        self.assertEqual(self.tidy(), ["runtime"])
        self.assertEqual(list(self.runtime.glob("roodini-runtime-9.99*")), [])
        self.assertFalse((self.profile / "roodini" / "tasks" / "quit").exists())  # the open one keeps its worker

        (self.runtime / "DLLs" / "_tkinter.pyd").rename(self.runtime / "gone.pyd")  # and now it is broken as well
        self.assert_says("Roodini is open. Please close PhotoCraft first, then open this file again.", script)
        self.assertIsNone(open_one.poll())
        open_one.kill()
        open_one.wait()
        self.assert_opens(script)
        self.assertEqual(self.tidy(), ["runtime"])
        self.assertEqual(len(list(self.runtime.glob("roodini-runtime-9.99*"))), 1)

    def test_the_one_that_loads_the_ai_is_sent_home(self):
        self.assert_opens(self.download())
        tasks = self.profile / "roodini" / "tasks"
        tasks.mkdir(parents=True)
        worker = self.hold("import os, sys, time\nwhile not os.path.exists(sys.argv[1]): time.sleep(0.1)", tasks / "quit")
        self.assertTrue(self.sends_home(self.newer("newer")))
        self.assertEqual(worker.wait(30), 0)
        self.assertEqual(list(tasks.iterdir()), [])  # else the next one would go home as well
        self.assertEqual(len(list(self.runtime.glob("roodini-runtime-9.99*"))), 1)

    def test_two_at_once(self):
        """A second double-click, because nothing seemed to happen."""
        self.serve()
        script = self.download(beside=False)
        both = [self.begin(script), self.begin(script)]
        said = [process.communicate(timeout=240)[0].decode("oem", "replace") for process in both]
        self.assertEqual([process.returncode for process in both], [0, 0], said)
        self.assertEqual(len(self.windows(2)), 2)
        self.assertEqual(sorted(self.server.asked), [(self.wheel.name, None), (self.python.name, None)])
        self.assertEqual(self.tidy(), ["runtime"])

    def test_removed_from_inside(self):
        """The uninstaller runs with the Python it removes, and in the program's folder, as its shortcut starts it."""
        self.assert_opens(self.download())
        app = self.home / "app"
        app.mkdir()
        self.profile.mkdir(parents=True)
        (self.profile / "bar.json").write_text("{}", encoding="utf-8")
        code = (f"import sys; sys.path[:0] = {[str(APP), str(CORE)]!r}\n"
                "from roodini_photocraft import install\n"
                "install.uninstall_windows(); install.remove_own_python()")
        done = subprocess.run([str(self.runtime / "pythonw.exe"), "-c", code], cwd=app, creationflags=NO_WINDOW, timeout=120,
                              env=self.environment(PYTHONPATH=None, PYTHONHOME=None))
        self.assertEqual(done.returncode, 0)
        end = time.monotonic() + 120
        while self.home.exists() and time.monotonic() < end:
            time.sleep(0.1)
        self.assertFalse(self.home.exists())
        self.assertTrue((self.profile / "bar.json").exists())

    # other computers ----------------------------------------------------------------------------------------------------------

    def test_windows_on_an_arm_processor(self):
        """It runs the files for x64 that come with the download. Where it does not (Windows 10), it gets its own."""
        with self.subTest("x64 runs"):
            self.assert_opens(self.download(), PROCESSOR_ARCHITECTURE="ARM64")
            self.assertEqual(self.server.asked, [])
        shutil.rmtree(self.runtime)
        with self.subTest("x64 does not run"):
            text = self.script()
            for name, kind in ((self.python.name, "PY"), (self.wheel.name, "PIL")):
                arm = name.replace("amd64", "arm64")
                shutil.copy2(self.made / name, self.files / arm)
                real = re.search(rf'^set "{kind}_NAME={re.escape(arm)}"\nset ".+"\nset "{kind}_SHA=(\w+)"$', text, re.M)
                text = text.replace(real[1], self.sums[name])
            broken = self.root / "x64.zip"
            with zipfile.ZipFile(broken, "w") as z:
                z.writestr("python.exe", "not for this processor")
            text = text.replace(self.sums[self.python.name], digest(broken), 1)
            script = self.download("arm", text=text)
            shutil.copy2(broken, script.parent / "files" / "runtime" / self.python.name)
            self.assert_opens(script, PROCESSOR_ARCHITECTURE="ARM64")
            self.assertEqual([name for name, _range in self.server.asked],
                             [name.replace("amd64", "arm64") for name in (self.python.name, self.wheel.name)])
            self.assertEqual(self.tidy(), ["runtime"])

    def test_windows_that_cannot_run_it(self):
        with self.subTest("32-bit"):
            self.assert_says("PhotoCraft and Roodini need a 64-bit Windows.", self.download(), PROCESSOR_ARCHITECTURE="x86")
            self.assertEqual(self.tidy(), [])
        with self.subTest("a 32-bit program opened it on a 64-bit one"):
            self.assert_opens(self.download("two"), PROCESSOR_ARCHITECTURE="x86", PROCESSOR_ARCHITEW6432="AMD64")
        shutil.rmtree(self.runtime)
        with self.subTest("too old"):
            text = self.script().replace("%SYS%\\tar.exe", "%SYS%\\no-tar.exe")
            self.assert_says("Roodini needs Windows 10 version 1803 or newer.", self.download("three", text=text))
        with self.subTest("a rule of a company"):
            text = self.script(sums={self.python.name: ""})
            nothing = self.root / "refused.zip"
            with zipfile.ZipFile(nothing, "w") as z:
                z.writestr("python.exe", "Windows does not start this")
            text = text.replace('_SHA="', f'_SHA={digest(nothing)}"', 1)
            script = self.download("four", text=text)
            shutil.copy2(nothing, script.parent / "files" / "runtime" / self.python.name)
            self.assert_says("Windows did not let Roodini start. On a company computer, ask the person who looks after it.",
                             script)
            self.assertNotIn("runtime.new", self.tidy())

    def test_with_an_argument_the_installer_runs_in_the_black_window(self):
        code, out = self.open(self.download(), "--uninstall", "two words")
        self.assertEqual(code, 0, out)
        self.assertNotIn("A window opens", out)
        row = json.loads((self.local / "installed.jsonl").read_text(encoding="utf-8"))
        self.assertEqual((Path(row[0]), row[1]), (self.runtime / "python.exe", ["--uninstall", "two words"]))

    # inside the zip -----------------------------------------------------------------------------------------------------------

    def zipped(self, folder, version=VERSION, name="Roodini-for-PhotoCraft-Windows.zip", whole=True):
        """The Windows download as a browser saves it, still zipped."""
        source = self.root / "to zip" / str(len(list((self.root / "to zip").glob("*"))))
        self.download(source.relative_to(self.root), text=self.script(version))
        (source / "files" / f"version-{version}.txt").write_text(version, encoding="ascii")
        folder.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(folder / name, "w") as z:
            for file in sorted(source.rglob("*")):
                if file.is_file() and (whole or "files" not in file.parts or file.name.startswith("version")):
                    z.write(file, "Roodini for PhotoCraft/" + file.relative_to(source).as_posix())
        time.sleep(0.05)
        return folder / name

    def alone(self):
        """The starter as Explorer unpacks it when it is opened inside the zip: this one file."""
        folder = self.root / "Temp" / f"Temp{len(list((self.root / 'Temp').glob('*'))) + 1}_Roodini.zip" / "Roodini for PhotoCraft"
        folder.mkdir(parents=True)
        return self.write(folder / SCRIPT, self.script())

    def test_opened_inside_the_zip(self):
        down = self.root / "Downloads"
        self.zipped(down)
        self.zipped(down, "9.8.6", "Roodini-for-PhotoCraft-Windows (1).zip")  # newer, but another version
        window, _out = self.assert_opens(self.alone())
        setup = self.home / "setup"
        self.assertEqual(Path(window["here"]), setup / "files" / SETUP)
        self.assertEqual(self.tidy(), ["runtime", "setup"])

        (setup / "files" / "still open.txt").write_text("a window works in here", encoding="ascii")
        self.assert_opens(self.alone())  # the same zip: what is unpacked stays, the first window may still need it
        self.assertTrue((setup / "files" / "still open.txt").exists())
        self.zipped(down, name="Roodini-for-PhotoCraft-Windows (2).zip")
        os.utime(down / "Roodini-for-PhotoCraft-Windows (2).zip", (time.time() + 100,) * 2)  # downloaded once more
        self.assert_opens(self.alone())
        self.assertFalse((setup / "files" / "still open.txt").exists())
        self.assertEqual(self.tidy(), ["runtime", "setup"])

    def test_downloads_in_another_place(self):
        """Windows keeps the place of the Downloads folder in the registry."""
        self.zipped(self.root / "Down & load (1)")
        (self.tools / "reg.txt").write_text(
            "\nHKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\User Shell Folders\n"
            "    {374DE290-123F-4565-9164-39C4925E467B}    REG_EXPAND_SZ    %USERPROFILE%\\Down & load (1)\n\n", encoding="oem")
        self.assert_opens(self.alone())

    def test_inside_a_zip_that_is_not_found_it_asks_to_unzip(self):
        sentence = ("Please unzip the whole folder first: right-click the zip file, Extract All. "
                    "Then open this file there again.")
        for name in ("none", "another version", "cut off"):
            with self.subTest(name):
                down = self.root / "Downloads"
                shutil.rmtree(down, ignore_errors=True)
                if name == "another version":
                    self.zipped(down, "9.8.6")
                elif name == "cut off":
                    down.mkdir()
                    (down / "Roodini-for-PhotoCraft-Windows.zip").write_bytes(b"PK\x03\x04 cut")
                self.assert_says(sentence, self.alone())
                self.assertFalse(self.home.exists())


if __name__ == "__main__":
    unittest.main()
