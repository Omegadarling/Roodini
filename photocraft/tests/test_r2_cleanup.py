# SPDX-License-Identifier: Apache-2.0
"""Round 2, #17 Clean up after yourself: what Roodini leaves in ComfyUI's folders, and its clean-up.

No ComfyUI, no network: engines are stand-ins whose folders are temporary folders on this disk.
"""

import ast
import gc
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini")]

from roodini_photocraft import engine_pictures as ep  # noqa: E402
from roodini_photocraft import tips  # noqa: E402
from roodini_photocraft.howto import hint  # noqa: E402
from roodini_photocraft.service import PICTURES_BUSY, PICTURES_DELETING, JobState, Service  # noqa: E402

from roodini import engine_files, png, workflow  # noqa: E402
from roodini.backend import (  # noqa: E402
    FLUX3_KLEIN_EDIT_TEMPLATE,
    IDEOGRAM46_TEMPLATE,
    MOSS_ANYPAINT_TEMPLATE,
    BackendUnavailable,
    GenerationCancelled,
    InpaintRequest,
    ModelSpec,
    Sampling,
)
from roodini.backends.comfy import ComfyBackend  # noqa: E402
from roodini.comfy_api import ComfyApiError, ComfyClient  # noqa: E402
from roodini.sources import Source  # noqa: E402

# The core's Generate graph tests live in the root tests/ package; their stand-ins are loaded from there by path.
_spec = importlib.util.spec_from_file_location("core_test_txt2img_graphs", ROOT / "tests" / "test_txt2img_graphs.py")
txt2img = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(txt2img)

URL = "http://127.0.0.1:18300"  # a ComfyUI on this computer, at a port no built-in computer uses
OLD = 3600.0  # seconds: older than engine_files.YOUNG


def put(path, data=b"x", age=OLD):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    stamp = time.time() - age
    os.utime(path, (stamp, stamp))
    return path


def same(a, b):
    return os.path.normcase(os.path.realpath(str(a))) == os.path.normcase(os.path.realpath(str(b)))


class FakeEngine:
    """A ComfyUI whose folders lie under ``base``. With ``elsewhere`` its uploads land on another disk (a tunnel)."""

    def __init__(self, base, *, alive=True, elsewhere=None, queue=None, argv=None):
        self.base = Path(base)
        self.alive = alive
        self.disk = Path(elsewhere) if elsewhere else self.base
        self.waiting = queue or {"queue_running": [], "queue_pending": []}
        self.argv = argv if argv is not None else [str(self.base / "main.py"), "--port", "8188"]
        self.calls = []

    def is_alive(self, timeout=3.0):
        self.calls.append("is_alive")
        return self.alive

    def system_stats(self):
        self.calls.append("system_stats")
        return {"system": {"argv": self.argv}}

    def queue(self):
        self.calls.append("queue")
        return self.waiting

    def upload_image(self, filename, data, subfolder="openfill", overwrite=True, folder_type="temp"):
        self.calls.append("upload_image")
        put(self.disk / folder_type / subfolder / filename, data, age=0)
        return f"{subfolder}/{filename} [{folder_type}]"

    def view(self, filename, subfolder="", folder_type="output"):
        self.calls.append("view")
        return (self.disk / folder_type / subfolder / filename).read_bytes()


class TempCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        engine_files._argv.clear()
        self.addCleanup(engine_files._argv.clear)

    def comfy(self, name="comfy"):
        base = self.tmp / name
        base.mkdir(parents=True, exist_ok=True)
        (base / "main.py").write_text("# ComfyUI\n", encoding="utf-8")
        return base


# engine_files: ComfyUI's folders ---------------------------------------------------------------------------------


class FolderTests(TempCase):
    def test_folders_follow_comfyuis_own_rules(self):
        base = self.comfy()
        main = str(base / "main.py")
        found = engine_files.folders_from_argv([main, "--listen", "127.0.0.1", "--port", "8188"])
        for kind in engine_files.KINDS:
            self.assertTrue(same(found.of(kind), base / kind), kind)
        moved = self.tmp / "moved"
        found = engine_files.folders_from_argv([main, "--base-directory", str(moved)])
        self.assertTrue(same(found.input, moved / "input") and same(found.temp, moved / "temp"))
        found = engine_files.folders_from_argv([main, "--base-directory", str(moved), "--input-directory",
                                                str(self.tmp / "in"), f"--output-directory={self.tmp / 'out'}"])
        self.assertTrue(same(found.input, self.tmp / "in") and same(found.output, self.tmp / "out"))
        self.assertTrue(same(found.temp, moved / "temp"))
        # --temp-directory names the folder ComfyUI makes its own temp folder in.
        found = engine_files.folders_from_argv([main, "--temp-directory", str(self.tmp / "scratch")])
        self.assertTrue(same(found.temp, self.tmp / "scratch" / "temp") and same(found.input, base / "input"))
        # argparse takes an unambiguous start of an option.
        found = engine_files.folders_from_argv([main, "--input-dir", str(self.tmp / "in")])
        self.assertTrue(same(found.input, self.tmp / "in"))

    def test_what_cannot_be_told_is_unknown(self):
        base = self.comfy()
        main = str(base / "main.py")
        self.assertIsNone(engine_files.folders_from_argv(None))
        self.assertIsNone(engine_files.folders_from_argv([]))
        self.assertIsNone(engine_files.folders_from_argv(["main.py"]))  # relative: ComfyUI's working folder is unknown
        found = engine_files.folders_from_argv([main, "--input-directory", "relative/in"])
        self.assertIsNone(found.input)
        self.assertTrue(same(found.output, base / "output"))
        found = engine_files.folders_from_argv([main, "--temp-directory", "scratch"])
        self.assertIsNone(found.temp)
        # A start too short to be taken for one of these options.
        found = engine_files.folders_from_argv([main, "--in", str(self.tmp / "x")])
        self.assertTrue(same(found.input, base / "input"))


# engine_files: measuring and deleting -------------------------------------------------------------------------------


