# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The toolbars are one block with one place (0.57): the same for every tool, for a job and for its results. It is taken
hold of by any part, also by the name and the kangaroo, and a click on those hides Roodini. No network, no PhotoCraft."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_canvas_bar as canvas  # noqa: E402
import test_r3_bar as bar_rig  # noqa: E402
from roodini_photocraft import canvas_bar, canvas_layout, canvas_strip, ui  # noqa: E402
from roodini_photocraft.howto import hint  # noqa: E402
from roodini_photocraft.tips import SELECTED  # noqa: E402

event = canvas.event
TOOLS = "remove", "fill", "expand", "generate", "select"


class Place(bar_rig.Rig):
    def job(self, **changes):
        self.service.busy.return_value = True
        self.service.state.snapshot.return_value = {"state": "running", "fraction": 0.3, "elapsed": 4, "text": "Painting", "kind": "fill",
                                                    "title": "Edit", "previewSeq": 0, "variations": [], **changes}
        self.ws.sync()
        return self.ws.main

    def results(self):
        self.service.busy.return_value = False
        self.service.layers = [SimpleNamespace(label="Edit", origin=SimpleNamespace(width=24, height=24), rgba=bytes(24 * 24 * 4))]
        self.service.image = SimpleNamespace(index=0, name="Lake.pcraft")
        self.service.state.snapshot.return_value = {"state": "done", "kind": "fill", "variations": ["Edit"], "variationSet": 1,
                                                    "shown": 0, "spot": None}
        self.ws.sync()
        return self.ws.main

    def over(self):
        self.service.busy.return_value, self.service.layers = False, []
        self.service.state.snapshot.return_value = {"state": "idle", "variations": []}
        self.ws.sync()

    def points(self):
        return {name: strip.point for name, strip in self.ws.strips.items() if strip.point}

    def pull(self, strip, x, y, dx, dy):
        strip._down(event(x, y))
        strip._drag(event(x, y, dx, dy))
        strip._up(event(x, y, dx, dy))

    @staticmethod
    def middle(card):
        return card.point[0] + card.size[0] / 2, card.point[1] + card.size[1]


