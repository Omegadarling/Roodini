# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.53, the rules of Pick (``live_rules``) on the artist's walk. Each story tells in order what the hand does and what
the looks at PhotoCraft show, and what must be true after it. No windows, no PhotoCraft."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from roodini_photocraft.live_rules import (  # noqa: E402
    CREEP,
    EASE,
    IDLE,
    Act,
    Seen,
    Steady,
    Turn,
    mode_for,
    place,
    tool_words,
)

VIEW = {"document": [0, "a"], "zoom": 1.0, "center": [50.0, 50.0], "canvas": [42, 94, 1108, 876], "window": [1440, 900],
        "ppp": 1.0, "holes": [(300, 820, 500, 850)], "rulers": False}


def press(what, where, at, **k):
    return Act("press", what, at, where, **k)


def release(what, where, at):
    return Act("release", what, at, where)


def key(what, at, **k):
    return Act("key", what, at, **k)


def up(what, at):
    return Act("up", what, at)


def look(began, stamp=1, revision=1, tool=IDLE, menu=False, view=(1.0, (50.0, 50.0), False)):
    return Seen(began, stamp, revision, tool, menu, view)


def click(where, at):
    return [press("left", where, at), release("left", where, at + .05)]


def tap(what, at, **k):
    return [key(what, at, **k), up(what, at + .1)]


