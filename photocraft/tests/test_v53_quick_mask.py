# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.53, PhotoCraft's Quick Mask: while it is on PhotoCraft reports no selection, although the artist sees one in red on
the picture. Select, Remove and Edit say so, with a button that leaves it, and never that nothing is selected.

The bars are test_canvas_bar's withdrawn windows over its stand-in editor. No PhotoCraft."""

import inspect
import sys
import threading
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

import test_r1_results as results  # noqa: E402
import test_v53_bar as slim  # noqa: E402
from roodini_photocraft import canvas_live, canvas_select, canvas_tools, next_step, tips  # noqa: E402
from roodini_photocraft import service as service_module  # noqa: E402

WORDS = "Quick Mask is on. Press Q in PhotoCraft to go back."
MASKED = {"quickMask": True, "selection": None, "selectionKey": None, "documentKey": "masked"}
FULL, COMPACT = (1920, 1080), (1100, 700)
NOTHING = (tips.NO_SELECTION, next_step.PAINT, canvas_tools.SELECT_FIRST, canvas_select.NO_ROUGH)


class OnTheBars(slim.SlimRig):
    def show(self, tool, size=FULL, **pc):
        self.arrange(pc={**MASKED, **pc}, live={"on": False, "why": ""})
        self.fixture.tether.rect.return_value = (0, 0, *size)
        self.ws.open_tool(tool)
        self.sync()

    def said(self):
        """Every word on the toolbars and the cards, a label on one line."""
        found = [strip.cv.itemcget(item, "text") for name, strip in self.ws.strips.items() if strip.point is not None
                 for item in strip.cv.find_all() if strip.cv.type(item) == "text"]
        for card in (self.ws.main, self.ws.said):
            if card is not None:
                found += [w.cget("text") for w in slim.contract.widgets(card.body, (tk.Label, tk.Button))
                          if w.winfo_manager()]
        return [" ".join(str(text).split()) for text in found]

    def test_never_called_nothing_selected(self):
        if sys.platform != "win32":  # there Select shows on its card with the preview, never as the slim bar
            self.usable.return_value, self.ws._slim_until = False, float("-inf")
        for tool, size in (("select", FULL), ("select", (700, 600)), ("remove", FULL), ("remove", COMPACT),
                           ("fill", FULL), ("fill", COMPACT)):
            with self.subTest(tool=tool, size=size):
                self.show(tool, size)
                said = self.said()
                self.assertIn(WORDS, said)
                self.assertIn("Leave Quick Mask", said)
                for text in NOTHING:
                    self.assertFalse([words for words in said if text in words], said)

    def test_the_card_with_the_preview_too(self):
        self.ws._slim_until = float("-inf")
        with patch.object(canvas_live, "usable", return_value=False):
            self.show("select")
            self.assertIn("Refine mask", self.buttons())
            self.assertIn(WORDS, self.said())
            for words in ("Select", canvas_select.INSIDE, canvas_select.BRUSH, "Overlay"):
                self.assertEqual((str(self.button(words)["state"]), self.button(words).why), ("disabled", WORDS))

    def test_the_remove_bar_says_it_in_its_count_and_on_its_buttons(self):
        self.show("remove")
        state = self.ws.strips["remove"].state
        self.assertEqual((state.count, state.selection, state.can_remove), ("Quick Mask is on", "", False))
        self.assertIn("Quick Mask is on", self.said())
        self.assertEqual(state.explanation, WORDS)
        for size, places in ((FULL, {"brush": (250, 30), "eraser": (295, 30), "exact": (344, 30), "Grow": (405, 30),
                                     "Remove": (587, 30)}),
                             (COMPACT, {"brush": (184, 25), "eraser": (225, 25), "exact": (262, 70), "Grow": (270, 25),
                                        "Remove": (340, 70)})):
            self.show("remove", size)
            strip = self.ws.strips["remove"]
            for name, (x, y) in places.items():
                with self.subTest(name, size=size):
                    self.assertEqual(strip._hit(slim.contract.canvas.event(x, y)), ("explain", WORDS))

    def test_edit_says_it_at_the_top_and_why_its_button_is_off(self):
        self.bar.refresher.get()["models"]["fill"] = [("fibo", "FIBO")]
        self.show("fill")
        self.ws.drafts["fill"].set("a red boat")
        self.bar._update()
        self.sync()
        run = self.button("Run edit")
        self.assertEqual((str(run["state"]), run.why), ("disabled", WORDS))
        self.ws.submit()  # Enter in the prompt
        self.assertEqual(self.toast(), [WORDS])
        self.service.start.assert_not_called()

    def test_an_edit_of_the_whole_picture_needs_no_selection(self):
        with patch("roodini_photocraft.canvas_cloud.whole_edit", return_value=True):
            self.show("fill")
            self.assertIsNone(self.ws.told_here())

    def test_expand_and_generate_go_on(self):
        for tool, run in (("expand", "Expand"), ("generate", "Generate")):
            with self.subTest(tool):
                self.show(tool)
                self.ws.drafts[tool].set("a quiet lake at dawn")
                self.bar.go.disabled = False
                self.sync()
                self.assertIsNone(self.ws.told_here())
                self.assertNotIn(WORDS, self.said())
                self.assertNotEqual(getattr(self.button(run), "why", ""), WORDS)

    def test_leaving_runs_photocrafts_command(self):
        for tool, place in (("select", "main"), ("remove", "said"), ("fill", "main")):
            with self.subTest(tool):
                self.show(tool)
                self.service.client.run.reset_mock()
                card = getattr(self.ws, place)
                button = next(b for b in slim.contract.widgets(card.body, tk.Button)
                              if b.cget("text").strip() == "Leave Quick Mask" and b.winfo_manager())
                button.invoke()
                for thread in threading.enumerate():
                    if thread.name == "Roodini Quick Mask":
                        thread.join(5)
                self.service.client.run.assert_called_once_with("select.editInQuickMaskMode", on=False)

    def test_its_line_can_be_closed_until_quick_mask_was_off_once(self):
        self.show("remove")
        self.ws.tell("Results discarded.", actions=("bring",))
        self.assertEqual(self.ws.told_here()["text"], WORDS)
        self.ws.dismiss()
        self.assertEqual(self.ws.told_here()["text"], "Results discarded.")  # what was there before
        self.ws.open_tool("fill")
        self.assertIsNone(self.ws.told_here())
        self.ws.open_tool("remove")
        self.pc.update(quickMask=False, documentKey="doc", selection=slim.SOME, selectionKey="sel")
        self.sync()
        self.pc.update(MASKED)
        self.sync()
        self.assertEqual(self.ws.told_here()["text"], WORDS)

    def test_what_was_painted_is_there_afterwards(self):
        self.show("remove")
        self.pc.update(quickMask=False, documentKey="doc", selection=slim.SOME, selectionKey="sel")
        self.sync()
        self.assertIsNone(self.ws.told_here())
        self.assertEqual(self.ws.strips["remove"].state.selection, "Selected: 4.6% of the picture")
        self.assertTrue(self.ws.strips["remove"].state.can_grow)


@unittest.skipUnless("quick_mask" in inspect.getsource(service_module), "the service does not know Quick Mask yet")
class TheService(results.Rig):
    """From the browser page, or for a pick that waited, the service itself refuses."""

    def test_the_service_refuses_before_it_reads(self):
        service, editor = self.service()
        service.app = SimpleNamespace(settings=SimpleNamespace(remote_fibo=False, fibo_source=""))
        look = editor.call

        def masked(method, **params):
            found = look(method, **params)
            if method == "ui.inspect":
                found["document"]["quickMask"] = True
            return found

        editor.call = masked
        for kind, params in (("select", {"action": "click", "operation": "replace", "point": [0.5, 0.5]}),
                             ("fill", dict(results.REMOVAL)), ("fill", dict(results.EDIT))):
            with self.subTest(kind, remove=params.get("remove")), self.assertRaises(ValueError) as caught:
                service.start(kind, params)
            self.assertEqual(str(caught.exception), WORDS)
        self.assertFalse(service.busy())
        self.assertEqual({method for method, _params in editor.log}, {"ui.inspect"})  # nothing was read or copied


if __name__ == "__main__":
    unittest.main()
