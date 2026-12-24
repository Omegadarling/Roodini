# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""PhotoCraft itself (photocraft_files): which copy is used, which release is the newest one, whose signature a file
carries, and how it is installed without a question.

The computers, the releases and the installers are made up: folders in a temporary one, a server on 127.0.0.1 that answers
as GitHub does, and a stand-in for Windows Installer. Nothing is installed and nothing comes from the internet."""

import contextlib
import hashlib
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "src" if (ROOT / "src").is_dir() else ROOT
CORE = APP if (APP / "roodini").is_dir() else ROOT.parent / "gimp-roodini"
sys.path[:0] = [str(APP), str(CORE)]

from roodini_photocraft import photocraft_files as pf  # noqa: E402

WINDOWS = sys.platform == "win32"


def on(platform):
    """photocraft_files on another system. ``sys`` itself stays as it is: Python asks it too, when it looks for a program or
    for certificates."""
    return patch.object(pf, "sys", SimpleNamespace(platform=platform))


class MadeUpComputer(unittest.TestCase):
    """Folders of a computer; a photocraft.exe there says its version in plain text."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="roodini Łódź ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "home"
        self.local, self.roaming = self.home / "AppData" / "Local", self.home / "AppData" / "Roaming"
        self.programs = self.root / "Program Files"
        for folder in (self.local, self.roaming, self.programs):
            folder.mkdir(parents=True)
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.dict(os.environ, {
            "USERPROFILE": str(self.home), "HOME": str(self.home), "LOCALAPPDATA": str(self.local),
            "APPDATA": str(self.roaming), "PROGRAMFILES": str(self.programs), "PROGRAMW6432": str(self.programs),
            "PATH": str(self.root / "bin"), "XDG_CONFIG_HOME": str(self.home / ".config"), "ONEDRIVE": ""}))
        os.environ.pop("PHOTOCRAFT_BIN", None)
        self.installer = stack.enter_context(patch.object(pf, "installer_path", return_value=""))
        self.registry = stack.enter_context(patch.object(pf, "registry_paths", return_value=[]))
        self.assigned = stack.enter_context(patch.object(pf, "_installed_for", return_value=set()))
        stack.enter_context(patch.object(pf, "file_info", side_effect=self.says))
        self.system = stack.enter_context

    @staticmethod
    def says(path):
        name, _, version = Path(path).read_text(encoding="utf-8").rpartition(" ")
        return name or "PhotoCraft", version

    def put(self, folder, version="0.24.6", name="photocraft.exe"):
        path = Path(folder) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(version, encoding="utf-8")
        path.chmod(0o755)
        return path

    def find(self, chosen=None):
        """What is found of the made-up computer: a real copy on this one is no part of it."""
        inside = [path for path in pf.candidates(chosen) if self.root in path.parents]
        with patch.object(pf, "candidates", return_value=inside):
            return pf.find(chosen)


