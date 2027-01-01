# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57, the Edit card for somebody who edits for the first time: a button for the whole photo, an example that suits the
model, and no model in the list that would only remove. No engine, no PhotoCraft."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_r2_soft as soft  # noqa: E402
import test_v53_contract as contract  # noqa: E402
from roodini_photocraft import canvas_reach, canvas_select_bar, canvas_start, canvas_submit, canvas_tools, point_at, ui  # noqa: E402
from roodini_photocraft.edit_plan import AUTO_EDIT  # noqa: E402
from roodini_photocraft.howto import hint  # noqa: E402
from roodini_photocraft.pick_queue import Told  # noqa: E402
from roodini_photocraft.selection import Outcome  # noqa: E402

EVERYTHING = [0, 0, soft.PICTURE["width"], soft.PICTURE["height"]]


class TheCard(soft.CardRig):
    def buttons(self):
        """What the buttons that show on the card say."""
        def shows(widget):
            return widget is self.ws.main.body or (bool(widget.winfo_manager()) and shows(widget.master))

        return [b.cget("text").strip() for b in soft.widgets(self.ws.main.body, tk.Button) if shows(b)]

    def words(self):
        return [" ".join(w.cget("text").split()) for w in soft.widgets(self.ws.main.body, tk.Label)]

    def example(self):
        return self.ws.main.field.placeholder.examples[0]

    def test_nothing_selected_has_two_ways_on(self):
        self.open("fill", "Make it brighter.", AUTO_EDIT)
        self.assertNotIn(canvas_tools.WHOLE_PHOTO, self.buttons())
        self.pc["selection"] = None
        self.sync()
        self.assertIn(canvas_submit.SELECT_FIRST, self.words())
        with patch.object(point_at, "begin") as begin:
            self.run_button(canvas_tools.POINT_AT).invoke()
        begin.assert_called_once_with(self.ws)
        with patch.object(self.ws, "_editor") as editor:
            self.run_button(canvas_tools.WHOLE_PHOTO).invoke()
        editor.assert_called_once_with("all", self.ws.document_key)
        self.assertEqual(ui.tip_of(self.run_button(canvas_tools.WHOLE_PHOTO)), hint("card.all"))

    def test_the_background_is_one_press_away(self):
        """Priya looked for "a visible button for a plain white background", Dylan for "Change the background" from the start: he clicked
        behind his cat, and only the left bit of the wall was selected."""
        self.open("fill", "a volcano", AUTO_EDIT)
        self.pc["selection"] = None
        self.sync()
        with patch.object(point_at, "background") as background:
            self.run_button(canvas_tools.BACKGROUND).invoke()
        background.assert_called_once_with(self.ws)
        self.assertEqual(ui.tip_of(self.run_button(canvas_tools.BACKGROUND)), hint("card.back"))
        self.pc["selection"] = [10, 10, 200, 200]
        self.sync()
        self.assertNotIn(canvas_tools.BACKGROUND, self.buttons())
        self.assertEqual(self.example(), canvas_tools.EXAMPLES["fill"][0])
        with patch.object(canvas_select_bar, "around", return_value="the cat"):
            self.sync()
            self.assertEqual(self.example(), canvas_tools.BEHIND[0])

    def test_select_looks_for_it_at_once_and_edit_goes_on(self):
        self.open("fill", "a volcano", AUTO_EDIT)
        self.pc["selection"] = None
        self.bar.call_soon = lambda job, *args: job(*args)
        picks, key = contract.picks(), self.pc["documentKey"]
        self.ws.picks = picks
        with patch.object(point_at, "MOMENT", 0), patch.object(canvas_start, "select_lacks", return_value=""):
            for told, mode, line in ((Told("done", None, Outcome("describe", "replace", "doc 2", around="the cat")), "fill", "Everything but the cat is selected."),
                                     (Told("nothing", None, None, "It is not clear what stands in front."), "select", None)):
                with self.subTest(told.kind):
                    self.ws.navigate("fill")
                    picks.told = None
                    self.pc.update(documentKey=key, selection=None)
                    point_at.background(self.ws)
                    self.assertEqual(self.ws.mode, "select")
                    pick = picks.add.call_args.args[0]
                    self.assertEqual((pick.action, pick.operation, pick.words), ("describe", "replace", "the background"))
                    memory = canvas_select_bar.seen(self.ws)
                    picks.told = told._replace(pick=pick)
                    self.pc.update(documentKey="doc 2", selection=[0, 0, 1000, 800] if mode == "fill" else None)
                    point_at.follow(self.ws, memory, self.pc)
                    self.assertEqual((self.ws.mode, memory.pointing), (mode, None))
                    self.assertEqual(memory.taken and memory.taken.text, line)
        picks.add.reset_mock()
        self.ws.navigate("fill")
        with patch.object(canvas_start, "select_lacks", return_value="This needs one more part."):
            point_at.background(self.ws)  # Select says so on its own line
        self.assertEqual(self.ws.mode, "select")
        picks.add.assert_not_called()

    def test_the_title_says_that_all_of_it_changes(self):
        self.open("fill", "Make it night.", AUTO_EDIT)
        self.assertIn("Edit selection", self.words())
        self.pc["selection"] = EVERYTHING
        self.service.bridge.selection_area = (self.pc["documentKey"], "100.0%")
        self.sync()
        self.assertIn(canvas_tools.EDIT_WHOLE_TITLE, self.words())
        self.service.bridge.selection_area = (self.pc["documentKey"], "67.0%")  # the picture around a dog reaches all edges too
        self.sync()
        self.assertIn("Edit selection", self.words())

    def test_a_model_that_paints_what_is_described(self):
        self.open("fill", "", AUTO_EDIT)
        self.assertEqual(self.example(), canvas_tools.EXAMPLES["fill"][0])
        self.assertEqual(ui.tip_of(self.ws.main.field), hint("words.fill"))
        self.pc["selection"] = EVERYTHING
        self.service.bridge.selection_area = (self.pc["documentKey"], "100.0%")
        with patch.object(canvas_reach, "describes", return_value=True):
            self.sync()
            self.assertEqual(self.example(), canvas_tools.DESCRIBE[0])
            self.assertEqual(ui.tip_of(self.ws.main.field), hint("words.describe"))
            self.assertEqual(self.text(self.amber()), canvas_tools.PAINTS_ANEW)
            self.assertEqual(str(self.run_button("Run edit")["state"]), "normal")  # said before, and it still runs
            self.assertEqual(ui.tip_of(self.amber()), hint("card.all"))
            # The way to do what it says stands beside it; the button for the whole photo has done its work.
            self.assertIn(canvas_tools.POINT_AT, self.buttons())
            self.assertNotIn(canvas_tools.WHOLE_PHOTO, self.buttons())
            self.pc["selection"] = [10, 10, 200, 200]
            self.sync()
            self.assertNotEqual(self.text(self.amber()), canvas_tools.PAINTS_ANEW)
            self.assertEqual(self.buttons().count(canvas_tools.POINT_AT), 1)  # beside what is selected, for something else
        self.sync()
        self.assertEqual(self.example(), canvas_tools.EXAMPLES["fill"][0])

    def test_the_line_beside_the_buttons_is_whole(self):
        for width in (1920, 760, 520):
            self.fixture.tether.rect.return_value = (0, 0, width, 900)
            for selection, words, count in ((None, canvas_submit.SELECT_FIRST, 3 if width > 520 else 2), (EVERYTHING, canvas_tools.PAINTS_ANEW, 1)):
                with self.subTest(width=width, count=count), patch.object(canvas_reach, "describes", return_value=True):
                    self.open("fill", "a red mug", AUTO_EDIT)
                    self.pc["selection"] = selection
                    self.service.bridge.selection_area = (self.pc["documentKey"], "100.0%")
                    self.sync()
                    self.ws.main.window.update_idletasks()
                    line = next(w for w in soft.widgets(self.ws.main.body, tk.Label) if self.text(w) == words)
                    beside = [b for b in soft.widgets(line.master, tk.Button) if b.winfo_manager()]
                    self.assertEqual(len(beside), count)
                    self.assertLessEqual(line.winfo_reqwidth() + sum(b.winfo_reqwidth() for b in beside),
                                         max(280, min(670, self.ws.width - 74)))

    def test_something_new_has_to_fit_into_a_patch(self):
        """The shadow of a new plant stopped in a straight line, and half of another plant was missing."""
        self.open("fill", "a plant in a pot", soft.H3.id)
        self.pc["selection"] = [300, 300, 300, 200]
        for history, said in ((("Open", "Rectangular Marquee"), True), (("Open", "Selection Brush"), True),
                              (("Open", "Load Transparency"), False), ((), False)):
            with self.subTest(history):
                self.pc["history"] = history
                self.sync()
                self.assertIs(canvas_tools.HAS_TO_FIT in self.words(), said)
        self.pc.update(history=("Open", "Rectangular Marquee"), selection=None)
        self.sync()
        self.assertNotIn(canvas_tools.HAS_TO_FIT, self.words())

    def test_a_model_that_is_told_nothing_paints_nothing(self):
        """Roodini's own engine took the selected thing out when Run edit was pressed without words."""
        self.open("fill", "  ", AUTO_EDIT)
        with patch.object(canvas_reach, "describes", return_value=True), patch.object(self.ws, "notice") as notice:
            self.ws.submit()
            notice.assert_called_once_with(canvas_submit.NO_WORDS)
            self.service.start.assert_not_called()
            self.ws.drafts["fill"].set("a red door")
            self.ws.submit()
        self.service.start.assert_called_once()

    def test_a_model_that_only_removes_is_not_kept_in_edit(self):
        """Remembered as Edit's from the version before, or just chosen in Remove."""
        facts = self.bar.refresher.get()
        facts["models"]["remove"] = [("lama-big", "LaMa"), ("rorem-sdxl", "RORem")]
        facts["active_name"] = self.bar.prefs["editModel"] = "LaMa"
        painters = {soft.QWEN.id, soft.TURBO.id, soft.H3.id, AUTO_EDIT}
        for before in ("remove", "generate"):
            with self.subTest(before=before):
                self.ws.navigate(before)
                self.bar._update()
                self.bar.model_choice.set("LaMa")
                self.ws.navigate("fill")
                self.bar._update()
                self.assertLessEqual(set(self.bar._model_ids.values()), painters)
                self.assertIn(self.bar._model(), painters)

    def test_no_number_is_called_the_least(self):
        self.open("fill", "", AUTO_EDIT)
        self.assertIn("Results", self.words())
        self.open("fill", "", soft.QWEN.id)
        self.assertIn("Results", self.words())
        self.ws.navigate("generate")
        self.sync()
        self.assertIn("Results", self.words())


