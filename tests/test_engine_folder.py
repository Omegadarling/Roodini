# SPDX-License-Identifier: Apache-2.0
"""What lies in the engine's folder: moving and deleting without losing anything, and what is missing from it."""

import contextlib
import errno
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from roodini import comfy_setup, engine_folder
from roodini.config import ENGINE_FOLDER
from tests.engine_stage import NEW, PACKED, files_below, write
from tests.test_engine_setup import junction

WINDOWS = sys.platform == "win32"


def born(folder, moment):
    """Let Windows say that this folder was made at ``moment``."""
    import _winapi
    import ctypes

    handle = _winapi.CreateFile(str(folder), 0x100, 7, 0, _winapi.OPEN_EXISTING, 0x02000000, 0)  # its dates, also of a folder
    try:
        when = ctypes.c_ulonglong(int((moment + 11644473600) * 10**7))
        assert ctypes.windll.kernel32.SetFileTime(ctypes.c_void_p(handle), ctypes.byref(when), None, None)
    finally:
        _winapi.CloseHandle(handle)


class FolderCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.waits = comfy_setup._Waits(lambda: False, None)
        for name, value in (("BRIEF", 0.05), ("PAUSE", 0.01)):
            patch = mock.patch.object(comfy_setup._Waits, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def engine(self, folder="place"):
        comfy = self.root / folder / ENGINE_FOLDER
        for name, text in NEW.items():
            write(comfy / name, text)
        return comfy


class DeleteAndMoveTests(FolderCase):
    def test_delete_takes_read_only_files_and_folders(self):
        write(self.root / "a/.git/objects/pack", "x")
        os.chmod(self.root / "a/.git/objects/pack", stat.S_IREAD)
        os.chmod(self.root / "a/.git", stat.S_IREAD | stat.S_IEXEC | (0 if WINDOWS else stat.S_IWRITE))
        engine_folder.delete(self.root / "a", self.waits)
        self.assertEqual(list(self.root.iterdir()), [])
        engine_folder.delete(self.root / "never there", self.waits)

    def test_delete_never_follows_a_link(self):
        write(self.root / "hers/deep/model.safetensors", "hers")
        write(self.root / "a/x", "x")
        junction(self.root / "a/models", self.root / "hers")
        junction(self.root / "b", self.root / "hers")
        engine_folder.delete(self.root / "a", self.waits)
        engine_folder.delete(self.root / "b", self.waits)
        self.assertEqual(files_below(self.root), {"hers/deep/model.safetensors": "hers"})

    def test_ways_longer_than_260_letters(self):
        deep = "/".join(["a long name of a folder in an add-on"] * 9)
        there = Path(engine_folder.long(self.root / "a" / deep))
        there.mkdir(parents=True)
        (there / "file.txt").write_text("deep", encoding="utf-8")
        self.assertEqual(list(engine_folder.files_in(self.root / "a")), [f"{deep}/file.txt"])
        engine_folder.move(self.root / "a", self.root / "b/c", self.waits)
        self.assertEqual(list(engine_folder.files_in(self.root)), [f"b/c/{deep}/file.txt"])
        engine_folder.delete(self.root / "b", self.waits)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_move_never_replaces_anything(self):
        write(self.root / "a/x", "new")
        write(self.root / "b/x", "old")
        with self.assertRaises(FileExistsError):
            engine_folder.move(self.root / "a", self.root / "b", self.waits)
        self.assertEqual(files_below(self.root), {"a/x": "new", "b/x": "old"})
        self.assertEqual(engine_folder.free_name(self.root, "b").name, "b-2")

    @unittest.skipUnless(WINDOWS, "only Windows keeps an open file from being moved")
    def test_one_open_file_holds_up_only_itself(self):
        for name in ("a/1", "a/deep/2", "a/deep/3", "a/other/4"):
            write(self.root / name, name)
        with open(self.root / "a/deep/2", "rb") as held:
            with self.assertRaises(PermissionError):
                engine_folder.move(self.root / "a", self.root / "b", self.waits)
            held.read(1)
        there = files_below(self.root)
        self.assertEqual(sorted(there.values()), ["a/1", "a/deep/2", "a/deep/3", "a/other/4"])  # each is in one place
        self.assertIn("a/deep/2", there)

    def test_a_folder_that_fills_again_while_it_is_deleted(self):
        write(self.root / "a/x", "x")
        real, late = os.rmdir, [self.root / "a/late"]

        def rmdir(path):
            if late:
                write(late.pop(), "a program wrote this just now")
                raise OSError(errno.ENOTEMPTY, "not empty", path)
            real(path)

        with mock.patch.object(engine_folder.os, "rmdir", rmdir), mock.patch.object(engine_folder.time, "sleep"):
            engine_folder.delete(self.root / "a", self.waits)
        self.assertFalse((self.root / "a").exists())


class OldEngineTests(FolderCase):
    """An engine steps aside and is sorted when its successor is there. What came with it goes, what is the person's stays."""

    def setUp(self):
        super().setUp()
        self.log = []
        self.comfy = self.engine()
        for name in NEW:
            os.utime(self.comfy / name, (PACKED, PACKED))
        engine_folder.note_files(self.comfy)

    def replace(self, used=True, **changed):
        """The old one steps aside, a new one comes, and what lies there is sorted. ``changed``: files of the new version."""
        engine_folder.step_aside(self.comfy, self.waits, self.log.append, used)
        self.assertEqual([name for name in files_below(self.root) if "python_embeded" in name and not name.endswith("files.txt")], [])
        for name, text in {**NEW, **changed}.items():
            if text is not None:
                write(self.comfy / name, text)
        engine_folder.note_files(self.comfy)
        engine_folder.put_back(self.comfy, ("roodini-nodes",), self.waits, self.log.append)

    def kept(self):
        return {name: text for name, text in files_below(self.comfy.parent).items() if name.startswith("kept")}

    def test_nothing_is_left_of_one_that_nobody_changed(self):
        for used in (True, False):
            self.replace(used)
            self.assertEqual((self.kept(), sorted(p.name for p in self.comfy.parent.iterdir())), ({}, [ENGINE_FOLDER]))

    def test_a_file_that_somebody_put_in_the_place_of_one_of_comfyuis(self):
        """From a zip, say: then it is even older than the engine. Two engines of one version differ only where somebody was."""
        for name in ("ComfyUI/comfy/samplers.py", "advanced/run_nvidia_gpu_fast.bat", "run_nvidia_gpu.bat"):
            os.utime(write(self.comfy / name, "hers"), (PACKED - 9e6, PACKED - 9e6))
        self.replace()
        self.assertEqual(self.kept(), {f"kept/other/{name}": "hers" for name in (
            "ComfyUI/comfy/samplers.py", "advanced/run_nvidia_gpu_fast.bat", "run_nvidia_gpu.bat")})
        self.assertEqual((self.comfy / "run_nvidia_gpu.bat").read_text(encoding="utf-8"), "as it came")

    def test_the_files_of_an_older_version_go_also_those_the_new_one_does_not_have(self):
        self.replace(**{"ComfyUI/comfyui_version.py": '__version__ = "0.46.0"', "ComfyUI/comfy/samplers.py": "newer",
                        "ComfyUI/folder_paths.py": None, "advanced/run_nvidia_gpu_fast.bat": "newer"})
        self.assertEqual(self.kept(), {})

    def test_what_somebody_changed_in_an_older_version_stays(self):
        later = time.time() + 7200
        for name in ("ComfyUI/comfy/samplers.py", "ComfyUI/folder_paths.py"):
            os.utime(write(self.comfy / name, "hers"), (later, later))
        self.replace(**{"ComfyUI/comfyui_version.py": '__version__ = "0.46.0"', "ComfyUI/comfy/samplers.py": "newer",
                        "ComfyUI/folder_paths.py": None})
        self.assertEqual(self.kept(), {f"kept/other/ComfyUI/{name}": "hers" for name in ("comfy/samplers.py", "folder_paths.py")})

    @unittest.skipUnless(WINDOWS, "only Windows tells when a folder was made")
    def test_what_somebody_changed_long_ago_in_an_engine_without_a_list_stays(self):
        """A Roodini from before the list put it there. When that was, only its folder tells."""
        (self.comfy / engine_folder.FILES_NOTE).unlink()
        changed = ("advanced/run_nvidia_gpu_fast.bat", "ComfyUI/comfy/samplers.py")
        for name in changed:
            os.utime(write(self.comfy / name, "hers"), (PACKED + 2e6, PACKED + 2e6))
        born(self.comfy, PACKED + 1e6)
        self.replace(**{"ComfyUI/comfyui_version.py": '__version__ = "0.46.0"', "ComfyUI/comfy/samplers.py": "newer",
                        "ComfyUI/folder_paths.py": "newer"})
        self.assertEqual(self.kept(), {f"kept/other/{name}": "hers" for name in changed})

    def test_a_half_engine_leaves_nothing_behind_but_what_somebody_put_there(self):
        """The file at which the unpacker was stopped is only half written, which makes it nobody's."""
        write(self.comfy / "ComfyUI/comfy/samplers.py", "ha")
        write(self.comfy / "ComfyUI/models/loras/mine.safetensors", "hers")
        self.replace(used=False)
        self.assertEqual(self.kept(), {})
        self.assertEqual((self.comfy / "ComfyUI/models/loras/mine.safetensors").read_text(encoding="utf-8"), "hers")

    def test_what_is_sorted_is_left_alone_from_then_on(self):
        """Also a start file that is called like one that came with the engine."""
        write(self.comfy / "run_nvidia_gpu.bat", "hers")
        self.replace()
        there = {"kept/other/run_nvidia_gpu.bat": "hers"}
        self.assertEqual(self.kept(), there)
        for _again in range(2):
            engine_folder.put_back(self.comfy, (), self.waits, self.log.append)
            self.assertEqual(self.kept(), there)
        write(self.comfy / "run_nvidia_gpu.bat", "hers too")
        self.replace()
        self.assertEqual(self.kept(), {**there, "kept/other-2/run_nvidia_gpu.bat": "hers too"})

    def test_the_list_of_her_other_model_folders_comes_back_also_after_taking_the_engine_off(self):
        """engine_removal leaves it among the other things."""
        write(self.comfy.parent / "kept/other/ComfyUI/extra_model_paths.yaml", "hers")
        write(self.comfy.parent / "kept/other/ComfyUI/styles.csv", "hers as well")
        engine_folder.put_back(self.comfy, (), self.waits, self.log.append)
        self.assertEqual((self.comfy / "ComfyUI/extra_model_paths.yaml").read_text(encoding="utf-8"), "hers")
        self.assertEqual(self.kept(), {"kept/other/ComfyUI/styles.csv": "hers as well"})
        write(self.comfy.parent / "kept/other/ComfyUI/extra_model_paths.yaml", "an older one")
        engine_folder.put_back(self.comfy, (), self.waits, self.log.append)
        self.assertEqual((self.comfy / "ComfyUI/extra_model_paths.yaml").read_text(encoding="utf-8"), "hers")

    def test_a_picture_that_is_saved_in_the_last_moment(self):
        real, late = os.rename, [self.comfy / "ComfyUI/output/late.png"]

        def rename(src, dst):
            real(src, dst)
            if late:
                write(late.pop(), "hers")

        with mock.patch.object(engine_folder.os, "rename", rename):
            engine_folder.step_aside(self.comfy, self.waits, self.log.append, True)
        self.assertEqual((self.comfy / "ComfyUI/output/late.png").read_text(encoding="utf-8"), "hers")

    @unittest.skipUnless(WINDOWS, "only Windows keeps an open file from being moved")
    def test_one_of_her_files_is_open_while_it_is_sorted(self):
        """What is still in the way then is sorted by the next start, which knows as much about it as this one."""
        for name in ("advanced/run_nvidia_gpu_fast.bat", "notes.txt", "run_nvidia_gpu.bat"):
            write(self.comfy / name, "hers")
        engine_folder.step_aside(self.comfy, self.waits, self.log.append, True)
        for name, text in NEW.items():
            write(self.comfy / name, text)
        engine_folder.note_files(self.comfy)
        with open(self.comfy.parent / "kept/engine/notes.txt", "rb") as held:
            with self.assertRaises(PermissionError):
                engine_folder.put_back(self.comfy, (), self.waits, self.log.append)
            held.read(1)
        engine_folder.put_back(self.comfy, (), self.waits, self.log.append)
        self.assertEqual(self.kept(), {f"kept/other/{name}": "hers" for name in (
            "advanced/run_nvidia_gpu_fast.bat", "notes.txt", "run_nvidia_gpu.bat")})

    @unittest.skipUnless(WINDOWS, "only Windows keeps an open file from being moved")
    def test_piece_by_piece_nothing_of_hers_is_taken_for_the_engines(self):
        """Somebody has a file open, first one of the person's and then one of ComfyUI's, and every start goes a little further."""
        for name in ("run_nvidia_gpu.bat", "advanced/run_nvidia_gpu_fast.bat", "ComfyUI/comfy/samplers.py", "ComfyUI/input/photo.png"):
            write(self.comfy / name, "hers")
        for name in ("ComfyUI/input/photo.png", "ComfyUI/comfy/samplers.py", "run_nvidia_gpu.bat"):
            place = next(self.comfy.parent.rglob(Path(name).name))
            with open(place, "rb") as held, contextlib.suppress(PermissionError):
                engine_folder.step_aside(self.comfy, self.waits, self.log.append, True)
                held.read(1)
        self.replace()
        self.assertEqual({Path(name).name for name in self.kept()}, {"run_nvidia_gpu.bat", "run_nvidia_gpu_fast.bat", "samplers.py"})
        self.assertEqual((self.comfy / "ComfyUI/input/photo.png").read_text(encoding="utf-8"), "hers")


class MissingTests(FolderCase):
    def test_the_list_of_its_files(self):
        comfy = self.engine()
        self.assertEqual(engine_folder.noted_files(comfy), [])
        self.assertEqual(engine_folder.note_files(comfy), len(NEW))
        self.assertEqual(engine_folder.noted_files(comfy), sorted(NEW))
        self.assertEqual(engine_folder.note_files(comfy), len(NEW))  # the list itself does not count

    def test_what_the_engine_needs_and_is_gone(self):
        comfy = self.engine()
        write(comfy / "python_embeded/Lib/site-packages/torch/lib/c10.dll", "x")
        write(comfy / "python_embeded/Scripts/pip.exe", "x")
        engine_folder.note_files(comfy)
        self.assertEqual(engine_folder.gone(comfy), [])
        for name in ("ComfyUI/models/configs/v1-inference.yaml", "ComfyUI/custom_nodes/websocket_image_save.py", "run_nvidia_gpu.bat",
                     "python_embeded/Scripts/pip.exe", "ComfyUI/input/example.png"):
            (comfy / name).unlink()
        self.assertEqual(engine_folder.gone(comfy), [])  # it starts without these, and people tidy up
        for name in ("python_embeded/Lib/site-packages/torch/lib/c10.dll", "ComfyUI/comfy/samplers.py"):
            (comfy / name).unlink()
        self.assertEqual(engine_folder.gone(comfy), ["ComfyUI/comfy/samplers.py", "python_embeded/Lib/site-packages/torch/lib/c10.dll"])

    def test_names_an_unpacker_printed(self):
        comfy = self.engine()
        write(comfy / "ComfyUI/input/Łuk.png", "x")
        there = [f"{ENGINE_FOLDER}/", f"{ENGINE_FOLDER}/ComfyUI/", *(f"{ENGINE_FOLDER}/{name}" for name in NEW)]
        # Letters the computer's alphabet does not have come as others, or as signs for "unreadable".
        self.assertEqual(engine_folder.not_there(comfy, [*there, f"{ENGINE_FOLDER}/ComfyUI/input/Luk.png",
                                                         f"{ENGINE_FOLDER}/ComfyUI/input/\ufffduk.png",
                                                         f"{ENGINE_FOLDER}/ComfyUI/input/\\305\\201uk.png"]), [])
        lost = [f"{ENGINE_FOLDER}/ComfyUI/comfy/lost.py", f"{ENGINE_FOLDER}/lost/too.txt"]
        self.assertEqual(engine_folder.not_there(comfy, [*there, *lost]), lost)
        self.assertEqual(engine_folder.not_there(self.root / "nothing" / ENGINE_FOLDER, lost), lost)


class InUseTests(FolderCase):
    def test_a_program_that_is_not_there_or_not_running(self):
        comfy = self.engine()
        self.assertFalse(engine_folder.in_use(comfy))
        os.chmod(comfy / "python_embeded/python.exe", stat.S_IREAD)
        # Windows has this one mark, and whatever loses it can be read. Elsewhere reading is a right of its own.
        with mock.patch.object(Path, "chmod", lambda path, mode: os.chmod(path, mode | stat.S_IREAD)):
            self.assertFalse(engine_folder.in_use(comfy))
        self.assertFalse(engine_folder.in_use(self.root / "nothing"))

    @unittest.skipUnless(WINDOWS, "Windows protects a program that runs")
    def test_a_program_that_runs(self):
        comfy = self.engine()
        program = comfy / "python_embeded" / "python.exe"
        program.write_bytes(Path(os.environ["SYSTEMROOT"], "System32", "PING.EXE").read_bytes())
        with subprocess.Popen([str(program), "-n", "30", "127.0.0.1"], stdout=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW) as proc:
            try:
                self.assertTrue(engine_folder.in_use(comfy))
            finally:
                proc.kill()
        self.waits.BRIEF = 5.0
        self.waits.until_over(lambda: ("held", "", 0) if engine_folder.in_use(comfy) else comfy_setup._FINE)


if __name__ == "__main__":
    unittest.main()