class Finds(MadeUpComputer):
    def setUp(self):
        super().setUp()
        self.system(on("win32"))
        self.mine = self.local / "Programs" / "ArtCraft" / "PhotoCraft"
        self.everyones = self.programs / "ArtCraft" / "PhotoCraft"

    def test_nothing(self):
        self.assertIsNone(self.find())

    def test_whom_it_is_installed_for(self):
        """Its installer suggests "Only for me"; only a copy for everyone needs an administrator to change it."""
        for folder, everyone in ((self.mine, False), (self.everyones, True), (self.programs / "PhotoCraft", True)):
            path = self.put(folder)
            self.assertEqual(self.find(), pf.Found(path, (0, 24, 6), everyone))
            path.unlink()
        path = self.put(self.root / "D" / "Apps" / "PC")  # a folder of the person's choice: Windows Installer knows
        self.installer.return_value = str(path)
        for assigned, everyone in ((set(), False), ({"user"}, False), ({"everyone"}, True)):
            self.assigned.return_value = assigned
            self.assertEqual(self.find().everyone, everyone, assigned)

    def test_one_that_is_new_enough_comes_before_an_old_one(self):
        old = self.put(self.everyones, "0.9.1")  # as text it would be the newer one
        self.assertEqual(self.find().path, old)
        self.assertTrue(pf.too_old(self.find()))
        downloads = self.home / "Downloads"
        self.put(downloads / "photocraft-0.9.0-windows-x64-portable")
        new = self.put(downloads / "photocraft-0.24.6-windows-x64-portable")
        self.put(downloads / "photocraft-0.24.6-windows-x64-portable", "0.9.0")  # its own word counts, not its folder's
        self.put(downloads / "photocraft-0.24.6-windows-x64-portable")
        self.put(downloads / "photocraft-0.9.0-windows-x64-portable", "0.9.0")
        self.assertEqual(self.find().path, new)
        self.assertFalse(pf.too_old(self.find()))

    def test_one_whose_version_cannot_be_read_is_used(self):
        path = self.put(self.mine, "PhotoCraft ")
        self.assertEqual((self.find().path, self.find().version, pf.too_old(self.find())), (path, (), False))

    def test_a_nightly_one_is_never_used(self):
        """That build has no control channel."""
        self.put(self.mine, "PhotoCraft Nightly 0.25.0")
        self.assertIsNone(self.find())
        path = self.put(self.everyones, "PhotoCraft 0.24.0")
        self.assertEqual(self.find().path, path)

    def test_the_one_chosen_by_hand_comes_first(self):
        self.put(self.mine)
        chosen = self.put(self.root / "My Łatest")
        profile = pf.profiles.default_profile()
        pf.choose(profile, chosen)
        self.assertEqual(self.find().path, chosen)
        self.assertEqual(self.find(self.mine / "photocraft.exe").path, self.mine / "photocraft.exe")  # chosen just now
        chosen.unlink()  # thrown away since
        self.assertEqual(self.find().path, self.mine / "photocraft.exe")

    def test_the_copy_roodini_unpacked_and_a_desktop_that_onedrive_moved(self):
        with patch.dict(os.environ, ONEDRIVE=str(self.home / "OneDrive")):
            path = self.put(self.home / "OneDrive" / "Desktop" / "photocraft-0.24.6-windows-x64-portable" / "photocraft-0.24.6")
            self.assertEqual(self.find().path, path)
            own = self.put(pf.own_folder())
            self.assertEqual(self.find().path, own)
        self.assertEqual(own.parent, self.local / "Roodini for PhotoCraft" / "PhotoCraft")

    def test_versions_are_compared_as_numbers(self):
        for text, version in (("0.24.6", (0, 24, 6)), ("photocraft-0.24.6-windows-x64", (0, 24, 6)), ("v1.2", (1, 2)),
                              ("0.24.6.0", (0, 24, 6, 0)), ("newest", ()), ("7", ())):
            self.assertEqual(pf.numbers(text), version, text)
        self.assertEqual(pf.words((0, 24, 6)), "0.24.6")
        for version, old in (((0, 9, 9), True), ((0, 23, 99), True), ((0, 24, 0), False), ((0, 24), True), ((1, 0), False),
                             ((), False)):
            self.assertEqual(pf.too_old(pf.Found(Path("x"), version)), old, version)