R = [look(1.0)]
MENU = [*R, *click("menu", 2), look(2.2)]
CTRL_T = [*R, key("ctrl", 2, ctrl=True), key("T", 2.1, ctrl=True), up("T", 2.2), up("ctrl", 2.3), look(2.4)]
FLYOUT = [*R, *click("beside", 2), look(2.15), look(2.7)]
ALT = [*R, key("alt", 2), look(2.2)]  # tapped, nothing with it
ALT_S = [*ALT, *tap("S", 3), look(3.3), look(4)]
# name: (story, what Pick is, whether a press on the picture right after the story is a pick once a quiet look follows)
STORIES = {
    "nothing happens": (R, "free", True),
    "a click on another layer": ([*R, *click("beside", 2), look(2.15, 2, 2)], "free", True),
    "a click on the layer that is chosen already": (FLYOUT, "aside", False),
    "... and then on another layer": ([*FLYOUT, *click("beside", 4), look(4.2, 2, 2)], "free", True),
    "History opened from its icon, a step clicked over the picture": (
        [*FLYOUT, *click("picture", 4), look(4.3, 2, 2)], "aside", False),
    "... and nothing more comes": ([*FLYOUT, *click("picture", 4), look(4.3, 2, 2), look(5, 2, 2)], "aside", False),
    "... then a click that changes nothing: the flyout is closed": (
        [*FLYOUT, *click("picture", 4), look(4.3, 2, 2), look(5, 2, 2), *click("picture", 6), look(6.7, 2, 2)], "free",
        True),
    "a click on the tab in front, then one on the picture": ([*FLYOUT, *click("picture", 4), look(4.7)], "free", True),
    "... and a moment later": ([*FLYOUT, *click("picture", 4), look(4.3)], "aside", False),
    "a slider in a panel, dragged": (
        [*R, press("left", "beside", 2), look(2.4, 2, 2), release("left", "beside", 3), look(3.1, 4, 4)], "free", True),
    "another tool clicked in the rail": (
        [*R, *click("beside", 2), look(2.15, 2, tool="Brush"), look(2.2, 2, tool="Brush")], "off tool", False),
    "PhotoCraft's own bar over the picture, its menu": (FLYOUT, "aside", False),
    "Select, Modify, Expand: the submenu is open": (
        [*MENU, *click("picture", 3), look(3.2), look(5)], "aside", False),
    "... then Expand opens its dialog": (
        [*MENU, *click("picture", 3), look(3.2), *click("picture", 6), look(6.2, 2)], "free", True),
    "a row of the submenu that shows no change: that click was no pick, the next one is": (
        [*MENU, *click("picture", 3), look(3.2), look(5), *click("picture", 6), look(6.7)], "free", True),
    "View, Fit on Screen: only the zoom changes": (
        [*MENU, *click("picture", 3), look(3.2, view=(0.5, (50.0, 50.0), False))], "free", True),
    "a menu's title clicked while the picture still glides": (
        [*R, *click("menu", 2), look(2.2, view=(1.0, (50.0, 60.0), False))], "aside", False),
    "a row chosen, and where the picture lies cannot be told": (
        [*MENU, *click("picture", 3), look(3.2, view=())], "aside", False),
    "a menu row pulled to and let go": (
        [*R, press("left", "menu", 2), look(2.3), release("left", "picture", 3), look(3.1, 2, 2)], "free", True),
    "a menu's title clicked, a change arrives that is no choice": (
        [*R, *click("menu", 2), look(2.2, 2)], "aside", False),
    "a menu closed with Esc": ([*MENU, *tap("esc", 3), look(3.2)], "free", True),
    "a menu opened with Alt and a letter": ([*R, *tap("S", 2, alt=True), look(2.3), look(4)], "aside", False),
    "... and a row chosen by letter": (
        [*R, *tap("S", 2, alt=True), look(2.3), *tap("I", 3), look(3.3, 2, 2)], "free", True),
    "Alt let go without a click": (ALT, "free", True),
    "... then a letter, which opens a menu": (ALT_S, "aside", False),
    "... and one of its rows, over the picture": ([*ALT_S, *click("picture", 5), look(5.2, 2, 2)], "free", True),
    "... or Esc": ([*ALT_S, *tap("esc", 5), look(5.2)], "free", True),
    "... Esc and a letter: the menu bar still has the keys": (
        [*ALT_S, *tap("esc", 5), look(5.2), *tap("F", 6), look(6.3)], "aside", False),
    "... Esc twice and a letter": (
        [*ALT_S, *tap("esc", 5), look(5.2), *tap("esc", 6), look(6.2), *tap("F", 7), look(7.3)], "free", True),
    "Alt tapped twice and a letter": ([*ALT, key("alt", 3), *tap("F", 4), look(4.3)], "free", True),
    "Alt tapped, a click on the picture and a letter": ([*ALT, *click("picture", 3), *tap("F", 4), look(4.3)], "free",
                                                        True),
    "Alt tapped, a shortcut with Ctrl and a letter": (
        [*ALT, key("ctrl", 3, ctrl=True), key("Z", 3.1, ctrl=True), up("Z", 3.2), up("ctrl", 3.3), look(3.4, 2, 2),
         *tap("F", 4), look(4.3, 2, 2)], "free", True),
    "a menu opened by mouse, Esc and a letter": ([*MENU, *tap("esc", 3), look(3.2), *tap("F", 4), look(4.3)], "free",
                                                 True),
    "a menu opened with Alt and its letter, Esc and a letter": (
        [*R, *tap("S", 2, alt=True), look(2.3), *tap("esc", 3), look(3.2), *tap("F", 4), look(4.3)], "free", True),
    "a row chosen in a menu, and a letter": (
        [*MENU, *click("picture", 3), look(3.2, 2), *tap("F", 4), look(4.3, 2)], "free", True),
    "a menu row that hangs over the tool rail": ([*MENU, *click("beside", 3), look(3.2, 2, 2)], "free", True),
    "a menu closed by a click on the next title and Esc": (
        [*MENU, *click("menu", 3), look(3.2), *tap("esc", 4), look(4.2)], "free", True),
    "a layer's own menu, which also chooses the layer": (
        [*R, press("right", "beside", 2), release("right", "beside", 2.05), look(2.2, 2, 2), look(4, 2, 2)],
        "aside", False),
    "... and a row of it, over the picture": (
        [*R, press("right", "beside", 2), release("right", "beside", 2.05), look(2.2, 2, 2), *click("picture", 3),
         look(3.2, 3, 3)], "free", True),
    "... or closed with Esc": (
        [*R, press("right", "beside", 2), release("right", "beside", 2.05), look(2.2, 2, 2), *tap("esc", 3),
         look(3.2, 2, 2)], "free", True),
    "a letter chooses a tool": (
        [*R, *tap("B", 2), look(2.2, 2, tool="Brush"), look(2.3, 2, tool="Brush")], "off tool", False),
    "a letter that is no tool": ([*R, *tap("F", 2), look(2.2)], "free", True),
    "a letter held lends its tool": (
        [*R, key("L", 2), look(2.5, 2, tool="Lasso"), up("L", 3), look(3.1)], "free", True),
    "... and PhotoCraft has not heard yet that it was let go": (
        [*R, key("L", 2), look(2.5, 2, tool="Lasso"), up("L", 3), look(3.02, 2, tool="Lasso"), look(3.1)], "free",
        True),
    "two letters, one after the other, each of them held": (
        [*R, key("H", 2), up("H", 3), look(3.02, 2, tool="Hand"), key("L", 3.03), up("L", 4),
         look(4.02, 2, tool="Lasso"), look(4.1)], "free", True),
    "a letter just let go, no look yet": ([*R, *tap("F", 2)], "rests", True),
    "Space held": ([*R, key("space", 2), look(2.4)], "rests", False),
    "Space let go": ([*R, key("space", 2), look(2.4), up("space", 3), look(3.1)], "free", True),
    "Ctrl+Z": ([*R, key("ctrl", 2, ctrl=True), key("Z", 2.1, ctrl=True), up("Z", 2.2), up("ctrl", 2.3),
                look(2.4, 2, 2)], "free", True),
    "Ctrl+T, a handle dragged": ([*CTRL_T, *click("picture", 3), look(4.1, 2)], "aside", False),
    "... and Enter": ([*CTRL_T, *tap("enter", 5), look(5.2, 2, 2)], "free", True),
    "... or its tick in the options bar": ([*CTRL_T, *click("beside", 5), look(5.2, 2, 2)], "free", True),
    "a transform from the Edit menu": (  # LentTool asks PhotoCraft about it 0.2 s after the choice (``rest``)
        [*MENU, *click("picture", 3), look(3.2), look(4), *click("picture", 5), look(5.3)], "aside", False),
    "a list that PhotoCraft reports": ([*R, look(2, menu=True)], "rests", False),
    "... closed again": ([*R, look(2, menu=True), look(3)], "free", True),
    "a press on another window": ([*R, *click("", 2), look(2.2)], "free", True),
    "a scroll bar held": ([*R, press("left", "scroll", 2), look(2.5)], "rests", False),
    "the middle button let go": (
        [*R, press("middle", "picture", 2), look(2.3), release("middle", "picture", 3), look(3.1)], "free", True),
}


