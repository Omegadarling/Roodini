# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57: what Select offers once something is selected: Remove it, Change it, a cut-out, one on white, everything else,
and the drawn box itself where nothing was found in it (cut_out.py, whats_next.py). No engine, no PhotoCraft."""

import copy
import sys
import tempfile
import threading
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
import test_v53_pick_queue as queue  # noqa: E402
from PIL import Image, ImageChops  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_actions,
    canvas_cloud,
    canvas_live,
    canvas_select_bar,
    cut_out,
    menu,
    outcome,
    point_at,
    quick_mask,
    sides,
    wevisone,
    whats_next,
)
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.pick_queue import Pick  # noqa: E402
from roodini_photocraft.removal_advice import AUTO, TEXTURE_REMOVAL  # noqa: E402
from roodini_photocraft.removal_plan import AUTO_REMOVAL  # noqa: E402
from roodini_photocraft.selection import NOTHING_YET  # noqa: E402
from roodini_photocraft.selection_advice import all_selected, area_label, remember_all, remember_area  # noqa: E402
from roodini_photocraft.selection_cache import Cut  # noqa: E402
from roodini_photocraft.selection_description import surroundings  # noqa: E402
from roodini_photocraft.wevisone import NothingFound  # noqa: E402

from roodini.backend import GenerationCancelled  # noqa: E402

CUP, CANVAS = queue.CUP, queue.CANVAS
AROUND_CUP = CUP.point(lambda v: 255 - v)


class PhotoCraft(queue.PhotoCraft):
    """With the layers, the masks and the History that a cut-out uses, as PhotoCraft 0.25 answered (2026-12-30)."""

    refuses, eyes_count = "", True  # a command it does not take; whether an eye is a step of the History

    def past(self, doc):
        """The states of ``doc``, one for every step of its History."""
        if not hasattr(doc, "past"):
            doc.past = [self.state(doc)] * len(doc.history)
        return doc.past

    @staticmethod
    def state(doc):
        return copy.deepcopy(doc.layers), doc.selection

    def made(self, doc, name):
        doc.history.append(name)
        doc.revision += 1
        doc.past.append(self.state(doc))

    def show(self, doc, state):
        doc.layers, doc.selection = copy.deepcopy(state[0]), state[1]
        doc.revision += 1

    def step(self, name, doc=None):
        doc = doc or self.front()
        self.past(doc)
        super().step(name, doc)
        doc.past.append(self.state(doc))

    def run(self, command, **params):
        doc = self.front()
        before = self.past(doc)
        if command == self.refuses:
            raise ControlError(f"{command}: refused")
        row = next((r for r in doc.layers if r["id"] == params.get("layer")), None)
        if command == "select.inverse":
            doc.selection = doc.selection.point(lambda v: 255 - v)
            self.made(doc, "Inverse")
        elif command == "select.rect":
            box = Image.new("L", doc.picture.size)
            box.paste(255, (params["x"], params["y"], params["x"] + params["width"], params["y"] + params["height"]))
            self.rect, doc.selection = params, box
            self.made(doc, "Rectangular Marquee")
        elif command == "layer.new.layer":
            layer = next(bridgeio.IDS)
            doc.layers.insert(0, {"id": layer, "name": params["name"], "depth": 0, "visible": True, "kind": "Pixel"})
            self.made(doc, "New Layer")
            return {"layer": layer}
        elif command == "layer.stampVisible":
            doc.layers[0]["pixels"] = [r["name"] for r in doc.layers[1:] if r.get("visible", True)]
            self.made(doc, "Stamp Visible")
            return {"layer": doc.layers[0]["id"]}
        elif command == "layer.layerMask.revealSelection":
            if doc.selection is None:
                raise ControlError("no selection")
            row["mask"], doc.selection = doc.selection, None  # it uses the selection up
            self.made(doc, "Add Layer Mask")
        elif command == "layer.setProps":
            for one in [r for r in doc.layers if r["id"] in (params.get("layers") or [params.get("layer")])]:
                one.update({k: v for k, v in params.items() if k in ("name", "visible")})
            if "visible" not in params or self.eyes_count:
                self.made(doc, "Layer Visibility" if "visible" in params else "Rename Layer")
        elif command == "layer.fillBehind":
            layer = next(bridgeio.IDS)
            doc.layers.insert(doc.layers.index(row) + 1, {"id": layer, "name": "Background 1", "depth": 0,
                                                          "visible": True, "kind": "Fill", "color": params["color"]})
            self.made(doc, "Background Solid Fill")
            return {"layer": layer}
        elif command == "history.newSnapshot":
            doc.snapshot = self.state(doc), params["name"]
            return {"snapshot": 1}
        elif command == "history.deleteState":
            del doc.history[params["state"]:], before[params["state"]:]
            self.show(doc, before[-1])
        elif command == "history.selectSnapshot":
            self.show(doc, doc.snapshot[0])
            doc.history.append(doc.snapshot[1])
            before.append(self.state(doc))
        elif command == "history.deleteSnapshot":
            del doc.snapshot
        elif command == "history.undo":
            del doc.history[-1], before[-1]
            self.show(doc, before[-1])
        else:
            found = super().run(command, **params)
            while len(before) < len(doc.history):
                before.append(self.state(doc))
            return found
        return {}


class PlainPicks(queue.Case):
    """The picks that ask no model, from the line of picks to PhotoCraft and back."""

    def setUp(self):
        with patch.object(queue, "PhotoCraft", PhotoCraft):
            super().setUp()
        self.click()
        self.over()
        self.assertEqual(self.picks.told.kind, "done")
        self.model.asked.clear()

    def do(self, action, operation="replace", **more):
        self.assertTrue(self.picks.add(Pick(action, operation, **more)), self.picks.told)
        self.over()
        return self.picks.told

    def rows(self):
        return [(row["name"], row.get("visible", True)) for row in self.picture.layers]

    def snapshot(self):
        """With the steps of the History, as the watcher tells them now."""
        found = super().snapshot()
        return found if not found.get("document") else {**found, "history": tuple(self.picture.history)}

    def background(self):
        """What the menu goes by."""
        return sides.background(self.svc.bridge, self.snapshot())

    def test_cut_it_out(self):
        self.picture.layers.insert(0, {"id": next(bridgeio.IDS), "name": "Object Removal", "depth": 0, "visible": True})
        self.pc.step("Object Removal")
        told = self.do("cut")
        self.assertEqual((told.kind, told.outcome.action, told.outcome.empty), ("done", "cut", False))
        self.assertEqual(told.outcome.key, self.snapshot()["documentKey"])  # so the bar offers Undo
        self.assertEqual(self.rows(), [("Cut out", True), ("Object Removal", False), ("Background", False)])
        cut = self.picture.layers[0]
        self.assertEqual(cut["mask"].tobytes(), CUP.tobytes())  # the edge is the selection's, to the last grey
        self.assertEqual(cut["pixels"], ["Object Removal", "Background"])  # the picture as it was seen
        self.assertEqual(self.picture.history, ["Open", "Load Transparency", "Object Removal", "Cut out"])
        self.assertEqual(self.model.asked, [])
        self.pc.run("history.undo")
        self.assertEqual(self.rows(), [("Object Removal", True), ("Background", True)])
        self.assertEqual(self.selected(), CUP.tobytes())

    def test_on_white(self):
        told = self.do("white")
        self.assertEqual(told.outcome.action, "white")
        self.assertEqual(self.rows(), [("Cut out", True), ("White background", True), ("Background", False)])
        self.assertEqual(self.picture.layers[1]["color"], "#ffffff")
        self.assertEqual(self.picture.history, ["Open", "Load Transparency", "White background"])

    def test_the_background_that_is_selected_goes_or_turns_white(self):
        for action, name, rows in (("bare", "Cut out", ["Cut out", "Background"]),
                                   ("blank", "White background", ["Cut out", "White background", "Background"])):
            with self.subTest(action):
                told = self.do("rest")
                self.assertEqual(told.outcome.around, "it")  # so the menu speaks of the background
                self.assertEqual(self.do(action).kind, "done")
                self.assertEqual([row for row, _shows in self.rows()], rows)
                self.assertEqual(self.picture.layers[0]["mask"].tobytes(), CUP.tobytes())  # the thing stays, not its surroundings
                self.assertEqual(self.picture.history, ["Open", "Load Transparency", "Inverse", name])
                self.pc.run("history.undo")
                self.pc.run("history.undo")
        self.do("rest")
        self.assertEqual(self.do("rest").outcome.around, "")  # turned around twice

    def test_turned_around_an_outline_is_as_exact_as_before(self):
        """"A meadow around her": the border there is a narrow one (reach), and her hair stays. A box has no such outline."""
        selection = self.svc.selection
        name = self.picture.name
        self.assertIsNotNone(selection.outlined(name, CUP))
        self.do("rest")
        self.assertIsNotNone(selection.outlined(name, AROUND_CUP))
        self.do("rest")
        self.assertIsNotNone(selection.outlined(name, CUP))
        self.do("rect", target=(0.0, 0.0, 1.0, 1.0))
        self.assertIsNone(selection.outline)
        self.do("rest")
        self.assertIsNone(selection.outline)

    def test_after_an_undo_the_outline_of_the_pick_before_counts_again(self):
        """The border of the removal was then that of a painted thing, and took more of what stands beside it."""
        selection, name = self.svc.selection, self.picture.name
        for second in (lambda: self.do("rest"), lambda: self.do("rect", target=(0.0, 0.0, 1.0, 1.0)), self.add_the_spoon):
            second()
            self.pc.run("history.undo")
            self.assertEqual(self.selected(), CUP.tobytes())
            self.assertIsNotNone(selection.outlined(name, CUP))
        # The next one is added to what is selected now, not to what the Undo took back.
        fork = Image.new("L", CANVAS)
        fork.paste(255, (0, 0, CANVAS[0] // 8, CANVAS[1] // 8))
        self.model.found = fork
        self.click("add")
        self.over()
        both = ImageChops.lighter(CUP, fork)
        self.assertEqual(self.selected(), both.tobytes())
        self.assertGreater(ImageChops.darker(selection.outlined(name, both), CUP).histogram()[255], 0)

    def test_after_an_undo_of_what_left_less_too(self):
        """Alt and a click, or a smaller part instead, and Undo: the outline of the part is still selected then, and more."""
        selection, name = self.svc.selection, self.picture.name
        left, top, right, bottom = CUP.getbbox()
        part = Image.new("L", CANVAS)
        part.paste(CUP.crop((left, top, (left + right) // 2, bottom)), (left, top))
        inside = Image.new("L", CANVAS)
        inside.paste(255, (left + (right - left) // 4, top + (bottom - top) // 4, right - (right - left) // 4, bottom - (bottom - top) // 4))
        for operation, found in (("subtract", part), ("replace", part), ("subtract", inside)):
            with self.subTest(operation):
                self.model.found = found
                self.click(operation)
                self.over()
                self.assertNotEqual(self.selected(), CUP.tobytes())
                self.pc.run("history.undo")
                self.assertEqual(self.selected(), CUP.tobytes())
                self.assertEqual(selection.outlined(name, CUP).tobytes(), CUP.tobytes())
        # The next Alt-click goes on from the cup as well: the hole that was undone is not left out of its outline.
        self.model.found = part
        self.click("subtract")
        self.over()
        self.assertEqual(selection.outline[2].tobytes(), self.selected())

    def test_a_pick_beside_a_loose_lasso_does_not_make_it_exact(self):
        """Make exact was off and said "This is the exact object already."."""
        for operation in ("add", "subtract", "intersect"):
            with self.subTest(operation):
                self.model.found = CUP
                self.click()
                self.over()
                self.assertTrue(self.picks.exact_now(self.snapshot()))
                self.picture.selection = Image.new("L", CANVAS)
                self.picture.selection.paste(255, (10, 10, CANVAS[0] // 2, CANVAS[1] // 2))
                self.pc.step("Lasso")
                self.model.found = Image.new("L", CANVAS)
                self.model.found.paste(255, (20, 20, CANVAS[0] // 2 + 20, CANVAS[1] // 4))
                self.click(operation)
                self.over()
                self.assertEqual(self.picks.told.kind, "done")
                self.assertFalse(self.picks.exact_now(self.snapshot()))
        self.do("rect", target=(0.1, 0.1, 0.5, 0.5))  # nor does a second one after a box, or all of it turned around
        self.add_the_spoon()
        self.assertFalse(self.picks.exact_now(self.snapshot()))
        self.do("rest")
        self.assertFalse(self.picks.exact_now(self.snapshot()))

    def test_picks_that_go_together_are_exact(self):
        self.add_the_spoon()
        self.assertTrue(self.picks.exact_now(self.snapshot()))
        self.click("subtract")
        self.over()
        self.assertTrue(self.picks.exact_now(self.snapshot()))

    def add_the_spoon(self):
        self.model.found = queue.SPOON
        self.click("add")
        self.over()

    def test_a_rough_selection_turned_around_twice_can_still_be_made_exact(self):
        """Make exact was off and said "This is the exact object already." of a loose lasso."""
        self.do("rest")
        self.do("rest")
        self.assertTrue(self.picks.exact_now(self.snapshot()))  # the pick, turned around twice
        self.picture.selection = Image.new("L", CANVAS)
        self.picture.selection.paste(255, (10, 10, CANVAS[0] // 2, CANVAS[1] // 2))
        self.pc.step("Lasso")
        self.do("rest")
        self.do("rest")
        self.assertFalse(self.picks.exact_now(self.snapshot()))

    def test_a_background_stays_one_with_something_less(self):
        """"The background" of a cat, and the skateboard is to stay as well: Alt and a click."""
        self.do("rest")
        self.click("subtract")
        self.over()
        self.assertEqual((self.picks.told.outcome.operation, self.picks.told.outcome.around), ("subtract", "it"))
        self.click()
        self.over()
        self.assertEqual(self.picks.told.outcome.around, "")

    def test_a_pick_that_finds_nothing_changes_nothing_of_that(self):
        """It forgot that the background was selected. "Select the thing itself instead" then said that everything else
        was, and "Take the background away" took the thing away."""
        for found, kind in ((NothingFound("nothing"), "nothing"), (GenerationCancelled("Esc"), "stopped"),
                            (OSError("gone"), "failed")):
            with self.subTest(kind):
                self.click()
                self.over()
                self.do("rest")
                self.model.found = found
                self.click("subtract")
                self.over()
                self.assertEqual((self.picks.told.kind, self.background()), (kind, True))
                self.assertEqual(self.do("rest").outcome.around, "")
                self.assertEqual((self.selected(), self.background()), (CUP.tobytes(), False))
                self.do("rest")
                self.model.found = CUP
                self.click("subtract")
                self.over()
                self.assertEqual(self.picks.told.outcome.around, "it")

    def test_photocrafts_own_inverse_turns_it_around_too(self):
        """As the guide taught it until now: Select, Inverse."""
        self.assertIs(self.background(), False)
        self.pc.run("select.inverse")
        self.assertIs(self.background(), True)
        told = self.do("rest")
        self.assertEqual((self.selected(), told.outcome.around, self.background()), (CUP.tobytes(), "", False))
        self.pc.run("select.inverse")
        self.do("bare")
        self.assertEqual(self.picture.layers[0]["mask"].tobytes(), CUP.tobytes())  # the background is gone, not the cup

    def test_after_an_undo_it_is_what_it_was(self):
        self.do("rest")
        self.model.found = queue.SPOON
        self.click("subtract")
        self.over()
        self.pc.run("history.undo")
        self.assertEqual((self.selected(), self.background()), (AROUND_CUP.tobytes(), True))
        self.assertEqual(self.do("rest").outcome.around, "")
        self.pc.run("history.undo")
        self.do("bare")
        self.assertEqual(self.picture.layers[0]["mask"].tobytes(), CUP.tobytes())
        self.pc.run("history.undo")  # and after that of a cut-out
        self.assertEqual((self.selected(), self.background()), (AROUND_CUP.tobytes(), True))
        self.pc.run("history.undo")
        self.assertEqual((self.selected(), self.background()), (CUP.tobytes(), False))

    def test_another_layer_or_a_brush_does_not_change_it(self):
        self.do("rest")
        self.picture.layers.append({"id": 77, "name": "Text", "depth": 0})
        self.picture.revision += 1
        self.assertIs(self.background(), True)
        self.pc.step("Selection Brush")
        self.assertIs(self.background(), True)
        self.pc.step("Object Removal")  # a result that was kept, with the selection as it was
        self.assertIs(self.background(), True)

    def test_what_photocraft_selected_nobody_knows(self):
        """The menu then has words that are right both ways, and so has the line after it."""
        self.picture.selection = AROUND_CUP.copy()
        self.pc.step("Quick Selection")
        self.assertIsNone(self.background())
        self.assertIsNone(self.do("blank").outcome.around)
        self.pc.run("history.undo")
        self.picture.selection = AROUND_CUP.copy()
        self.pc.step("Magic Wand")
        self.assertEqual(self.do("rest").outcome.around, "")  # what reaches fewer of the picture's edges is the thing
        self.assertIs(self.background(), False)

    def test_taking_the_background_away_leaves_a_thing(self):
        self.model.around = "the cup"  # as the finder says it of "the background"
        self.addCleanup(delattr, self.model, "around")
        self.model.answers["the background"] = AROUND_CUP
        self.model.found = Image.new("L", CANVAS, 255)
        self.click()
        self.over()
        self.picks.add(Pick("describe", "subtract", words="the background"))
        self.over()
        self.assertEqual((self.picks.told.outcome.operation, self.picks.told.outcome.around), ("subtract", ""))

    def test_stopped_halfway_there_is_no_cut_out(self):
        """Esc or Cancel: the line said "Stopped.", and a moment later the other layers were hidden."""
        for at in ("layer.stampVisible", "layer.layerMask.revealSelection", "layer.fillBehind"):
            with self.subTest(at):
                reached, go, real = threading.Event(), threading.Event(), self.pc.run

                def run(command, at=at, reached=reached, go=go, real=real, **params):
                    if command == at:
                        reached.set()
                        go.wait(queue.LONG)
                    return real(command, **params)

                with patch.object(self.pc, "run", run):
                    self.picks.add(Pick("white"))
                    self.until(reached.is_set)
                    self.assertTrue(self.picks.cancel())
                    self.assertEqual((self.picks.told.kind, self.picks.busy), ("stopped", False))
                    go.set()
                    self.picks._worker.join(queue.LONG)
                self.turn()
                self.assertEqual(self.picks.told.kind, "stopped")
                self.assertEqual(self.rows(), [("Background", True)])
                self.assertEqual(self.picture.history, ["Open", "Load Transparency"])
                self.assertEqual((self.selected(), self.background()), (CUP.tobytes(), False))

    def test_at_its_last_step_it_is_made_and_says_so(self):
        reached, go, real = threading.Event(), threading.Event(), self.svc.bridge.collapse

        def collapse(*args):
            reached.set()
            go.wait(queue.LONG)
            return real(*args)

        with patch.object(self.svc.bridge, "collapse", collapse):
            self.picks.add(Pick("cut"))
            self.until(reached.is_set)
            self.assertTrue(self.picks.cancel())  # Esc is Roodini's all the same
            self.assertTrue(self.picks.busy)
            go.set()
            self.over()
        self.assertEqual((self.picks.told.kind, self.picks.told.outcome.action), ("done", "cut"))
        self.assertEqual(self.picture.history, ["Open", "Load Transparency", "Cut out"])

    def test_nothing_is_both_stopped_and_made(self):
        """Stopped in the moment before the one command of an Inverse: it is not sent."""
        begin = threading.Event()
        with patch.object(self.svc, "_can_pick", side_effect=lambda *args: (begin.wait(queue.LONG), type(self.svc)._can_pick(
                self.svc, *args))[1]):
            self.picks.add(Pick("rest"))
            self.until(lambda: self.svc._operation_lock.locked())
            self.picks.cancel()
            begin.set()
            self.picks._worker.join(queue.LONG)
        self.turn()
        self.assertEqual((self.picks.told.kind, self.picture.history), ("stopped", ["Open", "Load Transparency"]))

    def test_one_step_also_where_eyes_are_none(self):
        self.pc.eyes_count = False
        self.do("cut")
        self.assertEqual(self.picture.history, ["Open", "Load Transparency", "Cut out"])

    def test_a_hidden_layer_stays_as_it_was(self):
        self.picture.layers.insert(0, {"id": next(bridgeio.IDS), "name": "Notes", "depth": 0, "visible": False})
        self.do("cut")
        self.assertEqual(self.picture.layers[0]["pixels"], ["Background"])
        hidden = [params["layers"] for command, params in self.pc.log if command == "layer.setProps" and "layers" in params]
        self.assertEqual(hidden, [])  # the stand-in notes what it hands on only; the rows say it
        self.assertEqual(self.rows()[1:], [("Notes", False), ("Background", False)])

    def test_a_failure_halfway_leaves_the_picture_as_it_was(self):
        for refused in ("layer.stampVisible", "layer.layerMask.revealSelection", "layer.fillBehind"):
            with self.subTest(refused):
                self.pc.refuses = refused
                told = self.do("white")
                self.assertEqual(told.kind, "failed")
                self.pc.refuses = ""
                self.assertEqual(self.rows(), [("Background", True)])
                self.assertEqual(self.picture.history, ["Open", "Load Transparency"])
                self.assertEqual(self.selected(), CUP.tobytes())

    def test_a_picture_that_takes_no_layer_says_why(self):
        self.picture.mode = "Bitmap"
        told = self.do("cut")
        self.assertEqual(told.kind, "failed")
        self.assertIn("Grayscale", told.text)
        self.assertEqual(self.rows(), [("Background", True)])

    def test_what_is_beside_a_layer_in_an_artboard(self):
        rows = [{"id": 1, "parent": None}, {"id": 2, "parent": 1}, {"id": 3, "parent": 1}, {"id": 4, "parent": 3},
                {"id": 5, "parent": None}, {"id": 6, "parent": None, "visible": False}]
        self.assertEqual(cut_out._others(rows, 2), [3, 5])
        self.assertEqual(cut_out._others(rows, 5), [1])

    def test_everything_else(self):
        told = self.do("rest")
        self.assertEqual((told.kind, told.outcome.empty), ("done", False))
        self.assertEqual(self.selected(), CUP.point(lambda v: 255 - v).tobytes())
        self.assertEqual(self.picture.history[-1], "Inverse")
        self.assertEqual(self.svc.selection.matte.tobytes(), self.selected())  # known, so its share is measured
        self.assertTrue(area_label(self.svc.bridge, self.snapshot()))
        self.do("rest")
        self.assertEqual(self.selected(), CUP.tobytes())

    def test_the_box_itself(self):
        self.model.found = NothingFound("No object found in that box.")
        self.picks.add(Pick("box", "replace", (0.5, 0.25, 0.75, 0.5)))
        self.over()
        self.assertEqual(self.picks.told.kind, "nothing")
        told = self.do("rect", target=(0.5, 0.25, 0.75, 0.5))
        self.assertEqual((told.kind, told.text), ("done", ""))
        self.assertEqual(told.outcome.action, "rect")
        w, h = CANVAS
        self.assertEqual(self.picture.selection.getbbox(), (w // 2, h // 4, w * 3 // 4, h // 2))
        self.assertEqual(self.pc.rect["mode"], "replace")
        self.assertFalse(self.picks.exact_now(self.snapshot()))  # a box can still be made exact
        self.do("rect", "add", target=(0.1, 0.1, 0.2, 0.2))
        self.assertEqual(self.pc.rect["mode"], "add")

    def test_the_box_while_something_is_still_looked_for_in_it(self):
        self.model.go = threading.Event()  # never answers
        self.picks.add(Pick("box", "replace", (0.5, 0.25, 0.75, 0.5)))
        self.until(lambda: self.model.asked)
        self.assertTrue(self.picks.cancel())
        self.assertEqual(self.do("rect", target=(0.5, 0.25, 0.75, 0.5)).kind, "done")
        self.assertEqual(self.picture.history[-1], "Rectangular Marquee")

    def test_a_box_of_nothing_is_a_pixel(self):
        self.assertEqual(cut_out.pixels((0.5, 0.5, 0.5, 0.5), (100, 80)), (50, 40, 1, 1))
        self.assertEqual(cut_out.pixels((1.0, 1.0, 0.9, 0.95), (100, 80)), (90, 76, 10, 4))
        self.assertEqual(cut_out.pixels((1.0, 1.0, 1.0, 1.0), (100, 80)), (99, 79, 1, 1))

    def test_nothing_selected(self):
        self.picture.selection = None
        self.pc.step("Deselect")
        self.picks.told = None
        for action in ("cut", "white", "rest"):
            self.assertFalse(self.picks.add(Pick(action)))
            self.assertEqual((self.picks.told.kind, self.picks.told.text), ("refused", NOTHING_YET))
        self.assertTrue(self.picks.add(Pick("rect", target=(0, 0, 0.5, 0.5))))
        self.over()

    def test_the_first_answer_of_the_model_is_remembered(self):
        """After it the model is loaded, and nobody is told any more that the first time takes a while."""
        self.assertTrue(self.picks.worked)
        fresh = type(self.picks)(self.ws)
        self.assertFalse(fresh.worked)


class TheMenu(slim.SlimRig):
    def setUp(self):
        super().setUp()
        for name in ("open_tool", "_remove_picked"):
            wrapped = patch.object(self.ws, name, Mock(return_value=True))
            setattr(self, name.strip("_"), wrapped.start())
            self.addCleanup(wrapped.stop)

    def next(self):
        return next((b for b in self.packed(tk.Button) if b.cget("text").startswith(whats_next.TITLE)), None)

    def press(self):
        """The rows of its menu, as (what it says, how to choose it)."""
        with patch.object(whats_next.cw, "popup"):
            self.next().invoke()
        menu = self.next().menu
        self.addCleanup(menu.destroy)
        rows = [n for n in range(menu.index("end") + 1) if menu.type(n) == "command"]
        return {menu.entrycget(n, "label"): (lambda n=n: menu.invoke(n)) for n in rows}

    def test_it_is_there_while_something_is_selected(self):
        self.arrange()
        self.card.refresh()
        high = self.card.body.winfo_reqheight()
        self.assertIsNotNone(self.next())
        self.assertEqual(str(self.next().cget("state")), "normal")
        self.arrange(pc={"selection": None})
        self.card.refresh()
        self.card.body.update_idletasks()
        self.assertIsNone(self.next())
        self.assertEqual(self.card.body.winfo_reqheight(), high)  # the bar never hops

    def test_what_it_offers(self):
        self.arrange()
        self.card.refresh()
        rows = self.press()
        self.assertEqual(list(rows), ["Remove it", "Change it…", "Cut it out, with no background",
                                      "Cut it out, on a white background", "Select everything else instead"])
        rows["Change it…"]()
        self.open_tool.assert_called_once_with("fill")
        self.remove_picked.assert_not_called()
        rows["Remove it"]()
        self.open_tool.assert_called_with("remove")
        self.remove_picked.assert_called_once_with(free=True)
        for words, action in (("Cut it out, with no background", "cut"), ("Cut it out, on a white background", "white"),
                              ("Select everything else instead", "rest")):
            rows[words]()
            self.assertEqual(self.picks.add.call_args.args[0].action, action)

    def test_for_a_background_it_speaks_of_the_background(self):
        self.arrange(picks=dict(told=slim.done("describe", words="the background", around="the mug")))
        self.say()
        self.card.refresh()
        rows = self.press()
        self.assertEqual(list(rows), ["Change the background…", "Take the background away", "Make the background white",
                                      "Select the thing itself instead"])
        rows["Make the background white"]()
        self.assertEqual(self.picks.add.call_args.args[0].action, "blank")
        self.pc["documentKey"] = "another"  # the artist has selected something else since
        self.assertEqual(len(self.press()), 5)

    def test_by_its_shape_only_where_that_leaves_no_doubt(self):
        self.arrange()
        self.pc["documentKey"] = "another"  # made with PhotoCraft's own tools
        doc = self.pc["document"]
        width, height = doc["width"], doc["height"]
        for box, share, background in (
                ([0, 0, width, height], "81.0%", True), ([0, 0, width, height], ">99.9%", True),
                ([0, 0, width, height], "30.0%", None), ([0, 0, width, height], "", None),
                ([0, 0, width, height - 9], "81.0%", None),  # a sky, or what is behind somebody's portrait
                ([0, 0, width - 9, height - 9], "81.0%", False), ([9, 9, 50, 50], "", False)):
            with self.subTest(box=box, share=share):
                self.service.bridge.selection_area = ("another", share)
                self.pc["selection"] = box
                self.assertIs(canvas_select_bar.background(self.ws, self.pc), background)

    def test_where_nobody_knows_it_is_right_both_ways(self):
        self.arrange()
        doc = self.pc["document"]
        self.pc.update(documentKey="another", selection=[0, 0, doc["width"], doc["height"]])
        rows = self.press()
        self.assertEqual(list(rows), ["Change it…", "Remove it, and fill the gap", "Keep only what is selected",
                                      "Keep only what is selected, on white", "Take what is selected away",
                                      "Make what is selected white", "Select everything else instead"])
        for words, action in (("Keep only what is selected", "cut"), ("Take what is selected away", "bare"),
                              ("Make what is selected white", "blank")):
            rows[words]()
            self.assertEqual(self.picks.add.call_args.args[0].action, action)

    def test_with_all_of_it_selected_there_is_nothing_to_cut_out(self):
        """Remove it began at once to remove the entire picture, and Select everything else left nothing selected."""
        self.arrange()
        doc = self.pc["document"]
        self.pc.update(selection=[0, 0, doc["width"], doc["height"]])
        self.service.bridge.selection_area = ("doc", "100.0%")
        rows = self.press()
        self.assertEqual(list(rows), ["Change the whole photo…"])
        rows["Change the whole photo…"]()
        self.open_tool.assert_called_once_with("fill")
        self.service.bridge.selection_area = None
        self.pc["history"] = ("Open", "Select All")  # with PhotoCraft's own command
        self.assertEqual(list(self.press()), ["Change the whole photo…"])

    def test_a_paid_method_waits_for_the_remove_bar(self):
        with patch.object(self.ws.bar, "_model", return_value="cloud:fal:something"):
            whats_next.choose(self.ws, "remove")
        self.open_tool.assert_called_once_with("remove")
        self.remove_picked.assert_not_called()

    def test_so_does_automatic_where_it_may_pay(self):
        """The line that says who gets the picture never stood there before the removal had begun. What Automatic does on this
        computer starts by itself, as soon as that is known."""
        self.arrange()
        self.ws.navigate("remove")
        self.remove_picked.side_effect = lambda **how: type(self.ws)._remove_picked(self.ws, **how)
        self.bar.remove_scene = AUTO
        self.bar.refresher.get.return_value.update(comfy_ok=True, models={"remove": [("lama-big", "LaMa")]})
        self.pc["document"].update(width=2000, height=1500)
        big, small = [100, 100, 1200, 900], [100, 100, 40, 40]
        paid = SimpleNamespace(revision=1, automatic=lambda _images: ("fal",), choices=lambda _tool: ())
        for cloud, box, method, starts in ((paid, big, AUTO_REMOVAL, False), (paid, big, TEXTURE_REMOVAL, True), (paid, small, AUTO_REMOVAL, True),
                                           (None, big, AUTO_REMOVAL, True)):
            with self.subTest(box=box, method=method), patch.object(self.service, "cloud", cloud, create=True), \
                    patch.object(self.bar, "generate") as generate, patch.object(self.service, "removal_advice", create=True) as advice:
                self.bar._paid_key, self.pc["selection"] = None, box
                advice.return_value = {"status": "sampling", "tip": ""}
                whats_next.choose(self.ws, "remove")
                self.bar._update()
                generate.assert_not_called()
                self.assertTrue(self.bar._quick_remove)
                advice.return_value = {"status": "ready", "key": "sel", "method": method, "displayMethod": "lama-big", "source": "", "tip": ""}
                self.bar._update()
                self.assertEqual((generate.called, self.bar._quick_remove), (starts, ""))
                if not starts:
                    self.assertIn("paid", canvas_cloud.paid_line(self.bar, "remove", self.pc))
                    self.ws._remove_picked()  # Enter there: the line has been seen
                    self.bar._update()
                    generate.assert_called_once_with(canvas=True)

    def test_it_waits_for_a_pick_and_says_so(self):
        self.arrange(picks=slim.running(), job=slim.JOB)
        self.card.refresh()
        self.assertEqual(str(self.next().cget("state")), "disabled")
        self.assertEqual(whats_next.why_not(self.ws, self.pc), whats_next.WAIT)
        self.arrange(pc={"quickMask": True})
        self.assertEqual(whats_next.why_not(self.ws, self.pc), quick_mask.WORDS)

    def test_a_choice_made_too_late_only_says_why(self):
        self.arrange()
        self.card.refresh()
        rows = self.press()
        self.pc["selection"] = None
        with patch.object(self.ws, "notice") as notice:
            rows["Cut it out, with no background"]()
        notice.assert_called_once_with(NOTHING_YET)
        self.picks.add.assert_not_called()


class TheWords(slim.SlimRig):
    def test_what_became_of_them(self):
        for action, words in canvas_select_bar.MADE.items():
            with self.subTest(action):
                self.arrange(pc={"selection": None} if action != "rest" else {}, picks=dict(told=slim.done(action, around="it")))
                self.assertEqual(self.say(), (words, "done", ("undo",)))
        self.arrange(picks=dict(told=slim.done("rect")))
        self.assertEqual(self.say(), ("Selected: 4.6% of the picture. Press Remove, or write in Edit what should be there.", "done", ("undo",)))
        for around in ("", None):  # not of a background, or nobody knows: never "The background is gone."
            for action, words in canvas_select_bar.TAKEN.items():
                self.arrange(pc={"selection": None}, picks=dict(told=slim.done(action, around=around)))
                self.assertEqual(self.say()[0], words)
        self.arrange(picks=dict(told=slim.done("rest", around=None)))
        self.assertEqual(self.say()[0], canvas_select_bar.MADE["rest"])
        self.arrange(picks=dict(told=slim.done("rest")))
        self.assertEqual(self.say()[0], canvas_select_bar.TURNED_BACK)  # it was the background before
        self.arrange(pc={"selection": None}, picks=dict(told=slim.done("rest", empty=True)))
        self.assertEqual(self.say()[0], canvas_select_bar.EMPTY)

    def test_the_picture_around_something(self):
        self.arrange(picks=dict(told=slim.done("describe", words="the background", around="the mug")))
        self.assertEqual(self.say()[0], "Everything but the mug is selected. Alt-click what should stay too.")
        # A search works with Pick off too, but then Alt and a click are PhotoCraft's.
        self.arrange(picks=dict(told=slim.done("describe", words="the background", around="the mug")),
                     live={"on": False, "why": ""})
        self.assertEqual(self.say()[0], "Everything but the mug is selected. Press Pick, then Alt-click what should stay too.")
        self.arrange(picks=dict(told=slim.done("describe", "add", words="the background", around="the mug")))
        self.assertEqual(self.say()[0], "Added. Selected: 4.6% of the picture.")
        self.arrange(picks=dict(told=slim.ended("nothing", "describe", words="the background")))
        self.assertEqual(self.say()[0], canvas_select_bar.MISSED["around"])
        self.arrange(picks=dict(told=slim.ended("nothing", "describe", words="everything but the dog")))
        self.assertIn("was not found", self.say()[0])

    def test_an_empty_box_offers_itself(self):
        told = slim.ended("nothing", "box", ago=60)
        told.pick.target, told.pick.operation = (0.1, 0.2, 0.3, 0.4), "add"
        self.arrange(picks=dict(told=told))
        self.assertEqual(self.say()[1:], ("warn", ("rect",)))
        self.card.refresh()
        self.button("Take the whole box").invoke()
        pick = self.picks.add.call_args.args[0]
        self.assertEqual((pick.action, pick.operation, pick.target), ("rect", "add", (0.1, 0.2, 0.3, 0.4)))
        self.arrange(picks=dict(told=slim.ended("nothing")))
        self.assertEqual(self.say()[2], ())  # a click that missed drew no box

    def test_whoever_wants_the_box_need_not_wait(self):
        """An empty sky is looked at several times, which takes twenty seconds or more."""
        box = slim.running("box", since=slim.NOW - 5, target=(0.1, 0.2, 0.3, 0.4))
        self.arrange(picks=box, job=slim.JOB)
        self.assertEqual(self.say(), ("Finding it…", "", ("rect",)))
        with patch.object(canvas_select_bar.time, "monotonic", return_value=slim.NOW):
            self.card.refresh()
            self.button("Take the whole box").invoke()
        self.picks.cancel.assert_called_once_with()
        pick = self.picks.add.call_args.args[0]
        self.assertEqual((pick.action, pick.target), ("rect", (0.1, 0.2, 0.3, 0.4)))
        self.assertEqual(self.say(slim.NOW - 3)[2], ())  # not at once
        self.picks.worked = False
        self.assertEqual(self.say(slim.NOW + 4), ("Finding it… 9 s", "", ("cancel", "rect")))  # a long one can still be stopped
        with patch.object(canvas_select_bar.time, "monotonic", return_value=slim.NOW + 4):
            self.card.refresh()
            self.button("Take the whole box")
            self.picks.cancel.reset_mock()
            self.button("Cancel").invoke()
        self.picks.cancel.assert_called_once_with()
        self.arrange(picks=slim.running("click", since=slim.NOW - 5), job=slim.JOB)
        self.assertEqual(self.say()[2], ())

    def test_the_first_time_says_at_once_that_it_takes_long_and_why(self):
        """Somebody drew a box round a date: "Waiting for the AI engine", then 1 min 32 s of "Finding it", and "ready" beside it."""
        def shown():
            return any(w.cget("text") == canvas_select_bar.FIRST and w.winfo_manager() for w in slim.contract.widgets(self.card.body, tk.Label))

        self.service.app.settings.remote_fibo = False  # on this computer nobody else's jobs are first
        self.assertEqual(canvas_select_bar.first_words(self.ws, slim.NOW), "")
        self.arrange(picks=slim.running(since=slim.NOW - 2), job=slim.JOB, live={"things": None})
        self.picks.worked = False
        self.assertEqual(canvas_select_bar.first_words(self.ws, slim.NOW), canvas_select_bar.FIRST)
        with patch.object(canvas_select_bar.time, "monotonic", return_value=slim.NOW):
            self.card.refresh()
            self.assertTrue(shown())
            self.picks.worked = True  # it has answered
            self.card.refresh()
            self.assertFalse(shown())
        self.picks.worked = False
        self.assertEqual(canvas_select_bar.first_words(self.ws, slim.NOW - 1.5), "")  # a model that is there answers in a second
        self.assertEqual(canvas_select_bar.first_words(self.ws, slim.NOW + 200), canvas_select_bar.INSTEAD)  # by then it is not true any more
        self.arrange(picks=slim.running("box", since=slim.NOW - 5), job=slim.JOB, live={"things": None})
        self.picks.worked = False
        self.assertIn(canvas_select_bar.BOX_NOW, canvas_select_bar.first_words(self.ws, slim.NOW))
        self.assertIn(f"“{outcome.ACTIONS['rect']}”", canvas_select_bar.BOX_NOW)
        for more in ({"things": (1, 2)}, {}):  # the light has looked at the picture, so the model is there; or nothing asks it
            self.arrange(picks=slim.running("click" if more else "white", since=slim.NOW - 5), job=slim.JOB, live=more or {"things": None})
            self.picks.worked = False
            self.assertEqual(canvas_select_bar.first_words(self.ws, slim.NOW), "")

    def test_the_computer_is_not_ready_until_the_first_pick_is_over(self):
        """After two and a half minutes "ready" stood there again, and the model was still being loaded."""
        self.service.app.settings.remote_fibo = False
        for action, words in (("click", canvas_select_bar.INSTEAD), ("box", f"{canvas_select_bar.LONGER} {canvas_select_bar.BOX_NOW}")):
            self.arrange(picks=slim.running(action, since=slim.NOW - 5), job=slim.JOB, live={"things": None})
            self.picks.worked = False
            self.assertEqual(canvas_select_bar.not_ready(self.ws, "This computer", slim.NOW), canvas_select_bar.GETTING_READY)
            self.assertEqual(canvas_select_bar.not_ready(self.ws, "This computer", slim.NOW + 400), canvas_select_bar.STILL_LOADING)
            self.assertEqual(canvas_select_bar.first_words(self.ws, slim.NOW + 400), words)
        self.picks.worked = True
        self.assertIsNone(canvas_select_bar.not_ready(self.ws, "This computer", slim.NOW + 50))
        self.assertEqual(canvas_select_bar.not_ready(self.ws, "This computer", slim.NOW + 400)[0], canvas_select_bar.WORKING)

    def test_one_that_takes_many_times_as_long_as_the_last_ones_says_so(self):
        """"Finding it… 1 min 24 s" beside "This computer ready": what is true? The bin had taken ten seconds."""
        self.service.app.settings.remote_fibo = False

        def after(seconds, took=(2.0, 10.0, 3.0), text="Finding the object…", worked=True):
            self.arrange(picks=slim.running(since=slim.NOW - seconds), job=dict(slim.JOB, text=text))
            self.picks.worked, self.picks.took = worked, took
            still = canvas_select_bar.not_ready(self.ws, "This computer", slim.NOW)
            return canvas_select_bar.LONGER in self.say()[0], still and still[0], canvas_select_bar.first_words(self.ws, slim.NOW)

        self.assertEqual(after(55), (False, None, ""))
        self.assertEqual(after(61), (True, canvas_select_bar.WORKING, canvas_select_bar.INSTEAD))
        self.assertFalse(after(19, took=(0.5,))[0])  # nobody is told that after a few seconds
        self.assertTrue(after(21, took=(0.5,))[0])
        self.assertFalse(after(61, took=())[0])
        self.assertFalse(after(61, text="1 job ahead of yours…")[0])  # that says why
        self.assertFalse(after(61, text="Getting ready…")[0])
        self.assertTrue(after(121, took=(90.0,))[0])

    def test_a_queue_is_called_a_queue(self):
        """On a shared computer "1 job ahead of yours" stood over "the AI is being loaded", beside "getting ready" and then "ready"."""
        def waits(text, since=5.0, worked=False, things=None):
            self.arrange(picks=slim.running("box", since=slim.NOW - since), job=dict(slim.JOB, text=text), live={"things": things})
            self.picks.worked = worked
            still = canvas_select_bar.not_ready(self.ws, "Studio", slim.NOW)
            return still and still[0], bool(canvas_select_bar.first_words(self.ws, slim.NOW))

        loads = canvas_select_bar.GETTING_READY[0], True
        self.assertEqual(outcome.progress_line("1 job ahead of yours…")[1], "1 job ahead of yours…")
        self.assertEqual(waits("1 job ahead of yours…"), ("1 job ahead", False))
        self.assertEqual(waits("3 jobs ahead of yours…", since=100), ("3 jobs ahead", False))
        self.assertEqual(waits("1 job ahead of yours…", since=30, things=(1, 2)), ("1 job ahead", False))  # the light had its answer
        self.assertEqual(waits("1 job ahead of yours…", worked=True), ("1 job ahead", False))
        for raw in ("Waiting for earlier jobs on the selected backend...", "Waiting for your cancelled run to finish…"):
            self.assertEqual(waits(outcome.progress_line(raw, computer="Studio")[1]), (canvas_select_bar.BUSY, False), raw)
        said = outcome.progress_line("Waiting for the AI backend...", computer="Studio")[1]
        self.assertEqual(waits(said, since=2), (None, False))  # nobody knows yet whether others are first
        self.assertEqual(waits(said, since=11), loads)
        self.assertEqual(waits(outcome.progress_line("Running node 3...", computer="Studio")[1], since=2), loads)  # it has begun
        self.assertEqual(waits("Finding the object…", things=(1, 2)), (None, False))
        # Somebody else's job has pushed the model out: "Getting ready… 48 s" stood beside "ready".
        for known in (dict(things=(1, 2)), dict(worked=True)):
            self.assertEqual(waits(canvas_select_bar.PREPARES, **known), (canvas_select_bar.LOADED_AGAIN[0], True))
            self.assertTrue(canvas_select_bar.first_words(self.ws, slim.NOW).startswith(canvas_select_bar.AGAIN))
        self.assertEqual(outcome.progress_line("Running node 3...")[1], canvas_select_bar.PREPARES)
        self.service.app.settings.remote_fibo = False
        self.assertEqual(waits(outcome.progress_line("Waiting for the AI backend...")[1], since=2), loads)

    def test_the_first_long_wait(self):
        job = dict(slim.JOB, text="Finding the object…")
        self.arrange(picks=slim.running(since=slim.NOW - 24), job=job)
        self.picks.worked = False
        self.assertEqual(self.say()[0], "Finding it… 24 s")  # why it takes so long stands under it (the next test)
        self.arrange(picks=slim.running(since=slim.NOW - 24, waits=1), job=job)
        self.picks.worked = True
        self.assertEqual(self.say()[0], "Finding it… 24 s. 1 more waits.")
        self.arrange(picks=slim.running(since=slim.NOW - 24), job=dict(slim.JOB, text="Starting the AI engine… 9 s"))
        self.assertEqual(self.say()[0], "Starting the AI engine… 9 s")  # one figure, not two
        self.arrange(picks=slim.running(since=slim.NOW - 176), job=job)
        self.picks.worked = False
        self.assertEqual(self.say()[0], "Finding it… 2 min 56 s. It takes longer than usual.")
        self.card.refresh()
        self.picks.worked, self.picks.waiting = True, [Mock()]
        self.assertEqual(self.say(slim.NOW - 150)[0], "Finding it… 26 s. 1 more waits.")
        with patch.object(canvas_select_bar.time, "monotonic", return_value=slim.NOW):
            self.card.refresh()
            self.button("Cancel").invoke()  # Esc is not Roodini's while the pointer is on PhotoCraft's panels
        self.picks.cancel.assert_called_once_with()
        self.arrange(picks=slim.running(since=slim.NOW - 7), job=job)
        self.assertEqual(self.say()[0], "Finding it…")


    def test_what_would_be_added_has_a_name(self):
        """Somebody had their own shoe added to a garden hose: the toolbar lay on the shoe that was lit."""
        self.arrange(picks=dict(told=slim.done("describe", words="the garden hose"),
                                parts=SimpleNamespace(extra=1, whole=2, name="the shoe")))
        self.assertEqual(self.say(), ("Selected: 4.6% of the picture. Attached to it: the shoe.", "done",
                                      ("undo", "parts")))


@unittest.skipUnless(sys.platform == "win32", "this bar is for Windows, with its buttons")
class OnASmallBar(slim.SlimRig):
    SIZE = 760, 800

    def test_cancel_has_room_beside_the_box(self):
        self.arrange(picks=slim.running("box", since=slim.NOW - 9, target=(0.1, 0.2, 0.3, 0.4)), job=slim.JOB)
        with patch.object(canvas_select_bar.time, "monotonic", return_value=slim.NOW):
            self.card.refresh()
        self.card.window.update_idletasks()
        shown = [self.button(words) for words in ("Cancel", canvas_select_bar.THE_BOX, "Make exact", "Paint", "Edges…")]
        for button in shown:
            self.assertGreaterEqual(button.winfo_width(), button.winfo_reqwidth(), button.cget("text"))
        self.assertEqual([b.winfo_x() for b in shown], sorted(b.winfo_x() for b in shown))


class PointAtIt(slim.SlimRig):
    """Five people had written their wish into Edit and met a grey button."""

    def setUp(self):
        super().setUp()
        self.ws.drafts["fill"].set("a red mug")
        moment = patch.object(point_at, "MOMENT", 0)
        moment.start()
        self.addCleanup(moment.stop)
        self.calls = []
        patched = patch.object(self.bar, "call_soon", lambda fn, *args: self.calls.append((fn, args)))
        patched.start()
        self.addCleanup(patched.stop)

    def begin(self, **pc):
        self.arrange(pc={"selection": None, **pc})
        self.ws.navigate("fill")
        self.live.on = True
        point_at.begin(self.ws)

    def pick(self, told, **pc):

        self.picks.told = told
        self.pc.update(pc)
        self.say()
        while self.calls:
            fn, args = self.calls.pop(0)
            fn(*args)

    def test_one_click_and_edit_goes_on_with_the_words(self):
        self.begin()
        self.assertEqual(self.ws.mode, "select")
        self.assertEqual(self.say()[0], point_at.WORDS)
        self.pick(slim.ended("nothing"))  # beside it: the line says so, and the next click counts
        self.assertEqual((self.ws.mode, self.say()[0]), ("select", canvas_select_bar.MISSED["click"]))
        self.pick(slim.done())  # it is in, but the watcher has not seen it yet
        self.assertEqual(self.ws.mode, "select")
        self.pick(self.picks.told, selection=slim.SOME)
        self.assertEqual((self.ws.mode, self.ws.drafts["fill"].get()), ("fill", "a red mug"))
        self.ws.navigate("select")
        self.pick(slim.done(key="doc 2"), documentKey="doc 2")  # that was the one click
        self.assertEqual(self.ws.mode, "select")

    def test_the_thing_that_the_words_name(self):
        """Her words were "make the red leather jacket emerald green", and the click on its sleeve took all of her."""
        self.begin()
        self.assertEqual(point_at.named(self.ws), "")  # "a red mug": something new
        self.ws.drafts["fill"].set("make the red leather jacket emerald green")
        self.assertEqual(point_at.named(self.ws), "the red leather jacket")
        self.ws.drafts["fill"].set("make the background blurry")
        self.assertEqual(point_at.named(self.ws), "")
        canvas_select_bar.seen(self.ws).pointing = None
        self.ws.drafts["fill"].set("make the red leather jacket emerald green")
        self.assertEqual(point_at.named(self.ws), "")  # an ordinary click in Select is an ordinary click

    def test_with_the_slider_on_a_part_the_lit_part_is_meant(self):
        """Only the face was lit, the words were "make the woman laugh", and a click took all of her."""
        self.begin()
        self.ws.drafts["fill"].set("make the woman laugh")
        self.assertEqual(point_at.named(self.ws, [0.5, 0.5]), "the woman")
        self.assertEqual(point_at.named(self.ws, [0.5, 0.5], 2), "")

    def test_after_something_else_a_click_on_the_same_thing_is_an_ordinary_click(self):
        self.begin()
        self.ws.drafts["fill"].set("make the red leather jacket emerald green")
        told = slim.done()
        told.outcome.named, told.outcome.there = "the red leather jacket", Image.new("L", (100, 50))
        told.outcome.there.paste(255, (40, 10, 60, 40))
        self.pick(told, selection=slim.SOME)
        for _ in range(2):  # and once more, after that click
            point_at.act(self.ws, "else")
            self.assertEqual(point_at.named(self.ws, [0.5, 0.5]), "")
            self.assertEqual(point_at.named(self.ws, [0.9, 0.5]), "the red leather jacket")  # there may be a second one
            self.assertEqual(point_at.named(self.ws, [1.0, 1.0]), "the red leather jacket")
            self.pick(slim.done(key="doc 3"), selection=slim.SOME, documentKey="doc 3")
        point_at.begin(self.ws)  # from Edit's own button again: from the start
        self.assertEqual(point_at.named(self.ws, [0.5, 0.5]), "the red leather jacket")

    def results(self):
        """Results of an edit of the whole photo whose Discard was pressed, and has not reported yet."""
        self.arrange(pc={"selection": None})
        self.ws.navigate("fill")
        self.live.on = True
        card = SimpleNamespace(card=SimpleNamespace(ws=self.ws), pending=False)
        card.act = lambda action: setattr(card, "pending", True)
        return card

    def test_the_results_can_be_brought_back_while_they_point_and_after_it(self):
        """The line with Bring back was there only when the Discard had reported before the next look."""
        card, later = self.results(), []
        with patch.object(self.bar.root, "after", lambda ms, fn, *args: later.append((fn, args))):
            point_at.instead(card)
            self.assertEqual(self.ws.mode, "fill")  # the results are gone, but nobody has said so
            card.pending = False
            self.ws.tell("1 result discarded.", actions=("bring",))
            fn, args = later.pop()
            fn(*args)
        self.assertEqual(self.ws.mode, "select")
        line = self.ws.told_here()
        self.assertEqual((line["text"], line["actions"]), ("1 result discarded.", ("bring",)))
        self.pick(slim.done(), selection=slim.SOME)
        line = self.ws.told_here()
        self.assertEqual((self.ws.mode, line["text"], line["actions"]), ("fill", point_at.CLICKED, ("else", "bring")))
        self.ws.dismiss()  # as canvas_results.bring_back does once they are back
        self.assertIsNone(self.ws.told_here())

    def test_results_that_went_before_have_nothing_to_do_with_it(self):
        """They may be those of another photo."""
        self.arrange(pc={"selection": None})
        self.ws.navigate("fill")
        self.ws.tell("1 result discarded.", actions=("bring",))
        self.live.on = True
        point_at.begin(self.ws)
        self.assertIsNone(self.ws.told_here())
        self.pick(slim.done(), selection=slim.SOME)
        self.assertEqual(self.ws.told_here()["actions"], ("else",))

    def test_an_ordinary_select_has_no_line_of_edit(self):
        self.arrange(pc={"selection": None})
        self.ws.navigate("fill")
        self.ws.tell("1 result discarded.", actions=("bring",))
        self.ws.navigate("select")
        self.assertIsNone(self.ws.told_here())

    def test_edit_says_what_was_taken_and_offers_the_other(self):
        self.begin()
        told = slim.done()
        told.outcome.named, told.outcome.other = "the red leather jacket", ("person", "her")
        self.pick(told, selection=slim.SOME)
        line = self.ws.told_here()
        self.assertEqual((line["text"], line["actions"]), ("The red leather jacket is selected.", ("person", "else")))
        with patch.object(self.picks, "add") as add:
            point_at.act(self.ws, "person")
        pick, = add.call_args.args
        self.assertEqual((pick.action, pick.operation, pick.lit, pick.tool), ("parts", "replace", "her", "fill"))
        self.assertIsNone(self.ws.told_here())
        self.picks.told = slim.done("parts", key="doc 9")._replace(pick=pick)
        self.pc["documentKey"] = "doc 9"
        line = self.ws.told_here()
        self.assertEqual((line["text"], line["actions"]), ("The whole person is selected.", ("else",)))
        with patch.object(point_at, "begin") as begin:
            point_at.act(self.ws, "else")
        begin.assert_called_once_with(self.ws, before_this=None)
        self.pc["documentKey"] = "doc 10"  # they have selected something else
        self.picks.told = self.picks.told._replace(at=slim.NOW - 100)
        self.assertIsNone(self.ws.told_here())

    def test_without_a_name_there_is_still_another_try(self):
        self.begin()
        self.pick(slim.done(), selection=slim.SOME)
        line = self.ws.told_here()
        self.assertEqual((line["text"], line["actions"]), (point_at.CLICKED, ("else",)))
        line["close"]()
        self.assertIsNone(self.ws.told_here())

    def test_what_was_taken_is_seen_for_a_moment(self):
        self.begin()
        later = []
        with patch.object(point_at, "MOMENT", 1.2), patch.object(self.bar.root, "after", lambda ms, fn, *args: later.append((ms, fn, args))):
            self.pick(slim.done(), selection=slim.SOME)
            self.assertEqual(self.ws.mode, "select")
            (ms, fn, args), = later
            self.assertEqual(ms, 1200)
            fn(*args)
        self.assertEqual(self.ws.mode, "fill")

    def test_another_click_in_that_moment_counts_instead(self):
        self.begin()
        later = []
        with patch.object(point_at, "MOMENT", 1.2), patch.object(self.bar.root, "after", lambda ms, fn, *args: later.append((fn, args))):
            self.pick(slim.done(), selection=slim.SOME)
            self.pick(slim.done(key="doc 2"), documentKey="doc 2")
            fn, args = later.pop(0)
            fn(*args)
            self.assertEqual(self.ws.mode, "select")  # the new one is seen for a moment too
            fn, args = later.pop(0)
            fn(*args)
        self.assertEqual((self.ws.mode, canvas_select_bar.seen(self.ws).taken.key), ("fill", "doc 2"))

    def test_from_the_whole_photo_too(self):
        doc = self.pc["document"]
        self.begin(selection=[0, 0, doc["width"], doc["height"]])
        self.assertEqual((self.ws.mode, self.say()[0]), ("select", point_at.WORDS))
        self.pick(slim.done(key="doc 2"), documentKey="doc 2")  # a thing as large as the picture
        self.assertEqual(self.ws.mode, "fill")

    def test_also_where_photocrafts_tool_is_set_to_add(self):
        """Select takes that mode over when Pick goes on, and the click then counted as one of several."""
        def goes_on():
            self.live.on, self.bar.select_view_panel.operation = True, "add"

        self.arrange(pc={"selection": None}, live={"on": False, "begin": goes_on})
        self.ws.navigate("fill")
        self.live.on = False
        point_at.begin(self.ws)
        self.assertTrue(self.live.on)
        self.pick(slim.done(operation=self.bar.select_view_panel.operation), selection=slim.SOME)
        self.assertEqual(self.ws.mode, "fill")

    def test_with_the_older_card(self):

        self.begin()
        self.ws.live = None
        self.pick(None, selection=slim.SOME, documentKey="doc 2")
        self.assertEqual(self.ws.mode, "fill")

    def test_where_nothing_lights_up_the_small_preview_opens_with_its_arrow(self):
        """macOS and Linux: the older card opened, no word said what to do next, and a click on the photo did nothing."""
        self.arrange(pc={"selection": None})
        self.ws.navigate("fill")
        with patch.object(self.ws, "slim", return_value=False), patch.object(self.ws, "panel") as panel:
            point_at.begin(self.ws)
        panel.assert_called_once_with("refine")
        self.assertEqual((self.ws.mode, self.ws._pick_tool), ("select", "click"))
        self.begin()
        self.assertIsNone(self.ws.side)  # where it lights up no card is needed

    def test_it_ends_with_what_they_do_instead(self):
        for name, state in {"Esc": dict(live={"on": False, "why": ""}), "another picture": dict(
                pc={"document": {**self.pc["document"], "name": "b.png"}}), "the brush": dict(
                pc={"tool": "SelectionBrush"}, live={"on": False}, lent={"use": "add"})}.items():
            with self.subTest(name):
                self.begin()
                memory = canvas_select_bar.seen(self.ws)
                self.pc.update(state.get("pc", {}))
                vars(self.live).update(state.get("live", {}))
                vars(self.lent).update(state.get("lent", {}))
                self.say()
                self.assertIsNone(memory.pointing)
        self.begin()
        self.pick(slim.done(operation="add"), selection=slim.SOME)  # they put several things together
        self.assertEqual((self.ws.mode, canvas_select_bar.seen(self.ws).pointing), ("select", None))
        self.begin()
        self.ws.navigate("remove")
        self.ws.navigate("select")
        self.pick(slim.done(key="doc 3"), selection=slim.SOME, documentKey="doc 3")
        self.assertEqual(self.ws.mode, "select")


class WhichSide(unittest.TestCase):
    """sides.py: a thing, or the picture around one."""

    def test_what_a_mode_makes_of_it(self):
        for operation, before, found, expected in (
                ("new", "the mug", "", ""), ("new", None, "the mug", "the mug"), ("add", "the mug", "", "the mug"),
                ("add", None, "", None), ("add", "", "", ""), ("subtract", "the mug", "", "the mug"),
                ("subtract", "", "the mug", ""), ("subtract", None, "the mug", None), ("intersect", "the mug", "", ""),
                ("intersect", "", "the mug", ""), ("intersect", "the mug", "the cat", "the mug"),
                ("intersect", None, "the mug", None)):
            with self.subTest(operation=operation, before=before, found=found):
                self.assertEqual(sides.after(operation, before, found), expected)

    def test_turned_around(self):
        size, inside, all_of_it = (300, 200), [50, 50, 80, 80], [0, 0, 300, 200]
        for before, old, new, expected in (
                ("the mug", None, None, ""), ("", None, None, "it"), (None, inside, all_of_it, "it"),
                (None, all_of_it, inside, ""), (None, [0, 0, 300, 150], [60, 40, 200, 160], ""),  # behind a portrait
                (None, all_of_it, all_of_it, None), (None, all_of_it, None, None)):
            with self.subTest(before=before, old=old, new=new):
                self.assertEqual(sides.turned(before, old, new, size), expected)

    def test_it_is_known_of_the_very_state_only(self):
        bridge = SimpleNamespace()
        doc = {"name": "a.png", "width": 300, "height": 200, "revision": 3, "hasSelection": True, "activeLayer": 1,
               "selectionBounds": [0, 0, 300, 200], "history": ["Open", "Load Transparency"]}
        self.assertIsNone(sides.side_of(bridge, 0, doc))
        sides.remember(bridge, 0, doc, None)
        self.assertIsNone(sides.side_of(bridge, 0, doc))
        sides.remember(bridge, 0, doc, "the mug")
        later = {**doc, "revision": 9}
        for change, expected in ((later, "the mug"), ({**later, "selectionBounds": [0, 0, 9, 9]}, None),
                                 ({**later, "name": "b.png"}, None), ({**later, "hasSelection": False}, None),
                                 ({**later, "history": ["Open", "Lasso"]}, None),
                                 ({**later, "history": [*doc["history"], "Lasso"]}, None),
                                 ({**later, "history": [*doc["history"], "Inverse"], "selectionBounds": [9, 9, 9, 9]}, ""),
                                 ({**later, "history": [*doc["history"], "Inverse", "Inverse"]}, "it"),
                                 ({**later, "history": [*doc["history"], "Generative Fill"]}, "the mug"),
                                 ({**later, "history": [*doc["history"], "Select Canvas"]}, None),
                                 ({**later, "history": [*doc["history"], "Feather"], "selectionBounds": [9, 9, 9, 9]}, "the mug"),
                                 ({**later, "history": [*doc["history"], "Type Mask"], "selectionBounds": [9, 9, 9, 9]}, None),
                                 ({**later, "history": None}, None), ({**doc, "history": None}, "the mug")):
            with self.subTest(change):
                self.assertEqual(sides.side_of(bridge, 0, change), expected)
        self.assertIsNone(sides.side_of(bridge, 1, later))
        for revision in range(200):  # it does not grow for ever, and the newest are kept
            sides.remember(bridge, 0, {**doc, "revision": revision, "history": ["Open", str(revision)]}, "")
        self.assertEqual(len(bridge.sides), sides.KEPT)
        self.assertEqual(sides.side_of(bridge, 0, {**doc, "revision": 999, "history": ["Open", "199"]}), "")

    def test_the_bars_are_told_the_steps(self):
        client = Mock()
        client.call.return_value = contract.report(document__history=["Open", "Lasso"])
        watcher = menu.Watcher(client, Mock())
        watcher.poll()
        self.assertEqual(watcher.snapshot()["history"], ("Open", "Lasso"))

    def test_a_patch_drawn_by_hand(self):
        pc = {"selection": [1, 1, 5, 5]}
        for steps, drawn in ((("Open", "Rectangular Marquee"), True), (("Open", "Selection Brush", "Selection Brush"), True),
                             (("Open", "Deselect", "Selection Brush"), True), (("Open", "Lasso", "Save Selection"), True),
                             (("Open", "Load Transparency"), False), (("Open", "Load Transparency", "Selection Brush"), False),
                             (("Open", "Rectangular Marquee", "Inverse"), False), (("Open", "Select All"), False), ((), False)):
            with self.subTest(steps):
                self.assertIs(sides.patch({**pc, "history": steps}), drawn)
        self.assertIs(sides.patch({"selection": None, "history": ("Lasso",)}), False)


class TheBoxStays(unittest.TestCase):
    def test_as_long_as_it_is_offered(self):
        told = slim.ended("nothing", "box")
        memory = SimpleNamespace(told=told, key="doc")
        live = SimpleNamespace(_told=told, ws=SimpleNamespace(_select_seen=memory))
        waits = lambda key: canvas_live.LivePick._box_waits(live, {"documentKey": key})  # noqa: E731
        self.assertTrue(waits("doc"))
        self.assertFalse(waits("another"))
        memory.told = slim.ended("nothing", "box")  # a newer one
        self.assertFalse(waits("doc"))
        live._told = memory.told = slim.ended("nothing")
        self.assertFalse(waits("doc"))


class TheBackground(unittest.TestCase):
    """Asked for the background, the model gave shreds of it. So the thing in front of it is looked for."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.model = wevisone.WeVisOne(folder.name)
        self.mug = Image.new("L", (300, 200))
        self.mug.paste(255, (100, 50, 180, 150))
        self.asked, self.searched, self.answer = [], [], "<ref>Mug</ref><box><387><360><728><792></box>"

        def ask(_picture, question):
            self.asked.append(question)
            return self.answer

        def instances(_client, _name, _frame, query, *_more, **_kw):
            self.searched.append(query)
            return [self.mug] if "mug" in query else []

        for name, stand_in in (("_client", Mock()), ("_questions", Mock(return_value=(ask, None))), ("_instances", instances)):
            patched = patch.object(self.model, name, stand_in)
            patched.start()
            self.addCleanup(patched.stop)
        patched = patch.object(wevisone, "encoder", return_value="model")
        patched.start()
        self.addCleanup(patched.stop)

    def find(self, words):
        return self.model.mask(None, Image.new("RGB", (300, 200)), words, None, lambda *_: None, lambda: False)

    def test_it_is_everything_but_the_main_thing(self):
        found = self.find("the background")
        self.assertEqual((self.asked[0], self.searched), (wevisone.SUBJECT_QUESTION, ["the mug"]))
        self.assertEqual((found.getpixel((10, 10)), found.getpixel((140, 100))), (255, 0))
        self.assertEqual(self.model.around, "the mug")
        self.find("the mug")
        self.assertEqual(self.model.around, "")

    def test_where_the_thing_is_named_nothing_is_asked(self):
        found = self.find("everything except the mug")
        self.assertEqual((self.asked, self.searched), ([], ["the mug"]))
        self.assertEqual((found.getpixel((10, 10)), self.model.around), (255, "the mug"))

    def test_what_carries_it_goes_along(self):
        """With a volcano behind him Dylan's cat would have lost his skateboard, and the salmon its plate."""
        board, far, floor = (Image.new("L", (300, 200)) for _ in range(3))
        board.paste(255, (60, 148, 220, 170))
        far.paste(255, (240, 10, 290, 40))
        floor.paste(255, (0, 60, 300, 200))
        stands = "<ref>The image shows a mug in a skate park. The mug is sitting on a skateboard.</ref><box><145><668><866><896><OBJ></box>"

        def ask(_picture, question):
            self.asked.append(question)
            return self.answer if question == wevisone.SUBJECT_QUESTION else self.on

        def instances(_client, _name, _frame, query, *_more, **_kw):
            if "mug" in query:
                return [self.mug]
            if self.there is None:
                raise OSError("the computer has gone")
            return self.there

        with patch.object(self.model, "_questions", Mock(return_value=(ask, None))), patch.object(self.model, "_instances", instances):
            for case, self.on, self.there, around in (
                    ("it stands on one", stands, [board], "the mug and the skateboard"),
                    ("beside another one", stands, [far, board], "the mug and the skateboard"),
                    ("that is another one's", stands, [far], "the mug"),
                    ("that is half of the picture", stands, [floor], "the mug"),
                    ("a place, and no thing", stands.replace("a skateboard", "pavement"), [board], "the mug"),
                    ("none in the picture", stands.partition("<box>")[0] + "<box>none</box>", [board], "the mug"),
                    ("something goes wrong", stands, None, "the mug")):
                with self.subTest(case):
                    self.asked.clear()
                    found = self.find("the background")
                    self.assertEqual(self.asked, [wevisone.SUBJECT_QUESTION, wevisone.CARRIER_QUESTION.format(thing="the mug")])
                    self.assertEqual(self.model.around, around)
                    self.assertEqual((found.getpixel((140, 100)), found.getpixel((70, 160)), found.getpixel((265, 25))),
                                     (0, 0 if "board" in around else 255, 255))
            self.asked.clear()
            self.find("everything except the mug")
            self.assertEqual((self.asked, self.model.around), ([], "the mug"))  # who names it means just that

    def test_its_name_in_a_sentence(self):
        for name, said in (("Dog", "the dog"), ("TV", "the TV"), ("T-shirt", "the T-shirt"), ("white mug", "the white mug")):
            self.assertEqual(wevisone.the(name), said)

    def test_the_word_that_counts(self):
        box = "<box><145><668><866><896><OBJ></box>"
        for answer, found in ((f"<ref>an office. She is sitting on a black mesh office chair.</ref>{box}", ("black mesh office chair", "chair")),
                              (f"<ref>bench</ref>{box}", ("bench", "bench")), (f"<ref>beach_ball</ref>{box}", ("beach ball", "ball")),
                              (f"<ref>He is holding skis. The two are sitting on a sled.</ref>{box}", ("sled", "sled")),
                              (f"<ref>The bird is sitting on a branch of a tree.</ref>{box}", ("", "")),
                              (f"<ref>The object he is holding is a cell phone.</ref>{box}", ("", "")),
                              (f"<ref>The mug is sitting on a table.</ref>{box}", ("", "")), ("<ref>chair</ref><box>none</box>", ("", "")),
                              (f"<ref>The skateboard is sitting on stairs.</ref>{box}", ("", "")), ("", ("", ""))):
            with self.subTest(answer):
                self.assertEqual(wevisone.carrier(answer), found)

    def test_it_says_when_it_did_not_work(self):
        for self.answer in ("", "<ref>Background</ref>", "<ref>Cat</ref>"):
            with self.subTest(self.answer), self.assertRaises(NothingFound):
                self.find("the background")
        self.mug.paste(255, (0, 0, 300, 200))  # a picture of nothing but the thing
        self.answer = "<ref>Mug</ref>"
        with self.assertRaises(NothingFound):
            self.find("the background")

    def test_which_words_mean_it(self):
        for words, thing in (("the background", ""), ("Background.", ""), ("select the whole background", ""),
                             ("the background of the photo", ""), ("everything except the dog", "the dog"),
                             ("everything but the red cup", "the red cup"), ("the background behind the dog", "the dog"),
                             ("all except for the mug", "the mug"), ("everything around the couple", "the couple"),
                             ("the red cup", None), ("everything", None), ("the dog in the background", None),
                             ("the picture of a dog", None), ("all chairs except the blue one", None),
                             ("the picture behind the mug", None), ("the photo behind the vase", None),  # a framed one
                             ("the image outside the window", None), ("the picture without the frame", None),
                             ("the picture except the mug", "the mug"), ("everything behind the fence", "the fence"),
                             ("the background without the dog", "the dog"), ("all without hats", None),
                             ("everything except the background", None)):
            with self.subTest(words):
                self.assertEqual(surroundings(words), thing)