class OneBlock(Place):
    def test_every_tool_has_the_row_in_the_same_place(self):
        """Else a click on the next tool goes between the row and the card. Generate's card may be some points too tall for the
        room under it, with a line about its models: less than half a button."""
        reply = bar_rig.chrome(rects={"canvas.1": [72, 100, 1204, 840]})
        reply["window"].update(pixelsPerPoint=1.0)
        self.pc["chrome"] = bar_rig.menu.chrome_of(reply)
        self.fixture.tether.rect.return_value = self.fixture.tether.client_rect.return_value = (0, 0, 1536, 864)
        self.ws.sync()
        for pins in ({}, {canvas_layout.PLACE: [0.2, 0.1]}, {canvas_layout.PLACE: [0.9, 0.3]}):
            with self.subTest(pins=pins):
                self.ws.pins, seen = dict(pins), {}
                for mode in TOOLS:
                    self.assertTrue(self.ws.navigate(mode))
                    self.ws.sync()
                    points = self.points()
                    seen[mode] = points["operations"], points["engine"]
                generate = seen.pop("generate")
                self.assertEqual(len(set(seen.values())), 1, seen)
                for part, other in zip(generate, seen["remove"], strict=True):
                    self.assertEqual(part[0], other[0])
                    self.assertTrue(0 <= other[1] - part[1] <= 12, (generate, other))

    def test_a_job_and_its_results_take_the_place_of_the_row(self):
        self.ws.sync()
        before = self.points()
        row = canvas_layout.row_size(self.ws.row_parts)
        for card in (self.job(), self.results()):
            with self.subTest(card=card.name):
                self.assertEqual(self.points(), {})  # neither the row nor the computer
                across, foot = self.middle(card)
                self.assertAlmostEqual(across, before["operations"][0] + row[0] / 2, delta=1)
                self.assertEqual(foot, before["operations"][1] + row[1] + canvas_layout.GAP + canvas_layout.STAND)
        self.over()
        self.assertEqual(self.points(), before)

    def test_the_card_of_the_results_was_moved_and_the_row_comes_back_there(self):
        self.ws.sync()
        card = self.results()
        card.ws.drag(card, (200, 150))
        self.ws.pin(card)
        self.assertEqual(set(self.ws.pins), {canvas_layout.PLACE})
        self.ws.last_layout = None
        self.ws.sync()
        self.assertEqual(self.ws.main.point, (200, 150))
        self.over()
        left, top = self.points()["operations"]
        self.assertLess(top, 200)
        self.assertLess(left, 250)
        self.assertEqual(self.results().point, (200, 150))  # and the next results where these were

    def test_dropped_anywhere_it_stays_also_over_photocraft_s_strip(self):
        self.pc["chrome"] = bar_rig.menu.chrome_of(bar_rig.chrome())
        self.ws.sync()
        row = self.ws.strips["operations"]
        for to in ((500, 900), (30, 40), (960, 700)):  # its strip, its menus, its panels
            with self.subTest(to=to):
                self.pull(row, 15, 20, to[0] - row.point[0], to[1] - row.point[1])
                dropped = self.points()
                self.assertEqual(dropped["operations"], to)
                self.ws.last_layout = None
                self.ws.sync()
                self.assertEqual(self.points(), dropped)
        self.pull(row, 15, 20, 5000, 5000)  # only the window ends it
        sizes = {name: (strip.width, strip.height) for name, strip in self.ws.strips.items()}
        self.assertTrue(canvas_layout.fits(self.ws.bounds, sizes, self.points()))

    def test_a_notice_beside_it_comes_along(self):
        self.ws.sync()
        self.ws.notice("Something to read.")
        self.ws.sync()
        toast, row = self.ws.toast, self.ws.strips["operations"]
        step = toast.point[0] - row.point[0], toast.point[1] - row.point[1]
        row._down(event(15, 20))
        row._drag(event(15, 20, -120, -160))
        self.assertEqual((toast.point[0] - row.point[0], toast.point[1] - row.point[1]), step)
        row._up(event(15, 20, -120, -160))

    def test_the_computer_s_box_gets_shorter_before_anything_leaves_the_row(self):
        for width in (1920, 1536, 1366, 1280, 1000, 780, 640, 520, 430):  # 1280: 1920 at 150%
            with self.subTest(width=width):
                self.fixture.tether.rect.return_value = (0, 0, width, 900)
                self.assertTrue(self.ws._layout(self.pc))
                row, engine = self.ws.strips["operations"], self.ws.strips["engine"]
                self.assertEqual(engine.point[0], row.point[0] + row.width + canvas_layout.GAP)
                self.assertLess(engine.point[1], row.point[1] + row.height)
                self.assertGreaterEqual(engine.dw, canvas_strip.ENGINE_LEAST)
                self.assertLessEqual(engine.point[0] + engine.width, width)
                self.assertTrue({"settings", "fold"} <= {hit[4] for hit in engine.hits}, engine.hits)
                self.assertEqual("save" in {hit[4] for hit in engine.hits}, width > 430, width)  # only there is no room for it
                self.assertTrue(set(TOOLS) <= {hit[4] for hit in row.hits})


