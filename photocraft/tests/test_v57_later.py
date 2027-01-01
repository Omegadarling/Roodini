# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57: a press that comes while Roodini reads the picture waits, and is carried out as soon as that is over (later). Somebody chose
Remove it and read "Roodini is reading the canvas. Try again in a moment." twice, and nothing happened. The bars are test_canvas_bar's
withdrawn windows, as in test_v57_keys."""

import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_v57_keys as base  # noqa: E402
from roodini_photocraft import canvas_actions, canvas_submit, later, whats_next  # noqa: E402
from roodini_photocraft.removal_advice import AUTO, TEXTURE_REMOVAL  # noqa: E402
from roodini_photocraft.service import Service  # noqa: E402


class Rig(base.Rig):
    """Somebody presses while the picture is being read."""

    def setUp(self):
        super().setUp()
        self.lock = self.service._operation_lock = threading.Lock()
        self.begun = []
        self.service.start.side_effect = self.start
        self.bar.remove_scene = AUTO
        self.bar._update()
        self.click(base.PICTURE, "roodini")
        self.lock.acquire()
        self.later = self.ws.later

    def start(self, kind, params):
        if self.lock.locked():
            raise later.Reading("Roodini is reading the canvas. Try again in a moment.")
        self.begun.append((kind, params))

    def turn(self, times=1):
        for _ in range(times):
            self.later.step()
            self.bar._update()

    def read(self):
        """The reading is over, and a look has shown the picture as it is now."""
        if self.lock.locked():
            self.lock.release()
        self.bar.watcher.looks_since.return_value = [(0.0, {})]
        self.turn(4)

    def said(self):
        return [] if self.ws.toast is None else [w.cget("text") for w in self.ws.toast.body.winfo_children()[0].winfo_children() if w.winfo_class() == "Label"]


class APressWaits(Rig):
    def test_remove_it_from_what_now(self):
        whats_next.choose(self.ws, "remove")
        self.turn(3)
        self.assertEqual((self.begun, self.said()), ([], []))
        self.assertTrue(self.later.waits)
        self.read()
        self.assertEqual([kind for kind, _params in self.begun], ["fill"])
        self.assertTrue(self.begun[0][1]["remove"])
        self.read()
        self.assertEqual(len(self.begun), 1, "once")

    def test_the_green_button_with_a_method_of_ones_own(self):
        self.bar.remove_scene = ""
        name = next(name for name, key in self.bar._model_ids.items() if key == TEXTURE_REMOVAL)
        self.bar.model_choice.set(name)
        self.bar.go.disabled = False
        self.ws.invoke("go", None, None)
        self.assertTrue(self.later.waits)
        self.bar.go.disabled = False
        self.read()
        self.assertEqual(len(self.begun), 1)

    def test_it_is_read_once_more_in_between(self):
        self.ws._remove_picked()
        self.turn()
        self.lock.release()
        self.turn()
        self.lock.acquire()
        self.bar.watcher.looks_since.return_value = [(0.0, {})]
        self.turn(2)
        self.assertEqual(self.begun, [])
        self.read()
        self.assertEqual(len(self.begun), 1)

    def test_an_edit_goes_with_the_words_it_was_pressed_with(self):
        ws = self.ws
        ws.navigate("fill")
        ws.drafts["fill"].set("a red coat")
        self.bar.go.disabled = False
        with patch.object(canvas_submit.canvas_reach, "describes", return_value=False), patch("roodini_photocraft.canvas_start.own_work", return_value=None):
            ws.submit()
            self.assertTrue(self.later.waits)
            ws.drafts["fill"].set("and then a hat")
            self.bar.go.disabled = False
            self.lock.release()
            self.bar.watcher.looks_since.return_value = [(0.0, {})]
            self.later.step()
            self.bar.go.disabled = False
            self.later.step()
        self.assertEqual([params["prompt"] for _kind, params in self.begun], ["a red coat"])

    def test_clicks_on_grow_keep_their_turn(self):
        front = patch.object(canvas_actions, "front", return_value="doc").start()
        self.addCleanup(patch.stopall)
        self.ws._editor("grow", "doc")
        self.ws._editor("grow", "doc")
        self.hand.press = time.monotonic() + 1, "roodini", base.PICTURE  # the second click
        self.turn(2)
        self.assertTrue(self.later.waits)
        self.read()
        self.assertEqual([params["action"] for _kind, params in self.begun], ["grow"])
        self.assertEqual(self.ws._running, "grow")
        self.assertEqual(len(self.ws._queue), 1)
        front.assert_called()


class NotForSomebodyWhoHasGoneOn(Rig):
    def setUp(self):
        super().setUp()
        self.ws._remove_picked()
        self.turn()
        self.assertTrue(self.later.waits)

    def over(self, what):
        self.read()
        self.assertEqual(self.begun, [], what)
        self.assertFalse(self.later.waits)

    def test_a_press_elsewhere(self):
        self.hand.press = time.monotonic() + 1, "photocraft", base.PICTURE
        self.over("a press")
        self.assertEqual(self.said(), [])

    def test_windows_tells_of_the_very_press_a_moment_late(self):
        self.hand.press = time.monotonic() + 0.05, "roodini", base.PICTURE
        self.read()
        self.assertEqual(len(self.begun), 1)

    def test_another_tool(self):
        self.ws.navigate("fill")
        self.over("another tool")

    def test_another_picture(self):
        self.pc["document"] = {"name": "Boat.jpg", "width": 300, "height": 200}
        self.over("another picture")

    def test_another_selection(self):
        self.pc["selection"] = [1, 2, 30, 40]
        self.over("another selection")
        self.assertEqual(self.said(), [later.CHANGED])

    def test_esc(self):
        self.ws.escape()
        self.over("Esc")

    def test_hidden(self):
        self.bar.gui_hidden = True
        self.over("hidden")
        self.bar.gui_hidden = False

    def test_after_a_while_it_says_that_it_was_heard(self):
        with patch.object(later, "SOON", -1):
            self.turn()
        self.assertEqual(self.said(), [later.WAITS])
        self.read()
        self.assertEqual((len(self.begun), self.said()), (1, []))

    def test_not_for_ever(self):
        with patch.object(later, "SECONDS", -1):
            self.turn()
        self.assertEqual(self.said(), [later.TOO_LONG])
        self.over("ten seconds")

    def test_enter_and_then_esc(self):
        """Esc after Enter stops the removal, also one that has not begun yet."""
        self.keys._begun = time.monotonic()
        self.keys._watch_the_hand()
        self.assertIsNotNone(self.keys._begun)
        self.keys._stop_the_removal()
        self.over("Esc after Enter")


class OnAThreadOfItsOwn(unittest.TestCase):
    def test_it_takes_the_lock_once_it_is_free(self):
        lock = threading.Lock()
        lock.acquire()
        threading.Timer(0.15, lock.release).start()
        self.assertTrue(later.take(lock, 5))
        self.assertTrue(lock.locked())
        self.assertFalse(later.take(lock, 0))
        with self.assertRaises(later.GoneOn):
            later.take(lock, 5, lambda: True)

    def test_what_counts_as_going_on(self):
        hand = SimpleNamespace(press=(time.monotonic(), "photocraft", (1, 1)))
        gone_on = later.in_photocraft(SimpleNamespace(hand=lambda: hand))
        self.assertFalse(gone_on())
        hand.press = time.monotonic() + 1, "roodini", (1, 1)
        self.assertFalse(gone_on(), "one more click on Undo")
        hand.press = time.monotonic() + 1, "photocraft", (1, 1)
        self.assertTrue(gone_on())
        self.assertFalse(later.in_photocraft(None)())

    def test_a_command_is_dropped_when_they_paint_on(self):
        lock = threading.Lock()
        service = SimpleNamespace(client=Mock(), _operation_lock=lock, busy=Mock(return_value=False), layers=[])
        with lock, self.assertRaises(later.GoneOn):
            canvas_actions.run_editor(service, "undo", "doc", name="Lake", wait=5.0, gone_on=lambda: True)
        service.client.run.assert_not_called()

    def test_the_service_says_that_it_reads(self):
        service = object.__new__(Service)
        service._operation_lock, service._switching = threading.Lock(), False
        with service._operation_lock:
            for refused in (lambda: service.start("fill", {}), lambda: service.configure_engines(True, {}), lambda: service.remove_server("x")):
                with self.assertRaises(later.Reading):
                    refused()


if __name__ == "__main__":
    unittest.main()