class Crumbs(unittest.TestCase):
    """A face lit up wherever a few crumbs of it lay on a car's grille."""

    def setUp(self):
        self.face = Image.new("L", (400, 300))
        self.face.paste(255, (40, 40, 140, 140))  # the face
        self.face.paste(255, (300, 200, 312, 212))  # a crumb: a seventieth of it
        self.face.paste(255, (200, 40, 230, 70))  # an ear apart from it: a eleventh
        self.whole = Image.new("L", (400, 300))
        self.whole.paste(255, (0, 0, 400, 300))

    def at(self, x, y, wrap=lambda one: one):
        return wevisone.steps([self.whole], [wrap(self.face)], (x / 400, y / 300))

    def test_the_pointer_does_not_find_a_part_by_them(self):
        for wrap in (Cut, lambda one: one):
            self.assertEqual(len(self.at(90, 90, wrap)), 2)
            self.assertEqual(len(self.at(215, 55, wrap)), 3)  # and by itself, as the smallest part
            self.assertEqual(len(self.at(306, 206, wrap)), 1)

    def test_the_part_lets_them_go(self):
        """Until 0.57 it kept them, and a click on a hose took a bit of the collar along (STRAY)."""
        found = self.at(90, 90, Cut)[1]
        self.assertEqual(found.getpixel((306, 206)), 0)
        self.assertGreater(found.getpixel((215, 55)), 250)  # the ear

    def test_beside_a_thin_part_still_counts(self):
        strap = Image.new("L", (1536, 1024))
        strap.paste(255, (200, 500, 900, 506))
        whole = Image.new("L", strap.size, 255)
        self.assertEqual(len(wevisone.steps([whole], [Cut(strap)], (500.5 / 1536, 508.5 / 1024))), 2)


