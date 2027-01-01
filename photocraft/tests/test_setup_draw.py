# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The setup drawn with Tk (setup_draw.py): every screen has room for its words at 100 to 200 percent, in the window and on the card;
a new view of the same screen changes only what is different; mouse and keyboard reach everything, and neither presses by accident.

Withdrawn windows. The clipboard is never touched."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import tkinter as tk  # noqa: E402

import test_setup_view as t  # noqa: E402
from roodini_photocraft import scale, setup_draw, ui  # noqa: E402
from roodini_photocraft import setup_view as v  # noqa: E402
from roodini_photocraft import setup_words as w  # noqa: E402
from roodini_photocraft.setup_draw import CARD, WINDOW, bar_image, wrapped  # noqa: E402
from test_setup_words import FILL  # noqa: E402

IN_WINDOW = {"look", "plan", "plan_way", "place", "ways", "theirs", "what", "getting", "close_pc", "still", "here", "update", "updated", "sac_self", "pc_failed", "pc_signer",
             "pc_old", "pc_quits", "pc_slow", "copy", "no_room", "sac_first", "sac", "driver", "runtime", "nocard", "oldcard", "taken", "damaged", "unknown", "room", "offline",
             "blocked", "signin", "busy", "drive_gone", "file_held", "other", "changed", "moved", "exists", "memory", "elsewhere"}
ONLY_WINDOW = {"getting", "close_pc", "still", "here", "update", "updated", "sac_self", "copy", *(k for k in w.S if k.startswith("pc_"))}
WAYS = tuple((k, name, v.fill(line, FILL), k == "here", "") for k, (name, line) in w.WAY.items())
PLACES = (("C", "Drive C", "214 GB free", True, "Use drive C"), ("D", "Drive D", "812 GB free", False, "Use drive D"))
TABLE = tuple((k, v.fill(name, FILL), "6.5 GB", source, license_) for k, name, source, license_ in w.WHAT_ROWS)
# The plan counts lines in Windows' letters, and a Mac's need no more. Linux may have wider ones (DejaVu Sans): there a title may take one line more, a text two.
MORE = 1 if sys.platform == "linux" else 0


def plain(key, **more):
    """A screen with the longest words its blanks can have."""
    made = v.screen(key, {**FILL, **more})
    made.choices, made.table = {"ways": WAYS, "place": PLACES}.get(key, ()), TABLE if key == "what" else ()
    return made


def running(share=0.41, **k):
    wish = t.Wish(lesson={"sky": "done", "person": "done", "own": "done"}, proven=t.ok("small"), paused=k.pop("paused", False))
    return v.view(wish, t.look(opened=True, rate=t.RATE, items=t.items(engine="done", small="done", people=f"running:{share}"), **k))


class DrawCase(unittest.TestCase):
    def setUp(self):
        ui.FONTS = None  # those of the last test went with its window
        ui._cache.clear()
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.addCleanup(scale.set_scale, 1.0)
        self.pressed = []

    def draw(self, view, width=CARD, calm=False, **k):
        made = setup_draw.draw(self.root, view, lambda action, part: self.pressed.append((action, part)), width=width, **k)
        self.addCleanup(made.frame.destroy)
        made.frame.pack()
        if not calm:
            made._came = 0.0  # the first half second is over
        self.root.update_idletasks()
        return made

    def spot(self, made, kind, action=None, part=None):
        return next(s for s in made.spots if s.kind == kind and action in (None, s.action) and part in (None, s.part))

    def at(self, spot, dx=0.0, dy=0.0):
        x, y = scale.px(round(spot.x + spot.w / 2 + dx)), scale.px(round(spot.y + spot.h / 2 + dy))
        return SimpleNamespace(x=x, y=y, x_root=x, y_root=y, delta=0)

    def click(self, made, spot, dx=0.0, dy=0.0):
        made._press(self.at(spot))
        made._release(self.at(spot, dx, dy))