def begun():
    turn = Turn()
    turn.begin()
    turn.expect(IDLE, 0.5)
    return turn


def tell(turn, *story):
    for one in story:
        turn.look(one) if isinstance(one, Seen) else turn.act(one)
    return turn


def state(turn):
    if not turn.on:
        return "off" + (f" {turn.why}" if turn.why else "")
    return "free" if turn.free else "aside" if turn.aside else "rests"


class TheWalk(unittest.TestCase):
    def test_every_story(self):
        self.assertEqual(len(STORIES), 58)
        for name, (story, must, pick) in STORIES.items():
            with self.subTest(name):
                turn = tell(begun(), *story)
                now = max(one.began if isinstance(one, Seen) else one.at for one in story)
                self.assertEqual(state(turn), must)
                last = [one for one in story if isinstance(one, Seen)][-1]
                may = turn.act(press("left", "picture", now + .1))
                turn.look(last._replace(began=now + .2))
                self.assertIs(may and turn.verdict(now + .1) is True, pick)

    def test_a_click_on_a_layer_and_at_once_on_the_picture_waits(self):
        turn = tell(begun(), look(1), *click("beside", 2))
        self.assertTrue(turn.act(press("left", "picture", 2.1)))
        self.assertIsNone(turn.verdict(2.1))
        turn.look(look(2.2, 2, 2))
        self.assertIs(turn.verdict(2.1), True)  # the layer changed: Pick goes on

    def test_a_hurried_second_click_is_a_pick_once_nothing_lay_there(self):
        for story, seen, pick in ((FLYOUT, look(4.9), True), (FLYOUT, look(4.9, 2, 2), False)):
            with self.subTest(pick):
                turn = tell(begun(), *story)
                self.assertFalse(turn.act(press("left", "picture", 4)))
                tell(turn, release("left", "picture", 4.05))
                self.assertTrue(turn.act(press("left", "picture", 4.3)))
                tell(turn, release("left", "picture", 4.35))
                self.assertIsNone(turn.verdict(4.3))
                turn.look(seen)
                self.assertIs(turn.verdict(4.3), pick)

    def test_the_click_that_wakes_pick_up_was_one_where_nothing_lay_there(self):
        """Somebody clicked the bicycle, read that a menu may still be open, and had to click it twice more."""
        shut = [*MENU, *click("picture", 3), look(3.2), look(5)]
        for name, story, seen, pick in (("the tab in front was clicked before", FLYOUT, look(6.7), True),
                                        ("a step of History lay there", FLYOUT, look(6.7, 2, 2), False),
                                        ("a menu was closed by a click on the picture", shut, look(6.7), True),
                                        ("a list that PhotoCraft reports has opened", FLYOUT, look(6.7, menu=True), False),
                                        ("a menu opened by a letter: nobody knows", ALT_S, look(6.7), None)):
            with self.subTest(name):
                turn = tell(begun(), *story)
                self.assertFalse(turn.act(press("left", "picture", 6)))
                tell(turn, release("left", "picture", 6.05))
                self.assertEqual(turn.tries == 6, pick is not None)
                if pick is not None:
                    self.assertIsNone(turn.verdict(6))
                    turn.look(look(6.3))
                    self.assertIsNone(turn.verdict(6))
                    turn.look(seen)
                    self.assertIs(turn.verdict(6), pick)

    def test_a_menu_closed_by_its_own_title_takes_one_click_to_go_on(self):
        class Placed(Act):  # as hands.Placed: it knows where on the screen the press was
            point = 0, 0

        def title(at, x):
            one = Placed("press", "left", at, "menu")
            one.point = x, 107
            return [one, release("left", "menu", at + .05)]

        for name, story, free in (("closed", [*title(2, 515), *title(3, 520)], True),
                                  ("closed and opened again", [*title(2, 515), *title(3, 515), *title(4, 515)], False),
                                  ("the next title: another menu", [*title(2, 515), *title(3, 560)], False),
                                  ("a row of it was chosen before", [*title(2, 515), *click("picture", 2.5),
                                                                     *title(3, 515)], False)):
            with self.subTest(name):
                turn = tell(begun(), look(1), *story, look(4.6), *click("picture", 5))
                self.assertTrue(turn.aside)  # that click can be a row, and is no pick
                turn.look(look(5.6))
                self.assertIs(turn.free, free)

    def test_a_transform_that_the_menu_began_stays_one_whatever_the_hand_does_there(self):
        turn = tell(begun(), *MENU, *click("picture", 3), look(3.2))
        turn.rest("transform", 3.3)
        tell(turn, look(4), *click("picture", 5), look(6.1))
        self.assertTrue(turn.transforming)

    def test_a_letter_and_a_drag_at_once_are_that_tools(self):
        turn = tell(begun(), look(1), *tap("L", 2))
        self.assertTrue(turn.act(press("left", "picture", 2.15)))
        turn.look(look(2.2, 2, tool="Lasso"))
        self.assertIs(turn.verdict(2.15), False)

    def test_a_click_right_before_the_artist_goes_on_is_not_lost(self):
        """PhotoCraft can be busy with the pick before for half a second: no look comes back in that time."""
        for name, then, seen in (("a tool's letter", tap("L", 2.1), look(2.6, 2, tool="Lasso")),
                                 ("a letter that is still down", [key("L", 2.1)], look(2.6, 2, tool="Lasso")),
                                 ("Space", [key("space", 2.1)], look(2.6)),
                                 ("a layer that is chosen already", click("beside", 2.1), look(2.7)),
                                 ("a menu", click("menu", 2.1), look(2.3)),
                                 ("Ctrl+T", [key("ctrl", 2.1, ctrl=True), key("T", 2.2, ctrl=True)], look(2.6))):
            with self.subTest(name):
                turn = tell(begun(), look(1))
                self.assertTrue(turn.act(press("left", "picture", 2)))
                tell(turn, release("left", "picture", 2.05), *then, seen)
                self.assertIs(turn.verdict(2), True)
        turn = Turn()  # nothing was known when it was made: the look after it has to tell
        turn.begin()
        turn.act(press("left", "picture", 2))
        tell(turn, *tap("L", 2.1))
        turn.expect(IDLE, 2.2)
        turn.look(look(2.3, 2, tool="Lasso"))
        self.assertIs(turn.verdict(2), False)

    def test_a_click_before_photocraft_has_the_tool_waits(self):
        turn = Turn()
        turn.begin()
        self.assertTrue(turn.act(press("left", "picture", 1)))
        turn.look(look(1.05, tool="Brush"))
        self.assertIsNone(turn.verdict(1))
        self.assertTrue(turn.on)
        turn.expect(IDLE, 1.1)
        turn.look(look(1.2))
        self.assertIs(turn.verdict(1), True)

    def test_a_pick_that_goes_in_while_a_panel_opens_is_no_change_of_the_artists(self):
        turn = tell(begun(), look(1), *click("beside", 2))
        turn.rebase()
        turn.look(look(2.15, 2, 2))
        self.assertTrue(turn.aside)
        turn.look(look(2.7, 2, 2))
        self.assertTrue(turn.aside)

    def test_the_button_stays_lit_for_the_first_half_second_aside(self):
        turn = tell(begun(), look(1), press("left", "menu", 2))
        self.assertTrue(turn.lit(2.3))
        self.assertFalse(turn.lit(2.6))

    def test_when_a_look_is_wanted(self):
        turn = begun()
        self.assertTrue(turn.unseen)  # none came yet
        turn.look(look(1))
        self.assertFalse(turn.unseen)
        self.assertTrue(turn.idle)
        tell(turn, *tap("F", 2))
        self.assertTrue(turn.unseen)
        turn.look(look(2.2))
        self.assertFalse(turn.unseen)
        tell(turn, *click("beside", 3), look(3.2))
        self.assertTrue(turn.unseen)  # what the press changed can still come
        self.assertFalse(turn.idle)
        turn.look(look(3.7))
        self.assertFalse(turn.unseen)  # nothing: something may lie over the picture
        tell(turn, *click("picture", 4), look(4.2))
        self.assertTrue(turn.unseen)  # what that click changed can still come, and else Pick goes on
        turn = tell(begun(), *MENU, *click("picture", 3), look(3.2), look(5), *click("picture", 6), look(6.2))
        self.assertTrue(turn.unseen)
        turn.look(look(6.6))
        self.assertTrue(turn.free and not turn.unseen)
        turn = tell(begun(), look(1), key("space", 2))
        self.assertFalse(turn.unseen)
        self.assertFalse(turn.idle)