class TheChoiceStays(soft.CardRig):
    """Nobody but the person changes the model. A busy computer once left three of its four models out of one answer, and
    Edit's "Automatic" had become the fourth for good."""

    def list(self, *kept):
        models = self.bar.refresher.get()["models"]
        models["fill"] = [row for row in self.all if not kept or row[0] in kept]
        self.bar._update()
        return self.bar._model()

    def setUp(self):
        super().setUp()
        self.all = list(self.bar.refresher.get()["models"]["fill"])
        self.bar.refresher.get()["active_name"] = self.all[0][1]

    def test_automatic(self):
        self.open("fill", "Add a plant.", AUTO_EDIT)
        self.assertEqual(self.list(soft.H3.id), soft.H3.id)  # there is nothing else then
        self.assertEqual(self.list(), AUTO_EDIT)

    def test_automatic_also_when_edit_is_opened_in_that_moment(self):
        self.ws.navigate("generate")
        self.list(soft.H3.id)
        self.ws.navigate("fill")
        self.assertEqual(self.list(soft.H3.id), soft.H3.id)
        self.assertEqual(self.list(), AUTO_EDIT)

    def test_a_model_that_was_picked(self):
        self.open("fill", "Add a plant.", soft.TURBO.id)
        self.assertEqual(self.list(soft.H3.id, soft.QWEN.id), soft.QWEN.id)
        self.assertEqual(self.list(soft.H3.id), soft.H3.id)
        self.assertEqual(self.list(), soft.TURBO.id)
        self.assertEqual(self.list(soft.H3.id, soft.QWEN.id), soft.QWEN.id)
        self.bar._model_picked(self.all[2][1])  # another one meanwhile: that is the choice now
        self.assertEqual(self.list(), soft.H3.id)

    def test_neither_does_a_look_at_expand(self):
        """On a computer of one's own Expand stands in the same tab, with nothing but its own Automatic."""
        self.bar.refresher.get()["active_name"] = self.all[1][1]
        self.open("fill", "Add a plant.", soft.TURBO.id)
        self.service.app.settings.remote_fibo = True
        self.ws.navigate("expand")
        self.bar._update()
        self.assertEqual((self.bar.tab.get(), self.bar._model()), ("fill", AUTO_EDIT))
        self.ws.navigate("fill")
        self.bar._update()
        self.assertEqual(self.bar._model(), soft.TURBO.id)