class RoomForTheWords(DrawCase):
    def lines(self, made):
        """(the rows of the title, the rows of text) on the page, without rows, tables and buttons."""
        head = "head" if made.window else "bold"
        texts = [s for s in made._specs if s[0] == "text"]
        title = sum(1 for s in texts if s[4] == head and s[6] == "w" and s[2] < self.first_line(made))
        return title, len([s for s in texts if s[4] in ("body", "bold") and s[6] == "w"]) - (0 if made.window else title)

    @staticmethod
    def first_line(made):
        return next((s[2] for s in made._specs if s[0] == "text" and s[4] == "body"), 999)

    def test_every_screen_at_every_size(self):
        """The plan's rules: one line for the title in the window and two on the card, few lines of text, nothing beside the page."""
        highest = {CARD: 0, WINDOW: 0}
        for factor in (1.0, 1.25, 1.5, 1.75, 2.0):
            scale.set_scale(factor)
            for key in w.S:
                for width in (CARD, WINDOW):
                    if (width == WINDOW and key not in IN_WINDOW) or (width == CARD and key in ONLY_WINDOW):
                        continue
                    with self.subTest(key, width=width, factor=factor):
                        made = self.draw(plain(key, **({"pc": ""} if width == CARD else {})), width)  # on the card PhotoCraft is there
                        self.inside(made)
                        title, text = self.lines(made)
                        long = key in ("plan", "plan_way")
                        most = (11 if long else 6) if width == WINDOW else 15 if long else 7
                        self.assertLessEqual(title, (1 if width == WINDOW and "{host}" not in w.S[key].title else 2) + MORE)
                        if not made.view.choices and not made.view.table:
                            self.assertLessEqual(text, most + 2 * MORE)
                            highest[width] = max(highest[width], made.height)
                        made.frame.destroy()
        self.assertLess(highest[CARD], 490 + 38 * MORE)
        self.assertLess(highest[WINDOW], 480)

    def inside(self, made):
        """Nothing sticks out at the right, nothing lies on something else that one can press."""
        for made_id, spec in zip(made._ids, made._specs, strict=True):
            left, _top, right, bottom = made.cv.bbox(made_id)
            self.assertGreaterEqual(left, 0, spec)
            self.assertLessEqual(right, scale.px(made.width) + 1, spec)
            self.assertLessEqual(bottom, scale.px(made.height) + 1, spec)
            if spec[0] == "text":
                self.assertLessEqual(right, scale.px(made.width - made.pad) + scale.px(3), spec)
        for i, a in enumerate(made.spots):
            for b in made.spots[i + 1:]:
                apart = a.x + a.w <= b.x + 0.01 or b.x + b.w <= a.x + 0.01 or a.y + a.h <= b.y + 0.01 or b.y + b.h <= a.y + 0.01
                self.assertTrue(apart, (a, b))

    def test_rows_with_the_longest_states(self):
        left = {"people": "card", "select": "memory", "change": "room"}
        for factor in (1.0, 1.25, 1.5, 2.0):
            scale.set_scale(factor)
            for width in (CARD, WINDOW):
                for state in ("unpacking@0.6", "parts@0", "trying@0", "checking@0.9"):
                    seen = v.view(t.Wish(lesson={"sky": "done"}), t.look(opened=True, items=t.items(engine=f"running:{state}", people="none", select="none", change="none"),
                                                                        not_planned=left, blanks={"room.change": "12.4 GB"}))
                    with self.subTest(state, width=width, factor=factor):
                        made = self.draw(seen, width)
                        self.inside(made)
                        self.assertEqual(sum(1 for s in made._specs if s[0] == "dot"), 5)

    def test_the_lit_step(self):
        for key, lit in (("sky.paint", "1 Paint"), ("person.more", "1 Paint"), ("sky.press", "2 Remove"), ("sky.keep", "3 Keep")):
            made = self.draw(plain(key))
            self.assertEqual([s[3] for s in made._specs if s[0] == "text" and s[4] == "bold" and s[6] == "center"], [lit])
        self.assertEqual([s for s in self.draw(plain("waiting"))._specs if s[0] == "text" and s[3] in w.CHIPS], [])