class OnOtherSystems(MadeUpComputer):
    @unittest.skipIf(WINDOWS, "a folder for programs that Windows has no name for")
    def test_linux_command(self):
        command = self.put(self.root / "bin", name="photocraft")
        with on("linux"):
            self.assertEqual(self.find().path, command)

    def test_linux(self):
        share = self.home / ".local" / "share" / "roodini-photocraft"
        old = self.put(share / "photocraft-0.9.0-linux-x86_64" / "bin", name="photocraft")
        with on("linux"):
            self.assertEqual(self.find().path, old)
            new = self.put(share / "photocraft-0.24.6-linux-x86_64" / "bin", name="photocraft")
            self.assertEqual(self.find(), pf.Found(new, (0, 24, 6)))

    def test_a_mac(self):
        import plistlib

        program = self.put(self.home / "Applications" / "PhotoCraft.app" / "Contents" / "MacOS", name="PhotoCraft")
        with on("darwin"):
            self.assertEqual(self.find().version, ())
            (program.parent.parent / "Info.plist").write_bytes(plistlib.dumps({"CFBundleShortVersionString": "0.24.6"}))
            found = self.find()
        self.assertEqual((found.version, found.everyone), ((0, 24, 6), False))
        self.assertTrue(found.path.samefile(program))


class GitHub(http.server.ThreadingHTTPServer):
    """Answers as GitHub does: the newest release is a forward, and every file is a forward to another address."""

    daemon_threads = True

    def __init__(self):
        self.asked, self.pages = [], {}
        super().__init__(("127.0.0.1", 0), Pages)
        threading.Thread(target=self.serve_forever, args=(0.05,), daemon=True).start()


