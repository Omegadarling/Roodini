# SPDX-License-Identifier: Apache-2.0
"""What the setup asks a computer (roodini.computer). Every answer is a stand-in here: nothing of the computer that runs the tests is
read, neither its registry nor its drives nor its card. Folders are made in a temporary one."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from roodini import computer, hardware
from roodini.computer import FIXED, NETWORK, REMOVABLE, Card, Volume
from roodini.setup_plan import GB, Drive, build_for

WINDOWS = unittest.skipUnless(sys.platform == "win32", "about Windows")
NVME, USB, SATA = 17, 7, 11
DISK = Volume(FIXED, "NTFS", NVME)


def said(text, code=0):
    return subprocess.CompletedProcess([], code, stdout=text, stderr="")


class Computer(unittest.TestCase):
    """Nothing asked by accident reaches the real computer: whoever wants an answer gives it."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.answer(_run=lambda *_a: self.fail("a program was started"), smart_app_control=lambda: 0, power=lambda: (True, False), unpacks=lambda *_a: True, runtime=lambda: True,
                    drives=lambda *_a: [Drive("C:\\", 200 * GB, True)], home=lambda: r"C:\Users\Rosa\AppData\Local\Roodini\ComfyUI", cloud_name=lambda _p: "")
        for name in ("os_adapters", "gpu_from_apple_silicon", "system_ram"):
            self.patch(hardware, name, lambda *_a: None)

    def patch(self, where, name, value):
        p = patch.object(where, name, value)
        p.start()
        self.addCleanup(p.stop)

    def answer(self, **by_name):
        for name, value in by_name.items():
            self.patch(computer, name, value)

    def smi(self, text, code=0):
        """nvidia-smi is there and prints this."""
        exe = self.folder / "nvidia-smi.exe"
        exe.write_text("")
        self.patch(computer.shutil, "which", lambda _n: str(exe))
        self.answer(_run=lambda command, _wait: said(text, code) if command[0] == str(exe) else self.fail(command))


