# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57.0, Select: another photo clicked in the middle of a cut-out, a transform that is not applied, the pink after a box, what is
said while the AI is loaded, and the last step of the slider. No engine, no PhotoCraft, no network."""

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
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_r1_bridgeio as bridgeio  # noqa: E402
import test_v53_bar as slim  # noqa: E402
import test_v53_contract as contract  # noqa: E402
import test_v57_seams_select as seams  # noqa: E402
from PIL import Image, ImageChops  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_select,
    canvas_select_bar,
    cut_out,
    point_at,
    service,
    whats_next,
)
from roodini_photocraft.bridge import NO_LAYERS, PCImage  # noqa: E402
from roodini_photocraft.menu import unfinished_of  # noqa: E402
from roodini_photocraft.pick_queue import Pick  # noqa: E402
from roodini_photocraft.selection import Outcome  # noqa: E402

NOW = slim.NOW
AT_REST = {"layers": [{"id": "layer.new.layer", "enabled": True}]}
IN_A_CROP = {"layers": [{"id": "layer.new.layer", "enabled": False}]}


class AnotherPhotoInFront(seams.ACutOutInALargePhoto):
    """What the review has shown, and where they are afterwards."""

    def beach(self):
        return self.pc.add(bridgeio.Doc("beach.png", Image.new("RGBA", seams.CANVAS, (200, 180, 90, 255)), path="C:/art/beach.png"))

    def test_it_is_cut_out_all_the_same_and_they_are_where_they_went(self):
        beach = self.cut_out("layer.stampVisible")
        self.assertEqual((self.picks.told.kind, self.picture.history[-1]), ("done", cut_out.LAYER))
        self.assertIs(self.pc.front(), beach)

    def test_a_single_step_goes_to_its_own_photo_too(self):
        """Between the last look and the step itself."""
        doc = self.pc.call("ui.inspect")["document"]
        for action, box in (("rest", None), ("rect", (0.1, 0.1, 0.4, 0.4))):
            with self.subTest(action):
                seen = []
                cut_out.do(self.svc.bridge, action, "replace", 0, doc, box, begin=lambda seen=seen: seen.append(self.beach()))
                self.assertEqual(seen[0].history, ["Open"])
                self.assertIs(self.pc.front(), seen[0])
                self.pc.run("document.activate", document=0)
        self.assertEqual(self.picture.history[-2:], ["Inverse", "Rectangular Marquee"])

    def test_a_command_for_one_photo(self):
        """Only the ring and Keep work this way as well."""
        image, bridge = PCImage(self.svc.bridge, "photo.png", 0, path="C:/art/photo.png"), self.svc.bridge
        bridge.gone_to(image)
        bridge.run_in(image, "select.inverse")
        self.assertFalse(bridge.gone_to(image))  # it was in front
        beach = self.beach()
        bridge.run_in(image, "history.undo")
        gone = bridge.gone_to(image)
        self.assertEqual((beach.history, gone["name"]), (["Open"], "beach.png"))
        self.assertIs(self.pc.front(), self.picture)
        bridge.put_back(gone)
        self.assertIs(self.pc.front(), beach)


class BeforeItIsApplied(seams.Plain):
    def setUp(self):
        super().setUp()
        self.menus, real = AT_REST, self.pc.call

        def call(method, **params):
            found = real(method, **params)
            return {**found, "panelMenus": self.menus} if method == "ui.inspect" else found

        self.pc.call = call

    def test_a_crop_that_nobody_asked_about(self):
        """On the card there is no Pick that would have asked PhotoCraft (LentTool): its own look tells."""
        before, self.menus = list(self.picture.history), IN_A_CROP
        self.assertTrue(unfinished_of(self.pc.call("ui.inspect")))
        self.picks.add(Pick("cut"))
        with self.assertRaises(AssertionError):
            self.until(lambda: not self.picks.busy, 0.6)
        self.assertEqual(self.picture.history, before)
        self.menus = AT_REST
        self.over()
        self.assertEqual((self.picks.told.kind, self.picture.history[-1]), ("done", cut_out.LAYER))

    def test_what_only_looks_like_it_is_told_at_once(self):
        """With a dialog open, and in a picture that takes no layers, PhotoCraft offers no new layer either."""
        self.menus = IN_A_CROP
        for name, value, why in (("dialogs", ("Levels",), service.DIALOG_FIRST), ("mode", "Indexed Color", NO_LAYERS["indexed"])):
            with self.subTest(name), patch.object(self.pc if name == "dialogs" else self.picture, name, value):
                self.picks.add(Pick("cut"))
                self.over()
                self.assertEqual(self.picks.told.text, why)

    def test_it_can_be_stopped_meanwhile(self):
        before, self.menus = list(self.picture.history), IN_A_CROP
        self.picks.add(Pick("cut"))
        self.picks.cancel()
        self.until(lambda: not self.picks._worker.is_alive())
        self.assertEqual((self.picks.told.kind, self.picture.history), ("stopped", before))


class ThePinkAfterABox(seams.Plain):
    def setUp(self):
        super().setUp()
        real = self.pc.run

        def run(command, **params):  # the stand-in's marquee knows no overlap
            before = self.picture.selection
            found = real(command, **params)
            if command == "select.rect" and params["mode"] == "intersect":
                self.picture.selection = ImageChops.darker(before, self.picture.selection)
                self.pc.past(self.picture)[-1] = self.pc.state(self.picture)
            return found

        self.pc.run = run

    def test_it_is_what_is_selected_whatever_the_box_does(self):
        for operation, box in (("add", (0.8, 0.8, 0.9, 0.9)), ("subtract", (0.3, 0.3, 0.5, 0.5)), ("intersect", (0.2, 0.2, 0.6, 0.6))):
            for undone in (False, True):  # after an Undo nobody has read what is selected
                with self.subTest(operation, undone=undone):
                    self.take(seams.CUP)
                    if undone:
                        self.take(seams.queue.SPOON, "add")
                        self.pc.run("history.undo")
                    self.picks.add(Pick("rect", operation, box))
                    self.over()
                    self.assertEqual((self.picks.told.kind, self.pink()), ("done", "what is selected"))

    def test_what_is_only_shown_is_never_selected_with(self):
        """It is found again by its bounds and the steps that made it: good enough for a tint."""
        self.take(seams.queue.SPOON, "add")
        self.pc.run("history.undo")
        self.take(seams.v52.soft("rectangle", (268, 100, 330, 240)), "add")
        self.assertNotEqual(self.svc.selection.matte_key, self.snapshot()["documentKey"])


class OnTheCard(contract.Rig):
    """macOS and Linux: the small preview's pick is a job of its own."""

    def point(self, named, other):
        self.pc.update(selection=None, quickMask=False)
        self.ws.drafts["fill"].set("make the red leather jacket green")
        self.ws.navigate("fill")
        self.service.selection.outcome = None
        soon = []
        for where, name, value in ((self.bar, "call_soon", lambda fn, *args: soon.append((fn, args))),
                                   (canvas_select, "_preview", Mock(return_value=(Image.new("RGB", (200, 150)), None, None, 0.1)))):
            stack = patch.object(where, name, value)
            stack.start()
            self.addCleanup(stack.stop)
        point_at.begin(self.ws)
        self.pc.update(selection=[10, 10, 50, 50], documentKey="after")
        self.service.selection.outcome = Outcome("click", "replace", "after", named=named, other=other)
        canvas_select_bar.look(self.ws, self.pc, NOW)
        for fn, args in soon:
            if fn is point_at._show:
                fn(*args)
        return self.ws.told_here()

    def test_edit_says_what_was_taken_there_too(self):
        line = self.point("the red leather jacket", ("person", "her"))
        self.assertEqual((self.ws.mode, line["text"], line["actions"]),
                         ("fill", "The red leather jacket is selected.", ("person", "else")))

    def test_and_where_the_words_name_nothing(self):
        line = self.point("", None)
        self.assertEqual((line["text"], line["actions"]), (point_at.CLICKED, ("else",)))


