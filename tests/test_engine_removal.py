# SPDX-License-Identifier: Apache-2.0
"""Taking the engine off again (roodini.engine_removal): everything of Roodini's goes, nothing of the person's does, whatever is linked,
held or cut off in the middle. Small made-up engines in a temporary folder."""

import errno
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from roodini import catalog, comfy_setup, engine_removal
from roodini.config import ENGINE_FOLDER, comfy_layout, engine_state
from roodini.engine_removal import Busy, begun, is_link, ours, take_off, walk
from roodini.shared_files import hold

PARTS = {"inpaint/big-lama.pt", "unet/RORem-unet.safetensors", "clip/clip_l.safetensors"}
SHIPPED = (  # path below the engine's folder
    "python_embeded/python.exe", "python_embeded/Lib/site-packages/torch/lib/torch_cpu.dll", "run_nvidia_gpu.bat", "README_VERY_IMPORTANT.txt",
    "update/update.py", "ComfyUI/main.py", "ComfyUI/requirements.txt", "ComfyUI/models/checkpoints/put_checkpoints_here", "ComfyUI/models/configs/v1-inference.yaml",
    "ComfyUI/input/example.png", "ComfyUI/output/_output_images_will_be_put_here", "ComfyUI/custom_nodes/websocket_image_save.py",
    "ComfyUI/custom_nodes/__pycache__/x.pyc", "ComfyUI/user/comfyui_8188.log", "ComfyUI/user/comfyui.db", "ComfyUI/user/comfyui.db-wal", "ComfyUI/user/used_headlessly",
    "ComfyUI/default_workflow.json", "ComfyUI/extra_model_paths.yaml.example", "ComfyUI/models/vae_approx/taesdxl_decoder.safetensors",
    "ComfyUI/models/vae_approx/put_taesd_encoder_pth_and_taesd_decoder_pth_here")
OURS = ("ComfyUI/models/inpaint/big-lama.pt", "ComfyUI/models/unet/RORem-unet.safetensors.part", "ComfyUI/custom_nodes/comfyui-inpaint-nodes/nodes.py",
        "ComfyUI/custom_nodes/comfyui-inpaint-nodes/.roodini-commit", "ComfyUI/custom_nodes/roodini-nodes/VERSION", "ComfyUI/input/roodini/a.png", "ComfyUI/output/openfill/b.png", "ComfyUI/temp/c.png")
HERS = {  # where it lies: where it is kept
    "ComfyUI/models/checkpoints/myown.safetensors": "kept/models/checkpoints/myown.safetensors", "ComfyUI/models/loras/pet.safetensors.part": "kept/models/loras/pet.safetensors.part",
    "ComfyUI/user/default/workflows/evening.json": "kept/user/default/workflows/evening.json", "ComfyUI/output/result.png": "kept/output/result.png",
    "ComfyUI/input/holiday.png": "kept/input/holiday.png", "ComfyUI/custom_nodes/somebodys-nodes/__init__.py": "kept-add-ons/somebodys-nodes/__init__.py",
    "ComfyUI/extra_model_paths.yaml": "kept/other/ComfyUI/extra_model_paths.yaml", "ComfyUI/loose.json": "kept/other/ComfyUI/loose.json",
    "my notes.txt": "kept/other/my notes.txt"}
# What lies in ComfyUI's own folder in a real engine of 0.45.0.
REAL = (
    ".ci", ".git", ".github", "alembic_db", "api_server", "app", "blueprints", "comfy", "comfy_api", "comfy_api_nodes", "comfy_config",
    "comfy_execution", "comfy_extras", "middleware", "script_examples", "temp", "tests", "tests-unit", "utils", "__pycache__")