class TheMenuBar(unittest.TestCase):
    def test_when_it_has_the_keyboard(self):
        """Esc is PhotoCraft's then, and leaves it (canvas_live). Each was tried in PhotoCraft with a real keyboard."""
        for name, story, has in (("nothing", R, False), ("Alt tapped", ALT, True), ("a menu is open", ALT_S, False),
                                 ("closed with Esc", [*ALT_S, *tap("esc", 5)], True),
                                 ("and Esc again", [*ALT_S, *tap("esc", 5), *tap("esc", 6)], False),
                                 ("a click elsewhere", [*ALT, *click("", 3)], False),
                                 ("in a transform", [*CTRL_T, key("alt", 5)], False)):
            with self.subTest(name):
                self.assertIs(tell(begun(), *story).titles, has)

    def test_a_tap_puts_no_light_out(self):
        turn = tell(begun(), look(1), key("alt", 2))
        self.assertTrue(turn.free and turn.idle and not turn.unseen)


class ATransform(unittest.TestCase):
    """PhotoCraft tells of one only when it is asked, in its menus."""

    def test_when_it_is_worth_the_question(self):
        """The moment of what the hand did, None where the looks tell or nothing can have been begun."""
        beside = [*R, *click("beside", 2)]
        for name, story, doubt in (("nothing", R, None), ("Ctrl+T", CTRL_T, 2.3), ("T still down", CTRL_T[:3], None),
                                   ("a menu is open", MENU, None),
                                   ("a row of it", [*MENU, *click("picture", 3), look(3.2)], 3.05),
                                   ("a row that changed something", [*MENU, *click("picture", 3), look(3.2, 2)], None),
                                   ("a click on a panel, no answer yet", [*beside, look(2.2)], None),
                                   ("... that changed nothing", [*beside, look(2.2), look(2.7)], 2.05),
                                   ("a letter", [*R, *tap("F", 2), look(2.3)], None)):
            with self.subTest(name):
                self.assertEqual(tell(begun(), *story).doubt, doubt)

    def test_its_end(self):
        for name, story, asked, aside in (("asked after the last key", CTRL_T, 2.5, False),
                                          ("asked before it", CTRL_T, 2.2, True),
                                          ("in the same tick of the clock", CTRL_T, 2.3, True),
                                          ("a menu is open", MENU, 9, True),
                                          ("a click that changed nothing", FLYOUT, 9, True)):
            with self.subTest(name):
                turn = tell(begun(), *story)
                again = turn.transforming and aside
                self.assertIs(turn.over(asked), not again)
                self.assertIs(turn.aside, aside)

    def test_the_tool_it_waits_with(self):
        """Pick was pressed in the middle of one: PhotoCraft keeps the artist's tool until it is over."""
        for tool, on in (("Move", True), (IDLE, True), ("Brush", False)):
            with self.subTest(tool):
                turn = Turn()
                turn.begin()
                turn.expect(None, 1)
                turn.rest("transform", 2, "Move")
                self.assertFalse(turn.act(press("left", "picture", 2.5)))
                turn.look(look(3, tool=tool))
                self.assertIs(turn.unseen, not on)  # a second look has to say so too
                turn.look(look(3.1, tool=tool))
                self.assertEqual((turn.on, turn.why), (on, "" if on else "tool"))


