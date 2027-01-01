# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57.0 in review, Select (j7): what shows only where the packages meet. Every test here fails on commit 976dd4f and passes
once its fault is repaired. No engine, no PhotoCraft, no network."""

import sys
import time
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
import test_v52_select as v52  # noqa: E402
import test_v53_bar as slim  # noqa: E402
import test_v53_contract as contract  # noqa: E402
import test_v53_pick as picking  # noqa: E402
import test_v53_pick_queue as queue  # noqa: E402
import test_v57_next as following  # noqa: E402
import test_v57_select as select  # noqa: E402
from PIL import Image, ImageChops, ImageDraw  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_live,
    canvas_select,
    canvas_select_bar,
    canvas_start,
    marked,
    next_step,
    point_at,
    service,
    wevisone,
    whats_next,
)
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.pick_queue import Pick  # noqa: E402
from roodini_photocraft.selection_advice import selected_by  # noqa: E402
from roodini_photocraft.selection_cache import Cut  # noqa: E402

CUP, CANVAS, NOW = queue.CUP, queue.CANVAS, slim.NOW


class PhotoCraft(select.PhotoCraft):
    """Which refuses a layer or a snapshot that the photo in front does not have, and whose marquee adds and takes away."""

    def run(self, command, **params):
        doc = self.front()
        asked = params.get("layers") or ([params["layer"]] if "layer" in params else [])
        if not {row["id"] for row in doc.layers}.issuperset(asked):
            raise ControlError(f"{command}: no such layer")
        if command in ("history.selectSnapshot", "history.deleteSnapshot") and not hasattr(doc, "snapshot"):
            raise ControlError(f"{command}: no such snapshot")
        before = doc.selection
        found = super().run(command, **params)
        if command == "select.rect" and before is not None and params["mode"] in ("add", "subtract"):
            doc.selection = {"add": ImageChops.lighter, "subtract": ImageChops.subtract}[params["mode"]](before, doc.selection)
            self.past(doc)[-1] = self.state(doc)
        return found


class Plain(queue.Case):
    """A whole Service on the stand-in for PhotoCraft, with the cup picked."""

    def setUp(self):
        with patch.object(queue, "PhotoCraft", PhotoCraft):
            super().setUp()
        self.take(CUP)

    def snapshot(self):
        """With the steps of the History, as the watcher tells them now."""
        found, front = super().snapshot(), self.pc.front()
        history = tuple(front.history)
        return {**found, "history": history, "revision": front.revision,
                "selectedBy": selected_by(history) if found.get("selection") else ()}

    def take(self, thing, operation="replace"):
        self.model.found = thing
        self.click(operation)
        self.over()
        self.assertEqual(self.picks.told.kind, "done")

    def pink(self):
        """What the picture shows in pink."""
        found = marked.now(self.svc.bridge, self.snapshot())
        return "nothing" if found is None else "what is selected" if found.image().tobytes() == self.selected() else "something else"


class ACutOutInALargePhoto(Plain):
    """In a large photo each of its steps takes a second or more. PhotoCraft hears a click on the tab of another photo after the step
    it is at, and the next command goes to that one."""

    def cut_out(self, at):
        """The cup is cut out, and they go on in another photo while PhotoCraft is at this step. The other photo."""
        beach = bridgeio.Doc("beach.png", Image.new("RGBA", CANVAS, (200, 180, 90, 255)), path="C:/art/beach.png")
        real = self.pc.run

        def run(command, **params):
            found = real(command, **params)
            if command == at and beach not in self.pc.docs:
                self.pc.add(beach)
                for _ in range(6):
                    self.pc.step("Brush Tool")  # what they have painted there before
            return found

        with patch.object(self.pc, "run", run):
            self.picks.add(Pick("cut"))
            self.over()
        self.assertIn(beach, self.pc.docs)
        return beach

    def test_the_other_photo_keeps_what_was_painted_in_it(self):
        """Five of six strokes were gone: the states of the cut-out were to be deleted, and those of the other photo were."""
        self.assertEqual(self.cut_out("history.newSnapshot").history, ["Open", *["Brush Tool"] * 6])

    def test_the_other_photo_stays_visible(self):
        """All its layers were switched off, an empty picture. The cup was not cut out, and the line said that it was."""
        beach = self.cut_out("layer.layerMask.revealSelection")
        self.assertEqual([row.get("visible", True) for row in beach.layers], [True])

    def test_the_other_photo_gets_no_layer(self):
        self.assertEqual(self.cut_out("layer.new.layer").history, ["Open", *["Brush Tool"] * 6])


class InTheMiddleOfATransform(Plain):
    def test_no_cut_out_goes_in(self):
        """A pick waits until it is applied or cancelled, because PhotoCraft would drop it (Service._before_select_commit)."""
        before = list(self.picture.history)
        self.svc.lent.transforming = "EditToolbar"
        self.addCleanup(setattr, self.svc.lent, "transforming", "")
        self.picks.add(Pick("cut"))
        until = time.monotonic() + 0.5
        while time.monotonic() < until and self.picture.history == before:
            self.turn()
            time.sleep(0.01)
        self.assertEqual(self.picture.history, before)


class ThePink(Plain):
    ONE, OTHER = v52.soft("ellipse", (180, 130, 200, 150)), v52.soft("ellipse", (210, 170, 235, 195))  # both on the plate

    def test_after_an_undo_it_shows_what_is_selected(self):
        """The plate, and Shift and a click on the wrong cookie. Undo, and Shift and a click on the right one: the wrong one was pink."""
        holes = ImageChops.lighter(self.ONE, self.OTHER)
        self.take(ImageChops.subtract(CUP, holes))
        self.take(self.ONE, "add")
        self.pc.run("history.undo")
        self.take(self.OTHER, "add")
        self.assertIn(self.pink(), ("nothing", "what is selected"))

    def test_after_an_undo_it_is_still_there(self):
        """"What you have picked is tinted pink": all of it was gone after the next Shift and a click."""
        self.take(queue.SPOON, "add")
        self.assertEqual(self.pink(), "what is selected")
        self.pc.run("history.undo")
        self.assertEqual(self.pink(), "what is selected")
        self.take(v52.soft("rectangle", (268, 100, 330, 240)), "add")
        self.assertEqual(self.pink(), "what is selected")

    def test_after_a_box_was_added_it_is_still_there(self):
        self.picks.add(Pick("rect", "add", (0.8, 0.8, 0.9, 0.9)))
        self.over()
        self.assertEqual((self.picks.told.kind, self.pc.rect["mode"]), ("done", "add"))
        self.assertEqual(self.pink(), "what is selected")


class AfterTheBackground(Plain):
    def test_a_click_on_the_thing_itself_offers_no_both(self):
        """Everything but the cup was selected, and they clicked the cup: "Only this one, not both.", and Both selected the whole photo."""
        self.ws.live = contract.live(on=True)
        self.picks.add(Pick("rest"))
        self.over()
        self.take(CUP)
        pc = self.snapshot()
        canvas_select_bar.look(self.ws, pc, time.monotonic())
        self.assertIsNone(canvas_select_bar.let_go(self.ws, pc))


class TheThingTheWordsName(Plain):
    """Edit's Point at it, with "make the red jacket green"."""

    def test_it_is_no_whole_thing_for_the_clicks_that_follow(self):
        """Nothing lit up on her sleeve, and the click took the jacket. Something else, and a click on the same place: the jacket was lit
        now, and it was taken again. So it was for every click there in Select."""
        self.model.objects = Mock(return_value=[])
        things = self.svc.things(lambda: False)[1]
        jacket = v52.soft("ellipse", (160, 110, 230, 180))
        self.model.named_at = Mock(return_value=(jacket, ("person", Cut(CUP))))
        self.click(named="the red jacket")
        self.over()
        self.assertEqual((self.selected(), self.picks.told.outcome.named), (jacket.tobytes(), "the red jacket"))
        self.assertIsNone(wevisone.choose(things, (0.4, 0.4)))

    def test_all_of_it_is_what_the_click_would_have_taken(self):
        """The model is sure of the plate and less so of the cookies: a click on the lit plate selects both, All of it left them faint."""
        plate = v52.soft("ellipse", (120, 70, 320, 280))
        ImageDraw.Draw(plate).ellipse((170, 120, 260, 220), fill=60)
        lit, cookie = Cut(plate), v52.soft("ellipse", (180, 130, 210, 160))
        self.assertEqual((lit.image().getpixel((250, 170)), lit.clean().getpixel((250, 170))), (60, 255))
        model = wevisone.WeVisOne(self.svc.bridge.exchange)
        model._client = Mock()
        model._questions = lambda *_a, **_k: (None, lambda _frame, words: [cookie] if words == "the cookie" else [])
        self.model.named_at = model.named_at
        with patch.object(wevisone, "encoder", return_value="clip"):
            self.click(named="the cookie", lit=lit, source=self.svc.selection.source)
            self.over()
        found = self.picks.told.outcome
        self.assertEqual((found.named, found.other[0]), ("the cookie", "all"))
        self.picks.add(Pick("parts", lit=found.other[1], tool="fill"))
        self.over()
        self.assertEqual(self.picture.selection.getpixel((250, 170)), 255)


