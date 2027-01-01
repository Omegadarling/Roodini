# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57 for somebody who has used Roodini for months: with the brush that Remove hands them, PhotoCraft's letter L still brings
their lasso (lent_tool, win_shortcut, canvas_keys), and whoever has only ever used Generate hears what has changed there
(versions). No PhotoCraft, no engine."""

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_v53_lent_tool as lending  # noqa: E402
import test_v57_keys as keys  # noqa: E402
import test_v57_next as steps  # noqa: E402
from roodini_photocraft import __version__, canvas_help, first_lesson, next_step, versions  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.win_shortcut import NEVER, Hand  # noqa: E402

L, LASSOS = ord("L"), lending.LASSOS


class Editor(lending.Editor):
    """PhotoCraft 0.25 as it was looked at: it notes a tool when it has changed, keeps the list as ``prefs.set`` leaves it, and L
    changes nothing while one of its tools is in the hand."""

    def __init__(self, tool="Move", used=("Move", "PolygonLasso", "Brush")):
        super().__init__(tool)
        self.used, self._noted = list(used), tool

    def _frame(self):
        if self.tool != self._noted:
            self._noted = self.tool
            self.used = [self.tool, *(one for one in self.used if one != self.tool)]

    def run(self, command, **p):
        self._frame()
        if command == "prefs.get":
            return list(self.used)
        if command == "prefs.set":
            self.used = list(p["values"]["groupTools"])
            return {}
        return super().run(command, **p)

    def press(self, letter):
        self._frame()
        if letter == "v":
            self.tool = "Move"
        elif self.tool not in LASSOS:
            self.tool = next((one for one in self.used if one in LASSOS), "Lasso")
        self._frame()
        return self.tool


class TheBrushNobodyAskedFor(lending.Case):
    def hand_over(self, editor, use="add"):
        lent = self.lent(editor)
        lent.offered = next_step.THEIRS
        lent.take(use)
        return lent

    def give(self, lent):
        lent.own_letter()
        self.assertTrue(self.until(lambda: lent._worker is None))

    def test_l_brings_the_lasso(self):
        editor = Editor()
        lent = self.hand_over(editor)
        self.assertEqual((editor.tool, lent.use, lent.unasked), ("SelectionBrush", "add", True))
        self.assertEqual(editor.press("l"), "SelectionBrush", "PhotoCraft alone stays with it")
        self.give(lent)
        self.assertEqual((editor.tool, lent.use, lent.theirs, self.kept()), ("PolygonLasso", "", {}, None))
        self.wish(lent, "")  # Remove is left: what they have chosen stays
        self.assertEqual(editor.tool, "PolygonLasso")

    def test_also_after_another_tool(self):
        editor = Editor()
        self.hand_over(editor)
        self.assertEqual([editor.press("v"), editor.press("l")], ["Move", "PolygonLasso"])

    def test_their_letter_is_as_before_once_the_brush_has_gone(self):
        editor = Editor()
        self.wish(self.hand_over(editor), "")
        self.assertEqual([editor.tool, editor.press("l")], ["Move", "PolygonLasso"])

    def test_whoever_has_the_brush_on_that_letter_keeps_it(self):
        editor = Editor(used=("Move", "SelectionBrush", "Lasso"))
        lent = self.hand_over(editor)
        self.give(lent)
        self.assertEqual((editor.tool, lent.use), ("SelectionBrush", "add"))
        self.assertNotIn("prefs.set", [command for command, _p in editor.log])

    def test_one_they_have_asked_for_is_theirs(self):
        editor = Editor()
        lent = self.lent(editor)
        lent.take("add")
        self.give(lent)
        self.assertEqual((editor.tool, lent.use, lent.unasked), ("SelectionBrush", "add", False))

    def test_the_eraser_belongs_to_it(self):
        editor = Editor()
        lent = self.hand_over(editor)
        lent.take("subtract")
        self.give(lent)
        self.assertEqual(editor.tool, "PolygonLasso")
        lent.take("add")  # and from then on they have asked for it
        self.assertFalse(lent.unasked)

    def test_a_tool_they_have_taken_this_very_moment(self):
        """Remove and L in one go: L was there before the brush."""
        for tool in ("Lasso", "MagicWand", "RectMarquee"):
            with self.subTest(tool):
                editor = Editor(tool)
                lent = self.hand_over(editor)
                self.assertEqual((editor.tool, lent.use), (tool, ""))
                lent.take("add")  # asked for
                self.assertEqual(editor.tool, "SelectionBrush")

    def test_not_in_the_middle_of_a_transform(self):
        editor = Editor()
        lent = self.hand_over(editor)
        editor.box = True
        lent.own_letter()
        time.sleep(0.1)
        self.assertEqual((editor.tool, editor.lost), ("SelectionBrush", False))
        editor.box = False
        self.assertTrue(self.until(lambda: editor.tool == "PolygonLasso"))

    def test_written_into_a_dialog_that_has_just_opened(self):
        """Ctrl+Shift+N, and "lips" at once: the look from before that dialog knows nothing of it."""
        for opened in ({"dialogs": [{"id": "1"}]}, {"layerMenu": {"at": [1, 2]}}):
            with self.subTest(opened):
                editor = Editor()
                lent = self.hand_over(editor)
                editor.open = opened
                self.give(lent)
                self.assertEqual((editor.tool, lent.use, lent.unasked), ("SelectionBrush", "add", True))

    def test_what_was_wished_before_comes_first(self):
        """Select, and L at once: Pick waits for the word that it has its tool."""
        editor = Editor()
        lent = self.hand_over(editor)
        said, editor.box = [], True  # it has to wait
        lent.want("pick", said.append)
        lent.own_letter()
        editor.box = False
        lent.hurry()
        self.assertTrue(self.until(lambda: said))
        self.assertEqual((said, lent.use), ([""], "pick"))

    def test_an_older_photocraft_that_keeps_no_such_list(self):
        editor = Editor()
        with patch.object(editor, "run", side_effect=lambda command, **p: (
                lending.Editor.run(editor, command, **p) if command.startswith("tools") else self.refuse(command))):
            lent = self.hand_over(editor)
        self.assertEqual((editor.tool, lent.use), ("SelectionBrush", "add"))

    def test_the_lesson_asks_for_its_brush(self):
        """Remove was pressed, and its command came to nothing: another photo was in front by then. What it had set for that brush
        was still there, and the lesson that was opened next left them their lasso."""
        editor = Editor("Lasso")
        lent = self.lent(editor)
        lent.offered = next_step.THEIRS
        service = Mock(lent=lent, client=editor)
        lesson = Mock(**{"ws.bar.service": service, "ws.bar.watcher.snapshot.return_value": {}})
        with patch.object(first_lesson.canvas_actions, "run_editor", side_effect=lambda service, action, *_a, **_more: service.lent.take(action)):
            first_lesson.Lesson._brush(lesson)
        self.assertEqual((editor.tool, lent.use, lent.unasked), ("SelectionBrush", "add", False))

    @staticmethod
    def refuse(command):
        raise ControlError(f"{command}: unknown command")


class TheHandHearsIt(unittest.TestCase):
    """win_shortcut.Hand.lasso"""

    def setUp(self):
        self.desk = keys.Desk()
        self.hand = Hand(self.desk)
        self.look()

    def look(self, *down, tapped=()):
        self.desk.down = set(down)
        self.desk.tapped.update(tapped)
        self.hand.look()

    def heard(self, *looks):
        self.hand.lasso = NEVER
        for down in looks:
            self.look(*down)
        return self.hand.lasso > NEVER

    def test_when_it_is_up_again(self):
        self.assertFalse(self.heard((L,), (L,)))
        self.assertTrue(self.heard(()))
        self.hand.lasso = NEVER
        self.look(tapped=[L])  # down and up between two looks
        self.assertGreater(self.hand.lasso, NEVER)

    def test_other_shortcuts(self):
        """Ctrl+L opens Levels, and Shift+L goes on to the next lasso by itself."""
        for other in (0x10, 0x11, 0x12, 0x5B):
            with self.subTest(other):
                self.assertFalse(self.heard((other,), (other, L), (other,), ()))

    def test_the_name_of_a_file(self):
        """Windows' own windows to open and to save a file are PhotoCraft's too: after "valley.jpg" the brush had gone."""
        self.desk.asks_for_a_file = True
        self.assertFalse(self.heard((ord("A"),), (L,), ()))
        self.look(tapped=[L])
        self.assertEqual((self.hand.lasso, self.hand.wrote), (NEVER, NEVER))
        self.look(L)
        self.desk.asks_for_a_file = False
        self.look()
        self.assertEqual(self.hand.lasso, NEVER)

    def test_other_letters(self):
        self.hand.wrote = NEVER
        for down in ((L,), (), (0x11,), (0x11, ord("J")), (0x12, ord("E")), ()):
            self.look(*down)
        self.assertEqual(self.hand.wrote, NEVER)
        self.look(0x10, ord("I"))
        self.assertGreater(self.hand.wrote, NEVER)

    def test_what_is_written_elsewhere(self):
        self.desk.in_front = False
        self.assertFalse(self.heard((L,), ()))
        self.look(tapped=[L])
        self.desk.in_front = True
        self.assertFalse(self.heard((), ()))


class L_InPhotoCraft(keys.Rig):
    """canvas_keys.Keys._their_letter"""

    def setUp(self):
        super().setUp()
        self.lent = self.service.lent
        self.lent.use, self.lent.unasked, self.lent.own_letter = "add", True, Mock()
        self.pc["tool"] = "SelectionBrush"
        self.click(self.at, "roodini")

    def strike(self, *, then=True):
        self.hand.lasso = self.tick()
        if then:
            self.keys.step()
            self.keys.step()
        count, _ = self.lent.own_letter.call_count, self.lent.own_letter.reset_mock()
        return count

    def test_once_for_each_press(self):
        self.assertEqual(self.strike(), 1)
        self.keys.step()
        self.lent.own_letter.assert_not_called()

    def test_one_they_have_asked_for(self):
        self.lent.unasked = False
        self.assertEqual(self.strike(), 0)

    def test_it_was_a_little_early(self):
        """Remove, and L at once: the brush comes a moment later."""
        self.lent.use, self.ws._running = "", "add"
        self.assertEqual(self.strike(), 0)
        self.lent.use, self.ws._running = "add", None
        self.keys.step()
        self.lent.own_letter.assert_called_once_with()

    def test_one_from_long_before_the_brush(self):
        self.lent.use = ""
        self.assertEqual(self.strike(), 0)
        self.lent.use = "add"
        self.keys.step()
        self.lent.own_letter.assert_not_called()

    def test_not_in_the_middle_of_a_stroke(self):
        self.tether.down.return_value = True
        self.assertEqual(self.strike(), 0)
        self.tether.down.return_value = False
        self.keys.step()
        self.lent.own_letter.assert_called_once_with()

    def test_the_name_of_a_layer(self):
        self.click(keys.PANELS)
        self.at = keys.PANELS
        self.assertEqual(self.strike(), 0)
        self.at = keys.PICTURE  # a layer was chosen there, and the hand is over the picture
        self.assertEqual(self.strike(), 1)

    def test_a_layer_was_chosen(self):
        """Remove, a click on a layer, and L with the hand still there: the outline was a band of pink again."""
        self.click(keys.PANELS)
        self.at = keys.PANELS
        self.hand.wrote = self.tick() - 9  # before that click
        self.assertEqual(self.strike(), 0)
        self.at = keys.PICTURE
        self.keys.step()
        self.lent.own_letter.assert_called_once_with()
        self.keys.step()
        self.lent.own_letter.assert_called_once_with()

    def test_a_layer_was_renamed(self):
        self.click(keys.PANELS)
        self.at = keys.PANELS
        self.hand.wrote = self.tick()
        self.assertEqual(self.strike(), 0)
        self.hand.wrote = self.tick()  # "lilly lake"
        self.at = keys.PICTURE
        self.assertEqual(self.strike(), 0)

    def test_the_letter_of_a_menu_is_over_with_it(self):
        self.click(keys.HELP_MENU)
        self.at = keys.HELP_MENU
        self.assertEqual(self.strike(), 0)
        self.click(keys.PANELS)
        self.at = keys.PANELS
        with patch.dict(self.pc, menuOpen=True):
            self.assertEqual(self.strike(), 0)
        self.at = keys.PICTURE
        self.keys.step()
        self.lent.own_letter.assert_not_called()

    def test_something_is_open(self):
        for change in ({"menuOpen": True}, {"unfinished": True}, {"chrome": {**keys.CANVAS, "dialog": True}}):
            with self.subTest(change), patch.dict(self.pc, change):
                self.assertEqual(self.strike(), 0)
        self.hand.on_bar = self.tick()
        self.assertEqual(self.strike(), 0)

    def test_also_while_roodini_is_hidden(self):
        with patch.object(self.bar, "gui_hidden", True):
            self.assertEqual(self.strike(), 1)


class RemoveHandsItOver(steps.RemoveRig):
    def test_it_says_that_nobody_asked(self):
        self.ws.open_tool("remove")
        self.assertEqual((self.commands, self.lent.offered), (["add"], next_step.THEIRS))
        self.press("add")
        self.assertEqual(self.lent.offered, frozenset())

    def test_where_nobody_hears_the_letter(self):
        """macOS and Linux: whoever knew Roodini without it takes the brush with its button, as always."""
        self.tether.hand.side_effect = lambda: None
        self.ws.from_before = True
        self.ws.open_tool("remove")
        self.assertEqual(self.commands, [])
        self.press("add")
        self.assertEqual(self.commands, ["add"])
        self.ws.from_before = False
        self.ws.open_tool("remove")
        self.assertEqual(self.commands, ["add", "add"])


class WhoKnowsIt(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profile = Path(folder.name)

    def test_generate_alone_is_enough(self):
        for prefs, known in (({"canvasTool": "generate", "prompts": ["a red kite"]}, True), ({"generateModel": "z"}, True),
                             ({"canvasTool": "remove", "prompts": [], "generateModel": ""}, False)):
            with self.subTest(prefs):
                self.assertIs(versions.knows(prefs, self.profile), known)
        (self.profile / versions.CHOICES[0]).write_text(json.dumps({"kept": "RORem"}), encoding="utf-8")
        self.assertTrue(versions.knows({}, self.profile))

    def test_the_card_comes_after_the_update(self):
        prefs = {"canvasTool": "generate", "prompts": ["a red kite"], versions.SEEN: "0.56.1"}
        ws = Mock(news_planned=False)
        ws.bar.prefs, ws.bar.profile = prefs, self.profile
        canvas_help.on_open(ws)
        self.assertTrue(versions.news_due(prefs, knows=ws.knows_roodini))

    def test_it_says_what_has_changed_for_them(self):
        """Older versions read the same lines to whoever they offer the update."""
        for seen in ("0.56.1", "0.55.1"):
            lines = versions.news(versions.changelog(), __version__, seen)
            self.assertTrue([line for line in lines if "Generate" in line and "New layer" in line], lines)

    def test_who_knew_it_without_the_brush(self):
        for seen, known, before in (("0.56.1", True, True), (None, True, True), ("0.57.0", True, False), ("0.56.1", False, False)):
            with self.subTest(seen=seen, known=known):
                prefs = {versions.SEEN: seen} if seen else {}
                self.assertIs(versions.from_before(prefs, known), before)
                prefs[versions.SEEN] = __version__  # the news was shown
                self.assertIs(versions.from_before(prefs, True), before, "at every later start too")


if __name__ == "__main__":
    unittest.main()
