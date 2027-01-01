# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 3, #21 "Take away what only puzzles people": the size label leaves the picture for the Remove bar, the
small diamond (pin this card) moves to the card's right-click menu, and the stars and note on results sit behind
Settings > Rate results. Withdrawn windows, a stand-in editor, no network."""

import json
import tkinter as tk
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

if __package__:
    from . import test_canvas_bar as canvas
    from . import test_canvas_results as review_rig
else:
    import test_canvas_bar as canvas
    import test_canvas_results as review_rig

from roodini_photocraft import canvas_bar, canvas_layout, canvas_results, canvas_save, canvas_strip
from roodini_photocraft import canvas_widgets as cw
from roodini_photocraft.selection_advice import share_label

event = canvas.event
DIAMONDS = ("◇", "◆")


def texts(strip):
    return [strip.cv.itemcget(i, "text") for i in strip.cv.find_all() if strip.cv.type(i) == "text"]


def widgets(parent, kind=None):
    for child in parent.winfo_children():
        if kind is None or isinstance(child, kind):
            yield child
        yield from widgets(child, kind)


class Fixture(unittest.TestCase):
    def setUp(self):
        fixture = self.fixture = canvas.CanvasTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.bar, self.ws, self.service, self.pc = fixture.bar, fixture.canvas, fixture.service, fixture.pc
        self.service.state.cancel_requested = False

    def tearDown(self):
        del self.bar, self.ws, self.service, self.pc, self.fixture

    def refine_hit(self, strip):
        return next((hit for hit in strip.hits if hit[4] == "refine"), None)

    def menu(self, name, widget):
        """The right-click menu of ``name``, built but never posted (tk_popup is modal on Windows)."""
        shown = []
        with patch.object(cw, "popup", side_effect=lambda _w, menu, **_k: shown.append(menu)):
            self.ws.context_menu(name, widget, SimpleNamespace(x_root=widget.winfo_rootx(),
                                                               y_root=widget.winfo_rooty()))
        self.assertEqual(len(shown), 1)
        menu = shown[0]
        self.addCleanup(lambda: menu.winfo_exists() and menu.destroy())
        last = menu.index("end")
        entries = [(menu.type(i), menu.entrycget(i, "label") if menu.type(i) != "separator" else "")
                   for i in range(last + 1)] if last is not None else []
        return menu, entries


class SizeOnTheBar(Fixture):
    """No size label floats on the picture; the Remove bar says "Selected: 4.6% of the picture"."""

    def test_the_words_for_a_measured_and_an_unmeasured_selection(self):
        self.service.bridge.selection_area = ("doc", "4.6%")
        words, short, tip = canvas_bar.selection_words(self.bar, self.pc)
        self.assertEqual((words, short), ("Selected: 4.6% of the picture", "Selected: 4.6%"))
        self.assertIn("Selection bounds 300 × 180 px.", tip)
        self.assertIn("Click to refine the mask.", tip)
        self.service.bridge.selection_area = ("another picture", "4.6%")
        words, short, tip = canvas_bar.selection_words(self.bar, self.pc)
        self.assertEqual((words, short), ("Selected", "Selected"))  # the rectangle's 1.8% says nothing (0.57)
        self.assertIn("Selection bounds 300 × 180 px.", tip)
        self.assertEqual(canvas_bar.selection_words(self.bar, dict(self.pc, selection=None)), ("", "", ""))
        self.assertEqual(share_label(0.00004), "<0.1%")
        self.assertEqual(share_label(0.99996), ">99.9%")
        self.assertEqual(share_label(1.0), "100.0%")
        self.assertNotIn("Measure", " ".join(canvas_bar.selection_words(self.bar, self.pc)[:2]))

    def test_no_label_on_the_picture_in_any_tool(self):
        self.assertNotIn("selection", canvas_strip.SIZES)
        for mode in ("remove", "generate", "fill", "select", "expand", "remove"):
            with self.subTest(mode=mode):
                self.assertTrue(self.ws.navigate(mode))
                self.ws.sync()
                self.assertNotIn("selection", self.ws.strips)
                self.assertNotIn("selection", canvas_bar.visible_sizes(self.pc))

    def test_the_remove_bar_says_how_much_is_selected_and_a_click_refines(self):
        self.service.bridge.selection_area = ("doc", "4.6%")
        self.ws.sync()
        bar = self.ws.strips["remove"]
        self.assertEqual(bar.state.selection, "Selected: 4.6% of the picture")
        drawn = texts(bar)
        self.assertTrue(any(t.startswith("Selected: 4.6%") for t in drawn), drawn)
        self.assertIn(bar.state.count, drawn)   # the count keeps its place at the right
        x, y, w, h, _action, tip = self.refine_hit(bar)
        self.assertGreater(y, 60)                # on the second row, beside the shadow switch
        self.assertIn("Soft edges count in part", tip)
        point = self.ws.strips["remove"].point
        with patch.object(self.ws, "panel") as panel:
            bar._down(event(x + w // 2, y + h // 2))
            bar._up(event(x + w // 2, y + h // 2, 3, 2))   # a slip still clicks
            panel.assert_called_once_with("refine")
        self.assertEqual(self.ws._pick_tool, "mask")
        self.assertEqual(bar.point, point)
        self.service.selection_preview.assert_not_called()

    def test_a_long_count_keeps_its_room_and_the_words_shorten_or_go(self):
        self.ws.sync()
        bar = self.ws.strips["remove"]
        state = bar.state
        for count, expect in (("about 2 results", (state.selection, state.selection_short)),
                              ("Sends the whole picture to a paid provider for every repair it tries",
                               (state.selection_short, None)),
                              ("x" * 200, (None,))):
            with self.subTest(count=count[:20]):
                bar.draw(replace(state, count=count, explanation=count), force=True)
                drawn = texts(bar)
                words = next((t for t in drawn if t.startswith("Selected")), None)
                self.assertIn(words, expect)
                self.assertTrue(any(t.startswith(count[:5]) for t in drawn))
                hit = self.refine_hit(bar)
                self.assertEqual(hit is not None, words is not None)
                for item in bar.cv.find_all():
                    if bar.cv.type(item) == "text":
                        left, _top, right, _bottom = bar.cv.bbox(item)
                        self.assertTrue(left >= 0 and right <= bar.width, bar.cv.itemcget(item, "text"))

    def test_switched_off_the_words_say_why_and_drag_the_bar(self):
        self.ws.sync()
        bar = self.ws.strips["remove"]
        bar.draw(replace(bar.state, can_grow=False, reason="Wait for the current operation to finish."), force=True)
        hit = next(h for h in bar.hits if h[5] == "Wait for the current operation to finish." and h[1] > 60
                   and h[0] > 200 and h[2] > 40)  # the words, not the small cross after them
        self.assertEqual(hit[4], "explain")
        x, y, _w, h = hit[:4]
        bar._down(event(x + 4, y + h // 2))
        bar._drag(event(x + 4, y + h // 2, 30, 0))
        bar._up(event(x + 4, y + h // 2, 30, 0))
        self.assertIn(canvas_layout.PLACE, self.ws.pins)

    def test_the_compact_bar_gets_its_third_row_for_the_size(self):
        self.bar.prefs["canvasCompact"] = True
        self.ws.sync()
        bar = self.ws.strips["remove"]
        self.assertEqual((bar.width, bar.height), canvas_strip.COMPACT_PAID)
        _x, y, _w, _h, _action, _tip = self.refine_hit(bar)
        self.assertGreater(y, 92)
        self.assertIn("Selected", texts(bar))
        self.pc["selection"] = None
        self.ws.sync()
        self.assertEqual((bar.width, bar.height), canvas_strip.COMPACT_PAID)  # what to do stands there then


class PinInTheMenu(Fixture):
    """The small diamond left each card's title; the right-click menu has the same choice, next to Reset position."""

    def test_no_diamond_on_any_card(self):
        for name in ("layout", "engine", "settings", "method", "view", "models"):
            with self.subTest(name=name):
                self.ws.panel(name)
                self.assertEqual(self.ws.side_key, name)
                labels = [str(b["text"]) for b in widgets(self.ws.side.body, tk.Button)]
                self.assertFalse([t for t in labels if t in DIAMONDS], labels)
                self.ws.panel(None)

    def test_a_panel_is_kept_open_from_its_right_click_menu(self):
        self.ws.panel("layout")
        card = self.ws.side
        menu, entries = self.menu(card.name, card.body)
        self.assertEqual(entries[0], ("checkbutton", cw.KEEP_OPEN))
        self.assertEqual(entries[1][0], "separator")
        self.assertEqual([label for _, label in entries[2:]], ["Reset position", "Reset all positions"])
        self.assertFalse(card.pinned)
        menu.invoke(0)
        self.assertTrue(card.pinned)
        saved = json.loads(self.bar.settings_file.read_text(encoding="utf-8"))
        self.assertIs(saved["canvasPin_panel:layout"], True)
        self.ws.navigate("generate")
        self.assertIs(self.ws.side, card)   # kept open when switching tools, as the diamond did
        menu, entries = self.menu(card.name, card.body)
        self.assertTrue(menu.keep.get())    # ticked
        menu.invoke(0)
        self.assertFalse(card.pinned)

    def test_menus_say_keep_open_after_choosing_and_other_cards_have_no_pin(self):
        self.ws.panel("method")
        self.assertEqual(self.ws.keep_choice("panel:method")[0], cw.KEEP_MENU)
        self.ws.panel("settings")
        _menu, entries = self.menu("panel:settings", self.ws.side.body)
        self.assertEqual([label for _, label in entries], ["Reset position", "Reset all positions"])
        strip = self.ws.strips["remove"]
        _menu, entries = self.menu("remove", strip.cv)
        # No pin on a toolbar; the selection outline's switch came from the Undo bar (round 3 #20).
        self.assertEqual([label for _, label in entries if label],
                         [canvas_save.MENU, canvas_bar.EDGES_MENU, "Reset position", "Reset all positions"])

    def test_the_results_card_has_the_menu_of_the_toolbar_whose_place_it_takes(self):
        self.fixture._waiting_results()
        self.ws.sync()
        card = self.ws.main
        self.assertEqual(card.name, "results")
        labels = [str(b["text"]) for b in widgets(card.body, tk.Button)]
        self.assertFalse([t for t in labels if t in DIAMONDS], labels)
        # "Keep the results here" is gone: wherever the toolbar is put, the results come there too (0.57).
        menu, entries = self.menu("results", card.body)
        self.assertEqual([label for _, label in entries if label],
                         [canvas_bar.EDGES_MENU, "Reset position", "Reset all positions"])
        self.assertEqual(menu.entrycget(2, "state"), "disabled")
        self.ws.pin(card)
        self.assertEqual(set(self.ws.pins), {canvas_layout.PLACE})
        menu, _entries = self.menu("results", card.body)
        self.assertEqual(menu.entrycget(2, "state"), "normal")
        menu.invoke(2)
        self.assertEqual(self.ws.pins, {})


