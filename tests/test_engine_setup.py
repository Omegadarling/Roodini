# SPDX-License-Identifier: Apache-2.0
"""Putting Roodini's own engine in place: the five steps, cut anywhere; what is the person's; unpacking, add-ons and the test."""

import contextlib
import errno
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from roodini import comfy_setup, downloads, engine_folder, hardware
from roodini.comfy_setup import StepError
from roodini.config import ENGINE_FOLDER, comfy_layout, engine_state, raw_layout
from tests import engine_logs as logs
from tests.engine_stage import (
    COMMIT,
    HERS,
    INPAINT,
    NEW,
    OLD,
    PYTHON,
    WHEEL,
    Cut,
    Stage,
    files_below,
    held,
    packed,
    says,
    write,
)

WINDOWS = sys.platform == "win32"


def junction(link: Path, target: Path) -> None:
    """A link to a folder that needs no rights on Windows either."""
    link.parent.mkdir(parents=True, exist_ok=True)
    if WINDOWS:
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


class StepsTests(unittest.TestCase):
    def test_from_nothing_to_an_engine(self):
        stage, noted = Stage(self), []
        real = comfy_setup.set_engine

        def note(place, **changes):
            noted.append(changes.get("step"))
            said = real(place, **changes)
            if said["step"] != "done":
                self.assertIsNone(comfy_layout(stage.comfy))  # nobody starts a half one
            return said

        with mock.patch.object(comfy_setup, "set_engine", note):
            self.assertEqual(stage.go(), stage.comfy)
        self.assertEqual(noted, list(comfy_setup.STEPS))
        stage.finished(self)
        said = engine_state(stage.place)
        self.assertEqual({k: said[k] for k in ("version", "build", "device", "memory", "driver", "cpu", "why", "tested")},
                         {"version": "v0.45.0", "build": "nvidia", "device": "cuda:0 card", "memory": 8188, "driver": "591.44",
                          "cpu": False, "why": "", "tested": 5.0})
        words = [state for i, (state, _d, _t) in enumerate(stage.said) if i == 0 or stage.said[i - 1][0] != state]
        self.assertEqual(words, ["downloading", "verifying", "unpacking", "trying"])
        counts = [(done, total) for state, done, total in stage.said if state == "unpacking"]
        self.assertEqual((counts[0], counts[-1]), ((0, len(NEW)), (len(NEW), len(NEW))))
        self.assertEqual(stage.loads, [("engine_nvidia.7z", 0)])

    def test_cut_at_every_step(self):
        """The computer goes off once, at a write, a move, a deletion or a file. The next start always ends in the same. With
        ROODINI_ALL_CUTS set it is tried at every single one (before a release), else at every second or fourth."""
        for name, prepare, fresh in (("new", lambda _s: None, ""), ("repair", lambda s: s.old_engine(state={"step": "done"}), "7"),
                                     ("again", lambda s: s.old_engine(state={"step": "unpacking", "used": True}), "")):
            whole = Stage(self)
            prepare(whole)
            whole.go(fresh)
            hers = name != "new"
            whole.finished(self, hers)
            for at in range(1, whole.steps + 1, 1 if os.environ.get("ROODINI_ALL_CUTS") else 2 if name == "repair" else 4):
                with self.subTest(name, at=at):
                    stage = Stage(self)
                    prepare(stage)
                    stage.cut_at = at
                    with self.assertRaises(Cut):
                        stage.go(fresh)
                    there = files_below(stage.place)
                    self.assertEqual(len(stage.where_hers_are(there)), len(HERS) if hers else 0)
                    if comfy_layout(stage.comfy) is not None:  # then it is whole: the old one, or the new one
                        old = {name: text for name, text in OLD.items() if name not in HERS}
                        self.assertTrue(any(all(there.get(f"{ENGINE_FOLDER}/{name}") == text for name, text in engine.items())
                                            for engine in (stage.new, old)))
                    sent = sum(len(stage.archive) - have for _name, have in stage.loads)
                    stage.go("" if engine_state(stage.place).get("fresh") == fresh else fresh)  # as the worker does
                    stage.finished(self, hers)
                    self.assertEqual(engine_state(stage.place).get("fresh") or "", fresh)
                    sent += sum(len(stage.archive) - have for _name, have in stage.loads[1:])
                    self.assertLessEqual(sent, 2 * len(stage.archive))  # only what was not written yet comes twice
                    self.assertLessEqual(len(stage.loads), 2)

    def test_somebody_goes_back_to_an_older_version_after_a_cut(self):
        """Wherever the computer went off: a Roodini of 0.52 that is asked to put the engine in place makes a whole one, and
        deletes none of the person's files, although it knows nothing of the five steps."""
        def as_052(stage):  # comfy_setup.run_setup of that version, as far as it goes about the folder
            marks = [stage.place / name for name in (".roodini-unpacking", ".openfill-unpacking") if (stage.place / name).exists()]
            for mark in marks:
                shutil.rmtree(stage.comfy, ignore_errors=True)
                mark.unlink()
            if raw_layout(stage.comfy) is None:
                stage.fetch(stage.manifest.archive_url, stage.place / ".download" / stage.manifest.archive_name)
                shutil.rmtree(stage.comfy, ignore_errors=True)
                with zipfile.ZipFile(stage.place / ".download" / stage.manifest.archive_name) as z:
                    z.extractall(stage.place)
            stage.parts(stage.comfy)

        for name, prepare in (("new", lambda _s: None), ("repair", lambda s: s.old_engine(state={"step": "done"}))):
            whole = Stage(self)
            prepare(whole)
            whole.go("7")
            hers, steps = len(HERS) if name == "repair" else 0, whole.steps
            for at in range(1, steps + 1, 1 if os.environ.get("ROODINI_ALL_CUTS") else 3):
                with self.subTest(name, at=at):
                    stage = Stage(self)
                    prepare(stage)
                    stage.cut_at = at
                    with self.assertRaises(Cut):
                        stage.go("7")
                    stage.cut_at = 0
                    as_052(stage)
                    there = files_below(stage.place)
                    self.assertEqual(len(stage.where_hers_are(there)), hers)
                    engines = (stage.new, {file: text for file, text in OLD.items() if file not in HERS and INPAINT not in file})
                    self.assertTrue(any(all(there.get(f"{ENGINE_FOLDER}/{file}", "").replace("hers: ", "") in (text, file)
                                            for file, text in engine.items()) for engine in engines))
                    with mock.patch.object(comfy_setup, "default_install_dir", lambda s=stage: s.place):
                        stage.go("8")  # and forward again
                    self.assertEqual(len(stage.where_hers_are()), hers)
                    self.assertIsNotNone(comfy_layout(stage.comfy))

    def test_do_it_again_loads_nothing(self):
        stage = Stage(self)
        for press in ("1", "2"):
            with self.assertRaises(StepError) as cm:
                stage.go(press, try_out=mock.Mock(side_effect=StepError("damaged", "no module")))
            self.assertEqual(cm.exception.code, "damaged")
            self.assertEqual((engine_state(stage.place)["step"], engine_state(stage.place)["failed"]), ("trying", "damaged"))
            self.assertIsNone(comfy_layout(stage.comfy))
        stage.go("3")
        self.assertEqual(stage.loads, [("engine_nvidia.7z", 0)])
        stage.finished(self)

    def test_the_same_press_goes_on_and_a_new_one_begins_anew(self):
        stage = Stage(self)
        unpacked = []
        stage.on_file = unpacked.append
        with self.assertRaises(StepError):
            stage.go("1", try_out=mock.Mock(side_effect=StepError("crash")))
        self.assertEqual(len(unpacked), len(NEW))
        stage.go("1")  # after a restart of the worker, without another press
        self.assertEqual((len(unpacked), stage.tests), (len(NEW), 1))
        stage.go("1")  # there it is: only what is missing, and the test
        self.assertEqual((len(unpacked), stage.tests), (len(NEW), 2))
        stage.go("2")
        self.assertEqual((len(unpacked), stage.tests), (2 * len(NEW), 3))
        self.assertEqual(engine_state(stage.place)["fresh"], "2")

    def test_a_working_engine_stays_in_use_until_its_successor_is_here(self):
        stage = Stage(self)
        stage.old_engine(state={"step": "done", "version": "v0.44.0"})
        order = []

        def fetch(*args, **kw):
            self.assertIsNotNone(comfy_layout(stage.comfy))
            stage.fetch(*args, **kw)
            order.append("loaded")

        def make_way():
            order.append("asked to end")
            self.assertTrue((stage.comfy / "python_embeded" / "python.exe").is_file())

        stage.cut_while_it_loads("1", make_way=make_way)
        self.assertEqual(order, [])
        said = engine_state(stage.place)
        self.assertEqual((said["step"], said["version"], said["coming"]), ("done", "v0.44.0", stage.manifest.archive_sha256))
        self.assertIsNotNone(comfy_layout(stage.comfy))
        stage.go("1", fetch=fetch, make_way=make_way)
        self.assertEqual(order[:2], ["loaded", "asked to end"])
        stage.finished(self, hers=True)

    def test_what_was_loaded_of_another_build_goes(self):
        stage = Stage(self)
        stage.cut_while_it_loads("1")
        self.assertEqual([p.name for p in (stage.place / ".download").iterdir()], ["engine_nvidia.7z.part"])
        stage.publish("cu126")
        stage.go("2")
        self.assertEqual(stage.loads[-1], ("engine_cu126.7z", 0))
        stage.finished(self)
        self.assertEqual(engine_state(stage.place)["build"], "cu126")

    def test_another_version_under_the_same_name_does_not_go_on_with_the_old_bytes(self):
        stage = Stage(self)
        stage.cut_while_it_loads()
        stage.new["ComfyUI/folder_paths.py"] = "newer"
        stage.publish(version="v0.46.0")
        part = stage.place / ".download" / "engine_nvidia.7z.part"
        self.assertTrue(part.is_file())
        seen = []

        def fetch(url, dest, *more):
            seen.append(part.exists())
            stage.fetch(url, dest, *more)

        stage.go(fetch=fetch)
        self.assertEqual(seen, [False])
        stage.finished(self)

    def test_what_a_power_cut_after_unpacking_spoiled_is_unpacked_once_more_by_itself(self):
        """Windows had not written every file yet. The archive is still there, so nobody is asked and nothing is loaded."""
        for step in ("parts", "trying"):
            for whole, starts in (("scanner", False), ("unknown", False), ("damaged", True)):
                with self.subTest(step, reason=whole):
                    stage = Stage(self)
                    with self.assertRaises(Cut):
                        stage.go("1", **{"parts" if step == "parts" else "try_out": mock.Mock(side_effect=Cut)})
                    self.assertEqual(engine_state(stage.place)["step"], step)
                    write(stage.comfy / "ComfyUI/comfy/samplers.py", "\0\0\0")
                    unpacked = []
                    stage.on_file = unpacked.append

                    def try_out(comfy, stage=stage, reason=whole, starts=starts, unpacked=unpacked):
                        if not unpacked or not starts:
                            raise StepError(reason, "zeros")
                        return stage.try_out(comfy)

                    if starts:
                        stage.go("1", try_out=try_out)
                        stage.finished(self)
                    else:  # it was not the power cut: once is enough, and then it is told
                        for _start_of_the_worker in range(2):
                            with self.assertRaises(StepError):
                                stage.go("1", try_out=try_out)
                        self.assertEqual(engine_state(stage.place)["failed"], whole)
                    self.assertEqual((len(unpacked), len(stage.loads)), (len(NEW), 1))

    def test_a_reason_another_copy_does_not_help_against_is_told_at_once(self):
        stage = Stage(self)
        with self.assertRaises(Cut):
            stage.go(try_out=mock.Mock(side_effect=Cut))
        stage.on_file = mock.Mock(side_effect=AssertionError)
        with self.assertRaises(StepError) as cm:
            stage.go(try_out=mock.Mock(side_effect=StepError("sac", "blocked")))
        self.assertEqual(cm.exception.code, "sac")

    def test_an_engine_from_before_the_state_file_is_done(self):
        stage = Stage(self)
        stage.old_engine()
        with mock.patch.object(comfy_setup, "default_install_dir", lambda: stage.place):
            stage.go()
        said = engine_state(stage.place)
        self.assertEqual((said["step"], said["version"], stage.loads, stage.tests), ("done", "v0.44.0", [], 1))
        self.assertEqual((stage.comfy / "ComfyUI/folder_paths.py").read_text(encoding="utf-8"), "old")

    def test_a_ruined_state_file_costs_no_download_when_the_engine_is_whole(self):
        stage = Stage(self)
        stage.go()
        (stage.place / "roodini-engine.json").write_bytes(b"\0" * 80)  # what a power cut can leave
        self.assertIsNone(comfy_layout(stage.comfy))
        stage.go()
        self.assertEqual(len(stage.loads), 1)
        self.assertIsNotNone(comfy_layout(stage.comfy))
        (stage.place / "roodini-engine.json").write_bytes(b"\0" * 80)
        (stage.comfy / "python_embeded/Lib/site-packages/torch/version.py").unlink()
        stage.go()
        self.assertEqual(len(stage.loads), 2)
        stage.finished(self)
        stage = Stage(self)
        stage.old_engine()  # by a version that made no list of its files
        write(stage.place / "roodini-engine.json", "{")
        stage.go()
        stage.finished(self, hers=True)

    def test_an_older_version_was_cut_off_while_it_unpacked(self):
        stage = Stage(self)
        write(stage.comfy / "python_embeded/python.exe", "half")
        write(stage.comfy / "ComfyUI/main.py", "half")
        write(stage.place / ".roodini-unpacking", "unpacking\n")
        write(stage.place / ".download/engine_nvidia.7z.part", stage.archive[:100])
        stage.go()
        self.assertEqual(stage.loads, [("engine_nvidia.7z", 100)])
        stage.finished(self)

    def test_an_older_version_was_cut_off_while_it_replaced_an_engine_of_ours(self):
        """The state file still says "done": the older version knows nothing of it."""
        stage = Stage(self)
        stage.go()
        write(stage.comfy / "ComfyUI/folder_paths.py", "ha")
        (stage.comfy / "ComfyUI/comfy/samplers.py").unlink()
        write(stage.place / ".roodini-unpacking", "unpacking\n")
        self.assertIsNone(comfy_layout(stage.comfy))
        stage.go()
        stage.finished(self)

    def test_a_state_file_that_somebody_holds_is_waited_for(self):
        """Taken for a ruined one it would cost a second download of everything, or the engine's build would be forgotten."""
        stage = Stage(self)
        stage.go("7")
        real, tries = comfy_setup._noted, []

        def noted(place):
            tries.append(1)
            if len(tries) in (1, 2, 4):  # at the first look and at the first word it writes
                raise PermissionError(errno.EACCES, "held", "roodini-engine.json")
            return real(place)

        with mock.patch.object(comfy_setup, "_noted", noted), mock.patch.object(comfy_setup._Waits, "PAUSE", 0.01):
            stage.go("7")
        self.assertEqual(len(tries), 5)
        self.assertEqual((len(stage.loads), stage.tests), (1, 2))
        self.assertEqual((engine_state(stage.place)["fresh"], engine_state(stage.place)["build"]), ("7", "nvidia"))

    @unittest.skipUnless(WINDOWS, "only Windows keeps a file from being read")
    def test_nothing_is_forgotten_while_somebody_holds_the_state_file(self):
        stage = Stage(self)
        comfy_setup.set_engine(stage.root, step="done", build="cu126", fresh="7")
        for long in (0.8, 3.0):  # let go between the reading and the writing, or not at all in time
            holding, over = threading.Event(), threading.Event()

            def hold(long=long, holding=holding, over=over):
                with held(stage.root / "roodini-engine.json"):
                    holding.set()
                    over.wait(long)

            somebody = threading.Thread(target=hold)
            somebody.start()
            holding.wait(10)
            with contextlib.suppress(PermissionError):
                comfy_setup.set_engine(stage.root, later=[])
            over.set()
            somebody.join(10)
            self.assertEqual(engine_state(stage.root)["build"], "cu126")
        comfy_setup.set_engine(stage.root, later=["opencv"])
        said = engine_state(stage.root)
        self.assertEqual((said["step"], said["build"], said["fresh"], said["later"]), ("done", "cu126", "7", ["opencv"]))
        for ruined in (b"", b"\0\0\0", b"[1]"):  # that is another matter: nothing in it can be saved
            (stage.root / "roodini-engine.json").write_bytes(ruined)
            self.assertEqual(comfy_setup.set_engine(stage.root, step="loading")["step"], "loading")

    def test_files_that_vanish_right_after_unpacking(self):
        stage = Stage(self)
        gone = ("python_embeded/python313._pth", "ComfyUI/folder_paths.py", "ComfyUI/comfy/samplers.py", "run_nvidia_gpu.bat")
        stage.on_file = lambda name: name.endswith(gone) and (stage.place / name).unlink()
        with self.assertRaises(StepError) as cm:
            stage.go("1")
        self.assertEqual(cm.exception.code, "scanner")
        self.assertIn("4 files are gone again: ", str(cm.exception))
        self.assertIsNone(comfy_layout(stage.comfy))
        stage.on_file = lambda _name: None
        stage.go("2")
        self.assertEqual(len(stage.loads), 1)
        stage.finished(self)

    def test_an_archive_without_an_engine(self):
        stage = Stage(self)
        del stage.new["python_embeded/python.exe"]
        stage.publish()
        with self.assertRaises(StepError) as cm:
            stage.go()
        self.assertEqual(cm.exception.code, "damaged")

    def test_every_oserror_becomes_a_reason(self):
        stage = Stage(self)
        with self.assertRaises(StepError) as cm:
            stage.go(parts=mock.Mock(side_effect=OSError(errno.EINVAL, "strange")))
        self.assertEqual(cm.exception.code, "unknown")
        self.assertIn("strange", str(cm.exception))
        write(stage.root / "a file", "x")
        stage.place = stage.root / "a file" / "engine"
        stage.comfy = stage.place / ENGINE_FOLDER
        with self.assertRaises(StepError):
            stage.go()

    def test_a_folder_windows_does_not_let_us_make(self):
        stage = Stage(self)
        with mock.patch.object(Path, "mkdir", side_effect=PermissionError(errno.EACCES, "no")), self.assertRaises(StepError) as cm:
            stage.go()
        self.assertEqual(cm.exception.code, "unknown")
        self.assertIn(str(stage.place), str(cm.exception))


