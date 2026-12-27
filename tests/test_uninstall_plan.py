# SPDX-License-Identifier: Apache-2.0
"""Uninstalling a model takes only what is Roodini's, and nothing the question has not named: the program's own App, worker and list
of models, with a few bytes in place of each file and a function in place of the internet."""

import dataclasses
import hashlib
import io
import json
import os
import shutil
import stat
import struct
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from roodini import catalog, comfy_setup, downloads, engine_removal, local_models, supervisor, ui_text, uninstall_plan
from roodini.app import App
from roodini.backend import BackendError, ModelMissing
from roodini.config import ENGINE_FOLDER, Settings
from roodini.shared_files import read_json, write_json

DREAM = "dreamshaper-8-inpainting"
ROREM, FLUX, FLUX_Q6, FLUX_FULL, FLUX_LORA, QWEN, REALVIS, PATCH = (
    "rorem-sdxl", "flux1-fill-dev-gguf-q4", "flux1-fill-dev-gguf-q6", "flux1-fill-dev", "flux1-fill-object-removal-lora",
    "qwen-image-edit-2511-gguf-q4", "realvisxl-v5", "fooocus-inpaint-patch")
CLIP, T5, T5_FULL, AE = ("clip/clip_l.safetensors", "clip/t5-v1_1-xxl-encoder-Q5_K_M.gguf", "clip/t5xxl_fp8_e4m3fn.safetensors",
                         "vae/ae.safetensors")
STAY = "because other models or programs may use"


def body(dest):
    return (dest * 40).encode()


def small(entry):
    """The shipped entry, with the sizes of the made-up files."""
    files = tuple(dataclasses.replace(f, size=len(body(f.dest)), sha256=hashlib.sha256(body(f.dest)).hexdigest(), gated=False)
                  for f in entry.files)
    return dataclasses.replace(entry, files=files, gated=False)


def link(where, to):
    to.mkdir(parents=True, exist_ok=True)
    where.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(to), str(where))
    else:
        where.symlink_to(to, target_is_directory=True)


class Answer(io.BytesIO):
    status = 200

    def __init__(self, url, content):
        super().__init__(content)
        self.url, self.headers = url, {"Content-Length": str(len(content)), "Content-Type": "application/octet-stream"}

    def getcode(self):
        return 200


class Computer(unittest.TestCase):
    """A ComfyUI of the person's own. (No tests of its own.)"""

    FOLDER = "ComfyUI"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="roodini-removal-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.base, self.comfy = self.home / "profile" / "roodini", self.home / self.FOLDER
        self.base.mkdir(parents=True)
        self.models = catalog.default_models_root(str(self.comfy))
        self.models.mkdir(parents=True)
        self.settings = Settings(remote_fibo=False, comfy_dir=str(self.comfy))
        self.settings.save(self.base / "config.json")
        self.entries = [small(e) for e in catalog.load_catalog()]
        answers = {f.url: body(f.dest) for e in self.entries for f in e.files}
        self.asked = []

        def opener(req, timeout=None):
            self.asked.append(req.full_url)
            return Answer(req.full_url, answers[req.full_url])

        for patch in (mock.patch.object(catalog, "load_catalog", lambda *_a, **_k: list(self.entries)),
                      mock.patch.object(supervisor.TaskWorker, "OPENER", staticmethod(opener))):
            patch.start()
            self.addCleanup(patch.stop)
        self.worker = supervisor.TaskWorker(self.base, self.base / "config.json", supervisor.Logger(self.base / "worker.log", "test"))
        self.tasks = []

    # what there is

    def files(self):
        return sorted((Path(folder) / name).relative_to(self.models).as_posix()
                      for folder, _, names in os.walk(self.models, followlinks=True) for name in names)

    def lay(self, *dests, content=None):
        """Files that are there without Roodini's doing."""
        for dest in dests:
            path = self.models / dest
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body(dest) if content is None else content)

    def lay_own(self, dest, **shapes):
        """A model of the person's own: a header is all that is looked at."""
        head = json.dumps({name: {"dtype": "F16", "shape": shape, "data_offsets": [0, 0]} for name, shape in shapes.items()}).encode()
        self.lay(dest, content=struct.pack("<Q", len(head)) + head)
        return local_models.local_id(dest)

    def dests(self, model):
        return [f.dest for f in catalog.by_id(self.entries, model).files]

    def app(self):
        app = App.__new__(App)
        app.settings, app.paths = self.settings, SimpleNamespace(base=self.base)
        app.catalog = local_models.with_local(list(self.entries), self.models, self.base)
        app.server = SimpleNamespace(queue_task=lambda task: self.tasks.append({"id": "1", **task}) or "1", pending_tasks=lambda: self.tasks)
        return app

    # what the person and the worker do

    def run_task(self, task):
        worker = self.worker
        worker._task = task
        try:
            worker._do(task)
        except Exception as err:  # noqa: BLE001 - as the worker's own loop does
            worker._tell(task, err)
        return worker.status["history"][0]

    def get(self, *models):
        for model in models:
            app = self.app()
            said = self.run_task({"id": "1", **app.download_task(catalog.by_id(app.catalog, model))})
            self.assertEqual(said["state"], "done", said)

    def say_yes(self, model):
        app = self.app()
        app.remove_model(model, app.uninstall_plan(model).goes)

    def uninstall(self, model):
        """What the question says, and what is gone afterwards."""
        app, before = self.app(), self.files()
        plan = app.uninstall_plan(model)
        app.remove_model(model, plan.goes)
        said = self.run_task(self.tasks.pop(0))
        self.assertEqual(said["state"], "done", said)
        return plan.says, sorted(set(before) - set(self.files()))