class InPlace(DrawCase):
    def test_only_what_is_different_changes(self):
        made = self.draw(running(0.41))
        ids, changed = list(made._ids), []
        with patch.object(made, "_change", side_effect=lambda i, new, old: changed.append((old, new))), patch.object(made, "_make", side_effect=AssertionError):
            self.assertFalse(made.update(running(0.42)))
        self.assertEqual(made._ids, ids)
        self.assertEqual({old[0] for old, _new in changed}, {"text", "bar"})
        self.assertIn(("41%", "42%"), [(old[3], new[3]) for old, new in changed if old[0] == "text"])
        self.assertLessEqual(len(changed), 4)

    def test_the_same_view_draws_nothing(self):
        made = self.draw(running(0.41))
        with patch.object(made, "_draw", side_effect=AssertionError):
            self.assertFalse(made.update(running(0.41)))

    def test_what_stands_on_the_canvas_is_the_new_view(self):
        made = self.draw(running(0.41))
        made.update(running(0.6))
        texts = [made.cv.itemcget(i, "text") for i in made.cv.find_all() if made.cv.type(i) == "text"]
        self.assertIn("60%", texts)
        self.assertNotIn("41%", texts)

    def test_another_screen_is_measured_again(self):
        made = self.draw(running())
        before = made.size
        self.assertTrue(made.update(running(paused=True)))
        self.assertNotEqual(made.size, before)
        self.assertEqual(made.view.key, "paused")

    def test_the_pointer_and_the_choice_outlive_a_look(self):
        made = self.draw(plain("ways"))
        self.click(made, self.spot(made, "choice", part="paid"))
        again = plain("ways")
        again.lines = [*again.lines, "One more line."]
        self.assertTrue(made.update(again))  # it is higher now
        self.assertEqual(made._chosen, "paid")
        self.click(made, self.spot(made, "main"))
        self.assertEqual(self.pressed, [("use", "paid")])

    def in_sight(self, made):
        """Tk tells the slider what is in sight, but outside Windows only once the window shows: there the test tells it."""
        if sys.platform != "win32":
            made.cv.tk.call(made.cv.cget("yscrollcommand"), *made.cv.yview())
        return made

    def test_a_long_page_scrolls_in_a_low_window(self):
        made = self.in_sight(self.draw(plain("what"), WINDOW, most=300))
        self.assertEqual(int(made.cv.cget("height")), 300)
        self.assertTrue(made.slider.winfo_manager())
        back = self.spot(made, "more", "back")
        self.assertGreater(back.y, 300)
        made._go(-1)  # Shift+Tab from the top: the last thing, which has to come into sight
        self.assertEqual(made._at, made.spots[-1].key)
        self.assertGreater(made.cv.yview()[0], 0)
        event = self.at(back)
        event.y -= round(made.cv.canvasy(0))
        made._press(event)
        made._release(event)
        self.assertEqual(self.pressed, [("back", "")])
        self.assertFalse(self.in_sight(self.draw(plain("getting"), WINDOW)).slider.winfo_manager())

    def test_whoever_has_scrolled_reads_on_where_they_are(self):
        """The numbers of a setup change every second, and with them the length of a line."""
        made = self.draw(running(), WINDOW, most=150)
        made.cv.yview_moveto(0.3)
        there = made.cv.canvasy(0)
        self.assertGreater(there, 0)
        longer = running()
        longer.lines = [*longer.lines, "One more line that this look has brought."]
        made.update(longer)
        self.assertAlmostEqual(made.cv.canvasy(0), there, delta=2)
        made.update(plain("ways"))
        self.assertEqual(made.cv.canvasy(0), 0, "another screen begins at its top")

    def test_a_menu_comes_under_its_row_wherever_that_is(self):
        made, offered = self.draw(running(), WINDOW, most=150), []
        with patch.object(setup_draw.cw, "popup", side_effect=lambda _cv, _menu, offset: offered.append(offset)):
            row = self.spot(made, "row", part="change")
            made._offer(row)
            made.cv.yview_moveto(0.3)
            made._offer(row)
        self.assertGreater(made.cv.canvasy(0), 0)
        self.assertEqual(offered[0][1] - offered[1][1], round(made.cv.canvasy(0)))


