# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""How much is selected, measured by itself a moment after the last stroke (measure.Measure), and kept as long as the
selection is the same (selection_advice.area_label). PhotoCraft's answers are those of 0.25. No window, no network."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

from roodini_photocraft import measure, menu, selection  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.measure import ACTIONS, FORGET, RECORD, Measure  # noqa: E402
from roodini_photocraft.selection import key_for  # noqa: E402
from roodini_photocraft.selection_advice import AFRESH, SELECTING, area_label, remember_area, selected_by, share_label  # noqa: E402


class PhotoCraft:
    def __init__(self):
        self.document = {"name": "Lake.jpg", "revision": 2, "width": 1000, "height": 800, "hasSelection": True,
                         "selectionBounds": [100, 100, 400, 300], "activeLayer": 1, "history": ["Open", "Selection Brush"]}
        self.dialogs, self.pieces, self.pixels, self.answers, self.log, self.asked = [], 1, 24000, "Lake.jpg", [], []
        self.recording = None  # the Action that is being recorded

    def call(self, method, **_params):
        self.asked.append(method)
        return {"session": {"active": 0}, "document": dict(self.document), "dialogs": self.dialogs}

    def run(self, command, **params):
        self.asked.append(command)
        if command == FORGET:
            self.log = [row for row in self.log if row["id"] not in params["rows"]]
            return {"deleted": len(params["rows"])}
        if command == ACTIONS:
            return {"actions": [], "sets": [], "recording": self.recording, "toolRecording": False}
        assert (command, params) == (RECORD, {"source": "selection"})
        first = len(self.log) + 7
        # The area follows the picture's measurement scale (here 2 pixels are 1 mm); the histogram counts pixels.
        rows = [{"id": first + i, "values": {"document": self.answers, "count": self.pieces, "area": self.pixels / 4,
                                             "histogram": [[self.pixels - 10, 10], [self.pixels, 0]]}}
                for i in range(1 + (self.pieces if self.pieces > 1 else 0))]
        self.log += rows
        return {"rows": rows, "source": "selection"}

    def step(self, name, **changes):
        """A step of its History."""
        self.document = {**self.document, **changes, "revision": self.document["revision"] + 1,
                         "history": [*self.document["history"], name]}

    def undo(self):
        """Its last step is gone from the History, and the revision goes on."""
        self.document = {**self.document, "revision": self.document["revision"] + 1, "history": self.document["history"][:-1]}

    def seen(self):
        doc = self.document
        return {"connected": True, "document": {"index": 0, "name": doc["name"], "width": doc["width"], "height": doc["height"]},
                "selection": doc["selectionBounds"] if doc["hasSelection"] else None, "documentKey": key_for(0, doc),
                "selectedBy": selected_by(doc["history"]) if doc["hasSelection"] else (), "revision": doc["revision"]}


class Thread:
    def __init__(self, target=None, args=(), **_named):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