class TheBackgroundOnTheCard(Plain):
    """macOS and Linux: a search is a job, and Include attached parts is ticked as it comes."""

    def test_nobody_asks_what_hangs_on_it(self):
        """The slim bar never does: "Nothing hangs on the picture around something." (Selection.run)"""
        self.model.around = "the cup"  # as the finder says it of "the background"
        self.model.answers["the background"] = select.AROUND_CUP
        self.model.whole.reset_mock()
        key = self.snapshot()["documentKey"]
        self.svc.selection_preview(key)
        self.svc.start("select", {"key": key, "action": "describe", "query": "the background", "operation": "replace", "whole": True})
        self.until(lambda: not self.svc.busy())
        self.assertEqual(self.selected(), select.AROUND_CUP.tobytes())
        self.model.whole.assert_not_called()


class OnTheCard(contract.Rig):
    """macOS and Linux, and Windows where nothing can light up: Select is a card, and the thing is clicked in a small preview."""

    def test_point_at_it_takes_the_thing_that_the_words_name(self):
        """"If they name the thing (make the red leather jacket green), a click on it takes just that, and not the person who wears
        it": the guide says so of the small preview too. All of her was selected, and Edit painted her anew."""
        self.pc.update(selection=None, quickMask=False)
        self.ws.drafts["fill"].set("make the red leather jacket green")
        self.ws.navigate("fill")
        at_once = patch.object(canvas_select, "_run", lambda _card, work, ready: ready(work(), ""))
        with patch.object(canvas_select, "_preview", return_value=(Image.new("RGB", (200, 150)), None, None, 0.1)), at_once:
            point_at.begin(self.ws)
            self.assertEqual((self.ws.mode, self.ws.slim(), self.ws.side_key), ("select", False, "refine"))
            self.assertEqual(point_at.named(self.ws, (0.4, 0.4)), "the red leather jacket")
            self.service.selection_preview.side_effect = None
            canvas_select._submit(self.ws.side, "click", self.pc["documentKey"], (0.4, 0.4))
        asked = [call.args[1].get("named") for call in self.service.start.call_args_list if call.args[0] == "select"]
        asked += [call.args[0].named for call in self.picks.add.call_args_list]
        self.assertEqual(asked, ["the red leather jacket"])

    def test_a_cut_out_waits_for_corrections_that_are_not_applied(self):
        """Make exact, Undo and the other tools say "Apply or reset your mask adjustments first."; the cut-out was made without them."""
        self.ws._refiner = Mock(can_leave=Mock(return_value=False))
        self.addCleanup(setattr, self.ws, "_refiner", None)
        with patch.object(self.ws, "sync"), patch.object(self.ws, "notice"):
            self.ws.invoke("exact", None, None)
            self.picks.add.assert_not_called()
            whats_next.choose(self.ws, "cut")
        self.picks.add.assert_not_called()