REAL_FILES = (
    ".coderabbit.yaml", ".comfy_environment", ".gitattributes", ".gitignore", ".spectral.yaml", "AGENTS.md", "agent_requirements.txt", "alembic.ini",
    "CODEOWNERS", "comfyui_version.py", "CONTRIBUTING.md", "cuda_malloc.py", "default_workflow.json", "execution.py",
    "extra_model_paths.yaml.example", "folder_paths.py", "hook_breaker_ac10a0.py", "latent_preview.py", "LICENSE", "main.py",
    "manager_requirements.txt", "nodes.py", "node_helpers.py", "openapi.yaml", "protocol.py", "pyproject.toml", "pytest.ini", "QUANTIZATION.md",
    "README.md", "requirements.txt", "SECURITY.md", "server.py", "comfyui.log", "comfyui.prev.log")
REAL_MODELS = [f"configs/{n}.yaml" for n in ("anything_v3", "v1-inference", "v1-inference_clip_skip_2", "v1-inference_clip_skip_2_fp16", "v1-inference_fp16",
                                             "v1-inpainting-inference", "v2-inference-v", "v2-inference-v_fp32", "v2-inference", "v2-inference_fp32",
                                             "v2-inpainting-inference")] + [f"vae_approx/{n}_{d}coder.safetensors" for n in ("taef1", "taesd", "taesdxl") for d in ("en", "de")]
REAL_START = ("run_nvidia_gpu.bat", "advanced/run_cpu.bat", "advanced/run_nvidia_gpu_disable_api_nodes.bat", "advanced/run_nvidia_gpu_fast_fp16_accumulation.bat")


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()  # on a Mac a link leads there
        self.place = self.root / "Roodini" / "ComfyUI"
        self.comfy = self.place / ENGINE_FOLDER
        p = patch.object(engine_removal.legacy, "managed_engine_dirs", lambda: [self.root / "nowhere"])
        p.start()
        self.addCleanup(p.stop)

    def write(self, *names, text="x" * 10):
        for name in names:
            path = self.comfy / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def engine(self, *more, state=True):
        self.write(*SHIPPED, *OURS, *more)
        if state:
            comfy_setup.set_engine(self.place, folder=ENGINE_FOLDER, step="done", version="v0.45.0")

    def note(self):
        """What a setup writes down when it has unpacked the engine."""
        self.write(engine_removal.FILES_NOTE, text="\n".join(SHIPPED) + "\n")

    def off(self, **k):
        return take_off(self.place, PARTS, wait=k.pop("wait", 0.3), **k)

    def left(self):
        return sorted(p.relative_to(self.place).as_posix() for p in walk(self.place)) if self.place.exists() else []


class WhoseIsIt(Case):
    def test_only_an_engine_roodini_put_in_place(self):
        self.engine(state=False)
        self.assertFalse(ours(self.comfy))
        with self.assertRaises(ValueError):
            self.off()
        self.assertTrue((self.comfy / "ComfyUI/main.py").exists())
        comfy_setup.set_engine(self.place, folder=ENGINE_FOLDER, step="done")
        self.assertTrue(ours(self.comfy))
        self.assertFalse(ours(self.place))
        self.assertFalse(ours(self.root / "D" / "ComfyUI"))
        (self.place / "roodini-engine.json").unlink()
        self.assertFalse(ours(self.comfy))
        self.write(engine_removal.FILES_NOTE)
        self.assertTrue(ours(self.comfy), "the note lies in it")

    def test_an_older_one_by_its_place(self):
        """0.52 and before wrote nothing beside the engine."""
        self.engine(state=False)
        with patch.object(engine_removal.legacy, "managed_engine_dirs", lambda: [self.place]):
            self.assertTrue(ours(self.comfy))
            self.off()
        self.assertFalse(self.place.exists())


