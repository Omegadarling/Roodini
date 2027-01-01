# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Geometry checks for the canvas bars. No graphical session or editor needed."""

import json
import sys
import unittest
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" if (ROOT / "src").exists() else ROOT))
from roodini_photocraft import canvas_layout as layout  # noqa: E402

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
        # One block at the lower edge of the canvas, centred: the tools with the computer right beside them, Remove under
        # them, and room for the work of another tool.
        self.assertEqual(points["operations"], (382, 774))
        self.assertEqual(points["engine"], (1058, 777))
        self.assertEqual(points["remove"], (382, 838))
        with_layers = layout.positions(FULL, dict(SIZES, remove=(622, layout.STAND)))
        self.assertEqual(with_layers, points)
        self.assertEqual(with_layers["remove"][1] + layout.STAND, 1080 - layout.INSETS[3])

    def test_remove_keeps_image_clear_above_the_footer_until_dragged(self):
        for bounds in ((240, 90, 1680, 990), FULL, (0, 0, 3840, 2160)):
            points = layout.positions(bounds, SIZES)
            self.assert_visible(bounds, SIZES, points)
            x, y = points["remove"]
            self.assertEqual(y + layout.STAND, bounds[3] - layout.INSETS[3])   # the canvas's lower edge
            self.assertEqual(points["operations"], (x, y - layout.GAP - SIZES["operations"][1]))
            drop = (bounds[0] + 125, bounds[1] + 290)
            saved = {layout.PLACE: layout.pin_row(bounds, layout.row_size(SIZES), drop)}
            moved = layout.positions(bounds, SIZES, saved)
            self.assertEqual(moved["operations"], drop)
            self.assertEqual(moved["remove"], (drop[0], drop[1] + SIZES["operations"][1] + layout.GAP))

    def test_narrow_windows_and_high_dpi(self):
        for w, h, scale in [(1366, 768, 1.25), (1280, 720, 1.5), (960, 540, 1), (800, 600, 1), (640, 360, 1)]:
            with self.subTest(w=w, h=h, scale=scale):
                bounds = (-w, -160, 0, h - 160)
                # Under 1160 x 560 the app uses its compact bars (canvas_bar.Workspace._layout), as it does here.
                small = dict(SIZES, operations=(317, 54), remove=(401, 126)) if w / scale < 1160 else SIZES
                sizes = {k: (round(a * scale), round(b * scale)) for k, (a, b) in small.items()}
                self.assert_visible(bounds, sizes, layout.positions(bounds, sizes))

    def test_custom_insets_and_partial_layout(self):
        bounds = (100, 120, 1500, 1080)
        sizes = {"operations": (550, 44)}
        points = layout.positions(bounds, sizes, insets=(12, 24, 36, 48))
        # Centred at the canvas's lower edge, with room for a tool's work under it.
        self.assertEqual(points["operations"], (513, 988 - layout.GAP - layout.STAND))
        self.assert_visible((112, 144, 1464, 1032), sizes, points)
        self.assertEqual(layout.positions(bounds, {}), {})

    def test_one_place_for_the_block_then_reset(self):
        original, row = layout.positions(FULL, SIZES), layout.row_size(SIZES)
        drop = (415, 334)
        pins = {layout.PLACE: layout.pin_row(FULL, row, drop)}
        restored = layout.positions(FULL, SIZES, json.loads(json.dumps(pins)))
        self.assertEqual(restored["operations"], drop)
        self.assert_visible(FULL, SIZES, restored)
        # The parts keep their arrangement, wherever the block is.
        step = [a - b for a, b in zip(drop, original["operations"], strict=True)]
        self.assertEqual(restored, {name: (x + step[0], y + step[1]) for name, (x, y) in original.items()})
        # So does every other tool, however tall its card is, as far as the window lets it.
        for size in ((622, 90), (700, 275), (900, 400)):
            sizes = {"operations": SIZES["operations"], "engine": SIZES["engine"], "expand": size}
            points = layout.positions(FULL, sizes, pins)
            self.assertEqual((points["operations"], points["engine"]), (restored["operations"], restored["engine"]))
            self.assertEqual(points["expand"], restored["remove"])
        pins.pop(layout.PLACE)
        self.assertEqual(layout.positions(FULL, SIZES, pins), original)

    def test_the_row_stands_as_high_for_a_taller_card(self):
        """Opening Edit took the row up by 20 px and Generate by 85, and the next click on a tool went between the two."""
        remove, foot = layout.positions(FULL, SIZES), FULL[3]
        for name, size in {"select": (676, 183), "fill": (600, 184), "generate": (622, 222), "expand": (704, 235)}.items():
            sizes = {"operations": SIZES["operations"], "engine": SIZES["engine"], name: size}
            with self.subTest(name):
                points = layout.positions(FULL, sizes, foot=foot)
                self.assertEqual((points["operations"], points["engine"]), (remove["operations"], remove["engine"]))
                self.assertEqual(points[name], remove["remove"])
                self.assertTrue(layout.fits(FULL, sizes, points))
        tall = dict(sizes, expand=(704, 300))  # down to the edge of PhotoCraft's window, and no farther
        points = layout.positions(FULL, tall, foot=foot)
        self.assertEqual(points["expand"][1] + 300, foot)
        self.assertEqual(remove["operations"][1] - points["operations"][1], remove["remove"][1] + 300 - foot)
        # Where that edge is not known (macOS, Linux) the Dock or the taskbar may lie there: the row goes up.
        points = layout.positions(FULL, tall)
        self.assertEqual(points["expand"][1] + 300, FULL[3] - layout.INSETS[3])

    def test_a_job_and_its_results_stand_alone_at_the_same_edge(self):
        row = layout.row_size(SIZES)
        x, _y = layout.positions(FULL, SIZES)["operations"]
        for size in ((594, 95), (474, 255), (1000, 210)):
            for name in layout.ALONE:
                with self.subTest(name=name, size=size):
                    left, top = layout.positions(FULL, {name: size}, row=row)[name]
                    self.assertEqual(top + size[1], 1080 - layout.INSETS[3])
                    self.assertLessEqual(abs(2 * left + size[0] - (2 * x + row[0])), 1)  # in the middle of the row
        # Put at the top, the block's upper edge counts, and at the left or right its side.
        for (across, down), (left, top) in {(0.5, 0): ((FULL[2] - 474) // 2, 0), (0, 0): (0, 0),
                                            (1, 0): (FULL[2] - 474, 0), (1, 1): (FULL[2] - 474, 1080 - 255)}.items():
            pins = {layout.PLACE: layout.pin_dock(FULL, row, across, down, (0, 0, 0, 0))}
            with self.subTest(across=across, down=down):
                self.assertEqual(layout.positions(FULL, {"results": (474, 255)}, pins, row=row)["results"], (left, top))

    def test_the_nine_places_are_in_the_canvas(self):
        row, inside = layout.row_size(SIZES), (80, 124, 1570, 1024)
        for across in (0, 0.5, 1):
            for down in (0, 0.5, 1):
                with self.subTest(across=across, down=down):
                    points = layout.positions(FULL, SIZES, {layout.PLACE: layout.pin_dock(FULL, row, across, down)})
                    self.assert_visible(inside, SIZES, points)
                    x, y = points["operations"]
                    self.assertAlmostEqual(x, inside[0] + across * (inside[2] - inside[0] - row[0]), delta=1)
                    self.assertAlmostEqual(y, inside[1] + down * (inside[3] - inside[1] - layout.standing(row)[1]), delta=1)
        low = layout.positions(FULL, SIZES, {layout.PLACE: layout.pin_dock(FULL, row, 0.5, 1)})
        self.assertEqual(low, layout.positions(FULL, SIZES))  # the arrow down is where it is at first

    def test_a_card_that_is_too_wide_goes_aside_without_the_row(self):
        bounds, insets = (0, 0, 1366, 728), (82, 110, 356, 48)
        row = {"operations": (396, 68), "engine": (262, 60)}
        for pins in ({}, {layout.PLACE: [1.0, 0.5]}):
            with self.subTest(pins=pins):
                small = layout.positions(bounds, {**row, "remove": (501, 128)}, pins, insets=insets)
                wide = layout.positions(bounds, {**row, "expand": (880, 230)}, pins, insets=insets)
                for name in row:
                    self.assertEqual(wide[name][0], small[name][0])
                self.assertEqual(small["remove"][0], small["operations"][0])
                self.assertLess(wide["expand"][0], wide["operations"][0])
                self.assertLessEqual(wide["expand"][0] + 880, bounds[2] - (0 if pins else insets[2]))

    def test_one_of_the_nine_places_is_of_the_canvas_in_every_window(self):
        """PhotoCraft's menus and panels keep their size. Chosen in a large window, the toolbars lay on them in a small one."""
        row, insets, small = layout.row_size(SIZES), (82, 110, 356, 48), (0, 0, 1366, 728)
        for across in (0, 0.5, 1):
            for down in (0, 0.5, 1):
                with self.subTest(across=across, down=down):
                    pins = {layout.PLACE: layout.pin_dock(FULL, row, across, down, insets), layout.DOCK: [across, down]}
                    pins = layout.clean_pins(json.loads(json.dumps(pins)))
                    anew = {layout.PLACE: layout.pin_dock(small, row, across, down, insets)}
                    points = layout.positions(small, SIZES, pins, insets=insets)
                    self.assertEqual(points, layout.positions(small, SIZES, anew, insets=insets))  # as chosen there
                    self.assert_visible((82, 110, 1010, 680), SIZES, points)
                    card = {"results": (440, 220)}
                    self.assertEqual(layout.positions(small, card, pins, insets=insets, row=row),
                                     layout.positions(small, card, anew, insets=insets, row=row))

    def test_the_row_comes_back_where_the_card_of_a_job_was_put(self):
        row = layout.row_size(SIZES)
        for size in ((594, 95), (474, 255), (1000, 210)):
            for point in ((300, 700), (40, 60), (500, 20), (0, 900), (FULL[2] - size[0], 500)):
                with self.subTest(size=size, point=point):
                    where = layout.row_of(FULL, point, size, row)
                    pins = {layout.PLACE: layout.pin_row(FULL, row, where)}
                    x, y = layout.positions(FULL, {"results": size}, pins, row=row)["results"]
                    held = layout.clamp(FULL, size, point)
                    self.assertLessEqual(max(abs(x - held[0]), abs(y - held[1])), 1)
                    self.assertTrue(layout.fits(FULL, SIZES, layout.positions(FULL, SIZES, pins)))

    def test_the_places_of_earlier_versions_become_one(self):
        """Up to 0.56 every bar and card had a place of its own (canvasPins in bar.json)."""
        row = layout.row_size(SIZES)

        def old(name, point, size=None):
            return layout.pin(FULL, size or SIZES[name], point)

        whole = {"operations": old("operations", (300, 200)), "remove": old("remove", (700, 600)),
                 "engine": old("engine", (0, 0)), "results": [0.5, 0.5], "panel:engine": [0.1, 0.9]}
        found = layout.one_place(FULL, whole, SIZES)
        self.assertEqual(set(found), {layout.PLACE, "panel:engine"})  # the places of the panels stay
        self.assertEqual(found["panel:engine"], [0.1, 0.9])
        self.assertEqual(layout.positions(FULL, SIZES, found)["operations"], (300, 200))  # the row's comes first
        del whole["operations"]
        self.assertEqual(layout.positions(FULL, SIZES, layout.one_place(FULL, whole, SIZES))["remove"], (700, 600))
        for name in ("results", "fill", "select", "generate", "held"):  # else the first there is
            point = layout.positions(FULL, SIZES, layout.one_place(FULL, {name: [0.5, 0.5]}, SIZES))["remove"]
            self.assertEqual(point, (round(0.5 * (1920 - 622)), round(0.5 * (1080 - 116))))
        alone = layout.one_place(FULL, {"engine": old("engine", (1500, 400))}, SIZES)
        self.assertEqual(layout.positions(FULL, SIZES, alone)["engine"][0], 1500)
        # At the lower edge of the window it stays there; nothing is saved for a toolbar that was never moved.
        low = layout.one_place(FULL, {"operations": [0.5, 1.0]}, SIZES)
        self.assertEqual(layout.positions(FULL, SIZES, low)["remove"][1] + 116, 1080)
        self.assertEqual(layout.one_place(FULL, {"panel:help": [0, 0]}, SIZES), {"panel:help": [0, 0]})
        self.assertEqual(layout.one_place(FULL, found, SIZES), found)  # once
        self.assertEqual(row, (666 + layout.GAP + 210, 54))

    def test_snap_clamp_and_monitor_move(self):
        bounds = (-1440, 253, 0, 1153)
        size = SIZES["engine"]
        self.assertEqual(layout.clamp(bounds, size, (-9000, 9000)), (-1440, 1105))
        row = layout.row_size(SIZES)
        pins = {layout.PLACE: layout.pin_row(bounds, row, (-row[0] - 5, 1095))}
        self.assertEqual(pins[layout.PLACE], [1.0, 1.0])
        points = layout.positions(FULL, SIZES, pins)  # on another monitor: its lower right corner
        self.assertEqual((points["engine"][0] + 210, points["remove"][1] + 116), (1920, 1080))
        self.assertEqual(layout.pin(bounds, size, (-1432, 257)), [0, 0])
        self.assertEqual(layout.pin((0, 0, 190, 40), size, (22, 88)), [0, 0])

    def test_another_size_of_the_window_keeps_the_share_of_the_way(self):
        row = layout.row_size(SIZES)
        pins = {layout.PLACE: layout.pin_row((0, 0, 1286, 454), row, (100, 100))}
        self.assertEqual(pins, {layout.PLACE: [0.25, 0.25]})
        points = layout.positions((-2100, -400, -1214, 454), SIZES, pins)
        self.assertEqual(points["operations"], (-2100, -200))

    def test_malformed_preferences_do_not_move_other_bars(self):
        for raw in (None, [], "bad", 1):
            self.assertEqual(layout.clean_pins(raw), {})
        for bad in (None, {}, [], "12", [0, True], [0], [1, 2], [-1, 0], ["1", 0], [float("nan"), 0]):
            raw = {"tools": bad, "retired": [0, 1], "remove": [0.3, 1]}
            self.assertEqual(layout.clean_pins(raw), {"remove": [0.3, 1]})

    def test_a_smaller_window_moves_the_block_without_overwriting_preferences(self):
        pins = {layout.PLACE: (0.9, 0.95)}
        before = json.dumps(pins)
        for bounds in (FULL, (0, 0, 900, 450), (0, 0, 886, 180), FULL):   # the row with the computer is 886 wide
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