class WhatGoes(Computer):
    def test_a_text_encoder_that_was_there_before_stays(self):
        self.lay(CLIP, "clip/another.safetensors")
        self.get(ROREM)
        self.assertEqual(self.app().uninstall_plan(ROREM).ask, "Uninstall RORem?")
        says, gone = self.uninstall(ROREM)
        self.assertEqual(gone, sorted(d for d in self.dests(ROREM) if d != CLIP))
        self.assertEqual(self.files(), ["clip/another.safetensors", CLIP])
        self.assertEqual(says, "This deletes RORem-unet.safetensors, RORem-clip-g.safetensors and RORem-sdxl-vae.safetensors (5 KB) from your "
                               f"ComfyUI. You can download them again later.\n\nclip_l.safetensors (920 B) stays, {STAY} it.")

    def test_what_roodini_has_loaded_goes_with_its_model(self):
        for model in (ROREM, FLUX, FLUX_FULL, QWEN):
            with self.subTest(model):
                self.get(model)
                says, gone = self.uninstall(model)
                self.assertEqual(gone, sorted(self.dests(model)))
                self.assertNotIn("stay", says)
                self.assertEqual((self.files(), read_json(self.base / uninstall_plan.NOTES)), ([], {"files": {}}))

    def test_nobody_can_tell_who_brought_what_is_not_noted(self):
        """Before 0.54.2 there were no notes, and Roodini for GIMP keeps its own."""
        for model in (ROREM, FLUX, FLUX_FULL, QWEN, REALVIS):
            with self.subTest(model):
                self.lay(*self.dests(model))
                says, gone = self.uninstall(model)
                self.assertEqual(gone, self.dests(model)[:1])
                self.assertEqual(self.files(), sorted(self.dests(model)[1:]))
                for dest in self.files():
                    self.assertEqual(Path(dest).name in says, not dest.startswith("vae_approx/"), "The decoder of the preview is not worth a word")
                    (self.models / dest).unlink()

    def test_another_file_in_the_place_of_one_that_was_loaded(self):
        for size, later in ((0, 60), (0, -60), (1, 0)):  # the person's own copy of the very same file is often an older one
            with self.subTest(size=size, later=later):
                self.get(ROREM)
                clip = self.models / CLIP
                came = clip.stat().st_mtime
                clip.write_bytes(body(CLIP) + b"x" * size)
                os.utime(clip, (came + later,) * 2)
                self.assertEqual(self.uninstall(ROREM)[1], sorted(d for d in self.dests(ROREM) if d != CLIP))
                clip.unlink()

    def test_a_drive_that_keeps_only_every_second_second(self):
        self.get(ROREM)
        for dest in self.dests(ROREM):
            os.utime(self.models / dest, ((self.models / dest).stat().st_mtime + 1.9,) * 2)
        self.uninstall(ROREM)
        self.assertEqual(self.files(), [])

    def test_what_another_model_needs_stays_until_that_one_goes_too(self):
        self.get(ROREM, FLUX)
        says, gone = self.uninstall(ROREM)
        self.assertNotIn(CLIP, gone)
        self.assertRegex(says, rf"\n\nclip_l\.safetensors \(.+\) stays, {STAY} it\.$")
        self.assertIn(CLIP, self.uninstall(FLUX)[1])
        self.assertEqual(self.files(), [])

    def test_two_that_share_files_go_one_right_after_the_other(self):
        """While the first removal waits its model is still there. Its files must not stay for its sake: no list would show them."""
        self.get(FLUX, FLUX_Q6)
        for model in (FLUX, FLUX_Q6):
            self.app().remove_model(model)
        for task in list(self.tasks):
            self.assertEqual(self.run_task(task)["state"], "done")
        self.assertEqual(self.files(), [])

    def test_what_a_half_loaded_model_needs_stays_as_well(self):
        self.get(FLUX)
        self.lay("unet/flux1-fill-dev-Q6_K.gguf.part", content=b"nine tenths")
        self.assertEqual(self.uninstall(FLUX)[1], self.dests(FLUX)[:1])
        self.assertEqual(self.uninstall(FLUX_Q6)[1], sorted(["unet/flux1-fill-dev-Q6_K.gguf.part", *self.dests(FLUX)[1:]]))

    def test_such_a_model_behind_a_link(self):
        """ComfyUI follows links in these folders. One that leads nowhere, because a drive is not plugged in, may hide such a model."""
        self.get(FLUX)
        there = self.home / "large drive" / "flux"
        link(self.models / "diffusion_models" / "more", there)
        self.assertIn(CLIP, self.app().uninstall_plan(FLUX).goes)
        (there / "flux1-dev.safetensors").write_bytes(b"hers")
        self.assertNotIn(CLIP, self.app().uninstall_plan(FLUX).goes)
        shutil.rmtree(there)
        self.assertNotIn(CLIP, self.app().uninstall_plan(FLUX).goes, "Nobody can look there")
        (os.rmdir if os.name == "nt" else os.unlink)(self.models / "diffusion_models" / "more")
        link(self.models / "diffusion_models" / "again", self.models / "diffusion_models")  # round in a circle
        self.assertIn(CLIP, self.app().uninstall_plan(FLUX).goes)
        (os.rmdir if os.name == "nt" else os.unlink)(self.models / "diffusion_models" / "again")
        (self.models / "diffusion_models").rmdir()
        link(self.models / "diffusion_models", there)
        there.rmdir()
        self.assertNotIn(CLIP, self.app().uninstall_plan(FLUX).goes)

    def test_what_is_left_when_somebody_has_deleted_the_large_file_by_hand(self):
        """9 GB that Roodini has loaded itself. Nothing would name them any more."""
        app = self.app()
        app.require_backend_install = lambda: None
        app.active_model_id, app._has_hf_key = lambda: "", lambda: False
        offered = lambda: {r["id"] for r in app.model_rows() if r["removable"]}  # noqa: E731
        self.lay("vae_approx/taesdxl_decoder.pth")
        self.get(QWEN, ROREM)
        for model in (QWEN, ROREM):
            (self.models / self.dests(model)[0]).unlink()
        self.assertEqual(offered(), {QWEN, ROREM})
        self.assertTrue(self.app().uninstall_plan(QWEN).says.startswith(
            "This deletes qwen_2.5_vl_7b_fp8_scaled.safetensors and qwen_image_vae.safetensors ("))
        self.assertEqual(self.uninstall(QWEN)[1], sorted(self.dests(QWEN)[1:]))
        self.uninstall(ROREM)
        self.assertEqual((offered(), self.files()), (set(), ["vae_approx/taesdxl_decoder.pth"]))
        self.lay(*self.dests(ROREM)[1:])
        self.assertEqual(offered(), set(), "Not what somebody else has brought")
        (self.models / "vae_approx/taesdxl_decoder.pth").unlink()
        self.get(REALVIS, FLUX, FLUX_Q6)
        for model in (REALVIS, FLUX):
            (self.models / self.dests(model)[0]).unlink()
        self.assertEqual(offered(), {FLUX_Q6}, "Neither 5 MB for the preview, nor what another model needs")

    def test_half_a_helper_belongs_to_whoever_loads_it(self):
        self.lay("clip/t5-v1_1-xxl-encoder-Q5_K_M.gguf.part", content=b"half")
        self.lay(self.dests(FLUX)[0], self.dests(FLUX_Q6)[0])
        self.assertEqual(self.uninstall(FLUX)[1], self.dests(FLUX)[:1])
        self.assertEqual(self.uninstall(FLUX_Q6)[1], sorted([T5 + ".part", self.dests(FLUX_Q6)[0]]), "Neither keeps it for ever")

    def test_a_model_that_still_waits_for_the_rest_keeps_them_too(self):
        """Its download is in the queue, and half of it is here. Only a removal that waits keeps nothing."""
        self.get(FLUX)
        self.lay("unet/flux1-fill-dev-Q6_K.gguf.part", content=b"nine tenths")
        self.tasks.append({"id": "9", "type": "download", "model_id": FLUX_Q6})
        self.assertEqual(list(self.app().uninstall_plan(FLUX).goes), self.dests(FLUX)[:1])

    def test_a_model_on_its_way_counts_as_if_it_were_here(self):
        """It waits in the queue, and nothing of it is here yet."""
        self.get(PATCH, REALVIS, ROREM, FLUX)
        self.assertIn("No other model here needs it", self.app().uninstall_plan(REALVIS).says)
        for model in ("sdxl-base", FLUX_Q6, FLUX_LORA):
            self.tasks.append({"id": model, "type": "download", "model_id": model})
        self.assertNotIn("helper file", self.app().uninstall_plan(REALVIS).says, "SDXL needs the patch")
        plan = self.app().uninstall_plan(FLUX)
        self.assertEqual(list(plan.goes), self.dests(FLUX)[:1], "Q6 has the others as well")
        self.assertNotIn("without it", plan.says, "The LoRA runs with Q6, which comes too")
        self.tasks.pop(1)
        plan = self.app().uninstall_plan(FLUX)
        self.assertEqual(list(plan.goes), [d for d in self.dests(FLUX) if d != CLIP])
        self.assertIn("FLUX.1 Fill object removal LoRA v1 needs this model, and will not work without it.", plan.says)
        self.tasks.append({"id": "x", "type": "download", "model_id": FLUX})
        self.assertEqual(self.app().uninstall_plan(FLUX).goes, plan.goes, "Its own download is no reason")
        self.tasks.append({"id": "y", "type": "remove", "model_id": "sdxl-base"})
        self.assertIn("No other model here needs it", self.app().uninstall_plan(REALVIS).says, "And that one goes again")

    def test_a_download_that_was_asked_for_after_the_removal_keeps_them(self):
        """Else 3 GB would go and come again."""
        self.get(FLUX)
        self.app().remove_model(FLUX)
        self.assertIn(T5, self.tasks[0]["files"])
        write_json(self.worker.tasks_dir / "9-download.json", {"id": "9-download", "type": "download", "model_id": FLUX_Q6})
        self.assertEqual(self.run_task(self.tasks.pop())["state"], "done")
        self.assertEqual(self.files(), sorted(self.dests(FLUX)[1:]))

    def test_a_file_that_two_models_know_by_two_folders(self):
        """clip is linked to text_encoders, as many have it."""
        link(self.models / "clip", self.models / "text_encoders")
        entry = catalog.by_id(self.entries, FLUX_Q6)
        self.entries[self.entries.index(entry)] = dataclasses.replace(
            entry, files=tuple(dataclasses.replace(f, dest=f.dest.replace("clip/", "text_encoders/")) for f in entry.files))
        self.get(FLUX, FLUX_Q6)
        self.assertEqual(self.uninstall(FLUX)[1], self.dests(FLUX)[:1])

    def test_nobody_looks_at_every_model_for_nothing(self):
        """The headers of 200 checkpoints on a slow drive take their time, and the toolbars wait for the question."""
        self.get("lama-big", FLUX)
        self.lay(*self.dests(REALVIS))
        with mock.patch.object(uninstall_plan, "_stranger", return_value=False) as look:
            for model, times in (("lama-big", 0), (REALVIS, 0), (FLUX, 1)):
                look.reset_mock()
                self.app().uninstall_plan(model)
                self.assertEqual(look.call_count, times, model)

    def test_a_model_that_is_not_on_the_list_may_need_them(self):
        """Somebody works in Roodini's ComfyUI too, with FLUX.1 dev and the text encoders Roodini has loaded."""
        for stranger in ("unet/flux1-dev-Q8_0.gguf", "diffusion_models/new/anything.safetensors", "unet/flux1-dev.SFT"):
            with self.subTest(stranger):
                self.get(FLUX, ROREM)
                self.lay(stranger, content=b"no header that says anything")
                self.assertEqual(self.uninstall(ROREM)[1], sorted(d for d in self.dests(ROREM) if "RORem" in d), "The names it would not know go")
                says, gone = self.uninstall(FLUX)
                self.assertEqual(gone, self.dests(FLUX)[:1])
                self.assertIn(f"clip_l.safetensors and ae.safetensors (3 KB) stay, {STAY} them.", says)
                (self.models / stranger).unlink()
                self.get(FLUX)
                for dest in self.files():
                    (self.models / dest).unlink()
        self.get(FLUX)
        self.lay("checkpoints/whole.safetensors", "loras/style.safetensors", "text_encoders/another.safetensors", "unet/read me.txt",
                 "unet/._flux1-dev.safetensors")  # the last one is what a Mac puts beside a file
        self.assertEqual(self.uninstall(FLUX)[1], sorted(self.dests(FLUX)), "These need no helper")

    def test_a_checkpoint_without_its_text_encoders_may_need_them(self):
        """Stable Diffusion 3.5 lies in checkpoints/ and comes without them. The others bring them along."""
        net = {"model.diffusion_model.joint_blocks.0.x_block.attn.qkv.weight": [1], "first_stage_model.decoder.conv_in.weight": [1]}
        for name, more, needs in (("sd3.5_large", None, True), ("shared/ltx", None, True), ("with everything", "text_encoders.clip_l.x", False),
                                  ("an old one", "cond_stage_model.x", False), ("xl", "conditioner.embedders.0.x", False)):
            with self.subTest(name):
                if "/" in name:
                    link(self.models / "checkpoints" / "shared", self.home / "shared")
                self.get(FLUX)
                self.lay_own(f"checkpoints/{name}.safetensors", **net, **({more: [1]} if more else {}))
                says, gone = self.uninstall(FLUX)
                self.assertEqual(gone, self.dests(FLUX)[:1] if needs else sorted(self.dests(FLUX)))
                self.assertEqual("stay, because" in says, needs)
                for dest in self.files():
                    (self.models / dest).unlink()
        self.get(FLUX)
        for folder in ("checkpoints/away", "unet/shared/away"):
            link(self.models / folder, self.home / "away")
            shutil.rmtree(self.home / "away")
            self.assertNotIn(CLIP, self.app().uninstall_plan(FLUX).goes, "Nor does anybody know what lies there")
            (os.rmdir if os.name == "nt" else os.unlink)(self.models / folder)
        self.lay_own("checkpoints/sd3.5_medium.safetensors", **{"text_encoders.t5xxl.x": [1]})
        self.assertIn(CLIP, self.app().uninstall_plan(FLUX).goes)
        (self.models / "checkpoints/sd3.5_medium.safetensors").unlink()
        self.lay_own("checkpoints/sd3.5_medium.safetensors", **net)
        self.assertNotIn(CLIP, self.app().uninstall_plan(FLUX).goes, "It is read again when it is another one")
        shutil.rmtree(self.models / "checkpoints")
        self.assertIn(CLIP, self.app().uninstall_plan(FLUX).goes)
        link(self.models / "checkpoints", self.home / "away")
        (self.home / "away").rmdir()
        self.assertNotIn(CLIP, self.app().uninstall_plan(FLUX).goes, "Behind a link that leads nowhere right now there may be one")

    def test_a_comfyui_that_finds_models_in_other_folders_too(self):
        """extra_model_paths.yaml leads to the folders of another program, or an option names such a file. Nobody looks there."""
        self.get(FLUX, ROREM)
        goes = lambda model: list(self.app().uninstall_plan(model).goes)  # noqa: E731
        self.assertEqual(goes(FLUX), [d for d in self.dests(FLUX) if d != CLIP])
        only_ours = [d for d in self.dests(ROREM) if "RORem" in d]
        more = self.models.parent / "extra_model_paths.yaml"
        more.write_text("a1111:\n    base_path: D:/webui/\n    checkpoints: models/Stable-diffusion\n", encoding="utf-8")
        self.assertEqual((goes(FLUX), goes(ROREM)), (self.dests(FLUX)[:1], only_ours), "The names that only Roodini gives go")
        self.assertIn(f"stay, {STAY} them.", self.app().uninstall_plan(FLUX).says)
        more.unlink()
        for options, named in (("--lowvram", False), ("--lowvram --extra-model-paths-config D:/mine.yaml", True)):
            self.settings.extra_server_args = options
            self.settings.save(self.base / "config.json")
            self.assertEqual(goes(FLUX), self.dests(FLUX)[:1] if named else [d for d in self.dests(FLUX) if d != CLIP], options)
        self.assertEqual(self.uninstall(FLUX)[1], self.dests(FLUX)[:1], "The worker says the same")

    def test_what_can_be_uninstalled(self):
        """Whatever lies here of a model. The Fooocus patch only when no model needs it any more."""
        app = self.app()
        app.require_backend_install = lambda: None
        app.active_model_id, app._has_hf_key = lambda: "", lambda: False
        offered = lambda: {r["id"] for r in app.model_rows() if r["removable"]}  # noqa: E731
        self.assertEqual(offered(), set())
        self.lay(self.dests(QWEN)[0])
        self.assertEqual(offered(), {QWEN}, "12 GB that lack their text encoder")
        self.lay(self.dests(QWEN)[0], content=b"of another program")
        self.assertEqual(offered(), set())
        (self.models / self.dests(QWEN)[0]).unlink()
        self.lay("unet/RORem-unet.safetensors.part", *self.dests(PATCH), *self.dests(REALVIS), *self.dests("wevisone-vl-2b-int8"), *self.dests(FLUX))
        self.assertEqual(offered(), {ROREM, REALVIS, "wevisone-vl-2b-int8", FLUX})
        gimps = {e.id for e in self.entries if catalog.model_row(e, catalog.install_status(e, self.models, None))["removable"]}
        self.assertEqual(gimps, {*offered(), PATCH}, "GIMP's list has it too, and the question says who needs it")
        (self.models / self.dests(REALVIS)[0]).unlink()
        self.assertEqual(offered(), {ROREM, PATCH, "wevisone-vl-2b-int8", FLUX})
        (self.models / self.dests(PATCH)[0]).unlink()
        self.assertIn(PATCH, offered(), "One of its two files")
        app.settings = dataclasses.replace(app.settings, remote_fibo=True)
        self.assertEqual(offered(), set(), "Those of another computer are managed there")

    def test_a_model_that_runs_only_with_this_one_is_named(self):
        self.get(FLUX, FLUX_LORA)
        needs = "FLUX.1 Fill object removal LoRA v1 needs this model, and will not work without it."
        self.assertIn(needs, self.app().uninstall_plan(FLUX).says)
        self.get(FLUX_Q6)  # the LoRA runs with this one as well
        self.assertNotIn(needs, self.app().uninstall_plan(FLUX).says)
        self.assertNotIn("without it", self.app().uninstall_plan(FLUX_LORA).says)
        self.get(REALVIS)
        self.assertNotIn("RealVisXL", self.app().uninstall_plan(FLUX).says, "It lacks another one")
        self.get(PATCH)
        self.lay(*(self.dests(m)[0] for m in (REALVIS, "sdxl-base", "juggernaut-xl-v9")), self.dests(REALVIS)[0])
        self.assertIn("Stable Diffusion XL 1.0 Base, Juggernaut XL v9 and RealVisXL V5.0 need this model, and will not work without it.",
                      self.app().uninstall_plan(PATCH).says)
        self.lay_own("checkpoints/mine.safetensors", **AFileOfOnesOwn.SDXL)
        self.assertIn("Stable Diffusion XL 1.0 Base, Juggernaut XL v9 and 2 other models need this model", self.app().uninstall_plan(PATCH).says)
        (self.models / "checkpoints/mine.safetensors").unlink()
        for model in ("sdxl-base", "juggernaut-xl-v9"):
            (self.models / self.dests(model)[0]).unlink()
        self.assertIn("RealVisXL V5.0 needs this model", self.app().uninstall_plan(PATCH).says)

    def test_an_unfinished_download(self):
        """Roodini for GIMP deletes those too."""
        self.lay("unet/RORem-unet.safetensors.part", content=b"half" * 512)
        self.assertEqual(self.app().uninstall_plan(ROREM).says, "This deletes an unfinished download (2 KB) from your ComfyUI. You can download it again later.")
        self.lay("unet/RORem-unet.safetensors")
        self.assertIn("This deletes RORem-unet.safetensors and an unfinished download (3 KB)", self.app().uninstall_plan(ROREM).says)
        self.uninstall(ROREM)
        self.assertEqual(self.files(), [])

    def test_one_that_was_stopped_before_its_first_byte(self):
        self.lay(self.dests("lama-big")[0] + ".part", content=b"")
        self.assertEqual(self.app().uninstall_plan("lama-big").says, "This deletes an unfinished download from your ComfyUI. You can download it again later.")

    def test_the_helper_entry_that_nobody_needs_any_more_is_named(self):
        """1.2 GB. It is a model of its own in the list, and no list would say by itself that it can go."""
        said = "Its helper file, Fooocus Inpaint Patch v2.6 (3 KB), stays in the list. No other model here needs it, so you can uninstall it next."
        self.get(REALVIS)
        self.assertNotIn("helper file", self.app().uninstall_plan(REALVIS).says)
        self.lay(self.dests(PATCH)[1])
        self.assertIn(said, self.app().uninstall_plan(REALVIS).says, "One of its two files is here")
        self.get(PATCH)
        self.assertIn(said, self.app().uninstall_plan(REALVIS).says)
        self.get("juggernaut-xl-v9")
        self.assertNotIn("helper file", self.app().uninstall_plan(REALVIS).says)
        self.get(FLUX, FLUX_LORA)
        self.assertNotIn("helper file", self.app().uninstall_plan(FLUX_LORA).says, "FLUX.1 Fill is no helper")

    def test_a_second_press_on_download_changes_no_note(self):
        self.get(ROREM, ROREM)
        self.uninstall(ROREM)
        self.assertEqual(self.files(), [])

    def test_notes_that_make_no_sense(self):
        self.get(ROREM)
        path, clip = self.base / uninstall_plan.NOTES, uninstall_plan._name(self.models / CLIP)
        for broken in ("{", "[]", '{"files": []}', '{"files": ["x"]}', *(json.dumps({"files": {clip: v}}) for v in (None, 7, ["a", {}], [1, 2, 3]))):
            with self.subTest(broken):
                path.write_text(broken, encoding="utf-8")
                self.assertNotIn(CLIP, self.app().uninstall_plan(ROREM).goes)

    def test_a_program_that_holds_the_notes_for_a_moment_does_not_empty_them(self):
        self.get(ROREM)
        noted = (self.base / uninstall_plan.NOTES).read_bytes()
        with (mock.patch.object(uninstall_plan, "read_json", lambda _path: {}), mock.patch.object(Path, "read_bytes", side_effect=PermissionError),
              self.assertRaises(PermissionError)):
            uninstall_plan.note(self.base, self.models / CLIP)
        self.assertEqual((self.base / uninstall_plan.NOTES).read_bytes(), noted)

    def test_a_note_that_cannot_be_written_stops_no_download(self):
        with mock.patch.object(uninstall_plan, "write_json", side_effect=OSError(28, "No space left on device")):
            self.get(ROREM)
        self.assertIn("could not note", (self.base / "worker.log").read_text("utf-8"))
        self.assertEqual(self.uninstall(ROREM)[1], self.dests(ROREM)[:1])

    def test_every_role_of_the_list_is_known(self):
        """A role nobody has thought of is a helper, and stays."""
        roles = {f.role for e in self.entries for f in e.files}
        self.assertEqual(roles - set(catalog.ITSELF), {"clip1", "clip2", "vae", catalog.PREVIEW_ROLE})
        for entry in self.entries:
            self.assertIn(entry.files[0].role, catalog.ITSELF, entry.id)


