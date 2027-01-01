# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57, large letters: the question on the first cards and on the Help card, the card that grows before one's eyes, the names of
the tools in a narrow row, the place that Select's bar speaks of, the button that never comes to lie under the pointer, and the
way without a mouse from Keep to the saved file (letters, show_place, canvas_strip, canvas_select_bar, canvas_keys)."""

import itertools
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_guide_card as guided  # noqa: E402
import test_make_room as rooms  # noqa: E402
import test_v53_bar as slim  # noqa: E402
import test_v53_contract as contract  # noqa: E402
import test_v57_keys as keyed  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_dropdown,
    canvas_engine,
    canvas_layout,
    canvas_say,
    canvas_strip,
    canvas_tools,
    guide_card,
    howto,
    letters,
    make_room,
    scale,
    show_place,
    ui,
)
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft.pick_queue import Pick, Told  # noqa: E402
from roodini_photocraft.selection import Outcome, Parts  # noqa: E402


def screen(wide, high):
    return SimpleNamespace(winfo_screenwidth=lambda: wide, winfo_screenheight=lambda: high, tk=Mock())


class Sizes(unittest.TestCase):
    def setUp(self):
        self.addCleanup(scale.set_scale, 1.0)

    def own(self, value):
        found = patch.object(scale, "screen_scale", return_value=value)
        found.start()
        self.addCleanup(found.stop)
        scale.set_scale(value)

    def test_a_large_screen_has_more_of_them(self):
        """At 200%, which Windows proposes for 4K, every size there was up to 0.56 was smaller than Automatic."""
        self.assertEqual(scale.offered(screen(1920, 1080)), (100, 125, 150, 175))
        self.assertEqual(scale.offered(screen(2560, 1440)), (100, 125, 150, 175, 200))
        self.assertEqual(scale.offered(screen(3840, 2160)), (100, 125, 150, 175, 200, 250, 300))
        self.assertEqual(scale.offered(Mock(winfo_screenwidth=Mock(side_effect=tk.TclError))), scale.SIZES)

    def test_one_of_a_larger_screen_never_leaves_the_toolbar_without_room(self):
        self.own(1.0)
        self.assertEqual(scale.chosen({scale.INTERFACE_SIZE: 300}), 300)
        root = screen(1920, 1080)
        root.tk.call.side_effect = lambda *a: "1.5" if a == ("tk", "scaling") else None
        self.assertEqual(scale.setup(root, {scale.INTERFACE_SIZE: 300}), 1.75)

    def test_the_next_one(self):
        self.own(1.0)
        root = screen(1920, 1080)
        self.assertEqual((scale.next_size(root, 1), scale.next_size(root, -1)), (125, None))
        scale.set_scale(1.25)
        self.assertEqual((scale.next_size(root, 1), scale.next_size(root, -1)), (150, "auto"))  # and nothing is left of it
        scale.set_scale(1.75)
        self.assertEqual((scale.next_size(root, 1), scale.next_size(root, -1)), (None, 150))
        self.own(2.0)
        self.assertEqual(scale.next_size(screen(3840, 2160), 1), 250)

    def test_what_is_offered(self):
        self.own(1.0)
        ws = SimpleNamespace(bar=SimpleNamespace(root=screen(1920, 1080)))
        self.assertEqual(letters.offer(ws), ("Letters too small?", ("larger", "Larger")))
        scale.set_scale(1.5)
        self.assertEqual(letters.offer(ws), ("Letters too small?", ("larger", "Larger"), ("smaller", "Smaller")))
        scale.set_scale(1.75)
        self.assertEqual(letters.offer(ws), ("Letters too large?", ("smaller", "Smaller")))


class Grows(keyed.Rig):
    """Settings and the Help card."""

    def setUp(self):
        super().setUp()
        self.addCleanup(scale.set_scale, scale.SCALE)
        self.later = []
        after = patch.object(self.bar.root, "after", side_effect=lambda _ms, *call: self.later.append(call))
        after.start()
        self.addCleanup(after.stop)

    def happen(self):
        calls, self.later[:] = list(self.later), []
        for call in calls:
            if call and call[0] == self.ws._alone:
                call[0](*call[1:])

    def button(self, words):
        return next(b for b in contract.widgets(self.ws.side.body, tk.Button) if b.cget("text") == words)

    def test_interface_size_is_the_first_entry(self):
        self.ws.panel("settings")
        self.assertIs(self.ws.side.first(), self.ws.side.interface_size)

    def test_the_help_card_grows_in_its_place(self):
        self.ws.panel("help")
        top = self.ws.side.point[1]
        self.button("Larger").invoke()
        self.assertEqual(self.bar.prefs[scale.INTERFACE_SIZE], 125)
        self.assertEqual(self.ws.side_key, "help")  # nothing goes while its own button is still at work
        self.happen()
        self.assertEqual((self.ws.side_key, scale.SCALE), ("help", 1.25))
        if not self.ws.side.scrolls:  # with a Mac's letters enough of it shows above the tools' row, and it goes there
            self.assertEqual(self.ws.side.point[1], max(self.ws.bounds[1], min(top, self.ws.bounds[3] - self.ws.side.size[1])))
        self.assertIs(self.ws.side.first(), self.button("Larger"))
        self.assertEqual(self.button("Smaller").tip_text, howto.hint("size.smaller"))
        self.button("Smaller").invoke()
        self.happen()
        self.assertEqual(scale.SCALE, 1.0)
        self.assertNotIn(scale.INTERFACE_SIZE, self.bar.prefs)

    def test_the_help_card_is_not_scrolled_past_its_buttons(self):
        """With the mouse it came back 220 pixels further down: a card that has come this moment is one pixel high for Tk."""
        self.tether.rect.return_value = self.tether.client_rect.return_value = (0, 0, 1920, 760)
        self.ws.panel("help")
        scrolled = []
        for _ in range(3):
            self.button("Larger").invoke()
            self.happen()
            side = self.ws.side
            scrolled.append(side.scrolls)
            self.assertEqual(side.viewport.yview()[0], 0.0, scale.SCALE)
        self.assertTrue(all(scrolled) or sys.platform != "win32")
        if not side.scrolls:
            return
        last = side.controls()[-1]
        side.show_part(last)  # what is out of sight still comes
        side.viewport.update_idletasks()
        self.assertGreater(side.viewport.yview()[0], 0.0)

    def test_the_keyboard_stays_where_it_was(self):
        self.ws.panel("help")
        self.keys.into(self.ws.side)
        larger = self.button("Larger")
        with patch.object(self.ws.side.window, "focus_get", return_value=larger):
            letters.pressed(self.ws, "larger")
            with patch.object(self.keys, "into") as into:
                self.happen()
        into.assert_called_once()
        self.assertIs(into.call_args.args[0], self.ws.side)
        self.assertIs(self.ws.side.wants, self.button("Larger"))

    def test_the_next_panel_has_its_own_place(self):
        self.ws.panel("help")
        letters.pressed(self.ws, "larger")
        self.happen()
        self.assertIsNone(self.ws.side_top)

    def test_the_box_of_a_switch_grows(self):
        for factor in (1.0, 1.75):
            scale.set_scale(factor)
            box = cw.check(self.ws.strips["remove"].window, "Remember", tk.BooleanVar(self.bar.root))
            self.addCleanup(box.destroy)
            drawn = factor > 1 and sys.platform != "darwin"
            self.assertEqual(bool(getattr(box, "box", None)), drawn)
            if drawn:
                self.assertEqual([picture.width() for picture in box.box], [scale.px(14)] * 3)

    def test_one_that_is_on_for_some_shows_it(self):
        """Per mode for all, in Manage models: "mixed" looked like off."""
        scale.set_scale(1.5)
        state = tk.StringVar(self.bar.root, "mixed")
        box = cw.check(self.ws.strips["remove"].window, "Per mode for all", state)
        self.addCleanup(box.destroy)
        if sys.platform != "darwin":
            self.assertEqual(str(box.cget("tristateimage")), str(box.box[2]))
            looks = [bytes(ui.tick(on, 14, cw.BG, cw.FIELD, cw.MINT).tk.call(str(ui.tick(on, 14, cw.BG, cw.FIELD, cw.MINT)), "data", "-format", "ppm"))
                     for on in (False, True, None)]
            self.assertEqual(len(set(looks)), 3)

    def test_home_and_end(self):
        self.ws.panel("settings")
        card = self.ws.side
        found = [part for part in card.controls() if part.master is not card.heading]
        for key, there in (("End", found[-1]), ("Home", found[0])):
            with patch.object(there, "focus_set") as focus:
                self.assertEqual(card._arrow_key(SimpleNamespace(widget=found[3], keysym=key)), "break")
            focus.assert_called_once()
        self.ws.panel(None)
        self.ws.navigate("generate")
        self.assertIsNone(self.ws.main._arrow_key(SimpleNamespace(widget=self.ws.main.field, keysym="End")))  # the text's own


class OnTheFirstCards(guided.InPhotoCraft):
    def test_the_question_and_the_same_card_at_the_next_size(self):
        self.addCleanup(scale.set_scale, scale.SCALE)
        self.begin()
        self.assertEqual(self.shown(), "sky.paint")
        drawn = self.keeper.drawn
        self.assertEqual(drawn.view.letters, ("Letters too small?", ("larger", "Larger")))
        self.assertEqual(drawn._tip(SimpleNamespace(x=self.spot("larger").x + 9, y=self.spot("larger").y + 9)).title, "Larger letters")
        drawn._at, drawn._ring = self.spot("larger").key, True
        self.ws._on_keys, self.ws.keys.inside = True, self.ws.guide
        with patch.object(self.bar.root, "after") as after:
            self.tap("larger")
        with patch.object(self.ws.keys, "into") as into:
            for call in [c.args for c in after.call_args_list if len(c.args) == 3]:
                call[1](call[2])
        into.assert_called_once_with(self.ws.guide)
        self.assertEqual((self.shown(), scale.SCALE), ("sky.paint", 1.25))
        self.assertIsNot(self.keeper.drawn, drawn)
        self.assertEqual((self.keeper.drawn._at, self.keeper.drawn._ring), (("link", "larger", ""), True))
        self.assertEqual([action for action, _words in self.keeper.view.letters[1:]], ["larger", "smaller"])
        self.assertEqual(self.setup.wish.lesson.get("sky"), "going")

    def spot(self, action):
        return next(s for s in self.keeper.drawn.spots if s.action == action)

    def test_a_second_press_without_looking_presses_nothing(self):
        """At the next size Skip lay where Larger had been."""
        self.addCleanup(scale.set_scale, scale.SCALE)
        self.begin()
        self.assertLess(self.spot("larger").y, self.spot("skip").y)  # nothing to press lies over it
        at = [700, 500]
        with patch.object(self.bar.root, "winfo_pointerxy", lambda: tuple(at)):
            letters.pressed(self.ws, "larger")
            self.ws.resized()
            self.ws.guide.settle_until = 0.0  # the half second every new card has
            self.assertTrue(self.ws.guide.settling())
            at[0] += 40
            self.assertFalse(self.ws.guide.settling())
            at[0] -= 40
            self.assertFalse(self.ws.guide.settling())  # once is enough
            with patch.object(letters, "_again", return_value=True):  # Larger is there again: that may be pressed
                self.ws.resized()
            self.assertIsNone(self.ws.guide.grew_at)

    def test_nor_does_it_reach_the_photo_where_the_card_was(self):
        """In a small window the card had to go elsewhere, and the second press painted a dab in the sky."""
        self.addCleanup(scale.set_scale, scale.SCALE)
        self.begin()
        guide = self.ws.guide
        at = [guide.point[0] + 150, guide.point[1] + 150]
        looks = []
        with (patch.object(self.bar.root, "winfo_pointerxy", lambda: tuple(at)),
              patch.object(self.bar.root, "after", lambda ms, call=None, *_a: looks.append(call) if ms == letters.LOOKS else None)):
            self.ws.resized()
            self.assertIsNone(getattr(self.ws, "hush", None))  # it lies there still: the card itself takes no press
            scale.set_scale(1.0)
            with patch.object(canvas_layout, "corner", return_value=(1200, 90)):
                self.ws.resized()
                hush = self.ws.hush
                self.assertEqual(hush.window.wm_geometry(), f"17x17+{at[0] - 8}+{at[1] - 8}")
                self.tether.attach.assert_any_call(hush.window)
                looks[-1]()
                self.assertIsNotNone(hush.window)
                at[0] += 9
                looks[-1]()
                self.assertIsNone(hush.window)
                self.ws.resized()  # pressed from somewhere else, by the keyboard: the photo there is theirs
                self.assertIs(self.ws.hush, hush)

    def test_no_such_spot_without_photocraft(self):
        self.begin()
        self.tether.attach.return_value = False
        self.assertIsNone(letters.Hush(self.ws, (500, 500)).window)

    def test_the_balloon_is_brought_into_sight_again(self):
        self.addCleanup(scale.set_scale, scale.SCALE)
        self.begin()
        lesson = self.keeper.lesson
        with patch.object(lesson, "_do") as do:
            lesson._framed = lesson._size[0]
            lesson._keep_in_sight(self.clock.now + 60)
            do.assert_not_called()
            scale.set_scale(1.5)
            lesson._keep_in_sight(self.clock.now + 61)
            lesson._keep_in_sight(self.clock.now + 120)
            do.assert_called_once()

    def test_only_on_the_cards_that_come_first(self):
        self.begin()
        self.paint(guided.GOOD)
        self.settle(3)
        self.assertNotEqual(self.shown(), "sky.paint")
        self.assertEqual(self.keeper.view.letters, ())


    def test_a_photo_of_her_own_has_room_while_the_sample_waits_in_its_tab(self):
        self.begin()
        self.assertTrue(guide_card.leads(self.ws))
        self.editor.tab("IMG_1.JPG", "Pictures/IMG_1.JPG")
        self.settle()
        self.assertIsNotNone(self.keeper.lesson.run)
        self.assertFalse(guide_card.leads(self.ws))
        self.keeper.lesson.opening = True  # its sample is on the way to the front
        self.assertTrue(guide_card.leads(self.ws))
        self.keeper.lesson.opening = False


class WhereACardGoes(unittest.TestCase):
    """The figures of a window of 1536 x 864 at 150%, and of 1920 x 1080 at 175%."""

    def test_the_lessons_card_keeps_its_corner(self):
        scale.set_scale(1.5)
        self.addCleanup(scale.set_scale, 1.0)
        bounds, area = (0, 0, 1546, 864), (78, 101, 1198, 825)
        sizes = {"operations": (602, 81), "engine": (351, 72), "remove": (602, 153)}
        points = {"operations": (154, 435), "engine": (771, 439), "remove": (154, 532)}

        def corner(high, **more):
            return canvas_layout.corner(bounds, (482, high), "panel:guide", {}, sizes, points, area, [(495, 790, 798, 825)], **more)

        self.assertEqual(corner(304, higher=True), (93, 116))  # there is room: where it always stands
        self.assertIsNone(corner(333))
        self.assertEqual(corner(333, higher=True), (93, 435 - 15 - 333))
        self.assertIsNone(corner(388, higher=True))  # PhotoCraft's menus stay in sight

    def test_a_panel_never_lies_on_the_open_tools_card(self):
        scale.set_scale(1.75)
        self.addCleanup(scale.set_scale, 1.0)
        bounds, size = (0, 0, 1920, 1040), (763, 1002)
        sizes = {"operations": (702, 94), "engine": (410, 84), "remove": (702, 178)}
        points = {"operations": (242, 545), "engine": (962, 550), "remove": (242, 657)}
        self.assertIsNotNone(canvas_layout.over_computer(bounds, size, sizes, points, 520))
        for edge, there in ((None, 19), (30, 30), (500, 38)):  # its upper edge stays where it was, as far as the window lets it
            self.assertEqual(canvas_layout.over_computer(bounds, size, sizes, points, 520, edge)[1], there)
        del sizes["remove"], points["remove"]
        self.assertIsNotNone(canvas_layout.over_computer(bounds, size, sizes, points, 520))
        sizes["select"], points["select"] = (1165, 254), (242, 657)
        self.assertIsNone(canvas_layout.over_computer(bounds, size, sizes, points, 520))


class Names(contract.Rig):
    """The tools' row where the full one has no room."""

    def row(self, wide, high, factor=1.0, **prefs):
        self.addCleanup(scale.set_scale, scale.SCALE)
        self.bar.prefs.update(prefs)
        for strip in self.ws.strips.values():
            strip.window.destroy()
        self.ws.strips.clear()
        scale.set_scale(factor)
        self.pc.pop("chrome", None)
        self.fixture.tether.rect.return_value = (0, 0, wide, high)
        self.ws.last_layout = None
        self.ws.sync()
        strip = self.ws.strips["operations"]
        return strip, [strip.cv.itemcget(i, "text") for i in strip.cv.find_all() if strip.cv.type(i) == "text"]

    ALL = ("Generate", "Select", "Edit", "Expand", "Remove")

    def test_at_175_percent_every_tool_has_its_name(self):
        for size, factor in (((1920, 1080), 1.75), ((1536, 864), 1.5), ((1120, 700), 1.0)):
            strip, words = self.row(*size, factor)
            with self.subTest(size=size, factor=factor):
                self.assertEqual((strip.dw, strip.dh), canvas_strip.NAMED_TOOLS)
                self.assertEqual(tuple(words), self.ALL)
                boxes = [strip.cv.bbox(i) for i in strip.cv.find_all() if strip.cv.type(i) == "text"]
                for left, right in itertools.pairwise(boxes):
                    self.assertLess(left[2], right[0])  # none runs into the next
                self.assertTrue(all(box[1] >= 0 and box[3] <= strip.height for box in boxes))
                self.assertEqual([x for x, _y, _w, _h, action, _t in strip.hits if action == "generate"], [61])

    def test_the_computers_name_and_what_it_does_stay(self):
        """One press on Larger, and beside its light stood nothing any more: "now there is only a circle"."""
        self.addCleanup(scale.set_scale, scale.SCALE)
        for wide, high, factor, names in ((1536, 864, 1.0, False), (1536, 864, 1.25, True), (1536, 864, 1.5, True), (1920, 1080, 1.0, False),
                                          (1920, 1080, 1.5, False), (1920, 1080, 1.75, True)):
            with self.subTest(wide=wide, factor=factor):
                scale.set_scale(factor)
                self.ws.compact = False
                sizes = self.ws._row_sizes((0, 0, wide, high), (72, 101, 348, 79))  # PhotoCraft's own column and panels
                self.assertEqual(sizes["operations"], scale.px(canvas_strip.NAMED_TOOLS if names else canvas_strip.SIZES["operations"]))
                self.assertGreaterEqual(sizes["engine"][0], scale.px(canvas_strip.ENGINE_WORDS))
        self.row(1536, 864)
        engine = self.ws.strips["engine"]
        said = [engine.cv.itemcget(i, "text") for i in engine.cv.find_all() if engine.cv.type(i) == "text"]
        self.assertEqual((len(said), said[0][-1] in ".\u2026"), (2, False), said)

    def test_without_room_the_one_in_use_keeps_its(self):
        strip, words = self.row(800, 640)
        self.assertEqual((strip.dw, words), (canvas_strip.COMPACT_TOOLS[0], ["Remove"]))
        self.ws.navigate("generate")
        strip, words = self.row(800, 640)
        self.assertEqual(words, ["Generate"])
        self.assertEqual(self.row(430, 640)[0].dw, canvas_strip.TINY_TOOLS[0])

    def test_the_compact_toolbar_stays_as_small_as_it_was_chosen(self):
        self.assertEqual(self.row(1920, 1080, canvasCompact=True)[0].dw, canvas_strip.COMPACT_TOOLS[0])


