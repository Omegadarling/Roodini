# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.53, hints with pictures: every control of the bars and cards has one, it shows its title, its picture and why the
control is off, Settings switches them, and F1 opens the guide at their section.

The windows are those of test_v52_show: withdrawn, on a made-up screen, with a pointer of their own. No key is ever
registered and no browser opened: Windows and the browser are stand-ins."""

import dataclasses
import inspect
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import key_ring  # noqa: E402, F401  (no test asks for real keys)
import test_canvas_results as reviews  # noqa: E402
import test_set_up_around as around  # noqa: E402
import test_v52_show as show  # noqa: E402
from PIL import Image  # noqa: E402
from roodini_photocraft import bar as bar_module  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_bar,
    canvas_engine,
    canvas_help,
    canvas_live,
    canvas_model_list,
    canvas_pictures,
    canvas_recents,
    canvas_results,
    canvas_save,
    canvas_say,
    canvas_start,
    canvas_strip,
    canvas_tools,
    cloud_settings,
    howto,
    layer_scope,
    next_step,
    outcome,
    quick_mask,
    save_picture,
    scale,
    tether,
    ui,
    updates,
    versions,
    win_shortcut,
)
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft.howto import HINTS, Hint, hint  # noqa: E402
from roodini_photocraft.service import JobState  # noqa: E402
from roodini_photocraft.tips import KEEP_FIRST, TOGGLE_KEYS  # noqa: E402

GUIDE = next(page for page in (ROOT / "src" / "README.md", ROOT / "README.md") if page.is_file())
# The setup's own card has words of its own for its buttons, and some say it all by themselves (setup_words.HINT).
ITS_OWN_WORDS = {"guide"}
# On the bar of Select and in rarer states of the Remove bar, which this test does not build.
ON_THE_BARS = ("select.pick", "select.find", "select.edges", "select.intersect", "remove.method.own", "bar.selected")
ALSO = ("select.model", "select.undo", "select.parts", "select.both")  # these stand on a card too, or on a strip
# No hint needed: what they do is all there is to say.
PLAIN = {"Done", "Cancel", "Close", "Got it", canvas_help.NEWS_LINK + "   ›"}
# On these work cards some are off without a word why: at an end of their row, or while something is made. "": the cards of
# the results and of a running job.
QUIET = {"panel:references": {"\u2191", "\u2193", "+ Add image"}, "": {"\u2039", "+ More", "Waiting for preview"}}


def every(root):
    for child in root.winfo_children():
        yield child
        yield from every(child)


def labels(window):
    """What a hint says, one line for each label. A picture is "[width x height]"."""
    found = [w for w in every(window) if isinstance(w, tk.Label)]
    return [w["text"] or "[{} x {}]".format(*(w.tk.call("image", which, w["image"]) for which in ("width", "height")))
            for w in found]


class TheTable(unittest.TestCase):
    def test_every_picture_and_section_exists_and_every_picture_is_used(self):
        have = {file.stem for file in howto.picture("x").parent.iterdir()}
        self.assertEqual({picture for _title, _text, picture, _topic in HINTS.values()} - {""}, have)
        sections = set(re.findall(r'<a id="help-([\w-]+)"></a>', GUIDE.read_text("utf-8")))
        self.assertEqual({topic for _title, _text, _picture, topic in HINTS.values()} - sections, set())

    def test_the_pictures_are_twice_the_size_they_show_at(self):
        back = tuple(int(ui.TIP_BG[i:i + 2], 16) for i in (1, 3, 5))
        for file in howto.picture("x").parent.iterdir():
            with self.subTest(file.name), Image.open(file) as picture:
                self.assertEqual((file.suffix, picture.size), (".jpg", (2 * ui.TIP_PICTURE, 300)))
                corner = picture.convert("RGB").getpixel((0, 0))  # rounded, on the hint's own ground
                self.assertLess(max(abs(a - b) for a, b in zip(corner, back, strict=True)), 8, corner)

    def test_nothing_makes_the_pictures_a_package(self):
        self.assertFalse((howto.picture("x").parent / "__init__.py").exists())  # it would hide howto.py


class TheWindow(show.HintRig):
    """What a hint shows, with every rule of a tooltip kept (test_v52_show)."""

    def setUp(self):
        super().setUp()
        self.window = self.card(500, 700, 600, 100)
        self.told = []

    def help(self, works=True):
        self.root._roodini_help = lambda topic: bool(self.told.append(topic)) or works

    def give(self, text, **places):
        self.control = self.button(self.window, text=text, **places)
        return self.control

    def rest(self, control=None):
        self.move(control or self.control)
        self.shown()
        return labels(self.tips.window)

    def test_title_text_picture_and_the_key(self):
        self.help()
        about = hint("remove.exact")
        self.give(about)
        self.assertEqual(self.rest(), [about.title, str(about), "[264 x 150]", "F1", "shows this in the guide"])
        self.assertEqual(self.told, ["select-exact"])
        box, control = self.box(self.window), self.hint()
        self.assertFalse(show.overlap(box, control))
        self.away()
        self.assertEqual(self.told, ["select-exact", ""])

    def test_a_plain_text_is_as_it_was(self):
        self.help()
        self.give("Pros: fast.\nCons: soft.")
        self.move(self.control)
        self.assertEqual(self.shown(), "Pros: fast.\nCons: soft.")
        self.assertEqual([type(w) for w in self.tips.window.winfo_children()], [tk.Label])
        self.away()
        self.assertEqual(self.told, [])  # nothing of it is in the guide

    def test_without_a_guide_there_is_no_such_line(self):
        for works in (None, False):
            if works is not None:
                self.help(works)
            self.give(hint("results.more"))
            self.assertEqual(self.rest(), ["More results", str(hint("results.more"))])
            self.away()

    def test_the_size_follows_the_interface(self):
        self.addCleanup(scale.set_scale, 1.0)
        scale.set_scale(1.5)
        self.give(hint("results.hold"))
        self.assertIn("[396 x 225]", self.rest())

    def test_off_says_what_it_is_for_then_why(self):
        button = self.give(hint("remove.grow", pixels=4))
        cw.enable(button, False, "Select something first.")
        self.move(button)
        self.shown()
        found = [w for w in every(self.tips.window) if isinstance(w, tk.Label) and w["text"]]
        self.assertEqual([w["text"] for w in found],
                         ["Make the selection larger", str(hint("remove.grow", pixels=4)), "Select something first."])
        self.assertEqual([w["fg"] for w in found], [ui.TEXT, ui.TEXT, ui.TIP_WHY])
        self.away()
        cw.enable(button, True)
        self.assertNotIn("Select something first.", self.rest(button))

    def test_the_reason_never_costs_the_rest_of_it(self):
        about = hint("card.references")
        off = ui.tip_off(about, "Wait.")
        self.assertEqual((off, off.title, off.topic, off.reason), (about, "Pictures to follow", "references", "Wait."))
        self.assertIs(ui.tip_off(about, ""), about)
        self.assertEqual(ui.tip_off(about, str(about)).reason, "")
        self.assertEqual(ui.tip_off("What it does.", "Wait."), "What it does.\nWait.")

    def test_a_reason_that_comes_while_it_is_there(self):
        # Its words are the same: the hint still has to be made anew, whether it shows or is waited for.
        button = self.give(hint("card.make"))
        self.assertNotIn(KEEP_FIRST, self.rest())
        cw.enable(button, False, KEEP_FIRST)
        self.move(button, 7, 6)
        self.until(lambda: self.tips.window is not None and KEEP_FIRST in labels(self.tips.window))
        self.assertIn(KEEP_FIRST, labels(self.tips.window))

    def test_a_reason_goes_with_what_it_was_about(self):
        """"Wait until the object is selected." stayed over What now?, which could be pressed by then."""
        button = self.give(hint("select.next"))
        cw.enable(button, False, "Wait until the object is selected.")
        self.assertIn("Wait until the object is selected.", self.rest())
        cw.enable(button, True)
        self.until(lambda: self.tips.window is None)
        self.assertIsNone(self.tips.window)
        self.move(button, 7, 6)
        self.until(lambda: self.tips.window is not None)
        self.assertEqual(labels(self.tips.window)[:2], [hint("select.next").title, str(hint("select.next"))])

    def test_left_out_where_there_is_no_room(self):
        about = hint("mode.expand")
        for height, pictured in ((700, True), (1000, False)):
            with self.subTest(height=height):
                window = self.card(5, 1190 - height, 1990, height)  # as wide as the screen: only above it is room
                self.give(about)
                control = self.button(window, 900, 200, text=about)
                said = self.rest(control)
                self.assertEqual("[264 x 150]" in said, pictured, said)
                self.assertEqual(said[:2], [about.title, str(about)])
                self.assertEqual(self.hint()[3], self.box(window)[1] - ui.TIP_GAP)  # above it, both times
                self.away()
                window.destroy()

    def test_the_picture_never_costs_the_nearness(self):
        # Results wait on a screen at 150%: with its picture a tool's hint found room only at the far end of their card.
        window = self.card(40, 150, 1900, 600)  # 142 px above it, 442 below it, nothing beside it
        about = hint("mode.expand")
        for y, pictured in ((40, False), (540, True)):
            with self.subTest(y=y):
                control = self.button(window, 100, y, text=about)
                said = self.rest(control)
                self.assertEqual("[264 x 150]" in said, pictured, said)
                self.assertEqual(said[:2], [about.title, str(about)])
                place, card = self.hint(), self.box(window)
                self.assertLess(ui._away(self.pointer, place[:2], place[2] - place[0], place[3] - place[1]),
                                ui.TIP_REACH)
                self.assertEqual(place[1] if pictured else place[3],
                                 card[3] + ui.TIP_GAP if pictured else card[1] - ui.TIP_GAP)
                self.away()
                control.destroy()
        self.windows.discard(str(window))
        # Deep in a large card no place beside it is near: the words alone lie on it, just below the control.
        control = self.button(self.card(5, 500, 1990, 690), 900, 400, text=about)
        self.assertNotIn("[264 x 150]", self.rest(control))
        self.assertEqual(self.hint()[1], self.box(control)[3] + ui.TIP_GAP)
        self.away()
        # On the one bar the words alone would lie no nearer: then the picture stays.
        self.root._roodini_tip_zone = lambda window: (*self.box(window)[:2], self.box(window)[2] + 3, self.box(window)[3])
        self.assertIn("[264 x 150]", self.rest(control))
        place = self.hint()
        self.assertGreater(self.pointer[1] - place[3], ui.TIP_REACH)
        self.away()
        self.button(self.card(800, 250, 300, 60), 5, 5, text="Another bar.")  # but not over this one
        self.assertNotIn("[264 x 150]", self.rest(control))

    def test_the_picture_never_covers_another_bar(self):
        # The toolbar docked at the top, the tool's bar a little below it: room for the words, not for the picture.
        tools, about = self.card(500, 10, 660, 54), hint("mode.expand")
        control = self.button(tools, 100, 10, text=about)
        below = self.card(500, 155, 620, 120)
        self.assertIn("[264 x 150]", self.rest(control))  # a window without a hint of its own does not count
        self.assertTrue(show.overlap(self.hint(), self.box(below)))
        self.away()
        self.button(below, 10, 10, text="Something else.")
        self.assertNotIn("[264 x 150]", self.rest(control))
        self.assertLess(self.hint()[3], self.box(below)[1] + ui.TIP_GAP)
        self.away()
        self.windows.discard(str(below))  # and one that is hidden covers nothing
        self.assertIn("[264 x 150]", self.rest(control))
        bottom = self.hint()[3]
        self.away()
        self.put_on(below)
        for over, pictured in ((ui.TIP_GAP - 1, True), (ui.TIP_GAP + 1, False)):  # it may touch the rim of the other
            below.geometry(f"+{show.SCREEN[0] + 500}+{bottom - over}")
            self.root.update()
            self.assertEqual("[264 x 150]" in self.rest(control), pictured, over)
            self.away()

    def test_no_room_even_for_the_words(self):
        window = self.card(5, 5, 1990, 1190)
        control = self.button(window, 900, 600, text=hint("mode.expand"))
        self.assertNotIn("[264 x 150]", self.rest(control))
        self.assertFalse(show.overlap(self.box(control), self.hint()))  # on the card, never on the control

    def test_words_only_and_off(self):
        about = hint("results.compare")
        explain = Mock()
        self.give(about)
        cw.enable(self.control, False, KEEP_FIRST, explain)
        ui.set_hints(self.root, "words")
        self.assertEqual(self.rest(), [about.title, str(about), KEEP_FIRST])
        ui.set_hints(self.root, "off")
        self.assertIsNone(self.tips.window)  # at once
        self.away()
        self.move(self.control)
        self.none_comes()
        self.press(self.control)
        self.release(self.control)
        self.run_for(0.05)
        explain.assert_called_once_with(KEEP_FIRST)  # a click still says why
        self.away()
        for unknown in ("pictures", None, "everything"):
            ui.set_hints(self.root, unknown)
            self.assertIn("[264 x 150]", self.rest())
            self.away()

    def test_the_last_six_pictures_stay_open(self):
        names = sorted({picture for _title, _text, picture, _topic in HINTS.values()} - {""})[:8]
        opened = []
        real = Image.open
        with patch.object(ui.Image, "open", side_effect=lambda file: opened.append(Path(file).stem) or real(file)):
            for name in (*names, names[-1], names[2], names[0]):
                self.give(Hint("Words.", "Title", name))
                self.assertIn("[264 x 150]", self.rest())
                self.away()
        self.assertEqual(opened, [*names, names[0]])  # the first was forgotten, the others were still there
        self.assertEqual(len(self.tips._pictures), 6)

    def test_a_picture_that_is_missing(self):
        self.give(Hint("Words.", "Title", "nothing-by-that-name"))
        self.assertEqual(self.rest(), ["Title", "Words."])

    def test_f1_is_no_use_of_the_control(self):
        # Tk gives the keys only to a window on the screen, so they are handed on here (as in test_v52_show).
        self.help()
        self.give(hint("results.keep"))
        self.rest()
        self.tips._key(SimpleNamespace(widget=self.control, keysym="F1"))
        self.assertIsNotNone(self.tips.window)
        self.tips._key(SimpleNamespace(widget=self.control, keysym="space"))  # any other key takes the hint away
        self.assertIsNone(self.tips.window)
        self.away()
        self.told.clear()
        self.rest()
        ui.answer_tip(self.root)
        self.assertIsNone(self.tips.window)
        self.assertEqual(self.told, ["results", ""])
        self.move(self.control, 9, 8)
        self.none_comes()  # it has done its work here
        self.away()
        self.rest()


class OnTheBar(show.HintsOnTheBar):
    """The real bars over a stand-in PhotoCraft, and F1 between Roodini and Windows."""

    def setUp(self):
        super().setUp()
        self.tether = self.fixture.tether
        self.tether.has.return_value = True
        self.tether.pressed.return_value = False
        self.tether.focused_thread.return_value = 5
        self.guide = patch.object(self.bar, "open_guide").start()
        self.addCleanup(patch.stopall)
        self.tether.want.reset_mock()

    def tearDown(self):
        del self.tether, self.guide
        super().tearDown()

    def wanted(self):
        return [call.args for call in self.tether.want.call_args_list]

    def key(self):
        """One tick of the Bar in which F1 was pressed."""
        self.tether.pressed.side_effect = lambda name: name == "help"
        self.tether.toggle_pressed.return_value = False
        self.bar._drain()
        self.no_timers()
        self.tether.pressed.side_effect = lambda _name: False

    def test_f1_only_while_a_hint_shows(self):
        cv = self.ws.strips["operations"].cv
        self.assertEqual(self.wanted(), [])
        self.move(cv, 394, 27)
        self.assertIn("F1\nshows this in the guide", self.shown())
        self.assertEqual(self.wanted(), [("help", True)])
        self.key()
        self.guide.assert_called_once_with("edit")
        self.assertIsNone(self.tips.window)
        self.assertEqual(self.wanted(), [("help", True), ("help", False)])
        self.move(cv, 396, 25)
        self.none_comes()  # it lies over the browser otherwise
        self.move(cv, 600, 27)
        self.shown()
        self.key()
        self.guide.assert_called_with("remove")

    def test_a_key_pressed_just_before_the_hint_went(self):
        self.move(self.ws.strips["operations"].cv, 394, 27)
        self.shown()
        self.away()
        self.key()
        self.guide.assert_called_once_with("edit")

    def test_no_f1_line_when_the_key_is_refused(self):
        cv = self.ws.strips["operations"].cv
        self.move(cv, 394, 27)
        self.assertIn("F1", labels_of(self))
        self.away()
        self.tether.has.return_value = False  # another program has it
        self.move(cv, 394, 27)
        self.assertNotIn("F1", labels_of(self))
        self.assertEqual(self.wanted()[-1], ("help", True))  # asked for again: that program may have gone
        self.away()
        self.tether.has.return_value, self.tether.focused_thread.return_value = True, 0  # a third program is in front
        self.move(cv, 394, 27)
        self.assertNotIn("F1", labels_of(self))

    def test_elsewhere_while_roodini_has_the_keyboard(self):
        # macOS and Linux: no key can be had from PhotoCraft, but Roodini's own windows get theirs.
        self.tether.available, self.tether.has.return_value = False, False
        cv = self.ws.strips["operations"].cv
        for focus, works in ((None, False), (cv, True)):
            with self.subTest(works=works), patch.object(self.root, "focus_get", return_value=focus):
                self.move(cv, 394, 27)
                self.assertEqual("F1" in labels_of(self), works)
                self.away()
        self.assertIsNone(self.bar._help_here(None))  # without a hint F1 is nobody's
        self.move(cv, 394, 27)
        self.shown()
        self.assertEqual(self.bar._help_here(None), "break")
        self.guide.assert_called_once_with("edit")
        with patch.object(self.root, "focus_get", side_effect=KeyError("popdown")):  # an open menu
            self.assertFalse(self.bar._help_key("edit"))

    def test_the_setting_holds_from_the_first_moment(self):
        self.assertNotIn("hints", self.bar.prefs)
        for saved in (None, "words"):  # a new profile, and one where it was chosen
            if saved is not None:
                self.bar.prefs["hints"] = saved
                self.bar._save_prefs()
            with (self.subTest(saved=saved), patch.object(bar_module.ui, "set_hints") as told,
                  patch.object(bar_module.Bar, "_build", side_effect=InterruptedError),
                  self.assertRaises(InterruptedError)):
                bar_module.Bar(self.service, self.bar.watcher, "", self.bar.settings_file.parent)
            self.assertEqual(told.call_args.args[1], saved)
        self.no_timers()

    def tick(self):
        """A regular look of the Bar, as far as it is about hints."""
        with (patch.object(self.bar, "_follow"), patch.object(self.bar, "_update"), patch.object(self.ws, "sync"),
              patch.object(self.root, "after")):
            self.bar._tick()

    def test_it_goes_when_another_program_comes_to_the_front(self):
        # Alt+Tab, the pointer left on a control: a hint lies above the windows of every program.
        cv = self.ws.strips["operations"].cv
        self.tick()
        self.move(cv, 394, 27)
        self.shown()
        self.tick()
        self.assertIsNotNone(self.tips.window)
        self.tether.focused_thread.return_value = 0
        self.tick()
        self.assertIsNone(self.tips.window)
        self.assertEqual(self.wanted()[-1], ("help", False))
        self.move(cv, 600, 27)  # that program stays in front, with Roodini in sight beside it
        self.shown()
        self.tick()
        self.assertIsNotNone(self.tips.window)

    def test_a_result_that_waits_does_not_stop_it(self):
        self.fixture._waiting_results()
        self.show()
        keep = next(b for b in show.inside(self.ws.main.body, tk.Button) if b["text"].startswith("Keep only")
                    or b["text"] in ("Keep edit", "Keep result", "Keep"))
        self.move(keep)
        self.assertIn("Keeps the one you see", self.shown())
        self.key()
        self.guide.assert_called_once_with("results")


# These come with the class above and run in test_v52_show.
for name in [name for name in dir(show.HintsOnTheBar) if name.startswith("test_")]:
    setattr(OnTheBar, name, None)


def labels_of(rig):
    rig.shown()
    return labels(rig.tips.window)


class TheSetting(show.Rig):
    def test_settings_choose_it_and_it_holds_at_once(self):
        self.ws.panel("settings")
        button = self.ws.side.hints_choice
        self.assertEqual(button["text"].split(), ["With", "pictures", "▾"])
        self.assertEqual(ui.tip_of(button), hint("settings.hints"))
        for place, kind, words in ((1, "words", "Words only"), (2, "off", "Off"), (0, "pictures", "With pictures")):
            menus = []
            with patch.object(cw, "popup", side_effect=lambda _button, menu, menus=menus, **_: menus.append(menu)):
                button.invoke()
            self.assertEqual([menus[0].entrycget(i, "label") for i in range(3)], ["With pictures", "Words only", "Off"])
            menus[0].invoke(place)
            menus[0].destroy()
            self.assertEqual((ui._tips(self.bar.root).kind, self.bar.prefs["hints"]), (kind, kind))
            self.assertEqual(button["text"].split("   ")[0], words)
            self.assertIn(f'"hints": "{kind}"', self.bar.settings_file.read_text("utf-8"))

    def test_two_ways_to_the_guide(self):
        with patch.object(self.bar, "open_guide") as opened:
            for panel, words in (("settings", "?"), ("help", canvas_help.OPEN_GUIDE)):
                self.ws.panel(panel)
                button = next(b for b in show.inside(self.ws.side.body, tk.Button) if b["text"] == words)
                self.assertEqual(ui.tip_of(button), hint("settings.guide"))
                button.invoke()
                self.assertEqual(opened.call_args.args, ())  # at its top
            self.assertEqual(opened.call_count, 2)


class Keys(unittest.TestCase):
    """win_shortcut: F1 and Esc are borrowed from Windows, for as long as they are wanted and no longer."""

    def setUp(self):
        self.tether = Mock()
        self.tether.focused_thread.return_value = 12
        self.tether.blocked_modifiers.return_value = False
        self.tether.sample_toggle.return_value = False
        self.api = Mock()
        self.api.layout.return_value, self.api.safe.return_value = 17, True
        self.api.register.return_value = self.api.take.return_value = True
        self.api.held.return_value = False
        self.api.messages.return_value = []
        self.keys = win_shortcut.WinToggle(self.tether, self.api)
        self.clock = patch.object(win_shortcut.time, "monotonic", return_value=100.0).start()
        self.addCleanup(patch.stopall)

    def step(self, *messages):
        self.api.messages.return_value = list(messages)
        self.keys._step()

    def test_taken_when_wanted_and_given_back(self):
        self.step()
        self.api.take.assert_not_called()
        self.keys.want("help", True)
        self.step()
        self.step("help")
        self.api.take.assert_called_once_with("help")
        self.assertEqual([self.keys.pressed("help"), self.keys.pressed("help"), self.keys.pressed("escape")],
                         [True, False, False])
        self.keys.want("help", False)
        self.step()
        self.api.give.assert_called_once_with("help")
        self.step()
        self.api.give.assert_called_once()

    def test_f1_works_on_altgr_keyboards(self):
        self.api.safe.return_value = False  # Ctrl+Alt+O writes a letter there, so that one is not taken
        self.keys.want("help", True)
        self.step("help")
        self.api.register.assert_not_called()
        self.api.take.assert_called_once_with("help")
        self.assertTrue(self.keys.pressed("help"))
        self.tether.sample_toggle.assert_called_once()  # and Ctrl+Alt+O works as before

    def test_f1_is_given_back_when_photocraft_loses_the_front(self):
        self.keys.want("help", True)
        self.step()
        self.tether.focused_thread.return_value = 0
        self.step()
        self.api.give.assert_called_once_with("help")
        self.tether.focused_thread.return_value = 12
        self.step()
        self.assertEqual(self.api.take.call_count, 2)

    def test_not_before_it_is_up(self):
        # Held down it repeats: PhotoCraft would take the next Esc for its own and deselect, the browser would open its
        # own help on F1.
        self.keys.want("escape", True)
        self.step("escape")
        self.keys.want("escape", False)
        self.api.held.return_value = True
        self.step()
        self.tether.focused_thread.return_value = 0
        self.step()
        self.api.give.assert_not_called()
        self.api.held.return_value = False
        self.step()
        self.api.give.assert_called_once_with("escape")

    def test_a_refusal_is_known_and_asked_again(self):
        self.api.take.return_value = False
        self.keys.want("help", True)
        self.step()
        self.step()
        self.api.take.assert_called_once()
        self.assertEqual(self.keys.refused, {"help"})
        self.api.take.return_value = True
        self.clock.return_value += win_shortcut.RETRY_S
        self.step()
        self.assertEqual((self.keys.refused, self.keys.taken), (set(), {"help"}))

    def test_an_old_press_opens_nothing(self):
        self.keys.want("help", True)
        self.step("help")
        self.clock.return_value += 1.5
        self.assertFalse(self.keys.pressed("help"))
        self.step("help")
        self.keys.want("help", False)
        self.keys.want("help", True)  # the next hint: that press was not for it
        self.assertFalse(self.keys.pressed("help"))

    def test_both_keys_beside_ctrl_alt_o(self):
        self.keys.want("help", True)
        self.keys.want("escape", True)
        self.step(True, "escape", "help")
        self.assertEqual((self.keys.poll(), self.keys.pressed("escape"), self.keys.pressed("help")), (True,) * 3)
        self.keys.stop.set()
        self.keys._run()  # the end of the worker
        self.assertEqual({call.args for call in self.api.give.call_args_list}, {("help",), ("escape",)})
        self.assertEqual(self.keys.taken, set())

    def test_a_press_in_the_last_moment_is_not_for_the_next_hint(self):
        # Where Ctrl+Alt+O writes a letter nothing else reads what Windows has sent, once the key has gone back.
        sent = []
        self.api.messages.side_effect = lambda: [sent.pop(0) for _ in tuple(sent)]
        self.api.safe.return_value = False
        for leaves in ("the hint goes", "another program comes"):
            with self.subTest(leaves):
                self.keys.want("help", True)
                self.keys._step()
                sent.append("help")
                if leaves == "the hint goes":
                    self.keys.want("help", False)
                else:
                    self.tether.focused_thread.return_value = 0
                self.keys._step()
                self.assertTrue(self.keys.pressed("help"))  # it was for the hint that has just gone
                self.keys.want("help", False)
                self.tether.focused_thread.return_value = 12
                self.clock.return_value += 60
                self.keys.want("help", True)
                self.keys._step()
                self.assertFalse(self.keys.pressed("help"))
                self.keys.want("help", False)
                self.keys._step()

    def test_what_windows_is_asked_for(self):
        native = win_shortcut._Windows.__new__(win_shortcut._Windows)
        native.user = Mock()
        native.user.RegisterHotKey.return_value = 1
        native.user.GetAsyncKeyState.return_value = -32768
        self.assertTrue(native.take("help"))
        self.assertTrue(native.take("escape"))
        ids = [call.args[1] for call in native.user.RegisterHotKey.call_args_list]
        self.assertEqual([call.args[2:] for call in native.user.RegisterHotKey.call_args_list],
                         [(0x4000, 0x70), (0x4000, 0x1B)])  # no modifier, no repeat
        self.assertEqual(len({*ids, win_shortcut._ID}), 3)
        native.give("escape")
        native.user.UnregisterHotKey.assert_called_once_with(None, ids[1])
        self.assertTrue(native.held("help"))
        native.user.GetAsyncKeyState.assert_called_once_with(0x70)
        sent = [(ids[0], 0x70 << 16), (win_shortcut._ID, 0x4F << 16 | 3), (ids[1], 0x1B << 16), (ids[1], 0x70 << 16)]

        def peek(message, *_args):
            if not sent:
                return 0
            message._obj.wParam, message._obj.lParam = sent.pop(0)
            return 1

        native.user.PeekMessageW.side_effect = peek
        self.assertEqual(list(native.messages()), ["help", True, "escape"])

    def test_the_tether_asks_the_worker(self):
        found = tether.Tether.__new__(tether.Tether)
        self.assertEqual((found.want("help", True), found.has("help"), found.pressed("help")), (False,) * 3)
        found.shortcut = self.keys
        self.keys.worker = Mock()
        self.assertTrue(found.want("help", True))
        self.assertFalse(found.want("escape", False))
        self.assertEqual(self.keys.wanted, {"help"})
        self.step("help")
        self.assertEqual((found.has("help"), found.pressed("help"), found.pressed("help")), (True, True, False))
        self.keys.refused.add("help")
        self.assertFalse(found.has("help"))
        self.assertFalse(found.want("help", True))
        self.keys.worker.is_alive.return_value = False  # it ended: nobody would take or give anything
        self.assertEqual((found.want("escape", True), found.has("escape")), (False, False))


class Cards(show.Rig):
    """The cards over a stand-in PhotoCraft. The tools work on another computer until ``own_engine``."""

    @staticmethod
    def on_card(widget, body):
        while widget is not body:
            if not widget.winfo_manager():
                return False
            widget = widget.master
        return True

    def panel_of(self, name):
        self.ws.panel(name)
        self.assertEqual(self.ws.side_key, name)
        return self.ws.side.body

    def own_engine(self, setup=None, **facts):
        """From now on the tools work on this computer's own AI engine, in front of somebody who has not used the setup, or
        with ``setup``. ``facts``: what the toolbars find there."""
        self.ws.panel(None)
        self.service.app.settings.remote_fibo = False
        self.service.app_for.side_effect = lambda _mode: self.service.app
        self.service.setup = setup or around.setup_at()
        self.bar.refresher.get.return_value = {"models": {}, "rows": [], **facts}

    def button(self, body, words, kind=tk.Button):
        """The control in ``body`` with ``words``; the arrow of a menu does not count."""
        return next(b for b in show.inside(body, kind) if self.on_card(b, body)
                    and " ".join(b["text"].split()).rstrip(" ▾›") == words)


class NoMoreThanItDoes(Cards):
    """A hint promises what its control does here, where the table's words are meant for another case."""

    def run_hint(self):
        return ui.tip_of(next(b for b in show.inside(self.ws.main.body, tk.Button) if b["text"].strip() == "Run edit"))

    def test_run_on_the_whole_picture(self):
        self.ws.navigate("fill")
        self.assertEqual(self.run_hint(), hint("go.fill"))
        with patch.object(canvas_tools.canvas_cloud, "whole_edit", return_value=True):
            self.ws.sync()
            about = self.run_hint()
            self.assertEqual(about, "Changes the whole picture the way you wrote it. You then choose one of the "
                                    "results.")
            self.assertEqual((about.title, about.picture, about.topic), ("Run edit", "edit", "edit"))
        self.ws.sync()
        self.assertEqual(self.run_hint(), hint("go.fill"))

    def test_the_settings_of_each_tool(self):
        for mode in ("generate", "fill", "expand"):
            with self.subTest(mode=mode):
                self.ws.navigate(mode)
                about = next(tip for tip in map(ui.tip_of, show.inside(self.ws.main.body, tk.Button))
                             if isinstance(tip, Hint) and tip.title == "Settings for every run")
                self.ws.panel("advanced")
                amount = "Change amount" in [b["text"] for b in show.inside(self.ws.side.body, tk.Checkbutton)]
                self.assertEqual(("how much may change" in about, "avoid" in about, "seed" in about),
                                 (amount, True, True))
                self.assertEqual(amount, mode == "fill")
                self.ws.panel(None)

    def test_the_green_button_of_the_refine_card(self):
        self.ws.navigate("select")
        self.ws.panel("refine")
        button = self.ws._refiner.apply
        shown = [button["text"]]  # nothing read yet: Refresh
        for label, title, words in (("Refresh", "Refresh", "Reads the picture again"),
                                    ("Select object", "Select the object", "what you clicked or boxed"),
                                    ("Pick an object", "Pick an object", "Then click"),
                                    ("Apply mask", "Use this selection", "Puts it into PhotoCraft")):
            button.configure(text=label)
            about = ui.tip_of(button)
            self.assertEqual(about.title, title)
            self.assertIn(words, about)
            shown.append(label)
        self.assertIn(shown[0], shown[1:])

    def test_check_and_stop_on_this_computers_own_engine(self):
        check = ui.tip_of(self.button(self.panel_of("engine"), "Check"))
        self.assertEqual(check, hint("computer.check"))
        self.own_engine(comfy_ok=True)
        settings = self.service.app.settings
        for starts in (True, False):  # Start the AI engine with PhotoCraft
            settings.autostart = starts
            with self.subTest(starts=starts):
                check = ui.tip_of(self.button(self.panel_of("engine"), "Check"))
                self.assertIn("AI engine on this computer", check)
                self.assertEqual("Roodini starts it first" in check, starts)
                stop = ui.tip_of(self.button(self.panel_of("local_engine"), canvas_engine.STOP_ENGINE))
                self.assertEqual((stop == hint("engine.stop"), "does not start it again" in stop), (starts, not starts))
                self.assertEqual((check.title, stop.title), ("Check", "Stop the AI engine"))

    def test_the_lists_are_those_of_the_tools_computer(self):
        for here in (False, True):
            if here:
                self.own_engine(comfy_ok=True)
            body = self.panel_of("models")
            installed, available = (ui.tip_of(self.button(body, words)) for words in ("Installed", "Available"))
            if here:
                self.assertEqual((installed, available), (hint("models.installed"), hint("models.available")))
            else:
                self.assertEqual(installed, "The models Studio has.")
                self.assertIn("cannot get models for Studio", available)
            self.assertEqual((installed.topic, available.topic), ("models", "models"))

    def test_a_computer_for_one_tool(self):
        known = {"shared": "Studio", "servers": [{"name": "Studio", "id": "studio"}],
                 "choices": [{"name": "Studio", "id": "studio", "modes": canvas_engine.MODES}],
                 "routes": dict.fromkeys(canvas_engine.MODES, "studio")}
        for each in (False, True):
            with patch.object(self.service.routes, "describe", return_value={**known, "enabled": each}):
                other = ui.tip_of(self.button(self.panel_of("reconnect"), "Choose another computer"))
                self.assertEqual(other == hint("computer.other"), not each)
                self.assertEqual("The others stay" in other, each)
                body = self.panel_of("engine")
                rows = [ui.tip_of(b) for b in show.inside(body, tk.Button) if b["text"].startswith("Studio")]
                self.assertEqual(rows, [hint("computer.tool").but("It then does the AI work for Edit and Expand."
                                                                  if mode == "edit" else None)
                                        for mode in canvas_engine.MODES] if each else [hint("computer.choose")])

    def test_what_generation_holds(self):
        """On this computer how long a model works, elsewhere only the edge of an edit: the card and its way in say it."""
        for here in (False, True):
            if here:
                self.own_engine(comfy_ok=True)
            about = ui.tip_of(self.button(self.panel_of("settings"), "Generation"))
            fields = [tip.title for tip in map(ui.tip_of, show.inside(self.panel_of("generation"), tk.Entry))]
            self.assertEqual(("how closely it follows your words" in about, "Only for an Edit" in about), (here, not here))
            self.assertEqual("Steps" in fields, here)

    def test_a_control_that_is_off_says_what_to_do_first(self):
        with patch.object(self.ws, "notice") as told:
            body = self.panel_of("generation")
            edge, _margin, strength = show.inside(body, tk.Scale)
            for words, slider, why in (("Auto-feather selection", edge, canvas_engine.FEATHER_FIRST),
                                       ("Match boundary colors", strength, canvas_engine.MATCH_FIRST)):
                self.assertEqual((str(slider["state"]), ui.tip_of(slider).reason), ("normal", ""))
                self.button(body, words, tk.Checkbutton).invoke()
                self.ws.side.refresh()
                self.assertEqual((str(slider["state"]), ui.tip_of(slider).reason), ("disabled", why))
                self.assertIn(words, why)
                press = show.event(4, 4)
                slider.event_generate("<ButtonPress-1>", x=press.x, y=press.y)
                slider.event_generate("<ButtonRelease-1>", x=press.x, y=press.y)
                self.bar.root.update_idletasks()  # a click says it too, also with the hints switched off
                told.assert_called_with(why)

    def test_the_card_and_the_guide_list_the_same_keys(self):
        guide = GUIDE.read_text("utf-8")
        guide = guide[guide.index('<a id="help-shortcuts"></a>'):]
        guide = guide[:guide.index('<a id="help-words"></a>')]
        for keys, _words in canvas_help.SHORTCUTS:
            for key in keys.split(", "):
                # Undo and the toggle have other names on a Mac, and the guide gives both.
                self.assertIn(f"**{key}**", guide)
        self.assertIn("F1", dict(canvas_help.SHORTCUTS))


