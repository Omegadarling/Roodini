# SPDX-License-Identifier: Apache-2.0
"""Manage models in PhotoCraft: whose file a model is, and what stopped a download. Both come from the program's real rows and
its real worker."""
import dataclasses
import hashlib
import io
import json
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "gimp-roodini")]
from roodini_photocraft import bar as bar_module  # noqa: E402
from roodini_photocraft import panels, ui, web  # noqa: E402

from roodini import catalog, hardware, local_models, supervisor  # noqa: E402
from roodini.app import App  # noqa: E402
from roodini.config import Settings  # noqa: E402

DATA = {"unet/main.safetensors": b"M" * 5000, "clip/clip_l.safetensors": b"C" * 3000}


def listed():
    """A model of the list, with a part that other programs have under the same name."""
    files = tuple(catalog.FileSpec(role, f"https://huggingface.co/a/b/resolve/main/{dest}", dest, len(DATA[dest]),
                                   hashlib.sha256(DATA[dest]).hexdigest())
                  for role, dest in (("unet", "unet/main.safetensors"), ("clip1", "clip/clip_l.safetensors")))
    return catalog.ModelEntry("m", "Example", "fast", ("fill",), "sd15", "sd15_inpaint", "https://huggingface.co/a/b", "x",
                              "https://x", False, "first-party", "u", 4, (), (), files)