class Places(slim.SlimRig):
    """Undo came to lie where Add it had been."""

    def xs(self):
        self.card.window.update_idletasks()
        return {b.cget("text").strip(): (b.winfo_x(), b.winfo_width()) for b in self.packed(tk.Button)}

    def press(self, words, rests):
        button = self.button(words)
        self.card.places._press({"Add it": "parts"}[words])  # a window that is not on the screen hears no mouse
        x, y = button.winfo_rootx() + 4, button.winfo_rooty() + 4
        pointer = patch.object(tk.Misc, "winfo_pointerxy", lambda _w: (x, y) if rests else (-9, -9))
        pointer.start()
        self.addCleanup(pointer.stop)

    def after_add_it(self, rests):
        self.arrange(picks=dict(told=slim.done(), parts=SimpleNamespace(name="", whole="it", extra=None)))
        with patch.object(slim.canvas_select_bar.time, "monotonic", return_value=slim.NOW):
            self.card.refresh()
            before = self.xs()
            self.press("Add it", rests)
            self.arrange(picks=slim.running("parts"))
            self.card.refresh()
            self.arrange(picks=dict(told=slim.done("parts", "add")))
            self.card.refresh()
        return before, self.xs()

    def test_undo_stays_where_it_was(self):
        before, after = self.after_add_it(True)
        self.assertNotIn("Add it", after)
        self.assertEqual(after["Undo"], before["Undo"])
        self.assertEqual(after["Make exact"], before["Make exact"])

    def test_once_the_pointer_has_gone_the_room_is_the_lines(self):
        before, after = self.after_add_it(False)
        self.assertGreater(after["Undo"][0], before["Undo"][0])