class InASmallWindow(Place):
    """1366 x 768 with letters at 125% and the Compact toolbar: the cards of Select and Expand are wider than the row and have no room
    beside it."""

    SCALE = 1.25

    def setUp(self):
        super().setUp()
        reply = bar_rig.chrome(rects={"canvas.1": [72, 100, 1034, 704]}, window={"width": 1366, "height": 728, "pixelsPerPoint": 1.0})
        self.pc["chrome"] = bar_rig.menu.chrome_of(reply)
        self.fixture.tether.rect.return_value = self.fixture.tether.client_rect.return_value = (0, 0, 1366, 728)
        self.fixture.bar.prefs["canvasCompact"] = True
        self.ws.last_layout = None
        self.ws.sync()

    def test_a_second_click_hits_the_same_tool(self):
        seen = {}
        for mode in TOOLS:
            self.assertTrue(self.ws.navigate(mode))
            self.ws.sync()
            seen[mode] = tuple(point[0] for point in self.points().values() if point)[:2]
        self.assertEqual(len(set(seen.values())), 1, seen)

    def test_pulled_with_a_wide_card_the_row_stays_where_it_is_let_go(self):
        self.assertTrue(self.ws.navigate("expand"))
        self.ws.sync()
        row, card = self.ws.strips["operations"], self.ws.main
        self.assertLess(card.point[0], row.point[0])
        to = row.point[0] + 10, row.point[1] - 40
        self.pull(row, 15, 20, 10, -40)
        self.assertEqual(row.point, to)

    def test_nothing_moves_when_a_wide_card_is_let_go(self):
        """What is held stays in the hand; the rest is lined up with it while it is pulled, up to the window's edge."""
        for mode in ("expand", "select"):
            for part in ("card", "row"):
                for by in (-30, -200, -900, 900):
                    with self.subTest(mode=mode, part=part, by=by):
                        self.ws.pins, self.ws.last_layout = {}, None
                        self.assertTrue(self.ws.navigate(mode))
                        self.ws.sync()
                        row, card = self.ws.strips["operations"], self.ws.main
                        (self.assertLess if mode == "expand" else self.assertLessEqual)(card.point[0], row.point[0])
                        held = card if part == "card" else row
                        start, wide = held.point, self.ws._size_of(held)[0] if part == "card" else canvas_layout.row_size(self.ws.row_parts)[0]
                        self.ws.drag(held, (start[0] + by, start[1] - 40))
                        self.assertEqual(held.point[0], max(0, min(start[0] + by, 1366 - wide)))
                        dropped = row.point, self.ws.strips["engine"].point, card.point
                        self.assertEqual(self.ws.strips["engine"].point[0], row.point[0] + row.width + canvas_layout.px(canvas_layout.GAP))
                        self.ws.pin(held)
                        self.ws.last_layout = None
                        self.ws.sync()
                        self.assertEqual((row.point, self.ws.strips["engine"].point, self.ws.main.point), dropped)
                        if by == -900:
                            self.assertEqual((row.point[0], card.point[0]), (0, 0))

    def notes(self, count):
        self.service.state.snapshot.return_value["notes"] = [
            {"text": f"Note {n} about this result, a line of its own.", "level": "info"} for n in range(count)]

    def test_compare_makes_room_when_a_line_comes_under_the_results(self):
        with patch("roodini_photocraft.canvas_results.threading"):
            for pins in ({}, {canvas_layout.PLACE: [0.5, 0.0]}):
                with self.subTest(pins=pins):
                    self.over()
                    self.ws.pins, self.ws.last_layout = dict(pins), None
                    self.results()
                    self.ws.panel("compare")
                    self.ws.sync()
                    side, before = self.ws.side, self.ws.side.size
                    for lines in (3, 0):
                        self.notes(lines)
                        self.service.state.snapshot.return_value["variationSet"] += 1  # the lines of the last ones go with them
                        for _ in range(3):
                            self.ws.sync()
                        results, box = (canvas_layout._box(card.point, card.size) for card in (self.ws.main, side))
                        self.assertIs(self.ws.side, side)
                        self.assertTrue(canvas_layout._clear(box, [results], 0), (box, results))
                        if lines:
                            self.assertLess(side.size[1], before[1])
                    self.assertEqual(side.size, before)  # and it is as large as before once the lines have gone
                    self.ws._drop("side")

    def test_compare_lies_beside_the_results_and_not_on_them(self):
        """With a line under the results it lay over the buttons of their card, its own among them."""
        with patch("roodini_photocraft.canvas_results.threading"):
            for pins in ({}, {canvas_layout.PLACE: [0.5, 0.0]}):
                for lines in (0, 1, 3):
                    with self.subTest(pins=pins, lines=lines):
                        self.over()
                        self.ws.pins, self.ws.last_layout = dict(pins), None
                        self.results()
                        self.notes(lines)
                        self.ws.sync()
                        self.ws.panel("compare")
                        self.ws.sync()
                        self.ws.sync()
                        results, side = (canvas_layout._box(card.point, card.size) for card in (self.ws.main, self.ws.side))
                        self.assertEqual(self.ws.side_key, "compare")
                        self.assertTrue(canvas_layout._clear(side, [results], 0), (side, results))
                        self.ws._drop("side")