class HersTests(unittest.TestCase):
    def test_her_files_survive_a_repair(self):
        stage = Stage(self)
        stage.old_engine(state={"step": "done"})
        stage.go("1")
        stage.finished(self, hers=True)
        self.assertTrue(any("her-add-on was not Roodini's" in line for line in stage.log))
        self.assertTrue(any("notes.txt was put into the old engine" in line for line in stage.log))

    def test_her_files_survive_many_repairs(self):
        stage = Stage(self)
        stage.old_engine(state={"step": "done"})
        for press in range(4):
            stage.go(str(press))
            self.assertEqual(len(stage.where_hers_are()), len(HERS))
        stage.finished(self, hers=True)

    def test_what_she_changed_survives_also_when_the_engine_does_not_work_any_more(self):
        """A scanner took its Python away, so there is no engine to stay in use. It was one, and she has worked with it."""
        for state in ({"step": "done"}, None, {"step": "loading", "used": True}):
            with self.subTest(state):
                stage = Stage(self)
                stage.old_engine(state=state)
                (stage.comfy / "python_embeded/python.exe").unlink()
                with mock.patch.object(comfy_setup, "default_install_dir", lambda s=stage: s.place):
                    stage.go()
                stage.finished(self, hers=True)

    @unittest.skipUnless(WINDOWS, "only Windows keeps a folder that a program was started in")
    def test_a_black_window_that_is_still_open_in_the_folder(self):
        """Whoever starts ComfyUI with its .bat has one, and it stays when ComfyUI has ended. The engine goes in all the same."""
        stage = Stage(self)
        stage.old_engine(state={"step": "done"})
        told = []
        with subprocess.Popen([PYTHON, "-c", "input()"], cwd=stage.comfy, stdin=subprocess.PIPE) as window:
            time.sleep(0.5)
            stage.go("1", waiting=lambda **why: told.append(why))
            window.communicate(b"\n")
        self.assertEqual(told, [])
        stage.finished(self, hers=True)

    def test_her_models_on_another_drive(self):
        """People put a link in the place of a model folder. It comes back as a link, and nothing behind it is touched."""
        stage = Stage(self)
        stage.old_engine(hers=False, state={"step": "done"})
        away = stage.root / "another drive"
        for name in ("checkpoints/big.safetensors", "checkpoints/put_checkpoints_here", "loras/small.safetensors", "whole/x.png",
                     "python/a.dll"):
            write(away / name, f"hers: {name}")
        models = stage.comfy / "ComfyUI" / "models"
        engine_folder.delete(models / "checkpoints", comfy_setup._Waits(lambda: False, None))
        junction(models / "checkpoints", away / "checkpoints")
        junction(models / "loras", away / "loras")
        engine_folder.delete(stage.comfy / "ComfyUI" / "input", comfy_setup._Waits(lambda: False, None))
        junction(stage.comfy / "ComfyUI" / "input", away / "whole")
        behind = files_below(away)
        for press in ("1", "2"):
            engine_folder.delete(stage.comfy / "python_embeded", comfy_setup._Waits(lambda: False, None))
            junction(stage.comfy / "python_embeded", away / "python")  # whoever does that gets a Python of its own again
            stage.go(press)
            self.assertEqual(files_below(away), behind)
            for link in (models / "checkpoints", models / "loras", stage.comfy / "ComfyUI" / "input"):
                self.assertTrue(engine_folder.is_link(link), link)
            self.assertEqual((models / "loras" / "small.safetensors").read_text(encoding="utf-8"), "hers: loras/small.safetensors")
        self.assertIsNotNone(comfy_layout(stage.comfy))
        self.assertFalse((stage.place / "kept").exists())

    def test_what_taking_the_ai_off_kept_comes_back(self):
        stage = Stage(self)
        write(stage.place / "kept/models/loras/mine.safetensors", "hers: a")
        write(stage.place / "kept/user/default/workflows/mine.json", "hers: b")
        write(stage.place / "kept/other/notes.txt", "hers: c")
        write(stage.place / "kept-add-ons/hers/__init__.py", "hers: d")
        stage.go()
        self.assertEqual(stage.where_hers_are(), {
            "a": f"{ENGINE_FOLDER}/ComfyUI/models/loras/mine.safetensors", "b": f"{ENGINE_FOLDER}/ComfyUI/user/default/workflows/mine.json",
            "c": "kept/other/notes.txt", "d": "kept-add-ons/hers/__init__.py"})

    def test_the_same_add_on_from_elsewhere_is_hers(self):
        stage = Stage(self)
        stage.old_engine(hers=False, state={"step": "done"})
        folder = stage.comfy / "ComfyUI/custom_nodes" / INPAINT
        (folder / ".roodini-commit").unlink()
        write(folder / "__init__.py", "hers: changed")
        write(stage.place / "kept-add-ons" / INPAINT / "x", "from an earlier repair")
        stage.go("1")
        self.assertEqual(stage.where_hers_are(), {"changed": f"kept-add-ons/{INPAINT}-2/__init__.py"})

    def test_somebody_elses_comfyui_is_never_touched(self):
        """It lies where the engine would go: whole, half, or behind a link. Every press leaves every byte as it is."""
        def look(stage):
            return {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in sorted(stage.root.rglob("*"))}

        for whole in (True, False):
            for fresh in ("", "1"):
                stage = Stage(self)
                stage.old_engine()
                if not whole:
                    (stage.comfy / "python_embeded/python.exe").unlink()
                before = look(stage)
                with self.assertRaises(StepError) as cm:
                    stage.go(fresh)
                self.assertEqual((cm.exception.code, str(cm.exception)), ("exists", str(stage.comfy)))
                self.assertEqual(look(stage), before)

    def test_an_engine_that_lies_behind_a_link(self):
        """Her own ComfyUI, linked to where Roodini's would lie, stays as it is. Roodini's, moved to another drive by her, is
        tested again like any other, but not taken apart: the new one would not lie where she wants it."""
        for hers in (True, False):
            stage = Stage(self)
            away = stage.root / "another drive"
            for name, text in NEW.items():
                write(away / name, text)
            junction(stage.comfy, away)
            if not hers:
                comfy_setup.set_engine(stage.place, folder=ENGINE_FOLDER, step="done")
            before = files_below(away)
            with self.assertRaises(StepError) as cm:
                stage.go("1")
            self.assertEqual((cm.exception.code, files_below(away)), ("exists", before))
            if hers:
                with self.assertRaises(StepError), mock.patch.object(comfy_setup, "default_install_dir", lambda s=stage: s.place):
                    stage.go()
                self.assertEqual(files_below(away), before)
            else:
                stage.go()
                self.assertEqual((stage.tests, engine_state(stage.place)["step"]), (1, "done"))
                self.assertTrue(engine_folder.is_link(stage.comfy))


