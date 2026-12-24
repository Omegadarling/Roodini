# SPDX-License-Identifier: Apache-2.0
"""The start doctor: one reason for whatever the engine wrote, and what somebody's own ComfyUI is good for."""

import errno
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from roodini import engine_doctor, engine_folder
from tests import engine_logs as logs

HERE = Path(logs.HOME)
# Texts from public reports and from PyTorch itself, each with what Windows says when it is asked, and the reason.
SAMPLES = {
    "ComfyUI 15117": ('OSError: [WinError 4551] An Application Control policy has blocked this file. Error loading "C:\\x\\torch\\lib'
                      '\\shm.dll" or one of its dependencies.', {}, "sac"),
    "the same in German, without a number": ("ImportError: DLL load failed while importing rcont: Diese Datei wurde durch eine "
                                             "Richtlinie blockiert.", {"smart_app_control": 1}, "sac"),
    "Comfy-Desktop 1689": ("ImportError: DLL load failed while importing rcont: This file was blocked by application control "
                           "policy.", {"refused_files": ["rcont.pyd"]}, "sac"),
    "PyTorch, old driver": ("RuntimeError: The NVIDIA driver on your system is too old (found version 12060).", {}, "driver"),
    "c10.dll": ('OSError: [WinError 126] The specified module could not be found. Error loading "C:\\x\\torch\\lib\\c10.dll" or one '
                "of its dependencies.", {"missing_runtime": ["msvcp140.dll"]}, "runtime"),
    "the same, the runtime is there": ('OSError: [WinError 126] The specified module could not be found. Error loading "C:\\x\\torch'
                                       '\\lib\\c10.dll"', {}, "damaged"),
    "Comfy-Desktop 979": ("AssertionError: Torch not compiled with CUDA enabled", {}, "nocard"),
    "PyTorch forum 131233": ("OSError: [WinError 1455] The paging file is too small for this operation to complete.", {}, "pagefile"),
    "ComfyUI 3345": ("PermissionError: [Errno 13] error while attempting to bind on address ('127.0.0.1', 8188)", {}, "port"),
    "the port in other words": ("OSError: [Errno 10048] error while attempting to bind on address ('127.0.0.1', 8188): only one "
                                "usage of each socket address", {}, "port"),
    "Krita 1433": ("OSError: [WinError 225] Operation did not complete successfully because the file contains a virus", {}, "virus"),
    "Comfy-Desktop 1329": ("torch.cuda.AcceleratorError: CUDA error: no kernel image is available for execution on the device", {},
                           "oldcard"),
    "Comfy-Desktop 1294": ("Process exited with code 3221225477 / 0xC0000005", {}, "crash"),
    "half unpacked": ("ModuleNotFoundError: No module named 'aiohttp'", {}, "halfdone"),
}


class Asked(unittest.TestCase):
    """Windows answers what a test says it does, and nothing on this computer is asked."""

    def ask(self, text, code=1, card=True, folder=HERE, add_ons=True, refused_files=(), missing_runtime=(), smart_app_control=0,
            gone=()):
        with mock.patch.multiple(engine_doctor, refused_files=lambda *_a, **_k: list(refused_files),
                                 missing_runtime=lambda: list(missing_runtime), smart_app_control=lambda: smart_app_control), \
                mock.patch.object(engine_folder, "gone", lambda _comfy: list(gone)):
            return engine_doctor.reason(text, code, folder, card=card, add_ons=add_ons)