class TheNinePlaces(Place):
    def test_until_it_is_moved_by_hand_or_put_back(self):
        self.ws.sync()
        usual, row = self.points(), self.ws.strips["operations"]
        self.ws.dock(1, 0)
        self.assertEqual(self.ws.pins[canvas_layout.DOCK], [1, 0])
        self.assertEqual(self.bar.prefs["canvasPins"], self.ws.pins)
        self.pull(row, 15, 20, -300, 100)
        dropped = self.points()
        self.assertEqual(set(self.ws.pins), {canvas_layout.PLACE})
        self.ws.last_layout = None
        self.ws.sync()
        self.assertEqual(self.points(), dropped)
        self.ws.dock(1, 0)
        self.ws.reset("operations")
        self.assertEqual((self.ws.pins, self.points()), ({}, usual))


class TheName(Place):
    """It is the first thing people take hold of; a click on it hides Roodini."""

    def test_pulled_it_moves_the_block(self):
        self.ws.sync()
        row, before = self.ws.strips["operations"], self.points()
        for at in ((40, 24), (84, 24)):  # the kangaroo, the name
            with self.subTest(at=at):
                self.pull(row, *at, 30, -40)
                self.assertFalse(self.bar.gui_hidden)
                now = self.points()
                self.assertEqual(now, {name: (x + 30, y - 40) for name, (x, y) in before.items()})
                before = now

    def test_a_shaky_click_on_it_is_still_a_click(self):
        self.ws.sync()
        row = self.ws.strips["operations"]
        self.pull(row, 84, 24, canvas_strip.SLACK - 2, 1)
        self.assertTrue(self.bar.gui_hidden)
        self.assertEqual(self.ws.pins, {})

    def test_the_dots_say_that_they_are_for_moving(self):
        self.ws.sync()
        row = self.ws.strips["operations"]
        self.assertEqual(row._tip(event(15, 24)), hint("bar.move"))
        self.assertIn("Drag to move", hint("bar.move"))
        self.assertEqual(row._tip(event(84, 24)), hint("bar.name", keys=canvas_strip.TOGGLE_KEYS))

    def joey(self, card):
        rest = [card.body]
        while rest:
            for widget in rest.pop().winfo_children():
                if getattr(widget, "steady", False):
                    return widget
                rest.append(widget)
        return None

    def test_the_cards_that_stand_alone_have_him_too(self):
        self.ws.sync()
        for make in (self.job, self.results):
            card = make()
            with self.subTest(card=card.name):
                joey = self.joey(card)
                self.assertEqual(ui.tip_of(joey), hint("bar.name", keys=canvas_strip.TOGGLE_KEYS))

                def at(x, y, joey=joey):
                    return SimpleNamespace(widget=joey, x_root=x, y_root=y, x=2, y=2, state=0)

                left, top = card.point
                card.down(at(500, 500))
                card.motion(at(440, 470))
                card.up(at(440, 470))
                self.assertFalse(self.bar.gui_hidden)
                self.assertEqual(card.point, (left - 60, top - 30))
                card.down(at(500, 500))
                joey.event_generate("<ButtonRelease-1>")
                card.up(at(500, 500))
                self.assertTrue(self.bar.gui_hidden)
                self.bar.toggle_gui()
                self.assertFalse(self.bar.gui_hidden)
                self.assertIs(self.ws.main, card)