class TakeOff(Case):
    def test_nothing_is_left_of_an_engine_nobody_added_to(self):
        self.engine()
        said = []
        done = self.off(say=lambda n, of: said.append((n, of)))
        self.assertEqual((done.freed, done.kept), (10 * len(SHIPPED + OURS), ""))
        self.assertFalse((self.root / "Roodini").exists())
        self.assertEqual(said[-1], (len(SHIPPED + OURS),) * 2)

    def test_what_is_hers_is_kept(self):
        self.engine(*HERS)
        done = self.off()
        self.assertEqual(self.left(), sorted(HERS.values()))
        self.assertEqual(done.kept, str(self.place))
        self.assertEqual((self.place / "kept/output/result.png").read_text(), "x" * 10)

    def test_one_folder_is_named_when_one_is_all(self):
        self.engine("ComfyUI/output/result.png")
        self.assertEqual(self.off().kept, str(self.place / "kept"))

    def test_what_did_not_come_with_the_engine_is_hers_wherever_it_lies(self):
        self.engine(*HERS)
        self.note()
        self.write("ComfyUI/comfy/my_patch.py", "ComfyUI/a folder/x.txt", "ComfyUI/comfy/__pycache__/a.pyc", "ComfyUI/temp/b.png", "update/current_requirements.txt")
        self.off()
        self.assertEqual(self.left(), sorted([*HERS.values(), "kept/other/ComfyUI/a folder/x.txt", "kept/other/ComfyUI/comfy/my_patch.py"]))

    def test_what_came_with_it_and_was_changed_since_is_hers_too(self):
        """People change the start files, and draw into the example."""
        self.engine()
        self.note()
        changed = ("run_nvidia_gpu.bat", "ComfyUI/input/example.png")
        for name in (*changed, "ComfyUI/main.py", "python_embeded/python.exe"):
            os.utime(self.comfy / name, (time.time() + 60,) * 2)
        self.off()
        self.assertEqual(self.left(), ["kept/input/example.png", "kept/other/run_nvidia_gpu.bat"])

    def test_a_real_engine_of_an_older_roodini_goes_completely(self):
        """It has no note of what came with it. Its names are known, so nothing of it is put aside as if it were hers."""
        self.engine(*REAL_START, *(f"ComfyUI/{n}/x.py" for n in REAL), *(f"ComfyUI/{n}" for n in REAL_FILES), *(f"ComfyUI/models/{n}" for n in REAL_MODELS))
        self.assertEqual(self.off().kept, "")
        self.assertFalse(self.place.exists())

    def test_what_it_writes_while_it_works_is_not_hers(self):
        self.engine("ComfyUI/comfyui.log", "ComfyUI/comfy/__pycache__/ops.pyc", "ComfyUI/user/comfyui_8188.prev.log", "ComfyUI/user/comfyui.db-shm")
        self.note()
        self.assertEqual(self.off().kept, "")

    def test_in_an_older_one_everything_with_another_name_is_hers(self):
        hers = {"ComfyUI/my workflows/evening.json": "other/ComfyUI/my workflows/evening.json", "ComfyUI/start.py": "other/ComfyUI/start.py",
                "run_my_way.bat": "other/run_my_way.bat", "advanced/run_lowvram.bat": "other/advanced/run_lowvram.bat",
                "ComfyUI/models/configs/of my own.yaml": "models/configs/of my own.yaml", "ComfyUI/models/vae_approx/taesd3_decoder.pth": "models/vae_approx/taesd3_decoder.pth"}
        self.engine(*REAL_START, *hers)
        for name in ("run_nvidia_gpu.bat", "advanced/run_cpu.bat", "ComfyUI/input/example.png"):  # changed a while after the archive was packed
            os.utime(self.comfy / name, (time.time() + 600,) * 2)
        self.off()
        self.assertEqual(self.left(), sorted(["kept/" + where for where in hers.values()] + ["kept/other/run_nvidia_gpu.bat", "kept/other/advanced/run_cpu.bat", "kept/input/example.png"]))

    def test_an_add_on_of_ours_that_she_has_changed_is_hers(self):
        self.engine()
        pack = self.comfy / "ComfyUI/custom_nodes/comfyui-inpaint-nodes"
        os.utime(pack / "nodes.py", (time.time() + 60,) * 2)
        self.off()
        self.assertEqual(self.left(), ["kept-add-ons/comfyui-inpaint-nodes/.roodini-commit", "kept-add-ons/comfyui-inpaint-nodes/nodes.py"])

    def test_two_engines_each_by_its_own_note(self):
        """One was being replaced by a newer one when the computer went off. What only the old one brought is not hers."""
        self.engine("ComfyUI/comfy/old.py", "ComfyUI/output/result.png")
        self.write(engine_removal.FILES_NOTE, text="\n".join([*SHIPPED, "ComfyUI/comfy/old.py"]) + "\n")
        (self.place / "kept").mkdir()
        self.comfy.rename(self.place / "kept" / "engine")
        self.engine()
        self.note()
        self.off()
        self.assertEqual(self.left(), ["kept/output/result.png"])

    def test_an_add_on_of_the_same_name_from_elsewhere_is_hers(self):
        self.engine()
        (self.comfy / "ComfyUI/custom_nodes/comfyui-inpaint-nodes/.roodini-commit").unlink()
        self.off()
        self.assertEqual(self.left(), ["kept-add-ons/comfyui-inpaint-nodes/nodes.py"])

    def test_one_that_was_being_replaced_goes_too(self):
        """A repair was cut off: the engine lies in "kept" without its Python, but with every model."""
        self.engine(*HERS)
        aside = self.place / "kept" / "engine"
        aside.parent.mkdir(parents=True)
        self.comfy.rename(aside)
        comfy_setup.set_engine(self.place, folder=ENGINE_FOLDER, step="unpacking")
        done = self.off()
        self.assertEqual(self.left(), sorted(HERS.values()))
        self.assertGreater(done.freed, 0)

    def test_an_engine_that_was_moved_and_linked_is_not_taken_apart(self):
        self.engine(*HERS)
        real = self.root / "big drive" / ENGINE_FOLDER
        real.parent.mkdir()
        self.comfy.rename(real)
        self.link(self.comfy, real)
        before = len(list(walk(real)))
        done = self.off()
        self.assertEqual((len(list(walk(real))), done.freed, self.comfy.exists()), (before, 0, False))
        self.assertEqual(os.path.normcase(done.kept), os.path.normcase(str(real)), "it says where it lies")

    def test_the_same_name_twice_keeps_both(self):
        self.engine("ComfyUI/output/result.png")
        (self.place / "kept/output").mkdir(parents=True)
        (self.place / "kept/output/result.png").write_text("from last time")
        self.off()
        self.assertEqual([(p, (self.place / p).read_text()) for p in self.left()], [("kept/output/result (2).png", "x" * 10), ("kept/output/result.png", "from last time")])

    def test_other_things_beside_the_engine_stay(self):
        self.engine()
        (self.place / "letter.txt").write_text("hers")
        self.off()
        self.assertEqual(self.left(), ["letter.txt"])

    def test_an_archive_that_waits_there_goes_too(self):
        self.engine()
        (self.place / ".download").mkdir()
        (self.place / ".download/engine.7z.part").write_text("x" * 100)
        self.assertEqual(self.off().freed, 10 * len(SHIPPED + OURS) + 100)
        self.assertFalse(self.place.exists())

    @unittest.skipUnless(sys.platform == "win32", "Windows' own limit")
    def test_deeper_than_windows_usually_goes(self):
        self.engine()
        deep = "/".join(["a folder with quite a long name"] * 9) + "/picture.png"
        path = Path(engine_removal._long(self.comfy / "ComfyUI/output" / deep))
        path.parent.mkdir(parents=True)
        path.write_text("hers")
        self.off()
        kept = Path(engine_removal._long(self.place / "kept/output" / deep))
        self.assertEqual(kept.read_text(), "hers")
        shutil.rmtree(engine_removal._long(self.place))

    def test_a_drive_that_is_full_to_the_last_byte(self):
        """That is when somebody wants the room back. The first step is a note of a few bytes, and it must not fail for that."""
        self.engine("ComfyUI/output/result.png")
        big = self.comfy / "python_embeded/Lib/site-packages/torch/lib/torch_cpu.dll"
        big.write_text("x" * 1000)
        real = comfy_setup.set_engine

        def noted(*args, **said):
            if big.exists():
                raise OSError(errno.ENOSPC, "full")
            return real(*args, **said)

        with patch.object(comfy_setup, "set_engine", noted):
            self.off()
        self.assertEqual(self.left(), ["kept/output/result.png"])

    def test_a_read_only_file(self):
        self.engine()
        os.chmod(self.comfy / "ComfyUI/main.py", 0o444)
        self.off()
        self.assertFalse(self.place.exists())

    def test_a_linked_folder_is_not_followed(self):
        """Her models lie on another drive: the link goes, every file behind it stays, also one with the name of a part."""
        self.engine()
        real = self.root / "big drive"
        (real / "inpaint").mkdir(parents=True)
        (real / "inpaint/big-lama.pt").write_text("hers")
        (real / "checkpoints").mkdir()
        (real / "checkpoints/x.safetensors").write_text("hers")
        for path in walk(self.comfy / "ComfyUI/models"):
            path.unlink()
        engine_removal._delete_folders(self.comfy / "ComfyUI/models", 0)
        self.link(self.comfy / "ComfyUI/models", real)
        self.link(self.comfy / "ComfyUI/output/pictures", real)
        done = self.off()
        self.assertEqual(sorted(p.name for p in walk(real)), ["big-lama.pt", "x.safetensors"])
        self.assertEqual(self.left(), ["kept/output/pictures"])  # the link itself is hers, too
        self.assertTrue(is_link(self.place / "kept/output/pictures"))
        self.assertTrue(done.kept)

    def link(self, at, to):
        at.parent.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            import _winapi

            _winapi.CreateJunction(str(to), str(at))  # what "mklink /J" makes; it needs no rights
        else:
            at.symlink_to(to, target_is_directory=True)


