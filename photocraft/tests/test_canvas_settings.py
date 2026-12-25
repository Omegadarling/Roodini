# SPDX-License-Identifier: Apache-2.0
"""Exercise the movable settings cards without writing a profile or contacting an engine."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "gimp-roodini")]
from roodini_photocraft import canvas_engine as ce  # noqa: E402
from roodini_photocraft import ui  # noqa: E402
from roodini_photocraft.howto import hint  # noqa: E402

from roodini.config import Settings  # noqa: E402


def children(frame):
    for widget in frame.winfo_children():
        yield widget
        yield from children(widget)


class CanvasSettingsTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.root.withdraw()
        self.addCleanup(self.dispose)
        self.errors = []
        self.root.report_callback_exception = lambda _type, value, tb: self.errors.append(value)
        self.bar = bar = Mock()
        bar.fonts = ui.fonts(self.root)
        self.facts = bar.refresher.get.return_value = {"comfy_ok": True, "rows": []}
        bar.call_soon.side_effect = lambda f, *args: f(*args)
        self.service = svc = bar.service
        svc.busy.return_value = False
        svc.app_for.return_value = svc.app
        svc.app.settings = Settings(remote_fibo=False, comfy_dir="old", steps=21, idle_timeout_minutes=12)
        svc.routes.describe.return_value = {"enabled": False, "routes": {}, "shared": "Managed", "choices": []}
        ws = SimpleNamespace(mode="fill", width=1280, height=720, panel=Mock())
        self.card = SimpleNamespace(bar=bar, body=tk.Frame(self.root, bg=ce.cw.BG), ws=ws, close=Mock())
        self.card.body.pack()

    def dispose(self):
        self.root.update_idletasks()
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)
        ui._cache.clear()
        ui.FONTS = None
        self.root.destroy()
        self.assertEqual(self.errors, [])

    def all(self, cls):
        return [w for w in children(self.card.body) if isinstance(w, cls)]

    def find(self, text, cls=tk.Button):
        return next(w for w in self.all(cls) if w.cget("text").strip() == text)

    def measure(self):
        self.root.update_idletasks()
        self.assertLessEqual(self.card.body.winfo_reqwidth(), 425)
        self.assertLessEqual(self.card.body.winfo_reqheight(), 590)

    def test_managed_setup_button_tracks_current_route(self):
        refresh = ce.engine(self.card)
        self.measure()
        self.find("AI engine settings").invoke()
        self.card.ws.panel.assert_called_once_with("local_engine")
        self.service.app_for.return_value = Mock()
        refresh()
        self.assertFalse(any("setup" in w.cget("text").lower() or "More settings" in w.cget("text")
                             for w in self.all(tk.Button)))

    def test_managed_folder_and_idle_timeout(self):
        ce.local_engine(self.card)
        self.measure()
        with patch.object(ce.filedialog, "askdirectory", return_value="chosen"):
            self.find("Browse").invoke()
        folder, idle, _ = self.all(tk.Entry)
        self.assertEqual(folder.get(), "chosen")
        idle.delete(0, "end")
        idle.insert(0, "-5")
        self.find("Save settings").invoke()
        self.service.app.use_comfy_dir.assert_not_called()
        self.bar.api.post.assert_not_called()
        idle.delete(0, "end")
        idle.insert(0, "18")
        self.find("Save settings").invoke()
        self.service.app.use_comfy_dir.assert_called_once_with("chosen")
        self.service.rescan_models.assert_called_once()
        self.service.warm_up.assert_called_once()
        self.bar.api.post.assert_called_once_with("/api/settings", {"idle_timeout_minutes": 18})
        self.card.close.assert_called_once()

    def test_the_folder_follows_what_the_setup_has_put_there(self):
        """The setup names the engine's folder while this form is open: it shows that one, unless another was just typed."""
        refresh = ce.local_engine(self.card)
        self.service.app.settings.comfy_dir = "setup"
        refresh()
        self.assertEqual(self.all(tk.Entry)[0].get(), "setup")
        self.all(tk.Entry)[0].insert("end", " of mine")
        self.service.app.settings.comfy_dir = "another"
        refresh()
        self.assertEqual(self.all(tk.Entry)[0].get(), "setup of mine")
        self.assertFalse([w for w in self.all(tk.Button) if w.cget("text").startswith("Download")])

    def test_stop_and_save_are_guarded(self):
        ce.local_engine(self.card)
        self.service.busy.return_value = True
        self.find("Stop the AI engine").invoke()
        self.service.busy.return_value = False
        self.service.app_for.return_value = Mock()
        self.find("Stop the AI engine").invoke()
        self.find("Save settings").invoke()
        self.service.stop_engine.assert_not_called()
        self.card.close.assert_not_called()
        self.service.app_for.return_value = self.service.app
        self.service.stop_engine.return_value = "Stopped"
        self.find("Stop the AI engine").invoke()
        self.service.stop_engine.assert_called_once()
        self.find("Stopped", tk.Label)

    def test_generation_validates_before_saving_changed_values_only(self):
        ce.generation(self.card)
        self.measure()
        steps = self.all(tk.Entry)[0]
        steps.delete(0, "end")
        self.find("Save settings").invoke()
        self.bar.api.post.assert_not_called()
        self.bar.settings_view.generation_submitted.assert_not_called()
        steps.insert(0, "32")
        self.find("Save settings").invoke()
        self.bar.api.post.assert_called_once_with("/api/settings", {"steps": 32})
        self.bar.settings_view.generation_submitted.assert_called_once()
        self.card.close.assert_called_once()

    def test_generate_context_controls_do_not_change_local_profile_fields(self):
        self.service.app.settings.remote_fibo = True
        with patch.object(ce, "_pick", wraps=ce._pick) as select:
            refresh = ce.generation(self.card)
        self.measure()
        self.assertFalse(self.all(tk.Entry))
        self.assertEqual(len(self.all(tk.Scale)), 3)
        self.assertEqual(len(select.call_args_list), 2)
        select.call_args_list[1].args[3]("full")
        self.assertEqual(self.all(tk.Scale)[1]["state"], "disabled")
        self.find("Auto-feather selection", tk.Checkbutton).deselect()
        refresh()
        self.assertEqual(self.all(tk.Scale)[0]["state"], "disabled")
        self.find("Save settings").invoke()
        self.bar.api.post.assert_called_once_with("/api/settings", {"auto_feather": False, "fibo_context_mode": "full"})

    def test_cancel_generation_preserves_settings(self):
        ce.generation(self.card)
        self.all(tk.Entry)[0].delete(0, "end")
        self.find("Cancel").invoke()
        self.card.close.assert_called_once()
        self.bar.api.post.assert_not_called()
        self.bar.settings_view.generation_submitted.assert_not_called()

    def test_managed_key_box_masks_input_and_never_echoes_secrets(self):
        self.service.app.hf_key_status.return_value = {"saved": False, "hint": "", "can_save": True, "problem": ""}
        ce.models(self.card)
        self.find("Available").invoke()
        self.bar.api.post.side_effect = RuntimeError("test-secret")
        box = next(e for e in self.all(tk.Entry) if e.cget("show"))
        self.assertEqual(box.cget("show"), "\u2022")
        box.insert(0, " test-secret ")
        self.find("Save").invoke()
        self.bar.api.post.assert_called_once_with("/api/models/token", {"token": "test-secret"})
        self.assertEqual(box.get(), "")
        for label in self.all(tk.Label):
            self.assertNotIn("test-secret", label.cget("text"))
        self.assertEqual(str(self.find("Forget").cget("state")), "disabled")
        # Saved: last four characters at most; Forget asks first, then forgets.
        self.bar.api.post.side_effect = None
        self.service.app.hf_key_status.return_value = {"saved": True, "hint": "WXYZ", "can_save": True, "problem": ""}
        box.insert(0, "hf_test-only-WXYZ")
        self.find("Save").invoke()
        self.assertEqual(box.placeholder.cget("text"), "Saved · ends WXYZ")
        with patch.object(ce.messagebox, "askyesno", return_value=True):
            self.find("Forget").invoke()
        self.bar.api.post.assert_called_with("/api/models/token", {"forget": True})

    def test_a_model_file_of_ones_own_cannot_be_had_again(self):
        self.facts["rows"] = [{"id": "mine", "name": "Mine, your file", "runnable": True, "installed": True,
                               "capabilities": ["fill"], "origin": "local"}]
        ce.models(self.card)
        self.measure()
        trash = next(b for b in self.all(tk.Button) if ui.tip_of(b, None) == hint("models.delete"))
        with patch.object(ce.messagebox, "askyesno", return_value=False) as ask:
            trash.invoke()
        self.assertTrue(ask.call_args.args[1].endswith("This is your own file: Roodini cannot get it back."))
        self.service.uninstall.assert_not_called()

    def test_what_stopped_a_download_stands_under_its_name(self):
        """All of it: it says what to do, and there is no other place to read it."""
        said = ("Not downloaded: clip_l.safetensors is already in C:\\Users\\somebody\\Documents\\ComfyUI\\models\\text_encoders "
                "but it is not the file this model lists, so it was left alone. Move or delete it yourself, then press Download again.")
        usual = {"name": "Example", "runnable": True, "installed": False, "capabilities": ["fill"]}
        self.facts["rows"] = [{"id": "stopped", **usual, "problem": said}, {"id": "fine", **usual, "problem": ""}]
        ce.models(self.card)
        self.find("Available").invoke()
        self.measure()
        why, = [w for w in self.all(tk.Label) if w.cget("text").startswith("Not downloaded")]
        self.assertEqual((why.cget("text"), str(why.cget("fg"))), (said, ce.WARNING))
        self.assertLessEqual(int(str(why.cget("wraplength"))), why.winfo_width())
        self.assertGreaterEqual(why.winfo_height(), why.winfo_reqheight())
        self.assertGreater(why.winfo_height(), 3 * self.bar.fonts.small.metrics("linespace"))
        button = next(b for b in self.all(tk.Button) if b.cget("text").strip() == "Download")
        self.assertLessEqual(why.winfo_rootx() + why.winfo_width(), button.winfo_rootx())

    def test_uninstall_requires_explicit_confirmation(self):
        self.facts["rows"] = [{"id": "example", "name": "Example", "runnable": True,
                               "installed": True, "capabilities": ["fill"]}]
        ce.models(self.card)
        self.measure()
        trash = next(b for b in self.all(tk.Button) if ui.tip_of(b, None) == hint("models.delete"))
        with patch.object(ce.messagebox, "askyesno", return_value=False) as ask:
            trash.invoke()
            self.assertEqual(ask.call_args.kwargs["default"], "no")
            self.assertTrue(ask.call_args.args[1].endswith("You can download it again later."))
        self.service.uninstall.assert_not_called()
        with patch.object(ce.messagebox, "askyesno", return_value=True), patch.object(ce.threading, "Thread") as thread:
            trash.invoke()
            thread.call_args.kwargs["target"]()
        self.service.uninstall.assert_called_once_with("example")