class WhatAModelWantsToHear(unittest.TestCase):
    def test_by_its_template(self):
        entries = [SimpleNamespace(id=name, template=name) for name in (
            "sd15_inpaint", "sdxl_fooocus", "flux_fill", "sdxl_edit", "qwen_edit", "fibo2_edit", "sdxl_eraser")]
        app = SimpleNamespace(catalog=entries)
        bar = SimpleNamespace(tab=SimpleNamespace(get=lambda: "fill"), service=SimpleNamespace(app_for=lambda _tab: app))
        found = {}
        for model in [entry.id for entry in entries] + ["active", "", "gone", AUTO_EDIT, "cloud:fal:x"]:
            bar._model = lambda model=model: model
            found[model] = canvas_reach.describes(bar)
        self.assertEqual({model for model, says in found.items() if says},
                         {"sd15_inpaint", "sdxl_fooocus", "flux_fill", "sdxl_edit"})
        bar._model = lambda: 1 / 0
        self.assertFalse(canvas_reach.describes(bar))  # an example must never stop the card

    def test_the_catalogs_own_models(self):
        from roodini import catalog

        entries = {entry.id: entry.template for entry in catalog.load_catalog()}
        self.assertIn(entries["dreamshaper-8-inpainting"], canvas_reach.DESCRIBED)
        self.assertNotIn(entries["qwen-image-edit-2511-gguf-q4"], canvas_reach.DESCRIBED)


if __name__ == "__main__":
    unittest.main()