class RateResults(unittest.TestCase):
    """The stars and note only with Rate results on: on where ratings exist, off in a new profile."""

    def setUp(self):
        rig = self.rig = review_rig.ReviewTests()
        self.addCleanup(rig.doCleanups)
        rig.setUp()
        rig.bar.prefs = {}   # a profile that never chose

    def tearDown(self):
        del self.rig

    def reviews(self):
        return Path(self.rig.profile) / canvas_results.REVIEWS

    def test_the_setting_starts_from_the_ratings_already_there(self):
        bar = self.rig.bar
        self.assertFalse(canvas_results.rating_on(bar))            # a new profile
        self.reviews().mkdir()
        self.assertFalse(canvas_results.rating_on(bar))            # an empty folder is no ratings
        (self.reviews() / "a.json").write_text("{}", encoding="utf-8")
        self.assertTrue(canvas_results.rating_on(bar))             # ratings made before
        bar.prefs[canvas_results.RATE_RESULTS] = False
        self.assertFalse(canvas_results.rating_on(bar))            # the artist's choice wins
        bar.prefs[canvas_results.RATE_RESULTS] = True
        (self.reviews() / "a.json").unlink()
        self.assertTrue(canvas_results.rating_on(bar))
        bar.prefs[canvas_results.RATE_RESULTS] = "yes"             # not a choice: the folder decides
        self.assertFalse(canvas_results.rating_on(bar))
        self.assertFalse(canvas_results.rating_on(SimpleNamespace()))

    def test_off_the_card_has_no_stars_or_note_and_keep_files_nothing(self):
        review = canvas_results.results(self.rig.card).__self__
        body = self.rig.card.body
        self.assertEqual(review.stars, [])
        self.assertIsNone(review.book)
        self.assertEqual(list(widgets(body, tk.Entry)), [])
        labels = [str(w["text"]) for w in widgets(body, tk.Label)]
        self.assertNotIn("Rate", labels)
        self.assertNotIn("Note", labels)
        review.rate(4)                       # nothing to rate
        self.assertEqual(review.rating, 0)
        review.act("selected")
        self.rig.run_callback()
        self.rig.service.keep.assert_called_once_with("selected")
        review.cleanup()
        self.assertFalse(self.reviews().exists())

    def test_on_with_old_ratings_they_are_kept_and_filed_under_the_same_names(self):
        self.reviews().mkdir()
        old = self.reviews() / "earlier.json"
        old.write_text(json.dumps({"time": 1, "operation": "fill",
                                   "results": {"1": {"method": "fal.ai cloud", "rating": 5, "note": ""}}}),
                       encoding="utf-8")
        before = old.read_bytes()
        self.rig.service.layers[0].label = "Made by fal.ai · paid"
        review = canvas_results.results(self.rig.card).__self__
        self.assertEqual(len(review.stars), 5)
        review.rate(4)
        review.cleanup()
        self.assertEqual(old.read_bytes(), before)       # the old rating is untouched
        new = [p for p in self.reviews().iterdir() if p != old]
        self.assertEqual(len(new), 1)
        record = json.loads(new[0].read_text(encoding="utf-8"))
        self.assertEqual(record["results"]["1"], {"method": "fal.ai cloud", "rating": 4, "note": ""})