class BetweenTheQuestionAndTheWorker(Computer):
    def test_another_model_came_while_the_task_waited(self):
        self.get(FLUX)
        self.app().remove_model(FLUX)
        self.assertIn(CLIP, self.tasks[0]["files"])
        self.get(ROREM)
        self.assertEqual(self.run_task(self.tasks.pop())["state"], "done")
        self.assertEqual(self.files(), sorted(self.dests(ROREM)))

    def test_what_the_question_did_not_name_stays(self):
        """The other model went while the question was still open."""
        self.get(ROREM, FLUX)
        named = self.app().uninstall_plan(ROREM).goes
        self.uninstall(FLUX)
        self.app().remove_model(ROREM, named)
        self.run_task(self.tasks.pop())
        self.assertEqual(self.files(), [CLIP])

    def test_not_even_its_helpers_go_when_it_is_another_one_by_the_time(self):
        """Another size is not the model of the list any more: that file stays by itself. What it needs must not go without it."""
        self.get(ROREM)
        self.app().remove_model(ROREM)
        self.lay(self.dests(ROREM)[0], content=b"her own version")
        said = self.run_task(self.tasks.pop())
        self.assertEqual((said["state"], said["code"], self.files()), ("error", "kept", sorted(self.dests(ROREM))))
        plan = self.app().uninstall_plan(ROREM)
        self.assertEqual((plan.goes, plan.ask, plan.says), ({}, "", (
            f"Roodini does not delete RORem. Its file has changed. It is {self.models / self.dests(ROREM)[0]}. "
            "If nothing else needs it, delete it there yourself.")))

    def test_a_write_protected_file(self):
        """Copied from a disc, for example. On Windows such a file cannot be deleted before the protection is gone."""
        self.lay(CLIP)
        self.get(FLUX)
        for dest in self.dests(FLUX):
            os.chmod(self.models / dest, stat.S_IREAD)
        self.uninstall(FLUX)
        self.assertEqual(self.files(), [CLIP])
        self.assertFalse(os.access(self.models / CLIP, os.W_OK), "What stays is not touched")
        os.chmod(self.models / CLIP, stat.S_IREAD | stat.S_IWRITE)

    def test_nothing_that_was_named_is_left_to_delete(self):
        self.get(ROREM)
        for named in ({}, {"vae/ae.safetensors": [1, 2.5]}):
            with self.assertRaisesRegex(BackendError, "^Its files have changed in the meantime, so nothing was deleted\\.$"):
                self.app().remove_model(ROREM, named)
        self.assertEqual(self.tasks, [])

    def test_a_file_that_was_replaced_while_the_question_was_open(self):
        """The trainer saves the next version under the same name before somebody says yes to the last one."""
        self.get(ROREM)
        app = self.app()
        named, unet = app.uninstall_plan(ROREM).goes, self.models / self.dests(ROREM)[0]
        os.utime(unet, (unet.stat().st_mtime + 60,) * 2)
        app.remove_model(ROREM, named)
        said = self.run_task(self.tasks.pop())
        self.assertEqual((said["code"], self.files()), ("kept", sorted(self.dests(ROREM))))
        self.assertIn("RORem-unet.safetensors has changed in the meantime", said["message"])

    def test_a_file_that_has_come_since_was_not_named(self):
        """The question was about an unfinished download. Then somebody has copied the whole file there by hand."""
        self.lay(self.dests(ROREM)[0] + ".part")
        self.app().remove_model(ROREM)
        self.lay(self.dests(ROREM)[0])
        said = self.run_task(self.tasks.pop())
        self.assertEqual((said["code"], self.files()), ("kept", sorted([self.dests(ROREM)[0], self.dests(ROREM)[0] + ".part"])))

    def test_a_helper_that_another_model_has_brought_since_is_no_reason(self):
        self.get(FLUX)
        (self.models / CLIP).unlink()
        self.app().remove_model(FLUX)
        self.get(ROREM)
        self.assertEqual(self.run_task(self.tasks.pop())["state"], "done")
        self.assertEqual(self.files(), sorted(self.dests(ROREM)))

    def test_the_file_is_another_one_by_the_time(self):
        """A file of the person's own has the size it has: only its time tells a new one, saved while the task waited."""
        mine = self.lay_own("checkpoints/mine.safetensors", **AFileOfOnesOwn.SDXL)
        self.say_yes(mine)
        path = self.models / "checkpoints/mine.safetensors"
        os.utime(path, (path.stat().st_mtime + 3600,) * 2)
        said = self.run_task(self.tasks.pop())
        self.assertEqual((said["state"], said["code"], path.exists()), ("error", "kept", True))
        self.assertIn("mine.safetensors has changed in the meantime, so nothing was deleted", said["message"])

    def test_a_task_of_an_older_version_names_more(self):
        self.lay(CLIP)
        self.get(ROREM)
        said = self.run_task({"id": "1", "type": "remove", "model_id": ROREM, "models_root": str(self.models),
                              "files": [*self.dests(ROREM), "clip/another.safetensors", "../../config.json"]})
        self.assertEqual((said["state"], self.files()), ("done", [CLIP]))

    def test_a_file_that_somebody_has_deleted_meanwhile_keeps_none(self):
        self.get(ROREM)
        self.app().remove_model(ROREM)
        (self.models / self.dests(ROREM)[0]).unlink()
        self.assertEqual((self.run_task(self.tasks.pop())["state"], self.files()), ("done", []))

    def test_only_in_the_comfyui_that_is_in_use(self):
        self.get(ROREM)
        self.app().remove_model(ROREM)
        Settings(remote_fibo=False, comfy_dir=str(self.home / "another")).save(self.base / "config.json")
        self.assertEqual((self.run_task(self.tasks.pop())["state"], self.files()), ("error", sorted(self.dests(ROREM))))

    def test_the_models_of_another_computer(self):
        """A list that is older than the choice of that computer must not reach a file of the same name here."""
        self.get(ROREM)
        app = self.app()
        app.settings, app.source_label = dataclasses.replace(self.settings, remote_fibo=True), lambda: "Studio"
        for ask in (app.uninstall_plan, app.remove_model):
            with self.assertRaisesRegex(BackendError, "are managed on Studio"):
                ask(ROREM)
        self.assertEqual(self.tasks, [])