class Mouse(DrawCase):
    def test_a_press_goes_out_with_what_the_screen_is_about(self):
        made = self.draw(v.view(t.Wish(lesson={"sky": "done"}), t.look(items=t.items(engine="done", small="done", people="failed:notfound@0"))))
        self.click(made, self.spot(made, "more", "without"))
        self.assertEqual(self.pressed, [("without", "people")])

    def test_a_slip_beside_the_button_counts_and_a_change_of_mind_does_not(self):
        made = self.draw(running())
        pause = self.spot(made, "more", "pause")
        self.click(made, pause, dy=pause.h / 2 + 5)
        self.assertEqual(self.pressed, [("pause", "")])
        self.click(made, pause, dy=pause.h / 2 + 40)
        self.assertEqual(self.pressed, [("pause", "")])

    def test_the_second_click_of_a_double_click_is_not_for_the_next_screen(self):
        made = self.draw(plain("plan"), calm=True)
        self.click(made, self.spot(made, "main"))
        self.assertEqual(self.pressed, [])
        made._came = 0.0
        self.click(made, self.spot(made, "main"))
        self.assertEqual(self.pressed, [("start", "")])
        made.update(plain("ways"))
        self.click(made, self.spot(made, "main"))
        self.assertEqual(len(self.pressed), 1)

    def test_a_row_offers_before_it_does(self):
        made = self.draw(running())
        offered = []
        with patch.object(setup_draw.cw, "popup", side_effect=lambda _cv, menu, offset: offered.append((menu.entrycget(0, "label"), menu))):
            self.click(made, self.spot(made, "row", part="small"))
            self.click(made, self.spot(made, "row", part="select"))
        self.assertEqual([words for words, _menu in offered], ["Take it off, 196 MB", "Get it first"])
        self.assertEqual(self.pressed, [])
        offered[1][1].invoke(0)
        self.assertEqual(self.pressed, [("first", "select")])

    def test_only_what_can_be_pressed_looks_like_it(self):
        made = self.draw(running())
        rows = [s.part for s in made.spots if s.kind == "row"]
        self.assertEqual(rows, ["small", "select", "change"])  # not the engine, and not what is loading right now
        made._move(self.at(self.spot(made, "row", part="select")))
        self.assertEqual(str(made.cv.cget("cursor")), "hand2")
        made._move(SimpleNamespace(x=2, y=2))
        self.assertEqual(str(made.cv.cget("cursor")), "")

    def test_the_cross_is_on_the_card_only(self):
        self.click(made := self.draw(running()), self.spot(made, "cross"))
        self.assertEqual(self.pressed, [("close", "")])
        self.assertEqual([s for s in self.draw(plain("plan"), WINDOW).spots if s.kind == "cross"], [])

    def test_names_and_licenses_lead_to_their_pages(self):
        made = self.draw(plain("what"), WINDOW)
        self.click(made, self.spot(made, "link", "link", "engine"))
        self.click(made, self.spot(made, "link", "link", "engine.license"))
        self.assertEqual(self.pressed, [("link", "engine"), ("link", "engine.license")])

    def test_a_card_is_dragged_by_its_background_only(self):
        made = self.draw(running())
        made._press(self.at(self.spot(made, "more", "pause")))
        self.assertTrue(made.cv.no_drag)
        made._press(SimpleNamespace(x=3, y=3))
        self.assertFalse(made.cv.no_drag)

    def test_hints(self):
        made = self.draw(running())
        self.assertEqual(made._tip(self.at(self.spot(made, "more", "pause"))), w.HINT["pause"])
        self.assertEqual(made._tip(SimpleNamespace(x=2, y=2)), "")
        made = self.draw(plain("service"))
        self.assertEqual(made._tip(self.at(self.spot(made, "more", "off"))), f"Deletes the AI engine and its parts, which frees {FILL['n']}. Roodini asks once more before it does.")

    def test_what_gets_installed_begins_in_plain_words(self):
        """"ComfyUI, inpaint nodes, LaMa, Hugging Face. That is Greek to me": the three sentences she wanted stood between folders."""
        made = self.draw(plain("what"), WINDOW)
        texts = [(spec[2], spec[3], spec[4]) for spec in made._specs if spec[0] == "text"]
        table = next(y for y, words, _font in texts if words.startswith("PhotoCraft, the photo editor"))
        before = " ".join(words for y, words, _font in texts if y < table)
        for word in ("free", "no account", "other programs alone", "take it off again"):
            self.assertIn(word, before)
        self.assertNotRegex(before, r"AppData|ComfyUI|address|\\")
        self.assertLessEqual(before.count("."), 3 + before.count(" GB") * 1)
        self.assertEqual({font for y, words, font in texts if "address named" in words}, {"tiny"})
        self.assertEqual(made._tip_area(2, 2), None)


