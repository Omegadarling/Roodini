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
from roodini_photocraft import engine_link, ui  # noqa: E402
from roodini_photocraft.howto import hint  # noqa: E402

from roodini.backend import BackendError, ModelMissing  # noqa: E402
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

    def test_with_the_tick_it_starts_now(self):
        """"Ready" was said at once, and the engine began only with the next removal."""
        self.service.app.settings.autostart = False
        ce.local_engine(self.card)
        self.find("Start the AI engine with PhotoCraft", tk.Checkbutton).invoke()
        self.find("Save settings").invoke()
        self.bar.api.post.assert_called_once_with("/api/settings", {"autostart": True})
        self.service.warm_up.assert_called_once_with()

    def test_stop_while_it_runs_and_start_while_it_is_off(self):
        """There was a Stop button for the engine that did not run, and no Start."""
        for facts, words in (({"running": True}, ce.STOP_ENGINE), ({"running": False, "startable": True}, "Start the AI engine"),
                             ({"running": False, "startable": False}, ce.STOP_ENGINE), ({"resting": True}, "Start the AI engine"), ({}, ce.STOP_ENGINE)):
            with self.subTest(facts):
                for child in self.card.body.winfo_children():
                    child.destroy()
                self.bar.refresher.get.return_value = {"comfy_ok": True, **facts}
                ce.local_engine(self.card)
                shown = {b.cget("text") for b in self.all(tk.Button)}
                self.assertEqual(shown & {ce.STOP_ENGINE, "Start the AI engine"}, {words})
        self.bar.refresher.get.return_value = {"comfy_ok": True, "resting": True}
        for child in self.card.body.winfo_children():
            child.destroy()
        ce.local_engine(self.card)
        self.find("Start the AI engine").invoke()
        self.service.start_engine.assert_called_once_with(asked=True)

    def test_the_card_stays_as_large_as_it_was_when_the_engine_stops(self):
        """A line with a second Start came above everything else with the press of Stop. In a small window the card then jumped to the lower
        right, and its buttons lay under the edge."""
        lama = {"comfy_ok": True, "rows": [{"id": "lama-big", "installed": True, "runnable": True, "capabilities": ["remove"]}], "models": {"remove": [("lama-big", "LaMa")]}}
        facts = self.card.bar.refresher.get
        facts.return_value = dict(lama, running=True, startable=True)
        self.card.ws.bar, off = self.card.bar, SimpleNamespace(startable=True)
        with patch.object(self.card.bar, "computer", return_value=off):
            refresh = ce.local_engine(self.card)
            self.measure()
            before = self.card.body.winfo_reqheight()
            self.service.stop_engine.return_value = "The AI engine is off."
            self.find("Stop the AI engine").invoke()
            facts.return_value = dict(lama, running=False, startable=True)
            refresh()
            self.measure()
            self.assertEqual(self.card.body.winfo_reqheight(), before)
            starts = [b for b in self.all(tk.Button) if "Start" in b.cget("text")]
            self.assertEqual([(b.cget("text"), b["bg"]) for b in starts], [("Start the AI engine", ce.cw.MINT)], "once, and it is the one to press")
            self.find("The AI engine is off.", tk.Label)

    def test_check_gives_no_instructions_for_gimp(self):
        """It named the menus of another program, with an address, and the end was cut off."""
        gimps = ("ComfyUI is not running at http://127.0.0.1:8188. Start ComfyUI yourself, or turn on 'Start backend automatically' in "
                 "Filters > Roodini > Generative Fill Settings, then press Check backend.")
        ce.engine(self.card)
        for own, said in (({"python": "p"}, engine_link.OWN_OFF), (None, "Start ComfyUI, or let Roodini start it")):
            self.service.app.server.own_engine.return_value = own
            self.service.check_backend.return_value = SimpleNamespace(ok=False, detail=gimps)
            with patch.object(ce.threading, "Thread") as thread:
                self.find("Check").invoke()
                thread.call_args.kwargs["target"]()
            told = " ".join(w.cget("text") for w in self.all(tk.Label))
            self.assertIn(said, told)
            for word in ("Filters", "127.0.0.1", "backend"):
                self.assertNotIn(word, told)
        self.service.check_backend.return_value = SimpleNamespace(ok=True, detail="ComfyUI 0.45.0 on http://127.0.0.1:8188")
        with patch.object(ce.threading, "Thread") as thread:
            self.find("Check").invoke()
            thread.call_args.kwargs["target"]()
        self.assertIn(engine_link.OWN_SENTENCES[engine_link.READY], [w.cget("text") for w in self.all(tk.Label)])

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

    def trash(self, **row):
        self.facts["rows"] = [{"id": "mine", "name": "Mine", "runnable": True, "installed": True, "removable": True, "capabilities": ["fill"], **row}]
        ce.models(self.card)
        if not row.get("installed", True):
            self.find("Available").invoke()
        self.measure()
        return next((b for b in self.all(tk.Button) if ui.tip_of(b, None) == hint("models.delete")), None)

    def test_the_question_before_a_model_goes_is_the_programs(self):
        """What goes and what stays says App.uninstall_plan, the same in every list. When nothing may go it says why, and nothing is asked."""
        trash, self.card.ws.notice = self.trash(), Mock()
        plan = self.service.app.uninstall_plan
        plan.return_value = SimpleNamespace(goes={"unet/a": [1, 2.0]}, ask="Uninstall Mine?", says="This deletes it.")
        with patch.object(ce.messagebox, "askyesno", return_value=True) as ask, patch.object(ce.threading, "Thread") as thread:
            trash.invoke()
            thread.call_args.kwargs["target"]()
        plan.assert_called_once_with("mine")
        self.assertEqual((ask.call_args.args[1], ask.call_args.kwargs["detail"]), ("Uninstall Mine?", "This deletes it."))
        self.service.uninstall.assert_called_once_with("mine", {"unet/a": [1, 2.0]})
        self.card.ws.notice.assert_not_called()
        plan.return_value = SimpleNamespace(goes={}, ask="", says="Roodini does not delete Mine.")
        with patch.object(ce.messagebox, "askyesno") as ask:
            trash.invoke()
            self.card.ws.notice.assert_called_once_with("Roodini does not delete Mine.")
            plan.side_effect = BackendError("Models are managed on Studio.")
            trash.invoke()
        ask.assert_not_called()
        self.find("Models are managed on Studio.", tk.Label)
        self.service.uninstall.assert_called_once()

    def test_half_of_a_helper_file_has_a_place_in_the_list(self):
        """The Fooocus patch, 1.2 GB, is no model of its own. Whoever stops its download finds the half of it, and can go on or delete it."""
        half = {"id": "patch", "name": "Fooocus patch", "installed": False, "capabilities": [], "partial": ["inpaint/a"]}
        shown = lambda row, installed: [r["id"] for r in ce._visible_rows([row], installed, "All tools", "")]  # noqa: E731
        self.assertEqual((shown(half, False), shown(half, True)), (["patch"], []))
        self.assertEqual(shown({**half, "partial": []}, False), [])
        self.assertEqual(shown({**half, "partial": [], "removable": True}, False), ["patch"], "One of its two files is whole")

    def test_where_a_model_can_be_uninstalled(self):
        """Wherever something of it lies here: also when an add-on is missing that this computer cannot get, and after a stopped download."""
        for row, there in (({}, True), ({"missing_nodes": ["ComfyUI-GGUF"]}, True), ({"missing_models": ["part"]}, True),
                           ({"installed": False, "partial": ["unet/a"]}, True), ({"installed": False, "removable": False}, False),
                           ({"removable": False}, False), ({"statusText": "Removing"}, False), ({"statusText": "Will be deleted"}, False)):
            with self.subTest(row):
                self.assertEqual(self.trash(**row) is not None, there)
                if row.get("statusText") == "Will be deleted":
                    self.find("Stop")
            for child in self.card.body.winfo_children():
                child.destroy()

    def test_a_model_and_its_add_on_are_one_press(self):
        """FLUX.1 Fill needs an add-on. In 0.54.2 its row said Install first, and Download only when that was over."""
        usual = {"id": "m", "name": "Example", "runnable": True, "capabilities": ["fill"], "missing_nodes": ["ComfyUI-GGUF"]}
        for row, offered in (({"installed": False}, "Download"), ({"installed": False, "partial": ["unet/a"]}, "Resume"),
                             ({"installed": True, "missing_models": ["part"]}, "Download"), ({"installed": True}, "Install"),
                             ({"installed": True, "missing_nodes": []}, None), ({"installed": False, "statusText": "Installing extra parts"}, None)):
            with self.subTest(row):
                self.facts["rows"] = [{**usual, **row}]
                ce.models(self.card)
                if not row["installed"]:
                    self.find("Available").invoke()
                buttons = [b for b in self.all(tk.Button) if b.cget("text").strip() in ("Download", "Resume", "Install", "Stop")]
                self.assertEqual([b.cget("text").strip() for b in buttons], [offered] if offered else [])
                for button in buttons:
                    self.service.reset_mock()
                    with patch.object(ce.threading, "Thread") as thread:
                        button.invoke()
                        thread.call_args.kwargs["target"]()
                    asked = self.service.app.queue_node_install if offered == "Install" else self.service.download
                    asked.assert_called_once_with("m")
            for child in self.card.body.winfo_children():
                child.destroy()

    def test_refresh_looks_for_files_of_ones_own(self):
        """Beside the toolbars, because it reads something of each. Another computer's list is that computer's business."""
        ce.models(self.card)
        for here in (True, False):
            self.service.app_for.return_value = self.service.app if here else Mock()
            self.service.reset_mock()
            self.bar.refresher.wake.set.reset_mock()
            with patch.object(ce.threading, "Thread") as thread:
                self.find("Refresh").invoke()
                self.bar.refresher.wake.set.assert_not_called()
                thread.call_args.kwargs["target"]()
            self.assertEqual(self.service.rescan_models.call_count, int(here))
            self.bar.refresher.wake.set.assert_called_once()

    def test_what_stopped_a_download_stands_under_its_name(self):
        """All of it: it says what to do, and there is no other place to read it."""
        said = ("Not downloaded: clip_l.safetensors is already in C:\\Users\\somebody\\Documents\\ComfyUI\\models\\text_encoders "
                "but it is not the file this model lists, so it was left alone. Rename it or move it away, then press Download again.")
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

    def test_a_download_that_cannot_begin_says_why(self):
        self.facts["rows"] = [{"id": "m", "name": "Example", "runnable": True, "installed": False, "capabilities": ["fill"]}]
        self.card.ws.notice = Mock()
        ce.models(self.card)
        self.find("Available").invoke()
        room = "There is not enough disk space for 'Example': it needs 6.5 GB, 2.8 GB are free."
        for problem, words in ((ModelMissing(room), room),
                               (OSError("C:/a private folder"), "Could not update the model. Check the model settings.")):
            with self.subTest(words), patch.object(ce.threading, "Thread") as thread:
                self.service.download.side_effect = problem
                self.find("Download").invoke()
                self.assertTrue(any(w.cget("text").startswith("Request sent") for w in self.all(tk.Label)))
                with patch.object(ce.ModelList, "populate", autospec=True, side_effect=ce.ModelList.populate) as drawn:
                    thread.call_args.kwargs["target"]()
                self.assertFalse(drawn.call_args.kwargs["reset"], "The list would jump to its top")
                self.card.ws.notice.assert_called_with(words)
                self.assertFalse(any(w.cget("text").startswith("Request sent") for w in self.all(tk.Label)))

    def test_uninstall_requires_explicit_confirmation(self):
        trash = self.trash()
        self.service.app.uninstall_plan.return_value = SimpleNamespace(goes={"unet/a": [1, 2.0]}, ask="", says="")
        with patch.object(ce.messagebox, "askyesno", return_value=False) as ask:
            trash.invoke()
            self.assertEqual(ask.call_args.kwargs["default"], "no")
        self.service.uninstall.assert_not_called()
        with patch.object(ce.messagebox, "askyesno", return_value=True), patch.object(ce.threading, "Thread") as thread:
            trash.invoke()
            thread.call_args.kwargs["target"]()
        self.service.uninstall.assert_called_once_with("mine", {"unet/a": [1, 2.0]})