class OnlyADot(following.RemoveRig):
    def test_the_whole_thing_is_the_whole_thing_wherever_selects_slider_stands(self):
        """"Finds the thing under your dot and marks all of it." With the slider left on a part it took her nose."""
        self.bar.select_view_panel.depth.set(2)
        self.pc["brush"] = 69.0
        self.paint((262, 262, 77, 77))
        with patch.object(next_step.canvas_start, "select_lacks", return_value=""):
            self.sync()
            self.press("whole_thing")
        (pick,), _ = self.picks.add.call_args
        self.assertEqual((pick.action, pick.tool, pick.depth), ("click", "remove", 0))


class TheBrushThatWasPutDown(following.RemoveRig):
    def test_it_stays_down_after_a_click_on_the_thing(self):
        """"Click it again to put the brush down; then it stays down until you take it yourself.": the next click on the photo painted."""
        for name, value in (("usable", Mock(return_value=True)),):
            stack = patch.object(canvas_live, name, value)
            stack.start()
            self.addCleanup(stack.stop)
        soon = []
        stack = patch.object(self.bar, "call_soon", lambda fn, *args: soon.append((fn, args)))
        stack.start()
        self.addCleanup(stack.stop)
        self.ws.live, self.ws.brush_down = contract.live(begin=Mock(), on=True), True
        self.press("click_it")
        self.pc["tool"], self.lent.use = "EditToolbar", "pick"
        canvas_select_bar.look(self.ws, self.pc, NOW)
        self.picks.told = slim.done(key="doc 2")
        self.paint((10, 20, 300, 200), ("Load Selection",))
        canvas_select_bar.look(self.ws, self.pc, NOW + 0.1)
        fn, args = soon.pop()
        fn(*args)
        self.assertEqual((self.ws.mode, self.commands), ("remove", []))


