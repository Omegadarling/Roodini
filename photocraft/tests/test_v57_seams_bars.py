# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57, what the bars and cards say and where they stand: situations in which two or more of the new features meet. Each of
these fails on 0.57.0 as it was merged (976dd4f) and passes once its fault is repaired."""

import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT.parent / "gimp-roodini")]

import test_canvas_save as saving  # noqa: E402
import test_look_back as back  # noqa: E402
import test_make_room as rooms  # noqa: E402
import test_r2_layers as layered  # noqa: E402
import test_r3_bar as r3  # noqa: E402
import test_v53_contract as contract  # noqa: E402
import test_v57_next as following  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_layout,
    canvas_save,
    canvas_start,
    canvas_tools,
    engine_link,
    gray_strip,
    layer_scope,
    letters,
    next_step,
    save_picture,
    scale,
    sharpness,
)

KEPT = saving.KEPT


class ASaveThatFails(saving.Rig):
    def test_it_is_told_after_photocrafts_own_question_too(self):
        """A stick that was pulled out, or a full disk: the reason comes seconds later. By then the card is closed and so is the photo, and
        PhotoCraft asks whether to save. Roodini makes way for that question, and its notice ran out behind it: "Don't Save", and the new
        version is nowhere."""
        real, late = time.monotonic, [0.0]
        chrome = {"canvas": None, "window": None, "holes": [], "strip": True, "tab": False}
        with patch.object(time, "monotonic", lambda: real() + late[0]):
            card = self.card()
            with patch.object(save_picture, "save", side_effect=OSError("there is no more room")):
                card.go.invoke()
                self.ws.panel(None)
                self.pc["chrome"] = {**chrome, "dialog": True}
                self.ws.sync()
                self.answer()
            late[0] = 20.0  # they read the question, and think about it
            self.ws.sync()
            self.pc["chrome"] = {**chrome, "dialog": False}
            self.ws.sync()
            self.assertIsNone(self.line())
            self.assertIsNotNone(self.ws.toast, "Lake.jpg was not saved, and nobody was ever told")
            self.assertIsNotNone(self.ws.toast.point)


class TheLineAfterKeep(saving.Rig):
    """One line has room for one sentence. What is over in a moment must not take the one for good that still holds."""

    def test_it_is_there_again_after_grow(self):
        """Grow is a step on the way to the next removal and no run of its own. The guide promises: "Selecting and Grow do not end it"."""
        canvas_save.kept(self.ws, taken=2)
        before = self.line()
        self.assertEqual(before, (KEPT, ("save", "others")))
        self.pc["selection"] = [10, 10, 50, 50]
        self.ws._editor("grow", "doc")
        self.assertEqual(self.service.start.call_args.args[0], "select")
        self.service.busy.return_value = True
        self.state.update(state="running", kind="select", ended="", serial=4, fraction=0.5, elapsed=0, text="", title="Grow selection", previewSeq=0)
        self.ws.sync()
        self.service.busy.return_value = False
        self.state.update(state="done", message="Selection ready in PhotoCraft.")
        self.ws.sync()
        self.assertEqual(self.line(), before)

    def test_it_is_there_again_once_the_engine_was_started(self):
        canvas_save.kept(self.ws, taken=2)
        before = self.line()
        with patch.object(canvas_start, "engine_off", return_value=Mock()):
            self.assertTrue(canvas_start.say_off(self.ws))
            self.assertIn("off", self.line()[0])
        with patch.object(canvas_start, "engine_off", return_value=None):
            canvas_start.start_engine(self.ws)
            self.assertEqual(self.line(), before)

    def test_a_file_that_was_written_while_the_next_run_began_is_told(self):
        """A large PNG takes seconds. "A Save that was pressed is finished or its failure told, wherever the person is by then": this one
        was finished, and nobody ever heard of it."""
        card = self.card()
        card.go.invoke()
        self.service.busy.return_value = True
        self.state.update(state="running", kind="fill", ended="", serial=4, fraction=0.1, elapsed=1, text="", title="Remove", previewSeq=0)
        self.ws.sync()
        self.answer()
        self.assertIn("Lake edited.jpg", self.files())
        self.service.busy.return_value = False
        self.state.update(state="cancelled", message="Cancelled")
        self.ws.sync()
        self.assertTrue((self.line() or ("",))[0].startswith("Saved: Lake edited.jpg."), self.line())

    def test_where_the_file_is_stays_on_the_screen_once_the_photo_is_closed(self):
        """In Edit it does, on its card. In Remove the line needs the Remove bar, which goes with the photo."""
        card = self.card()
        card.go.invoke()
        self.answer()
        self.assertTrue(self.ws.said.line.text["text"].startswith("Saved: Lake edited.jpg."))
        self.later()
        self.pc.update(document=None, documentKey="", selectionKey="")
        self.ws.sync()
        self.assertEqual(self.line(), ("Saved: Lake edited.jpg.", ("folder", "next")))
        self.assertIsNotNone(self.ws.said, "it is to be said, and cannot be seen")


# test_make_room's photo in PhotoCraft's window, without its tests.
WithAPhoto = type("WithAPhoto", (unittest.TestCase,), {name: part for name, part in vars(rooms.WithAPhoto).items()
                                                       if not name.startswith(("test", "__"))})


def larger(case, bar, ws, percent):
    """Interface size, as Larger on the first cards and in Settings sets it."""
    screen = patch.object(scale, "screen_scale", return_value=1.0)
    screen.start()
    case.addCleanup(screen.stop)
    case.addCleanup(scale.set_scale, 1.0)
    bar.prefs[scale.INTERFACE_SIZE] = percent
    scale.set_scale(percent / 100)
    ws.resized()


class LargeLettersOnASmallLaptop(WithAPhoto):
    """1366 x 768, the screen of many a cheap laptop, for somebody who has pressed Larger until it was large enough."""

    def test_the_line_after_keep_does_not_lie_on_the_remove_bar(self):
        self.editor.window, self.editor.canvas = [1366.0, 728.0], [72.0, 100.0, 1034.0, 704.0]
        self.window((0, 0, 1366, 728))
        larger(self, self.fixture.bar, self.ws, 175)
        self.look(3)
        self.service.last_keep = canvas_save.Kept("Lake.jpg")
        self.service.look_back = back.back_there = canvas_save.LookBack(self.service)
        self.service.look_back.there = "Lake.jpg"
        canvas_save.kept(self.ws, taken=1)  # Automatic has made two, and one was kept
        self.look(3)
        bar, line = self.ws.strips["remove"], self.ws.said
        box, said = canvas_layout._box(bar.point, (bar.width, bar.height)), canvas_layout._box(line.point, line.size)
        self.assertEqual(canvas_layout._shared(box, said), 0, f"the line {said} lies on the bar {box}, and Remove it cannot be pressed")

    def test_nor_in_the_other_small_windows(self):
        for wide, high in ((1366, 728), (1280, 680), (1280, 720), (1000, 700), (1536, 824), (1920, 1040)):
            for percent in (100, 125, 150, 175):
                with self.subTest((wide, high), percent=percent):
                    self.editor.window, self.editor.canvas = [float(wide), float(high)], [72.0, 100.0, wide - 332.0, high - 24.0]
                    self.window((0, 0, wide, high))
                    larger(self, self.fixture.bar, self.ws, percent)
                    self.look(3)
                    self.service.last_keep = canvas_save.Kept("Lake.jpg")
                    self.service.look_back = canvas_save.LookBack(self.service)
                    self.service.look_back.there = "Lake.jpg"
                    canvas_save.kept(self.ws, taken=1)
                    self.look(3)
                    line = self.ws.said
                    said = canvas_layout._box(line.point, line.size)
                    for part in self.ws._block():
                        self.assertEqual(canvas_layout._shared(canvas_layout._box(part.point, self.ws._size_of(part)), said), 0, part.name)
                    self.assertTrue(min(said) >= 0 and said[2] <= wide and said[3] <= high, said)

    def test_a_photo_that_finds_no_room_any_more_gets_its_size_back(self):
        """At 125% this window has no room for a photo beside the bars: one that is opened then keeps the size PhotoCraft gives it
        (make_room.SMALLEST). The one that is open keeps the small size that had made room at 100%, and lies under the bars as well."""
        self.editor.window, self.editor.canvas = [1366.0, 728.0], [72.0, 100.0, 1034.0, 704.0]
        self.window((0, 0, 1366, 728))
        zoom = 0.97 * (604 - 16) / rooms.PHOTO[1]  # Fit on Screen, in the middle of what the scroll bars leave
        opened = {"zoom": zoom, "center": [rooms.PHOTO[0] / 2 + 8 / zoom, rooms.PHOTO[1] / 2 + 8 / zoom]}
        found = []
        for percent in (100, 125):
            larger(self, self.fixture.bar, self.ws, percent)
            if percent == 100:
                self.editor.lay = dict(opened)
            self.look(4)
            photo, blocks = self.lies().photo, [(part.name, canvas_layout._box(part.point, self.ws._size_of(part))) for part in self.ws._block()]
            found.append((self.lies().centred, round(photo[2] - photo[0]), [name for name, box in blocks if not rooms.clear(photo, box)]))
        self.assertEqual(found[0], (False, 462, []))
        centred, wide, covered = found[1]
        self.assertTrue(centred or not covered, f"it is {wide} points wide instead of {round(rooms.PHOTO[0] * zoom)}, and under {covered}")

    def test_larger_never_takes_the_toolbar_away(self):
        """PhotoCraft at the left half of that screen. A size that has no room in its window is offered all the same, and at the press all of
        Roodini is gone, Smaller too: only the kangaroo waits for a larger window."""
        bar = self.fixture.bar
        self.editor.window, self.editor.canvas = [683.0, 728.0], [72.0, 100.0, 483.0, 704.0]
        self.window((0, 0, 683, 728))
        larger(self, bar, self.ws, 150)
        self.look(2)
        self.assertFalse(bar.canvas_waiting)
        if "larger" in [action for action, _words in letters.offer(self.ws)[1:]]:
            letters.pressed(self.ws, "larger")
            self.ws.resized()
            self.look(2)
        self.assertFalse(bar.canvas_waiting, "the toolbar is gone")


class TheGrayStripOnTheNextPhoto(following.RemoveRig):
    def test_it_is_said_there_too(self):
        """A result was kept in the first photo, and its line waits for when that is in front again. In the next one nothing is said at all,
        and PhotoCraft's strip lies on what they want to paint: the offer to hide it finds "somebody else has something to say"."""
        self.lent.use, self.pc["tool"], self.pc["brush"], self.ws._brush_tool = "add", "SelectionBrush", 69.0, "remove"
        self.ws.room = SimpleNamespace(photo_on_screen=lambda _pc: (400, 200, 1000, 700), look=Mock(), made=None)
        self.service.last_keep = canvas_save.Kept(self.pc["document"]["name"])
        with patch.object(canvas_save.guide_card, "tour_is_due", return_value=False):
            canvas_save.kept(self.ws)
        self.assertTrue(self.ws.told_here()["text"].startswith("Kept."))
        self.ws.told["said_at"] -= canvas_save.SETTLES
        self.pc["document"]["name"] = "Castle.jpg"
        self.paint((450, 250, 90, 90))
        self.sync()
        self.assertIsNone(self.ws.told_here(), "nobody says anything here")
        self.pc["chrome"] = {**following.CANVAS, "holes": [[600, 500, 860, 536]]}
        self.sync()
        self.assertEqual((self.ws.told_here() or {}).get("text"), gray_strip.OVER)