class ReasonTests(Asked):
    def test_the_fourteen_samples(self):
        for name, (text, windows, want) in SAMPLES.items():
            with self.subTest(name):
                self.assertEqual(self.ask(text, **windows)[0], want)
                self.assertEqual(self.ask(logs.ends_with(text), **windows)[0], want)  # at the end of a real log
                self.assertEqual(self.ask(logs.ends_with(text).replace("\r\n", "\n"), **windows)[0], want)

    def test_a_healthy_start(self):
        for text, card in ((logs.healthy(), True), (logs.on_processor(), False)):
            self.assertEqual(self.ask(text, 0, card), ("", ""))
        self.assertEqual(engine_doctor.device(logs.healthy()), "cuda:0 NVIDIA GeForce RTX 4060 Laptop GPU")
        self.assertEqual(engine_doctor.device(logs.on_processor()), "cpu")
        self.assertEqual(engine_doctor.memory(logs.healthy()), (8188, 32606))
        self.assertEqual((engine_doctor.device(""), engine_doctor.memory("")), ("", (0, 0)))

    def test_our_pack_may_have_its_old_name_or_be_away(self):
        for names in (("openfill-nodes", "comfyui-inpaint-nodes"), ("comfyui-inpaint-nodes",)):
            self.assertEqual(self.ask(logs.healthy(names=names), 0), ("", ""))

    def test_other_peoples_add_ons_do_not_count(self):
        for error in ("ImportError: DLL load failed while importing cv2: The specified module could not be found.",
                      "OSError: [WinError 126] The specified module could not be found.", "ModuleNotFoundError: No module named 'xyz'",
                      "RuntimeError: No CUDA GPUs are available", "MemoryError"):
            trouble = logs.add_on_trouble("some-add-on", error)
            text = logs.healthy(names=("some-add-on", *logs.OURS), failed=("some-add-on",), trouble=trouble)
            with self.subTest(error):
                self.assertEqual(self.ask(text, 0), ("", ""))
                # And when the engine itself ends badly afterwards, its own trouble is the reason.
                broken = logs.text(trouble) + logs.ends_with("OSError: [WinError 1455] The paging file is too small.")
                self.assertEqual(self.ask(broken)[0], "pagefile")
                self.assertEqual(self.ask(logs.text(trouble), logs.CRASHED)[0], "crash")

    def test_the_add_on_lama_needs(self):
        name = "comfyui-inpaint-nodes"
        trouble = logs.add_on_trouble(name, "ModuleNotFoundError: No module named 'yaml'")
        code, detail = self.ask(logs.healthy(failed=(name,), trouble=trouble), 0)
        self.assertEqual((code, detail), ("damaged", f"{name}: No module named 'yaml'"))
        self.assertEqual(self.ask(logs.healthy(names=("roodini-nodes",)), 0), ("damaged", f"{name} was not loaded"))
        self.assertEqual(self.ask(logs.healthy(failed=("roodini-nodes",)), 0)[0], "damaged")
        # The reason behind it goes first, and somebody's own ComfyUI is tried without any add-on.
        blocked = logs.add_on_trouble(name, "OSError: [WinError 4551] An Application Control policy has blocked this file.")
        self.assertEqual(self.ask(logs.healthy(failed=(name,), trouble=blocked), 0)[0], "sac")
        self.assertEqual(self.ask(logs.healthy(names=()), 0, add_ons=False), ("", ""))

    def test_it_runs_but_without_its_card(self):
        self.assertEqual(self.ask(logs.on_processor(), 0), ("nocard", "Device: cpu"))
        self.assertEqual(self.ask(logs.NO_CARD), ("nocard", "RuntimeError: No CUDA GPUs are available"))
        self.assertEqual(self.ask(logs.OLD_DRIVER)[0], "driver")

    def test_a_card_that_does_not_answer(self):
        """Most often because the computer was not restarted after its driver was installed. The processor can stand in then."""
        for error in ("RuntimeError: CUDA driver initialization failed, you might not have a CUDA gpu.",
                      "RuntimeError: CUDA unknown error - this may be due to an incorrectly set up environment, e.g. changing env "
                      "variable CUDA_VISIBLE_DEVICES after program start. Setting the available devices to be zero.",
                      "RuntimeError: Unexpected error from cudaGetDeviceCount(). Did you run some cuda functions before calling "
                      "NumCudaDevices() that might have already set an error? Error 804: forward compatibility was attempted",
                      "RuntimeError: No HIP GPUs are available", "RuntimeError: No XPU devices are available."):
            self.assertEqual(self.ask(logs.ends_with(error))[0], "nocard", error)

    def test_with_the_processor_a_card_is_no_reason(self):
        self.assertEqual(self.ask(logs.NO_CARD, card=False)[0], "unknown")
        self.assertEqual(self.ask(logs.healthy("cpu", trouble=logs.OLD_CARD), 0, card=False), ("", ""))

    def test_a_card_pytorch_has_no_code_for(self):
        old = "cuda:0 NVIDIA GeForce GTX 1080 Ti : cudaMallocAsync"
        for words in (logs.OLD_CARD, logs.OLD_CARD_BEFORE):
            code, detail = self.ask(logs.healthy(old, trouble=words), 0)
            self.assertEqual(code, "oldcard")
            self.assertIn("GTX 1080 Ti", detail)
            # The old card lies beside a new one, and the engine uses the new one.
            second = [line.replace("GPU0", "GPU1") for line in words]
            self.assertEqual(self.ask(logs.healthy(trouble=second), 0), ("", ""))
            self.assertEqual(self.ask(logs.text(words) + logs.ends_with("RuntimeError: something broke"))[0], "oldcard")

    def test_only_the_new_nvidia_build_has_a_sister_for_old_cards(self):
        text = logs.ends_with("CUDA error: no kernel image is available for execution on the device")
        with tempfile.TemporaryDirectory() as tmp:
            comfy = Path(tmp) / "ComfyUI_windows_portable"
            version = comfy / "python_embeded" / "Lib" / "site-packages" / "torch" / "version.py"
            version.parent.mkdir(parents=True)
            for made_for, want in (("2.14.1+cu130", "oldcard"), ("2.14.1+cu126", "nocard"), ("2.13.0+rocm7.2", "nocard"),
                                   ("2.14.1+xpu", "nocard"), ("2.14.1+cpu", "oldcard")):
                version.write_text(f"__version__ = '{made_for}'\n", encoding="utf-8")
                self.assertEqual(self.ask(text, folder=comfy)[0], want, made_for)
            for build, want in (("nvidia", "oldcard"), ("cpu", "oldcard"), ("cu126", "nocard"), ("amd", "nocard")):
                (Path(tmp) / "roodini-engine.json").write_text(f'{{"build": "{build}", "step": "done"}}', encoding="utf-8")
                self.assertEqual(self.ask(text, folder=comfy)[0], want, build)

    def test_a_program_windows_stopped_says_nothing_but_a_number(self):
        for code, want in ((0xC0000005, "crash"), (-1073741819, "crash"), (0xC0000409, "crash"), (0xC0E90002, "sac"),
                           (0xC0000135, "damaged"), (0xC000012D, "pagefile"), (0xC000001D, "unknown"), (1, "unknown"), (None, "unknown")):
            with self.subTest(code):
                self.assertEqual(self.ask("", code)[0], want)
        self.assertIn("0xc0000005", self.ask("", 0xC0000005)[1])
        self.assertEqual(self.ask("", 0xC0000135, missing_runtime=["vcruntime140_1.dll"]),
                         ("runtime", "missing in Windows: vcruntime140_1.dll"))

    def test_what_nobody_can_explain_is_asked_of_windows_and_of_the_folder(self):
        for text, code in ((logs.CRASH, logs.CRASHED), (logs.ends_with("KeyError: 'x'"), 1), ("", 1),
                           (logs.ends_with("ModuleNotFoundError: No module named 'aiohttp'"), 1)):
            self.assertEqual(self.ask(text, code, refused_files=["_x.pyd"]), ("sac", "Windows refused _x.pyd"))
            reason, detail = self.ask(text, code, gone=["python_embeded/a.dll", "b", "c", "d"])
            self.assertEqual((reason, detail), ("scanner", "4 files are gone again: python_embeded/a.dll, b, c, ..."))
        self.assertEqual(self.ask(logs.CRASH, logs.CRASHED)[0], "crash")
        self.assertEqual(self.ask("Fatal: ComfyUI/main.py: can't open file 'C:\\x\\main.py': [Errno 2]", 2)[0], "halfdone")

    def test_a_folder_nobody_can_look_into_just_now_changes_no_reason(self):
        with mock.patch.multiple(engine_doctor, refused_files=lambda *_a, **_k: [], missing_runtime=lambda: []), \
                mock.patch.object(engine_folder, "gone", side_effect=PermissionError(errno.EACCES, "held")):
            self.assertEqual(engine_doctor.reason(logs.CRASH, logs.CRASHED, HERE, card=True)[0], "crash")

    def test_the_detail_is_one_line_a_person_can_send(self):
        code, detail = self.ask(logs.ends_with("ValueError: first", "", "More text"))
        self.assertEqual((code, detail), ("unknown", "ValueError: first"))
        self.assertEqual(self.ask("only words\r\n\r\n")[1], "only words")
        self.assertLessEqual(len(self.ask(logs.ends_with("ValueError: " + "x" * 5000))[1]), 300)

    def test_broken_bytes_and_endless_logs_do_no_harm(self):
        self.assertEqual(self.ask(b"\xff\xfe\x00[INFO] \x1b[".decode("utf-8", "replace"))[0], "unknown")
        self.assertEqual(self.ask("x" * 2_000_000 + "\n" + logs.NO_CARD)[0], "nocard")