class WaitingTests(unittest.TestCase):
    """What passes by itself: a held file, a full drive, one that was unplugged, an engine at work."""

    def setUp(self):
        self.told = []
        for name, value in (("QUIET", 0.1), ("BRIEF", 0.1), ("PAUSE", 0.01)):
            patch = mock.patch.object(comfy_setup._Waits, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def waiting(self, why="", **more):
        self.told.append((why, more.get("detail"), more.get("need")))

    @unittest.skipUnless(WINDOWS, "only Windows keeps an open file from being moved")
    def test_a_file_another_program_holds(self):
        stage = Stage(self)
        stage.old_engine(state={"step": "done"})
        with open(stage.comfy / "ComfyUI/input/photo.png", "rb") as held:
            def waiting(why="", **more):
                self.waiting(why, **more)
                held.close()  # the other program is through with it

            stage.go("1", waiting=waiting)
        self.assertEqual([told[:2] for told in self.told], [("held", "photo.png"), ("", None)])
        stage.finished(self, hers=True)

    @unittest.skipUnless(WINDOWS, "only Windows keeps an open file from being moved")
    def test_without_somebody_to_tell_it_ends_as_what_windows_said_and_goes_on_later(self):
        """The worker waits by itself then, and calls again."""
        stage = Stage(self)
        stage.old_engine(state={"step": "done"})
        with mock.patch.object(engine_folder, "in_use", lambda _comfy: True), self.assertRaises(PermissionError):
            stage.go("1")
        self.assertIsNotNone(comfy_layout(stage.comfy))  # an engine at work stays as it is
        with open(stage.comfy / "python_embeded/Lib/site-packages/torch/version.py", "rb") as held:
            for _again in range(2):
                with self.assertRaises(PermissionError):
                    stage.go("1")
                self.assertIsNone(comfy_layout(stage.comfy))
            held.read(1)
        stage.go("1")
        stage.finished(self, hers=True)
        self.assertEqual(len(stage.loads), 1)

    def test_an_engine_at_work_is_asked_to_end_and_waited_for(self):
        stage = Stage(self)
        stage.old_engine(state={"step": "done"})
        asked = []

        def in_use(_comfy):  # it ends some time after it was asked, and until then nothing of it is touched
            self.assertEqual((stage.comfy / "python_embeded/python.exe").read_text(encoding="utf-8"), "the old program")
            return not (asked and self.told)

        with mock.patch.object(engine_folder, "in_use", in_use):
            stage.go("1", waiting=self.waiting, make_way=lambda: asked.append(comfy_layout(stage.comfy) is not None))
        self.assertEqual(self.told[0][:2], ("held", "python.exe"))
        self.assertTrue(asked[0])  # its last job may still use it
        stage.finished(self, hers=True)

    def test_a_full_drive_is_told_at_once_and_the_old_engine_stays_meanwhile(self):
        stage = Stage(self)
        stage.old_engine(state={"step": "done"})
        looks = []

        def usage(_path):
            looks.append(comfy_layout(stage.comfy) is not None)
            self.assertTrue(stage.loads or len(looks) <= 4)
            return SimpleNamespace(free=100 if len(looks) < 4 else 10**12)

        with mock.patch.object(comfy_setup.shutil, "disk_usage", usage):
            stage.go("1", waiting=self.waiting)
        self.assertEqual(looks[:4], [True] * 4)
        why, _detail, need = self.told[0]
        old_python = sum(len(OLD[name]) for name in OLD if name.startswith("python_embeded/"))
        self.assertEqual((why, need), ("disk", len(stage.archive) + 5000 - old_python - 100))
        self.assertEqual(self.told[-1][0], "")
        stage.finished(self, hers=True)

    def test_a_drive_that_fills_up_while_it_unpacks(self):
        stage, tries = Stage(self), []

        def unpack(*args):
            tries.append(1)
            if len(tries) < 3:
                write(stage.comfy / "python_embeded/half.dll", "half")
                raise StepError("disk", "no space")
            return stage.unpack(*args)

        stage.go(unpack=unpack, waiting=self.waiting)
        self.assertEqual(len(tries), 3)
        stage.finished(self)

    def test_the_test_of_the_engine_meets_a_full_drive(self):
        stage, tries = Stage(self), []

        def try_out(comfy):
            tries.append(1)
            if len(tries) == 1:
                raise StepError("disk", "no space")
            return stage.try_out(comfy)

        stage.go(try_out=try_out, waiting=self.waiting)
        stage.finished(self)

    def test_an_unplugged_drive(self):
        stage = Stage(self)
        looks = []

        def there(_path):
            looks.append(1)
            return not 2 <= len(looks) < 8

        with mock.patch.object(comfy_setup, "_root_there", there), mock.patch.object(
                comfy_setup, "set_engine", mock.Mock(side_effect=[OSError(errno.EIO, "gone"), *[mock.DEFAULT] * 99],
                                                     wraps=comfy_setup.set_engine)):
            stage.go(waiting=self.waiting)
        self.assertEqual((self.told[0][0], self.told[-1][0]), ("drive", ""))
        stage.finished(self)

    def test_a_step_that_meets_a_held_file_is_tried_again_from_its_beginning(self):
        stage, tries = Stage(self), []

        def parts(comfy):
            tries.append(1)
            if len(tries) < 3:
                raise PermissionError(errno.EACCES, "held", str(comfy / "ComfyUI/custom_nodes/new.py"))
            stage.parts(comfy)

        with mock.patch.object(comfy_setup._Waits, "before_the_next_try", autospec=True) as pause:
            stage.go(parts=parts, waiting=self.waiting)
        self.assertEqual((len(tries), pause.call_count, len(stage.loads)), (3, 2, 1))
        stage.finished(self)

    def test_the_pause_before_the_next_try(self):
        waits = comfy_setup._Waits(lambda: False, self.waiting)
        err = PermissionError(errno.EACCES, "held", "C:\\x\\new.py" if WINDOWS else "/x/new.py")
        began = time.monotonic()
        with mock.patch.object(comfy_setup.time, "monotonic", lambda: began + (time.perf_counter() - clock) * 20):
            clock = time.perf_counter()
            waits.before_the_next_try(err, Path(tempfile.gettempdir()))
        self.assertEqual(self.told[0][:2], ("held", "new.py"))

    def test_pause_ends_every_wait(self):
        stage = Stage(self)
        stage.old_engine(state={"step": "done"})
        with mock.patch.object(engine_folder, "in_use", lambda _comfy: True), self.assertRaises(downloads.DownloadError) as cm:
            stage.go("1", waiting=self.waiting, cancel=lambda: bool(self.told))
        self.assertEqual(cm.exception.code, "cancelled")
        self.assertIsNotNone(comfy_layout(stage.comfy))
        stage.go("1")
        stage.finished(self, hers=True)


class UnpackTests(unittest.TestCase):
    """``unpack_engine`` with real programs: Windows' tar where it is there, and the Python of the tests as both unpackers."""

    def unpack(self, stage, tar="tar.exe", **more):
        write(stage.place / ".download" / stage.manifest.archive_name, stage.archive)
        ticks = []
        with mock.patch.object(comfy_setup, "system_tar", lambda: tar):
            names = comfy_setup.unpack_engine(
                stage.manifest, stage.place / ".download" / stage.manifest.archive_name, stage.place, ticks.append,
                **{"fetch": stage.fetch, "cancel": lambda: False, "popen": stage.popen, **more})
        return names, ticks

    def test_with_tar(self):
        for folder in ("Roodini", "Jörg", "Иван", "A & B! (1) %TEMP%"):
            with self.subTest(folder):
                stage = Stage(self, folder)
                names, ticks = self.unpack(stage)
                self.assertEqual(names, [f"{ENGINE_FOLDER}/", *(f"{ENGINE_FOLDER}/{name}" for name in NEW)])
                self.assertEqual(ticks, list(range(len(NEW) + 1)))  # tar names the folder too, which is no file
                self.assertEqual(files_below(stage.comfy), NEW)
                self.assertEqual(engine_folder.not_there(stage.comfy, names), [])
                self.assertEqual(stage.started[-1][1:], ["-xvf", os.path.join(".download", "engine_nvidia.7z")])
                self.assertEqual(stage.loads, [])

    def test_without_lzma_in_tar(self):
        """Windows 10. 7-Zip's small unpacker is fetched once, by its pin, and unpacks."""
        for tar in ("tar.exe", None):
            with self.subTest(tar):
                stage = Stage(self, "Jörg")
                with mock.patch.object(comfy_setup, "_reads_7z", lambda *_a: False):
                    names, ticks = self.unpack(stage, tar)
                self.assertEqual(names, [f"{ENGINE_FOLDER}/{name}" for name in NEW])
                self.assertEqual(ticks, list(range(1, len(NEW) + 1)))
                self.assertEqual(files_below(stage.comfy), NEW)
                self.assertEqual(stage.loads, [("7zr.exe", 0)])
                self.assertEqual(stage.started[-1], [str(stage.place / ".download" / "7zr.exe"), "x",
                                                     os.path.join(".download", "engine_nvidia.7z"), "-y", "-bb1", "-bso1", "-bse1",
                                                     "-bsp0", "-sccUTF-8"])

    def test_a_scanner_that_takes_the_small_unpacker(self):
        stage = Stage(self)

        def popen(cmd, **kw):
            os.unlink(cmd[0])  # right after it came
            raise FileNotFoundError(errno.ENOENT, "not there", cmd[0])

        with self.assertRaises(StepError) as cm:
            self.unpack(stage, None, popen=popen)
        self.assertEqual((cm.exception.code, str(cm.exception)), ("scanner", "1 file is gone again: 7zr.exe"))

    def test_which_tar_can(self):
        for words, want in (("bsdtar 3.8.4 - libarchive 3.8.4 zlib/1.2.13.1-motley liblzma/5.8.1 bz2lib/1.0.8 libzstd/1.5.7", True),
                            ("bsdtar 3.5.2 - libarchive 3.5.2 zlib/1.2.5.f-ipp", False), ("", False)):
            def popen(cmd, words=words, **kw):
                return subprocess.Popen([PYTHON, "-c", f"print({words!r})"], **kw)

            self.assertEqual(comfy_setup._reads_7z("tar.exe", Path(tempfile.gettempdir()), popen, lambda: False), want, words)

        def broken(*_a, **_k):
            raise OSError("cannot start")

        self.assertFalse(comfy_setup._reads_7z("tar.exe", Path(tempfile.gettempdir()), broken, lambda: False))

    def test_a_tar_that_says_it_can_and_cannot(self):
        stage = Stage(self)

        def popen(cmd, **kw):
            if cmd[1] == "-xvf":
                stage.started.append(list(cmd))
                return subprocess.Popen([PYTHON, "-c", "import sys; sys.exit('tar.exe: Error opening archive: LZMA codec is not supported')"],
                                        **kw)
            return stage.popen(cmd, **kw)

        self.unpack(stage, popen=popen)
        self.assertEqual([os.path.basename(cmd[0]) for cmd in stage.started], ["tar.exe", "tar.exe", "7zr.exe"])
        self.assertEqual(files_below(stage.comfy), NEW)

    def test_why_an_unpacker_gave_up(self):
        tar, seven = "x P/a/one.txt: Can't create 'P/a/one.txt': ", "ERROR: Cannot open output file : "
        last = "tar.exe: Error exit delayed from previous errors"
        cases = (
            ("scanner", 1, [tar[2:] + "Permission denied"], [last]), ("disk", 1, [tar[2:] + "No space left on device"], [last]),
            ("pagefile", 1, [], ["tar.exe: Can't allocate memory for LZMA"]), ("damaged", 1, [], ["tar.exe: Truncated 7-Zip file body", last]),
            ("scanner", 2, [], ["7-Zip (r) 26.06", seven + "Zugriff verweigert : P\\a.dll"]),
            ("pagefile", 8, [], ["7-Zip (r) 26.06", "ERROR: Nicht genug Speicher"]), ("damaged", 0xC0000005, [], []),
        )
        with tempfile.TemporaryDirectory() as tmp:
            archive = write(Path(tmp) / ".download" / "a.7z", "x")

            def why(code, names, said, unpacked=0, free=10**12):
                with mock.patch.object(comfy_setup.shutil, "disk_usage", lambda _p: SimpleNamespace(free=free)):
                    return comfy_setup._not_unpacked(code, names, said, archive, Path(tmp) / ENGINE_FOLDER, unpacked)

            for want, code, names, said in cases:
                with self.subTest(want, said=said):
                    err = why(code, names, said)
                    self.assertEqual(err.code, want)
                    self.assertNotIn("delayed", str(err))
                    self.assertNotIn("7-Zip (r)", str(err))
            # 7-Zip repeats Windows in the person's language, so the drive is looked at: what was still to come did not fit.
            self.assertEqual(why(2, [], [seven + "Auf dem Datentraeger ist nicht genug Platz"], 5 * 10**9, 10**9).code, "disk")
            with mock.patch.object(comfy_setup, "_root_there", lambda _p: False):
                self.assertEqual(why(1, [], []).code, "drive")
            with mock.patch.object(Path, "open", side_effect=PermissionError(13, "held")):
                self.assertEqual(why(1, [], ["tar.exe: Error opening archive: Failed to open 'a.7z'"]).code, "held")
            archive.unlink()
            self.assertEqual(why(1, [], ["tar.exe: Error opening archive: Failed to open 'a.7z'"]).code, "scanner")

    def test_pause_ends_the_unpacker_within_a_second(self):
        stage, procs = Stage(self), []
        endless = "import time\nfor i in range(600):\n    print('x a', flush=True); time.sleep(0.05)"

        def popen(cmd, **kw):
            procs.append(subprocess.Popen([PYTHON, "-c", endless if cmd[1] == "-xvf" else "print('liblzma')"], **kw))
            return procs[-1]

        began = time.monotonic()
        with self.assertRaises(downloads.DownloadError) as cm:
            self.unpack(stage, popen=popen, cancel=lambda: len(procs) > 1 and time.monotonic() - began > 1)
        self.assertEqual(cm.exception.code, "cancelled")
        self.assertLess(time.monotonic() - began, 10)
        self.assertIsNotNone(procs[-1].poll())

    @unittest.skipUnless(WINDOWS and comfy_setup.system_tar(), "Windows' own tar.exe")
    def test_with_the_real_tar(self):
        """A real .7z, made and unpacked by the tar.exe of this Windows, in folders named after people."""
        tar = comfy_setup.system_tar()
        if not comfy_setup._reads_7z(tar, Path(tempfile.gettempdir()), subprocess.Popen, lambda: False):
            self.skipTest("this tar.exe has no LZMA")
        for folder in ("Jörg", "Иван", "A & B! (1) %TEMP%"):
            with self.subTest(folder):
                stage = Stage(self, folder)
                for name, text in {**NEW, "ComfyUI/input/Łuk.png": "best fit", "ComfyUI/input/Jörg.png": "x"}.items():
                    write(stage.root / "made" / ENGINE_FOLDER / name, text)
                subprocess.run([tar, "--format=7zip", "-cf", "engine.7z", ENGINE_FOLDER], cwd=stage.root / "made", check=True)
                stage.archive = (stage.root / "made" / "engine.7z").read_bytes()
                names, ticks = self.unpack(stage, tar, popen=subprocess.Popen)
                self.assertEqual(files_below(stage.comfy), files_below(stage.root / "made" / ENGINE_FOLDER))
                self.assertEqual(engine_folder.not_there(stage.comfy, names), [])
                self.assertEqual(len(ticks), len(names))
                (stage.comfy / "ComfyUI/comfy/samplers.py").unlink()
                self.assertEqual(engine_folder.not_there(stage.comfy, names), [f"{ENGINE_FOLDER}/ComfyUI/comfy/samplers.py"])
                stage.archive = stage.archive[: len(stage.archive) // 2]
                with self.assertRaises(StepError) as cm:
                    self.unpack(stage, tar, popen=subprocess.Popen)
                self.assertEqual(cm.exception.code, "damaged")


class PartsTests(unittest.TestCase):
    def setUp(self):
        self.stage = Stage(self)
        self.stage.old_engine(hers=False, state={"step": "parts"})
        engine_folder.delete(self.nodes(), comfy_setup._Waits(lambda: False, None))

    def nodes(self, *names):
        return self.stage.comfy.joinpath("ComfyUI", "custom_nodes", *names)

    def add(self, **more):
        stage = self.stage
        comfy_setup.add_parts(stage.manifest, stage.comfy, **{"fetch": stage.fetch, "fetch_once": stage.fetch, "say": stage.say,
                              "cancel": lambda: False, "log": stage.log.append, "popen": stage.popen, **more})

    def test_the_add_ons_and_opencv(self):
        self.add()
        self.assertEqual((self.nodes(INPAINT, "__init__.py").read_text(encoding="utf-8"),
                          downloads.node_marker_commit(self.nodes(INPAINT))), ("the new one", COMMIT))
        self.assertTrue(self.nodes("roodini-nodes", "VERSION").is_file())
        self.assertTrue((self.stage.comfy / "python_embeded/Lib/site-packages/cv2").is_dir())
        self.assertEqual([word for word, _d, _t in self.stage.said], ["nodes", "packages", "packages"])
        pip = self.stage.started[-1]
        self.assertEqual(pip[0], str(self.stage.comfy / "python_embeded" / "python.exe"))
        self.assertEqual(pip[1:5], ["-s", "-m", "pip", "install"])
        for word in ("--isolated", "--no-index", "--no-deps"):  # nothing but this one file, whatever the computer is set to
            self.assertIn(word, pip)
        self.assertEqual(pip[-1], os.path.join("..", ".download", WHEEL))
        self.assertFalse(engine_state(self.stage.place).get("later"))
        self.assertFalse(list(self.nodes().glob(".*")))
        loads, started = list(self.stage.loads), len(self.stage.started)
        self.add()  # everything is there
        self.assertEqual((self.stage.loads, len(self.stage.started)), (loads, started))

    def test_opencv_may_fail_and_is_tried_again_later(self):
        stage = self.stage
        for trouble in ({"fetch_once": mock.Mock(side_effect=downloads.DownloadError("network", "blocked"))}, {}):
            stage.pip_works = False
            self.add(**trouble)
            self.assertEqual(engine_state(stage.place)["later"], ["opencv"])
        self.assertTrue(any("put in place: ERROR: no room for a wheel" in line for line in stage.log))
        more = {"cancel": lambda: False, "popen": stage.popen, "fetch_once": stage.fetch}
        stage.go(parts=lambda _comfy: self.add())  # the engine is done without it, and its wheel is not loaded a second time
        self.assertEqual((engine_state(stage.place)["step"], [p.name for p in (stage.place / ".download").iterdir()]), ("done", [WHEEL]))
        self.assertFalse(comfy_setup.later_parts(stage.manifest, stage.place, **more))
        stage.pip_works = True
        self.assertTrue(comfy_setup.later_parts(stage.manifest, stage.place, **more))
        self.assertEqual([name for name, _have in stage.loads].count(WHEEL), 1)
        self.assertEqual(engine_state(stage.place)["later"], [])
        self.assertFalse((stage.place / ".download").exists())
        started = len(stage.started)
        self.assertTrue(comfy_setup.later_parts(stage.manifest, stage.place, **more))
        self.assertEqual(len(stage.started), started)

    def test_half_an_opencv_is_put_in_anew(self):
        """pip was cut off, or a scanner took a part: with one half there it would say that all is well."""
        site = self.stage.comfy / "python_embeded/Lib/site-packages"
        for half in ("cv2/cv2.pyd", "opencv_python_headless-5.0.0.93.dist-info/METADATA"):
            with self.subTest(half):
                for name in (site / "cv2", site / "opencv_python_headless-5.0.0.93.dist-info"):
                    engine_folder.delete(name, comfy_setup._Waits(lambda: False, None))
                write(site / half, "half")
                started = len(self.stage.started)
                self.add()
                self.assertEqual(len(self.stage.started), started + 1)
                self.assertTrue((site / "cv2/__init__.py").is_file())
                self.assertNotEqual((site / half).read_text(encoding="utf-8") if (site / half).exists() else "", "half")

    def test_later_parts_leaves_an_unfinished_engine_alone(self):
        stage = self.stage
        comfy_setup.set_engine(stage.place, later=["opencv"])
        nobody = mock.Mock(side_effect=AssertionError)
        for state in ({"step": "parts"}, {"step": "done", "coming": "1" * 64}):
            comfy_setup.set_engine(stage.place, **state)
            self.assertTrue(comfy_setup.later_parts(stage.manifest, stage.place, cancel=lambda: False, popen=nobody, fetch_once=nobody))

    def test_opencv_does_not_wait_for_ever_and_pause_works(self):
        with mock.patch.object(downloads, "patient") as patient, mock.patch.object(comfy_setup.time, "monotonic") as clock:
            clock.return_value = 100.0
            comfy_setup._for_a_minute(lambda: False)("u", Path("d"), 1, "s")
            given = patient.call_args.kwargs
            clock.return_value = 159.0
            self.assertFalse(given["cancel"]())
            given["progress"](1, 2, 3.0)
            clock.return_value = 218.0
            self.assertFalse(given["cancel"]())
            clock.return_value = 220.0
            self.assertTrue(given["cancel"]())
        with self.assertRaises(downloads.DownloadError) as cm:
            self.add(cancel=lambda: True, fetch_once=mock.Mock(side_effect=downloads.DownloadError("cancelled", "x")))
        self.assertEqual(cm.exception.code, "cancelled")

    def test_an_older_one_of_ours_is_replaced_and_a_foreign_one_moves_aside(self):
        write(self.nodes(INPAINT, "__init__.py"), "an older one")
        write(self.nodes(INPAINT, ".openfill-commit"), "0" * 40)
        self.add()
        self.assertEqual(self.nodes(INPAINT, "__init__.py").read_text(encoding="utf-8"), "the new one")
        self.assertFalse((self.stage.place / "kept-add-ons").exists())
        self.nodes(INPAINT, ".roodini-commit").unlink()
        write(self.nodes(INPAINT, "__init__.py"), "hers: her own")
        self.add()
        self.assertEqual(self.stage.where_hers_are(), {"her own": f"kept-add-ons/{INPAINT}/__init__.py"})
        self.assertEqual(self.nodes(INPAINT, "__init__.py").read_text(encoding="utf-8"), "the new one")

    def test_an_older_one_of_ours_works_until_the_new_one_is_here(self):
        write(self.nodes(INPAINT, "__init__.py"), "an older one")
        write(self.nodes(INPAINT, ".roodini-commit"), "0" * 40)
        with self.assertRaises(downloads.DownloadError):
            self.add(fetch=mock.Mock(side_effect=downloads.DownloadError("cancelled", "no line")))
        self.assertEqual(self.nodes(INPAINT, "__init__.py").read_text(encoding="utf-8"), "an older one")
        self.add()
        self.assertEqual(self.nodes(INPAINT, "__init__.py").read_text(encoding="utf-8"), "the new one")

    def test_one_of_ours_that_somebody_has_changed_moves_aside(self):
        """By hand, or by a program that keeps things in there. What Python makes of it does not count."""
        later = time.time() + 3600
        for name, kept in (("nodes.py", True), ("presets/mine.json", True), ("__pycache__/nodes.pyc", False)):
            with self.subTest(name):
                write(self.nodes(INPAINT, "nodes.py"), "an older one")
                write(self.nodes(INPAINT, ".roodini-commit"), "0" * 40)
                os.utime(write(self.nodes(INPAINT, name), f"hers: {name}"), (later, later))
                self.add()
                self.assertEqual(self.nodes(INPAINT, "nodes.py").read_text(encoding="utf-8"), "inpaint")
                aside = self.stage.place / "kept-add-ons"
                self.assertEqual(self.stage.where_hers_are(), {name: f"kept-add-ons/{INPAINT}/{name}"} if kept else {})
                engine_folder.delete(aside, comfy_setup._Waits(lambda: False, None))
                engine_folder.delete(self.nodes(INPAINT), comfy_setup._Waits(lambda: False, None))

    def test_an_add_on_behind_a_link_is_not_taken_apart(self):
        away = self.stage.root / "her work"
        for name, text in (("__init__.py", "hers: a"), (".roodini-commit", "0" * 40)):
            write(away / name, text)
        junction(self.nodes(INPAINT), away)
        self.add()
        self.assertEqual(files_below(away), {"__init__.py": "hers: a", ".roodini-commit": "0" * 40})
        self.assertEqual(downloads.node_marker_commit(self.nodes(INPAINT)), COMMIT)

    def test_cut_off_while_an_add_on_is_put_in(self):
        """Between any two of the steps in which it gets its place, and then once more from the beginning: nothing of it is taken
        for somebody else's, and nothing lies around afterwards. ComfyUI would try to load what does."""
        real = {"move": shutil.move, "tree": shutil.rmtree, "text": Path.write_text}
        for at in range(1, 7):
            with self.subTest(at):
                left = [at]

                def cut(call, left=left):
                    def step(*args, **kw):
                        left[0] -= 1
                        if left[0] <= 0:
                            raise Cut
                        return call(*args, **kw)
                    return step

                with contextlib.suppress(Cut), mock.patch.object(downloads.shutil, "move", cut(real["move"])), \
                        mock.patch.object(downloads.shutil, "rmtree", cut(real["tree"])), \
                        mock.patch.object(Path, "write_text", cut(real["text"])), \
                        mock.patch.object(downloads, "_unlink_quietly", cut(downloads._unlink_quietly)):
                    self.add()
                self.add()
                self.assertEqual(sorted(p.name for p in self.nodes().iterdir()), [INPAINT, "roodini-nodes"])
                self.assertEqual(self.nodes(INPAINT, "__init__.py").read_text(encoding="utf-8"), "the new one")
                self.assertFalse((self.stage.place / "kept-add-ons").exists())
                engine_folder.delete(self.nodes(), comfy_setup._Waits(lambda: False, None))

    def test_what_lies_beside_her_own_add_on_does_not_make_it_ours(self):
        """Roodini was cut off while it loaded the archive, and she has put the same add-on there herself since."""
        write(self.nodes(f".{INPAINT}.zip"), self.stage.node)
        self.nodes(f".{INPAINT}.unpack").mkdir()
        write(self.nodes(INPAINT, "__init__.py"), "hers: her own")
        self.add()
        self.assertEqual(self.stage.where_hers_are(), {"her own": f"kept-add-ons/{INPAINT}/__init__.py"})
        self.assertEqual(sorted(p.name for p in self.nodes().iterdir()), [INPAINT, "roodini-nodes"])

    def test_an_add_on_that_arrives_damaged_is_loaded_once_more(self):
        good = self.stage.node
        for bad in (b"no zip", good[: len(good) // 2], packed({"__init__.py": "x"}, "x", "f" * 40)):
            answers = [bad, good]

            def published(url, answers=answers):
                return answers.pop(0) if url.endswith(".zip") else self.stage.wheel

            with mock.patch.object(self.stage, "published", published):
                self.add()
            self.assertEqual(downloads.node_marker_commit(self.nodes(INPAINT)), COMMIT)
            engine_folder.delete(self.nodes(INPAINT), comfy_setup._Waits(lambda: False, None))
        self.stage.node = b"no zip"
        with self.assertRaises(downloads.DownloadError) as cm:
            self.add()
        self.assertEqual(cm.exception.code, "hash")

    def test_the_sum_over_its_contents_once_it_is_pinned(self):
        stage = self.stage
        self.add()
        total = comfy_setup.contents_sha256(self.nodes(INPAINT))
        write(self.nodes(INPAINT, "__pycache__", "nodes.pyc"), "made by Python")
        self.assertEqual(comfy_setup.contents_sha256(self.nodes(INPAINT)), total)
        node = stage.manifest.nodes[0]
        for pinned, works in ((total, True), ("0" * 64, False)):
            engine_folder.delete(self.nodes(INPAINT), comfy_setup._Waits(lambda: False, None))
            stage.manifest = comfy_setup.replace(stage.manifest, nodes=(comfy_setup.replace(node, files_sha256=pinned),))
            if works:
                self.add()
            else:
                with self.assertRaises(downloads.DownloadError) as cm:
                    self.add()
                self.assertEqual(cm.exception.code, "hash")
                self.assertFalse(self.nodes(INPAINT).exists())

    def test_somebody_elses_comfyui_gets_the_add_ons_and_nothing_else(self):
        (self.stage.place / "roodini-engine.json").unlink()
        self.add()
        self.assertEqual(downloads.node_marker_commit(self.nodes(INPAINT)), COMMIT)
        self.assertEqual((self.stage.started, (self.stage.place / "roodini-engine.json").exists()), ([], False))
        self.nodes(INPAINT, ".roodini-commit").unlink()
        write(self.nodes(INPAINT, "__init__.py"), "hers: her own")
        self.add()
        self.assertEqual(self.stage.where_hers_are(), {"her own": f"{ENGINE_FOLDER}/ComfyUI/custom_nodes/{INPAINT}/__init__.py"})


class QuickTestTests(unittest.TestCase):
    def setUp(self):
        self.stage = Stage(self)
        self.stage.old_engine(hers=False, state={"step": "trying"})
        self.log = self.stage.root / "logs" / "engine-test.log"
        self.card = hardware.NvidiaCard("NVIDIA GeForce RTX 4060", 8188 * 1024**2, 8.9, "591.44")
        for patch in (mock.patch.object(comfy_setup, "TEST_AGAIN", 0.05), mock.patch.object(hardware, "nvidia_card", lambda: self.card),
                      mock.patch.multiple("roodini.engine_doctor", refused_files=lambda *_a, **_k: [], missing_runtime=lambda: [],
                                          smart_app_control=lambda: 0)):
            patch.start()
            self.addCleanup(patch.stop)

    def says(self, **what):
        write(self.stage.comfy / "ComfyUI" / "says.json", says(**what))

    def quick(self, cpu=False, **more):
        return comfy_setup.quick_test(self.stage.comfy, cpu=cpu, log_path=self.log, popen=self.stage.popen, **more)

    def fails(self, **more):
        with self.assertRaises(StepError) as cm:
            self.quick(**more)
        return cm.exception

    def test_the_card(self):
        found = self.quick()
        self.assertEqual((found["device"], found["memory"], found["driver"]), ("cuda:0 NVIDIA GeForce RTX 4060 Laptop GPU", 8188, "591.44"))
        self.assertGreaterEqual(found["seconds"], 0)
        (start,) = self.stage.starts()
        self.assertEqual(start["argv"][1:4], ["--quick-test-for-ci", "--disable-auto-launch", "--temp-directory"])
        self.assertEqual(os.path.normcase(os.path.realpath(start["cwd"])), os.path.normcase(os.path.realpath(self.stage.comfy)))
        self.assertIsNone(start["threads"])
        self.assertIn("Device: cuda:0", self.log.read_text(encoding="utf-8"))

    def test_the_processor(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("OMP_NUM_THREADS", None)
            for processors, threads in ((24, "8"), (8, "4"), (2, "2"), (None, "2")):
                with mock.patch.object(os, "cpu_count", lambda n=processors: n):
                    found = self.quick(cpu=True)
                self.assertEqual((found["device"], found["memory"], found["driver"]), ("cpu", 0, ""))
                self.assertEqual(self.stage.starts()[-1]["threads"], threads)
            os.environ["OMP_NUM_THREADS"] = "3"  # somebody has decided that already
            self.quick(cpu=True)
        start = self.stage.starts()[-1]
        self.assertEqual((start["threads"], start["argv"][-1]), ("3", "--cpu"))

    def test_what_python_was_told_for_roodini_does_not_reach_the_engine(self):
        seen = []

        def popen(cmd, **kw):
            seen.append(kw["env"])
            return self.stage.popen(cmd, **kw)

        with mock.patch.dict(os.environ, {"PYTHONPATH": "x", "PYTHONHOME": "y", "PIP_INDEX_URL": "z", "KEPT_ONE": "1"}):
            comfy_setup.quick_test(self.stage.comfy, cpu=False, log_path=self.log, popen=popen)
        self.assertEqual([seen[0].get(k) for k in ("PYTHONPATH", "PYTHONHOME", "PIP_INDEX_URL", "KEPT_ONE", "PYTHONIOENCODING",
                                                   "PIP_CONFIG_FILE")], [None, None, None, "1", "utf-8", os.devnull])

    def test_the_reasons_of_a_failed_start(self):
        crashed = logs.CRASHED - 2**32
        for text, code, want, starts in ((logs.OLD_DRIVER, 1, "driver", 1), (logs.NO_CARD, 1, "nocard", 1), (logs.BLOCKED, 1, "sac", 1),
                                         (logs.CRASH, crashed, "crash", 2), (logs.on_processor(), 0, "nocard", 1),
                                         (logs.ends_with("KeyError: 'x'"), 1, "unknown", 2),
                                         (logs.ends_with("OSError: [WinError 1455] too small"), 1, "pagefile", 2),
                                         (logs.ends_with("ModuleNotFoundError: No module named 'aiohttp'"), 1, "halfdone", 2)):
            with self.subTest(want):
                before = len(self.stage.starts())
                self.says(card=text, card_code=code)
                err = self.fails()
                self.assertEqual((err.code, len(self.stage.starts()) - before), (want, starts))

    def test_a_second_try_can_work(self):
        self.says(card=logs.CRASH, card_code=1)
        real, tries = self.stage.popen, []

        def popen(cmd, **kw):
            tries.append(1)
            if len(tries) == 2:
                self.says()
            return real(cmd, **kw)

        found = comfy_setup.quick_test(self.stage.comfy, cpu=False, log_path=self.log, popen=popen)
        self.assertEqual((len(tries), found["memory"]), (2, 8188))
        self.assertNotIn("access violation", self.log.read_text(encoding="utf-8"))  # the log tells about the last start only

    def test_a_card_that_is_not_seen_asks_windows_once(self):
        asked = []
        self.says(card=logs.NO_CARD, card_code=1)
        with mock.patch.object(comfy_setup, "prefer_card", lambda python: asked.append(python) or True):
            self.assertEqual(self.fails().code, "nocard")
            self.assertEqual((asked, len(self.stage.starts())), ([self.stage.comfy / "python_embeded" / "python.exe"], 2))
            (self.stage.place / "roodini-engine.json").unlink()  # somebody's own ComfyUI: nothing is set for it
            self.assertEqual(self.fails().code, "nocard")
            self.assertEqual((len(asked), len(self.stage.starts())), (1, 3))

    def test_an_engine_that_hangs_is_ended(self):
        write(self.stage.comfy / "ComfyUI" / "main.py", "import time\nprint('Checking', flush=True)\ntime.sleep(60)")
        began = time.monotonic()
        with mock.patch.object(comfy_setup, "TEST_QUIET", 0.4), mock.patch.object(comfy_setup, "_WORTH_A_SECOND_TRY", ()):
            err = self.fails()
        self.assertEqual(err.code, "unknown")
        self.assertIn("did not end by itself", str(err))
        write(self.stage.comfy / "ComfyUI" / "main.py", "import time\nwhile True:\n    print('x', flush=True); time.sleep(0.05)")
        with mock.patch.object(comfy_setup, "TEST_LIMIT", 0.6), mock.patch.object(comfy_setup, "_WORTH_A_SECOND_TRY", ()):
            self.assertIn("did not end by itself", str(self.fails()))
        self.assertLess(time.monotonic() - began, 40)
        with mock.patch.multiple(comfy_setup, TEST_WRITES=20, TEST_LIMIT=15.0, _WORTH_A_SECOND_TRY=()):
            began = time.monotonic()
            self.assertIn("did not end by itself", str(self.fails()))  # before its log fills the drive
            self.assertLess(time.monotonic() - began, 12)

    def test_time_in_which_the_computer_slept_does_not_count(self):
        proc = mock.Mock()
        proc.wait.side_effect = [*[subprocess.TimeoutExpired("x", 0.25)] * 3, 0]
        clock = iter((0.0, 3600.0, 7200.0, 10800.0))
        with mock.patch.object(comfy_setup.time, "monotonic", lambda: next(clock)):
            self.assertEqual(comfy_setup._until_it_ends(proc, lambda: 5, lambda: False), (0, ""))

    def test_pause_ends_the_test(self):
        write(self.stage.comfy / "ComfyUI" / "main.py", "import time\ntime.sleep(60)")
        began = time.monotonic()
        with self.assertRaises(downloads.DownloadError) as cm:
            self.quick(cancel=lambda: time.monotonic() - began > 0.5)
        self.assertEqual(cm.exception.code, "cancelled")
        self.assertLess(time.monotonic() - began, 15)

    def test_an_engine_at_work_keeps_its_temporary_pictures(self):
        """ComfyUI empties that folder at every start, and the test is one. The pictures of a job lie in there, and in somebody's
        own ComfyUI what nobody has saved yet."""
        picture = write(self.stage.comfy / "ComfyUI/temp/roodini/of the running job.png", "a result")
        beside = sorted(self.stage.root.rglob("*"))
        for more in ({}, {"cpu": True}, {"add_ons": False}):
            self.quick(**more)
        self.assertEqual(picture.read_text(encoding="utf-8"), "a result")
        given = Path(self.stage.starts()[-1]["argv"][4])
        self.assertEqual((given.parent, given.exists()), (self.log.parent, False))
        new = {p.name for p in set(self.stage.root.rglob("*")) - set(beside)}
        self.assertEqual(new, {"logs", "engine-test.log", "starts.txt"})  # and it leaves nothing behind

    def test_a_program_that_a_scanner_looks_at_first(self):
        """Windows refuses to start it meanwhile. That is over in a moment, else it is a reason; Pause works."""
        tries = []

        def popen(cmd, **kw):
            tries.append(1)
            if len(tries) < 3:
                raise PermissionError(errno.EACCES, "in use")
            return self.stage.popen(cmd, **kw)

        found = comfy_setup.quick_test(self.stage.comfy, cpu=False, log_path=self.log, popen=popen)
        self.assertEqual((found["memory"], len(tries)), (8188, 3))
        refused = mock.Mock(side_effect=PermissionError(errno.EACCES, "in use"))
        with mock.patch.object(comfy_setup, "STARTS_WITHIN", 0.3), mock.patch.object(comfy_setup, "_WORTH_A_SECOND_TRY", ()), \
                self.assertRaises(StepError) as cm:
            comfy_setup.quick_test(self.stage.comfy, cpu=False, log_path=self.log, popen=refused)
        self.assertEqual(cm.exception.code, "unknown")
        self.assertIn("in use", str(cm.exception))
        began = time.monotonic()
        with self.assertRaises(downloads.DownloadError) as cm:
            comfy_setup.quick_test(self.stage.comfy, cpu=False, log_path=self.log, popen=refused, cancel=lambda: True)
        self.assertEqual((cm.exception.code, time.monotonic() - began < 3), ("cancelled", True))

    def test_somebody_elses_is_tried_without_any_add_on(self):
        self.says(card=logs.healthy(names=()))
        self.assertEqual(self.fails().code, "damaged")
        self.assertEqual(self.quick(add_ons=False)["memory"], 8188)
        self.assertIn("--disable-all-custom-nodes", self.stage.starts()[-1]["argv"])

    def test_a_program_that_does_not_start(self):
        def refused(*_a, **_k):
            err = OSError(errno.EINVAL, "blocked")
            err.winerror = 4551
            raise err

        with self.assertRaises(StepError) as cm:
            comfy_setup.quick_test(self.stage.comfy, cpu=False, log_path=self.log, popen=refused)
        self.assertEqual(cm.exception.code, "sac")
        (self.stage.comfy / "python_embeded" / "python.exe").unlink()
        self.assertEqual(self.fails().code, "damaged")

    @unittest.skipUnless(WINDOWS, "Windows opens a box when a program crashes")
    def test_no_box_waits_behind_a_hidden_program(self):
        """A started program inherits that a crash or a missing library ends it at once."""
        ask = "import ctypes; print(ctypes.windll.kernel32.GetErrorMode())"
        before = subprocess.run([PYTHON, "-c", ask], capture_output=True, text=True, check=True).stdout
        said = []
        comfy_setup._listen(["python", "-c", ask], Path(tempfile.gettempdir()),
                            lambda cmd, **kw: subprocess.Popen([PYTHON, *cmd[1:]], **kw), lambda: False, said.append)
        self.assertEqual(int(said[0]) & 0x8003, 0x8003)
        self.assertEqual(subprocess.run([PYTHON, "-c", ask], capture_output=True, text=True, check=True).stdout, before)

    def test_no_test_reaches_the_registry(self):
        self.assertFalse(comfy_setup.prefer_card(self.stage.comfy / "python_embeded" / "python.exe"))


class TryBothTests(unittest.TestCase):
    def both(self, with_card, without=None, **more):
        """What the test finds with the card and without it, or the word it fails with."""
        self.asked = []

        def test(_comfy, on_cpu):
            self.asked.append(on_cpu)
            found = without if on_cpu else with_card
            if isinstance(found, str):
                raise StepError(found, f"{'cpu' if on_cpu else 'card'}: {found}")
            return dict(found)

        return comfy_setup.try_both(Path("x"), test, **more)

    def test_with_the_card(self):
        found = self.both({"device": "cuda:0"})
        self.assertEqual((found["device"], found["cpu"], found["why"], self.asked), ("cuda:0", False, "", [False]))
        self.assertLess(abs(found["tested"] - time.time()), 60)

    def test_the_processor_stands_in_for_the_card(self):
        for why in ("driver", "nocard", "oldcard"):
            found = self.both(why, {"device": "cpu"})
            self.assertEqual((found["device"], found["cpu"], found["why"], self.asked), ("cpu", True, why, [False, True]))

    def test_and_back_after_a_new_driver(self):
        """The engine stays in use, no byte is loaded, only the test runs again."""
        stage = Stage(self)
        answers = {"now": "driver"}

        def try_out(_comfy):
            return self.both(answers["now"], {"device": "cpu"})

        stage.go(try_out=try_out)
        said = engine_state(stage.place)
        self.assertEqual((said["step"], said["cpu"], said["why"]), ("done", True, "driver"))
        self.assertIsNotNone(comfy_layout(stage.comfy))
        answers["now"] = {"device": "cuda:0 card"}
        stage.go(try_out=lambda comfy: self.assertIsNotNone(comfy_layout(comfy)) or try_out(comfy))
        said = engine_state(stage.place)
        self.assertEqual((said["cpu"], said["why"], said["device"], len(stage.loads)), (False, "", "cuda:0 card", 1))

    def test_other_reasons_are_told_at_once(self):
        for why in ("sac", "virus", "scanner", "runtime", "pagefile", "damaged", "halfdone", "crash", "unknown"):
            with self.assertRaises(StepError) as cm:
                self.both(why, {"device": "cpu"})
            self.assertEqual((cm.exception.code, self.asked), (why, [False]))

    def test_the_reason_somebody_can_act_on_goes_first(self):
        for cpu, want in (("crash", "driver"), ("unknown", "driver"), ("sac", "sac"), ("runtime", "runtime")):
            with self.assertRaises(StepError) as cm:
                self.both("driver", cpu)
            self.assertEqual(cm.exception.code, want)

    def test_without_a_card_nothing_is_missing(self):
        found = self.both("driver", {"device": "cpu"}, card=False)
        self.assertEqual((found["cpu"], found["why"], self.asked), (True, "", [True]))


if __name__ == "__main__":
    unittest.main()