class AFileOfOnesOwn(Computer):
    MINE = "diffusion_models/SDXL no/my flux (fill) é.safetensors"
    FILL = {"img_in.weight": [3072, 384], "double_blocks.0.img_attn.qkv.weight": [9216, 3072]}
    SDXL = {"model.diffusion_model.input_blocks.0.0.weight": [320, 4, 3, 3], "model.diffusion_model.label_emb.0.0.weight": [1280, 2816]}

    def setUp(self):
        super().setUp()
        self.mine = self.lay_own(self.MINE, **self.FILL)

    def test_only_this_file_goes(self):
        self.lay(T5_FULL, CLIP, AE)
        self.assertEqual(self.app().uninstall_plan(self.mine).ask, "Delete SDXL no/my flux (fill) é.safetensors?")
        says, gone = self.uninstall(self.mine)
        self.assertEqual((gone, self.files()), ([self.MINE], sorted((T5_FULL, CLIP, AE))))
        self.assertRegex(says, r"^It is your own file, and Roodini cannot get it back\. This deletes SDXL no/my flux \(fill\) é\.safetensors \(.+\) "
                               r"from your ComfyUI\.\n\nt5xxl_fp8_e4m3fn\.safetensors, clip_l\.safetensors and ae\.safetensors \(.+\) stay, "
                               rf"{STAY} them\.$")

    def test_no_list_offers_it_afterwards(self):
        """The folders are looked at once at the start. Nobody can download this one again."""
        app = self.app()
        app.require_backend_install = lambda: None
        app.active_model_id, app._has_hf_key = lambda: "", lambda: False
        self.assertIn(self.mine, [r["id"] for r in app.model_rows()])
        (self.models / self.MINE).unlink()
        self.assertNotIn(self.mine, [r["id"] for r in app.model_rows()])

    def test_and_what_roodini_loaded_for_it(self):
        self.lay(CLIP)
        self.get(self.mine)
        says, gone = self.uninstall(self.mine)
        self.assertEqual((gone, self.files()), (sorted((self.MINE, T5_FULL, AE, "vae_approx/taef1_decoder.pth")), [CLIP]))
        self.assertIn("é.safetensors, t5xxl_fp8_e4m3fn.safetensors and ae.safetensors (", says)

    def test_a_model_of_the_list_leaves_it_whole(self):
        self.get(FLUX_FULL)
        self.assertEqual(self.uninstall(FLUX_FULL)[1], ["diffusion_models/flux1-fill-dev.safetensors"])

    def test_a_file_that_two_folders_lead_to_stands_in_the_list_once(self):
        """People link ComfyUI's two folders for one kind of model to each other. Whoever deletes the copy deletes the only one."""
        shutil.rmtree(self.models / "diffusion_models")
        link(self.models / "unet", self.models / "diffusion_models")
        self.lay_own("diffusion_models/mine.safetensors", **self.FILL)
        self.get(FLUX_FULL)
        rows = lambda: [e.files[0].dest for e in self.app().catalog if e.files[0].filename in ("mine.safetensors", "flux1-fill-dev.safetensors")]  # noqa: E731
        self.assertEqual(rows(), ["diffusion_models/flux1-fill-dev.safetensors", "unet/mine.safetensors"])
        self.lay_own("unet/flux1-fill-dev.safetensors", **self.FILL)
        self.assertEqual(rows()[1:], ["unet/flux1-fill-dev.safetensors", "unet/mine.safetensors"], "Another size: her own under the listed name")
        entry = catalog.by_id(self.entries, FLUX_FULL)
        main = dataclasses.replace(entry.files[0], size=(self.models / "unet/flux1-fill-dev.safetensors").stat().st_size)
        self.entries[self.entries.index(entry)] = dataclasses.replace(entry, files=(main, *entry.files[1:]))
        self.assertEqual(rows(), ["diffusion_models/flux1-fill-dev.safetensors", "unet/mine.safetensors"], "The one of the list")

    def test_everything_in_one_folder(self):
        """Three links lead to it. Each file is listed where ComfyUI loads it from, and once."""
        shutil.rmtree(self.models / "diffusion_models")
        for folder in ("checkpoints", "unet", "diffusion_models"):
            link(self.models / folder, self.home / "all of them")
        self.lay_own("unet/mine.safetensors", **self.FILL)
        self.lay_own("unet/another.safetensors", **self.SDXL)
        self.assertEqual([e.files[0].dest for e in self.app().catalog if e.source == local_models.SOURCE],
                         ["checkpoints/another.safetensors", "unet/mine.safetensors"])

    def test_a_backslash_is_a_folder_only_on_windows(self):
        """Elsewhere it is a letter of a name like any other, and the file in the folder is another one."""
        name = "older\\mine.safetensors"
        inside = self.lay_own("checkpoints/older/mine.safetensors", **self.SDXL)
        if os.name == "nt":
            self.assertEqual(catalog.FileSpec("checkpoint", "", f"checkpoints/{name}").loader_name, "older/mine.safetensors")
            self.assertEqual(uninstall_plan.place(self.models, catalog.FileSpec("checkpoint", "", f"checkpoints/{name}")),
                             self.models / "checkpoints/older/mine.safetensors")
            return
        mine = self.lay_own(f"checkpoints/{name}", **self.SDXL)
        self.assertNotEqual(mine, inside)
        spec = catalog.by_id(self.app().catalog, mine).files[0]
        self.assertEqual((spec.filename, spec.loader_name, spec.subfolder), (name, name, "checkpoints"), "As ComfyUI calls it")
        self.assertEqual(self.app().uninstall_plan(mine).ask, f"Delete {name}?")
        self.assertEqual(self.uninstall(mine)[1], [f"checkpoints/{name}"])
        mine = self.lay_own(f"checkpoints/{name}", **self.SDXL)
        entry = catalog.by_id(self.app().catalog, mine)
        self.assertTrue(catalog.install_status(entry, self.models, None, (), [name]).seen_by_server, "A ComfyUI that runs lists it as it is called")
        fill = self.lay_own("unet/my\\fill.safetensors", **self.FILL)
        self.get(fill)  # what it needs can be loaded
        self.assertIn("unet/my\\fill.safetensors", self.uninstall(fill)[1])

    def test_two_files_of_one_name(self):
        """In two folders: what Roodini has loaded for both goes with the second."""
        other = self.lay_own("diffusion_models/older/" + Path(self.MINE).name, **self.FILL)
        self.get(self.mine)
        self.assertEqual(self.uninstall(self.mine)[1], [self.MINE])
        self.uninstall(other)
        self.assertEqual(self.files(), [])

    def test_what_roodini_in_gimp_has_found_runs_with_another_text_encoder(self):
        """It lies in a folder of its own. The list assumes the wrong encoder for it, and GIMP would miss the right one."""
        self.get(FLUX)
        self.assertIn(T5, self.app().uninstall_plan(FLUX).goes, "The other file of her own needs another one")
        (self.models / self.MINE).unlink()
        for folder in ("unet/hf-somebody-flux-fill", "diffusion_models/civitai-123"):
            found = self.lay_own(f"{folder}/flux-fill-fp8.safetensors", **self.FILL)
            self.assertNotIn(T5, self.app().uninstall_plan(FLUX).goes)
            self.get(found)
            self.assertIn(T5_FULL, self.uninstall(found)[1], "Itself it keeps nothing")
        self.assertIn(T5, self.uninstall(FLUX)[1])