class WhatHangsOnIt(unittest.TestCase):
    def setUp(self):
        with tempfile.TemporaryDirectory() as folder:
            self.model = wevisone.WeVisOne(folder)
        self.picture = Image.new("RGB", (300, 200), "blue")
        self.shoes, self.hose = self.mask(100, 100, 140, 120), self.mask(20, 110, 280, 118)
        self.whole = ImageChops.lighter(self.shoes, self.hose)
        self.asked = []

    @staticmethod
    def mask(*box):
        found = Image.new("L", (300, 200))
        found.paste(255, box)
        return found

    def name(self, said=(), places=None, people=(), told="<ref>people</ref><point>none</point>", error=None, picked=None):
        answers, places = iter((told, *said)), {**(places or {}), wevisone.PEOPLE: people}
        ask = lambda shown, _question: self.asked.append(shown) or next(answers)  # noqa: E731
        with (patch.object(self.model, "_courtesy_client", return_value=(Mock(), 6.0), side_effect=error),
              patch.object(wevisone, "encoder"),
              patch.object(self.model, "_questions", return_value=(ask, lambda _frame, words: places[words]))):
            return self.model.name_of(Mock(), self.picture, self.shoes, picked or self.whole, lambda: False)

    def test_somebody_who_stands_on_it(self):
        """They had their own shoes added to a garden hose, and Remove took their legs."""
        man, another = self.mask(90, 0, 150, 120), self.mask(200, 0, 260, 150)
        for told in ("<ref>people</ref><box><612><132><832><1000></box>", "<ref>people</ref><point><400><300></point>"):
            self.assertEqual(self.name(people=[another, man], told=told), wevisone.A_PERSON)
        # The bag of a person who was picked is no part of a person.
        self.assertEqual(self.name(["Bag"], {"the bag": [self.shoes]}, [man], told, picked=man), "the bag")
        # Asked for people it finds some also where there are none.
        self.assertEqual(self.name(["Boot"], {"the boot": [self.shoes]}, [man]), "the boot")

    def test_a_name_counts_only_where_the_model_finds_that_place_by_it(self):
        """Half-hidden shoes on dark grass: "blue jeans" it said, and "bird" once they were shown alone."""
        places = {"the blue jeans": [self.mask(100, 20, 140, 120)], "the bird": [], "the leash on the dog": [
            self.mask(200, 0, 260, 90), self.shoes]}
        self.assertEqual(self.name(["Blue jeans at lower right.", "<ref>Bird</ref>"], places), "")
        self.assertEqual(self.asked[2].getpixel((0, 0)), (128, 128, 128))  # the second time it is shown alone
        self.assertEqual(self.name(["", "The leash on the dog"], places), "the leash on the dog")
        self.assertEqual(self.name(["", ""]), "")

    def test_it_is_a_courtesy(self):
        self.assertEqual(self.name(error=OSError("busy")), "")
        with self.assertRaises(GenerationCancelled):
            self.name(error=GenerationCancelled("Esc"))