class SettingsSwitch(Fixture):
    def test_settings_has_rate_results_and_it_is_saved(self):
        self.ws.panel("settings")
        body = self.ws.side.body
        (check,) = [w for w in widgets(body, tk.Checkbutton) if w["text"] == canvas_results.RATE_TITLE]
        self.assertIn(canvas_results.RATE_LINE, [str(w["text"]) for w in widgets(body, tk.Label)])
        variable = check.cget("variable")
        self.assertFalse(bool(int(check.getvar(variable))))   # a new profile: off
        check.invoke()
        self.assertIs(self.bar.prefs[canvas_results.RATE_RESULTS], True)
        saved = json.loads(self.bar.settings_file.read_text(encoding="utf-8"))
        self.assertIs(saved[canvas_results.RATE_RESULTS], True)
        self.assertTrue(canvas_results.rating_on(self.bar))
        check.invoke()
        self.assertIs(self.bar.prefs[canvas_results.RATE_RESULTS], False)

    def test_a_profile_with_ratings_opens_with_it_ticked(self):
        folder = Path(self.bar.profile) / canvas_results.REVIEWS
        folder.mkdir()
        (folder / "a.json").write_text("{}", encoding="utf-8")
        self.ws.panel("settings")
        (check,) = [w for w in widgets(self.ws.side.body, tk.Checkbutton) if w["text"] == canvas_results.RATE_TITLE]
        self.assertTrue(bool(int(check.getvar(check.cget("variable")))))
        self.assertNotIn(canvas_results.RATE_RESULTS, self.bar.prefs)   # nothing saved until the artist chooses


if __name__ == "__main__":
    unittest.main()