class OnTheLines(show.Rig):
    """What the part of the bars asked of the files of this part."""

    def words(self, card):
        return [" ".join(str(w["text"]).split()) for w in show.inside(card.body, tk.Label) if w.winfo_manager()
                and w.master.winfo_manager()]

    def test_quick_mask_is_said_once_in_edit(self):
        self.bar.refresher.get()["models"]["fill"] = [("qwen", "Qwen Edit")]
        self.pc.update(quickMask=True, selection=None)
        self.ws.navigate("fill")
        self.bar._update()
        self.ws.sync()
        self.assertEqual(self.words(self.ws.main).count(quick_mask.WORDS), 1)  # no line there: under Run
        self.ws.told = canvas_say.told(quick_mask.WORDS, actions=("unmask",), tool="fill")
        self.ws.sync()
        self.assertEqual(self.words(self.ws.main).count(quick_mask.WORDS), 1)
        self.assertIn("Leave Quick Mask", [b["text"] for b in show.inside(self.ws.main.body, tk.Button)])
        run = next(b for b in show.inside(self.ws.main.body, tk.Button) if b["text"].strip() == "Run edit")
        self.assertEqual((str(run["state"]), run.why), ("disabled", quick_mask.WORDS))
        self.ws.dismiss()
        self.assertEqual(self.words(self.ws.main).count(quick_mask.WORDS), 1)
        self.ws.told = canvas_say.told("Something else.", tool="fill")  # another line does not say it
        self.ws.sync()
        self.assertEqual(self.words(self.ws.main).count(quick_mask.WORDS), 1)

    def test_less_says_what_it_does(self):
        self.ws.navigate("generate")
        self.ws.told = canvas_say.told("One.", tool="generate", more=(("Two.", "info"),))
        self.ws.sync()
        button = next(b for b in show.inside(self.ws.main.body, tk.Button) if b["text"] == "1 more note")
        self.assertEqual(ui.tip_of(button), hint("line.more"))
        button.invoke()
        self.assertEqual((button["text"], ui.tip_of(button)), ("Less", ""))
        button.invoke()
        self.assertEqual((button["text"], ui.tip_of(button)), ("1 more note", hint("line.more")))

    def test_a_line_is_no_wider_than_the_small_remove_bar(self):
        self.ws.navigate("remove")
        self.ws.told = canvas_say.told("Something went wrong, and your picture was not changed. " * 3, level="fail",
                                       tool="remove", actions=("computer", "again"), detail="why")
        widths = []
        for size in ((1920, 1080), (1000, 700), (1920, 1080)):  # the window is made small and large again meanwhile
            self.fixture.tether.rect.return_value = (0, 0, *size)
            self.ws.sync()
            self.ws.sync()
            widths.append((self.ws.compact, self.ws.said.measure()[0], self.ws.strips["remove"].width))
        self.assertEqual([compact for compact, _line, _bar in widths], [False, True, False])
        self.assertLessEqual(widths[1][1], widths[1][2])
        self.assertGreater(widths[0][1], widths[1][2])
        self.assertEqual(widths[0], widths[2])