class OnThisComputer(unittest.TestCase):
    """A ComfyUI of the person's own here, with real files, and no network."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="roodini-models-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.comfy = self.base / "ComfyUI"
        (self.comfy / "models").mkdir(parents=True)
        (self.comfy / "main.py").write_text("")
        self.models = catalog.default_models_root(str(self.comfy))
        self.settings = Settings(remote_fibo=False, comfy_dir=str(self.comfy))
        self.settings.save(self.base / "config.json")

    def app(self, entries):
        """The App of the lists: its own rows, without a profile, a key store or an engine."""
        app = App.__new__(App)
        app.settings, app.catalog, app.paths = self.settings, entries, SimpleNamespace(base=self.base)
        app.require_backend_install = lambda: None
        app._has_hf_key = lambda: False
        app.active_model_id = lambda: ""
        app.server_model_files = lambda: None
        app.server = SimpleNamespace(pending_tasks=lambda: [], url=lambda: "http://127.0.0.1:9")
        app.task_status = lambda: {"history": self.history}
        self.history = []
        return app

    def lists(self, app):
        """The rows as the bars and Settings get them, and as the browser page does."""
        look = bar_module.Refresher.__new__(bar_module.Refresher)
        look.hw = look._preflight = None
        look._hw_tried, look._hardware, look._vendor = True, "", ""
        look.service = SimpleNamespace(app=app, app_for=lambda _mode: app)
        card = hardware.Hardware("", None, None, None, "", "", None, "")
        with patch.object(hardware, "detect", return_value=card), \
                patch("roodini.config.comfy_layout", return_value={"python": "p"}):
            return look.look(app)["rows"], web.Api(SimpleNamespace(app=app)).models("fill")["rows"]

    def test_a_file_of_ones_own(self):
        mine = self.models / "checkpoints/my-finetune.safetensors"
        mine.parent.mkdir(parents=True, exist_ok=True)
        head = json.dumps({"model.diffusion_model.input_blocks.0.0.weight":
                           {"dtype": "F16", "shape": [320, 4, 3, 3], "data_offsets": [0, 0]},
                           "model.diffusion_model.label_emb.0.0.weight":
                           {"dtype": "F16", "shape": [1280, 2816], "data_offsets": [0, 0]}}).encode()
        mine.write_bytes(struct.pack("<Q", len(head)) + head)
        app = self.app(local_models.with_local([listed(), *catalog.load_catalog()], self.models, None))
        for rows in self.lists(app):
            own, = [r for r in rows if r["id"].startswith("local-")]
            other, = [r for r in rows if r["id"] == "m"]
            self.assertEqual((own["installed"], own["origin"], other["origin"]), (True, "local", "bundled"))

    def press(self, times=1, model="m"):
        """Download, by the real worker. What comes from the internet is there at once."""
        class Answer(io.BytesIO):
            status = 200

            def __init__(self, url):
                super().__init__(DATA[url.partition("/main/")[2]])
                self.url = url
                self.headers = {"Content-Length": str(len(self.getvalue())), "Content-Type": "application/octet-stream"}

            def getcode(self):
                return 200

        entry = dataclasses.replace(listed(), id=model)
        task = {"id": "1", "type": "download", "model_id": model, "models_root": str(self.models), "use_token": False,
                "files": [{"url": f.url, "dest": f.dest, "size": f.size, "sha256": f.sha256} for f in entry.files]}
        with patch.object(catalog, "load_catalog", lambda *_a, **_k: [entry]), \
                patch.object(supervisor.TaskWorker, "OPENER", staticmethod(lambda req, timeout=None: Answer(req.full_url))):
            worker = supervisor.TaskWorker(self.base, self.base / "config.json",
                                           supervisor.Logger(self.base / "worker.log", "test"))
            for _ in range(times):
                worker._task = task
                try:
                    worker._download(task)
                except Exception as err:  # noqa: BLE001 - as the worker's own loop does
                    worker._tell(task, err)
        return json.loads((self.base / "tasks-status.json").read_text("utf-8"))["history"]

    def test_a_download_that_leaves_a_file_alone_says_so_in_every_list(self):
        theirs = self.models / "clip/clip_l.safetensors"
        theirs.parent.mkdir(parents=True, exist_ok=True)
        theirs.write_bytes(b"of another program")
        app = self.app([listed()])
        for times in (1, 2):  # at every press again
            self.history = self.press(times)
            self.assertEqual(theirs.read_bytes(), b"of another program")
            for rows in self.lists(app):
                self.assertFalse(rows[0]["installed"])
                self.assertRegex(rows[0]["problem"], r"^Not downloaded: clip_l\.safetensors is already in .+ left alone\. "
                                                     r"Rename it or move it away, then press Download again\.$")
        theirs.unlink()
        self.history = self.press()
        for rows in self.lists(app):
            self.assertEqual((rows[0]["installed"], rows[0]["problem"]), (True, ""))

    def test_a_part_of_a_model_that_was_stopped(self):
        """Such a part is a task of its own, and no list shows it. The model that waits for it says why."""
        whole = catalog.FileSpec("checkpoint", "https://huggingface.co/a/c/resolve/main/whole.safetensors", "checkpoints/whole.safetensors", 4, "")
        (self.models / "checkpoints").mkdir(parents=True, exist_ok=True)
        (self.models / whole.dest).write_bytes(b"here")
        theirs = self.models / "clip/clip_l.safetensors"
        theirs.parent.mkdir(parents=True, exist_ok=True)
        theirs.write_bytes(b"of another program")
        app = self.app([dataclasses.replace(listed(), id="model", files=(whole,), requires_models=("part",)),
                        dataclasses.replace(listed(), id="part", template="", capabilities=())])
        for done in (False, True):
            self.history = self.press(model="part")
            for rows in self.lists(app):
                model, = [r for r in rows if r["id"] == "model"]
                self.assertEqual((model["installed"], model["missing_models"]), (True, [] if done else ["part"]))
                self.assertRegex(model["problem"], "^$" if done else r"^Not downloaded: clip_l\.safetensors is already in ")
            theirs.unlink(missing_ok=True)

    def test_a_model_that_nobody_asked_for_is_quiet(self):
        """The part failed for the one that waits for it. Red words at the others would tell of a download that never was."""
        lacks = {"id": "model", "installed": False, "missing_models": ["part"]}
        failed = [{"model_id": "part", "type": "download", "state": "error", "message": "no room", "finished": time.time()}]
        for more, told in (({}, ""), ({"installed": True}, "Not downloaded: no room"), ({"partial": ["checkpoints/half"]}, "Not downloaded: no room")):
            with self.subTest(more):
                self.assertEqual(catalog.last_problem({**lacks, **more}, failed), told)
        here = {**lacks, "installed": True}
        self.assertEqual(catalog.last_problem(here, [{**failed[0], "type": "remove", "state": "done"}, *failed]), "", "It was here since, and went")
        self.assertEqual(catalog.last_problem(here, [{**failed[0], "type": "install_nodes"}]), "", "Its add-ons are no matter of this model")

    def test_what_is_said_of_a_part_that_can_go(self):
        """Nobody must take Select's model for one that nothing needs, nor the patch while a model that needs it is on its way."""
        select, patch_, painter = (catalog.by_id(catalog.load_catalog(), i) for i in ("wevisone-vl-2b-int8", "fooocus-inpaint-patch", "realvisxl-v5"))
        for entry in (select, patch_):
            for f in entry.files:
                (self.models / f.dest).parent.mkdir(parents=True, exist_ok=True)
                with open(self.models / f.dest, "wb") as out:
                    out.truncate(f.size)
        app, half = self.app([select, patch_, painter]), self.models / (painter.files[0].dest + ".part")
        half.parent.mkdir(parents=True, exist_ok=True)
        for queued, begun, needed in ((False, False, False), (True, False, True), (True, True, True), (False, True, True)):
            app.server.pending_tasks = lambda queued=queued: [{"type": "download", "model_id": painter.id}] * queued
            half.write_bytes(b"half") if begun else half.unlink(missing_ok=True)
            for rows in self.lists(app):
                said = {r["id"]: (r["removable"], r["neededBy"]) for r in rows if not r["runnable"]}
                self.assertEqual(said, {select.id: (True, "Select · finds the object you click, box or describe"),
                                        patch_.id: (False, "Needed by the SDXL models") if needed else (True, "No model here needs it")})

    def test_a_removal_that_waits_is_no_download(self):
        """Both lie in one queue, and each list tells them apart."""
        app = self.app([listed()])
        for kind, word in (("remove", "Will be deleted"), ("download", "Waiting")):
            app.server.pending_tasks = lambda kind=kind: [{"type": kind, "model_id": "m"}]
            self.assertEqual([rows[0]["statusText"] for rows in self.lists(app)], [word] * 2)

    def test_what_went_wrong_in_another_comfyui_is_not_told(self):
        app = self.app([listed()])
        for folder, told in ((self.models, "Not downloaded: no room"), (self.base / "another" / "models", "")):
            self.history = [{"model_id": "m", "type": "download", "state": "error", "message": "no room", "finished": time.time(),
                             "models_root": str(folder)}]
            self.assertEqual([rows[0]["problem"] for rows in self.lists(app)], [told] * 2)