class Pages(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        self.server.asked.append((self.command, self.path, self.headers.get("User-Agent")))
        status, where, body = self.server.pages.get(self.path, (404, "", b"Not Found"))
        self.send_response(status)
        if where:
            self.send_header("Location", where)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()


class Newest(unittest.TestCase):
    FILE = b"PhotoCraft's installer" * 50
    NAMES = ("windows-x64.msi", "windows-arm64.msi", "windows-x64-portable.zip", "linux-x86_64.tar.gz", "linux-aarch64.tar.gz")

    def setUp(self):
        self.server = GitHub()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.host = f"http://127.0.0.1:{self.server.server_port}"
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(pf, "REPO", f"{self.host}/storytold/photocraft"))
        stack.enter_context(patch.dict(os.environ, NO_PROXY="127.0.0.1"))
        stack.enter_context(on("win32"))
        self.processor = stack.enter_context(patch.object(pf, "architecture", return_value="x64"))
        self.enter = stack.enter_context
        temp = tempfile.TemporaryDirectory(prefix="roodini ")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def release(self, tag="v0.25.0", names=NAMES, sums=None):
        base, version = "/storytold/photocraft/releases", tag.lstrip("v")
        self.sum = hashlib.sha256(self.FILE).hexdigest()
        listed = "".join(f"{self.sum}  photocraft-{version}-{name}\n" for name in names)
        self.server.pages = {
            f"{base}/latest": (302, f"{self.host}{base}/tag/{tag}", b""),
            f"{base}/download/{tag}/SHA256SUMS.txt": (302, f"{self.host}/objects/sums", b""),
            f"{base}/latest/download/SHA256SUMS.txt": (302, f"{self.host}/objects/sums", b""),
            "/objects/sums": (200, "", (listed if sums is None else sums).encode("ascii"))}
        for name in names:
            self.server.pages[f"{base}/download/{tag}/photocraft-{version}-{name}"] = (302, f"{self.host}/objects/file", b"")
        self.server.pages["/objects/file"] = (200, "", self.FILE)

    def test_the_newest_release_and_its_checksum(self):
        self.release()
        found = pf.newest()
        name = "photocraft-0.25.0-windows-x64.msi"
        self.assertEqual(found, pf.Release((0, 25, 0), name, f"{pf.REPO}/releases/download/v0.25.0/{name}", len(self.FILE), self.sum))
        self.assertEqual({agent for _how, _path, agent in self.server.asked}, {"Roodini"})  # and nothing about the person
        self.assertNotIn(("GET", "/objects/file"), [row[:2] for row in self.server.asked])  # only its size was asked for
        self.assertEqual(pf.newest(portable=True).file, "photocraft-0.25.0-windows-x64-portable.zip")
        self.processor.return_value = "arm64"
        self.assertEqual(pf.newest().file, "photocraft-0.25.0-windows-arm64.msi")
        with patch.object(pf.sys, "platform", "linux"):
            self.assertEqual(pf.newest().file, "photocraft-0.25.0-linux-aarch64.tar.gz")

    def test_an_answer_without_a_file_for_this_computer_leads_to_the_one_that_was_tried(self):
        """A release that is just being published has not all of its files yet."""
        tried = pf.tried()
        self.assertGreaterEqual(tried.version, pf.OLDEST)
        self.assertGreater(tried.size, 100_000_000)
        self.assertRegex(tried.sha256, "^[0-9a-f]{64}$")
        self.assertTrue(tried.url.endswith(f"/releases/download/v{pf.words(tried.version)}/{tried.file}"))
        self.release(names=("linux-x86_64.tar.gz",))
        self.assertEqual(pf.newest(), tried)
        self.release(sums="")
        self.assertEqual(pf.newest(), tried)
        for tag in ("nightly", "v0.25.0-rc.1", "v0.23.9"):  # the last is too old: it would be loaded again and again
            self.release(tag)
            self.assertEqual(pf.newest(), tried, tag)
        self.server.pages = {}
        self.assertEqual(pf.newest(), tried)
        self.release()
        del self.server.pages["/objects/file"]
        self.assertEqual(pf.newest().size, 0)  # the size is for the bar only

    def test_the_tried_one_has_a_file_for_every_computer_photocraft_runs_on(self):
        for system, processor, portable, end in (
                ("win32", "x64", False, "windows-x64.msi"), ("win32", "x64", True, "windows-x64-portable.zip"),
                ("win32", "arm64", False, "windows-arm64.msi"), ("win32", "arm64", True, "windows-arm64-portable.zip"),
                ("linux", "x64", False, "linux-x86_64.tar.gz"), ("linux", "arm64", False, "linux-aarch64.tar.gz")):
            self.processor.return_value = processor
            with patch.object(pf.sys, "platform", system):
                self.assertTrue(pf.tried(portable).file.endswith(end))
        self.processor.return_value = "x86"
        with self.assertRaises(OSError):
            pf.tried()

    def test_without_an_answer_it_says_so(self):
        self.server.shutdown()
        self.server.server_close()
        with self.assertRaises(OSError):
            pf.newest()

    def test_loading_checks_every_byte(self):
        self.release()
        seen = []
        file = pf.fetch(pf.newest(), self.folder, lambda done, total: seen.append((done, total)))
        self.assertEqual((file.name, file.read_bytes()), ("photocraft-0.25.0-windows-x64.msi", self.FILE))
        self.assertEqual(seen[-1], (len(self.FILE), len(self.FILE)))
        file.unlink()
        self.server.pages["/objects/file"] = (200, "", bytes(len(self.FILE)))
        release = pf.newest()
        with self.assertRaises(pf.DownloadError) as caught:
            pf.fetch(release, self.folder)
        self.assertEqual(caught.exception.code, "hash")
        self.assertFalse((self.folder / release.file).exists())

    def test_waiting_for_the_line_leaves_nothing(self):
        self.release()
        pf.wait_for_line(self.folder)
        self.assertEqual(list(self.folder.iterdir()), [])