class Keyboard(DrawCase):
    def test_enter_presses_the_bright_button_but_not_at_once(self):
        """An Enter may still come from the black window that was there before."""
        made = self.draw(plain("plan"), WINDOW, calm=True)
        made._enter()
        self.assertEqual(self.pressed, [])
        made._came = 0.0
        made._enter()  # that one still, held down
        self.assertEqual(self.pressed, [])
        ui.enter_is_up(made.cv._root())
        made._enter()
        self.assertEqual(self.pressed, [("start", "")])
        made.press()  # whoever calls it has decided already
        self.assertEqual(len(self.pressed), 2)

    def test_enter_on_a_screen_without_a_bright_button_does_nothing(self):
        self.draw(plain("getting"), WINDOW)._enter()
        self.assertEqual(self.pressed, [])

    def test_tab_reaches_everything_and_begins_after_the_bright_button(self):
        made = self.draw(plain("ready"))
        order = [s.key for s in made.spots]
        self.assertEqual(order[0][0], "cross")
        met = []
        for _ in order:
            made._go(1)
            met.append(made._at)
        self.assertEqual(met[0][:2], ("more", "demo"))
        self.assertEqual(set(met), set(order))
        made._go(-1)
        self.assertEqual(made._at, met[-2])

    def test_enter_and_space_press_what_the_keyboard_is_on(self):
        made = self.draw(plain("ready"))
        made._go(1)
        made._enter()
        made._go(1)
        made._space()
        self.assertEqual(self.pressed, [("demo", ""), ("check", "")])

    def test_the_arrows_choose_and_enter_uses(self):
        made = self.draw(plain("place"), WINDOW)
        self.assertEqual(self.spot(made, "main").words, "Use drive C")
        made._choose(1)
        self.assertEqual(self.spot(made, "main").words, "Use drive D")
        made._choose(1)
        made._enter()
        self.assertEqual(self.pressed, [("use", "D")])

    def test_without_a_choice_the_arrows_go_on_as_tab_does(self):
        made, tabbed = self.draw(plain("ready")), self.draw(plain("ready"))
        for step in (1, 1, -1):
            made._choose(step)
            tabbed._go(step)
            self.assertEqual((made._at, made._ring), (tabbed._at, True))
        for key, step in (("Left", -1), ("Right", 1)):
            with patch.object(made, "_go") as go:
                name = next(line.split("[", 1)[1].split()[0] for line in made.cv.bind(f"<{key}>").splitlines() if "[" in line)
                made.cv.tk.call(name, *["2"] * 19)
                go.assert_called_once_with(step)

    def test_escape_is_back_or_the_cross(self):
        for key, action in (("ways", "back"), ("service", "back"), ("ready", "close"), ("sky.paint", "close")):
            self.draw(plain(key)).escape()
            self.assertEqual(self.pressed[-1], (action, ""))

    def test_the_window_takes_the_keyboard_and_the_card_does_not(self):
        with patch.object(tk.Canvas, "focus_set") as focus:
            self.draw(plain("plan"), CARD)
            focus.assert_not_called()
            self.draw(plain("plan"), WINDOW)
            focus.assert_called_once()