class LastProblem(unittest.TestCase):
    def test_what_a_row_says_about_its_last_task(self):
        row = {"id": "m", "installed": False, "missing_models": [], "missing_nodes": []}
        failed = {"model_id": "m", "type": "download", "state": "error", "message": "no room", "finished": time.time() - 60}
        said = lambda history, r=row, *more: catalog.last_problem(r, history, *more)  # noqa: E731
        self.assertEqual(said([failed]), "Not downloaded: no room")
        self.assertEqual(said([{**failed, "model_id": "other"}, failed]), "Not downloaded: no room")
        for history, why in (([], "nothing was tried"), ([{**failed, "model_id": "other"}], "another model"),
                             ([{**failed, "state": "cancelled"}, failed], "stopped by the person"),
                             ([{**failed, "state": "done"}, failed], "it came afterwards"),
                             ([{**failed, "finished": time.time() - 90000}], "of the day before"),
                             ([{**failed, "type": "new kind"}], "a task this version does not know")):
            with self.subTest(why):
                self.assertEqual(said(history), "")
        self.assertEqual(said([failed], row, {"model_id": "m"}), "", "It is on its way again")
        self.assertEqual(said([failed], row, None, ["m"]), "", "It waits for its turn")
        waits = {**row, "installed": True, "missing_models": ["part", "another"]}
        part = {**failed, "model_id": "another", "message": "no net"}
        self.assertEqual(said([part], waits), "Not downloaded: no net")
        self.assertEqual(said([{**part, "state": "done"}, part], waits), "")
        self.assertEqual(said([{**part, "type": "remove"}], waits), "", "What the list never offers")
        self.assertEqual(said([part], waits, {"model_id": "another"}), "", "It is on its way")
        self.assertEqual(said([part], waits, None, ["part"]), "", "The other one waits for its turn")
        self.assertEqual(said([part, failed], waits), "Not downloaded: no room", "Its own files first")
        here = {**row, "installed": True}
        self.assertEqual(said([failed], here), "", "It is there meanwhile")
        self.assertEqual(said([failed], {**here, "missing_models": ["part"]}), "Not downloaded: no room")
        self.assertEqual(said([{**failed, "type": "remove"}], here), "Not deleted: no room")
        self.assertEqual(said([{**failed, "type": "remove"}]), "")
        self.assertEqual(said([{**failed, "type": "install_nodes"}], {**here, "missing_nodes": ["n"]}), "Not installed: no room")
        self.assertEqual(said([{**failed, "type": "install_nodes"}], here), "")
        add_on = {**failed, "type": "install_nodes", "message": "no packages"}
        lacks_both = {**row, "missing_nodes": ["n"]}
        self.assertEqual(said([{**add_on, "state": "done"}, failed], lacks_both), "Not downloaded: no room", "One press asks for both")
        self.assertEqual(said([{**failed, "state": "done"}, add_on], {**here, "missing_nodes": ["n"]}), "Not installed: no packages")
        self.assertEqual(said([add_on, failed], lacks_both), "Not downloaded: no room", "The model itself first")
        self.assertEqual(said([add_on], lacks_both), "", "The model is gone, and nobody misses its add-ons")
        self.assertEqual(said([{**part, "type": "install_nodes"}, part], waits), "Not downloaded: no net", "What became of the part's add-ons says nothing")
        self.assertEqual(said([{**failed, "type": "remove", "state": "done"}, failed], lacks_both), "", "It was deleted since")
        long = said([{**failed, "message": "first line\n  second " + "word " * 200}])
        self.assertTrue(long.startswith("Not downloaded: first line second word") and long.endswith("…") and len(long) < 420)

    def test_settings_shows_it_and_takes_it_away(self):
        import tkinter as tk
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        root.withdraw()
        try:
            bar = Mock(root=root)
            bar.service.busy.return_value = False
            bar.service.app.settings = Settings(remote_fibo=False, comfy_dir="here")
            del bar.service.routes
            bar.service.app_for.return_value = bar.service.app
            view = panels.ModelsView(bar, root)
            view.pack()
            row = {"id": "m", "name": "Example", "installed": False, "runnable": True, "active": False, "partial": [],
                   "missing_models": [], "missing_nodes": [], "capabilities": ["fill"], "size": "1 GB", "statusText": "",
                   "problem": ""}

            def lines(widget):
                for child in widget.winfo_children():
                    if isinstance(child, ui.Para):
                        yield child.cget("text")
                    yield from lines(child)

            shown = []
            for problem in ("", "Not downloaded: no room", "Not downloaded: another reason", ""):
                view.update_view({"rows": [{**row, "problem": problem}], "hardware": "", "comfy_ok": True})
                root.update_idletasks()
                shown.append([text for text in lines(view) if text.startswith("Not downloaded")])
            self.assertEqual(shown, [[], ["Not downloaded: no room"], ["Not downloaded: another reason"], []])
        finally:
            for job in root.tk.splitlist(root.tk.call("after", "info")):
                root.after_cancel(job)
            ui._cache.clear()
            ui.FONTS = None
            root.destroy()


if __name__ == "__main__":
    unittest.main()