class RoodinisOwnEngine(Computer):
    FOLDER = f"engine/{ENGINE_FOLDER}"

    def setUp(self):
        super().setUp()
        comfy_setup.set_engine(self.comfy.parent, folder=ENGINE_FOLDER, step="done")
        self.assertTrue(engine_removal.ours(self.comfy))

    def test_without_notes_only_the_names_that_roodini_gives_are_its_own(self):
        """Who brought a clip_l there that is not noted nobody can tell: an older Roodini, the one in GIMP, or the person long before."""
        self.lay(*self.dests(QWEN), *self.dests(ROREM))
        says, gone = self.uninstall(ROREM)
        self.assertEqual(gone, sorted(d for d in self.dests(ROREM) if "RORem" in d))
        self.assertTrue(says.startswith("This deletes RORem-unet.safetensors, RORem-clip-g.safetensors and") and "your ComfyUI" not in says, says)
        self.assertRegex(says, r"\n\nclip_l\.safetensors \(.+\) stays, because other models or programs may use it\.$")
        self.assertEqual(self.uninstall(QWEN)[1], self.dests(QWEN)[:1])
        self.get(QWEN)
        self.assertEqual(self.files(), sorted([*self.dests(QWEN), CLIP, "vae_approx/taesdxl_decoder.pth"]))

    def test_an_engine_that_was_moved_since(self):
        """docs/install.md advises it where the path is too long. The notes name the old place."""
        self.lay(CLIP)
        self.get(ROREM, DREAM)
        entry = catalog.by_id(self.entries, DREAM)
        self.assertTrue(uninstall_plan.brought(entry, self.models, self.base, str(self.comfy)))
        (self.comfy / engine_removal.FILES_NOTE).parent.mkdir(parents=True)
        (self.comfy / engine_removal.FILES_NOTE).write_text("main.py\n", encoding="utf-8")
        there = self.home / "large drive" / ENGINE_FOLDER
        there.parent.mkdir()
        shutil.move(self.comfy, there)
        self.settings.comfy_dir, self.models = str(there), catalog.default_models_root(str(there))
        self.settings.save(self.base / "config.json")
        self.assertTrue(engine_removal.ours(there))
        self.assertEqual(self.uninstall(ROREM)[1], sorted(d for d in self.dests(ROREM) if "RORem" in d))
        self.assertIn(CLIP, self.files())

    def test_what_stays_when_the_whole_engine_goes(self):
        """The setup and the uninstaller say that everything of the person's stays."""
        parts, rorem = lambda: uninstall_plan.with_the_engine(self.entries, self.comfy, self.base), set(self.dests(ROREM))  # noqa: E731
        kept = lambda: sorted(rorem - parts())  # noqa: E731
        self.assertEqual(kept(), [], "Not there: then its unfinished half goes")
        self.lay(CLIP)
        self.assertEqual(kept(), [CLIP], "RORem is not here: it can only be the person's")
        self.lay(*rorem)
        self.assertEqual(kept(), sorted([CLIP, self.dests(ROREM)[-1]]), "An older version has noted nothing: nobody can tell who brought these")
        self.lay(self.dests(ROREM)[0], "clip/RORem-clip-g.safetensors", content=b"finer ones of her own")
        self.assertEqual(kept(), sorted([*self.dests(ROREM)[:3], self.dests(ROREM)[-1]]), "They have not the listed size")
        for dest in rorem:
            (self.models / dest).unlink()
        self.lay(CLIP)
        self.get(ROREM)
        self.assertEqual(kept(), [CLIP], "It was there before")
        self.uninstall(ROREM)
        self.assertEqual((kept(), self.files()), ([CLIP], [CLIP]))
        (self.models / CLIP).unlink()
        self.get(ROREM)
        self.assertEqual(kept(), [])
        for dest in ("clip/RORem-clip-g.safetensors", self.dests(ROREM)[0], CLIP):
            os.utime(self.models / dest, ((self.models / dest).stat().st_mtime + 60,) * 2)
        self.assertEqual(kept(), sorted([CLIP, "clip/RORem-clip-g.safetensors", self.dests(ROREM)[0]]), "She has written to them since")

    def test_who_else_has_a_say_in_that(self):
        parts, rorem = lambda: uninstall_plan.with_the_engine(self.entries, self.comfy, self.base), set(self.dests(ROREM))  # noqa: E731
        decoder = self.dests(ROREM)[-1]
        self.lay(*self.dests(ROREM)[1:])
        self.get(ROREM)
        self.assertEqual(rorem - parts(), {CLIP, decoder}, "An older version's, of which only the large file was loaded again: the names only Roodini gives go")
        for dest in (CLIP, decoder):
            (self.models / dest).unlink()
        self.get(ROREM)
        self.assertEqual(rorem - parts(), set())
        self.get(FLUX)
        self.assertEqual(rorem - parts(), {CLIP}, "FLUX.1 Fill is no part of the setup, stays, and needs it")

    def test_an_engine_that_stands_aside_while_a_new_one_comes(self):
        """A repair moves it to kept/engine as it is, for as long as the new one takes. Taken off just then, it goes as well."""
        self.lay(CLIP, content=b"a finer one of her own")
        self.lay(*self.dests(DREAM)[1:])
        self.get(QWEN, DREAM)
        aside = self.comfy.parent / "kept" / "engine"
        aside.parent.mkdir()
        shutil.move(self.comfy, aside)
        parts = uninstall_plan.with_the_engine(self.entries, self.comfy, self.base)
        self.assertEqual({CLIP, *self.dests(DREAM)} & parts, {self.dests(DREAM)[0]}, "The decoder is not noted")
        kept = engine_removal.take_off(self.comfy.parent, parts, wait=0.3).kept
        self.assertEqual(sorted(p.relative_to(kept).as_posix() for p in Path(kept).rglob("*") if p.is_file()),
                         sorted(f"models/{d}" for d in (CLIP, self.dests(DREAM)[1], *self.dests(QWEN))))

    def test_what_stands_aside_is_noted_under_the_place_it_came_from(self):
        self.get(ROREM)
        (self.comfy.parent / "kept").mkdir()
        shutil.move(self.comfy, self.comfy.parent / "kept" / "engine")
        self.assertLessEqual(set(self.dests(ROREM)), uninstall_plan.with_the_engine(self.entries, self.comfy, self.base))

    def test_what_another_model_needs_stays_with_it_there_too(self):
        self.get(ROREM, FLUX_Q6)
        parts = uninstall_plan.with_the_engine(self.entries, self.comfy, self.base)
        self.assertEqual({CLIP, *self.dests(ROREM)} & parts, {*self.dests(ROREM)} - {CLIP})
        (self.comfy.parent / "kept").mkdir()
        shutil.move(self.comfy, self.comfy.parent / "kept" / "engine")
        self.assertEqual(uninstall_plan.with_the_engine(self.entries, self.comfy, self.base), parts)

    def test_what_is_kept_of_an_engine(self):
        parts = lambda: uninstall_plan.with_the_engine(self.entries, self.comfy, self.base)  # noqa: E731
        self.get(ROREM)
        for dest in ("clip/RORem-clip-g.safetensors", self.dests(ROREM)[0], CLIP):
            os.utime(self.models / dest, ((self.models / dest).stat().st_mtime + 60,) * 2)
        self.lay(self.dests(QWEN)[0])
        self.assertFalse(parts() & set(self.dests(QWEN)), "No part of the setup")
        gone = engine_removal.take_off(self.comfy.parent, parts(), wait=0.3)
        self.assertEqual(sorted(p.relative_to(gone.kept).as_posix() for p in Path(gone.kept).rglob("*") if p.is_file()),
                         sorted(f"models/{d}" for d in (CLIP, "clip/RORem-clip-g.safetensors", self.dests(ROREM)[0], self.dests(QWEN)[0])))

    def test_what_was_there_before_the_model_was_loaded_is_not(self):
        """Somebody works in Roodini's ComfyUI too and has put a clip_l there. Of a model that is noted, all is noted that Roodini has loaded."""
        self.lay(CLIP)
        self.get(ROREM)
        self.assertEqual(self.uninstall(ROREM)[1], sorted(d for d in self.dests(ROREM) if d != CLIP))

    def test_an_older_engine_in_which_only_the_large_file_was_loaded_again(self):
        """Check everything has found it damaged. The names that only Roodini gives are its own all the same."""
        self.lay(*self.dests(ROREM)[1:])
        self.get(ROREM)
        self.assertEqual(self.uninstall(ROREM)[1], sorted(d for d in self.dests(ROREM) if "RORem" in d))
        self.get(ROREM)
        clip_g = self.models / "clip/RORem-clip-g.safetensors"
        os.utime(clip_g, (clip_g.stat().st_mtime + 60,) * 2)
        self.assertNotIn("clip/RORem-clip-g.safetensors", self.app().uninstall_plan(ROREM).goes, "The note says that it is another one")

    def test_a_helper_that_is_another_one_by_the_time(self):
        """Without a note only the look of the question can tell."""
        self.lay(*self.dests(ROREM))
        self.app().remove_model(ROREM)
        clip_g = self.models / "clip/RORem-clip-g.safetensors"
        os.utime(clip_g, (clip_g.stat().st_mtime + 60,) * 2)
        said = self.run_task(self.tasks.pop())
        self.assertEqual((said["code"], self.files()), ("kept", sorted(self.dests(ROREM))))
        self.assertIn("RORem-clip-g.safetensors has changed in the meantime", said["message"])

    def test_nor_her_own_version_in_the_place_of_one_that_was_loaded(self):
        self.get(ROREM)
        clip, unet = self.models / CLIP, self.models / self.dests(ROREM)[0]
        os.utime(clip, (clip.stat().st_mtime + 60,) * 2)
        self.assertNotIn(CLIP, self.app().uninstall_plan(ROREM).goes)
        entry, about = catalog.by_id(self.entries, ROREM), (self.models, self.base, str(self.comfy))
        self.assertTrue(uninstall_plan.brought(entry, *about))
        os.utime(unet, (unet.stat().st_mtime + 60,) * 2)
        self.assertFalse(uninstall_plan.brought(entry, *about), "The setup would delete it without a question")

    def test_an_engines_folder_that_is_a_link_to_her_own_comfyui(self):
        """She saves a second download that way. Roodini's own engine that was moved has its list of files in it."""
        hers = self.home / "her own ComfyUI"
        shutil.move(self.comfy, hers)
        link(self.comfy, hers)
        self.lay(*self.dests(ROREM))
        entry, about = catalog.by_id(self.entries, ROREM), (self.models, self.base, str(self.comfy))
        self.assertFalse(uninstall_plan.brought(entry, *about))
        self.assertEqual(list(self.app().uninstall_plan(ROREM).goes), self.dests(ROREM)[:1])
        (hers / engine_removal.FILES_NOTE).parent.mkdir(parents=True)
        (hers / engine_removal.FILES_NOTE).write_text("main.py\n", encoding="utf-8")
        self.assertTrue(uninstall_plan.brought(entry, *about))

    def test_a_collection_that_is_linked_into_it_is_not(self):
        self.models.rmdir()
        link(self.models, self.home / "collection")
        self.lay(*self.dests(ROREM))
        says, gone = self.uninstall(ROREM)
        self.assertEqual(gone, self.dests(ROREM)[:1])
        self.assertIn("clip_l.safetensors", says)

    def test_what_may_go_without_a_question(self):
        entry = catalog.by_id(self.entries, ROREM)
        brought = lambda comfy: uninstall_plan.brought(entry, catalog.default_models_root(str(comfy)), self.base, str(comfy))  # noqa: E731
        self.lay(*self.dests(ROREM))
        uninstall_plan.note(self.base, self.base / "config.json")
        self.assertTrue(brought(self.comfy), "An older version has loaded it, and noted nothing. A note about another place says nothing")
        self.assertFalse(uninstall_plan.brought(entry, self.models, self.base, ""), "The setup knows that it lay there before")
        self.get(DREAM)
        self.assertTrue(brought(self.comfy), "Whoever has loaded one more model since can still take off the older parts")
        (self.base / uninstall_plan.NOTES).unlink()
        theirs = self.home / "theirs"
        for dest in self.dests(ROREM):
            path = catalog.default_models_root(str(theirs)) / dest
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body(dest))
        self.assertFalse(brought(theirs), "It was there before, or an older version has loaded it")
        unet = catalog.default_models_root(str(theirs)) / self.dests(ROREM)[0]
        uninstall_plan.note(self.base, unet)
        self.assertTrue(brought(theirs))
        os.utime(unet, (unet.stat().st_mtime - 60,) * 2)
        self.assertFalse(brought(theirs), "Another one has its name now")
        two = catalog.by_id(self.entries, PATCH)
        for f in two.files:
            path = uninstall_plan.place(self.home / "theirs" / "models", f)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body(f.dest))
        uninstall_plan.note(self.base, self.home / "theirs" / "models" / two.files[0].dest)
        self.assertFalse(uninstall_plan.brought(two, self.home / "theirs" / "models", self.base, str(theirs)), "Only one of its two files")
        shutil.rmtree(self.models / "unet")
        link(self.models / "unet", self.home / "shared")
        self.lay(self.dests(ROREM)[0])
        self.assertFalse(brought(self.comfy), "In Roodini's own engine, but behind the person's link")


    def test_unasked_goes_only_what_is_roodinis_for_certain(self):
        """The setup's "Take it off" asks nothing. A model that somebody has trained further has the name and the size of the listed one."""
        self.lay(*self.dests(ROREM))
        self.app().remove_model(ROREM)
        self.assertEqual(self.run_task(self.tasks.pop())["state"], "done", "An older version has loaded it: its contents say so")
        self.assertEqual(self.files(), sorted([CLIP, self.dests(ROREM)[-1]]))
        for dest in (self.dests(ROREM)[0], "clip/RORem-clip-g.safetensors"):
            with self.subTest(dest):
                self.lay(*self.dests(ROREM))
                self.lay(dest, content=body(dest)[::-1])
                self.app().remove_model(ROREM)
                before, said = self.files(), self.run_task(self.tasks.pop())
                self.assertEqual((said["state"], said["code"], self.files()), ("error", "kept", before))
                self.assertTrue(said["message"].startswith(f"Nothing was deleted: {self.models / dest} has the name and the size of"), said["message"])
        self.app().remove_model(ROREM)
        del self.tasks[0]["unasked"]
        self.assertEqual(self.run_task(self.tasks.pop())["code"], "kept", "0.54.2 has put it into the queue, and does not say whether it had asked")
        self.assertIn(self.dests(ROREM)[0], self.uninstall(ROREM)[1], "The question has named it, and the answer was yes")
        self.get(ROREM)
        with mock.patch.object(downloads, "_sha256_of", side_effect=AssertionError("read for nothing")):
            self.app().remove_model(ROREM)
            self.assertEqual(self.run_task(self.tasks.pop())["state"], "done", "Noted: nobody has to read 6 GB")

    def test_a_file_whose_contents_the_list_does_not_tell(self):
        self.entries = [dataclasses.replace(e, files=tuple(dataclasses.replace(f, sha256=None) for f in e.files)) if e.id == ROREM else e for e in self.entries]
        self.lay(*self.dests(ROREM))
        self.app().remove_model(ROREM)
        self.assertEqual(self.run_task(self.tasks.pop())["code"], "kept")
        self.assertEqual(self.files(), sorted(self.dests(ROREM)))

    def test_it_can_be_stopped_while_it_reads(self):
        self.lay(*self.dests(ROREM))
        self.app().remove_model(ROREM)
        (self.worker.tasks_dir / "cancel").write_text("")
        self.assertEqual((self.run_task(self.tasks.pop())["state"], self.files()), ("cancelled", sorted(self.dests(ROREM))))

    def test_what_only_looks_like_a_part_stays_when_the_engine_goes(self):
        parts = lambda: uninstall_plan.with_the_engine(self.entries, self.comfy, self.base)  # noqa: E731
        hers = lambda **more: uninstall_plan.not_the_listed(self.entries, self.comfy, self.base, parts(), **more)  # noqa: E731
        self.lay(*self.dests(ROREM), *self.dests(DREAM))
        self.assertEqual(hers(), set(), "An older version has loaded them")
        unet, clip_g = self.dests(ROREM)[0], "clip/RORem-clip-g.safetensors"
        self.lay(unet, content=body(unet)[::-1])
        told = []
        self.assertEqual(hers(reading=lambda done, total: told.append((done, total))), {unet})
        self.assertEqual({total for _done, total in told}, {sum(len(body(d)) for d in (*self.dests(DREAM)[:1], *self.dests(ROREM)[:1], clip_g, "vae/RORem-sdxl-vae.safetensors"))})
        self.assertEqual([done for done, _total in told], sorted(done for done, _total in told), "It never goes back")
        with mock.patch.object(downloads, "_sha256_of", side_effect=PermissionError(13, "held")):
            self.assertEqual(hers(), {unet, clip_g, "vae/RORem-sdxl-vae.safetensors", self.dests(DREAM)[0]}, "Nobody can tell what is in them")
        (self.comfy.parent / "kept").mkdir()
        shutil.move(self.comfy, self.comfy.parent / "kept" / "engine")
        self.assertEqual(hers(), {unet}, "The same while a new engine comes")
        kept = engine_removal.take_off(self.comfy.parent, parts() - hers(), wait=0.3).kept
        self.assertEqual(sorted(p.relative_to(kept).as_posix() for p in Path(kept).rglob("*") if p.is_file()),
                         sorted(f"models/{d}" for d in (unet, CLIP, self.dests(ROREM)[-1], self.dests(DREAM)[-1])))

    def test_nothing_is_read_that_is_noted(self):
        self.get(ROREM, DREAM, "lama-big")
        with mock.patch.object(downloads, "_sha256_of", side_effect=AssertionError("read for nothing")):
            self.assertEqual(uninstall_plan.not_the_listed(self.entries, self.comfy, self.base,
                                                           uninstall_plan.with_the_engine(self.entries, self.comfy, self.base)), set())