class DeleteOldTests(TempCase):
    def setUp(self):
        super().setUp()
        self.base = self.comfy()
        self.folders = engine_files.folders_from_argv([str(self.base / "main.py")])

    def test_measure_counts_only_our_own_files(self):
        put(self.base / "input/openfill/a.png", b"a" * 10)
        put(self.base / "output/openfill/sub/b.png", b"b" * 20)
        put(self.base / "temp/openfill/c.png", b"c" * 30)
        put(self.base / "input/theirs.png", b"t" * 40)
        put(self.base / "temp/ComfyUI_temp_abcde_00001_.png", b"p" * 50)
        # roodini/ and, from before the rename, openfill/ (these files)
        roots = [root for kind in engine_files.KINDS for root in self.folders.owned(kind)]
        usage = engine_files.measure([*roots, None])
        self.assertEqual((usage.files, usage.bytes), (3, 60))

    def test_old_files_go_young_kept_and_locked_ones_stay(self):
        old = put(self.base / "input/openfill/selection/old.png", b"o" * 7)
        young = put(self.base / "output/openfill/young.png", b"y", age=60)
        used = put(self.base / "temp/openfill/used.png", b"u")
        locked = put(self.base / "temp/openfill/locked.png", b"l")
        theirs = put(self.base / "input/theirs.png", b"t")
        unlink = os.unlink

        def refuse(path, *args, **kwargs):
            if Path(path).name == "locked.png":
                raise PermissionError(13, "in use")
            return unlink(path, *args, **kwargs)

        with patch("os.unlink", side_effect=refuse):
            done = engine_files.delete_old(self.folders, {("temp", "openfill/used.png")})
        self.assertEqual((done.files, done.bytes, done.left), (1, 7, 3))
        self.assertFalse(old.exists())
        self.assertFalse(old.parent.exists())  # the emptied subfolder goes
        self.assertTrue(young.exists() and used.exists() and locked.exists() and theirs.exists())
        for kind in engine_files.KINDS:
            self.assertTrue((self.folders.of(kind) / "openfill").is_dir(), kind)  # the openfill folders themselves stay

    def test_a_link_out_of_the_folder_is_never_followed(self):
        outside = put(self.tmp / "elsewhere" / "precious.png", b"keep")
        link = self.base / "input" / "openfill" / "link"
        link.parent.mkdir(parents=True)
        try:
            os.symlink(outside.parent, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            if sys.platform != "win32":
                self.skipTest("symlinks are not allowed here")
            import _winapi

            _winapi.CreateJunction(str(outside.parent), str(link))
        self.assertEqual(engine_files.measure([self.folders.own("input")]).files, 0)
        engine_files.delete_old(self.folders)
        self.assertTrue(outside.exists())

    def test_in_use_reads_the_queue_and_its_folder_tags(self):
        prompt = {"1": {"class_type": "LoadImage", "inputs": {"image": "openfill/a.png [temp]"}},
                  "2": {"class_type": "LoadImage", "inputs": {"image": "openfill/selection/b.png"}},
                  "3": {"class_type": "LoadImage", "inputs": {"image": "openfill/c.png [output]"}},
                  "4": {"class_type": "LoadImage", "inputs": {"image": "theirs.png", "other": ["1", 0]}}}
        queue = {"queue_running": [[0, "p1", prompt, {}, ["9"]]],
                 "queue_pending": [[1, "p2", {"5": {"inputs": {"image": "openfill/d.png [input]"}}}]]}
        self.assertEqual(engine_files.in_use(queue), {("temp", "openfill/a.png"), ("input", "openfill/selection/b.png"),
                                                      ("output", "openfill/c.png"), ("input", "openfill/d.png")})
        self.assertEqual(engine_files.in_use({}), set())
        self.assertEqual(engine_files.in_use(None), set())


# engine_files: a job's own files -------------------------------------------------------------------------------------


class JobFileTests(TempCase):
    def setUp(self):
        super().setUp()
        self.base = self.comfy()
        self.engine = FakeEngine(self.base)

    def noted(self, *files, here=lambda url: url == URL):
        job, token = engine_files.begin(here=here)
        try:
            for kind, subfolder, name, data, on_disk in files:
                engine_files.note(URL, kind, subfolder, name, data)
                if on_disk is not None:
                    put(self.base / kind / subfolder / name, on_disk)
        finally:
            engine_files.end(token)
        return job

    def test_notes_only_inside_a_job_and_up_to_a_bound(self):
        engine_files.note(URL, "temp", "openfill", "stray.png", b"x")
        with patch.object(engine_files, "LIMIT", 2):
            job = self.noted(*[("temp", "openfill", f"{n}.png", b"x", None) for n in range(3)])
        self.assertEqual(len(job.entries), 2)
        self.assertTrue(job.full)
        self.assertIsNone(engine_files._job.get())
        job = self.noted(("temp", "openfill", "a.png", b"x", None), ("temp", "openfill", "a.png", b"y", None))
        self.assertEqual(len(job.entries), 1)  # the same file once, as it was last written
        self.assertFalse(engine_files.here(URL))  # outside a job nothing is on this computer

    def test_the_jobs_temp_and_output_files_go_and_nothing_else(self):
        job = self.noted(("temp", "openfill", "sb-1-image.png", b"upload", b"upload"),
                         ("output", "openfill", "fill-1_00001_.png", b"result", b"result"),
                         ("input", "openfill", "old.png", b"old", b"old"),
                         ("temp", "", "ComfyUI_temp_abcde_00001_.png", b"preview", b"preview"),
                         ("temp", "openfill", "changed.png", b"what was sent", b"something else"),
                         ("temp", "openfill", "gone.png", b"never there", None),
                         ("temp", "openfill/../..", "escape.png", b"e", None))
        log = Mock()
        self.assertEqual(engine_files.clean_up(job, client_for=lambda url: self.engine, log=log), 2)
        self.assertFalse((self.base / "temp/openfill/sb-1-image.png").exists())
        self.assertFalse((self.base / "output/openfill/fill-1_00001_.png").exists())
        for kept in ("input/openfill/old.png", "temp/ComfyUI_temp_abcde_00001_.png", "temp/openfill/changed.png"):
            self.assertTrue((self.base / kept).exists(), kept)
        self.assertNotIn("sb-1", repr(log.info.call_args_list))  # a count, never names

    def test_another_computer_is_never_asked_or_touched(self):
        job = self.noted(("temp", "openfill", "sb-1-image.png", b"upload", b"upload"), here=lambda url: False)
        client_for = Mock(side_effect=AssertionError("no engine may be asked"))
        self.assertEqual(engine_files.clean_up(job, client_for=client_for), 0)
        client_for.assert_not_called()
        self.assertTrue((self.base / "temp/openfill/sb-1-image.png").exists())

    def test_a_prompt_that_still_reads_a_file_keeps_it(self):
        reading = {"1": {"inputs": {"image": "openfill/sb-1-image.png [temp]"}}}
        self.engine.waiting = {"queue_running": [[0, "p", reading]], "queue_pending": []}
        job = self.noted(("temp", "openfill", "sb-1-image.png", b"upload", b"upload"),
                         ("temp", "openfill", "sb-1-mask.png", b"mask", b"mask"))
        self.assertEqual(engine_files.clean_up(job, client_for=lambda url: self.engine), 1)
        self.assertTrue((self.base / "temp/openfill/sb-1-image.png").exists())

    def test_failures_never_raise_and_keep_the_files(self):
        job = self.noted(("temp", "openfill", "sb-1-image.png", b"upload", b"upload"))
        self.engine.queue = Mock(side_effect=ComfyApiError("refused"))
        self.assertEqual(engine_files.clean_up(job, client_for=lambda url: self.engine), 0)
        self.engine.queue = lambda: {}
        self.engine.system_stats = Mock(side_effect=ComfyApiError("refused"))
        self.assertEqual(engine_files.clean_up(job, client_for=lambda url: self.engine), 0)
        self.assertTrue((self.base / "temp/openfill/sb-1-image.png").exists())
        self.assertEqual(engine_files.clean_up(None), 0)

    def test_a_restarted_comfyui_is_asked_for_its_folders_once_more(self):
        engine_files._argv[URL] = (str(self.tmp / "before" / "main.py"),)
        job = self.noted(("temp", "openfill", "sb-1-image.png", b"upload", b"upload"))
        self.assertEqual(engine_files.clean_up(job, client_for=lambda url: self.engine), 1)
        self.assertEqual(self.engine.calls.count("system_stats"), 1)

    def test_the_probe_proves_a_temp_folder_on_this_disk_and_is_removed(self):
        folders = engine_files.folders_from_argv(self.engine.argv)
        self.assertTrue(engine_files.prove_local(self.engine, folders))
        self.assertEqual(list((self.base / "temp" / "roodini").iterdir()), [])  # the probe goes to the new folder
        tunnel = FakeEngine(self.base, elsewhere=self.tmp / "other")
        self.assertFalse(engine_files.prove_local(tunnel, folders))
        self.assertFalse(engine_files.prove_local(self.engine, None))

    def test_a_folder_counts_once_comfyui_serves_one_of_its_files_back(self):
        folders = engine_files.folders_from_argv(self.engine.argv)
        self.assertFalse(engine_files.read_back(self.engine, folders, "input"))  # nothing there to prove
        put(self.base / "input/openfill/selection/a.png", b"a" * 9)
        put(self.base / "input/openfill/b.png", b"b" * 99)
        self.assertTrue(engine_files.read_back(self.engine, folders, "input"))
        other = FakeEngine(self.base, elsewhere=self.tmp / "other")
        put(self.tmp / "other/input/openfill/selection/a.png", b"different")
        self.assertFalse(engine_files.read_back(other, folders, "input"))


# comfy_api -----------------------------------------------------------------------------------------------------------


class ClientTests(unittest.TestCase):
    def client(self, reply):
        client = ComfyClient("http://studio:8188")
        client._request = Mock(return_value=json.dumps(reply).encode())
        return client

    def test_uploads_go_to_comfyuis_temp_folder_and_load_from_there(self):
        client = self.client({"name": "x.png", "subfolder": "openfill", "type": "temp"})
        self.assertEqual(client.upload_image("x.png", b"data"), "openfill/x.png [temp]")
        body = client._request.call_args.args[2]
        self.assertIn(b'name="type"\r\n\r\ntemp\r\n', body)
        client = self.client({"name": "x.png", "subfolder": "", "type": "output"})
        self.assertEqual(client.upload_image("x.png", b"data", subfolder="", folder_type="output"), "x.png [output]")

    def test_an_older_server_that_ignores_the_type_keeps_the_plain_name(self):
        self.assertEqual(self.client({"name": "x.png", "subfolder": "openfill"}).upload_image("x.png", b"d"),
                         "openfill/x.png")
        self.assertEqual(self.client({"name": "x.png", "subfolder": "openfill", "type": "input"})
                         .upload_image("x.png", b"d"), "openfill/x.png")

    def test_a_job_notes_what_it_sends_and_fetches(self):
        entry = {"outputs": {"save": {"images": [{"filename": "ComfyUI_temp_abc_00001_.png", "subfolder": "",
                                                  "type": "temp"}]},
                             "other": {"images": [{"filename": "theirs.png", "subfolder": "", "type": "output"}]}}}
        job, token = engine_files.begin(here=lambda url: True)
        try:
            client = self.client({"name": "x.png", "subfolder": "openfill", "type": "temp"})
            client.upload_image("x.png", b"data")
            client.view = Mock(return_value=b"result")
            self.assertEqual(client.output_images(entry, "save"), [b"result"])
        finally:
            engine_files.end(token)
        client.view.assert_called_once_with("ComfyUI_temp_abc_00001_.png", "", "temp")
        self.assertEqual(set(job.entries), {("http://studio:8188", "temp", "openfill", "x.png"),
                                            ("http://studio:8188", "temp", "", "ComfyUI_temp_abc_00001_.png")})
        self.assertEqual(job.entries[("http://studio:8188", "temp", "", "ComfyUI_temp_abc_00001_.png")].size, 6)

    def test_without_a_node_only_saved_images_come(self):
        client = self.client({})
        client.view = Mock(return_value=b"saved")
        entry = {"outputs": {"a": {"images": [{"filename": "p.png", "type": "temp"}]},
                             "b": {"images": [{"filename": "s.png", "subfolder": "openfill", "type": "output"}]}}}
        self.assertEqual(client.output_images(entry), [b"saved"])
        client.view.assert_called_once_with("s.png", "openfill", "output")

    def test_a_node_that_saved_its_result_gives_only_that(self):
        client = self.client({})
        client.view = Mock(side_effect=lambda name, subfolder, kind: name.encode())
        entry = {"outputs": {"save": {"images": [{"filename": "out.png", "subfolder": "sb", "type": "output"},
                                                 {"filename": "tmp.png", "subfolder": "", "type": "temp"},
                                                 {"filename": "x.png", "type": "input"}]}}}
        self.assertEqual(client.output_images(entry, "save"), [b"out.png"])


# workflow: every graph ends in a preview --------------------------------------------------------------------------

SPECIAL = {  # what a builder insists on, as its own tests use it
    MOSS_ANYPAINT_TEMPLATE: dict(arch="moss_image", unet="moss_image_base_int8_convrot.safetensors",
                                 clip1="qwen3.5_9b_int8_convrot.safetensors", vae="flux2-vae_small.safetensors",
                                 lora="moss_anypaint_rank32.safetensors", lora2="lora_dmd2.safetensors"),
    "fibo2_edit": dict(arch="fibo2", unet="FIBO-2.0/fibo2_edit_turbo_nvfp4.safetensors",
                       clip1="FIBO-2.0/qwen_3_vl_4b_bf16.safetensors", vae="FIBO-2.0/flux2-vae.safetensors"),
    FLUX3_KLEIN_EDIT_TEMPLATE: dict(arch="flux3_klein", unet="FLUX-3-Image-Klein/flux3-image-klein-nvfp4.safetensors",
                                    clip1="FLUX-3-Image-Klein/qwen3vl_4b_bf16.safetensors",
                                    vae="FLUX-3-Image-Klein/flux2-vae.safetensors"),
    IDEOGRAM46_TEMPLATE: dict(arch="ideogram46", unet="ideogram_4.6_int8_convrot.safetensors",
                              clip1="qwen3vl_8b_int8_convrot.safetensors", vae="flux2-vae.safetensors"),
}
ARCH = {"sd15_inpaint": "sd15", "sdxl_fooocus": "sdxl", "flux_fill": "flux", "qwen_edit": "qwen_image",
        "inpaint_model": "inpaint_model", "sdxl_eraser": "sdxl", "flux_eraser": "flux", "sdxl_edit": "sdxl",
        "sdxl_inpaint_edit": "sdxl"}


def edit_graph(template, work):
    fields = dict(checkpoint="c.safetensors", arch=ARCH.get(template, template.split("_")[0]), unet="u.safetensors",
                  clip1="c1.safetensors", clip2="c2.safetensors", vae="v.safetensors", inpaint_model="big-lama.pt",
                  fooocus_head="h.pth", fooocus_patch="p.patch")
    fields.update(SPECIAL.get(template, {}))
    image = png.encode(64, 64, b"\x80" * 64 * 64 * 3, 3)
    mask = png.encode(64, 64, b"\xff" * 64 * 64, 1)
    prompt = workflow.IDEOGRAM46_REMOVAL_PROMPT if template == IDEOGRAM46_TEMPLATE else "a red cup"
    request = InpaintRequest(image, mask, 64, 64, work, work, prompt, "", ModelSpec(template=template, **fields),
                             Sampling(steps=4, batch=2))
    caps = workflow.Capabilities(inpaint_nodes=True, native_lama=True)
    return workflow.build_fill(request, "openfill/a.png [temp]", "openfill/m.png [temp]", 1, caps,
                               filename_prefix="openfill/t")


class PreviewOutputTests(unittest.TestCase):
    def assert_preview(self, graph):
        self.assertEqual(graph[workflow.OUTPUT_NODE]["class_type"], "PreviewImage")
        self.assertEqual(set(graph[workflow.OUTPUT_NODE]["inputs"]), {"images"})  # nothing more in its cache key
        self.assertNotIn("SaveImage", {node["class_type"] for node in graph.values()})

    def test_every_edit_and_removal_graph_ends_in_a_preview(self):
        for template in workflow.BUILDERS:
            for work in (64, 48):  # at the crop's own size and scaled
                with self.subTest(template=template, work=work):
                    self.assert_preview(edit_graph(template, work))

    def test_every_generate_graph_ends_in_a_preview(self):
        for name, model in txt2img.SERVER_MODELS.items():
            with self.subTest(model=name):
                self.assert_preview(txt2img.graph(model, batch=2))
        sd15 = ModelSpec(checkpoint="sd15.safetensors")
        self.assert_preview(txt2img.graph(sd15))

    def test_only_the_two_helpers_make_the_output_node(self):
        tree = ast.parse(Path(workflow.__file__).read_text(encoding="utf-8"))
        for function in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
            for node in (n for n in ast.walk(function) if isinstance(n, ast.Call)):
                first = node.args[0] if node.args else None
                if isinstance(node.func, ast.Attribute) and node.func.attr == "add" and \
                        isinstance(first, ast.Name) and first.id == "OUTPUT_NODE":
                    self.assertEqual(function.name, "_output")
            for text in (n for n in ast.walk(function) if isinstance(n, ast.Constant) and n.value == "SaveImage"):
                self.assertEqual(function.name, "saved_results", text.lineno)

    def test_a_saved_result_keeps_the_wiring(self):
        graph = edit_graph("sd15_inpaint", 48)
        saved = workflow.saved_results(graph, "openfill/fill-abc")
        self.assertEqual(saved[workflow.OUTPUT_NODE], {"class_type": "SaveImage", "inputs": {
            "images": graph[workflow.OUTPUT_NODE]["inputs"]["images"], "filename_prefix": "openfill/fill-abc"}})
        self.assertEqual(graph[workflow.OUTPUT_NODE]["class_type"], "PreviewImage")  # the original is unchanged

    def test_the_small_picture_beside_it_goes_with_it(self):
        """A preview stayed in ComfyUI's own folder, with the words of the job in it."""
        parts = {"class_type": "PreviewImage", "inputs": {"images": ["7", 0]}}
        saved = workflow.saved_results({**edit_graph("sd15_inpaint", 48), workflow.SEE_THROUGH_NODE: parts}, "roodini/fill-abc")
        self.assertEqual(saved[workflow.SEE_THROUGH_NODE], {"class_type": "SaveImage", "inputs": {"images": ["7", 0], "filename_prefix": "roodini/fill-abc-parts"}})
        self.assertNotIn("PreviewImage", {node["class_type"] for node in saved.values()})


# the backend ---------------------------------------------------------------------------------------------------------

GRAPH = {"1": {"class_type": "LoadImage", "inputs": {"image": "a.png"}},
         "save": {"class_type": "PreviewImage", "inputs": {"images": ["1", 0]}}}


def not_found():
    return ComfyApiError("GET /view?filename=x -> HTTP 404: Not Found", 404)


class BackendTests(unittest.TestCase):
    def backend(self, *downloads):
        client = Mock()
        client.base_url = URL
        client.queue_prompt.side_effect = [f"prompt-{n}" for n in range(1, 5)]
        client.wait_for.return_value = {"outputs": {}}
        client.output_images.side_effect = list(downloads)
        client.is_alive.return_value = True
        return ComfyBackend(client=client, request_timeout=30), client

    def test_a_cached_result_whose_file_is_gone_runs_once_more(self):
        backend, client = self.backend(not_found(), [b"png"])
        said = []
        self.assertEqual(backend._run(GRAPH, 4, 1, 1_000_000, lambda fraction, text: said.append(text)), [b"png"])
        client.clear_cache.assert_called_once_with()
        self.assertEqual(client.queue_prompt.call_count, 2)
        self.assertIn("Clearing the engine's picture cache...", said)

    def test_not_found_twice_fails_as_before(self):
        backend, client = self.backend(not_found(), not_found())
        with self.assertRaisesRegex(BackendUnavailable, "could not download the result"):
            backend._run(GRAPH, 4, 1, 1_000_000, None)
        self.assertEqual(client.queue_prompt.call_count, 2)
        client.clear_cache.assert_called_once_with()

    def test_other_download_errors_are_unchanged(self):
        backend, client = self.backend(ComfyApiError("GET /view -> HTTP 500: broken", 500))
        with self.assertRaisesRegex(BackendUnavailable, "could not download the result"):
            backend._run(GRAPH, 4, 1, 1_000_000, None)
        client.clear_cache.assert_not_called()
        self.assertEqual(client.queue_prompt.call_count, 1)
        backend, client = self.backend(not_found())
        client.clear_cache.side_effect = ComfyApiError("refused")
        with self.assertRaisesRegex(BackendUnavailable, "could not download the result"):
            backend._run(GRAPH, 4, 1, 1_000_000, None)
        self.assertEqual(client.queue_prompt.call_count, 1)

    def test_a_job_on_this_computer_saves_its_results_where_its_clean_up_finds_them(self):
        backend, client = self.backend()
        self.assertEqual(backend._keep_here(GRAPH, "openfill/fill-1"), GRAPH)  # the GIMP plug-in: no job here
        for url, saves in ((URL, True), ("http://studio:8188", False)):
            _job, token = engine_files.begin(here=ep.on_this_computer)
            try:
                client.base_url = url
                graph = backend._keep_here(GRAPH, "openfill/fill-1")
            finally:
                engine_files.end(token)
            with self.subTest(url=url):
                self.assertEqual(graph["save"]["class_type"], "SaveImage" if saves else "PreviewImage")
                if saves:
                    self.assertEqual(graph["save"]["inputs"]["filename_prefix"], "openfill/fill-1")

    def test_generate_on_this_computer_saves_under_roodini(self):
        backend, _client = self.backend()
        backend._run = Mock(return_value=[b"png"])
        _job, token = engine_files.begin(here=lambda url: True)
        try:
            backend.txt2img(txt2img.Txt2ImgRequest(512, 512, "A fox", "", txt2img.KLEIN, Sampling(steps=4)))
        finally:
            engine_files.end(token)
        saved = backend._run.call_args.args[0]["save"]
        self.assertEqual(saved["class_type"], "SaveImage")
        self.assertTrue(saved["inputs"]["filename_prefix"].startswith("roodini/txt2img-"))


# engine_pictures: which engine is on this computer, and the words ---------------------------------------------------

STUDIO_TUNNEL = Source("studio", "Studio", "http://127.0.0.1:18188", "studio", 8188)


class WordTests(unittest.TestCase):
    def test_a_built_in_ssh_forward_is_another_computer(self):
        self.assertFalse(ep.on_this_computer("http://127.0.0.1:18188", [STUDIO_TUNNEL]))
        self.assertFalse(ep.on_this_computer("http://localhost:18188/", [STUDIO_TUNNEL]))
        self.assertTrue(ep.on_this_computer("http://127.0.0.1:18188", [Source("studio", "Studio", "http://127.0.0.1:18188")]))
        self.assertTrue(ep.on_this_computer("http://[::1]:8188", []))
        self.assertTrue(ep.on_this_computer("http://127.0.0.2:8188", []))
        for url in ("http://studio:8188", "http://10.0.0.5:8188", "https://example.invalid", "not a url", None):
            self.assertFalse(ep.on_this_computer(url, []), url)

    def test_sizes_and_counts_read_as_the_file_manager_shows_them(self):
        self.assertEqual(ep.size_text(21 * 1024 ** 3), "21 GB")
        self.assertEqual(ep.size_text(int(3.4 * 1024 ** 3)), "3.4 GB")
        self.assertEqual(ep.size_text(820 * 1024 ** 2), "820 MB")
        self.assertEqual(ep.size_text(1023 * 1024 ** 2 + 1000 * 1024), "1 GB")
        self.assertEqual((ep.size_text(1), ep.size_text(70)), ("1 byte", "70 bytes"))
        self.assertEqual((ep.count_text(8670), ep.count_text(1)), ("8,670 working copies", "1 working copy"))
        self.assertEqual(ep.names_text(["Studio"]), "Studio")
        self.assertEqual(ep.names_text(["Studio", "Lab"]), "Studio and Lab")
        self.assertEqual(ep.names_text(["Studio", "Lab", "Den"]), "Studio, Lab and Den")

    def test_this_computers_name(self):
        here = Source("desk", "Desk", "http://127.0.0.1:8000")
        with patch("roodini.sources.this_computer", return_value="desk"):
            self.assertEqual(ep.here_label([here]), "Desk")
        with patch("roodini.sources.this_computer", return_value=""), \
                patch.dict(os.environ, {"COMPUTERNAME": "STUDIO-PC"}):
            self.assertEqual(ep.here_label([here]), "this computer")  # nobody gave it that name


def fake_service(url, *, remote_fibo=True, comfy_dir="", sources=None, server_url=None, enabled=False):
    settings = SimpleNamespace(remote_fibo=remote_fibo, url=url, comfy_dir=comfy_dir, extra_server_args="",
                               debug=False)
    app = SimpleNamespace(settings=settings, source_label=lambda: "Studio",
                          server=SimpleNamespace(url=lambda: server_url or url))
    routes = SimpleNamespace(enabled=enabled, sources=sources or {}, helper_config=Path("missing-helper.json"),
                             routes={}, app_for=lambda mode: app)
    svc = Service.__new__(Service)
    svc.app, svc.routes = app, routes
    svc._operation_lock, svc._thread, svc._switching, svc._deleting = threading.Lock(), None, False, False
    return svc


class ReportTests(TempCase):
    def setUp(self):
        super().setUp()
        here = patch.object(ep, "here_label", return_value="Desk")
        here.start()
        self.addCleanup(here.stop)
        self.base = self.comfy()
        put(self.base / "input/openfill/a.png", b"a" * 1000)
        put(self.base / "output/openfill/b.png", b"b" * 2000)
        put(self.base / "temp/openfill/c.png", b"c" * 100)
        self.engine = FakeEngine(self.base)

    def test_a_comfyui_on_this_computer_is_proven_and_measured(self):
        report = ep.report(fake_service(URL), client_for=lambda url: self.engine)
        self.assertEqual(report["lines"], [["Roodini keeps 3 KB of its own working copies on Desk. Your photos are not among them.", "text"]])
        self.assertEqual((report["files"], report["bytes"], report["deletable"]), (3, 3100, True))
        self.assertEqual(report["confirm"], "Delete 3 working copies (3 KB) on Desk? They cannot be brought back. Your photos stay.")
        json.dumps(report)  # what the browser page gets
        self.assertEqual(list((self.base / "temp/openfill").iterdir()), [self.base / "temp/openfill/c.png"])

    def test_another_computer_is_named_and_never_asked(self):
        client_for = Mock(side_effect=AssertionError("no engine may be asked"))
        report = ep.report(fake_service("http://studio:8188"), client_for=client_for)
        self.assertEqual(report["lines"], [
            ["Pictures sent to Studio stay there until ComfyUI restarts there.", "dim"],
            ["Earlier versions left them in input/openfill and output/openfill. Delete those on Studio itself.",
             "dim"]])
        self.assertFalse(report["deletable"])
        client_for.assert_not_called()

    def test_a_loopback_address_whose_probe_never_arrives_is_another_computer(self):
        tunnel = FakeEngine(self.base, elsewhere=self.tmp / "other")
        report = ep.report(fake_service(URL), client_for=lambda url: tunnel)
        self.assertEqual(report["lines"][0][0], "Pictures sent to Studio stay there until ComfyUI restarts there.")
        self.assertEqual(report["files"], 0)

    def test_roodinis_own_comfyui_that_is_not_running_is_measured_from_its_launch_settings(self):
        report = ep.report(fake_service("http://127.0.0.1:18301", remote_fibo=False, comfy_dir=str(self.base)),
                           client_for=lambda url: FakeEngine(self.base, alive=False))
        self.assertEqual(report["lines"], [["Roodini keeps 3 KB of its own working copies on Desk. Your photos are not among them.", "text"]])

    def test_roodinis_own_comfyui_at_another_address_is_never_asked(self):
        client_for = Mock(side_effect=AssertionError("no engine may be asked"))
        svc = fake_service("http://10.0.0.5:8188", remote_fibo=False, comfy_dir=str(self.base), enabled=True)
        svc.routes.app_for = Mock(side_effect=ValueError("an assignment that no longer reads"))
        report = ep.report(svc, client_for=client_for)
        self.assertEqual(report["lines"], [["Roodini keeps 3 KB of its own working copies on Desk. Your photos are not among them.", "text"]])
        client_for.assert_not_called()

    def test_another_comfyui_here_that_is_not_answering_is_waited_for(self):
        report = ep.report(fake_service(URL), client_for=lambda url: FakeEngine(self.base, alive=False))
        self.assertEqual(report["lines"], [["Start ComfyUI on Desk to see what Roodini keeps there.", "warn"]])
        self.assertFalse(report["deletable"])

    def test_two_engines_with_the_same_folders_are_counted_once(self):
        other = "http://127.0.0.1:18302"
        svc = fake_service(URL, sources={"desk": Source("desk", "Desk", other)})
        report = ep.report(svc, client_for=lambda url: self.engine)
        self.assertEqual((report["files"], report["bytes"]), (3, 3100))

    def test_several_other_computers_in_one_line(self):
        lab = Source("server-1", "Lab", "http://10.0.0.7:8188")
        svc = fake_service("http://studio:8188", enabled=True)
        routed = SimpleNamespace(settings=SimpleNamespace(url=lab.url), source=lab)
        svc.routes.app_for = lambda mode: routed if mode == "select" else svc.app
        lines = ep.report(svc, client_for=Mock(side_effect=AssertionError))["lines"]
        self.assertEqual(lines[0][0], "Pictures sent to Studio and Lab stay there until ComfyUI restarts there.")
        self.assertTrue(lines[1][0].endswith("Delete those on each of those computers."))

    def test_a_failure_says_so_without_details(self):
        svc = fake_service(URL)
        svc.app.server = None
        svc.app.settings = None
        report = ep.report(svc, client_for=lambda url: self.engine)
        self.assertEqual(report["lines"], [["Could not check what Roodini keeps on Desk.", "warn"]])


class DeleteTests(TempCase):
    def setUp(self):
        super().setUp()
        here = patch.object(ep, "here_label", return_value="Desk")
        here.start()
        self.addCleanup(here.stop)
        self.base = self.comfy()
        self.engine = FakeEngine(self.base)

    def test_old_pictures_go_and_those_in_use_stay(self):
        put(self.base / "input/openfill/a.png", b"a" * 1024)
        put(self.base / "output/openfill/b.png", b"b" * 1024)
        put(self.base / "temp/openfill/young.png", b"y", age=10)
        put(self.base / "input/openfill/queued.png", b"q")
        self.engine.waiting = {"queue_running": [], "queue_pending": [[0, "p", {"1": {"inputs": {
            "image": "openfill/queued.png"}}}]]}
        result = ep.delete(fake_service(URL), client_for=lambda url: self.engine)
        self.assertEqual(result, {"deleted": 2, "bytes": 2048, "left": 2, "tone": "warn",
                                  "line": "Deleted 2 working copies (2 KB). 2 are in use and stayed."})
        self.assertTrue((self.base / "input/openfill/queued.png").exists())
        result = ep.delete(fake_service(URL), client_for=lambda url: self.engine)
        self.assertEqual(result["line"], "2 working copies are in use and stayed.")

    def test_nothing_left_and_an_unreadable_queue(self):
        result = ep.delete(fake_service(URL), client_for=lambda url: self.engine)
        self.assertEqual((result["line"], result["tone"]), (ep.KEEPS_NONE.format(computer="Desk"), "ok"))
        put(self.base / "input/openfill/a.png", b"a")
        self.engine.queue = Mock(side_effect=ComfyApiError("refused"))
        result = ep.delete(fake_service(URL), client_for=lambda url: self.engine)
        self.assertEqual((result["deleted"], result["left"]), (0, 1))
        self.assertTrue((self.base / "input/openfill/a.png").exists())

    def test_the_service_refuses_during_a_job_and_starts_none_meanwhile(self):
        svc = fake_service(URL)
        svc._thread = Mock(is_alive=Mock(return_value=True))
        with self.assertRaisesRegex(RuntimeError, PICTURES_BUSY):
            svc.delete_old_pictures()
        svc._thread = None
        with svc._operation_lock, self.assertRaisesRegex(RuntimeError, "reading the canvas or checking a computer"):
            svc.delete_old_pictures()
        seen = []

        def deleting(service):
            seen.append(service.busy())
            with self.assertRaisesRegex(RuntimeError, PICTURES_DELETING):
                service.start("select", {})
            return {"line": "Deleted 1 working copy (1 byte).", "tone": "ok"}

        with patch.object(ep, "delete", side_effect=deleting):
            self.assertEqual(svc.delete_old_pictures()["line"], "Deleted 1 working copy (1 byte).")
        self.assertEqual(seen, [True])
        self.assertFalse(svc.busy())

    def test_pictures_soon_answers_in_its_own_thread(self):
        svc = fake_service(URL)
        answers, done = [], threading.Event()
        svc.old_pictures = Mock(side_effect=lambda: {"lines": [], "thread": threading.current_thread().name})
        svc.pictures_soon(lambda answer: (answers.append(answer), done.set()))
        self.assertTrue(done.wait(5))
        self.assertEqual(answers[0]["thread"], "roodini-pictures")
        done.clear()
        svc._thread = Mock(is_alive=Mock(return_value=True))
        svc.pictures_soon(lambda answer: (answers.append(answer), done.set()), delete=True)
        self.assertTrue(done.wait(5))
        self.assertIsInstance(answers[1], RuntimeError)


# the service's job ---------------------------------------------------------------------------------------------------


class JobCleanUpTests(TempCase):
    def setUp(self):
        super().setUp()
        gc.collect()  # here, on the main thread: a window of an earlier test that the job's thread collects holds it up
        self.base = self.comfy()
        self.engine = FakeEngine(self.base)
        client = patch.object(engine_files, "_client", return_value=self.engine)
        client.start()
        self.addCleanup(client.stop)
        self.upload = self.base / "temp/openfill/sb-9-image.png"

    def service(self, outcome=None, note=True):
        svc = Service.__new__(Service)
        svc.app = SimpleNamespace(settings=SimpleNamespace(debug=False), log=Mock())
        svc.state, svc._warm, svc._thread, svc._switching = JobState(), None, None, False

        def run(app, p, progress, cancel, begin_commit):
            if note:
                put(self.upload, b"upload")
                engine_files.note(URL, "temp", "openfill", self.upload.name, b"upload")
            if outcome is not None:
                raise outcome
            return "Selected the cup."

        svc.selection = SimpleNamespace(run=run)
        return svc

    def run_job(self, svc):
        seen, real = [], engine_files.clean_up

        def watch(job, *args, **kwargs):
            seen.append(svc.busy())
            return real(job, *args, **kwargs)

        with patch.object(engine_files, "clean_up", side_effect=watch):
            svc._thread = threading.Thread(target=svc._job, args=("select", {}), daemon=True)
            svc._thread.start()
            svc._thread.join(10)
        return seen

    def test_the_job_cleans_up_in_its_own_thread_after_success_error_and_cancel(self):
        outcomes = ((None, "done"), (ValueError("Nothing like that in the picture."), "error"),
                    (GenerationCancelled("Selection cancelled."), "cancelled"))
        for outcome, state in outcomes:
            with self.subTest(state=state):
                svc = self.service(outcome)
                self.assertEqual(self.run_job(svc), [True])  # before busy() turned false
                self.assertFalse(self.upload.exists())
                self.assertFalse(svc.busy())
                self.assertEqual(svc.state.state, state)

    def test_debug_keeps_the_files_for_inspection(self):
        svc = self.service()
        svc.app.settings.debug = True
        self.assertEqual(self.run_job(svc), [])
        self.assertTrue(self.upload.exists())

    def test_a_job_that_left_nothing_asks_no_engine(self):
        self.assertEqual(self.run_job(self.service(note=False)), [])
        self.assertEqual(self.engine.calls, [])

    def test_a_failing_clean_up_is_logged_without_names_and_the_job_still_ends(self):
        svc = self.service()
        with patch.object(engine_files, "clean_up", side_effect=OSError(f"denied: {self.upload}")):
            svc._thread = threading.Thread(target=svc._job, args=("select", {}), daemon=True)
            svc._thread.start()
            svc._thread.join(10)
        self.assertEqual(svc.state.state, "done")
        self.assertFalse(svc.busy())
        self.assertIn(call("could not delete the job's files in ComfyUI's folders: %s", "OSError"),
                      svc.app.log.warning.call_args_list)
        self.assertNotIn(self.upload.name, repr(svc.app.log.mock_calls))


# the Computer card ---------------------------------------------------------------------------------------------------

try:
    import tkinter as tk
except ImportError:  # pragma: no cover - the cards need Tk
    tk = None


def widgets(parent):
    for child in parent.winfo_children():
        yield child
        yield from widgets(child)


REPORT = {"lines": [["Roodini keeps 21 GB of its own working copies on Desk. Your photos are not among them.", "text"]], "deletable": True, "files": 8670,
          "confirm": "Delete 8,670 working copies (21 GB) on Desk? They cannot be brought back. Your photos stay."}


@unittest.skipIf(tk is None, "Tk not installed")
class ComputerCardTests(unittest.TestCase):
    def setUp(self):
        from roodini_photocraft import canvas_engine as ce
        from roodini_photocraft import ui

        self.ce, self.ui = ce, ui
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.root.withdraw()
        self.addCleanup(self.dispose)
        self.errors = []
        self.root.report_callback_exception = lambda kind, value, tb: self.errors.append(value)
        here = patch.object(ep, "here_label", return_value="Desk")
        here.start()
        self.addCleanup(here.stop)
        self.bar = bar = Mock()
        bar.fonts = ui.fonts(self.root)
        bar.call_soon.side_effect = lambda fn, *args: fn(*args)
        service = self.service = bar.service
        service.busy.return_value = False
        service.app.settings.remote_fibo = True
        service.app_for.return_value = service.app
        self.asked = []
        service.pictures_soon.side_effect = lambda done, delete=False: self.asked.append((done, delete))
        self.data = {"enabled": False, "routes": dict.fromkeys(ce.MODES, "shared"), "shared": "Studio",
                     "choices": [{"id": "shared", "name": "Shared · Studio", "modes": ce.MODES}]}
        service.routes.describe.return_value = self.data
        service.routes.sources = {}
        ws = SimpleNamespace(mode="fill", width=1920, height=1080, notice=Mock(), panel=Mock(), classic=Mock())
        self.card = SimpleNamespace(bar=bar, body=tk.Frame(self.root, bg=ce.cw.BG), ws=ws, close=Mock(), window=Mock())
        self.card.body.pack()

    def dispose(self):
        self.root.update_idletasks()
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)
        self.ui._cache.clear()
        self.ui.FONTS = None
        self.root.destroy()
        self.assertEqual(self.errors, [])

    def texts(self, kind):
        return [w.cget("text") for w in widgets(self.card.body) if isinstance(w, kind)]

    def button(self, text):
        return next(w for w in widgets(self.card.body) if isinstance(w, tk.Button) and w.cget("text") == text)

    def open(self, report=REPORT):
        refresh = self.ce.engine(self.card)
        self.assertEqual(self.asked[-1][1], False)
        self.assertIn("Checking what Roodini keeps on Desk…", self.texts(tk.Label))
        if report is not None:
            self.asked[-1][0](report)
        return refresh

    def test_the_card_shows_what_this_computer_keeps_and_asks_before_deleting(self):
        refresh = self.open()
        self.assertIn("Roodini keeps 21 GB of its own working copies on Desk. Your photos are not among them.", self.texts(tk.Label))
        self.root.update_idletasks()
        self.assertLessEqual(self.card.body.winfo_reqheight(), 590)
        self.button("Delete them").invoke()
        self.assertIn(REPORT["confirm"], self.texts(tk.Label))
        self.assertNotIn("Delete them", self.texts(tk.Button))
        self.button("Keep them").invoke()
        self.assertIn("Roodini keeps 21 GB of its own working copies on Desk. Your photos are not among them.", self.texts(tk.Label))
        self.button("Delete them").invoke()
        self.button("Delete for good").invoke()  # within half a second: a double click on Delete them
        self.assertEqual([delete for _done, delete in self.asked], [False])
        from roodini_photocraft import canvas_pictures

        with patch.object(canvas_pictures, "SETTLE", 0.0):
            self.button("Delete for good").invoke()
        self.assertEqual([delete for _done, delete in self.asked], [False, True])
        self.assertIn("Deleting the working copies…", self.texts(tk.Label))
        self.assertEqual(str(self.button("Delete for good").cget("state")), "disabled")
        self.asked[-1][0]({"line": "Deleted 8,670 working copies (21 GB).", "tone": "ok"})
        self.assertEqual([delete for _done, delete in self.asked], [False, True, False])  # measures again
        self.assertIn("Deleted 8,670 working copies (21 GB).", self.texts(tk.Label))
        self.asked[-1][0]({"lines": [["Roodini keeps no working copies on Desk.", "dim"]], "deletable": False})
        self.assertEqual(self.texts(tk.Label)[-2:], ["Deleted 8,670 working copies (21 GB).",
                                                     "Roodini keeps no working copies on Desk."])
        self.assertNotIn("Delete them", self.texts(tk.Button))
        refresh()
        refresh()
        self.assertEqual(len(self.asked), 3)  # a refresh reads only what came

    def test_esc_and_enter_mean_keep_them(self):
        self.open()
        escape = self.card.window.bind.call_args.args[1]
        with patch.object(tk.Button, "bind", autospec=True) as bind:
            self.button("Delete them").invoke()
        self.assertEqual(escape(None), "break")
        self.card.close.assert_not_called()
        self.assertIn("Delete them", self.texts(tk.Button))
        self.button("Delete them").invoke()
        enter = next(c.args[2] for c in bind.call_args_list if c.args[1] == "<Return>")
        self.assertEqual(enter(None), "break")
        self.assertIn("Delete them", self.texts(tk.Button))
        self.assertEqual(escape(None), "break")
        self.card.close.assert_called_once()

    def test_a_job_switches_delete_them_off_with_its_reason(self):
        refresh = self.open()
        self.service.busy.return_value = True
        refresh()
        button = self.button("Delete them")
        self.assertEqual(str(button.cget("state")), "disabled")
        self.assertEqual(button.why, PICTURES_BUSY)
        button.invoke()
        self.assertNotIn("Keep them", self.texts(tk.Button))
        self.service.busy.return_value = False
        refresh()
        self.assertEqual(str(button.cget("state")), "normal")

    def test_other_computers_failures_and_changed_assignments(self):
        refresh = self.open({"lines": [["Pictures sent to Studio stay there until ComfyUI restarts there.", "dim"],
                                       ["Earlier versions left them in input/openfill and output/openfill. "
                                        "Delete those on Studio itself.", "dim"]], "deletable": False})
        self.assertIn("Pictures sent to Studio stay there until ComfyUI restarts there.", self.texts(tk.Label))
        self.assertNotIn("Delete them", self.texts(tk.Button))
        self.service.routes.describe.return_value = {**self.data, "shared": "Lab"}
        refresh()
        self.assertEqual(len(self.asked), 2)  # another computer: look again
        self.asked[0][0](REPORT)  # an answer to the older question is dropped
        self.assertIn("Checking what Roodini keeps on Desk…", self.texts(tk.Label))
        self.asked[-1][0](RuntimeError("boom"))
        self.assertIn("Could not check what Roodini keeps on Desk.", self.texts(tk.Label))

    def test_a_refused_delete_says_why(self):
        self.open()
        self.button("Delete them").invoke()
        from roodini_photocraft import canvas_pictures

        with patch.object(canvas_pictures, "SETTLE", 0.0):
            self.button("Delete for good").invoke()
        self.asked[-1][0](RuntimeError(PICTURES_BUSY))
        self.assertIn(PICTURES_BUSY, self.texts(tk.Label))


