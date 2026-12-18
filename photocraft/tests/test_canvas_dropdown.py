# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Exercise real Canvas controls and Tk menu commands without a visible desktop."""

import tkinter as tk
import unittest
from unittest.mock import patch

if __package__:
    from . import test_canvas_bar as canvas
else:
    import test_canvas_bar as canvas

from openfill_photocraft import canvas_widgets as cw
from openfill_photocraft import names


class DropdownTests(unittest.TestCase):
    def setUp(self):
        self.fixture = canvas.CanvasTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.bar, self.ws = self.fixture.bar, self.fixture.canvas
        self.errors = []
        self.bar.root.report_callback_exception = lambda kind, value, tb: self.errors.append(value)

    def tearDown(self):
        self.assertEqual(self.errors, [])
        self.bar.service.start.assert_not_called()
        del self.bar, self.ws, self.fixture

    def open_menu(self, trigger):
        before = self.ws.side
        with patch.object(tk.Menu, "tk_popup", autospec=True) as show:
            trigger()
        self.assertIs(self.ws.side, before)
        show.assert_called_once()
        menu, x, y = show.call_args.args
        self.assertFalse(menu.tk.getboolean(menu["tearoff"]))
        self.assertTrue(menu.winfo_exists())
        return menu, (x, y)

    def strip_menu(self, strip_name, action, index=0):
        strip = self.ws.strips[strip_name]
        x, y, w, h, *_ = [r for r in strip.hits if r[4] == action][index]
        point = canvas.event(x + w // 2, y + h // 2)
        strip._down(point)
        menu, anchor = self.open_menu(lambda: strip._up(point))
        self.assertEqual(anchor, (strip.cv.winfo_rootx() + x, strip.cv.winfo_rooty() + y + h))
        return menu

    def view_menu(self):
        """The Fit and zoom menu. Its file-name bar is gone (round 3 #20, PhotoCraft has View > Fit on Screen and
        zoom); the menu itself is still OpenFill's, opened here as a toolbar would."""
        from openfill_photocraft import canvas_dropdown

        strip = self.ws.strips["operations"]
        menu, _anchor = self.open_menu(lambda: canvas_dropdown.show(self.ws, strip.cv, "view", (10, 40)))
        return menu

    def model_button(self, card):
        return next(b for b in self.fixture._widgets(card.body, tk.Button)
                    if b["text"].endswith("▾") and
                    b["text"].split("   ▾")[0] in (*self.bar._model_ids, "Model", "Choose model"))

    def dismiss(self, menu):
        self.bar.root.update_idletasks()
        self.assertFalse(menu.winfo_exists())

    def test_remove_automatic_and_manual_in_both_layouts(self):
        for compact in (False, True):
            self.bar.prefs["canvasCompact"] = compact
            self.ws.sync()
            name = next(n for n, key in self.bar._model_ids.items() if key == canvas.TEXTURE_REMOVAL)
            menu = self.strip_menu("remove", "method")
            menu.invoke(names.shown_model(self.bar, name, "remove"))  # its plain words (round 4 #29)
            self.dismiss(menu)
            self.assertEqual(self.bar._model(), canvas.TEXTURE_REMOVAL)
            self.assertFalse(self.bar.remove_scene)
            # The repair count is a second hit target in the wide layout.
            menu = self.strip_menu("remove", "method", 0 if compact else 1)
            self.assertEqual(menu.selected.get(), name)
            menu.invoke("Automatic")
            self.assertEqual(self.bar.remove_scene, "Automatic")
            self.dismiss(menu)
            self.assertIsNone(self.ws.side)

    def test_grow_sets_only_the_amount_custom_is_explicit(self):
        self.ws._amount(17)
        with patch("openfill_photocraft.canvas_actions.grow_selection") as grow:
            menu = self.strip_menu("remove", "pixels")
            self.assertEqual(menu.selected.get(), 17)
            self.assertEqual(menu.type("17 px"), "radiobutton")
            self.dismiss(menu)
            self.assertEqual(self.ws.pixels, 17)
            self.strip_menu("remove", "pixels").invoke("8 px")
            self.assertEqual(self.bar.prefs["canvasGrow"], 8)
            self.assertIsNone(self.ws.side)
            self.strip_menu("remove", "pixels").invoke("Custom…")
            self.assertEqual(self.ws.side_key, "pixels")
            grow.assert_not_called()

    def test_view_uses_original_document_and_keeps_other_panels(self):
        self.ws.panel("layout")
        card = self.ws.side
        with patch.object(self.ws, "_editor") as editor:
            for label, command in (("Actual pixels (100%)", "actual"), ("Zoom in", "zoom_in"),
                                   ("Zoom out", "zoom_out"), ("Fit on screen", "fit")):
                menu = self.view_menu()
                self.ws.document_key = "changed"
                menu.invoke(label)
                editor.assert_called_once_with(command, "doc")
                editor.reset_mock()
                self.dismiss(menu)
                self.ws.document_key = "doc"
                self.assertIs(self.ws.side, card)

    def test_the_fit_menu_works_while_results_wait_and_the_others_do_not(self):
        self.ws.sync()
        method = next(r for r in self.ws.strips["remove"].hits if r[4] == "method")
        self.fixture._waiting_results()
        self.ws.sync()
        with patch.object(self.ws, "_editor") as editor:
            menu = self.view_menu()
            menu.invoke("Fit on screen")
            editor.assert_called_once_with("fit", "doc")
            self.dismiss(menu)
        # The method, pixels and computer menus still wait for the results to be kept or discarded.
        from openfill_photocraft import canvas_dropdown

        strip = self.ws.strips["remove"]
        for action in ("method", "pixels", "engine"):
            with patch.object(tk.Menu, "tk_popup", autospec=True) as show, patch.object(self.ws, "notice") as notice:
                canvas_dropdown.show(self.ws, strip.cv, action, (method[0], method[1]))
                show.assert_not_called()
                notice.assert_called_with("Finish the current operation or review its results first.")

    def test_computer_menu_dismissal_and_explicit_settings(self):
        menu = self.strip_menu("engine", "engine")
        self.dismiss(menu)
        self.assertIsNone(self.ws.side)
        self.bar.service.select_source.assert_not_called()
        self.bar.service.configure_engines.assert_not_called()
        self.strip_menu("engine", "engine").invoke("Computer settings…")
        self.assertEqual(self.ws.side_key, "engine")

    def test_model_dropdown_in_prompt_references_and_edit(self):
        data = self.bar.refresher.get()["models"]
        data["txt2img"] = [("test", "Painter"), ("basic", "Basic")]
        data["fill"] = [("test", "Edit model")]
        self.ws.navigate("generate")
        self.ws.drafts["generate"].set("An old farmhouse")
        menu, _ = self.open_menu(self.model_button(self.ws.main).invoke)
        menu.invoke("Basic")
        self.dismiss(menu)
        self.assertEqual(self.bar._model(), "basic")
        self.ws.panel("references")
        card = self.ws.side
        menu, _ = self.open_menu(self.model_button(card).invoke)
        menu.invoke("Painter")
        self.assertIs(self.ws.side, card)
        self.assertEqual(self.bar._model(), "test")
        self.assertEqual(self.ws.drafts["generate"].get(), "An old farmhouse")
        self.ws.navigate("fill")
        menu, _ = self.open_menu(self.model_button(self.ws.main).invoke)
        menu.invoke("Edit model")
        self.assertEqual(self.bar._model(), "test")
        self.assertIsNone(self.ws.side)
        menu, _ = self.open_menu(self.model_button(self.ws.main).invoke)
        menu.invoke("Manage models…")
        self.assertEqual(self.ws.side_key, "models")

    def test_menu_ignores_changed_model_and_deferred_action_during_job(self):
        self.bar.refresher.get()["models"]["txt2img"] = [("test", "Painter")]
        self.ws.navigate("generate")
        menu, _ = self.open_menu(self.model_button(self.ws.main).invoke)
        self.bar._model_ids["Painter"] = "cloud:openai:different"
        with patch.object(self.bar, "_model_picked") as select:
            menu.invoke("Painter")
            select.assert_not_called()
        self.ws.navigate("remove")
        menu = self.strip_menu("remove", "pixels")
        before = self.ws.pixels
        self.bar.service.busy.return_value = True
        menu.invoke("12 px")
        self.assertEqual(self.ws.pixels, before)

    def test_x11_keeps_grab_while_posted_and_disposes_on_unmap(self):
        button = self.ws.strips["remove"].cv
        menu = tk.Menu(button, tearoff=False)
        with (patch.object(menu, "tk_popup"), patch.object(menu, "winfo_ismapped", return_value=True),
              patch.object(menu, "grab_release") as release, patch.object(menu, "bind") as bind):
            cw.popup(button, menu)
            release.assert_not_called()
            self.assertEqual(bind.call_args.args[0], "<Unmap>")
            bind.call_args.args[1]()
        self.dismiss(menu)