class SelectAll(unittest.TestCase):
    """Edit's "The whole photo"."""

    def test_it_is_known_to_be_everything(self):
        doc = {"name": "a.png", "width": 60, "height": 40, "revision": 3, "hasSelection": True,
               "selectionBounds": [0, 0, 60, 40], "activeLayer": 1}
        client = Mock()
        client.call.return_value = {"session": {"active": 0}, "document": doc}
        service = SimpleNamespace(_operation_lock=Mock(acquire=Mock(return_value=True)), busy=lambda: False, layers=[],
                                  client=client, bridge=SimpleNamespace(), lent=None)
        with patch.object(canvas_actions, "active", return_value=(0, doc)):
            canvas_actions.run_editor(service, "all", "key")
        client.run.assert_called_once_with("select.all")
        pc = {"document": {"name": "a.png", "width": 60, "height": 40}, "selection": [0, 0, 60, 40],
              "documentKey": service.bridge.selection_area[0]}
        self.assertTrue(all_selected(service.bridge, pc))
        later = {**pc, "documentKey": "after a Discard"}
        self.assertTrue(all_selected(service.bridge, later))
        self.assertFalse(all_selected(service.bridge, {**later, "document": {**pc["document"], "name": "b.png"}}))
        self.assertFalse(all_selected(service.bridge, {**later, "selection": [0, 0, 60, 39]}))
        part = Image.new("L", (60, 40), 255)
        part.paste(0, (20, 10, 40, 30))
        remember_area(service.bridge, 0, doc, part)  # the picture around a dog, measured
        self.assertFalse(all_selected(service.bridge, later))
        remember_area(service.bridge, 0, doc, Image.new("L", (60, 40), 255))
        self.assertTrue(all_selected(service.bridge, later))
        service.bridge.selection_area = service.bridge.selection_area[0], "67.0%"
        self.assertFalse(all_selected(service.bridge, pc))
        self.assertFalse(all_selected(service.bridge, {**pc, "selection": None}))

    def test_photocrafts_own_command_too(self):
        """Select, All in the menu: what somebody found who had looked for "Select All" in Roodini."""
        bridge, pc = SimpleNamespace(), {"document": {"name": "a.png", "width": 60, "height": 40}, "selection": [0, 0, 60, 40],
                                         "documentKey": "key"}
        for steps, known in ((("Open", "Select All"), True), (("Open", "Lasso", "Select Canvas"), True),  # as 0.25 calls it
                             (("Open", "Select All", "Generative Fill"), True),
                             (("Open", "Select All", "Deselect", "Inverse"), False), (("Open", "Inverse"), False), ((), False)):
            with self.subTest(steps):
                self.assertIs(all_selected(bridge, {**pc, "history": steps}), known)
        bridge.whole_of = ("a.png", 60, 40)  # and what was all of it once, turned around since, is not
        self.assertTrue(all_selected(bridge, pc))
        self.assertFalse(all_selected(bridge, {**pc, "history": ("Open", "Select All", "Lasso", "Inverse")}))
        # A plain backdrop reaches all four edges as well, and what these steps leave is never measured.
        for step in ("Magic Wand", "Color Range", "Similar", "Grow", "Focus Area", "Load Selection"):
            with self.subTest(step):
                self.assertFalse(all_selected(bridge, {**pc, "history": ("Open", "Select Canvas", step)}))
                self.assertFalse(all_selected(bridge, {**pc, "history": ("Open", "Select Canvas", "Deselect", step)}))

    def test_nothing_is_noted_of_no_selection(self):
        bridge = SimpleNamespace()
        remember_all(bridge, 0, {"hasSelection": False, "revision": 1})
        self.assertFalse(hasattr(bridge, "selection_area"))


if __name__ == "__main__":
    unittest.main()