class Installs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="roodini ")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()

    def test_for_this_person_without_a_window_and_for_everyone_with_windows_question(self):
        msi, log = self.folder / "photocraft-0.25.0-windows-x64.msi", self.folder / "photocraft.log"
        msi.write_bytes(b"")
        for everyone, more in ((False, ["/qn", "/norestart", "/l*v", str(log), "ALLUSERS=2", "MSIINSTALLPERUSER=1"]),
                               (True, ["/passive", "/norestart", "/l*v", str(log), "ALLUSERS=1"])):
            started = []

            def run(command, started=started, **how):
                started.append((command, how))
                return SimpleNamespace(returncode=3010)

            self.assertEqual(pf.install(msi, log, everyone, run), 3010)
            command, how = started[0]
            self.assertEqual(Path(command[0]).name, "msiexec.exe")
            self.assertTrue(PureWindowsPath(command[0]).is_absolute())  # never one that lies in the way
            self.assertEqual(command[1:], ["/i", str(msi), *more])
            if WINDOWS:
                self.assertTrue(how["creationflags"] & 0x08000000)
        self.assertIn(1602, (pf.CANCELLED,))
        self.assertEqual({*pf.DONE, pf.BUSY, *pf.NOT_ALLOWED}, {0, 3010, 1641, 1618, 1625, 1925, 1303})

    def test_the_reason_of_windows_installer(self):
        log = self.folder / "photocraft.log"
        lines = [f"MSI (s) line {n}" for n in range(500)]
        lines[200:200] = ["Action start: InstallFiles.", "Error 1303. The installer has insufficient privileges",
                          "Action ended: InstallFiles. Return value 3."]
        for encoding in ("utf-16", "utf-8"):
            log.write_bytes("\r\n".join(lines).encode(encoding))
            said = pf.why_not(log)
            self.assertIn("Error 1303. The installer has insufficient privileges", said)
            self.assertNotIn("line 499", said)
        log.write_text("only this", encoding="utf-8")
        self.assertEqual(pf.why_not(log), "only this")
        self.assertEqual(pf.why_not(self.folder / "none.log"), "")

    def archive(self, *files, name="portable.zip"):
        path = self.folder / name
        with zipfile.ZipFile(path, "w") as z:
            for file, text in files:
                z.writestr(file, text)
        return path

    def test_the_copy_without_an_installer(self):
        to = self.folder / "PhotoCraft"
        for top in ("", "photocraft-0.24.6-windows-x64/"):
            with self.subTest(top):
                program = pf.unpack_portable(self.archive((top + "photocraft.exe", "new"), (top + "portable.txt", "")), to)
                self.assertEqual((program, program.read_text()), (to / "photocraft.exe", "new"))
                self.assertEqual([p.name for p in to.iterdir()], ["photocraft.exe"])  # its settings do not lie in here
                self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["PhotoCraft", "portable.zip"])
                program.write_text("old")

        # One that keeps its settings here, because it was updated by itself: they are the person's.
        (to / "portable.txt").write_text("")
        (to / "PhotoCraftData").mkdir()
        (to / "PhotoCraftData" / "brushes.json").write_text("mine")
        pf.unpack_portable(self.archive(("photocraft.exe", "new"), ("portable.txt", "")), to)
        self.assertEqual((to / "PhotoCraftData" / "brushes.json").read_text(), "mine")
        self.assertTrue((to / "portable.txt").exists())
        self.assertEqual((to / "photocraft.exe").read_text(), "new")

    def test_a_computer_that_goes_off_between_the_two_names(self):
        """The old copy has given its place away and the new one has not taken it yet. The old one may hold the settings."""
        to = self.folder / "PhotoCraft"
        old = self.folder / "PhotoCraft.old"
        (old / "PhotoCraftData").mkdir(parents=True)
        for name, text in (("photocraft.exe", "old"), ("portable.txt", ""), ("PhotoCraftData/brushes.json", "mine")):
            (old / name).write_text(text)
        pf.unpack_portable(self.archive(("photocraft.exe", "new"), ("portable.txt", "")), to)
        self.assertEqual((to / "PhotoCraftData" / "brushes.json").read_text(), "mine")
        self.assertEqual((to / "photocraft.exe").read_text(), "new")
        self.assertFalse(old.exists())

    def test_a_scanner_that_holds_one_of_its_files(self):
        """Windows moves no folder with an open file in it, so the new copy waits for its name."""
        to, held = self.folder / "PhotoCraft", [3]
        real = Path.rename

        def rename(path, target):
            if Path(target) == to and held:
                held[0] -= 1
                if not held[0]:
                    held.clear()
                raise PermissionError(13, "a virus scanner looks at it")
            return real(path, target)

        with patch.object(Path, "rename", rename), patch.object(pf.time, "sleep"):
            program = pf.unpack_portable(self.archive(("photocraft.exe", "new")), to)
        self.assertEqual((program.read_text(), held), ("new", []))

    def test_only_what_was_loaded_of_photocraft_is_tidied_away(self):
        folder = self.folder / "downloads"
        folder.mkdir()
        for name in ("photocraft-0.25.0-windows-x64.msi", "photocraft-0.25.0-windows-x64.log", "photocraft-0.25.0-windows-x64.msi.part"):
            (folder / name).write_text("x")
        (folder / "python-3.13.17-amd64.zip.part").write_text("the starter's")
        pf.tidy(folder)
        self.assertEqual([path.name for path in folder.iterdir()], ["python-3.13.17-amd64.zip.part"])
        (folder / "python-3.13.17-amd64.zip.part").unlink()
        pf.tidy(folder)
        self.assertFalse(folder.exists())
        pf.tidy(folder)  # none is fine

    def test_a_broken_archive_changes_nothing(self):
        to = self.folder / "PhotoCraft"
        to.mkdir()
        (to / "photocraft.exe").write_text("old")
        broken = self.folder / "broken.zip"
        broken.write_bytes(self.archive(("photocraft.exe", "new" * 1000)).read_bytes()[:200])
        for archive in (broken, self.archive(("readme.txt", "no program"), name="other.zip")):
            with self.assertRaises(OSError):
                pf.unpack_portable(archive, to)
            self.assertEqual((to / "photocraft.exe").read_text(), "old")
            self.assertEqual([p.name for p in self.folder.iterdir() if p.is_dir()], ["PhotoCraft"])


