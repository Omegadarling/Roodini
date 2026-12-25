# SPDX-License-Identifier: Apache-2.0
"""Manage models in the Settings window and on the browser page: the question before a model goes is the program's own
(App.uninstall_plan), and a request that is refused says why. The toolbars' card is in test_canvas_settings.py, what goes and what
stays in tests/test_uninstall_plan.py."""
import json
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "gimp-roodini")]
from roodini_photocraft import web  # noqa: E402
from roodini_photocraft.service import Service  # noqa: E402

from roodini import catalog  # noqa: E402
from roodini.backend import BackendError, ModelMissing  # noqa: E402


class ThePage(unittest.TestCase):
    def setUp(self):
        self.app = Mock()
        self.service = Mock(app=self.app)
        api = web.Api(self.service)
        api.key = "the-key"
        server, url = web.serve(api, 0)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = url.split("/?key=")[0]

    def ask(self, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.base + path, data=data, headers={"X-Roodini-Key": "the-key"})
        try:
            with urllib.request.urlopen(request, timeout=10) as reply:
                return reply.status, json.load(reply)
        except urllib.error.HTTPError as err:
            return err.code, json.load(err)

    def test_what_it_asks_before_a_model_goes(self):
        said = {"goes": {"unet/a": [1, 2.5], "vae/b": None}, "ask": "Uninstall RORem?", "says": "This deletes it."}
        self.app.uninstall_plan.return_value = SimpleNamespace(**said)
        self.assertEqual(self.ask("/api/models/uninstall?id=rorem-sdxl"), (200, said))
        self.app.uninstall_plan.assert_called_once_with("rorem-sdxl")
        self.service.uninstall.assert_not_called()
        self.service.uninstall.return_value = "1"
        for files, named in ((said["goes"], said["goes"]), (["unet/a"], None), (None, None)):
            self.assertEqual(self.ask("/api/models/remove", {"id": "rorem-sdxl", "files": files}), (200, {"task": "1"}))
            self.service.uninstall.assert_called_with("rorem-sdxl", named)

    def test_a_request_that_is_refused_says_why(self):
        """These sentences are about the model. A job's error is put into other words, which end with the way to this very list."""
        why = "There is not enough disk space for 'RealVisXL V5.0': it needs 6.5 GB, 2.8 GB are free."
        for path, asked in (("download", self.service.download), ("remove", self.service.uninstall), ("nodes", self.app.queue_node_install)):
            for error in (ModelMissing(why), BackendError(why)):
                with self.subTest(path, error=type(error).__name__):
                    asked.side_effect = error
                    self.assertEqual(self.ask(f"/api/models/{path}", {"id": "realvisxl-v5"}), (400, {"error": why}))
        self.service.download.side_effect = None
        self.service.download.return_value = ["1"]
        self.assertEqual(self.ask("/api/models/download", {"id": "realvisxl-v5"}), (200, {"tasks": ["1"]}))


    def test_a_folder_that_is_chosen_there_is_looked_into(self):
        """For the person's own model files, as the toolbars do."""
        with patch.object(web.Api, "settings", return_value={}):
            for said, times in (({"idle_timeout_minutes": 5}, 0), ({"comfy_dir": "C:/AI"}, 1)):
                self.assertEqual(self.ask("/api/settings", said), (200, {}))
                self.assertEqual(self.service.rescan_models.call_count, times)


class TheSettingsWindow(unittest.TestCase):
    def test_what_it_asks_before_a_model_goes(self):
        try:
            from roodini_photocraft import panels, ui
        except ImportError as exc:
            raise unittest.SkipTest("Tk is not here") from exc
        file = {"unet/a": [1, 2.5]}
        for goes, answer, asked, runs in ((file, True, True, True), (file, False, True, False), ({}, True, False, False)):
            view = Mock()
            view.bar.service.app.uninstall_plan.return_value = SimpleNamespace(goes=goes, ask="Uninstall RORem?", says="These words.")
            with self.subTest(goes=goes, answer=answer), patch.object(ui, "ask", return_value=answer) as ask:
                panels.ModelsView._uninstall(view, {"id": "rorem-sdxl", "name": "RORem"})
            self.assertEqual((ask.called, view._run.called), (asked, runs))
            if asked:
                self.assertEqual(ask.call_args.args[1], "Uninstall RORem?\n\nThese words.")
            else:
                self.assertEqual(view.say.call_args.args[0], "These words.")
            if runs:
                self.assertEqual(view._run.call_args.args[1:], ("rorem-sdxl", file))


class StopKeepsAModel(unittest.TestCase):
    """A removal that waits behind a long download has the same button as that download."""

    def test_what_stop_does(self):
        with tempfile.TemporaryDirectory() as tmp:
            service, tasks = Service.__new__(Service), Path(tmp)
            service.setup = Mock(wish=None)
            service.app = SimpleNamespace(catalog=[], server=SimpleNamespace(tasks_dir=tasks, pending_tasks=list, task_status=dict))
            for name, kind, model in (("1-remove", "remove", "mine"), ("2-remove", "remove", "another"), ("3-remove.running", "remove", "mine"),
                                      ("4-download", "download", "mine"), ("5-install", "install_nodes", "mine"), ("6-install", "install_nodes", "another")):
                (tasks / f"{name}.json").write_text(json.dumps({"type": kind, "model_id": model}), encoding="utf-8")
            self.assertEqual(service.stop_download("mine"), ["mine"])
            self.assertEqual(sorted(p.name for p in tasks.iterdir()), ["2-remove.json", "3-remove.running.json", "4-download.json", "5-install.json", "6-install.json"])
            service.setup.keep.assert_called_once_with("mine")
            service.stop_download("mine")
            self.assertEqual(sorted(p.name for p in tasks.iterdir()), ["2-remove.json", "3-remove.running.json", "6-install.json"])
            with patch.object(Path, "unlink", side_effect=FileNotFoundError):  # the worker has just taken it
                self.assertFalse(service._stop_removal("another"))
            service.setup.keep.assert_called_once()

    def test_the_word_for_it(self):
        row = {"id": "mine", "installed": True}
        self.assertEqual(catalog.row_status(row, None, ["mine"], ["mine"]), "Will be deleted")
        self.assertEqual(catalog.row_status(row, None, ["mine"], ["another"]), "Waiting")
        self.assertEqual(catalog.row_status(row, {"model_id": "mine", "type": "remove"}, ["mine"], ["mine"]), "Removing")


if __name__ == "__main__":
    unittest.main()
