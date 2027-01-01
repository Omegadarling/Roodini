# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57, after a picture was saved: the way to the next photo stands beside where the file is (next_photo); the number that tells a new
name from the one before is in sight; and how good a JPG gets is said in a figure. The bars are test_canvas_bar's withdrawn windows."""

import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_canvas_save as base  # noqa: E402
from roodini_photocraft import canvas_save, guide_card, next_photo, save_picture  # noqa: E402
from roodini_photocraft.first_lesson import NOT_OPENED, UNFINISHED  # noqa: E402


class NextPhoto(base.Rig):
    def setUp(self):
        super().setUp()
        self.chosen = self.folder / "Boat.jpg"
        self.asks = patch("tkinter.filedialog.askopenfilename", side_effect=lambda **_how: str(self.chosen or "")).start()
        self.addCleanup(patch.stopall)
        self.opens = self.service.bridge.open_photo = Mock()

    def saved(self, **how):
        for name, value in how.items():
            object.__setattr__(self.ready, name, value)
        with patch.object(guide_card, "tour_is_due", return_value=True):
            canvas_save.kept(self.ws, taken=1)
        self.card().go.invoke()
        self.answer()
        return self.ws.said.line.buttons

    def press(self):
        self.ws.said.line.buttons["next"].invoke()
        for thread in next_photo.threading.enumerate():
            if thread.name == "Roodini next photo":
                thread.join(5)

    def test_it_is_there_after_a_save_and_opens_what_is_chosen(self):
        buttons = self.saved()
        self.assertEqual(buttons["next"]["text"], "Next photo…")
        self.assertNotIn("tour", buttons, "it was offered on the line of the Keep, and makes room")
        self.press()
        self.opens.assert_called_once_with(self.chosen, self.service._operation_lock)
        self.assertEqual(Path(self.asks.call_args.kwargs["initialdir"]), self.folder)
        self.assertEqual(self.ws.mode, "remove", "the tool stays")

    def test_nothing_was_chosen(self):
        self.chosen = None
        self.saved()
        self.press()
        self.opens.assert_not_called()

    def test_a_photo_that_cannot_be_opened_is_told(self):
        self.saved()
        self.opens.side_effect = RuntimeError("no")
        self.press()
        self.answer()
        self.assertEqual(self.ws.toast.body.winfo_children()[0].winfo_children()[0]["text"], NOT_OPENED.format(name="Boat.jpg"))

    def test_not_in_the_middle_of_a_change(self):
        self.saved()
        self.pc["unfinished"] = True
        with patch.object(self.ws, "notice") as said:
            self.press()
        said.assert_called_once_with(UNFINISHED)
        self.asks.assert_not_called()

    def test_not_after_a_picture_that_was_made(self):
        self.assertNotIn("next", self.saved(made=True))

    def test_also_when_the_last_picture_was_closed(self):
        self.saved()
        self.later()
        self.pc["document"] = None
        self.assertEqual(self.line()[1], ("folder", "next"))

    def test_the_folder(self):
        self.assertEqual(next_photo.folder_of({"photo": self.folder / "Lake.jpg", "path": self.folder / "there" / "x.jpg"}), self.folder)
        self.assertEqual(next_photo.folder_of({"photo": None, "path": self.folder / "x.jpg"}), self.folder)
        self.assertIsNone(next_photo.folder_of({"photo": self.folder / "gone" / "x.jpg"}))
        self.assertIsNone(next_photo.folder_of(None))


class TheName(base.Rig):
    """The card offered "… on his sk 2", and showed only its beginning: the very name of the picture saved before."""

    def offered(self, name):
        with patch.object(save_picture, "proposed", return_value=name), patch.object(canvas_save.cw, "cursor_to_end") as end:
            card = self.card()
        self.assertEqual(card.name.get(), name)
        self.ws.panel(None)
        return end.call_count

    def test_its_number_is_in_sight(self):
        self.assertEqual(self.offered("The orange cat from image 1 rides fast on his sk 2"), 1)
        self.assertEqual(self.offered("The orange cat from image 1 rides fast on his sk"), 0)

    def test_the_whole_name_is_in_the_hint_where_it_does_not_fit(self):
        card = self.card()
        card.name.set("The orange cat from image 1 rides fast on his sk 2")
        with patch.object(card.field, "xview", return_value=(0.4, 1.0)):
            self.assertEqual(card.field.tip_text(None), card.name.get())

    def test_how_good_a_jpg_gets(self):
        self.assertIn(f"{save_picture.QUALITY} of 100", self.card().kinds["jpg"].tip_text(None))
        self.assertGreaterEqual(save_picture.QUALITY, 95)


if __name__ == "__main__":
    unittest.main()