@unittest.skipUnless(WINDOWS, "Windows' own answers")
class AsksWindows(unittest.TestCase):
    """Programs of Windows itself stand for PhotoCraft's: they are signed too, and say who made them."""

    EXPLORER = Path(os.environ.get("SYSTEMROOT", "C:/Windows")) / "explorer.exe"

    def test_what_a_program_says_about_itself(self):
        name, version = pf.file_info(self.EXPLORER)
        self.assertIn("Windows", name)
        self.assertGreaterEqual(pf.numbers(version), (10, 0))
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "photocraft.exe"
            file.write_bytes(b"MZ, but no program")
            self.assertEqual(pf.file_info(file), ("", ""))
            self.assertEqual(pf.file_info(Path(folder) / "none.exe"), ("", ""))

    def test_whose_signature_it_carries(self):
        self.assertEqual(pf.signed_by(self.EXPLORER), "Microsoft Corporation")
        with tempfile.TemporaryDirectory(prefix="Łódź ") as folder:
            changed = Path(folder) / "photocraft.msi"
            data = bytearray(self.EXPLORER.read_bytes())
            data[len(data) // 2] ^= 1  # one bit
            changed.write_bytes(data)
            self.assertEqual(pf.signed_by(changed), "")
            shutil.copy2(self.EXPLORER, changed)
            self.assertEqual(pf.signed_by(changed), "Microsoft Corporation")
            changed.write_bytes(b"no signature")
            self.assertEqual(pf.signed_by(changed), "")
            self.assertEqual(pf.signed_by(Path(folder) / "none.msi"), "")

    def test_the_processor(self):
        self.assertIn(pf.architecture(), ("x64", "arm64"))

    def test_asking_never_fails(self):
        self.assertIsInstance(pf._installed_for(), set)
        self.assertIsInstance(pf.registry_paths(), list)


class Pins(unittest.TestCase):
    def test_pins_lie_beside_the_package(self):
        pins = json.loads(pf.pins_file().read_text(encoding="utf-8"))
        self.assertEqual(set(pins) - {"note"}, {"windows", "standalone", "photocraft"})


if __name__ == "__main__":
    unittest.main()
