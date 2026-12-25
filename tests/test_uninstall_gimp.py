# SPDX-License-Identifier: Apache-2.0
"""GIMP's Models tab: its question before a model goes is the program's own (App.uninstall_plan), what it has named is handed on, and its
menu offers whatever lies here of a model. A recorder stands in for GTK. What goes and what stays is in test_uninstall_plan.py."""

import hashlib
import importlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from roodini import uninstall_plan
from roodini.backend import BackendError
from tests.test_uninstall_plan import FLUX, QWEN, ROREM, Computer


class InGimp(Computer):

    def setUp(self):
        super().setUp()
        self.gtk = mock.MagicMock(Box=object, ListBoxRow=object)
        names = ("roodini.models_ui", "roodini.dialogs")
        with mock.patch.dict(sys.modules, {"gi": mock.MagicMock(), "gi.repository": mock.MagicMock(Gtk=self.gtk)}):
            for name in names:
                sys.modules.pop(name, None)
            self.ui = importlib.import_module(names[0])
        for name in names:  # another test gets the real ones
            vars(sys.modules["roodini"]).pop(name.partition(".")[2], None)

    def test_the_question(self):
        dialog, panel, goes = self.gtk.MessageDialog.return_value, mock.Mock(), {"unet/a": [1, 2.5]}
        ask = lambda: self.ui.ModelsPanel.remove_clicked(panel, ROREM)  # noqa: E731
        panel._row.return_value = {"name": "RORem"}
        plan = panel.app.uninstall_plan
        plan.return_value = uninstall_plan.Plan(goes, "Uninstall RORem?", "This deletes it.")
        for answer in (self.gtk.ResponseType.CANCEL, self.gtk.ResponseType.OK):
            panel.app.remove_model.assert_not_called()
            dialog.run.return_value = answer
            ask()
            self.assertEqual((self.gtk.MessageDialog.call_args.kwargs["text"], dialog.format_secondary_text.call_args.args),
                             ("Uninstall RORem?", ("This deletes it.",)))
        panel.app.remove_model.assert_called_once_with(ROREM, goes)
        self.gtk.MessageDialog.reset_mock()
        plan.return_value = uninstall_plan.Plan(says="Roodini does not delete RORem.")
        ask()
        panel._say.assert_called_with("Roodini does not delete RORem.")
        plan.side_effect = BackendError("Models are managed on Studio.")
        ask()
        self.assertIn("Models are managed on Studio.", panel._say.call_args.args[0])
        self.gtk.MessageDialog.assert_not_called()
        panel.app.remove_model.assert_called_once()

    def test_what_its_menu_offers(self):
        self.get(QWEN)
        (self.models / self.dests(QWEN)[0]).unlink()  # by hand: 9 GB of helper files are left
        self.lay("unet/RORem-unet.safetensors.part", *self.dests("lama-big"))
        app = self.app()
        panel = SimpleNamespace(app=app, _entries=lambda: app.catalog, _hw=None, _has_token=lambda: False, _repo_stats={})
        rows = {r["id"]: r for r in self.ui.ModelsPanel.build_rows(panel)}
        self.assertEqual({k for k, r in rows.items() if r["removable"]}, {QWEN, ROREM, "lama-big"})
        for model, current, can in ((ROREM, {}, True), (ROREM, {"model_id": "another"}, False), (FLUX, {}, False)):
            line = mock.MagicMock()
            self.ui.ModelRow.update(line, rows[model], current, [], False)
            line.remove_item.set_sensitive.assert_called_once_with(can)


@unittest.skipUnless(sys.platform == "win32", "install.ps1 is the Windows installer")
class TheInstallerForWindows(unittest.TestCase):
    def test_it_leaves_a_file_of_ones_own_alone(self):
        """install.ps1 -Model, when another file has the name of the model's. A function stands in for curl."""
        root = Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as tmp:
            work, listed = Path(tmp), b"the file of the list " * 50
            (work / "models").mkdir()
            shutil.copy2(root / "install.ps1", work)
            models = json.loads((root / "models/catalog.json").read_text("utf-8"))
            model = next(m for m in models["models"] if m["id"] == "mat-places512")
            model["requires_nodes"].append({"repo": "bundled", "folder": "roodini-nodes", "commit": "1"})  # as LaMa has it: nothing to load
            file = model["files"][0]
            file["size"], file["sha256"] = len(listed), hashlib.sha256(listed).hexdigest()
            (work / "models/catalog.json").write_text(json.dumps(models), "utf-8")
            (work / "listed.bin").write_bytes(listed)
            comfy = work / "her ComfyUI"
            hers = comfy / "models" / file["dest"]
            hers.parent.mkdir(parents=True)
            (comfy / "custom_nodes/comfyui-inpaint-nodes").mkdir(parents=True)
            (work / "run.ps1").write_text(
                f"function curl.exe {{ $o = $args[[array]::IndexOf($args, '-o') + 1]; Copy-Item -LiteralPath '{work / 'listed.bin'}' -Destination $o; "
                f"$global:LASTEXITCODE = 0 }}\n& '{work / 'install.ps1'}' -Model mat-places512 -ComfyDir '{comfy}' -ProfileDir '{work / 'no profile'}'\nexit $LASTEXITCODE\n", "utf-8")
            for lies_there, stays in ((b"a version of her own", b"a version of her own"), (None, listed), ("a link", listed)):
                hers.unlink(missing_ok=True)
                if lies_there == "a link":  # to the right file: Windows says that a link has no length
                    try:
                        hers.symlink_to(work / "listed.bin")
                    except OSError:
                        continue  # only an administrator or a developer may make one
                    lies_there = None
                elif lies_there:
                    hers.write_bytes(lies_there)
                done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(work / "run.ps1")],
                                      capture_output=True, timeout=120, creationflags=subprocess.CREATE_NO_WINDOW)
                said = (done.stdout + done.stderr).decode("utf-8", "replace")
                self.assertEqual(hers.read_bytes(), stays, said)
                self.assertEqual("left alone" in " ".join(said.split()), bool(lies_there), said)
                self.assertEqual(done.returncode, 1 if lies_there else 0, said)


if __name__ == "__main__":
    unittest.main()