# the Prompt history card ---------------------------------------------------------------------------------------------


class Draft:
    def __init__(self):
        self.text = ""

    def get(self):
        return self.text

    def set(self, value):
        self.text = value


@unittest.skipIf(tk is None, "Tk not installed")
class PromptHistoryTests(TempCase):
    def setUp(self):
        super().setUp()
        from roodini_photocraft import canvas_tools, ui
        from roodini_photocraft.bar import Bar

        self.canvas_tools, self.ui = canvas_tools, ui
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.root.withdraw()
        self.addCleanup(self.dispose)
        bar = self.bar = Bar.__new__(Bar)
        bar.settings_file = self.tmp / "bar.json"
        bar.prefs = {"prompts": ["a red kite", "three boats", "an old mill"], "variations": 2}
        bar._recall_at = -1
        bar.prompt = Draft()
        bar.fonts = ui.fonts(self.root)
        ws = SimpleNamespace(mode="fill", width=1200, notice=Mock(), drafts={"fill": tk.StringVar(self.root)})
        self.card = SimpleNamespace(bar=bar, ws=ws, body=tk.Frame(self.root), close=Mock(), pinned=False)
        self.card.body.pack()

    def dispose(self):
        self.ui._cache.clear()
        self.ui.FONTS = None
        self.root.destroy()

    def buttons(self):
        return [w for w in widgets(self.card.body) if isinstance(w, tk.Button) and w.winfo_manager()]

    def entries(self):
        return [b for b in self.buttons() if b.cget("text").strip() and b.cget("text") not in ("Clear history", "Undo")
                and b.cget("image") == ""]

    def test_clear_history_forgets_the_prompts_and_undo_brings_them_back(self):
        refresh = self.canvas_tools.history(self.card)
        self.assertEqual(len(self.entries()), 3)
        clear = next(b for b in self.buttons() if b.cget("text") == "Clear history")
        self.assertEqual(clear.master, self.card.body.winfo_children()[0])  # in the header: no extra height
        clear.invoke()
        self.assertEqual(self.entries(), [])
        self.assertEqual(self.bar.prefs["prompts"], [])
        saved = json.loads(self.bar.settings_file.read_text(encoding="utf-8"))
        self.assertEqual((saved["prompts"], saved["variations"]), ([], 2))
        labels = [w.cget("text") for w in widgets(self.card.body) if isinstance(w, tk.Label)]
        self.assertIn("History cleared.", labels)
        self.assertNotIn("Clear history", [b.cget("text") for b in self.buttons()])
        self.assertEqual(self.bar._recall(1), "break")  # Up recalls nothing now
        self.assertEqual(self.bar.prompt.get(), "")
        self.bar._remember("a new lighthouse")  # a run while the card is open
        next(b for b in self.buttons() if b.cget("text") == "Undo").invoke()
        self.assertEqual(self.bar.prefs["prompts"], ["a new lighthouse", "a red kite", "three boats", "an old mill"])
        self.assertEqual(json.loads(self.bar.settings_file.read_text(encoding="utf-8"))["prompts"],
                         self.bar.prefs["prompts"])
        self.assertEqual(len(self.entries()), 4)
        self.assertIn("Clear history", [b.cget("text") for b in self.buttons()])
        refresh()
        self.entries()[1].invoke()
        self.assertEqual(self.card.ws.drafts["fill"].get(), "a red kite")

    def test_restore_keeps_at_most_thirty_without_repeats(self):
        self.bar.prefs["prompts"] = [f"p{n}" for n in range(30)]
        old = self.bar.clear_prompts()
        self.bar._remember("p3")
        self.bar.restore_prompts(old)
        self.assertEqual(self.bar.prefs["prompts"][:3], ["p3", "p0", "p1"])
        self.assertEqual(len(self.bar.prefs["prompts"]), 30)
        self.assertEqual(self.tips_text(), hint("history.clear"))

    def tips_text(self):
        self.canvas_tools.history(self.card)
        clear = next(b for b in self.buttons() if b.cget("text") == "Clear history")
        return self.ui.tip_of(clear)