class BehindALink(Computer):
    """People share their models between programs with a link to another folder."""

    def test_the_model_itself_stays_and_its_place_is_named(self):
        there = self.models.with_name("models of mine") / "unet"  # its name begins like the one of the models folder
        link(self.models / "unet", there)
        self.lay(self.dests(ROREM)[0])
        self.get(ROREM)  # its helpers
        app, before = self.app(), self.files()
        plan = app.uninstall_plan(ROREM)
        self.assertEqual((plan.goes, plan.ask), ({}, ""))
        self.assertEqual(plan.says, f"Roodini does not delete RORem. Its file is {os.path.realpath(there / 'RORem-unet.safetensors')}, and "
                                       "other programs may use it. If nothing else needs it, delete it there yourself.")
        with self.assertRaisesRegex(BackendError, "Roodini does not delete RORem"):
            app.remove_model(ROREM)
        said = self.run_task({"id": "1", "type": "remove", "model_id": ROREM, "models_root": str(self.models), "files": self.dests(ROREM)})
        self.assertEqual((said["state"], said["code"], said["message"]), ("error", "kept", plan.says))
        self.assertEqual((self.tasks, self.files()), ([], before))
        self.assertTrue(catalog.last_problem({"id": ROREM, "installed": True}, [said]).startswith("Not deleted: Roodini does not"))

    def test_what_roodini_has_loaded_through_one_goes_again(self):
        """The note names the very file. Else 27 GB would stay for ever that nobody else has brought."""
        for folder in ("unet", "clip"):
            link(self.models / folder, self.home / "large drive" / folder)
        self.get(ROREM)
        self.assertTrue((self.home / "large drive/unet/RORem-unet.safetensors").is_file())
        self.assertEqual(self.uninstall(ROREM)[1], sorted(self.dests(ROREM)))
        self.assertEqual([p for p in (self.home / "large drive").rglob("*") if p.is_file()], [])
        self.assertEqual(read_json(self.base / uninstall_plan.NOTES), {"files": {}})

    def test_a_helper_file_behind_one_stays_alone(self):
        link(self.models / "clip", self.home / "shared" / "clip")
        self.lay(*self.dests(ROREM))
        says, gone = self.uninstall(ROREM)
        self.assertEqual(gone, self.dests(ROREM)[:1])
        self.assertIn("clip_l.safetensors, RORem-clip-g.safetensors and RORem-sdxl-vae.safetensors", says)

    def test_a_whole_models_folder_that_lies_elsewhere_is_no_reason(self):
        """But the question names the place: other programs may use what lies there."""
        self.models.rmdir()
        collection = self.home / "large {drive}" / "models"
        link(self.models, collection)
        self.get(ROREM)
        self.lay(*self.dests("lama-big"))
        says = self.uninstall("lama-big")[0]
        self.assertRegex(says, r"^This deletes big-lama\.pt \(\d+ B\) from .+, where other programs may use it too\. You can download it again later\.$")
        self.assertIn(f" from {os.path.realpath(collection)}, where", says)
        self.assertIn("where other programs may use them too.", self.uninstall(ROREM)[0])
        self.assertEqual(self.files(), [])

    def test_a_drive_that_is_not_there_when_its_turn_comes(self):
        """Nothing was deleted then, and it must not look as if it were."""
        there, away = self.home / "large drive", self.home / "not connected"
        for folder in (self.models / "unet", self.models):
            with self.subTest(folder.name):
                shutil.rmtree(folder, ignore_errors=True)
                link(folder, there / folder.name)
                self.get(ROREM)
                models = [ROREM, *([self.lay_own("checkpoints/mine.safetensors", **AFileOfOnesOwn.SDXL)] if folder == self.models else [])]
                for model in models:
                    self.say_yes(model)
                there.rename(away)
                while self.tasks:
                    said = self.run_task(self.tasks.pop(0))
                    self.assertEqual((said["state"], said["code"]), ("error", "drive" if said["model_id"] == ROREM else "kept"), said)
                    self.assertIn("connect that drive, then uninstall the model again", said["message"])
                    self.assertEqual(ui_text.with_next_step(said["message"]), said["message"], "GIMP adds nothing about a fault")
                plan = self.app().uninstall_plan(ROREM)
                self.assertEqual((plan.goes, plan.ask), ({}, ""))
                self.assertIn(f"Roodini cannot delete RORem right now: {folder} cannot be reached.", plan.says)
                self.assertEqual(uninstall_plan.left_overs(self.entries, self.models, self.base, str(self.comfy)), set(), "It may well be there")
                away.rename(there)
                gone = [file for model in models for file in self.uninstall(model)[1]]
                self.assertEqual(sorted(gone), sorted([*self.dests(ROREM), *["checkpoints/mine.safetensors"] * (len(models) - 1)]))

    def second_drive(self, folder):
        """This folder leads there. (where it lies, where it is while it is not connected)"""
        link(self.models / folder, self.home / "second drive" / folder)
        return self.home / "second drive", self.home / "not connected"

    def rows(self):
        app = self.app()
        app.require_backend_install = lambda: None
        app.active_model_id, app._has_hf_key = lambda: "", lambda: False
        return {row["id"]: row for row in app.model_rows()}

    def test_a_helper_on_a_drive_that_is_away(self):
        """All of the model goes, or nothing: its 9 GB would stay, and later no list offers them."""
        there, away = self.second_drive("text_encoders")
        self.get(QWEN)
        self.say_yes(QWEN)
        there.rename(away)
        said = self.run_task(self.tasks.pop())
        self.assertEqual((said["state"], said["code"]), ("error", "drive"))
        self.assertTrue(all((self.models / d).is_file() for d in self.dests(QWEN) if not d.startswith("text")), "nor did the rest go")
        plan = self.app().uninstall_plan(QWEN)
        self.assertEqual((plan.goes, plan.away), ({}, True))
        self.assertIn(f"{self.models / 'text_encoders'} cannot be reached", plan.says)
        away.rename(there)
        self.assertEqual(self.uninstall(QWEN)[1], sorted(self.dests(QWEN)))

    def test_what_is_no_reason_to_wait_for_a_drive(self):
        """A helper that another model needs stays anyway, and nobody misses 5 MB for the preview."""
        there, away = self.second_drive("vae_approx")
        self.get(DREAM)
        there.rename(away)
        self.assertEqual(self.uninstall(DREAM)[1], self.dests(DREAM)[:1])
        away.rename(there)
        self.second_drive("clip")
        self.get(FLUX, FLUX_Q6)
        there.rename(away)
        self.assertEqual(list(self.app().uninstall_plan(FLUX).goes), self.dests(FLUX)[:1])
        away.rename(there)
        self.second_drive("text_encoders")
        theirs = next(d for d in self.dests(QWEN) if d.startswith("text_encoders/"))
        self.lay(theirs)  # it was there before Roodini, and stays whatever becomes of the model
        self.get(QWEN)
        there.rename(away)
        self.assertEqual(self.uninstall(QWEN)[1], sorted(d for d in self.dests(QWEN) if d != theirs))

    def test_a_known_model_that_is_away_needs_its_own_helpers_only(self):
        """It is a link to the other drive. Nobody has to wonder what lies there."""
        self.get(FLUX_FULL)
        link(self.models / self.dests(FLUX_Q6)[0], self.home / "away")
        shutil.rmtree(self.home / "away")
        goes = self.app().uninstall_plan(FLUX_FULL).goes
        self.assertEqual((T5_FULL in goes, CLIP in goes), (True, False))

    def test_the_list_says_that_the_drive_is_away(self):
        """Meanwhile it looks as if the model had been deleted."""
        there, away = self.second_drive("unet")
        self.get(ROREM)
        self.say_yes(ROREM)
        there.rename(away)
        said, row = self.run_task(self.tasks.pop()), self.rows()[ROREM]
        self.assertEqual((row["installed"], row["removable"]), (False, False))
        self.assertRegex(catalog.last_problem(row, [said]), "^Not deleted: Roodini cannot delete RORem right now: .+ cannot be reached")

    def test_a_comfyui_whose_drive_is_away(self):
        """All of it, with every folder. That is not one that was chosen since."""
        folder = self.home / "drive" / "my ComfyUI"  # under another name nobody can tell its layout without looking
        for name in ("python_embeded", "ComfyUI/models"):
            (folder / name).mkdir(parents=True)
        self.comfy, self.models, self.settings.comfy_dir = folder, catalog.default_models_root(str(folder)), str(folder)
        self.settings.save(self.base / "config.json")
        self.get(ROREM)
        self.say_yes(ROREM)
        (self.home / "drive").rename(self.home / "away")
        said = self.run_task(self.tasks.pop())
        self.assertEqual((said["state"], said["code"]), ("error", "drive"))
        self.assertIn(f"Nothing was changed: {folder} cannot be reached.", said["message"])
        plan = uninstall_plan.plan(catalog.by_id(self.entries, ROREM), self.entries, self.models, self.base, str(folder))
        self.assertEqual((plan.goes, plan.away), ({}, True))
        (self.home / "drive" / "my ComfyUI").mkdir(parents=True)
        self.settings.comfy_dir = str(self.home / "another")
        self.settings.save(self.base / "config.json")
        self.tasks.append({"id": "2", "type": "remove", "model_id": ROREM, "models_root": str(self.models), "files": self.dests(ROREM)})
        self.assertIn("Another ComfyUI folder was chosen", self.run_task(self.tasks.pop())["message"])

    def test_who_needs_the_patch_when_the_drive_is_back(self):
        there, away = self.second_drive("checkpoints")
        self.get(PATCH, REALVIS)
        there.rename(away)
        self.assertFalse(self.rows()[PATCH]["removable"])
        self.assertIn("RealVisXL V5.0 needs this model", self.app().uninstall_plan(PATCH).says)

    def test_what_leads_nowhere(self):
        link(self.home / "a", self.home / "b")
        (self.home / "b" / "c").mkdir()
        self.assertIsNone(downloads.leads_nowhere(self.home / "a" / "c" / "d" / "file"))
        (self.home / "b").rename(self.home / "z")
        self.assertEqual(downloads.leads_nowhere(self.home / "a" / "c" / "d" / "file"), self.home / "a", "However deep it lies")

    def test_nothing_is_asked_when_nothing_goes(self):
        """Q4's large file was deleted by hand, and Q6, which needs the others, is on its way."""
        self.get(FLUX)
        (self.models / self.dests(FLUX)[0]).unlink()
        self.tasks.append({"id": "9", "type": "download", "model_id": FLUX_Q6})
        plan = self.app().uninstall_plan(FLUX)
        self.assertEqual((plan.goes, plan.ask, plan.says),
                         ({}, "", "There is nothing of FLUX.1 Fill [dev] GGUF Q4_0 that can go right now: another model needs what is left of it."))
        self.tasks.clear()
        self.assertTrue(self.app().uninstall_plan(FLUX).ask)

    def test_the_helpers_of_a_model_that_may_be_there_stay(self):
        """FLUX.1 Fill as one file lies in a folder that leads to a drive which is not connected. It needs clip_l as well."""
        self.get(ROREM)
        self.assertIn(CLIP, self.app().uninstall_plan(ROREM).goes)
        link(self.models / "diffusion_models", self.home / "away")
        (self.home / "away").rmdir()
        with mock.patch.object(uninstall_plan, "_stranger", return_value=False):
            self.assertNotIn(CLIP, self.app().uninstall_plan(ROREM).goes)

    def test_room_is_looked_for_where_the_folder_leads(self):
        link(self.models / "checkpoints", self.home / "roomy")
        app = self.app()
        room = lambda path: SimpleNamespace(free=1 << 40 if "checkpoints" in str(path) else 0)  # noqa: E731
        with mock.patch("roodini.app.shutil.disk_usage", room):
            app.queue_download(REALVIS, include_dependencies=False)
            with self.assertRaisesRegex(ModelMissing, r"^There is not enough room for RORem: 512\.0 MB are needed, and \? are free\.$"):
                app.queue_download(ROREM)
        self.assertEqual([t["model_id"] for t in self.tasks], [REALVIS])

    def test_each_drive_needs_its_own_room(self):
        """RORem's text encoders go to a second drive, which is full. What is there already takes none."""
        link(self.models / "clip", self.home / "clip")
        real = Path.stat

        def on_two_drives(path, **more):
            said = real(path, **more)
            return SimpleNamespace(st_mode=said.st_mode, st_size=said.st_size, st_mtime=said.st_mtime, st_dev=said.st_dev + (path.name == "clip"))

        room = lambda path: SimpleNamespace(free=0 if Path(path).name == "clip" else 1 << 40)  # noqa: E731
        with mock.patch.object(Path, "stat", on_two_drives), mock.patch("roodini.app.shutil.disk_usage", room):
            with self.assertRaisesRegex(ModelMissing, "^There is not enough room for RORem"):
                self.app().queue_download(ROREM)
            self.lay(CLIP, "clip/RORem-clip-g.safetensors")
            self.app().queue_download(ROREM)
        self.assertEqual(len(self.tasks), 1)