class WhileItIsLoaded(slim.SlimRig):
    def words(self, now=NOW):
        return canvas_select_bar.first_words(self.ws, now)

    def test_the_second_time_is_not_called_the_first(self):
        """She had selected the same hose three minutes before, and an edit had taken the model's place: "The first time takes one to
        two minutes"."""
        self.arrange(picks=slim.running(since=NOW - 5), job=dict(slim.JOB, text=canvas_select_bar.PREPARES), live={"things": None})
        self.picks.worked = True
        self.assertEqual(self.words(), canvas_select_bar.AGAIN)
        self.picks.worked = False
        self.assertEqual(self.words(), canvas_select_bar.FIRST)

    def test_after_two_minutes_there_is_something_else_to_do(self):
        """She waited six minutes for her calendar: "not why and not what I could do instead"."""
        for worked in (True, False):
            self.arrange(picks=slim.running("describe", since=NOW - 121, words="the calendar"), job=slim.JOB, live={"things": None})
            self.picks.worked = worked
            self.assertEqual(self.words(), canvas_select_bar.INSTEAD)
            self.assertIn(canvas_select_bar.LONGER, self.say()[0])
        with patch.object(canvas_select_bar.time, "monotonic", return_value=NOW):
            self.card.refresh()
        self.assertIn(self.button("Paint").cget("text").strip(), canvas_select_bar.INSTEAD)  # the button stands there
        self.assertEqual(self.button("Paint").cget("state"), "normal")

    def test_paint_ends_the_long_search(self):
        for ago, cancelled in ((5, False), (121, True)):
            with self.subTest(ago):
                self.arrange(picks=slim.running(since=NOW - ago), job=slim.JOB, live={"things": None})
                self.picks.cancel.reset_mock()
                with patch.object(canvas_select_bar.time, "monotonic", return_value=NOW), patch.object(canvas_select, "_brush") as brush:
                    self.button("Paint").invoke()
                self.assertEqual((self.picks.cancel.called, brush.call_args.args[1]), (cancelled, "add"))