class WhichFiles(Case):
    def test_a_file_that_another_model_needs_too_stays_with_it(self):
        def entry(model, *files):
            return SimpleNamespace(id=model, files=tuple(catalog.FileSpec("checkpoint", "https://example.invalid/" + f, f, 10) for f in files), requires_nodes=(), requires_models=())

        entries = [entry("lama-big", "inpaint/big-lama.pt"), entry("rorem-sdxl", "unet/RORem-unet.safetensors", "clip/clip_l.safetensors"),
                   entry("a-model-of-hers", "unet/hers.safetensors", "clip/clip_l.safetensors")]
        self.engine("ComfyUI/models/clip/clip_l.safetensors")
        self.assertEqual(engine_removal.part_files(entries, self.comfy), PARTS, "hers is not there")
        self.write("ComfyUI/models/unet/hers.safetensors")
        parts = engine_removal.part_files(entries, self.comfy)
        self.assertEqual(parts, PARTS - {"clip/clip_l.safetensors"})
        take_off(self.place, parts, wait=0.3)
        self.assertEqual(self.left(), ["kept/models/clip/clip_l.safetensors", "kept/models/unet/hers.safetensors"])


class CutOff(Case):
    def test_from_the_first_moment_it_is_no_engine_any_more(self):
        self.engine()
        with patch.object(engine_removal, "hers", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.off()
        self.assertIsNone(comfy_layout(self.comfy))
        self.assertGreater(begun(self.place), 0)
        self.assertEqual(engine_state(self.place)["step"], "loading")

    def test_the_next_call_goes_on_and_nothing_of_hers_is_lost(self):
        """Cut off after every single step of the way, in an engine that says what came with it and in an older one."""
        for i in range(0, 2 * (len(SHIPPED + OURS) + len(HERS)), 3):
            cut, noted = divmod(i, 2)
            self.engine(*HERS)
            if noted:
                self.note()
            real, count = engine_removal.patiently, [0]

            def cutting(do, path, end, count=count, cut=cut, real=real):
                count[0] += 1
                if count[0] > cut:
                    raise KeyboardInterrupt
                real(do, path, end)

            with self.subTest(cut=cut, noted=noted):
                with patch.object(engine_removal, "patiently", cutting), self.assertRaises(KeyboardInterrupt):
                    self.off()
                (self.assertGreater if cut else self.assertEqual)(begun(self.place), 0)  # the first step is the note itself
                self.off()
                self.assertEqual(self.left(), sorted(HERS.values()))
                self.assertEqual(begun(self.place), 0)
            shutil.rmtree(self.place)

    @unittest.skipUnless(sys.platform == "win32", "elsewhere an open file can be deleted")
    def test_a_held_file_is_a_reason_not_the_end(self):
        self.engine()
        with open(self.comfy / "python_embeded/python.exe", "rb"), self.assertRaises(Busy) as error:
            self.off(wait=0.2)
        self.assertIn("python.exe", str(error.exception))
        self.off()
        self.assertFalse(self.place.exists())

    @unittest.skipUnless(sys.platform == "win32", "elsewhere an open file can be replaced")
    def test_a_scanner_that_holds_roodinis_own_note(self):
        """At the first step and at the last one: the call waits for it, and says that it is held when that takes too long."""
        self.engine()
        note = self.place / "roodini-engine.json"
        with open(note, "rb"), self.assertRaises(Busy):
            self.off(wait=0.2)
        self.assertIsNotNone(comfy_layout(self.comfy), "nothing was touched")
        real, held = engine_removal._delete_folders, []

        def folders(folder, end):
            real(folder, end)
            if folder.name == ENGINE_FOLDER and not held:
                held.append(open(note, "rb"))  # noqa: SIM115 - a scanner looks at it just now

        with patch.object(engine_removal, "_delete_folders", folders), self.assertRaises(Busy):
            self.off(wait=0.2)
        held[0].close()
        self.assertGreater(begun(self.place), 0)
        self.off()
        self.assertFalse(self.place.exists())

    def test_a_folder_that_does_not_get_empty_at_once(self):
        """A scanner still has a file open that was deleted: Windows calls the folder not empty for as long."""
        self.engine()
        real, left = os.rmdir, [3]

        def rmdir(path):
            if Path(path).name == "torch" and left[0]:
                left[0] -= 1
                raise OSError(errno.ENOTEMPTY, "not empty")
            real(path)

        with patch.object(engine_removal.os, "rmdir", rmdir):
            self.off(wait=5)
        self.assertEqual((left[0], self.place.exists()), (0, False))

    def test_somebody_writes_there_meanwhile(self):
        """That is no fault of Roodini's: the call says that it is held, and the next one keeps what has come."""
        self.engine()
        real = engine_removal._delete_folders

        def writes(folder, end):
            if folder.name == "output" and not (folder / "just now.png").exists():
                folder.mkdir(exist_ok=True)
                (folder / "just now.png").write_text("hers")
            real(folder, end)

        with patch.object(engine_removal, "_delete_folders", writes), self.assertRaises(Busy):
            self.off()
        self.assertGreater(begun(self.place), 0)
        self.off()
        self.assertEqual(self.left(), ["kept/output/just now.png"])

    def test_what_cannot_be_put_aside_is_not_deleted_either(self):
        self.engine("ComfyUI/output/result.png")
        real = os.replace

        def replace(src, to):
            if Path(src).name == "result.png":
                raise FileNotFoundError(2, "too long for Windows")
            real(src, to)

        with patch.object(engine_removal.os, "replace", replace), self.assertRaises(Busy):
            self.off()
        self.assertTrue((self.comfy / "ComfyUI/output/result.png").exists())
        self.off()
        self.assertEqual(self.left(), ["kept/output/result.png"])

    def test_an_engine_that_came_afterwards_is_not_the_one(self):
        """GIMP's Roodini may put a new one there while this one waits for its next start."""
        self.engine()
        with patch.object(engine_removal, "hers", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.off()
        self.assertGreater(begun(self.place), 0)
        with patch.object(comfy_setup.time, "time", return_value=time.time() + 60):
            comfy_setup.set_engine(self.place, step="unpacking")
        self.assertEqual(begun(self.place), 0)

    def test_never_beside_another_roodini(self):
        self.engine()
        lock = hold(self.place / engine_removal.LOCK)
        with self.assertRaises(Busy):
            self.off()
        self.assertIsNotNone(comfy_layout(self.comfy))
        lock.close()


if __name__ == "__main__":
    unittest.main()