class ThePlace(unittest.TestCase):
    def test_where_a_press_is(self):
        found = [place(VIEW, x, y) for x, y in ((500, 500), (1100, 500), (500, 870), (300, 10), (900, 10), (300, 60),
                                                (20, 300), (400, 830))]
        self.assertEqual(found, ["picture", "scroll", "scroll", "menu", "", "beside", "beside", "beside"])

    def test_the_keys_win_over_the_button(self):
        self.assertEqual([mode_for(*keys, "add") for keys in ((0, 0), (1, 0), (0, 1), (1, 1))],
                         ["add", "add", "subtract", "intersect"])

    def test_the_tools_words(self):
        self.assertEqual([tool_words(tool) for tool in ("Lasso", "RectMarquee", "ObjectSelection", "SelectionBrush")],
                         ["Lasso tool", "Rectangular Marquee tool", "Object Selection tool", "Selection Brush tool"])


class WhereThePictureLies(unittest.TestCase):
    def test_a_press_is_placed_by_the_first_look_after_it(self):
        moved, gliding = dict(VIEW, center=[60.0, 50.0]), dict(VIEW, center=[57.0, 50.0])
        steady = Steady()
        steady.look(1, VIEW)
        self.assertIsNone(steady.view)  # one look is not enough
        self.assertTrue(steady.unsure)
        steady.look(1.1, VIEW)
        self.assertEqual(steady.view, VIEW)
        self.assertIsNone(steady.under(1.2))
        steady.look(1.3, VIEW)
        self.assertEqual(steady.under(1.2), VIEW)
        steady.look(2, gliding)
        self.assertIsNone(steady.view)
        self.assertIs(steady.under(1.9), False)  # the picture was moving
        steady.look(2.1, moved)
        steady.look(2.2, moved)
        self.assertEqual(steady.view, moved)

    def test_a_picture_that_only_creeps_on_lies_still_for_a_hand(self):
        """Let go in the middle of a push the picture glides on for half a second. A click then was refused."""
        for zoom, ppp, step, still in ((1.0, 1.0, CREEP, True), (1.0, 1.0, CREEP + 1, False), (0.41, 1.0, 9.0, True),
                                       (2.0, 1.0, 3.0, False), (2.0, 2.0, 3.0, True)):
            with self.subTest(zoom=zoom, ppp=ppp, step=step):
                steady, one = Steady(), dict(VIEW, zoom=zoom, ppp=ppp)
                other = dict(one, center=[50.0, 50.0 + step])
                steady.look(1, one)
                steady.look(1.05, other)
                self.assertIsNone(steady.view)  # nothing lights up while it moves
                self.assertEqual(steady.under(1.02), other if still else False)
                steady.stir(1.06)
                self.assertIs(steady.under(1.02), False)
        steady = Steady()
        steady.look(1, VIEW)
        steady.look(1.05, dict(VIEW, document=[1, "b"]))
        self.assertIs(steady.under(1.02), False)

    def test_a_zoom_takes_its_time_on_the_screen(self):
        zoomed = dict(VIEW, zoom=2.0)
        steady = Steady()
        steady.look(1, VIEW)
        steady.look(1.1, VIEW)
        steady.look(3, zoomed)
        steady.look(3.1, zoomed)
        self.assertEqual(steady.view, zoomed)
        self.assertIsNone(steady.rest(3.1))  # PhotoCraft tells at once where it ends
        self.assertIs(steady.under(3.05), False)
        self.assertEqual(steady.rest(3 + EASE), zoomed)
        steady.look(3.5, zoomed)
        self.assertEqual(steady.under(3.4), zoomed)

    def test_it_rests_although_the_hand_did_nothing_that_says_so(self):
        for why, seen, back in (("menu", look(5, stamp=2), True), ("menu", look(5), False),
                                ("transform", look(5, stamp=2), False), ("transform", look(5, 2, 2), True)):
            with self.subTest(why, seen=seen):
                turn = Turn()
                turn.begin()
                turn.expect(IDLE, 0)
                turn.look(look(1))
                turn.rest(why, 2)
                self.assertEqual((turn.aside, turn.transforming, turn.idle), (True, why == "transform", False))
                turn.look(look(3))
                self.assertFalse(turn.lit(3))
                turn.look(seen)
                self.assertEqual((turn.aside, turn.lit(5)), (not back, back))

    def test_a_turn_of_the_wheel_puts_the_light_out_until_a_later_look(self):
        steady = Steady()
        steady.look(1, VIEW)
        steady.look(1.1, VIEW)
        steady.stir(1.2)
        self.assertIsNone(steady.view)
        steady.look(1.15, VIEW)  # begun before it: says nothing
        self.assertIsNone(steady.view)
        steady.look(1.3, VIEW)
        self.assertEqual(steady.view, VIEW)

    def test_rulers_that_come_or_go_move_the_picture(self):
        steady = Steady()
        steady.look(1, VIEW)
        steady.look(1.1, dict(VIEW, rulers=True))
        self.assertIsNone(steady.view)

    def test_a_view_that_cannot_be_told_asks_for_no_more_looks(self):
        steady = Steady()
        steady.look(1, None)
        self.assertFalse(steady.unsure)


if __name__ == "__main__":
    unittest.main()