# test_make_room's photo in PhotoCraft's window, without its tests.
WithAPhoto = type("WithAPhoto", (unittest.TestCase,), {name: part for name, part in vars(rooms.WithAPhoto).items()
                                                       if not name.startswith(("test", "__"))})


class ThePlaceItSpeaksOf(WithAPhoto):
    """Select asks "It has more attached to it", and lies on it."""

    def setUp(self):
        super().setUp()
        self.look(3)  # the photo has made room as usual
        self.ws.mode = "select"
        self.picks = self.ws.picks = SimpleNamespace(parts=None, told=None, busy=False)
        self.ws.main = SimpleNamespace(name="select", closed=False, point=(175, 500), size=(900, 280))
        self.room = self.ws.room
        self.editor.set.clear()

    def tearDown(self):
        self.ws.main = None
        del self.picks, self.room
        super().tearDown()

    def ask(self, box, **more):
        left, top, right, bottom = box
        pixels = Image.new("L", (right - left, bottom - top), 0 if more.get("strips") else 255)
        if more.pop("strips", False):  # one above the thing and one below it
            for at in (0, bottom - top - 40):
                pixels.paste(255, (0, at, right - left, at + 40))
        self.picks.parts = Parts(SimpleNamespace(box=box, pixels=pixels), None, "")
        self.places(**more)

    def places(self, calm=True):
        self.editor.look(self.pc)
        covers = [(175, 446, 1085, 780)]  # with large letters it reaches this far up
        with patch.object(self.ws.places, "covers", return_value=covers):
            self.ws.places.look(self.pc, calm)
        self.editor.look(self.pc)
        return covers

    def test_the_photo_moves_out_from_under_it_once(self):
        zoom = self.editor.lay["zoom"]
        self.ask((600, 800, 900, 1000))
        self.assertEqual(len(self.editor.set), 1)
        self.assertEqual(self.editor.lay["zoom"], zoom)  # as large as it was
        self.assertEqual(make_room.hidden(self.lies(), [(175, 446, 1085, 780)], (600, 800, 900, 1000)), 0)
        self.places()
        self.room.look(self.pc, True)
        self.assertEqual(len(self.editor.set), 1)  # and stays so as long as Select is open
        self.ws.mode = "remove"
        self.room.look(self.pc, True)
        self.assertEqual(len(self.editor.set), 2)  # then all of it is seen again
        self.editor.look(self.pc)
        self.assertEqual(self.lies().whole, True)

    def test_not_for_a_place_that_is_seen(self):
        self.ask((200, 50, 500, 200))
        self.assertEqual(self.editor.set, [])

    def test_what_hangs_on_it_above_and_below(self):
        """The strip under a calendar lay under the bar. In the box around both strips that was not much."""
        box, covers = (600, 200, 900, 1010), [(175, 446, 1085, 780)]
        self.assertLess(make_room.hidden(self.lies(), covers, box), 0.25)
        self.ask(box, strips=True)
        self.assertEqual(len(self.editor.set), 1)
        self.editor.set.clear()

    def test_not_while_a_button_is_down_or_something_runs(self):
        self.hands = True
        self.ask((600, 800, 900, 1000))
        self.hands = False
        self.places(calm=False)
        self.assertEqual(self.editor.set, [])
        self.places()
        self.assertEqual(len(self.editor.set), 1)

    def test_a_thing_found_by_its_name(self):
        """Nobody has pointed at it, so nobody knows where it is."""
        self.pc["documentKey"] = "after"
        for action, moves in (("click", 0), ("describe", 1)):
            self.picks.told = Told("done", Pick(action, words="the tulip"), Outcome(action, "replace", "after"))
            self.editor.selection = [600, 800, 300, 200]
            self.places()
            self.assertEqual(len(self.editor.set), moves, action)

    def zoomed(self, zoom=2.0, center=(700.0, 400.0)):
        """The person works at a view of their own."""
        self.editor.lay = {"zoom": zoom, "center": list(center)}
        self.editor.look(self.pc)
        self.room.look(self.pc, True)
        self.editor.set.clear()
        return dict(self.editor.lay)

    def test_an_offer_beyond_the_edge_of_the_canvas_comes_into_sight(self):
        """At 200% "It has more attached to it" was about a petal far below, and nothing was lit. The offer counted as shown."""
        self.zoomed()
        petal = (900, 900, 960, 950)
        self.assertEqual(make_room.hidden(self.lies(), [], petal), 1.0)
        self.ask(petal)
        self.assertGreaterEqual(make_room.in_sight(self.lies(), [(175, 446, 1085, 780)], petal), make_room.ENOUGH)
        self.assertEqual(self.editor.lay["zoom"], 2.0)

    def test_their_view_comes_back_once_the_offer_is_answered(self):
        """From 200% it went to 98% for the calendar's offer, and stayed there."""
        petal = (900, 900, 960, 950)
        for how in ("added", "undone", "left"):
            with self.subTest(how):
                self.ws.mode, self.picks.told = "select", None
                theirs = self.zoomed()
                self.ask(petal)
                self.assertNotEqual(self.editor.lay["center"], theirs["center"])
                self.places()
                self.assertEqual(len(self.editor.set), 1)
                self.picks.parts = None
                if how == "left":
                    self.ws.mode = "remove"
                else:
                    self.picks.told = Told("done", Pick("parts"), Outcome("parts", "add", "k")) if how == "added" else Told("undone")
                self.places()
                self.assertEqual(self.editor.lay, theirs)
                self.places()
                self.assertEqual(len(self.editor.set), 2)

    def test_what_they_have_searched_for_stays_in_sight(self):
        """With Add it the photo went back to where they were before the search, away from what was found."""
        self.zoomed()
        self.pc["documentKey"] = "after"
        self.picks.told = Told("done", Pick("describe", words="the calendar"), Outcome("describe", "replace", "after"))
        self.editor.selection = [1200, 60, 200, 100]
        self.places()
        found = dict(self.editor.lay)
        self.assertEqual(len(self.editor.set), 1)
        self.ask((900, 900, 960, 950))
        self.assertEqual(len(self.editor.set), 2)
        self.picks.parts, self.picks.told = None, Told("done", Pick("parts"), Outcome("parts", "add", "k"))
        self.places()
        self.assertEqual(self.editor.lay, found)

    def test_photocraft_does_not_move_it_again(self):
        """It puts a view that goes beyond the photo's edge right as soon as a tab comes or goes, as with Add it: the photo jumped once
        more, and their own view did not come back."""
        self.zoomed()
        self.ask((900, 700, 960, 750))
        self.assertEqual(make_room.righted(self.lies()).center, self.lies().center)
        self.assertGreaterEqual(make_room.in_sight(self.lies(), [(175, 446, 1085, 780)], (900, 700, 960, 750)), make_room.ENOUGH)
        self.ws.places._offer = None
        theirs = self.zoomed()
        self.ask((700, 980, 1000, 1020))  # so far down there is no other way
        self.editor.lay = {"zoom": 2.0, "center": list(make_room.righted(self.lies()).center)}
        self.assertNotEqual(self.editor.lay["center"], self.pc["view"]["center"])
        self.picks.parts, self.picks.told = None, Told("undone")
        self.places()
        self.assertEqual(self.editor.lay, theirs)

    def test_not_for_who_has_gone_on_there(self):
        self.zoomed()
        self.ask((900, 900, 960, 950))
        shown = dict(self.editor.lay)
        self.picks.parts, self.picks.told = None, Told("done", Pick("click"), Outcome("click", "add", "k"))  # the next thing
        self.places()
        self.assertEqual(self.editor.lay, shown)
        self.ws.mode = "remove"
        self.places()
        self.assertEqual(self.editor.lay, shown)
        # Nor when they have moved the photo themselves since.
        self.ws.mode = "select"
        self.zoomed()
        self.ask((900, 900, 960, 950))
        self.editor.lay = {"zoom": 2.0, "center": [500.0, 500.0]}
        self.ws.mode = "remove"
        self.places()
        self.assertEqual(self.editor.lay, {"zoom": 2.0, "center": [500.0, 500.0]})

    def test_their_photo_is_never_made_smaller_for_it(self):
        """An offer that has no room at their size waits until they choose another, and is not over by that."""
        self.zoomed(2.0, (750.0, 600.0))
        self.ask((600, 200, 900, 1010), strips=True)
        self.assertEqual(self.editor.set, [])
        with patch.object(self.room, "show_place", wraps=self.room.show_place) as asked:
            self.places()
            self.editor.lay = {"zoom": 2.0, "center": [400.0, 300.0]}  # they look at something else
            self.places()
            asked.assert_not_called()
            self.editor.lay = {"zoom": 0.3, "center": [750.0, 700.0]}
            self.places()
            asked.assert_called_once()
        self.assertEqual(len(self.editor.set), 1)
        self.assertEqual(self.editor.lay["zoom"], 0.3)

    def test_a_large_place_of_which_nothing_is_seen_shows_its_middle(self):
        self.zoomed(2.0, (300.0, 200.0))
        large = (900, 500, 1500, 1000)
        self.ask(large)
        self.assertEqual(self.editor.lay["zoom"], 2.0)
        self.assertGreater(make_room.in_sight(self.lies(), [(175, 446, 1085, 780)], large), make_room.MORE)

    def test_it_is_tried_again_when_photocraft_was_at_something(self):
        clock = [100.0]
        with patch.object(show_place, "time", SimpleNamespace(monotonic=lambda: clock[0])):
            self.editor.transforms = True
            self.ask((600, 800, 900, 1000))
            self.assertEqual(self.editor.set, [])
            self.editor.transforms = False
            self.places()
            self.assertEqual(self.editor.set, [])  # not at once
            clock[0] += make_room.AGAIN
            self.places()
        self.assertEqual(len(self.editor.set), 1)

    def test_its_name_is_no_new_offer(self):
        """Whoever moves the photo after it was shown wants it so."""
        self.zoomed()
        self.ask((900, 900, 960, 950))
        self.picks.parts = self.picks.parts._replace(name="the petal")
        self.editor.lay = {"zoom": 2.0, "center": [700.0, 400.0]}
        self.places()
        self.assertEqual(len(self.editor.set), 1)

    def test_nor_without_the_tick(self):
        self.fixture.bar.prefs[make_room.PREF] = False
        self.ask((600, 800, 900, 1000))
        self.assertEqual(self.editor.set, [])