class WithoutItsModel(slim.SlimRig):
    """In the first minutes, or with the AI engine off. What now? needs neither, and its button is there."""

    def setUp(self):
        super().setUp()
        off = canvas_start.Missing("The AI engine on this computer is off.", "Start the AI")
        for name, value in (("_own_engine", lambda _bar: True), ("engine_off", lambda _ws: off)):
            stack = patch.object(canvas_start, name, value)
            stack.start()
            self.addCleanup(stack.stop)
        clock = patch.object(canvas_select_bar.time, "monotonic", return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)

    def said(self):
        self.card.refresh()
        return " ".join(" ".join(str(label.cget("text")) for label in self.packed(tk.Label)).split())

    def test_a_cut_out_says_what_it_does_and_what_became_of_the_photo(self):
        """The line was empty, and the one about the file under it leaves these words to it (canvas_save.now)."""
        self.arrange(picks=slim.running("cut"))
        self.assertIn(canvas_select_bar.MAKING["cut"], self.said())
        self.arrange(pc={"selection": None}, picks=dict(told=slim.done("cut", around="it")))
        self.assertIn(canvas_select_bar.MADE["cut"], self.said())

    def test_one_that_cannot_be_made_says_why(self):
        self.arrange(picks=dict(told=slim.ended("refused", "cut", text=service.DIALOG_FIRST)))
        self.assertIn(service.DIALOG_FIRST, self.said())