class LargeLettersAndLayers(following.RemoveRig):
    def test_what_comes_next_stands_on_the_small_bar_too(self):
        """At 175% a full HD window has the small bar. With the row for the layers under it the third row is a pixel too low for the
        check that draws it: a gap, without "Paint over what should go", how much is selected, or who gets the picture."""
        self.pc["layers"] = layer_scope.summary(layered.poster(), 11)
        self.bar.prefs["canvasCompact"] = True
        for percent in (100, 125, 150, 175):
            with self.subTest(percent):
                larger(self, self.bar, self.ws, percent)
                self.sync()
                words = following.drawn(self.strip)
                self.assertIn("Photo and below", words)
                self.assertIn(next_step.PAINT, words)
                self.assertIn(next_step.CLICK, words)


class AWishForASlider(contract.Rig):
    def test_enter_says_what_the_card_says(self):
        """"Make the photo brighter" while the AI is off, or its part still on its way. The card says that PhotoCraft does this itself, with
        Open it, and Enter that the AI is missing: they start it, or wait for hours, for something that needs none."""
        self.ws.navigate("fill")
        self.pc.update(selection=None, selectionKey="")
        self.ws.drafts["fill"].set("make the photo brighter")
        off = canvas_start.Missing(engine_link.OWN_OFF, canvas_start.START, Mock())
        with (patch.object(canvas_start, "_own_engine", return_value=True), patch.object(canvas_start.canvas_reach, "told_what_to_do", return_value=False),
              patch.object(canvas_start, "engine_off", return_value=off)):
            self.sync()
            words = self.words()
            itself = next(text for text in words if text.startswith("PhotoCraft does this itself"))
            self.assertNotIn(engine_link.OWN_OFF, words)
            with patch.object(self.ws, "notice") as notice:
                canvas_tools.run_from_prompt(self.ws)
        self.service.start.assert_not_called()
        self.assertEqual(notice.call_args.args[0], itself)


class ExpandOnAnotherComputer(r3.Rig):
    def test_the_amber_line_stands_under_the_preview(self):
        """"The new area will be drawn at 50%…" came to lie at the right of the preview, and the card grew by half."""
        self.ws.navigate("expand")
        self.ws.sync()
        card = self.ws.main
        panel = card.refresh.__self__
        before = card.measure()
        panel._planned(panel.plan_key, 0.5)
        self.assertTrue(panel.soft.cget("text").startswith(sharpness.expand_line(0.5)[:20]))
        after = card.measure()
        self.assertEqual(after[0], before[0], "it is no wider with it")
        self.assertGreaterEqual(panel.soft_row.winfo_rooty(), panel.canvas.winfo_rooty() + panel.canvas.winfo_height())


if __name__ == "__main__":
    unittest.main()
