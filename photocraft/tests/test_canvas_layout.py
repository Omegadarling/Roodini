# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Geometry checks for the canvas bars. No graphical session or editor needed."""

import json
import sys
import unittest
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" if (ROOT / "src").exists() else ROOT))
from openfill_photocraft import canvas_layout as layout  # noqa: E402

# The one bar (round 3 #20): the tools' row (five tools), the computer and the Remove bar. No file-name, Undo or size
# label bars any more.
SIZES = {
    "operations": (666, 54),
    "engine": (210, 48),
    "remove": (622, 116),
}
FULL = (0, 0, 1920, 1080)


class CanvasLayoutTests(unittest.TestCase):
    def assert_visible(self, bounds, sizes, points):
        self.assertTrue(layout.fits(bounds, sizes, points))
        self.assertEqual(set(points), set(sizes))
        for name, (x, y) in points.items():
            w, h = sizes[name]
            self.assertGreaterEqual(x, bounds[0])
            self.assertGreaterEqual(y, bounds[1])
            self.assertLessEqual(x + w, bounds[2])
            self.assertLessEqual(y + h, bounds[3])
        for first, second in combinations(points, 2):
            x, y = points[first]
            u, v = points[second]
            w, h = sizes[first]
            a, b = sizes[second]
            self.assertTrue(x + w <= u or u + a <= x or y + h <= v or v + b <= y)

    def test_default_canvas_leaves_room_for_editor_chrome(self):
        points = layout.positions(FULL, SIZES)
        self.assert_visible((80, 124, 1570, 1024), SIZES, points)
        # One bar at the lower edge of the canvas, centred: the tools and the computer, Remove under them.
        self.assertEqual(points["operations"], (382, 844))
        self.assertEqual(points["engine"], (1058, 847))
        self.assertEqual(points["remove"], (382, 908))

    def test_remove_keeps_image_clear_above_the_footer_until_dragged(self):
        for bounds in ((240, 90, 1680, 990), FULL, (0, 0, 3840, 2160)):
            points = layout.positions(bounds, SIZES)
            self.assert_visible(bounds, SIZES, points)
            x, y = points["remove"]
            self.assertEqual(y + SIZES["remove"][1], bounds[3] - layout.INSETS[3])   # the canvas's lower edge
            self.assertEqual(points["operations"], (x, y - layout.GAP - SIZES["operations"][1]))
            drop = (bounds[0] + 125, bounds[1] + 290)
            saved = {"remove": layout.pin(bounds, SIZES["remove"], drop)}
            moved = layout.positions(bounds, SIZES, saved)
            self.assertEqual(moved["remove"], drop)
            # The tools' row follows the bar it belongs to.
            self.assertEqual(moved["operations"], (drop[0], drop[1] - layout.GAP - SIZES["operations"][1]))

    def test_narrow_windows_and_high_dpi(self):
        for w, h, scale in [(1366, 768, 1.25), (1280, 720, 1.5), (960, 540, 1), (800, 600, 1), (640, 360, 1)]:
            with self.subTest(w=w, h=h, scale=scale):
                bounds = (-w, -160, 0, h - 160)
                # Under 1160 x 675 the app uses its compact bars (canvas_bar.Workspace._layout), as it does here.
                small = dict(SIZES, operations=(305, 54), remove=(401, 126)) if w / scale < 1160 else SIZES
                sizes = {k: (round(a * scale), round(b * scale)) for k, (a, b) in small.items()}
                self.assert_visible(bounds, sizes, layout.positions(bounds, sizes))

    def test_custom_insets_and_partial_layout(self):
        bounds = (100, 120, 1500, 1080)
        sizes = {"operations": (550, 44)}
        points = layout.positions(bounds, sizes, insets=(12, 24, 36, 48))
        self.assertEqual(points["operations"], (513, 988))   # centred at the canvas's lower edge
        self.assert_visible((112, 144, 1464, 1032), sizes, points)
        self.assertEqual(layout.positions(bounds, {}), {})

    def test_drag_any_bar_then_reset(self):
        original = layout.positions(FULL, SIZES)
        for name, size in SIZES.items():
            with self.subTest(name=name):
                drop = (415, 334)
                pins = {name: layout.pin(FULL, size, drop)}
                restored = layout.positions(FULL, SIZES, json.loads(json.dumps(pins)))
                self.assertEqual(restored[name], drop)
                self.assert_visible(FULL, SIZES, restored)
                pins.pop(name)
                self.assertEqual(layout.positions(FULL, SIZES, pins), original)

    def test_snap_clamp_and_monitor_move(self):
        bounds = (-1440, 253, 0, 1153)
        size = SIZES["engine"]
        self.assertEqual(layout.clamp(bounds, size, (-9000, 9000)), (-1440, 1105))
        pins = {"engine": layout.pin(bounds, size, (-196, 1110))}
        self.assertEqual(pins["engine"], [1.0, 1.0])
        self.assertEqual(layout.positions(FULL, SIZES, pins)["engine"], (1710, 1032))
        self.assertEqual(layout.pin(bounds, size, (-1432, 257)), [0, 0])
        self.assertEqual(layout.pin((0, 0, 190, 40), size, (22, 88)), [0, 0])

    def test_resize_uses_available_travel_including_changed_bar_size(self):
        pins = {"engine": layout.pin((0, 0, 1100, 770), (100, 70), (250, 350))}
        self.assertEqual(pins, {"engine": [0.25, 0.5]})
        points = layout.positions((-2100, -400, 100, 500), {"engine": (200, 100)}, pins)
        self.assertEqual(points["engine"], (-1600, 0))

    def test_malformed_preferences_do_not_move_other_bars(self):
        for raw in (None, [], "bad", 1):
            self.assertEqual(layout.clean_pins(raw), {})
        for bad in (None, {}, [], "12", [0, True], [0], [1, 2], [-1, 0], ["1", 0], [float("nan"), 0]):
            raw = {"tools": bad, "retired": [0, 1], "remove": [0.3, 1]}
            self.assertEqual(layout.clean_pins(raw), {"remove": [0.3, 1]})

    def test_pins_can_collide_after_a_resize_without_overwriting_preferences(self):
        pins = dict.fromkeys(SIZES, (0.5, 0.5))
        before = json.dumps(pins)
        for bounds in (FULL, (0, 0, 720, 450), (0, 0, 680, 312), FULL):   # the tools' row is 666 wide (round 3 #20)
            points = layout.positions(bounds, SIZES, pins)
            self.assert_visible(bounds, SIZES, points)
            self.assertEqual(points, layout.positions(bounds, dict(reversed(list(SIZES.items()))), pins))
        self.assertEqual(before, json.dumps(pins))

    def test_compact_fallback_signal_when_too_small(self):
        for bounds in ((10, 50, 610, 680), (0, 0, 700, 100), (0, 0, 0, 0)):
            points = layout.positions(bounds, SIZES)
            self.assertFalse(layout.fits(bounds, SIZES, points))
        self.assertFalse(layout.fits(FULL, SIZES, {}))


if __name__ == "__main__":
    unittest.main()