class Details(DrawCase):
    LOG = tuple(f"line {i}" for i in range(40))

    def test_they_open_under_the_page_and_go_again(self):
        made = self.draw(plain("damaged"))
        low = made.size[1]
        opened = plain("damaged")
        opened.log = self.LOG
        self.assertTrue(made.update(opened))
        self.assertGreater(made.size[1], low + 100)
        self.assertTrue(made.update(plain("damaged")))
        self.assertEqual(made.size[1], low)

    def test_the_text_is_all_there_and_is_copied_whole(self):
        opened = plain("damaged")
        opened.log = self.LOG
        made = self.draw(opened)
        text = next(c for c in made._log.winfo_children() if isinstance(c, tk.Text))
        self.assertEqual(text.get("1.0", "end-1c").splitlines(), list(self.LOG))
        said = []
        with patch.object(made.cv, "clipboard_clear"), patch.object(made.cv, "clipboard_append", said.append):
            self.assertEqual(made._copy(), "Copied")
        self.assertEqual(said, ["\n".join(self.LOG)])

    def test_the_keyboard_finds_its_way_back_from_the_text(self):
        opened = plain("damaged")
        opened.log = self.LOG
        made = self.draw(opened)
        text = next(c for c in made._log.winfo_children() if isinstance(c, tk.Text))
        with patch.object(tk.Text, "tk_focusPrev", return_value=made.cv), patch.object(made.cv, "focus_set") as focus:
            self.assertEqual(made._back_from(text), "break")
        focus.assert_called_once()
        self.assertTrue(text.bind("<Shift-Tab>"))


class Pieces(DrawCase):
    def test_a_path_breaks_at_a_separator_and_loses_nothing(self):
        font = setup_draw._fonts(self.root)["body"]
        path = r"C:\Users\Rosamunde\AppData\Local\Programs\Something quite long\Roodini\ComfyUI_windows_portable"
        lines = wrapped("It goes into " + path + ".", font, 200)
        self.assertEqual("".join(lines).replace(" ", ""), ("It goes into " + path + ".").replace(" ", ""))
        self.assertTrue(all(font.measure(line) <= 200 for line in lines))
        self.assertTrue(any(line.endswith("\\") for line in lines))
        self.assertEqual(wrapped("", font, 100), [])
        words = "One in the same network, with ComfyUI running on it."
        for width in range(120, 330, 7):  # wherever the line breaks, no word stands alone at the end
            lines = wrapped(words, font, width)
            self.assertEqual(" ".join(lines), words)
            self.assertTrue(len(lines) == 1 or " " in lines[-1], lines)
            self.assertTrue(all(font.measure(line) <= width for line in lines))
        self.assertEqual("".join(wrapped("x" * 90, font, 100)), "x" * 90)

    def test_a_bar_shows_its_share(self):
        def lit(share):
            image = bar_image(200, 5, share, "#ffffff")
            return sum(1 for x in range(200) if image.getpixel((x, 2)) == (255, 255, 255))

        self.assertEqual([lit(0), lit(1)], [0, 200])
        self.assertAlmostEqual(lit(0.5), 100, delta=2)
        self.assertGreater(lit(0.001), 2, "the first bytes are seen too")


if __name__ == "__main__":
    unittest.main()