class TheCard(Computer):
    def test_an_ordinary_laptop(self):
        self.smi("NVIDIA GeForce RTX 4060 Laptop GPU, 8188 MiB, 8.9, 591.44\n")
        f = computer.look()
        self.assertEqual((f.vendor, f.card, round(f.vram, 3), f.capability, f.driver), ("nvidia", "NVIDIA GeForce RTX 4060 Laptop GPU", 7.996, 8.9, (591, 44)))
        self.assertEqual(computer.driver_now(), None)  # that question has one field, this stand-in answers with four

    def test_everything_is_about_the_strongest_of_two(self):
        self.smi("NVIDIA GeForce GTX 1060 6GB, 6144 MiB, 6.1, 566.14\nNVIDIA GeForce RTX 5080, 16303 MiB, 12.0, 566.14\n")
        f = computer.look()
        self.assertEqual((f.card, f.capability), ("NVIDIA GeForce RTX 5080", 12.0))
        self.assertEqual(build_for(f), "nvidia", "the old card beside it must not lead to the engine for old cards")
        self.smi("NVIDIA GeForce GTX 1080 Ti, 11264 MiB, 6.1, 566.14\nNVIDIA GeForce RTX 5060, 8151 MiB, 12.0, 566.14\n")
        self.assertEqual(computer.look().card, "NVIDIA GeForce RTX 5060", "although the old one has more memory")

    def test_what_the_card_does_not_tell_stays_open(self):
        self.smi("NVIDIA GeForce RTX 4060, [N/A], [Not Supported], 591.44\n")
        f = computer.look()
        self.assertEqual((f.card, f.vram, f.capability, f.driver), ("NVIDIA GeForce RTX 4060", None, None, (591, 44)))

    def test_a_name_with_a_comma(self):
        self.smi("NVIDIA Card, special edition, 8188 MiB, 8.9, 591.44\n")
        self.assertEqual(computer.look().card, "NVIDIA Card, special edition")

    def test_the_driver_alone(self):
        self.smi("566.14\n566.14\n")
        self.assertEqual(computer.driver_now(), (566, 14))
        self.smi("NVIDIA-SMI has failed because it couldn't communicate with the NVIDIA driver.", 9)
        self.assertIsNone(computer.driver_now())

    def test_no_nvidia_card(self):
        self.patch(computer.shutil, "which", lambda _n: None)
        self.patch(computer.os.path, "isfile", lambda _p: False)
        radeon = hardware.Adapter("amd", "AMD Radeon RX 7800 XT", 16 * GB, "dxgi")
        chip = hardware.Adapter("intel", "Intel(R) UHD Graphics", GB // 8, "dxgi")
        for listed, answer in (([chip, radeon], ("amd", "AMD Radeon RX 7800 XT", 16.0)), ([chip], ("intel", "Intel(R) UHD Graphics", 0.125)),
                               ([], ("none", "", None)), (None, ("", "", None))):
            self.patch(hardware, "os_adapters", lambda listed=listed: listed)
            f = computer.look()
            with self.subTest(listed):
                self.assertEqual((f.vendor, f.card, f.vram, f.driver), (*answer, None))
        self.assertIsNone(computer.driver_now())

    def test_a_driver_that_does_not_answer_leaves_the_name_from_windows(self):
        self.smi("")
        self.patch(hardware, "os_adapters", lambda: [hardware.Adapter("nvidia", "NVIDIA GeForce RTX 4070", 12 * GB, "dxgi")])
        for hangs in (lambda *_a: time.sleep(3), lambda *_a: (_ for _ in ()).throw(subprocess.TimeoutExpired("nvidia-smi", 1))):
            self.answer(_run=hangs)
            begin = time.monotonic()
            f = computer.look(0.3)
            self.assertLess(time.monotonic() - begin, 1.5)
            self.assertEqual((f.vendor, f.card, f.vram, f.driver, f.capability), ("nvidia", "NVIDIA GeForce RTX 4070", 12.0, None, None))

    def test_a_card_that_wakes_up_slowly_is_asked_with_more_patience(self):
        self.smi("NVIDIA GeForce GTX 1060 6GB, 6144 MiB, 6.1, 566.14\nNVIDIA GeForce RTX 5080, 16303 MiB, 12.0, 566.14\n")
        waits, real = [], computer._run
        self.answer(_run=lambda command, wait: waits.append(wait) or real(command, wait))
        self.assertEqual(computer.card(12), Card("nvidia", "NVIDIA GeForce RTX 5080", 16303 / 1024, 12.0, (566, 14)))
        self.assertEqual(waits, [12])
        self.smi("")
        self.assertIsNone(computer.card())
        self.answer(_run=lambda *_a: (_ for _ in ()).throw(subprocess.TimeoutExpired("nvidia-smi", 1)))
        self.assertIsNone(computer.card())

    def test_an_apple_chip(self):
        self.assertEqual(computer.the_card(None, None, ("Apple M3", 12 * GB, 4 * GB)), Card("apple", "Apple M3", 12.0))


class Questions(Computer):
    def test_none_holds_up_another_and_a_fault_is_no_answer(self):
        def broken():
            raise OSError("no")

        begin = time.monotonic()
        got = computer.together({"a": lambda: 1, "slow": lambda: time.sleep(5), "broken": broken, "b": lambda: 2}, 0.3)
        self.assertLess(time.monotonic() - begin, 1.5)
        self.assertEqual(got, {"a": 1, "b": 2})

    def test_a_computer_that_says_nothing_at_all(self):
        self.answer(**{name: lambda *_a: time.sleep(5) for name in ("smart_app_control", "power", "unpacks", "runtime", "drives", "home", "nvidia_cards")})
        f = computer.look(0.2)
        self.assertEqual((f.vendor, f.card, f.vram, f.ram, f.sac, f.home, f.drives, f.plugged, f.battery, f.unpacks, f.runtime),
                         ("", "", None, None, None, "", (), None, None, None, None))

    @WINDOWS
    def test_smart_app_control(self):
        import contextlib
        import winreg

        self.answer(smart_app_control=REAL["sac"])
        with patch.object(winreg, "OpenKey", lambda *_a, **_k: contextlib.nullcontext()):
            for value, answer in ((0, 0), (1, 1), (2, 2), (7, None), (OSError(), None)):
                def query(_key, name, value=value):
                    self.assertEqual(name, "VerifiedAndReputablePolicyState")
                    if isinstance(value, OSError):
                        raise value
                    return value, 4

                with patch.object(winreg, "QueryValueEx", query), self.subTest(value):
                    self.assertEqual(computer.smart_app_control(), answer)

    @WINDOWS
    def test_whether_windows_can_open_the_archive(self):
        self.answer(unpacks=REAL["unpacks"])
        for text, answer in (("bsdtar 3.8.4 - libarchive 3.8.4 zlib/1.2.13.1-motley liblzma/5.8.3 bz2lib/1.0.8 libzstd/1.5.7", True),
                             ("bsdtar 3.5.2 - libarchive 3.5.2 zlib/1.2.5.f-ipp", False)):
            self.answer(_run=lambda command, _wait, text=text: said(text) if command[0].lower().endswith(r"system32\tar.exe") else self.fail(command))
            self.assertIs(computer.unpacks(), answer)

    @WINDOWS
    def test_whether_microsofts_runtime_is_there(self):
        self.answer(runtime=REAL["runtime"])
        folder = self.folder / "System32"
        folder.mkdir()
        with patch.dict(os.environ, {"SYSTEMROOT": str(self.folder)}):
            self.assertIs(computer.runtime(), False)
            for name in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
                self.assertIs(computer.look().runtime, False, name)
                (folder / name).write_bytes(b"")
            self.assertIs(computer.look().runtime, True)

    @WINDOWS
    def test_a_connection_that_costs(self):
        for text, answer in (("Unrestricted\r\n", False), ("Fixed", True), ("Variable", True), ("Unknown", None), ("", None)):
            self.answer(_run=lambda _c, _wait, text=text: said(text))
            self.assertIs(computer.metered(), answer)
        self.answer(_run=lambda *_a: (_ for _ in ()).throw(subprocess.TimeoutExpired("powershell", 20)))
        self.assertIsNone(computer.metered())

    def test_which_system_it_is(self):
        for windows, platform, machine, arm, answer in ((True, "win32", "AMD64", "", "win32"), (False, "linux", "x86_64", "", "comfy"), (False, "darwin", "arm64", "", "comfy"),
                                                        (False, "darwin", "x86_64", "1", "comfy"), (False, "darwin", "x86_64", "", "intel_mac")):
            self.answer(WINDOWS=windows, _run=lambda _c, _wait, arm=arm: said(arm))
            with patch.object(computer.sys, "platform", platform), patch.object(computer.platform, "machine", lambda machine=machine: machine), self.subTest(platform + machine + arm):
                self.assertEqual(computer.system(), answer)


@WINDOWS
class Drives(Computer):
    class Kernel:
        kinds = {"C:\\": FIXED, "D:\\": FIXED, "E:\\": FIXED, "F:\\": REMOVABLE, "N:\\": NETWORK, "S:\\": FIXED, "V:\\": FIXED}  # noqa: RUF012

        def GetLogicalDrives(self):  # noqa: N802
            return sum(1 << ord(root[0]) - 65 for root in self.kinds)

        def GetDriveTypeW(self, root):  # noqa: N802
            return self.kinds[root]

    VOLUMES = {"C:\\": DISK, "D:\\": Volume(FIXED, "ReFS", SATA), "E:\\": Volume(FIXED, "NTFS", USB), "V:\\": Volume(FIXED, "NTFS", None)}  # noqa: RUF012

    def setUp(self):
        super().setUp()
        self.answer(drives=REAL["drives"], _kernel=self.Kernel, system_drive=lambda: "C:\\", _alias=lambda root: root == "S:\\", free_on=lambda _p: 50 * GB,
                    volume=lambda root: self.VOLUMES[root])

    def test_only_what_stays_inside_the_computer_is_proposed(self):
        self.assertEqual([(d.root, d.windows, d.usable) for d in computer.drives()],
                         [("C:\\", True, True), ("D:\\", False, True), ("E:\\", False, False), ("V:\\", False, False)])

    def test_a_disk_that_sleeps_does_not_hide_the_others(self):
        self.answer(volume=lambda root: time.sleep(5) if root == "D:\\" else self.VOLUMES[root])
        begin = time.monotonic()
        self.assertEqual([d.root for d in computer.drives(0.3)], ["C:\\", "E:\\", "V:\\"])
        self.assertLess(time.monotonic() - begin, 1.5)

    def test_windows_own_drive_is_proposed_whatever_it_says(self):
        self.answer(volume=lambda _root: Volume(FIXED), free_on=lambda _p: None)
        self.assertEqual(computer.drives()[0], Drive("C:\\", 0, True, True))


class AnotherSystemsDisks(unittest.TestCase):
    """macOS and Linux have one tree of folders: which disk a folder is on is asked of the folder."""

    def test_the_disk_a_folder_is_on(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            disk = root / "AI disk"
            disk.mkdir()
            with (patch.object(computer.os.path, "ismount", lambda p: Path(p) in (disk, Path(root.anchor))),
                  patch.object(computer.Path, "home", lambda: root), patch.object(computer.sys, "platform", "linux")):
                there, usual = computer.whole_disk(disk / "ComfyUI" / "models"), computer.whole_disk()  # that folder need not be there
            self.assertEqual((there.root, there.said), (str(disk), str(disk)))
            self.assertEqual((usual.root, usual.windows, usual.usable), (root.anchor, True, True))
            self.assertGreater(there.free, 0)


class OneFolder(Computer):
    """check_place: a reason for every folder the engine cannot live in, and never one without need."""

    def setUp(self):
        super().setUp()
        self.answer(volume=lambda _root: DISK, free_on=lambda _p: 100 * GB)
        self.empty = self.folder / "empty"
        self.empty.mkdir()

    def check(self, folder, need=20 * GB):
        return computer.check_place(str(folder), need)

    def test_a_good_one(self):
        self.assertEqual(self.check(self.empty), ("", {"path": str(self.empty)}))
        self.assertEqual(self.check(f'"{self.empty / "new" / "one"}" '), ("", {"path": str(self.empty / "new" / "one")}))
        self.assertEqual(list(self.empty.iterdir()), [], "trying leaves nothing behind")

    def test_never_among_other_things(self):
        (self.folder / "letter.txt").write_text("hers")
        self.assertEqual(self.check(self.folder)[1]["path"], str(self.folder / "Roodini" / "ComfyUI"))
        named = self.folder / "Roodini"
        (named / "x").mkdir(parents=True)
        self.assertEqual(self.check(named)[1]["path"], str(named / "ComfyUI"))

    def test_never_into_a_comfyui_of_her_own(self):
        own = self.folder / "AI" / "ComfyUI_windows_portable"
        (own / "ComfyUI").mkdir(parents=True)
        for chosen in (own, own.parent):
            self.assertEqual(self.check(chosen)[1]["path"], str(own.parent / "Roodini" / "ComfyUI"))

    def test_an_engine_of_ours_keeps_its_place(self):
        (self.empty / "roodini-engine.json").write_text("{}")
        (self.empty / "ComfyUI_windows_portable").mkdir()
        for chosen in (self.empty, self.empty / "ComfyUI_windows_portable"):
            self.assertEqual(self.check(chosen)[1]["path"], str(self.empty))

    @WINDOWS
    def test_the_root_of_a_drive_gets_a_folder_of_its_own(self):
        with patch.object(computer, "_can_write", lambda _p: True):
            self.assertEqual(self.check("D:\\"), ("", {"path": r"D:\Roodini\ComfyUI"}))

    @WINDOWS
    def test_a_network_folder_is_not_even_looked_at(self):
        with patch.object(computer, "engine_place", lambda _f: self.fail("asked the other computer")):
            self.assertEqual(self.check(r"\\server\share\AI"), ("network", {"path": r"\\server\share\AI"}))
            self.answer(volume=lambda _root: Volume(NETWORK))
            self.assertEqual(self.check("Z:\\AI")[0], "network")

    @WINDOWS
    def test_drives_that_do_not_suit(self):
        for spot, why in ((Volume(REMOVABLE, "NTFS", SATA), "usb"), (Volume(FIXED, "NTFS", USB), "usb"), (Volume(FIXED, "FAT32", SATA), "format"),
                          (Volume(FIXED, "exFAT", SATA), ""), (Volume(FIXED, None, None), "")):
            self.answer(volume=lambda _root, spot=spot: spot)
            with self.subTest(spot):
                self.assertEqual(self.check(self.empty)[0], why)

    def test_a_cloud_folder(self):
        self.answer(cloud_name=lambda _p: "OneDrive")
        self.assertEqual(self.check(self.empty), ("cloud", {"path": str(self.empty), "name": "OneDrive"}))

    @WINDOWS
    def test_letters_and_length(self):
        self.assertEqual(self.check(self.empty / "Bilder für Łukasz")[1]["letter"], "ü")
        self.assertEqual(self.check(self.empty / "Bilder für Łukasz")[0], "letters")
        self.assertEqual(self.check(self.empty / ("x" * 130))[0], "long")

    def test_room(self):
        self.answer(free_on=lambda _p: int(9.4 * GB))
        self.assertEqual(self.check(self.empty), ("room", {"path": str(self.empty), "free": "9.4 GB", "n": "20 GB"}))
        self.answer(free_on=lambda _p: None)
        self.assertEqual(self.check(self.empty)[0], "", "room nobody can tell forbids nothing")

    def test_a_folder_one_may_not_write_to(self):
        (self.empty / "file").write_text("")
        self.assertEqual(self.check(self.empty / "file" / "below a file")[0], "write")
        with patch.object(Path, "write_bytes", side_effect=PermissionError):
            self.assertEqual(self.check(self.empty / "new")[0], "write")
        self.assertFalse((self.empty / "new").exists())

    def test_a_drive_that_is_not_there_ends(self):
        """The search for the nearest folder that exists has to stop at the root."""
        with patch.object(Path, "exists", lambda _p: False), patch.object(Path, "mkdir", side_effect=FileNotFoundError), patch.object(Path, "rmdir"):
            self.assertEqual(self.check(self.empty / "x")[0], "write")


class CloudFolders(Computer):
    def setUp(self):
        super().setUp()
        self.answer(cloud_name=REAL["cloud"], WINDOWS=False)  # not Windows' own list of them, which would be this computer's

    def test_programs_that_write_down_where_their_folder_is(self):
        (self.folder / "Dropbox").mkdir()
        (self.folder / "Dropbox" / "info.json").write_text(json.dumps({"personal": {"path": str(self.folder / "Box")}}))
        (self.folder / "Box" / "AI").mkdir(parents=True)
        (self.folder / "One").mkdir()
        env = {"APPDATA": str(self.folder), "LOCALAPPDATA": "", "OneDrive": str(self.folder / "One")}
        with patch.dict(computer.os.environ, env), patch.object(Path, "home", lambda: self.folder / "nobody"):
            for spot, name in (("Box/AI/new", "Dropbox"), ("One", "OneDrive"), ("Boxes", ""), ("nobody/iCloudDrive", "")):
                with self.subTest(spot):
                    self.assertEqual(computer.cloud_name(self.folder / spot), name)


REAL = {"sac": computer.smart_app_control, "unpacks": computer.unpacks, "runtime": computer.runtime, "drives": computer.drives, "cloud": computer.cloud_name}

if __name__ == "__main__":
    unittest.main()
