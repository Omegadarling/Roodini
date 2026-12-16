# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Exercise the model manager's grips on a withdrawn editor with disposable preferences."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

if __package__:
    from . import test_canvas_bar as canvas
else:
    import test_canvas_bar as canvas

from openfill_photocraft.canvas_card import ModelsCard


class ModelResizeTests(unittest.TestCase):
    def setUp(self):
        fixture = canvas.CanvasTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.bar, self.ws, self.tether = fixture.bar, fixture.canvas, fixture.tether
        self.ws.panel("models")
        self.card = self.ws.side
        self.assertIsInstance(self.card, ModelsCard)

    def prefs(self):
        return json.loads(self.bar.settings_file.read_text("utf8"))

    def tearDown(self):
        del self.card, self.ws, self.bar, self.tether

    def drag(self, direction, dx, dy, *, release=True):
        card = self.card
        event = SimpleNamespace(widget=card.grips[direction], x_root=100, y_root=100)
        card.down(event)
        event.x_root += dx
        event.y_root += dy
        card.motion(event)
        if release:
            card.up(event)
            self.assertIsNone(card.press)

    def test_both_grips_change_content_and_preserve_position(self):
        c = self.card
        width, height = c.size
        self.assertGreater(height, 720)
        self.assertFalse(c.vertical.winfo_manager())
        self.assertFalse(c.horizontal.winfo_manager())
        right = c.point[0] + width
        body = c.body
        self.drag(-1, -390, -220)
        self.assertEqual(c.size, (width + 390, height - 220))
        self.assertEqual(c.point[0] + c.size[0], right)
        self.assertEqual(int(c.viewport.itemcget(c.item, "width")), c.size[0] - 2)
        self.assertEqual(int(c.viewport.itemcget(c.item, "height")), c.size[1] - 2 - c.GRIP_HEIGHT)
        start = c.point
        self.drag(1, -110, 85)
        self.assertEqual(c.size, (width + 280, height - 135))
        self.assertEqual(c.point, start)
        self.assertIs(c.body, body)
        self.assertEqual(self.prefs()["canvasModelsSize"], list(c.size))
        self.ws.panel("settings")
        self.assertFalse(hasattr(self.ws.side, "grips"))
        self.ws.panel("models")
        self.assertEqual(self.ws.side.size, c.size)
        self.assertEqual(self.ws.side.point, c.point)

    def test_clamp_on_smaller_editor_and_recover_saved_size(self):
        self.drag(-1, -430, 15)
        original = self.card.size
        self.tether.rect.return_value = (-1000, -200, -260, 370)
        self.ws.sync()
        x, y = self.card.point
        width, height = self.card.size
        self.assertGreaterEqual(x, -1000)
        self.assertGreaterEqual(y, -200)
        self.assertLessEqual(x + width, -260)
        self.assertLessEqual(y + height, 370)
        self.assertEqual(self.prefs()["canvasModelsSize"], list(original))
        self.tether.rect.return_value = (0, 0, 1920, 1080)
        self.ws.sync()
        self.assertEqual(self.card.size, original)
        self.drag(-1, -9000, 9000)
        self.assertLessEqual(self.card.size[0], self.ws.width)
        self.assertLessEqual(self.card.size[1], self.ws.height)
        self.drag(1, -9000, -9000)
        self.assertGreaterEqual(self.card.size[0], 420)
        self.assertGreaterEqual(self.card.size[1], 430)

    def test_cancel_hide_and_reset_preferences(self):
        initial = self.card.size
        self.drag(-1, -150, -100, release=False)
        self.assertNotEqual(self.card.size, initial)
        self.ws.conceal()
        self.ws.sync()
        self.assertIsNone(self.card.press)
        self.assertEqual(self.card.size, initial)
        for all_bars in (False, True):
            self.drag(-1, -200, -180)
            self.assertNotEqual(self.card.size, initial)
            self.ws.reset("panel:models", all_bars=all_bars)
            self.assertEqual(self.card.size, initial)
            self.assertNotIn("canvasModelsSize", self.prefs())
        self.ws.remember = False
        self.drag(-1, -170, -140)
        resized = self.card.size
        self.assertNotEqual(resized, initial)
        self.assertNotIn("canvasModelsSize", self.prefs())
        self.ws.panel(None)
        self.ws.panel("models")
        self.assertEqual(self.ws.side.size, resized)

    def test_move_without_resizing_and_wheel_routing(self):
        c = self.card
        wheel = c.model_list.wheel = Mock(return_value="break")
        self.assertEqual(c.wheel(SimpleNamespace(num=4)), "break")
        self.assertEqual(wheel.call_args.args[0].delta, 120)
        original = c.size
        x, y = c.point
        e = SimpleNamespace(widget=c.body, x_root=x, y_root=y)
        c.down(e)
        e.x_root -= 80
        c.motion(e)
        c.up(e)
        self.assertEqual(c.point, (x - 80, y))
        self.assertEqual(c.size, original)
        self.assertNotIn("canvasModelsSize", self.prefs())
        self.bar.service.start.assert_not_called()

    def test_small_workspace_keeps_both_scroll_regions_reachable(self):
        c = self.card
        self.ws.width, self.ws.height = 430, 320
        c.measure()
        self.assertTrue(c.vertical.winfo_manager())
        self.assertLessEqual(c.size[1], self.ws.height)
        c.model_list.wheel = Mock(return_value="break")
        event = SimpleNamespace(widget=c.model_list.content, delta=-120)
        self.assertEqual(c.wheel(event), "break")
        c.model_list.wheel.assert_called_once_with(event)
        event.widget = c.body
        self.assertEqual(c.wheel(event), "break")
        self.assertEqual(c.model_list.wheel.call_count, 1)

    def test_saved_size_validation(self):
        for value in ([], "tiny", [900, 0], [None, 450], [True, 960], 12, [-15, 420]):
            self.assertIsNone(ModelsCard.saved_size({"canvasModelsSize": value}))
        self.assertEqual(ModelsCard.saved_size({"canvasModelsSize": [890, 750]}), (890, 750))