class Clock:
    """For the worker time passes only while it sleeps: no test waits for its patience, and a busy computer changes nothing."""

    now = 1000.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds

    def __getattr__(self, name):
        return getattr(time, name)


class AFileInUse(Computer):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(supervisor, "time", Clock())
        patch.start()
        self.addCleanup(patch.stop)

    def hold(self, *dests, busy=False, used=0.0):
        """These files are open in the engine, which lets go when it ends."""
        write_json(self.base / "server-state.json", {"url": "http://127.0.0.1:9", "supervisor_pid": os.getpid(), "last_used": used,
                                                     "command": [str(self.comfy / "main.py")]})
        held = {self.models / dest for dest in dests}
        for patch in (mock.patch.object(supervisor.TaskWorker, "_is_held", staticmethod(lambda path: path in held and not self.state().get("stop"))),
                      mock.patch.object(supervisor, "server_busy", lambda _url: busy)):
            patch.start()
            self.addCleanup(patch.stop)

    def state(self):
        return read_json(self.base / "server-state.json")

    def test_an_engine_that_has_nothing_to_do_is_asked_to_end(self):
        self.get(ROREM)
        self.hold("unet/RORem-unet.safetensors", CLIP)
        self.uninstall(ROREM)
        self.assertEqual((self.files(), self.state()["stop"], self.state()["url"]), ([], "idle", "http://127.0.0.1:9"))

    def test_what_the_lists_say_meanwhile(self):
        self.get(ROREM)
        self.hold(self.dests(ROREM)[0])
        said, row = [], {"id": ROREM}
        self.app().remove_model(ROREM)
        with mock.patch.object(supervisor, "server_busy", lambda _url: said.append(
                catalog.row_status(row, self.worker.status["current"], [ROREM], [ROREM]))):
            self.run_task(self.tasks.pop())
        self.assertEqual(set(said), {"Removing"}, "Nobody can stop it any more")

    def test_an_engine_of_another_comfyui_is_nobodys_business(self):
        self.get(ROREM)
        self.hold(self.dests(ROREM)[0])
        write_json(self.base / "server-state.json", {**self.state(), "command": [str(self.home / "another" / "main.py")]})
        self.app().remove_model(ROREM)
        self.assertEqual((self.run_task(self.tasks.pop())["code"], "stop" in self.state()), ("held", False))

    def test_it_can_be_cancelled(self):
        """GIMP's list does that, and an update of Roodini needs the worker to end."""
        self.get(ROREM)
        self.hold(self.dests(ROREM)[0], busy=True)
        self.app().remove_model(ROREM)
        (self.worker.tasks_dir / "cancel").write_text("")
        self.assertEqual((self.run_task(self.tasks.pop())["state"], self.files()), ("cancelled", sorted(self.dests(ROREM))))

    def test_it_was_held_because_a_new_one_was_saved(self):
        """A trainer writes a file of one's own anew while its removal waits for it. Nobody can get that one back."""
        path, mine = self.models / "checkpoints/mine.safetensors", self.lay_own("checkpoints/mine.safetensors", **AFileOfOnesOwn.SDXL)
        self.say_yes(mine)
        saved = []

        def is_held(_path):
            if not saved:
                saved.append(os.utime(path, (path.stat().st_mtime + 60,) * 2))
                return True
            return False

        with mock.patch.object(supervisor.TaskWorker, "_is_held", staticmethod(is_held)):
            said = self.run_task(self.tasks.pop())
        self.assertEqual((said["code"], path.exists(), saved), ("kept", True, [None]))

    def test_somebody_deletes_it_by_hand_meanwhile(self):
        self.get(ROREM)
        self.app().remove_model(ROREM)
        gone = []

        def is_held(path):
            if not gone:
                gone.append(path.unlink())
                return True
            return False

        with mock.patch.object(supervisor.TaskWorker, "_is_held", staticmethod(is_held)):
            said = self.run_task(self.tasks.pop())
        self.assertEqual((said["state"], self.files(), gone), ("done", [], [None]))

    @unittest.skipUnless(os.name == "nt", "elsewhere an open file can be deleted")
    def test_a_file_that_is_opened_in_the_very_moment(self):
        path, mine = self.models / "checkpoints/mine.safetensors", self.lay_own("checkpoints/mine.safetensors", **AFileOfOnesOwn.SDXL)
        self.say_yes(mine)
        with mock.patch.object(supervisor.TaskWorker, "_is_held", staticmethod(lambda _path: False)), open(path, "rb"):
            said = self.run_task(self.tasks.pop())
        self.assertEqual((said["state"], said["code"], path.exists()), ("error", "held", True))

    def test_not_while_a_job_is_being_prepared(self):
        """It has asked for the engine, and stands in no queue yet."""
        self.get(ROREM)
        self.hold("unet/RORem-unet.safetensors", used=time.time() + 60)
        self.app().remove_model(ROREM)
        self.assertEqual(self.run_task(self.tasks.pop())["code"], "held")
        self.assertNotIn("stop", self.state())

    def test_nor_when_one_has_come_in_the_very_moment(self):
        self.get(ROREM)
        self.hold("unet/RORem-unet.safetensors")

        def asked(_url):  # the answer takes a while, and meanwhile somebody presses Remove
            write_json(self.base / "server-state.json", {**self.state(), "last_used": time.time() + 60})
            return False

        with mock.patch.object(supervisor, "server_busy", asked), mock.patch.object(supervisor.TaskWorker, "IDLE_FOR", 0.0):  # at once
            self.app().remove_model(ROREM)
            self.assertEqual(self.run_task(self.tasks.pop())["code"], "held")
        self.assertNotIn("stop", self.state())

    def test_not_in_the_pause_between_two_rounds(self):
        """An Expand in several rounds leaves the engine's queue empty for a moment."""
        self.get(ROREM)
        self.hold("unet/RORem-unet.safetensors")
        rounds = iter([True, False] * 1000)
        with mock.patch.object(supervisor, "server_busy", lambda _url: next(rounds)):
            self.app().remove_model(ROREM)
            self.assertEqual(self.run_task(self.tasks.pop())["code"], "held")
        self.assertNotIn("stop", self.state())

    def test_never_during_a_job_and_then_nothing_goes(self):
        """Not half a model either: no list would show what is left of it."""
        self.get(QWEN)
        for busy in (True, None):  # None: it does not answer, so it has loaded nothing
            with self.subTest(busy):
                self.hold(self.dests(QWEN)[1], busy=busy)
                self.app().remove_model(QWEN)
                said = self.run_task(self.tasks.pop())
                self.assertEqual((said["state"], said["code"], self.files()), ("error", "held", sorted(self.dests(QWEN))))
                why = ("Another program may be using it, often the AI engine (ComfyUI). Stop that one, then try again." if os.name == "nt" else
                       f"You need permission to write to it and to its folder, {self.models / 'text_encoders'}. Change that, then try again.")
                self.assertEqual(said["message"], f"qwen_2.5_vl_7b_fp8_scaled.safetensors could not be changed. {why}")
                self.assertNotIn("stop", self.state())

    @unittest.skipIf(os.name == "nt" or getattr(os, "geteuid", int)() == 0, "POSIX permissions")
    def test_a_folder_in_which_nobody_but_its_owner_may_delete(self):
        self.get(ROREM)
        folder = self.models / "vae"
        folder.chmod(0o555)
        try:
            self.app().remove_model(ROREM)
            said = self.run_task(self.tasks.pop())
            self.assertEqual((said["code"], self.files()), ("held", sorted(self.dests(ROREM))))
            self.assertIn(f"You need permission to write to it and to its folder, {folder}.", said["message"])
        finally:
            folder.chmod(0o755)

    @unittest.skipUnless(os.name == "nt", "elsewhere an open file can be deleted")
    def test_what_windows_says_of_an_open_file(self):
        self.lay(CLIP)
        path = self.models / CLIP
        with open(path, "rb"):
            self.assertTrue(self.worker._is_held(path))
        self.assertFalse(self.worker._is_held(path))
        self.assertEqual(path.read_bytes(), body(CLIP))
        self.assertFalse(self.worker._is_held(path.with_name("nothing")))