class FromErrorTests(unittest.TestCase):
    def test_what_windows_answers_roodini_itself(self):
        def windows(number):
            err = OSError(errno.EINVAL, "words in any language")
            err.winerror = number
            return err

        for number, want in ((4551, "sac"), (4556, "sac"), (225, "virus"), (226, "virus"), (1455, "pagefile"), (8, "pagefile"),
                             (112, "disk"), (193, "damaged"), (2, "unknown")):
            self.assertEqual(engine_doctor.from_error(windows(number))[0], want, number)
        self.assertEqual(engine_doctor.from_error(OSError(errno.ENOSPC, "x"))[0], "disk")
        self.assertEqual(engine_doctor.from_error(FileNotFoundError(errno.ENOENT, "x"))[0], "damaged")


@unittest.skipUnless(sys.platform == "win32", "asks Windows")
class WindowsTests(unittest.TestCase):
    EVENT = ("<Event><EventData><Data Name='FileNameLength'>9</Data><Data Name='File Name'>\\Device\\HarddiskVolume3\\{}</Data>"
             "<Data Name='ProcessNameLength'>5</Data></EventData></Event>")

    def refused(self, stdout, folder="C:\\Roodini\\ComfyUI\\ComfyUI_windows_portable"):
        seen = []

        def run(cmd, **_kw):
            seen.append(cmd)
            return SimpleNamespace(stdout=stdout, returncode=0)

        with mock.patch.object(subprocess, "run", run):
            return engine_doctor.refused_files(folder), seen

    def test_the_files_windows_refused(self):
        inside = "Roodini\\ComfyUI\\ComfyUI_windows_portable\\python_embeded\\DLLs\\{}"
        events = "".join(self.EVENT.format(name) for name in (inside.format("_ctypes.pyd"), inside.format("a &amp; b.dll"),
                                                              "Windows\\other.dll", inside.format("_ctypes.pyd")))
        names, seen = self.refused(events.encode("utf-8"))
        self.assertEqual(names, ["_ctypes.pyd", "a & b.dll"])
        self.assertTrue(seen[0][0].lower().endswith("system32\\wevtutil.exe"))
        self.assertTrue(any("3077" in part and "600000" in part for part in seen[0]))
        self.assertEqual(self.refused(b"")[0], [])

    def test_a_folder_right_on_the_drive(self):
        events = "".join(self.EVENT.format(f"{folder}\\python_embeded\\_ctypes.pyd") for folder in ("ComfyUI_portable", "My ComfyUI_portable"))
        self.assertEqual(self.refused(events.encode("utf-8"), "D:\\ComfyUI_portable")[0], ["_ctypes.pyd"])
        self.assertEqual(self.refused(events.encode("utf-8"), "D:\\Portable")[0], [])

    def test_a_tool_that_hangs_or_is_missing_is_no_reason(self):
        for err in (OSError("no such file"), subprocess.TimeoutExpired("wevtutil", 20)):
            with mock.patch.object(subprocess, "run", side_effect=err):
                self.assertEqual(engine_doctor.refused_files("C:\\x\\y"), [])

    def test_the_real_tool_answers_without_an_administrator(self):
        self.assertEqual(engine_doctor.refused_files("C:\\made-up\\folder\\of\\this\\test"), [])

    def test_missing_runtime(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {"SYSTEMROOT": tmp}):
            self.assertEqual(engine_doctor.missing_runtime(), ["msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"])
            (Path(tmp) / "System32").mkdir()
            for name in ("msvcp140.dll", "vcruntime140.dll"):
                (Path(tmp) / "System32" / name).write_bytes(b"")
            self.assertEqual(engine_doctor.missing_runtime(), ["vcruntime140_1.dll"])

    def test_smart_app_control_is_a_number_or_nothing(self):
        self.assertIn(engine_doctor.smart_app_control(), (0, 1, 2, None))


class LookAtTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "somewhere"

    def write(self, name, text=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def comfyui(self, at="", python="python_embeded/python.exe", version="0.45.1", inner="ComfyUI/"):
        if python:
            self.write(at + python)
        self.write(f"{at}{inner}main.py")
        self.write(f"{at}{inner}folder_paths.py")
        if version:
            self.write(f"{at}{inner}comfyui_version.py", f'# This file is generated\n\n__version__ = "{version}"\n')

    def look(self, at=""):
        found = engine_doctor.look_at(self.root / at if at else self.root)
        return found.kind, Path(found.path) if found.path else None, found.version

    def test_a_portable_one_wherever_it_is_pointed_to(self):
        self.comfyui("ComfyUI_windows_portable/")
        home = self.root / "ComfyUI_windows_portable"
        for chosen in ("", "ComfyUI_windows_portable", "ComfyUI_windows_portable/ComfyUI", "ComfyUI_windows_portable/python_embeded",
                       "ComfyUI_windows_portable/ComfyUI/main.py"):
            self.assertEqual(self.look(chosen), ("good", home, "0.45.1"), chosen)

    def test_a_checkout_with_a_venv(self):
        for venv in ("venv/Scripts/python.exe", ".venv/bin/python3"):
            with self.subTest(venv):
                self.comfyui(f"{venv[:4]}/ComfyUI/", venv, inner="")
                self.assertEqual(self.look(f"{venv[:4]}/ComfyUI"), ("good", self.root / venv[:4] / "ComfyUI", "0.45.1"))
                self.assertEqual(self.look(venv[:4])[0], "good")

    def test_old_ones(self):
        for version, said in (("0.44.9", "0.44.9"), ("0.3.65", "0.3.65"), ("", "0.2 or older")):
            with self.subTest(version):
                at = f"v{version}/"
                self.comfyui(at, version=version)
                self.assertEqual(self.look(at), ("old", self.root / at, said))
        self.comfyui("new/", version="1.0.0")
        self.assertEqual(self.look("new")[0], "good")

    def test_without_a_python_of_its_own(self):
        self.comfyui("ComfyUI/", python="", inner="")
        kind, path, version = self.look("ComfyUI")
        self.assertEqual((kind, path, version), ("no-python", self.root / "ComfyUI", "0.45.1"))

    def test_nothing_there(self):
        self.assertEqual(self.look()[0], "nothing")
        self.write("main.py")
        self.write("venv/Scripts/python.exe")  # any program can have a main.py
        self.assertEqual(self.look()[0], "nothing")
        self.comfyui("neighbour/ComfyUI_windows_portable/")
        self.write("neighbour/holiday/photo.jpg")
        self.assertEqual(self.look("neighbour/holiday")[0], "nothing")  # what lies beside the chosen folder was not meant

    def test_an_engine_that_is_still_being_put_in_place_is_none(self):
        self.comfyui("ComfyUI_windows_portable/")
        self.write("roodini-engine.json", '{"folder": "ComfyUI_windows_portable", "step": "unpacking"}')
        self.assertEqual(self.look("ComfyUI_windows_portable")[0], "nothing")

    def test_it_only_reads(self):
        self.comfyui("ComfyUI_windows_portable/")
        before = {p.relative_to(self.root): p.stat().st_mtime_ns for p in self.root.rglob("*")}
        self.look()
        self.assertEqual({p.relative_to(self.root): p.stat().st_mtime_ns for p in self.root.rglob("*")}, before)


class WordsTests(unittest.TestCase):
    def test_no_private_folder_in_the_texts(self):
        source = Path(logs.__file__).read_text(encoding="utf-8")
        self.assertFalse(re.search(r"Users\\\\\w", source))


if __name__ == "__main__":
    unittest.main()
