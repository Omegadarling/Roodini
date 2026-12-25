# SPDX-License-Identifier: Apache-2.0
"""Manage models in PhotoCraft: whose file a model is, and what stopped a download. Both come from the program's real rows and
its real worker. In 0.54.0 the lists were ready to say both, and nobody told them."""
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
        app.settings, app.catalog = self.settings, entries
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
            self.assertTrue(own["installed"])
            self.assertEqual(catalog.after_removal(own), "This is your own file: Roodini cannot get it back.")
            self.assertEqual(catalog.after_removal(other), "You can download it again later.")

    def press(self, times=1):
        """Download, by the real worker. What comes from the internet is there at once."""
        class Answer(io.BytesIO):
            status = 200

            def __init__(self, url):
                super().__init__(DATA[url.partition("/main/")[2]])
                self.url = url
                self.headers = {"Content-Length": str(len(self.getvalue())), "Content-Type": "application/octet-stream"}

            def getcode(self):
                return 200

        entry = listed()
        task = {"id": "1", "type": "download", "model_id": "m", "models_root": str(self.models), "use_token": False,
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
                                                     r"Move or delete it yourself, then press Download again\.$")
        theirs.unlink()
        self.history = self.press()
        for rows in self.lists(app):
            self.assertEqual((rows[0]["installed"], rows[0]["problem"]), (True, ""))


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
        here = {**row, "installed": True}
        self.assertEqual(said([failed], here), "", "It is there meanwhile")
        self.assertEqual(said([failed], {**here, "missing_models": ["part"]}), "Not downloaded: no room")
        self.assertEqual(said([{**failed, "type": "remove"}], here), "Not deleted: no room")
        self.assertEqual(said([{**failed, "type": "remove"}]), "")
        self.assertEqual(said([{**failed, "type": "install_nodes"}], {**here, "missing_nodes": ["n"]}), "Not installed: no room")
        self.assertEqual(said([{**failed, "type": "install_nodes"}], here), "")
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