class WithoutAMouse(keyed.Rig):
    def kept(self, mode):
        self.ws.navigate(mode)
        self.ws._on_keys = True
        self.keys._since = float("inf")
        self.keys.inside = SimpleNamespace(name="results", closed=True, point=None)
        self.ws.told = canvas_say.told("Kept. It is not saved yet.", level="done", actions=("save", "others"), tool=mode)
        self.ws.last_layout = None
        self.sync()
        with patch.object(tk.Misc, "focus_set", autospec=True) as focus, patch.object(tk.Misc, "focus_force"):
            self.keys._walk_on()
        return focus.call_args_list[-1].args[0] if focus.called else None

    def test_after_keep_it_goes_onto_save(self):
        self.assertEqual(self.kept("remove").cget("text"), "Save a picture…")
        self.assertIs(self.keys.inside, self.ws.said)

    def test_in_edit_too(self):
        self.assertEqual(self.kept("fill").cget("text"), "Save a picture…")
        self.assertIs(self.keys.inside, self.ws.main)

    def test_a_line_that_comes_a_moment_later(self):
        self.ws._on_keys = True
        self.keys._since = float("inf")
        self.keys.inside = SimpleNamespace(name="results", closed=True, point=None)
        self.keys._walk_on()
        self.assertEqual(self.ws.strips["operations"].at, "remove")
        self.ws.told = canvas_say.told("Kept.", actions=("save",), tool="remove")
        self.ws.last_layout = None
        self.sync()
        self.keys._walk_on()
        self.assertIs(self.keys.inside, self.ws.said)

    def test_menus_are_marked_as_strongly_as_the_bars(self):
        for keys, colours in ((True, (cw.MINT, cw.DARK)), (False, (cw.ACTIVE, cw.MINT))):
            self.ws._on_keys = keys
            menu = tk.Menu(self.bar.root, tearoff=False, activebackground=cw.ACTIVE, activeforeground=cw.MINT)
            menu.add_command(label="One")
            with patch.object(tk.Menu, "tk_popup") as post, patch.object(cw, "_down") as down:
                post.side_effect = lambda *_a, menu=menu, colours=colours: self.assertEqual(
                    (str(menu.cget("activebackground")), str(menu.cget("activeforeground"))), colours)
                cw.popup(self.ws.strips["operations"].cv, menu, at=2)
            post.assert_called_once()
            self.assertEqual([call.args for call in down.call_args_list], [(3,)] if keys and sys.platform == "win32" else [])

    def opened(self, open_list):
        """How often the arrow key is pressed as the list opens, () where no line is marked by itself."""
        self.ws._on_keys = True
        with patch.object(tk.Menu, "tk_popup") as post, patch.object(cw, "_down") as down, patch.object(cw.sys, "platform", "win32"):
            open_list()
        post.assert_called_once()
        return tuple(call.args[0] for call in down.call_args_list)

    def test_a_list_opens_at_the_line_in_use(self):
        """It opened at the first one: "4 px", and with the next Enter 1 px."""
        strip = self.ws.strips["operations"].cv
        self.ws.pixels = 4
        self.assertEqual(self.opened(lambda: canvas_dropdown.show(self.ws, strip, "pixels")), (3,))
        self.bar._model_ids = {"One": "a", "Two": "b", "Three": "c"}
        self.bar.remove_scene = ""
        self.bar.model_choice.set("Three")
        self.assertEqual(self.opened(lambda: canvas_dropdown.show(self.ws, strip, "method")), (4,))  # Automatic comes first
        for layer, presses in ((True, 1), (False, 2)):
            with patch.object(canvas_dropdown.layer_scope, "on_layer", return_value=layer):
                self.assertEqual(self.opened(lambda: canvas_dropdown.show(self.ws, strip, "scope")), (presses,))
        self.assertEqual(self.opened(lambda: canvas_dropdown.show(self.ws, strip, "view")), ())  # things to do: none is in use

    def test_the_rules_between_the_lines_do_not_count(self):
        def fill(ws, menu, choose):
            menu.add_command(label="Set up Roodini…")
            menu.add_separator()
            menu.add_command(label="Computer for every tool")
            menu.choice = tk.StringVar(menu, "studio")
            for key in ("here", "studio"):
                menu.add_radiobutton(label=key, value=key, variable=menu.choice)

        with patch.object(canvas_dropdown.canvas_engine, "engine_menu", fill):
            self.assertEqual(self.opened(lambda: canvas_dropdown.show(self.ws, self.ws.strips["engine"].cv, "engine")), (4,))

    def test_and_so_do_those_in_the_cards(self):
        parent = self.ws.strips["remove"].window
        value = ["b"]
        found = (canvas_engine._pick(parent, "Bee", [("Ay", "a"), ("Bee", "b")], Mock(), lambda: value[0]),
                 canvas_tools._choice(parent, lambda: "Words of its own", lambda: [("Ay", "a"), ("Bee", "b")], Mock(), lambda: value[0]))
        for button in found:
            self.addCleanup(button.destroy)
            value[0] = "b"
            self.assertEqual(self.opened(button.invoke), (2,))
            value[0] = "gone"
            self.assertEqual(self.opened(button.invoke), ())


if __name__ == "__main__":
    unittest.main()
