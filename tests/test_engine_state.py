# SPDX-License-Identifier: Apache-2.0
"""One rule for "there is an engine" (config.comfy_layout): what Roodini is still putting in place is none yet."""

import tempfile
import unittest
from pathlib import Path

from roodini import catalog, comfy_setup, config
from roodini.config import ENGINE_FOLDER as P
from roodini.config import comfy_layout, comfy_problem, engine_state, raw_layout


class Folders(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def files(self, *names):
        for name in names:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("")

    def portable(self, folder, *more):
        self.files(f"{folder}/{P}/python_embeded/python.exe", f"{folder}/{P}/ComfyUI/main.py", *more)
        return self.root / folder / P

    def test_somebodys_own_comfyui_answers_as_before(self):
        self.portable("a", f"a/{P}/ComfyUI/models/x")
        self.portable("b")
        for venv in ("venv", ".venv", "env"):
            self.files(f"c{venv}/ComfyUI/main.py", f"c{venv}/ComfyUI/{venv}/Scripts/python.exe", f"c{venv}/ComfyUI/models/x")
        self.files("d/ComfyUI/main.py", "e/readme.txt", f"n/{P}/main.py")
        (self.root / "f").mkdir()
        for rel, models in ((f"a/{P}", "ComfyUI/models"), (f"b/{P}", "ComfyUI/models"), (f"a/{P}/ComfyUI", "models"),
                            (f"a/{P}/python_embeded", "models"), ("a", "models"), ("cvenv/ComfyUI", "models"),
                            ("c.venv/ComfyUI", "models"), ("cenv/ComfyUI", "models"), ("d/ComfyUI", "models"), ("e", "models"),
                            ("f", "models"), ("not there", "models"), (f"n/{P}", "models")):
            folder = self.root / rel
            with self.subTest(rel):
                self.assertEqual(comfy_layout(folder), raw_layout(folder))
                self.assertEqual(catalog.default_models_root(folder), folder / models)

    def test_a_finished_engine_of_ours_is_one(self):
        folder = self.portable("g")
        comfy_setup.set_engine(folder.parent, folder=P, step="done", device="cpu")
        self.assertEqual(comfy_layout(folder), raw_layout(folder))
        self.assertEqual(comfy_problem(folder), "")
        self.assertEqual(engine_state(folder.parent)["device"], "cpu")

    def test_no_step_before_done_is_an_engine(self):
        folder = self.portable("h")
        for step in comfy_setup.STEPS[:-1]:
            comfy_setup.set_engine(folder.parent, folder=P, step=step)
            with self.subTest(step):
                self.assertIsNone(comfy_layout(folder))
                self.assertEqual(comfy_problem(folder), f"The AI engine in '{folder}' is still being put in place.")

    def test_a_ruined_state_file_never_counts_as_done(self):
        folder = self.portable("r")
        (folder.parent / config.ENGINE_STATE_FILE).write_bytes(b"\0" * 40)  # what a power cut can leave
        self.assertIsNone(comfy_layout(folder))

    def test_one_that_an_older_version_left_half_unpacked(self):
        for i, marker in enumerate(config.UNPACK_MARKERS):
            folder = self.portable(f"i{i}", f"i{i}/{marker}")
            self.assertIsNone(comfy_layout(folder))

    def test_another_comfyui_beside_a_half_one_works(self):
        self.portable("j", "j/other/main.py", "j/.roodini-unpacking")
        comfy_setup.set_engine(self.root / "j", folder=P, step="unpacking")
        self.assertIsNotNone(comfy_layout(self.root / "j/other"))

    def test_models_have_their_place_before_the_engine_is_there(self):
        folder = self.root / "k" / P
        comfy_setup.set_engine(self._made("k"), folder=P, step="loading")
        self.assertIsNone(comfy_layout(folder))
        self.assertEqual(catalog.default_models_root(folder), folder / "ComfyUI" / "models")
        self.assertEqual(catalog.default_custom_nodes_dir(folder), folder / "ComfyUI" / "custom_nodes")

    def _made(self, name):
        (self.root / name).mkdir()
        return self.root / name


class Builds(unittest.TestCase):
    def test_every_build_has_an_archive(self):
        manifest = comfy_setup.load_manifest()
        names = {b: manifest.for_build(b).archive_name for b in comfy_setup.BUILDS}
        self.assertEqual(names, {
            "nvidia": "ComfyUI_windows_portable_nvidia.7z", "cu126": "ComfyUI_windows_portable_nvidia_cu126.7z",
            "amd": "ComfyUI_windows_portable_amd.7z", "intel": "ComfyUI_windows_portable_intel.7z",
            "cpu": "ComfyUI_windows_portable_nvidia.7z"})
        self.assertEqual([manifest.min_driver(b) for b in comfy_setup.BUILDS], [(580, 88), (527, 41), None, None, None])
        self.assertGreater(manifest.files, 60_000)

    def test_the_steps_the_bar_knows(self):
        self.assertEqual(set(comfy_setup.STATES), set(comfy_setup.STATE_SPAN))
        spans = [comfy_setup.STATE_SPAN[state] for state in comfy_setup.STATES]
        self.assertEqual([end for _start, end in spans[:-1]], [start for start, _end in spans[1:]])
        self.assertEqual((spans[0][0], spans[-1][1]), (0.0, 1.0))


if __name__ == "__main__":
    unittest.main()
