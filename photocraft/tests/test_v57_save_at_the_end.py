# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57: PhotoCraft is closed, or Roodini makes way for an update, while Save a picture writes the file (canvas_save, bar, updates)."""

import sys
import threading
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_canvas_save as saves  # noqa: E402
from roodini_photocraft import save_picture, updates  # noqa: E402
from roodini_photocraft.bridge import BridgeError  # noqa: E402


class RoodiniEnds(saves.Rig):
    """PhotoCraft was closed, or Update now was pressed, while the file was being made: "Saving…" was the last thing they read."""

    def pressed(self, made):
        """Save is pressed for a file that ``made`` makes, or fails to make, once ``self.go`` is set."""
        self.go = threading.Event()
        self.addCleanup(self.go.set)
        card = self.card()
        put = patch.object(save_picture, "save", side_effect=lambda *_a, **_k: self.go.wait(5) and made())
        put.start()
        self.addCleanup(put.stop)
        self.service.busy.return_value = False
        self.service.layers = ()
        card.save()
        return card

    def test_it_waits_for_the_file(self):
        self.assertFalse(self.bar._a_save_goes_on())
        card = self.pressed(lambda: self.folder / "Lake edited.jpg")
        hidden = [window for window in self.bar.root.winfo_children() if isinstance(window, tk.Toplevel) and window is not self.ws.side.window]
        self.assertTrue(hidden)
        with patch.object(tk.Toplevel, "withdraw", autospec=True) as withdraw:
            self.assertTrue(self.bar._a_save_goes_on())
        self.assertEqual({call.args[0] for call in withdraw.call_args_list}, set(hidden), "all but the card that says Saving")
        self.assertEqual(updates.not_now(self.service), updates.SAVE_FIRST)
        self.ws.panel(None)
        self.assertTrue(self.bar._a_save_goes_on(), "the card was closed meanwhile")
        self.go.set()
        self.answer()
        self.assertTrue(card.saved)
        self.assertFalse(self.bar._a_save_goes_on())
        self.assertEqual((self.bar.not_saved, updates.not_now(self.service)), ("", ""))

    def test_a_save_that_fails_then_is_said(self):
        def fails():
            raise save_picture.NotSaved("The drive is full.")

        card = self.pressed(fails)
        self.assertTrue(self.bar._a_save_goes_on())
        self.go.set()
        while card.goes_on:
            time.sleep(0.01)
        self.assertFalse(self.bar._a_save_goes_on())
        self.assertEqual(self.bar.not_saved, "Lake.jpg was not saved. The drive is full.")

    def test_a_save_that_failed_before_is_not_said_again(self):
        def fails():
            raise save_picture.NotSaved("The drive is full.")

        self.pressed(fails)
        self.go.set()
        self.answer()
        self.assertFalse(self.bar._a_save_goes_on())
        self.assertEqual(self.bar.not_saved, "", "the card has said it, while PhotoCraft was there")

    def test_save_was_pressed_before_the_picture_was_read(self):
        self.service.read_picture.side_effect = BridgeError("no answer")
        card = self.card(wait=False)
        card.save()
        self.assertTrue(self.bar._a_save_goes_on())
        self.answer()
        self.assertFalse(self.bar._a_save_goes_on())
        self.assertEqual(self.bar.not_saved, "Lake.jpg was not saved. PhotoCraft was closed before Roodini had read it.")

    def test_it_does_not_wait_for_ever(self):
        self.pressed(lambda: None)
        self.assertTrue(self.bar._a_save_goes_on())
        self.bar._save_until = time.monotonic() - 1
        self.assertFalse(self.bar._a_save_goes_on())
        self.assertIn("It took too long.", self.bar.not_saved)


if __name__ == "__main__":
    unittest.main()
