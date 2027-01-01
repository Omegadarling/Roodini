# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57: Hold for original after Keep (look_back, canvas_hold), and a cut-out as a step like a Keep. The real Service on a
stand-in PhotoCraft; no engine."""

import sys
import tempfile
import time
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT.parent / "gimp-roodini")]

import test_r1_bridgeio as bridgeio  # noqa: E402
import test_v53_pick_queue as queue  # noqa: E402
import test_v57_select as select  # noqa: E402
from PIL import Image  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_hold,
    canvas_save,
    canvas_say,
    canvas_select_bar,
    layer_scope,
    layer_steps,
    service,
    spot,
    ui,
)
from roodini_photocraft.after_keep import Saved  # noqa: E402
from roodini_photocraft.bridge import PCLayer  # noqa: E402
from roodini_photocraft.cloud_settings import PROVIDERS  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.howto import hint  # noqa: E402
from roodini_photocraft.look_back import due, plan  # noqa: E402
from roodini_photocraft.peek import NotHere  # noqa: E402
from roodini_photocraft.pick_queue import Pick  # noqa: E402

from roodini.geometry import Rect  # noqa: E402


def row(layer, name, visible=True, *children, kind="Pixel"):
    made = {"id": layer, "name": name, "visible": visible, "kind": "Group" if children else kind}
    return {**made, "children": list(children)} if children else made


PHOTO = row(1, "Background")
SERVICE = next(iter(PROVIDERS.values()))[0]


class ThePlan(unittest.TestCase):
    """What goes out of sight, and what comes back into it."""

    def test_all_of_roodinis_at_once_and_nothing_else(self):
        tree = [row(9, "Sale", kind="Type"), row(8, "Generative Fill: a hat · Qwen"), row(7, "Object Removal · LaMa", False),
                row(6, "My own"), row(5, "Work", True, row(4, f"Edit ({SERVICE})"), row(3, "Sketch")), row(2, "Object Removal"), PHOTO]
        self.assertEqual(plan(tree), ((8, 4, 2), ()))

    def test_a_folder_of_results_goes_as_one_and_a_hidden_folder_is_left_alone(self):
        tree = [row(5, "Generative Expand", True, row(4, "Generative Expand (1)"), row(3, "Generative Expand (2)", False)),
                row(9, "Drafts", False, row(8, "Object Removal")), PHOTO]
        self.assertEqual(plan(tree), ((5,), ()))

    def test_nothing_was_changed(self):
        for tree in ([PHOTO], [row(2, "Object Removal", False), PHOTO], [row(2, "Cut out by hand"), PHOTO], None, []):
            self.assertEqual(plan(tree), ((), ()))

    def test_a_picture_that_generate_made_is_the_original_of_its_edits(self):
        made = row(1, "Generate: a fox")
        self.assertEqual(plan([made]), ((), ()))
        self.assertEqual(plan([row(2, "Generative Fill: a hat"), made]), ((2,), ()))
        self.assertEqual(plan([row(2, "Generate: a fox"), PHOTO]), ((2,), ()), "put into a photo it is a change of that")

    def test_a_cut_out_has_hidden_the_photo(self):
        tree = [row(4, "Cut out"), row(3, "White background", kind="Fill"), row(5, "Notes", False), row(2, "Object Removal", False),
                row(1, "Background", False)]
        self.assertEqual(plan(tree, {4: (2, 1)}), ((4, 3), (1,)))
        again = [row(6, "Cut out"), row(4, "Cut out", False), row(3, "White background", False, kind="Fill"), *tree[2:]]
        self.assertEqual(plan(again, {4: (2, 1), 6: (4, 3)}), ((6,), (1,)), "one of a cut-out")
        self.assertEqual(plan(tree), ((4, 3), (1,)), "one of an earlier day: the lowest layer is the photo")


class WhatIsOwed(unittest.TestCase):
    """What has to be switched so that nothing is left of a look."""

    def test_what_the_look_has_hidden_comes_back_and_nothing_else(self):
        tree = [row(5, "Object Removal", False), row(4, "My own", False), row(3, "Generative Fill: a hat"), PHOTO]
        self.assertEqual(due(tree, {5: True, 3: True, 7: True}), ((5,), ()), "3 is on already, and 7 was undone")

    def test_the_photo_goes_out_of_sight_again_only_under_a_cut_out(self):
        held = [row(4, "Cut out", False), row(2, "Object Removal", False), PHOTO]
        self.assertEqual(due(held, {4: True, 1: False}, {4: (2, 1)}), ((4,), (1,)))
        self.assertEqual(due(held, {4: True, 1: False}), ((4,), (1,)), "one of an earlier day")
        self.assertEqual(due([row(2, "Object Removal"), PHOTO], {4: True, 1: False}, {4: (2, 1)}), ((), ()), "undone")
        inner = [row(4, "Cut out"), row(3, "White background"), row(2, "Object Removal", False), PHOTO]
        self.assertEqual(due(inner, {6: True, 1: False}, {4: (2, 1), 6: (4, 3)}), ((), (1,)), "the one before it hides the photo, too")


class PhotoCraft(select.PhotoCraft):
    """With the option that keeps eyes out of the History, and layers that say what they are called. An eye that is no step
    stays as it is through Undo and Redo, a layer that is not there cannot be switched, and there is a Redo: all as tried with
    PhotoCraft 0.25 (2026-12-31)."""

    option, modal = True, False
    whole = False  # which of two ways its Undo goes: the eyes stay as they are, or, where a step is a whole state of the
    # picture (Roodini's own are), they are as they were then, and Redo has them as they were at the Undo

    def sequence(self):
        return nullcontext()

    def view(self, doc):
        named = {r["id"]: r for r in doc.layers}
        found = super().view(doc)
        return {**found, "layers": [{**r, "name": named[r["id"]]["name"], "kind": named[r["id"]].get("kind", "Pixel")}
                                    for r in found["layers"]], "canRedo": bool(getattr(doc, "future", None))}

    def made(self, doc, name):
        doc.future = []
        super().made(doc, name)

    def step(self, name, doc=None):
        (doc or self.front()).future = []
        super().step(name, doc)

    def show(self, doc, state):
        super().show(doc, state)
        for r in doc.layers if not self.whole else ():
            r["visible"] = getattr(doc, "eyes", {}).get(r["id"], r.get("visible", True))

    def run(self, command, **params):
        if self.modal:
            raise ControlError("engine.execute: a modal dialog is open")
        doc = self.front()
        if command == "layer.setProps" and "visible" in params:
            layers = params.get("layers") or [params["layer"]]
            if not set(layers) <= {r["id"] for r in doc.layers}:
                raise ControlError("layer.setProps: no such layer")
            if not self.eyes_count:
                stored = {r["id"]: r.get("visible", True) for r in self.past(doc)[-1][0]}
                doc.eyes = {**getattr(doc, "eyes", {}), **dict.fromkeys(layers, params["visible"])}
                doc.eyes = {i: on for i, on in doc.eyes.items() if stored.get(i) is not on}
        if command == "history.undo":
            doc.future = [*getattr(doc, "future", []), (doc.history[-1], self.state(doc) if self.whole else self.past(doc)[-1])]
        if command == "history.redo":
            name, state = doc.future.pop()
            self.past(doc).append(state)
            doc.history.append(name)
            return self.show(doc, state)
        if command == "history.options":
            if layer_steps.OPTION in params:
                self.option = self.eyes_count = params[layer_steps.OPTION]
            return {layer_steps.OPTION: self.option}
        return super().run(command, **params)


class Rig(queue.Case):
    def setUp(self):
        with patch.object(queue, "PhotoCraft", PhotoCraft):
            super().setUp()
        self.look = self.svc.look_back
        self.cannot = Mock()
        self.svc.bridge.dialog_open = lambda: self.pc.modal

    def layer(self, name, visible=True):
        self.pc.past(self.picture)  # what an Undo of it goes back to
        self.picture.layers.insert(0, {"id": next(bridgeio.IDS), "name": name, "depth": 0, "visible": visible, "kind": "Pixel"})
        self.pc.step(name)

    def eyes(self):
        return {r["name"]: r.get("visible", True) for r in self.picture.layers}

    def follow(self):
        self.svc._follow_look(self.pc.call("ui.inspect"))
        self.wait()

    def wait(self):
        end = time.monotonic() + 10
        while self.look._working and time.monotonic() < end:
            time.sleep(0.005)
        self.assertFalse(self.look._working)

    def hold(self, on):
        self.look.want(on, self.cannot)
        self.wait()


class InThePhoto(Rig):
    def setUp(self):
        super().setUp()
        self.layer("Object Removal · LaMa")
        self.layer("Generative Fill: a hat · Qwen", visible=False)
        self.layer("Generative Fill: a scarf · Qwen")
        self.before, self.history = self.eyes(), list(self.picture.history)
        self.follow()

    def test_all_changes_go_and_come_back_exactly(self):
        self.assertTrue(self.look.possible())
        self.hold(True)
        self.assertEqual([name for name, on in self.eyes().items() if on], ["Background"])
        self.follow()
        self.assertTrue(self.look.possible(), "the button must not go while it is held")
        self.assertEqual([name for name, on in self.eyes().items() if on], ["Background"], "a look of the watcher changes nothing")
        self.hold(False)
        self.assertEqual((self.eyes(), self.picture.history, self.pc.option, self.look.hidden),
                         (self.before, self.history, True, None))
        self.cannot.assert_not_called()

    def test_compare_reads_the_photo_as_it_was_from_its_own_file(self):
        """From the second change of a photo on: what the run has read is not the original any more (canvas_results.FIRST)."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path, bridge = Path(folder.name) / "wall.png", self.svc.bridge
        known = self.svc.pictures.look(self.pc.call("ui.inspect"))
        Image.new("RGB", (40, 30), (0, 200, 0)).save(path)
        read = Image.new("RGBA", (40, 30), (9, 9, 9, 255))
        review = spot.Review.build(read, (0, 0), [PCLayer(99, "Object Removal", Rect(1, 1, 5, 5), Image.new("RGBA", (5, 5), "red").tobytes())])
        self.svc.layers, self.svc.last_keep = [SimpleNamespace(id=99)], None
        image = bridge.active_image()
        image.source = read, (0, 0)

        def found():
            known.photo = path  # the file it was opened from
            made = self.svc._at_first(image, review)
            first = made.beginning()
            return made.later, None if first is None else first.picture(None, (0, 0, 40, 30), (40, 30)).getpixel((9, 9))

        self.assertEqual(found(), (True, (0, 200, 0)))
        path = path.replace(path.with_suffix(".tif"))
        self.assertEqual(found(), (True, None), "a file with layers may have some of Roodini's in it")
        path = path.replace(path.with_suffix(".png"))
        Image.new("RGB", (41, 30)).save(path)
        self.assertEqual(found(), (True, None), "the picture has been made larger since")
        Image.new("RGB", (40, 30)).save(path)
        known.works()
        self.assertEqual(found(), (True, (0, 0, 0)))
        Image.new("RGB", (40, 30), "red").save(path)
        self.assertEqual(found(), (True, None), "PhotoCraft has written the changes into it")
        for layer in [layer for layer in self.picture.layers if layer_scope.is_result(layer)]:
            layer["visible"] = False
        self.assertEqual(found(), (False, None), "nothing of Roodini's shows: this is the first change")

    def test_not_where_nothing_was_changed(self):
        for layer in self.picture.layers[:-1]:
            layer["visible"] = False
        self.follow()
        self.assertFalse(self.look.possible())
        self.hold(True)
        self.cannot.assert_called_once_with()

    def test_a_dialog_in_the_way_delays_it_and_it_comes_back_at_a_later_look(self):
        self.hold(True)
        self.pc.modal = True
        self.hold(False)
        self.assertFalse(self.eyes()["Object Removal · LaMa"])
        self.pc.modal = False
        self.follow()
        self.assertEqual(self.eyes(), self.before)

    def elsewhere(self):
        """Let go when another picture has come to the front."""
        self.hold(True)
        self.pc.add(bridgeio.Doc("other.png", Image.new("RGBA", queue.CANVAS), path="C:/art/other.png"))
        self.pc.active = 1
        self.hold(False)
        self.follow()

    def job(self, seen):
        """A run that looks at the picture: what it would work on, and what it says."""
        self.svc._job_app = self.svc.app
        with patch.object(self.svc.bridge, "active_image", side_effect=lambda: seen.append(self.eyes())):
            self.svc._job("fill", {"prompt": "x"})
        return self.svc.state.snapshot()["message"]

    def test_so_does_another_picture_in_front(self):
        self.elsewhere()
        self.assertNotEqual(self.eyes(), self.before)
        self.pc.active = 0
        self.follow()
        self.assertEqual((self.eyes(), self.look.owed), (self.before, {}))

    def test_meanwhile_the_other_picture_can_be_worked_in(self):
        """Every Remove there was refused with "Close the PhotoCraft dialog first", and no dialog was open."""
        self.elsewhere()
        self.assertFalse(self.look.possible(), "nothing of Roodini's is in this one")
        self.assertIsNotNone(self.svc._picture(lambda: False, read=True)[0], "Select's light")
        self.assertEqual(self.job([]), service.NO_PICTURE)
        with patch.object(self.svc.bridge, "read_whole", return_value=Image.new("RGB", queue.CANVAS)):
            self.assertEqual(self.svc.read_picture().name, "other.png")
        self.assertNotEqual(self.eyes(), self.before)
        self.pc.active = 0
        with patch.object(self.svc, "busy", return_value=True):  # a job goes on in the other one
            self.follow()
        self.assertEqual(self.eyes(), self.before)

    def test_a_file_of_the_first_picture_has_the_changes_also_from_the_other(self):
        """The card has read it, and Save is pressed when another one is in front."""
        with patch.object(self.svc.bridge, "read_whole", side_effect=lambda _image: Image.new("RGB", queue.CANVAS)):
            ready = self.svc.read_picture()
        self.elsewhere()
        seen = []
        with patch.object(self.svc.bridge, "read_whole",
                          side_effect=lambda _image: seen.append((self.pc.active, self.eyes())) or Image.new("RGB", queue.CANVAS)):
            again = self.svc.read_picture(ready)
        self.assertEqual((seen, self.pc.active), ([(0, self.before)], 1))
        self.assertEqual(again.steps, ready.steps)

    def test_a_job_that_waited_for_the_engine_reads_the_picture_that_is_in_front_then(self):
        self.elsewhere()

        def ready_at_last():
            self.pc.active = 0

        self.svc._warm, seen = SimpleNamespace(is_alive=lambda: True, join=ready_at_last), []
        self.job(seen)
        self.assertEqual(seen[-1], self.before)

    def test_an_undo_while_it_is_held(self):
        """The layer is gone. PhotoCraft was asked for ever to switch it, and Remove and Save a picture… were refused."""
        self.undone_while_held()

    def test_an_undo_to_a_whole_state_while_it_is_held(self):
        self.pc.whole = True
        self.undone_while_held()

    def undone_while_held(self):
        self.hold(True)
        self.pc.run("history.undo")
        self.hold(False)
        self.assertEqual((self.eyes(), self.look.hidden),
                         ({"Object Removal · LaMa": True, "Generative Fill: a hat · Qwen": False, "Background": True}, None))
        seen = []
        self.assertEqual((self.job(seen), len(seen)), (service.NO_PICTURE, 1))
        self.pc.run("history.redo")
        self.assertEqual((self.eyes()["Generative Fill: a scarf · Qwen"], self.eyes()["Object Removal · LaMa"]), (False, not self.pc.whole),
                         "as PhotoCraft brings it back")
        self.follow()
        self.assertEqual((self.eyes(), self.look.owed), (self.before, {}))

    def test_an_undo_of_all_there_was(self):
        for _ in range(2):
            self.pc.run("history.undo")
        self.follow()
        self.hold(True)
        self.pc.run("history.undo")
        self.hold(False)
        self.follow()
        self.assertEqual((self.eyes(), self.look.hidden, self.look.possible()), ({"Background": True}, None, False))
        self.pc.step("Brush Tool")
        self.follow()
        self.assertEqual(self.look.owed, {}, "no Redo brings it back any more")

    def test_what_photocraft_does_not_switch_back_is_said_as_it_is(self):
        self.hold(True)
        with patch.object(self.look, "_set", side_effect=NotHere("PhotoCraft did not switch the layers")):
            self.assertEqual(self.job([]), service.STILL_OFF)
        self.pc.modal = True
        self.assertEqual(self.job([]), service.DIALOG_FIRST)

    def test_a_picture_that_was_closed_meanwhile_is_forgotten(self):
        self.hold(True)
        self.pc.add(bridgeio.Doc("other.png", Image.new("RGBA", queue.CANVAS), path="C:/art/other.png"))
        self.look.wanted = False
        del self.pc.docs[0]
        self.pc.active = 0
        self.follow()
        self.assertIsNone(self.look.hidden)

    def test_what_the_person_has_switched_meanwhile_stays_so(self):
        self.hold(True)
        row = next(r for r in self.picture.layers if r["name"].startswith("Object Removal"))
        row["visible"] = True
        self.hold(False)
        self.assertEqual(self.eyes(), self.before)

    def test_a_photocraft_that_would_write_it_down_is_left_alone(self):
        with patch.object(layer_steps, "keep_out", return_value=None):
            self.hold(True)
        self.cannot.assert_called_once_with()
        self.assertEqual((self.eyes(), self.picture.history), (self.before, self.history))

    def test_stopped_halfway_all_of_it_comes_back(self):
        real = self.pc.run

        def refuse(command, **params):
            made = real(command, **params)
            if command == "layer.setProps" and not params["visible"]:
                raise ControlError("the line is gone")
            return made

        with patch.object(self.pc, "run", refuse):
            self.hold(True)
        self.cannot.assert_called_once_with()
        self.follow()
        self.assertEqual(self.eyes(), self.before)

    def test_whoever_reads_the_picture_reads_the_changes(self):
        """Let go and pressed at once: a pick, a save or a run must not work on the original."""
        self.hold(True)
        with (patch.object(self.svc.bridge, "read_whole", side_effect=lambda _image: self.eyes()) as read,
              patch("roodini_photocraft.save_picture.see_through", return_value=False)):
            self.assertEqual(self.svc.read_picture().image, self.before)
        read.assert_called_once()
        self.hold(True)
        self.click()
        self.over()
        self.assertEqual(self.eyes(), self.before)
        self.hold(True)
        seen = []
        self.svc._job_app = self.svc.app
        with patch.object(self.svc.bridge, "active_image", side_effect=lambda: seen.append(self.eyes())):
            self.svc._job("fill", {"prompt": "x"})
        self.assertEqual(seen[:1], [self.before])
        self.hold(True)
        self.svc.leave_view()  # Roodini closes
        self.assertEqual(self.eyes(), self.before)
        self.elsewhere()
        self.pc.active = 0  # and closes before the watcher has looked
        self.svc.leave_view()
        self.assertEqual(self.eyes(), self.before)

    def test_the_light_waits_until_it_is_over(self):
        self.hold(True)
        asked = []

        def cancel():
            asked.append(1)
            return len(asked) > 2

        with self.assertRaises(queue.GenerationCancelled):
            self.svc._picture(cancel, read=True)
        self.hold(False)
        self.assertIsNotNone(self.svc._picture(lambda: False, read=True)[0])