# the browser page ----------------------------------------------------------------------------------------------------


class BrowserTests(unittest.TestCase):
    def test_the_page_gets_the_same_words_and_both_routes_need_the_key(self):
        from roodini_photocraft.web import Api, serve

        service = Mock()
        service.old_pictures.return_value = REPORT
        service.delete_old_pictures.side_effect = [{"line": "Deleted 1 working copy (1 byte).", "tone": "ok"},
                                                   RuntimeError(PICTURES_BUSY)]
        api = Api(service)
        server, url = serve(api, 0)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base, key = url.split("/?key=")

        def call(path, data=None, key=key):
            request = urllib.request.Request(base + path, data=None if data is None else json.dumps(data).encode(),
                                             headers={"X-OpenFill-Key": key})
            try:
                with urllib.request.urlopen(request, timeout=5) as response:
                    return response.status, json.load(response)
            except urllib.error.HTTPError as err:
                with err:
                    return err.code, err.read()

        self.assertEqual(call("/api/pictures"), (200, REPORT))
        self.assertEqual(call("/api/pictures", key="wrong")[0], 403)
        self.assertEqual(call("/api/pictures/delete", {}, key="wrong")[0], 403)
        service.delete_old_pictures.assert_not_called()
        self.assertEqual(call("/api/pictures/delete", {}), (200, {"line": "Deleted 1 working copy (1 byte).", "tone": "ok"}))
        code, body = call("/api/pictures/delete", {})
        self.assertEqual((code, json.loads(body)["error"]), (400, PICTURES_BUSY))
        page = tips.page()["pictures"]
        self.assertEqual(page["deleting"], "Deleting the working copies…")
        self.assertTrue(page["checking"].startswith("Checking what Roodini keeps on "))

    @unittest.skipUnless(shutil.which("node"), "JavaScript tests use Node.js")
    def test_the_pages_confirm_row(self):
        from roodini_photocraft import web

        page = (web.STATIC / "index.html").read_text("utf8")
        engine = page[page.index('data-panel="engine"'):page.index('data-panel="generation"')]
        self.assertIn('id="pictures-lines"', engine)
        start = page.index("const pictures={")
        script = page[start:page.index('setInterval(()=>{if(!$("pictures-delete")', start)]
        run = subprocess.run(["node", "-"], input=f"{PRELUDE}\n{script}\n{EXERCISE}", text=True, encoding="utf8",
                             capture_output=True, timeout=12, check=False)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("OK", run.stdout)