class Asked(dict):
    """HINTS, and which of them were used."""

    def __init__(self):
        super().__init__(HINTS)
        self.names = set()

    def __getitem__(self, name):
        self.names.add(name)
        return super().__getitem__(name)


class EveryControl(Cards):
    """The bars and cards, each in the states that show other controls."""

    def setUp(self):
        self.asked = Asked()
        patched = patch.object(howto, "HINTS", self.asked)
        patched.start()
        self.addCleanup(patched.stop)
        super().setUp()
        self.seen, self.walked = 0, set()
        self.bar.refresher.get()["models"].update(
            fill=[("qwen", "Qwen Edit"), ("other", "Painter")], txt2img=[("drawer", "Drawer")],
            remove=[("rorem", "RORem")])

    def tearDown(self):
        del self.asked
        super().tearDown()

    def check(self, body, *without):
        """Every control that shows in ``body`` has a hint, and one that is off says why. ``without``: words on those that
        need none here."""
        card = getattr(getattr(body.winfo_toplevel(), "roodini_card", None), "name", "")
        self.walked.add(card.removeprefix("panel:"))
        for widget in every(body):
            if not self.on_card(widget, body):
                continue
            drawn = isinstance(widget, tk.Canvas) and (str(widget["cursor"]) or hasattr(widget, "tip_text"))
            if not (drawn or isinstance(widget, (tk.Button, tk.Checkbutton, tk.Scale, tk.Entry, tk.Text))):
                continue
            off = not drawn and str(widget["state"]) == "disabled"
            if off and isinstance(widget, tk.Text):
                continue  # words to read: the technical text under Details
            self.seen += 1
            words = str(widget["text"]).strip() if isinstance(widget, (tk.Button, tk.Checkbutton)) else ""
            owner = ui._with_tip(widget)
            tip = ui.tip_of(owner) if owner is not None else ""
            if isinstance(tip, Hint):
                self.assertTrue(tip.title and str(tip) and tip.topic, (widget, words, tip))
                self.assertNotIn("{", tip)
                if off and words not in QUIET.get(card, ()):
                    self.assertTrue(tip.reason, (card, words, tip))
                continue
            closes = getattr(widget, "symbol", None) is ui.icon("close", cw.DIM, scale.px(16), widget.master["bg"])
            self.assertTrue(words in PLAIN | set(without) or closes, (card or str(widget), words, tip))

    def card_of(self, name):
        self.ws.last_layout = None
        self.ws.navigate(name)
        self.bar._fill_models()
        self.ws.sync()
        return self.ws.main.body

    def test_every_control_has_a_hint(self):
        self.toolbars()
        self.prompts()
        self.small_cards()
        self.expand()
        self.refine()
        self.jobs_and_results()
        self.messages()
        self.recent_pictures()
        self.the_models_offer()
        # The cards behind Settings: for tools that work on another computer, then on this one's own AI engine.
        self.settings()
        self.computers()
        self.paid_services()
        self.own_engine(comfy_ok=True)
        self.settings()
        self.the_engine()
        self.the_models()
        self.what_is_missing()
        self.help_and_news()
        self.saving()
        self.a_newer_roodini()
        self.assertGreater(self.seen, 800)
        # No card was left out: one that is added has to be built here too.
        cards = set(re.findall(r'"(\w+)": \w+\.\w+', inspect.getsource(canvas_bar.builder)))
        self.assertGreater(len(cards), 25)
        self.assertEqual(cards - self.walked, ITS_OWN_WORDS)
        # And nothing of the table was forgotten.
        self.bar._pill_tip()
        ours = {name for name in HINTS if name in ALSO or not name.startswith(ON_THE_BARS)}
        # In the place of words.fill, for the models that want it (test_v57_edit); only with letters larger than the screen's
        # own (test_v57_letters); only while the words and the selection disagree, or results wait (test_v57_fourth_edit).
        ours -= {"words.describe", "size.smaller", "edit.select", "job.show"}
        elsewhere = {"mode.select.card", "card.make.card"} if canvas_live.possible(self.bar) else {"mode.select", "card.make"}
        self.assertEqual(ours - self.asked.names - elsewhere, set())

    def toolbars(self):
        for rect in ((0, 0, 1920, 1080), (0, 0, 1000, 700)):
            self.fixture.tether.rect.return_value = rect
            for selection in ([120, 380, 300, 180], None):
                self.pc["selection"] = selection
                self.ws.sync()
                for name, strip in self.ws.strips.items():
                    for *box, action, tip in strip.hits:
                        about = strip.about.get(tuple(box), tip)  # of a control that is off, ``tip`` is the reason
                        self.assertIsInstance(about, Hint, (name, action, tip))
                self.assertEqual(self.ws.strips["operations"]._tip(show.event(2, 2)), hint("bar.move"))
        tools = self.ws.strips["operations"]
        for possible, name in ((True, "mode.select"), (False, "mode.select.card")):
            with patch.object(canvas_live, "possible", return_value=possible):
                tools.draw(tools.state, force=True)
            self.assertEqual(next(tip for *_box, action, tip in tools.hits if action == "select"), hint(name))
        brush = self.ws.strips["remove"]
        brush.draw(dataclasses.replace(brush.state, brush="add"), force=True)  # it is in the hand: drawn lit
        self.assertIn(hint("remove.brush.on"), [tip for *_box, tip in brush.hits])
        for step in next_step.MARKED:  # after a dot, and after a ring
            brush.draw(dataclasses.replace(brush.state, step=step), force=True)
            self.assertIn(hint(step.about), [tip for *_box, tip in brush.hits])
        # While results wait: what a tool is for, then why not now.
        tools.draw(dataclasses.replace(tools.state, locked=True, reason=KEEP_FIRST))
        x, y, *_size = next(box for box, about in tools.about.items() if about == hint("mode.fill"))
        off = tools._tip(show.event(x + 5, y + 5))
        self.assertEqual((off, off.title, off.reason), (hint("mode.fill"), "Edit a part", KEEP_FIRST))
        self.fixture.tether.rect.return_value = (0, 0, 1920, 1080)
        self.pc["selection"] = [120, 380, 300, 180]
        self.ws.sync()

    def prompts(self):
        for width in (1920, 420):
            self.fixture.tether.rect.return_value = (0, 0, width, 1080)
            for mode in ("generate", "fill"):
                body = self.card_of(mode)
                self.check(body)
                for model, kind in ((canvas_tools.AUTO, canvas_tools.AUTO_EDIT), ("Painter", "other")):
                    self.bar._model_ids = {model: kind}
                    self.bar.model_choice.set(model)
                    self.check(body)
                with patch.object(self.bar, "single_result_edit", return_value=True):
                    self.check(body)
        self.fixture.tether.rect.return_value = (0, 0, 1920, 1080)
        # The other choice of each pair, and the line that says a run will be soft.
        self.card_of("generate")
        self.ws.target = "auto"
        self.ws.sync()
        for words in (canvas_tools.WHOLE_PICTURE, canvas_tools.ONLY_SELECTION, canvas_tools.WHOLE_PICTURE):
            self.check(self.ws.main.body)
            choice = next(b for b in show.inside(self.ws.main.body, tk.Button) if b["text"] == words)
            self.assertTrue(self.on_card(choice, self.ws.main.body))
            choice.invoke()
        self.card_of("fill")
        for words in ("make the photo brighter", "plain white background"):  # PhotoCraft does it itself; a cut-out does
            self.ws.drafts["fill"].set(words)
            self.ws.sync()
            self.check(self.ws.main.body)
        self.ws.drafts["fill"].set("")
        self.ws.sync()
        with patch.object(canvas_tools.canvas_cloud, "can_instruct", return_value=True), \
                patch.object(canvas_tools.canvas_cloud, "edits_selection", return_value=True), \
                patch.object(self.bar, "edit_drawn", return_value=("Drawn at 40%.", "RORem 40%.")):
            self.bar.go.set(disabled=False)
            self.ws.sync()
            soft = next(w for w in show.inside(self.ws.main.body, tk.Label) if w["text"] == "Drawn at 40%.")
            self.assertEqual(ui.tip_of(soft), "RORem 40%. Select a smaller area for more detail.")
            with patch.object(canvas_tools.canvas_cloud, "wants_whole", return_value=True):
                self.ws.sync()
                self.check(self.ws.main.body)

    def small_cards(self):
        self.bar.prefs["prompts"] = ["a red kite", "three boats"]
        for mode in ("generate", "fill", "expand"):
            self.card_of(mode)
            for panel in ("history", "advanced", "references")[:2 if mode == "expand" else 3]:
                if panel == "references":
                    rows = [{"id": str(i), "name": f"{i}.png", "width": 8, "height": 8} for i in range(3)]
                    self.service.reference_rows.side_effect = lambda _mode="fill", rows=rows: rows
                body = self.panel_of(panel)
                self.check(body, "a red kite", "three boats")
                if panel == "history":
                    next(b for b in show.inside(body, tk.Button) if b["text"] == "Clear history").invoke()
                    self.check(body)
                    next(b for b in show.inside(body, tk.Button) if b["text"] == "Undo").invoke()
        self.service.reference_rows.side_effect = lambda _mode="fill": []
        for mode in ("remove", "fill"):
            self.ws.navigate(mode)
            self.bar._fill_models()
            self.check(self.panel_of("method"))
        self.ws.navigate("remove")
        for panel in ("pixels", "view"):
            self.check(self.panel_of(panel))
        self.ws.panel(None)
        self.ws.settings["fill"].update(seed=7)
        self.check(self.card_of("fill"))
        self.ws.settings["fill"].clear()
        line = cw.frame(self.bar.root)
        card = SimpleNamespace(service=self.service, layer_and_below=tk.BooleanVar(self.bar.root, True),
                               fonts=self.bar.fonts)
        refresh = canvas_tools.scope_row(line, card, SimpleNamespace(width=1200, notice=Mock(), sync=Mock(),
                                                                     bar=card), None)
        for words, name in ((layer_scope.PICTURE_TIP, "layers.all"), ("Roodini looks at \u201cSky\u201d.", "layers")):
            with patch.object(layer_scope, "view", return_value=layer_scope.View(show=True, button="Sky", tip=words)):
                refresh(self.pc, "fill")
            tip = ui.tip_of(next(iter(show.inside(line, tk.Button))))
            self.assertEqual((tip, tip.picture), (words, HINTS[name][2]))
            self.assertEqual(canvas_strip.about_layers(words), tip)

    def expand(self):
        for width in (1920, 420):
            self.fixture.tether.rect.return_value = (0, 0, width, 1080)
            self.check(self.card_of("expand"))
        self.fixture.tether.rect.return_value = (0, 0, 1920, 1080)

    def refine(self):
        self.check(self.card_of("select"))
        body = self.panel_of("refine")
        preview = self.ws._refiner.preview
        ui.tip(preview, hint("refine.paint"))  # the line under it says what to do: no hint over what is painted
        self.check(body)
        sliders = [w for w in every(self.ws._refiner.adjust) if isinstance(w, tk.Canvas)]
        self.assertEqual([ui.tip_of(ui._with_tip(w)) for w in sliders], [hint("refine.grow"), hint("refine.feather")])
        self.ws.panel(None)

    def jobs_and_results(self):
        rig = reviews.ReviewTests()
        self.addCleanup(rig.doCleanups)
        rig.dispose = Mock()  # in the window of this fixture, which it does not close
        with patch("tkinter.Tk", return_value=self.bar.root):
            rig.setUp()
        body = rig.card.body
        rig.append(4)  # seven: the arrows are there
        for mode, width in (("fill", 1440), ("remove", 480), ("expand", 1440)):
            rig.ws.mode, rig.ws.width = mode, width
            card = rig.make_card()
            review = canvas_results.results(card).__self__
            self.check(card.body)
            thumb = next(w for w in review.strip.winfo_children() if isinstance(w, tk.Canvas))
            self.assertEqual(ui.tip_of(thumb), "Method 1\n" + HINTS["results.show"][1])
            review.cleanup()
        rig.bar.remove_scene, rig.ws.mode = canvas_tools.AUTO, "remove"  # + More then offers a method
        with patch("roodini_photocraft.canvas_dropdown.repair_methods", return_value=["RORem"]):
            review = canvas_results.results(rig.make_card()).__self__
            self.assertEqual(ui.tip_of(review.more), hint("results.method"))
            review.cleanup()
        rig.ws.mode = "fill"  # an Edit of the whole photo: relatives of one result
        with patch.object(canvas_results._Results, "_kin", return_value="klein"):
            card = rig.make_card()
            review = canvas_results.results(card).__self__
            self.check(card.body)
            self.assertEqual(ui.tip_of(review.like), hint("results.like"))
            review.cleanup()
        rig.service._choice_kind = "generate"
        card = rig.make_card()
        review = canvas_results.results(card).__self__
        self.check(card.body)
        self.assertEqual(ui.tip_of(review.change), hint("results.change"))
        review.cleanup()
        # A job of Automatic with a result done, its card with a place for the next words, and results held back.
        rig.service.state = JobState(state="running", kind="fill", text="Edit 2 of 3", fraction=0.4, stage=(1, 3),
                                     candidates_done=1)
        rig.ws.mode, rig.ws.drafts, rig.ws.next_words = "fill", {"fill": tk.StringVar(body)}, {"fill": tk.StringVar(body)}
        card = rig.make_card()
        canvas_results.progress(card)
        self.check(card.body)
        rig.service.state = Mock()
        rig.service.state.snapshot.return_value = {"held": "changed", "heldCount": 2, "text": "Add them?",
                                                   "heldChoices": ("discard", "new", "add")}
        card = rig.make_card()
        canvas_results.held(card)
        self.check(card.body)
        self.walked |= {"results", "progress", "held"}
        # The picture beside its results, or while it is painted.
        waiting, idle = {"state": "done", "variations": ["Edit"], "variationSet": 1, "shown": 0}, {"state": "idle", "variations": []}
        with patch.object(canvas_results.threading, "Thread"):
            self.service.layers, self.service.state.snapshot.return_value = [SimpleNamespace(label="Edit")], waiting
            self.check(self.panel_of("compare"))
            self.ws.panel(None)
            waiting["variations"] = ["Edit (1)", "Edit (2)"]  # with two of them it says what stands at the left
            body = self.panel_of("compare")
            self.check(body)
            self.assertIn(hint("compare.left"), [ui.tip_of(b) for b in show.inside(body, tk.Button)])
            self.service.layers, self.service.state.snapshot.return_value = [], idle
            self.ws.panel(None)

    def messages(self):
        for key in outcome.ACTIONS:
            frame = cw.frame(self.bar.root)
            line = canvas_say.Line(frame, self.ws, local={key: Mock()})
            line.show(canvas_say.told("It went wrong.", level="fail", detail="Traceback", actions=(key,),
                                      more=(("Another note.", "info"),)))
            self.check(frame)
            self.assertTrue(ui.tip_of(line.buttons[key]).title, key)
            with patch.object(self.ws, "sync"):
                line.toggle_details()
            self.check(frame)
        self.walked.add("said")  # the same line, docked to the Remove bar
        line = canvas_say.Line(cw.frame(self.bar.root), self.ws, local={"unheard of": Mock()})
        line.show(canvas_say.told("Odd.", actions=("unheard of",)))  # its words, and no hint rather than an error
        self.assertEqual(ui.tip_of(line.buttons["unheard of"]), "")

    def recent_pictures(self):
        batch = [Image.new("RGB", (8, 6))] * 2
        canvas_recents.record(self.service, batch, "A red kite")
        self.service._canvas_batch = SimpleNamespace(key=self.ws.document_key, shown=1, layers=range(1))
        body = self.card_of("generate")
        self.check(body)
        tips = [ui.tip_of(b) for b in show.inside(body, tk.Button)]
        self.assertIn(hint("card.recent.show", number=1, count=1) + "\nA red kite", tips)
        self.assertIn(hint("card.recent", size="8 × 6") + "\nA red kite", tips)

    def the_models_offer(self):
        for setup, row, about in ((canvas_start.ENGINE, None, hint("setup.open")), ("", None, hint("do.models")),
                                  ("", {"id": "small", "size": "2.7 GB"}, hint("select.model"))):
            frame = cw.frame(self.bar.root)
            card = SimpleNamespace(bar=self.bar, ws=self.ws)
            with patch.multiple(canvas_start, _own_engine=Mock(return_value=True), needs_setup=Mock(return_value=setup),
                                select_choice=Mock(return_value=row), _size=Mock(return_value="2.7 GB")):
                canvas_start.select_offer(card, frame, small=True)(told=True)
            self.check(frame)
            (button,) = show.inside(frame, tk.Button)
            self.assertEqual(ui.tip_of(button), about)

    def settings(self):
        self.check(self.panel_of("settings"))
        self.check(self.panel_of("layout"))
        body = self.panel_of("generation")
        self.check(body)
        if self.service.app.settings.remote_fibo:  # with a tick away, or the whole image: its slider is off
            for words in ("Auto-feather selection", "Match boundary colors"):
                self.button(body, words, tk.Checkbutton).invoke()
            with patch.object(cw, "popup", side_effect=lambda _button, menu, **_: menu.invoke("Full image")):
                self.button(body, "Surrounding area").invoke()
            self.ws.side.refresh()
            self.assertEqual([str(w["state"]) for w in show.inside(body, tk.Scale)], ["disabled"] * 3)
            self.check(body)
        self.ws.panel(None)

    def computers(self):
        """Every tool on one computer, then a computer for each, with the copies that lie here, and one that is silent."""
        kept = {"lines": [["Roodini keeps 3 MB of old pictures here.", "text"]], "deletable": True,
                "confirm": "Delete 3 pictures?"}
        self.service.pictures_soon.side_effect = lambda done, delete=False: None if delete else done(kept)
        self.bar.call_soon = lambda act, *args: act(*args)
        added = self.service.routes.add_server("Attic", "attic:8188")  # the form lists it, with Remove
        known = {"shared": "Studio", "sharedId": "studio", "servers": [{"name": "Studio", "id": "studio"}],
                 "choices": [{"name": "Studio", "id": "studio", "modes": canvas_engine.MODES}],
                 "routes": dict.fromkeys(canvas_engine.MODES, "studio")}
        for each in (False, True):
            with patch.object(self.service.routes, "describe", return_value={**known, "enabled": each}), \
                    patch.object(canvas_pictures, "SETTLE", 0):
                body = self.panel_of("engine")
                self.check(body)
                for words in ("Delete them", "Delete for good"):  # the question, then while it deletes
                    self.button(body, words).invoke()
                    self.check(body)
                self.ws.side.open_server_form()
                self.check(body)
                next(iter(show.inside(body, tk.Entry))).insert(0, "studio:8188")
                with patch.object(canvas_engine.threading, "Thread"):
                    self.button(body, "Save computer").invoke()
                self.check(body)
                self.service.previous_source = ("laptop", "Laptop")
                self.check(self.panel_of("reconnect"))
        self.service.routes.remove_server(added.id)
        self.ws.panel(None)

    def paid_services(self):
        """Without them, with them, without a place for keys; then their lists of models."""
        self.service.cloud_status.side_effect = RuntimeError
        self.check(self.panel_of("cloud"))
        self.service.cloud_status.side_effect = None
        with patch.object(cloud_settings, "_key", return_value=("not-a-real-key", "environment")):
            cloud = self.service.cloud = cloud_settings.CloudSettings(self.service.app.paths.config.parent.parent)
            for more in ({}, {"can_save": False, "storage": "The key store is locked."}):
                self.ws.panel(None)
                self.service.cloud_status.return_value = {**cloud.status(), **more}
                self.check(self.panel_of("cloud"))
            for provider in ("OpenAI", "OpenRouter", "Anthropic"):
                self.ws.panel(None)
                body = self.panel_of("models")
                with patch.object(cw, "popup", side_effect=lambda _button, menu, name=provider, **_: menu.invoke(name)):
                    self.button(body, "ComfyUI").invoke()
                self.check(body)
                if provider == "OpenAI":
                    self.button(body, "Add").invoke()
                    self.check(body)  # its tools, and Remove
                if provider == "OpenRouter":
                    with patch.object(around.canvas_engine.canvas_cloud.threading, "Thread"):
                        self.button(body, "Refresh").invoke()
                    self.check(body)
        self.ws.panel(None)
        del self.service.cloud

    def the_engine(self):
        lama = {"comfy_ok": True, "rows": around.start.rows(lama_big=True)}
        for facts in ({"comfy_ok": False}, lama, {**lama, "models": {"remove": around.LAMA}, "running": False, "startable": True}):
            self.own_engine(**facts)
            self.check(self.panel_of("engine"))
            body = self.panel_of("local_engine")
            self.check(body)
            shown = {" ".join(b["text"].split()) for b in show.inside(body, tk.Button)}
            self.assertEqual({around.w.MENU, canvas_engine.STOP_ENGINE, canvas_start.START_ENGINE} & shown,
                             {canvas_start.START_ENGINE if "running" in facts else canvas_engine.STOP_ENGINE if facts["comfy_ok"] else around.w.MENU})

    def the_models(self):
        """Installed and Available, with a model in every state, and the key that some need."""
        usual = {"runnable": True, "capabilities": ["fill"], "supportedModes": ["generate", "edit"], "size": "2 GB"}
        rows = [{"id": "everywhere", "name": "Painter", "installed": True, "removable": True, **usual},
                {"id": "somewhere", "name": "Drawer", "installed": True, **usual},
                {"id": "parts", "name": "Needs parts", "installed": True, "missing_nodes": ["x"], **usual},
                {"id": "more", "name": "Not here", **usual},
                {"id": "half", "name": "Half of it", "partial": True, **usual},
                {"id": "coming", "name": "On its way", "statusText": "Downloading 4%", **usual}]
        self.service.app.settings.model_modes = {"somewhere": ["edit"]}
        for key in ({"saved": True, "hint": "WXYZ", "can_save": True},
                    {"saved": False, "can_save": False, "problem": "The key store is locked."}):
            self.service.app.hf_key_status.return_value = key
            self.own_engine(comfy_ok=True, rows=rows)
            body = self.panel_of("models")
            self.check(body)
            self.button(body, "Available").invoke()
            self.check(body)
            self.assertEqual({b["text"] for b in show.inside(body, tk.Button)} & {"Download", "Resume", "Stop"},
                             {"Download", "Resume", "Stop"})
        listing = self.ws.side.model_list
        for ends, reasons in ((("0.0", "1.0"), (canvas_model_list.AT_THE_TOP, canvas_model_list.AT_THE_END)),
                              (("0.2", "0.8"), ("", ""))):  # all of it is in sight, or the middle of a longer list
            listing._position(*ends)
            self.check(body)
            self.assertEqual(tuple(ui.tip_of(arrow).reason for arrow in (listing.back, listing.more)), reasons)
        self.own_engine(comfy_ok=True)
        body = self.panel_of("models")  # nothing is here: the way to the setup
        self.check(body)
        self.assertEqual(ui.tip_of(self.button(body, around.w.MENU)), hint("setup.open"))
        self.ws.panel(None)

    def what_is_missing(self):
        """The ways to the setup on the tools' cards: nobody has asked for it, it is under way, it rests."""
        for line, name in (("", "setup.open"), (around.LINES["getting"], "setup.first"),
                           (around.LINES["paused"], "setup.go_on")):
            self.own_engine(around.setup_at(line, **({"lesson": {}} if line else {})), comfy_ok=bool(line))
            for mode in ("generate", "fill", "expand"):
                body = self.card_of(mode)
                self.check(body)
                self.assertIn(hint(name).title, [getattr(ui.tip_of(b), "title", "") for b in show.inside(body, tk.Button)
                                                 if self.on_card(b, body)], (mode, line))

    def help_and_news(self):
        """Without an earlier version, then with one: the question, and the way back from it."""
        before = SimpleNamespace(previous="0.52.0", running="0.53.0", starts="0.53.0", gone_back=False)
        for where in (None, before):
            self.ws.panel(None)
            with patch.object(versions, "layout", return_value=where), patch.object(versions, "go_back"):
                body = self.panel_of("help")
                self.check(body)
                if where is not None:
                    for step in ("ask", "go"):
                        self.ws.side.go_back[step]()
                        self.check(body)
        self.ws.news_lines = ["Something new."]
        self.check(self.panel_of("news"))

    def saving(self):
        """While the picture is read, once it is, and with the question about a file that is there already."""
        ready = save_picture.Ready("Harbour.jpg", Image.new("RGB", (8, 6)), touched=True)
        with patch.object(canvas_save.threading, "Thread"):
            body = self.panel_of("save")
            self.check(body)
            card = self.ws.side.save
            card.working = ""
            card._is_read((ready, Path("Pictures"), "Harbour edited"))
            card._refresh()
            self.check(body)
            card.ask.pack()
            self.check(body)
            card.touched = False
            self.ws.panel(None)

    def a_newer_roodini(self):
        with tempfile.TemporaryDirectory(prefix="roodini hints ") as folder, patch.object(self.service, "updates", create=True):
            mine = self.service.updates = updates.Updates(Path(folder), updates.Place(Path(folder) / "app"))
            self.check(self.panel_of("update"))
            mine._note(newest={"version": "99.0.0", "file": "roodini-photocraft-99.0.0.zip", "url": f"{updates.RELEASES}/x.zip", "sha256": ""})
            for mine.phase in ("", "loading"):
                self.ws.side.refresh()
                self.check(self.ws.side.body)
            with patch.object(mine, "previous", return_value="0.1.0"), patch.object(mine, "go_back"):
                self.check(self.panel_of("help"))
                self.ws.side.go_back["ask"]()
                self.check(self.ws.side.body)
            self.check(self.panel_of("settings"))
            self.ws.panel(None)

    def test_what_the_bar_hands_over_stays_a_hint(self):
        """canvas_bar.describe words the count, the computer and the size of the selection. Off or not, the strip shows
        them as they are."""
        state = self.ws.strips["remove"].state
        about = hint("bar.computer", sentence="Studio is ready.")
        engine = self.ws.strips["engine"]
        engine.draw(dataclasses.replace(state, engine_tip=about))
        self.assertEqual((engine._tip(show.event(60, 24)), engine._tip(show.event(60, 24)).title),
                         ("Studio is ready. Click to choose another one.", "The computer that does the work"))

    def test_joey(self):
        joey = self.bar._pill_tip()
        self.assertEqual((joey, joey.title), (f"Click Joey or press {TOGGLE_KEYS}. Drag him to another place.",
                                             "Show Roodini"))
        self.bar.canvas_waiting = True
        self.assertIn("Waiting for PhotoCraft", self.bar._pill_tip())
        self.assertEqual(self.bar._pill_tip().title, "Show Roodini")


if __name__ == "__main__":
    unittest.main()