class ACutOut(Rig):
    """A step like a Keep: hannah read "Saved: Biscuit edited.jpg" under it, of the picture before."""

    def setUp(self):
        super().setUp()
        self.layer("Object Removal · LaMa")
        self.svc._note_keep(self.svc.bridge.active_image(), [SimpleNamespace(id=self.picture.layers[0]["id"])])
        self.kept = self.svc.last_keep
        self.ws.width, self.ws.slim, self.ws.live, self.ws.panel = 1500, lambda: True, None, Mock()
        self.ws.bar.prefs = {}
        sample = patch.object(canvas_save.guide_card, "tour_is_due", return_value=False)
        sample.start()
        self.addCleanup(sample.stop)
        self.click()
        self.over()

    def do(self, action):
        self.picks.add(Pick(action))
        self.over()
        self.follow()

    def line(self, mode="fill"):
        self.ws.mode = mode
        told = canvas_save.now(self.ws, self.ws.told)
        return (told["text"], told["actions"]) if told else None

    def test_it_has_the_line_of_a_keep(self):
        canvas_save.kept(self.ws, taken=2)
        self.do("cut")
        unsaved = "Your photo file is as it was. The new version is not saved yet."
        # No "Bring back the others": a removal's patch would float on nothing beside the cut-out.
        self.assertEqual(self.line(), (f"Cut out, on a layer of its own. The rest is hidden, nothing is lost. {unsaved}", ("save", "hold", "undo")))
        self.assertEqual(self.line("select"), (unsaved, ("save", "hold")), "Select's slim bar has said the rest, and has its own Undo")
        self.assertEqual(self.svc.last_keep.kept, self.kept.results, "Bring back still knows which one was kept")
        self.hold(True)
        self.assertEqual(self.eyes(), {"Cut out": False, "Object Removal · LaMa": False, "Background": True})
        self.hold(False)
        self.assertEqual(self.eyes(), {"Cut out": True, "Object Removal · LaMa": False, "Background": False})

    def test_its_undo_takes_back_the_cut_out_and_nothing_else(self):
        self.do("white")
        self.assertEqual(self.line()[1], ("save", "soft", "hold", "undo"))
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        line = canvas_say.Line(tk.Frame(root), self.ws)
        self.ws.mode = "fill"
        with patch.object(canvas_hold, "Hold"):
            line.show(canvas_save.now(self.ws, self.ws.told))
        with patch.object(canvas_select_bar, "take_back") as back:
            line.buttons["undo"].invoke()
        back.assert_called_once_with(self.ws)
        self.pc.step("Brush Tool")
        self.over()
        self.follow()
        self.assertEqual(self.line()[1], ("save", "hold"), "it would take back the stroke")

    def test_an_undo_while_the_original_is_held_leaves_the_photo(self):
        self.undone_while_held()

    def test_and_so_does_one_to_a_whole_state(self):
        self.pc.whole = True
        self.undone_while_held()

    def undone_while_held(self):
        self.do("cut")
        cut = self.eyes()
        self.hold(True)
        self.pc.run("history.undo")
        self.hold(False)
        self.assertEqual(self.eyes(), {"Object Removal · LaMa": True, "Background": True})
        self.pc.run("history.redo")
        self.follow()
        self.assertEqual(self.eyes(), cut)

    def test_an_undo_is_seen_in_a_photo_opened_through_the_file_window_too(self):
        """Only then PhotoCraft names its file, on Windows with backslashes: "The background is white now" stayed under the old photo."""
        self.svc.last_keep, self.ws.told, self.picture.path = None, None, "C:\\Photos\\photo.png"
        self.do("white")
        self.assertIn("white", self.line()[0])
        self.pc.run("history.undo")
        self.follow()
        self.assertIsNone(self.line())

    def test_an_undo_brings_the_line_before_it_back(self):
        canvas_save.kept(self.ws, taken=2)
        self.follow()
        before = self.line()
        self.assertIn("others", before[1])
        self.do("white")
        self.assertIn("on white", self.line()[0])
        self.pc.run("history.undo")
        self.follow()
        self.assertEqual(self.line(), before)

    def test_what_was_saved_before_it_is_not_said_any_more(self):
        self.svc.last_save = Saved("photo.png", tuple(self.picture.history))
        self.ws.told = {**canvas_say.told("Saved: photo edited.jpg.", actions=("folder",), tool=canvas_say.EVERY,
                                          document="photo.png"), "said_at": 0.0, "file": self.svc.last_save, "keep": None}
        self.pc.step("Rectangular Marquee")
        self.follow()
        self.assertEqual(self.line()[0], "Saved: photo edited.jpg.", "a selection changes nothing")
        self.pc.step("Brush Tool")
        self.follow()
        self.assertIsNone(self.line())
        self.pc.run("history.undo")
        self.follow()
        self.assertEqual(self.line()[0], "Saved: photo edited.jpg.")
        self.do("cut")
        self.assertEqual(self.line()[1], ("save", "hold", "undo"))