PRELUDE = r"""
const assert = require("node:assert/strict");
const nodes = {};
let focused = null, busy = false, reports = [], posts = [], refuse = null;
function element(id) {
  return {id, hidden: false, disabled: false, title: "", children: [], listeners: {},
          replaceChildren(...rows) { this.children = rows; }, focus() { focused = id; },
          addEventListener(kind, fn) { this.listeners[kind] = fn; }};
}
const $ = id => nodes[id] ??= element(id);
const document = {createElement: () => ({className: "", textContent: ""})};
const TIPS = {controls: {"engine.deletePictures": "Delete these copies for good."},
              pictures: {checking: "Checking what Roodini keeps on Desk…", deleting: "Deleting the working copies…",
                         busy: "Finish the current job first.",
                         checkFailed: "Could not check what Roodini keeps on Desk.",
                         deleteFailed: "Could not delete the working copies on Desk. Try again later."}};
const get = async path => {
  assert.equal(path, "/api/pictures");
  const report = reports.shift();
  if (!report) throw new Error("down");
  return report;
};
const post = async path => {
  posts.push(path);
  if (refuse) throw new Error(refuse);
  return {line: "Deleted 2 working copies (3 KB).", tone: "ok"};
};
const lines = () => $("pictures-lines").children.map(row => row.textContent);
"""