class Measuring(unittest.TestCase):
    def setUp(self):
        self.editor, self.hand, self.now = PhotoCraft(), False, 100.0
        self.bridge = SimpleNamespace()
        lock = Mock()
        lock.locked.return_value = False
        self.service = SimpleNamespace(client=self.editor, bridge=self.bridge, _operation_lock=lock)
        bar = SimpleNamespace(service=self.service, call_soon=lambda fn, *args: fn(*args),
                              tether=SimpleNamespace(available=True, down=lambda *_codes: self.hand))
        self.ws = SimpleNamespace(bar=bar, sync=Mock())
        self.measure = Measure(self.ws)
        for thing in (patch.object(measure, "threading", SimpleNamespace(Thread=Thread)),
                      patch.object(measure, "time", SimpleNamespace(monotonic=lambda: self.now))):
            thing.start()
            self.addCleanup(thing.stop)

    def wait(self, seconds, calm=True):
        for _ in range(round(seconds / 0.25)):
            self.measure.look(self.editor.seen(), calm)
            self.now += 0.25
        self.measure.look(self.editor.seen(), calm)
        return self.editor.asked.count(RECORD)

    def label(self):
        return area_label(self.bridge, self.editor.seen())

    def test_half_a_second_after_the_last_stroke(self):
        self.assertEqual(self.wait(0.25), 0)
        self.assertEqual(self.label(), "")
        self.assertEqual(self.wait(0.5), 1)
        self.assertEqual(self.label(), "3.0%")  # 24,000 of 800,000 pixels; its rectangle is 15 %
        self.ws.sync.assert_called()
        self.assertEqual(self.editor.log, [])  # nothing is left in the artist's Measurement Log
        self.assertEqual(self.wait(5), 1)  # once
        self.editor.log = [{"id": 1, "values": {}}]
        self.editor.step("Selection Brush", selectionBounds=[100, 100, 500, 300])
        self.assertEqual(self.label(), "")
        self.assertEqual(self.wait(1), 2)
        self.assertEqual(self.editor.log, [{"id": 1, "values": {}}])  # nor is anything of theirs taken out

    def test_never_during_a_stroke_or_a_run(self):
        self.hand = True
        self.assertEqual(self.wait(3), 0)
        self.hand = False
        self.assertEqual(self.wait(0.25), 0)  # the pause counts from where the hand let go
        self.assertEqual(self.wait(3, calm=False), 0)
        self.service._operation_lock.locked.return_value = True
        self.assertEqual(self.wait(3), 0)
        self.assertEqual(self.editor.asked, [])
        self.service._operation_lock.locked.return_value = False
        self.assertEqual(self.wait(0.25), 1)
        self.service._operation_lock.acquire.assert_not_called()  # else a Remove pressed now would be refused

    def test_a_large_selection_waits_longer(self):
        self.editor.document.update(width=6000, height=4000, selectionBounds=[0, 0, 5000, 3000])  # 15 MP: 0.7 s of PhotoCraft's time
        self.assertEqual(self.wait(1.5), 0)
        self.assertEqual(self.wait(0.75), 1)
        self.assertLessEqual(measure.LONGEST, 3)

    def test_where_the_mouse_is_not_known_the_pause_is_longer(self):
        self.ws.bar.tether.available = False
        self.assertEqual(self.wait(1), 0)
        self.assertEqual(self.wait(1), 1)

    def test_the_figure_stays_as_long_as_the_selection_does(self):
        self.wait(1)
        self.editor.step("Duplicate Layer", activeLayer=5)
        self.assertEqual(self.label(), "3.0%")
        self.editor.step("Delete Layer", activeLayer=1)  # after a run and Discard
        self.assertEqual(self.label(), "3.0%")
        self.editor.pixels = 12000  # painted away inside those bounds
        self.editor.step("Selection Brush")
        self.assertEqual(self.label(), "")
        self.wait(1)
        self.assertEqual(self.label(), "1.5%")
        self.editor.document["name"] = "Other.jpg"
        self.assertEqual(self.label(), "")
        self.editor.document.update(name="Lake.jpg", hasSelection=False)
        self.assertEqual(self.label(), "")

    def test_what_the_magic_wand_takes_out_leaves_no_figure_behind(self):
        """It leaves the bounds as they were and is not measured: "Selected: 100.0% of the picture" stood there for good, with the
        water taken out."""
        self.editor.pixels = 800_000
        self.editor.step("Select Canvas", selectionBounds=[0, 0, 1000, 800])
        self.wait(1)
        self.assertEqual(self.label(), "100.0%")
        for step in ("Magic Wand", "Color Range", "Similar", "Grow", "Focus Area"):
            with self.subTest(step):
                self.editor.step(step)
                self.assertEqual(self.wait(3), 1)
                self.assertEqual(self.label(), "")
                self.editor.undo()
                self.assertEqual(self.editor.document["history"][-1], "Select Canvas")
        self.measure.look(self.editor.seen(), True)
        self.wait(3)
        self.assertEqual(self.label(), "100.0%")  # it is all of it again, and measured again

    def test_another_selection_that_only_looks_the_same(self):
        """A run has read what the wand had left; that step is undone, and the wand takes out something else."""
        self.editor.step("Select Canvas", selectionBounds=[0, 0, 1000, 800])
        self.editor.step("Magic Wand")
        mask = Image.new("L", (1000, 800), 255)
        mask.paste(0, (0, 0, 1000, 200))
        remember_area(self.bridge, 0, self.editor.document, mask)
        self.measure.look(self.editor.seen(), True)
        self.assertEqual(self.label(), "75.0%")
        before = self.editor.seen()
        self.editor.step("Duplicate Layer", activeLayer=7)  # its run, and Discard
        self.measure.look(dict(self.editor.seen(), selectedBy=(), selection=None), False)
        self.editor.step("Delete Layer", activeLayer=1)
        self.measure.look(self.editor.seen(), True)
        self.assertEqual(self.label(), "75.0%")
        self.editor.undo()
        self.editor.undo()
        self.editor.undo()
        self.measure.look(self.editor.seen(), True)
        self.editor.step("Magic Wand")
        self.assertEqual(self.wait(3), 0)
        self.assertEqual(self.label(), "")
        # An older look at the picture than the one the figure is from takes nothing away.
        remember_area(self.bridge, 0, self.editor.document, mask)
        self.measure.look(dict(before, selectedBy=("Lasso",)), True)
        self.assertEqual(self.label(), "75.0%")

    def test_nothing_is_written_into_an_action_that_is_being_recorded(self):
        self.editor.recording = "mine"
        self.assertEqual(self.wait(5), 0)
        self.assertNotIn(FORGET, self.editor.asked)
        self.assertEqual(self.label(), "")
        self.assertLessEqual(self.editor.asked.count(ACTIONS), 4)  # asked now and then, not at every look
        self.editor.recording = None
        self.assertEqual(self.wait(2), 1)
        self.assertEqual(self.label(), "3.0%")

    def test_the_steps_that_select(self):
        self.assertEqual(selected_by(["Open", "Selection Brush", "Duplicate Layer", "Lasso"]), ("Open", "Selection Brush", "Lasso"))
        self.assertEqual(selected_by(["Open", "Lasso", "Deselect", "Brush", "Lasso"]), ("Deselect", "Lasso"))
        self.assertEqual(selected_by(None), ())
        # The names that Select goes by when it asks whether a picture is as it was.
        self.assertLessEqual(selection.MASK_ONLY_EDITS - {"Save Selection"}, SELECTING | set(AFRESH))
        # And those of PhotoCraft 0.25.
        self.assertLessEqual({"Feather", "Smooth", "Border", "Free Transform Selection", "Select Canvas"}, SELECTING | set(AFRESH))

    def test_the_watcher_tells_them(self):
        editor = self.editor
        editor.step("Lasso")
        reply = editor.call("ui.inspect")
        reply["session"]["documents"] = [{"index": 0, "name": "Lake.jpg", "width": 1000, "height": 800, "revision": 3}]
        watcher = menu.Watcher(SimpleNamespace(call=lambda _method: reply), Mock())
        watcher.poll()
        self.assertEqual(watcher.snapshot()["selectedBy"], ("Open", "Selection Brush", "Lasso"))
        self.assertEqual(watcher.snapshot()["revision"], 3)

    def test_a_dialog_or_another_picture_in_that_moment(self):
        self.editor.dialogs = [{"id": 1}]
        self.assertEqual(self.wait(1), 0)
        self.editor.dialogs = []
        self.assertEqual(self.wait(2), 1)
        self.editor.step("Selection Brush", selectionBounds=[1, 1, 9, 9])
        self.editor.answers = "Roodini export"  # a helper copy came to the front between the two questions
        self.wait(1)
        self.assertEqual((self.label(), self.editor.log), ("", []))

    def test_a_selection_of_crumbs_is_left_alone(self):
        """PhotoCraft's answer has a row for every piece: for thousands of them it takes seconds."""
        self.editor.step("Magic Wand")
        self.assertEqual(self.wait(3), 0)
        self.editor.step("Deselect")
        self.editor.step("Lasso")
        self.assertEqual(self.wait(3), 1)
        self.editor.step("Load Selection", selectionBounds=[5, 5, 50, 50])
        self.assertEqual(self.wait(3), 2)  # as Roodini's Select does, in a picture whose selection it knew
        other = Measure(self.ws)
        self.measure, self.editor.asked = other, []
        self.bridge.selection_area = None
        self.assertEqual(self.wait(3), 0)
        self.editor.step("Deselect")
        self.editor.step("Selection Brush")
        self.editor.pieces = measure.PIECES + 1
        self.assertEqual(self.wait(3), 1)
        self.assertEqual(self.editor.log, [])
        self.editor.step("Selection Brush", selectionBounds=[5, 5, 60, 50])
        self.assertEqual(self.wait(3), 1)  # not again, whatever is added to it
        self.assertEqual(self.label(), "")
        # But that is this selection's matter alone: another picture, or another selection here, is measured.
        self.editor.pieces = 1
        crumbled = self.editor.document
        self.editor.document = dict(crumbled, name="Other.jpg", history=["Open", "Lasso"])
        self.editor.answers = "Other.jpg"
        self.assertEqual(self.wait(3), 2)
        self.editor.document, self.editor.answers = crumbled, "Lake.jpg"
        self.assertEqual(self.wait(3), 2)
        self.editor.step("Deselect", hasSelection=False)
        self.wait(0.5)
        self.editor.step("Selection Brush", hasSelection=True)
        self.assertEqual(self.wait(3), 3)
        self.assertEqual(self.label(), "3.0%")

    def test_a_pick_is_measured_again_after_a_look_at_another_picture(self):
        """There is one figure for all pictures. Back in the first one it stood "Selected" without any, for good."""
        def pick(share):
            self.editor.step("Load Selection")
            mask = Image.new("L", (1000, 800))
            mask.paste(255, (0, 0, 1000, share * 8))
            remember_area(self.bridge, 0, self.editor.document, mask)
            self.wait(1)

        pick(10)
        self.assertEqual(self.label(), "10.0%")
        first = self.editor.document
        self.editor.document = dict(first, name="Other.jpg", history=["Open"])
        pick(20)
        self.assertEqual(self.label(), "20.0%")
        self.editor.document, self.editor.pixels = first, 80_000
        self.assertEqual(self.wait(3), 1)
        self.assertEqual(self.label(), "10.0%")

    def test_a_photocraft_without_that_command(self):
        with patch.object(self.editor, "run", side_effect=ControlError("unknown command `image.analysis.recordMeasurements`")) as run:
            for _ in range(5):
                self.wait(2)
                self.editor.step("Selection Brush")
            self.assertEqual([call.args[0] for call in run.call_args_list], [ACTIONS, RECORD])  # nor does it know any Actions
        self.assertEqual(self.label(), "")
        with patch.object(self.editor, "run", side_effect=ControlError("a dialog is open")) as run:
            self.measure = Measure(self.ws)
            self.wait(4)
            self.assertGreater(run.call_count, 1)

    def test_the_words_for_a_share(self):
        self.assertEqual([share_label(n) for n in (0.0000001, 0.0004, 0.0006, 0.123, 0.9999, 1.0)],
                         ["<0.1%", "<0.1%", "0.1%", "12.3%", ">99.9%", "100.0%"])


if __name__ == "__main__":
    unittest.main()