class TheButton(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(self.root.destroy)
        self.look = Mock()
        self.tether = Mock(available=True)
        self.tether.front.return_value = "roodini"
        self.tether.down.side_effect = lambda *keys: 0x01 in keys
        bar = SimpleNamespace(service=SimpleNamespace(look_back=self.look), tether=self.tether, call_soon=lambda fn: fn())
        self.ws = SimpleNamespace(bar=bar, holding=None, notice=Mock())
        self.button = tk.Button(self.root, text="Hold for original")
        self.button.pack()
        self.hold = canvas_hold.Hold(self.ws, self.button)
        self.root.update()

    def wanted(self):
        return [call.args[0] for call in self.look.want.call_args_list]

    def pass_time(self, ms=canvas_hold.EVERY * 4):
        over = tk.BooleanVar(self.root)
        self.root.after(ms, over.set, True)
        self.root.wait_variable(over)

    def press(self, num=1):
        """As Tk brings it: without a desktop it brings no made-up press."""
        return self.hold.press(SimpleNamespace(num=num))

    def test_with_the_mouse_and_with_the_space_bar(self):
        self.assertTrue({"<Button-1>", "<ButtonRelease-1>", "<Key-space>", "<KeyRelease-space>", "<Key-Return>", "<KeyRelease-Return>",
                         "<Key-KP_Enter>", "<KeyRelease-KP_Enter>", "<Key-Escape>", "<Unmap>", "<Destroy>", "<FocusOut>"}
                        <= set(self.button.bind()), self.button.bind())
        for num in (1, "??"):  # Tk's own words for the button of a key's event
            self.look.reset_mock()
            self.assertEqual((self.press(num), self.press(num)), ("break", "break"))  # a key that is held repeats itself
            self.assertIs(self.ws.holding, self.hold)
            self.pass_time()
            self.assertEqual(self.wanted(), [True], num)
            self.hold._keys_gone(None)  # another control gets the keyboard: the space bar's release goes there
            self.assertEqual(self.ws.holding is None, num != 1)
            self.assertEqual(self.hold.release(None), "break")
            self.assertEqual((self.wanted(), self.ws.holding), ([True, False], None))

    def test_a_key_that_repeats_itself_does_not_let_go(self):
        """On Linux and macOS a release comes before every repeated press."""
        for key in canvas_hold.KEYS:
            with self.subTest(key), patch.object(canvas_hold, "REPEATS", 300):  # a busy computer comes to it late
                self.look.reset_mock()
                ui.enter_is_up(self.root)
                event = SimpleNamespace(num="??", keysym=key)
                self.hold.press(event)
                for _ in range(5):
                    self.hold._key_up(event)
                    self.root.update()
                    self.hold.press(event)
                self.pass_time(400)
                self.assertEqual((self.wanted(), self.ws.holding), ([True], self.hold))
                self.hold._key_up(event)
                self.pass_time(400)
                self.assertEqual((self.wanted(), self.ws.holding), ([True, False], None))

    def test_enter_that_is_still_down_has_pressed_something_else(self):
        self.assertTrue(ui.enter_counts(self.root))
        event = SimpleNamespace(num="??", keysym="Return")
        self.hold.press(event)
        self.assertEqual(self.wanted(), [])
        ui.enter_is_up(self.root)
        self.hold.press(event)
        self.assertEqual(self.wanted(), [True])
        self.assertIn("space bar or Enter", hint("do.hold"))

    def test_whatever_ends_it_the_picture_comes_back(self):
        def elsewhere():
            self.tether.front.return_value = ""

        def lost():
            self.tether.down.side_effect = lambda *keys: False

        def esc():
            self.tether.down.side_effect = lambda *keys: True

        def put_away():
            self.button.winfo_viewable = lambda: False

        for end in (elsewhere, lost, esc, put_away, self.hold.escape, self.button.destroy):
            with self.subTest(end.__name__):
                self.tether.front.return_value = "photocraft"
                self.tether.down.side_effect = lambda *keys: 0x01 in keys
                self.look.reset_mock()
                self.button.winfo_viewable = lambda: True
                self.press()
                end()
                self.pass_time()
                self.assertEqual((self.wanted(), self.ws.holding), ([True, False], None))
        self.assertIsNone(self.hold.escape(), "while nothing is held Esc means what it means everywhere")

    def test_where_it_cannot_be_shown_it_says_so(self):
        self.press()
        self.look.want.call_args.args[1]()
        self.assertEqual(self.wanted(), [True, False])
        self.ws.notice.assert_called_once_with(canvas_hold.NOT_NOW)


del queue.Case  # its own module runs it


if __name__ == "__main__":
    unittest.main()