EXERCISE = r"""
(async () => {
  const keeps = {lines: [["Roodini keeps 3 KB of its own working copies on Desk. Your photos are not among them.", "text"]], deletable: true,
                 confirm: "Delete 2 working copies (3 KB) on Desk? They cannot be brought back. Your photos stay."};
  reports.push(keeps);
  const loading = loadPictures();
  assert.deepEqual(lines(), ["Checking what Roodini keeps on Desk…"]);
  await loading;
  assert.deepEqual(lines(), ["Roodini keeps 3 KB of its own working copies on Desk. Your photos are not among them."]);
  assert(!$("pictures-delete").hidden && $("pictures-keep").hidden && $("pictures-confirm").hidden);
  $("pictures-delete").onclick();
  assert.deepEqual(lines(), [keeps.confirm]);
  assert.equal(focused, "pictures-keep");
  assert($("pictures-delete").hidden && !$("pictures-keep").hidden && !$("pictures-confirm").hidden);
  await $("pictures-confirm").onclick();  // within half a second
  assert.deepEqual(posts, []);
  $("pictures").listeners.keydown({key: "Escape", preventDefault() {}, stopPropagation() {}});
  assert.deepEqual(lines(), ["Roodini keeps 3 KB of its own working copies on Desk. Your photos are not among them."]);
  $("pictures-delete").onclick();
  $("pictures").listeners.keydown({key: "Enter", preventDefault() {}, stopPropagation() {}});
  assert.equal(pictures.phase, "shown");
  $("pictures-delete").onclick();
  pictures.shownAt -= 1000;
  reports.push({lines: [["Roodini keeps no working copies on Desk.", "dim"]], deletable: false, confirm: ""});
  await $("pictures-confirm").onclick();
  assert.deepEqual(posts, ["/api/pictures/delete"]);
  assert.deepEqual(lines(), ["Deleted 2 working copies (3 KB).", "Roodini keeps no working copies on Desk."]);
  assert($("pictures-delete").hidden && $("pictures-keep").hidden);
  busy = true;
  reports.push(keeps);
  await loadPictures();
  assert($("pictures-delete").disabled);
  assert.equal($("pictures-delete").title, "Finish the current job first.");
  $("pictures-delete").onclick();
  assert.equal(pictures.phase, "shown");
  busy = false;
  await loadPictures();  // the engine page did not answer
  assert.deepEqual(lines(), ["Deleted 2 working copies (3 KB).", "Could not check what Roodini keeps on Desk."]);
  console.log("OK");
})().catch(error => { console.error(error); process.exitCode = 1; });
"""


if __name__ == "__main__":
    unittest.main()