class WhatNow(slim.SlimRig):
    def test_it_is_off_with_the_reason_while_something_is_transformed(self):
        self.assertEqual(whats_next.why_not(self.ws, self.pc), "")
        self.lent.transforming = "EditToolbar"
        self.assertEqual(whats_next.why_not(self.ws, self.pc), canvas_select_bar.TRANSFORMING)
        self.lent.transforming = ""
        self.pc["unfinished"] = True
        self.assertEqual(whats_next.why_not(self.ws, self.pc), canvas_select_bar.TRANSFORMING)
        self.pc["document"] = {**self.pc["document"], "mode": "Indexed"}  # it can make no layer at any time
        self.assertEqual(whats_next.why_not(self.ws, self.pc), "")

    def test_a_cut_out_that_waits_for_it_says_so(self):
        self.arrange(pc={"unfinished": True}, picks=slim.running("cut"))
        self.assertEqual(self.say()[0], canvas_select_bar.TRANSFORMING)
        self.pc["unfinished"] = False
        self.assertEqual(self.say()[0], canvas_select_bar.MAKING["cut"])


@unittest.skipUnless(sys.platform == "win32", "this bar is for Windows, with its buttons")
class OnASmallBar(slim.SlimRig):
    SIZE = 760, 800

    def test_edges_comes_back(self):
        """It makes room for What now? as long as another button stands beside Undo."""
        parts = SimpleNamespace(extra=1, whole=2, name="")
        for picks, there in ((dict(told=slim.done()), True), (dict(told=slim.done(), parts=parts), False), (dict(told=slim.done()), True)):
            self.arrange(picks=picks)
            with patch.object(canvas_select_bar.time, "monotonic", return_value=NOW):
                self.card.refresh()
            names = self.buttons()
            self.assertEqual(("Edges…" in names, any(name.startswith(whats_next.TITLE) for name in names)), (there, True), names)
        self.assertEqual([b.cget("text").strip() for b in self.packed(tk.Button)][-3:], ["Make exact", "Paint", "Edges…"])


if __name__ == "__main__":
    unittest.main()