class TheBrush(Place):
    def setUp(self):
        super().setUp()
        self.lent = self.service.lent = SimpleNamespace(use="", want=lambda use: self.wanted.append(use))
        self.wanted = []

    def lit(self):
        """Which of the two brush buttons is drawn as switched on."""
        found, strip = [], self.ws.strips["remove"]

        def button(bounds, action, tip, **how):
            if how.get("tone") == "active":
                found.append(action)
                self.assertEqual(tip == hint("remove.brush.on"), action == "add")
            return draw(bounds, action, tip, **how)

        draw = strip._button
        with patch.object(strip, "_button", side_effect=button):
            strip.draw(strip.state, force=True)
        return found

    def test_it_is_lit_while_it_is_in_the_hand(self):
        self.ws.sync()
        self.assertEqual(self.lit(), [])
        self.lent.use, self.pc["tool"] = "add", canvas_bar.BRUSH_TOOL
        self.ws.sync()
        self.assertEqual(self.lit(), ["add"])
        self.lent.use = "subtract"
        self.ws.sync()
        self.assertEqual(self.lit(), ["subtract"])
        self.pc["tool"] = "Crop"  # another tool, chosen in PhotoCraft
        self.ws.sync()
        self.assertEqual(self.lit(), [])
        self.lent.use, self.pc["tool"] = "", canvas_bar.BRUSH_TOOL  # their own choice of PhotoCraft's brush
        self.ws.sync()
        self.assertEqual(self.lit(), [])

    def test_pressed_again_it_goes_out_and_a_double_click_keeps_it(self):
        now = [100.0]
        with patch.object(self.ws, "_editor") as editor, patch.object(canvas_bar.time, "monotonic", lambda: now[0]):
            self.ws.sync()
            strip = self.ws.strips["remove"]
            self.ws.invoke("add", strip, event(5, 5))
            editor.assert_called_once()
            self.lent.use, self.pc["tool"] = "add", canvas_bar.BRUSH_TOOL
            now[0] += 0.2
            self.ws.invoke("add", strip, event(5, 5))  # the second press of a double click
            self.assertEqual(self.wanted, [])
            now[0] += 3
            editor.reset_mock()
            self.ws.invoke("subtract", strip, event(5, 5))  # the other one: not off, over to it
            editor.assert_called_once()
            self.assertEqual(self.wanted, [])
            now[0] += 3
            editor.reset_mock()
            self.ws.invoke("add", strip, event(5, 5))
            self.assertEqual(self.wanted, [""])
            editor.assert_not_called()


class TheWords(Place):
    def test_selected_until_it_is_measured_and_never_up_to(self):
        self.ws.sync()
        strip = self.ws.strips["remove"]
        self.assertIn(SELECTED, bar_rig.texts(strip))
        self.assertNotIn("up to", " ".join(bar_rig.texts(strip)))
        self.assertFalse(any("up to" in str(tip) for *_box, tip in strip.hits))
        self.service.bridge.selection_area = ("doc", "4.6%")
        self.ws.sync()
        self.assertIn("Selected: 4.6% of the picture", bar_rig.texts(strip))

    def test_grow_is_a_button_with_words_that_a_beginner_knows(self):
        self.ws.sync()
        strip = self.ws.strips["remove"]
        tips = {action: tip for *_box, action, tip in strip.hits}
        self.assertEqual(tips["grow"].title, "Make the selection larger")
        self.assertNotIn("dilat", str(tips["grow"]).lower())
        tones = {}
        draw = strip._button
        with patch.object(strip, "_button", side_effect=lambda box, action, tip, **how: (
                tones.setdefault(action, how.get("tone")), draw(box, action, tip, **how))[1]):
            for compact in (False, True):
                self.bar.prefs["canvasCompact"] = compact
                self.ws.last_layout = None
                self.ws.sync()
                tones.clear()
                strip.draw(strip.state, force=True)
                self.assertEqual(tones["grow"], "field", tones)  # it has a face, as every other button


if __name__ == "__main__":
    unittest.main()