class OtherReasons(Computer):
    """What else a list has to say of a model of this ComfyUI."""

    def test_a_file_that_is_in_the_way_is_named_before_anything_is_loaded(self):
        for model, dest in ((ROREM, CLIP), (FLUX, AE), (FLUX, T5)):
            with self.subTest(model=model, dest=dest):
                self.lay(dest, content=b"of another program")
                said = self.run_task({"id": "1", **self.app().download_task(catalog.by_id(self.entries, model))})
                self.assertEqual((said["state"], said["code"], self.asked), ("error", "exists", []))
                self.assertIn(f"{Path(dest).name} is already in", said["message"])
                self.assertEqual((self.models / dest).read_bytes(), b"of another program")
                (self.models / dest).unlink()

    def test_a_link_to_a_drive_that_is_not_there_right_now(self):
        """The person's own. A file in its place would take it away. (Windows makes a link to a file only for an administrator or a
        developer. One to a folder that is gone looks the same.)"""
        path = self.models / CLIP
        link(path, self.home / "away")
        (self.home / "away").rmdir()
        said = self.run_task({"id": "1", **self.app().download_task(catalog.by_id(self.entries, ROREM))})
        self.assertEqual((said["state"], said["code"], self.asked, os.path.lexists(path)), ("error", "exists", [], True))
        self.assertIn("is a link to a place that is not there right now, so it was left alone.", said["message"])
        part = downloads.part_path(path)
        part.write_bytes(b"loaded meanwhile")
        with self.assertRaises(downloads.DownloadError):
            downloads._put_in_place(part, downloads.DownloadResult(path, 0, None, 0), keep_existing=True)
        self.assertEqual((os.path.lexists(path), path.exists()), (True, False))

    def test_a_folder_that_leads_to_a_drive_that_is_not_there_right_now(self):
        """People link checkpoints/ or clip/ alone, too. It is said before gigabytes have come for the other folders."""
        link(self.models / "clip", self.home / "away")
        (self.home / "away").rmdir()
        said = self.run_task({"id": "1", **self.app().download_task(catalog.by_id(self.entries, ROREM))})
        self.assertEqual((said["state"], said["code"], self.asked), ("error", "exists", []))
        self.assertTrue(said["message"].startswith(f"clip in {self.models} is a link to a place that is not there right now"), said["message"])
        os.rmdir(self.models / "clip") if os.name == "nt" else (self.models / "clip").unlink()
        link(self.models / "vae_approx", self.home / "away")
        (self.home / "away").rmdir()
        self.get(ROREM)
        os.rmdir(self.models / "vae_approx") if os.name == "nt" else (self.models / "vae_approx").unlink()
        self.assertEqual(self.files(), sorted(self.dests(ROREM)[:-1]), "The preview's decoder, 5 MB, stops no model")

    def test_a_models_folder_that_cannot_be_reached(self):
        """It leads to a drive that is not connected."""
        self.models.rmdir()
        link(self.models, self.home / "away")
        (self.home / "away").rmdir()
        with self.assertRaisesRegex(ModelMissing, "^The folder for the models, .+, cannot be reached. If it leads to another drive, connect"):
            self.app().queue_download(ROREM)
        self.assertEqual(self.tasks, [])

    def test_another_decoder_for_the_preview_is_simply_left_alone(self):
        self.lay("vae_approx/taesdxl_decoder.pth", content=b"another one")
        self.get(ROREM)
        self.assertEqual((self.models / "vae_approx/taesdxl_decoder.pth").read_bytes(), b"another one")

    def test_another_folder_was_chosen_before_its_turn_came(self):
        before = str(self.home / "before")
        for kind in ("remove", "download", "install_nodes"):
            said = self.run_task({"id": "1", "type": kind, "model_id": ROREM, "models_root": before, "custom_nodes_dir": before, "python": before, "files": []})
            self.assertEqual((said["state"], said["message"]), ("error", "Another ComfyUI folder was chosen before its turn came. If you still want it, try again."))
            self.assertEqual(ui_text.with_next_step(said["message"]), said["message"], "GIMP adds no advice of its own")

    def test_half_of_a_helper_is_no_model(self):
        """Only the Q6 version was asked for. The others need the same T5, and nothing of them is here."""
        half = downloads.part_path(self.models / T5)
        half.parent.mkdir(parents=True)
        half.write_bytes(b"half")
        self.lay(self.dests(FLUX_Q6)[0])
        can_go = lambda model: catalog.removable(e := catalog.by_id(self.entries, model), catalog.install_status(e, self.models, None))  # noqa: E731
        self.assertEqual([can_go(m) for m in (FLUX_Q6, FLUX, FLUX_FULL)], [True, False, False])
        left = lambda: uninstall_plan.left_overs(self.entries, self.models, self.base, str(self.comfy))  # noqa: E731
        self.assertEqual(left(), set(), "Q6 is here and needs the rest of it")
        (self.models / self.dests(FLUX_Q6)[0]).unlink()
        self.assertEqual(left(), {FLUX, FLUX_Q6}, "Now nothing here needs it, and somebody has to be able to delete it")
        self.assertEqual(self.uninstall(FLUX_Q6)[1], [f"{T5}.part"])
        self.assertEqual(left(), set())
        downloads.part_path(self.models / self.dests(FLUX)[0]).write_bytes(b"half")
        self.assertTrue(can_go(FLUX))

    def test_a_helper_that_no_list_shows_is_not_promised_there(self):
        """Another file has the name of the patch. It is no patch, so there is no row for it."""
        for content, told in ((None, True), (b"another file", False)):
            self.get(REALVIS)
            self.lay(*self.dests(PATCH), content=content)
            self.assertEqual("stays in the list" in self.uninstall(REALVIS)[0], told)

    def test_a_reason_belongs_to_its_folder(self):
        self.lay(CLIP, content=b"of another program")
        said = self.run_task({"id": "1", **self.app().download_task(catalog.by_id(self.entries, ROREM))})
        nodes = {"custom_nodes_dir": str(catalog.default_custom_nodes_dir(str(self.comfy)))}
        others = [self.run_task({"id": "2", "type": "install_nodes", "model_id": FLUX, **nodes}),
                  self.run_task({"id": "3", "type": "download", "model_id": "nothing", "plan": True})]
        self.assertEqual([t["state"] for t in others], ["error"] * 2)
        older = {k: v for k, v in said.items() if k != "models_root"}
        self.assertEqual(catalog.told_of(self.models, [said, *others, older]), [said, *others, older])
        self.assertEqual(catalog.told_of(self.home / "another" / "models", [said, *others, older]), [older])

    def test_a_model_that_is_not_whole_says_why_it_is_still_there(self):
        row = {"id": FLUX, "installed": False, "removable": True}
        said = {"type": "remove", "model_id": FLUX, "state": "error", "message": "It is in use.", "finished": time.time()}
        self.assertEqual(catalog.last_problem(row, [said]), "Not deleted: It is in use.")
        self.assertEqual(catalog.last_problem({**row, "removable": False}, [said]), "")

    def test_packages_that_do_not_come_are_told_in_plain_words(self):
        """What pip says is for the log."""
        node, nodes = catalog.by_id(self.entries, FLUX).requires_nodes[0], catalog.default_custom_nodes_dir(str(self.comfy))
        (nodes / node.folder).mkdir(parents=True)
        with (mock.patch.object(self.worker, "checked_node_install", lambda _task: (nodes, Path("python"), [node])),
              mock.patch.object(downloads, "install_custom_node", side_effect=downloads.PipError("pip install failed: no gguf>=0.13.0"))):
            said = self.run_task({"id": "1", "type": "install_nodes", "model_id": FLUX, "custom_nodes_dir": str(nodes)})
        self.assertEqual((said["state"], said["message"]), ("error", (
            "ComfyUI-GGUF needs Python packages from pypi.org, and they could not be installed. Check the internet connection, then try again. "
            "If that does not help, the log says why.")))
        self.assertIn("no gguf>=0.13.0", (self.base / "worker.log").read_text("utf-8"))

    def test_a_forged_name_leads_nowhere(self):
        entry = catalog.by_id(self.entries, ROREM)
        for dest in ("../../evil.safetensors", "C:/evil.safetensors", "/evil.safetensors", "unet/../../evil.safetensors", "unet//RORem-unet.safetensors"):
            with self.subTest(dest), self.assertRaisesRegex(ValueError, "is not a catalog download"):
                self.worker.checked_download_files({"model_id": ROREM, "models_root": str(self.models),
                                                    "files": [{"dest": dest, "url": entry.files[0].url}]})


class AnAddOnWithoutItsPackages(unittest.TestCase):
    """The folder of an add-on counts as installed, so it must not stay when ComfyUI could not load it."""

    REPO, COMMIT = "https://github.com/city96/ComfyUI-GGUF", "a" * 40

    def install(self, nodes, code):
        def runner(cmd, **_k):
            if "-r" in cmd:  # its folder has no name yet, so a computer that goes off now leaves nothing that counts
                self.assertEqual(Path(cmd[-1]).read_text(), "gguf\n")
                self.seen.append((nodes / "ComfyUI-GGUF").exists())
            return SimpleNamespace(returncode=0 if "--version" in cmd else code, stdout="", stderr="no matching distribution")

        def archive(_url, path, **_k):
            with zipfile.ZipFile(path, "w") as z:
                z.comment = self.COMMIT.encode()
                z.writestr("ComfyUI-GGUF-1/requirements.txt", "gguf\n")

        def named(src, dst, move=shutil.move):
            self.assertEqual(downloads.node_marker_commit(Path(src)), self.COMMIT, "Without its mark it is taken for somebody else's")
            return move(src, dst)

        with mock.patch.object(downloads, "download_file", archive), mock.patch.object(downloads.shutil, "move", named):
            downloads.install_custom_node(self.REPO, "ComfyUI-GGUF", self.COMMIT, nodes, Path("python"), runner=runner)

    def test_it_gets_its_name_when_they_are_there(self):
        self.seen = []
        with tempfile.TemporaryDirectory() as tmp:
            nodes, node = Path(tmp), catalog.NodeSpec(self.REPO, "ComfyUI-GGUF", self.COMMIT)
            with self.assertRaisesRegex(RuntimeError, "pip install failed: no matching distribution"):
                self.install(nodes, 1)
            self.assertEqual((catalog.node_missing(nodes, node), list(nodes.iterdir())), (True, []))
            self.install(nodes, 0)
            self.assertFalse(catalog.node_missing(nodes, node))
            self.assertEqual(downloads.node_marker_commit(nodes / "ComfyUI-GGUF"), self.COMMIT)
            with self.assertRaisesRegex(RuntimeError, "pip install failed"):
                self.install(nodes, 1)
            self.assertFalse(catalog.node_missing(nodes, node), "It was there before")
            self.assertEqual(self.seen, [False, False, True])


if __name__ == "__main__":
    unittest.main()