@unittest.skipUnless(sys.platform == "win32", "this bar is for Windows, with its buttons")
class OnASmallBar(slim.SlimRig):
    """A small window of PhotoCraft's, or large letters on a laptop."""

    SIZE = 760, 800

    def test_what_now_is_there_as_long_as_something_is_selected(self):
        """The first click took the wrong thing, the second one the right one: Both came, and What now? was gone for good."""
        def there():
            self.card.refresh()
            return any(words.startswith(whats_next.TITLE) for words in self.buttons())

        self.arrange(picks=dict(told=slim.done()))
        self.assertTrue(there())
        with patch.object(marked, "let_go", return_value=Cut(CUP)):
            self.assertEqual(self.say()[2], ("undo", "beside"))
            self.assertTrue(there(), self.buttons())

    def test_the_sentence_names_the_button_that_is_there(self):
        """“Take the whole box” does not wait for it: the button beside it said "Take the box"."""
        self.arrange(picks=slim.running("box", since=NOW - 5, target=(0.1, 0.2, 0.3, 0.4)), job=slim.JOB, live={"things": None})
        self.service.app.settings.remote_fibo, self.picks.worked = False, False
        with patch.object(canvas_select_bar.time, "monotonic", return_value=NOW):
            self.card.refresh()
        said = next(str(label.cget("text")) for label in self.packed(tk.Label) if "“" in str(label.cget("text")))
        self.assertIn(said.split("“")[1].split("”")[0], self.buttons())


class TheFirstTime(picking.Case):
    def test_the_model_that_has_lit_things_up_is_loaded(self):
        """They had clicked on things that were lit, and opened the next photo: "The first time takes one to two minutes, because the
        AI is being loaded."""
        self.picks.worked, self.ws.live = False, self.live
        self.service.app_for = lambda _mode: SimpleNamespace(settings=SimpleNamespace(remote_fibo=False))
        self.begin()
        self.assertIsNotNone(self.live.things)  # the model has answered
        self.light, self.read, self.hand.over = None, False, False  # the next photo, and the hand is on its way to it
        beach = {"name": "beach.png", "path": "C:/art/beach.png", "index": 1, "width": 600, "height": 400}
        self.looks(3, document=beach, documentKey="b1")
        now = self.clock.now
        self.picks.running, self.picks.since, self.picks.busy = Pick("click"), now - 5, True
        self.picks.mine = Mock(return_value=True)
        self.job = {"state": "running", "kind": "select", "serial": 1, "text": "Finding the object…"}
        self.assertEqual(canvas_select_bar.first_words(self.ws, now), "")


class FromEdit(slim.SlimRig):
    def test_a_box_and_words_are_no_click(self):
        """Point at it on an empty floor, a box, and Edit said "What you clicked is selected."."""
        soon = []
        for where, name, value in ((point_at, "MOMENT", 0), (self.bar, "call_soon", lambda fn, *args: soon.append((fn, args)))):
            stack = patch.object(where, name, value)
            stack.start()
            self.addCleanup(stack.stop)
        self.ws.drafts["fill"].set("two people there")
        for action in ("rect", "box", "describe"):
            with self.subTest(action):
                self.arrange(pc={"selection": None})
                self.ws.navigate("fill")
                self.live.on = True
                point_at.begin(self.ws)
                self.picks.told = slim.done(action)
                self.pc.update(selection=slim.SOME)
                self.say()
                while soon:
                    fn, args = soon.pop(0)
                    fn(*args)
                self.assertEqual(self.ws.mode, "fill")
                self.assertNotIn("clicked", self.ws.told_here()["text"])


class TheQueueMovesOn(slim.SlimRig):
    def test_between_two_looks_at_the_same_job(self):
        """The computer's box reads the job's words twice. In between it was their turn: an error, to which Workspace.sync answers by
        closing all of Roodini's bars."""
        texts = ["1 job ahead of yours…", "Getting ready…"]
        self.arrange(picks=slim.running(since=NOW - 5), job=slim.JOB)
        self.service.state.snapshot.side_effect = lambda: {**slim.IDLE, **slim.JOB, "text": texts.pop(0) if len(texts) > 1 else texts[0]}
        self.addCleanup(setattr, self.service.state.snapshot, "side_effect", None)
        self.assertIsNotNone(canvas_select_bar.not_ready(self.ws, "Studio", NOW))


if __name__ == "__main__":
    unittest.main()
