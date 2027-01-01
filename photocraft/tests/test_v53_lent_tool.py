# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.53: PhotoCraft's tool is lent to Pick or to Paint, and the artist's own comes back (``lent_tool.LentTool``).

``Editor`` is a PhotoCraft that has a tool, notes the last one of each letter once a frame as the real one does, and
refuses what the real one refuses. No window and no network."""

import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from roodini_photocraft import lent_tool  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.lent_tool import FILE, LentTool  # noqa: E402
from roodini_photocraft.live_rules import IDLE  # noqa: E402

LASSOS = ("SelectionBrush", "Lasso", "PolygonLasso", "MagneticLasso")


class Editor:
    transforms = tells = True  # with ``box``: its menus are grey then

    def __init__(self, tool="Move", lasso="PolygonLasso", knows=True):
        self.tool, self.knows, self.open = tool, knows, {}
        self.box = False  # something is being transformed
        self.letter = lasso  # what L chooses
        self.log, self.brush, self.gone = [], None, False
        self.lock = threading.Lock()

    def _frame(self):
        """PhotoCraft notes its tool once a frame."""
        if self.tool in LASSOS:
            self.letter = self.tool

    def call(self, method, **p):
        with self.lock:
            if self.gone:
                raise ControlError("PhotoCraft is not answering")
            self.log.append((method, p))
            if method == "ui.inspect":
                self._frame()
                return {"tool": self.tool, "dialogs": [], **self.open}
            if method == "ui.menu.list":
                if not self.tells:
                    raise ControlError("unknown method `ui.menu.list`")
                on = not self.box
                return {"menus": [{"label": "File", "items": [
                    {"id": "file.open", "enabled": True}, {"label": "Export", "items": [
                        {"id": "file.export.shareJpg", "enabled": on},
                        {"id": "file.export.saveForWebLegacy", "enabled": False}]}]},
                    {"label": "Edit", "items": [{"id": "edit.freeTransform", "enabled": True}, {"separator": True},
                                                {"id": "edit.freeTransformCopy", "enabled": False}]}]}
            if method == "ui.set":
                if "tool" in p:
                    if p["tool"] == IDLE and not self.knows:
                        raise ControlError(f"unknown tool `{IDLE}`")
                    if self.box and p["tool"] != self.tool:
                        self.box, self.lost = False, True
                    self.tool = p["tool"]
                if "selectionBrush" in p:
                    self.brush = p["selectionBrush"]["mode"]
                return {}
            if method == "ui.click":
                return {}
        raise AssertionError(method)

    def run(self, command, **p):
        with self.lock:
            if self.gone:
                raise ControlError("PhotoCraft is not answering")
            self.log.append((command, p))
            if command == "prefs.get":
                self._frame()
                return {"path": p["path"], "value": [self.letter, "Brush"]}
            if command == "tools.select.selectionBrush":
                self.tool = "SelectionBrush"
                return {}
        raise AssertionError(command)

    lost = False  # a transform was dropped with a change of the tool

    def set(self):
        return [p["tool"] for method, p in self.log if method == "ui.set" and "tool" in p]

    def asked(self):
        """How often its menus were asked for."""
        return sum(method == "ui.menu.list" for method, _p in self.log)


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def lent(self, editor, **more):
        return LentTool(editor, self.folder, log=Mock(), **more)

    @staticmethod
    def wish(lent, use, *, seconds=5.0):
        """What ``then`` is told, once the wish is so."""
        said, there = [], threading.Event()
        lent.want(use, lambda error: (said.append(error), there.set()))
        if not there.wait(seconds):
            raise AssertionError(f"{use!r} was never told")
        return said[0]

    def kept(self):
        try:
            return json.loads((self.folder / FILE).read_text(encoding="utf-8"))
        except FileNotFoundError:  # the worker may take it away at this very moment
            return None
        except PermissionError:  # Windows still shows it while it is being taken away
            return {}

    @staticmethod
    def until(so, seconds=3.0):
        end = time.monotonic() + seconds
        while not so() and time.monotonic() < end:
            time.sleep(0.01)
        return so()


class TheToolComesBack(Case):
    def test_the_artists_tool_comes_back_for(self):
        """Whatever ends Pick or Paint: (the artist's tool, what it is lent for in turn, what PhotoCraft has then)."""
        table = {
            "Pick and off": ("Lasso", ["pick"], "Lasso"),
            "Pick with the Brush": ("Brush", ["pick"], "Brush"),
            "Pick asked for twice": ("Crop", ["pick", "pick"], "Crop"),
            "Paint": ("Brush", ["add"], "Brush"),
            "Paint, then take away": ("Move", ["add", "subtract"], "Move"),
            "Pick, Paint and Pick": ("MagicWand", ["pick", "add", "pick"], "MagicWand"),
            "Pick, then Paint": ("Hand", ["pick", "subtract"], "Hand"),
        }
        for name, (own, uses, back) in table.items():
            with self.subTest(name):
                editor = Editor(own)
                lent = self.lent(editor)
                for use in uses:
                    self.assertEqual(self.wish(lent, use), "")
                    self.assertEqual(lent.use, use)
                    self.assertEqual(editor.tool, IDLE if use == "pick" else "SelectionBrush")
                    self.assertEqual(self.kept()["tool"], own)
                self.assertEqual(self.wish(lent, ""), "")
                self.assertEqual((editor.tool, lent.use, lent.theirs, self.kept()), (back, "", {}, None))
                self.assertEqual(lent.given[0], own)  # Roodini has put it back, nobody has chosen it (next_step)

    def test_the_letter_l_brings_the_lasso_from_before_the_brush(self):
        for own, lasso in (("Move", "PolygonLasso"), ("MagneticLasso", "MagneticLasso"), ("Brush", "SelectionBrush")):
            with self.subTest(own):
                editor = Editor(own, lasso)
                lent = self.lent(editor)
                self.wish(lent, "add")
                editor.call("ui.inspect")  # a frame later the brush is what L chooses
                self.assertEqual(editor.letter, "SelectionBrush")
                self.wish(lent, "")
                self.assertEqual((editor.tool, editor.letter), (own, lasso))

    def test_the_selection_brush_was_on_before(self):
        editor = Editor("SelectionBrush")
        lent = self.lent(editor)
        self.wish(lent, "add")
        self.assertEqual(self.kept(), None)  # nothing to give back
        self.wish(lent, "")
        self.assertEqual(editor.tool, "SelectionBrush")

    def test_paint_sets_the_brushs_mode_and_never_a_brush_that_paints_artwork(self):
        editor = Editor("Brush")
        lent = self.lent(editor)
        lent.take("subtract")
        self.assertEqual((editor.tool, editor.brush, lent.use), ("SelectionBrush", "subtract", "subtract"))
        self.assertNotIn("Eraser", editor.set())


class TheArtistChooses(Case):
    def test_a_tool_chosen_meanwhile_stays(self):
        for use in ("pick", "add"):
            with self.subTest(use):
                editor = Editor("Move")
                lent = self.lent(editor)
                self.wish(lent, use)
                editor.tool = "Gradient"
                self.wish(lent, "")
                self.assertEqual((editor.tool, lent.use, self.kept()), ("Gradient", "", None))
                self.assertEqual(lent.given[0], "")

    def test_a_tool_chosen_meanwhile_is_theirs_from_then_on(self):
        editor = Editor("Move")
        lent = self.lent(editor)
        self.wish(lent, "pick")
        editor.tool = "Eyedropper"
        self.wish(lent, "pick")
        self.wish(lent, "")
        self.assertEqual(editor.tool, "Eyedropper")

    def test_the_newest_wish_wins(self):
        editor, told = Editor("Move"), []
        lent = self.lent(editor)
        editor.open = {"dialogs": [{"id": 1}]}  # the first wish waits for it
        lent.want("pick", lambda error: told.append(("pick", error)))
        time.sleep(0.05)
        self.assertEqual((editor.tool, lent.use), ("Move", ""))
        lent.want("add", lambda error: told.append(("add", error)))
        time.sleep(0.05)
        editor.open = {}
        self.assertEqual(self.wish(lent, "pick"), "")
        self.assertEqual((editor.tool, lent.use, told), (IDLE, "pick", []))  # those before it are never told

    def test_it_waits_while_photocraft_has_something_open(self):
        for opened in ({"dialogs": [{"id": 1}]}, {"canvasToolMenu": {"pos": [1, 2]}}, {"textEdit": {"layer": 3}}):
            with self.subTest(opened):
                editor = Editor("Type")
                editor.open = opened
                lent, said = self.lent(editor), []
                lent.want("pick", said.append)
                time.sleep(0.1)
                self.assertEqual((editor.tool, said), ("Type", []))
                editor.open = {}
                until = time.monotonic() + 3
                while not said and time.monotonic() < until:
                    time.sleep(0.01)
                self.assertEqual((editor.tool, said), (IDLE, [""]))
                self.wish(lent, "")

    def test_the_menu_of_their_own_tool(self):
        editor = Editor("Lasso")
        lent, there = self.lent(editor), threading.Event()
        self.wish(lent, "pick")
        lent.menu((300.0, 200.0), lambda _error: there.set())
        self.assertTrue(there.wait(3))
        self.assertEqual(editor.log[-2:], [("ui.set", {"tool": "Lasso"}),
                                           ("ui.click", {"x": 300.0, "y": 200.0, "button": "right"})])
        self.assertEqual(self.wish(lent, "pick"), "")  # once it is gone
        self.assertEqual((editor.tool, lent.theirs), (IDLE, {"tool": "Lasso"}))
        self.wish(lent, "")
        self.assertEqual(editor.tool, "Lasso")


class ATransform(Case):
    """PhotoCraft drops a transform when its tool changes, and tells of one in its menus alone."""

    MEANWHILE = {"visible": True, "rect": [235.0, 634.0, 694.3, 670.0]}  # its task bar during Free Transform
    REST = {"visible": True, "rect": [416.0, 98.0, 718.7, 134.0]}
    NONE = {"visible": False, "rect": None}  # with a text layer, or while a selection is transformed

    def setUp(self):
        super().setUp()
        for name, value in (("PAUSE", 0.02), ("OFTEN", 0.1)):
            stack = patch.object(lent_tool, name, value)
            stack.start()
            self.addCleanup(stack.stop)

    def looks(self, editor, bar, revision=7):
        editor.open = {"document": {"revision": revision}, "taskBar": bar}

    def test_pick_waits_until_it_is_over(self):
        """Select was opened in the middle of one. Its end shows in PhotoCraft's own bar, in a step, or in nothing."""
        for name, bar, ends, revision in (("done", self.MEANWHILE, self.REST, 8),
                                          ("cancelled", self.MEANWHILE, self.REST, 7),
                                          ("a text layer, cancelled", self.NONE, self.NONE, 7)):
            with self.subTest(name):
                editor, said = Editor("Move"), []
                editor.box = True
                self.looks(editor, bar)
                lent = self.lent(editor)
                lent.want("pick", said.append)
                self.assertTrue(self.until(lambda lent=lent: lent.transforming))
                time.sleep(0.06)
                self.assertEqual((lent.transforming, editor.tool, lent.use, said), ("Move", "Move", "", []))
                editor.box = False
                self.looks(editor, ends, revision)
                self.assertTrue(self.until(lambda said=said: said))
                self.assertEqual((said, editor.tool, lent.use, lent.transforming, lent.theirs),
                                 ([""], IDLE, "pick", "", {"tool": "Move"}))
                self.wish(lent, "")
                self.assertFalse(editor.lost)

    def test_without_a_picture_nothing_is_waited_for(self):
        editor = Editor("Move")
        editor.box = True  # its menus are as grey then
        editor.open = {"document": None}
        lent = self.lent(editor)
        self.assertEqual((self.wish(lent, "pick"), editor.tool, editor.asked()), ("", IDLE, 0))

    def test_the_tool_comes_back_once_it_is_over(self):
        for name, bar in (("with its bar", self.MEANWHILE), ("without", self.NONE)):
            with self.subTest(name):
                editor = Editor("Lasso")
                lent = self.lent(editor)
                self.wish(lent, "pick")
                editor.box = True
                self.looks(editor, bar)
                lent.want("")
                time.sleep(0.08)
                self.assertEqual((editor.tool, self.kept()["tool"]), (IDLE, "Lasso"))  # a crash now is mended too
                editor.box = False
                self.looks(editor, self.REST)
                # The file goes last. It is not read here: Windows deletes none that somebody has open, and the worker tries once.
                self.assertTrue(self.until(lambda lent=lent: not lent.use and not (self.folder / FILE).exists()))
                self.assertEqual((editor.tool, editor.lost), ("Lasso", False))

    def test_its_menus_are_asked_seldom(self):
        """They are 50 ms of work for PhotoCraft, whose handles the artist is pulling."""
        editor, x = Editor("Move"), 0.0
        editor.box = True
        self.looks(editor, self.MEANWHILE)
        lent = self.lent(editor)
        lent.want("pick")
        for _ in range(10):  # a scroll and a zoom move the bar with the picture
            time.sleep(0.03)
            x += 40.0
            self.looks(editor, {"visible": True, "rect": [235.0 + x, 634.0 - x, 694.3 + x, 670.0 - x]})
        self.assertEqual(editor.asked(), 1)
        lent.hurry()  # the artist pressed Enter, say
        self.assertTrue(self.until(lambda: editor.asked() == 2))
        self.looks(editor, self.NONE)
        self.assertTrue(self.until(lambda: editor.asked() >= 4))  # nothing shows its end now
        lent.end()

    def test_a_tool_chosen_in_the_middle_of_it_is_not_taken_away(self):
        editor = Editor("Move")
        editor.box = True
        lent, said = self.lent(editor), []
        lent.want("pick", said.append)
        self.assertTrue(self.until(lambda: lent.transforming))
        editor.box, editor.tool = False, "Brush"  # PhotoCraft dropped the transform
        lent.hurry()
        time.sleep(0.1)
        self.assertEqual((editor.tool, said, lent.use), ("Brush", [], ""))
        self.wish(lent, "")  # Pick went off
        self.assertEqual(self.wish(lent, "pick"), "")  # and was pressed again
        self.assertEqual((editor.tool, lent.theirs), (IDLE, {"tool": "Brush"}))

    def test_a_new_wish_does_not_forget_it(self):
        """A pick that is found holds its selection back as long as ``transforming`` says so (service.Service)."""
        editor = Editor("Move")
        editor.box = True
        self.looks(editor, self.MEANWHILE)
        lent, said = self.lent(editor), []
        lent.want("pick")
        self.assertTrue(self.until(lambda: lent.transforming))
        go, look = threading.Event(), lent._look
        lent._look = lambda: (go.wait(5), look())[1]  # PhotoCraft is slow to answer the new one
        lent.want("pick", said.append)
        time.sleep(0.05)
        self.assertEqual(lent.transforming, "Move")
        go.set()
        time.sleep(0.05)
        editor.box, editor.tool = False, "Brush"  # PhotoCraft dropped the transform for the artist's new tool
        lent.hurry()
        self.assertTrue(self.until(lambda: not lent.transforming))
        time.sleep(0.05)
        self.assertEqual((editor.tool, said), ("Brush", []))
        lent.end()

    def test_whoever_asks_hears_when_it_is_over(self):
        editor, said = Editor("Lasso"), []
        lent = self.lent(editor)
        self.wish(lent, "pick")
        lent.settle(said.append)
        self.assertTrue(self.until(lambda: said))
        editor.box = True
        lent.settle(said.append)
        self.assertTrue(self.until(lambda: lent.transforming))
        self.assertEqual(said, [""])
        editor.box = False
        since = time.monotonic()
        lent.hurry()
        self.assertTrue(self.until(lambda: len(said) == 2))
        self.assertGreaterEqual(lent.asked, since)
        self.assertEqual((editor.tool, lent.use, editor.set()), (IDLE, "pick", [IDLE]))  # its tool stayed as it was

    def test_a_new_wish_comes_first(self):
        editor = Editor("Lasso")
        lent = self.lent(editor)
        self.wish(lent, "pick")
        editor.box = True
        lent.want("")
        self.assertTrue(self.until(lambda: lent.transforming))
        lent.take("add")  # Paint: the artist wants the brush now
        editor.box = False
        time.sleep(0.06)
        self.assertEqual((editor.tool, lent.use, lent.transforming), ("SelectionBrush", "add", ""))

    def test_closing_roodini_meanwhile_loses_nothing(self):
        editor = Editor("Lasso")
        lent = self.lent(editor)
        self.wish(lent, "pick")
        editor.box = True
        lent.end()  # the next start mends it
        self.assertEqual((editor.tool, editor.lost, self.kept()), (IDLE, False, {"tool": "Lasso", "use": "pick"}))

    def test_an_older_photocraft_that_does_not_tell(self):
        editor = Editor("Lasso")
        editor.box, editor.tells = True, False
        lent = self.lent(editor)
        self.assertEqual((self.wish(lent, "pick"), editor.tool), ("", IDLE))
        self.wish(lent, "")
        self.assertEqual(editor.tool, "Lasso")

    def test_a_photocraft_that_does_not_answer_is_told(self):
        editor = Editor("Lasso")
        lent = self.lent(editor)
        call = editor.call

        def busy(method, **p):
            if method == "ui.menu.list":
                raise ControlError("PhotoCraft is not answering")
            return call(method, **p)

        editor.call = busy
        self.assertIn("not answering", self.wish(lent, "pick"))
        self.assertEqual((editor.tool, lent.use, lent.transforming), ("Lasso", "", ""))


class WhereItGoesWrong(Case):
    def test_a_crash_is_mended(self):
        editor = Editor("Lasso")
        self.wish(self.lent(editor), "pick")  # that Roodini ends without a word
        self.assertEqual(self.kept(), {"tool": "Lasso", "use": "pick"})
        lent = self.lent(editor)
        lent.watch({"tool": IDLE, "dialogs": []})
        until = time.monotonic() + 3
        while editor.tool != "Lasso" and time.monotonic() < until:
            time.sleep(0.01)
        self.assertEqual(self.wish(lent, ""), "")
        self.assertEqual((editor.tool, self.kept()), ("Lasso", None))

    def test_a_crash_with_the_brush_is_mended_too(self):
        editor = Editor("Crop", "MagneticLasso")
        self.wish(self.lent(editor), "add")
        lent = self.lent(editor)
        lent.watch(editor.call("ui.inspect"))
        self.wish(lent, "")
        self.assertEqual((editor.tool, editor.letter, self.kept()), ("Crop", "MagneticLasso", None))

    def test_pick_before_the_first_look_forgets_nothing(self):
        """Its own note would take the place of the one an earlier session left."""
        editor = Editor("Lasso")
        self.wish(self.lent(editor), "pick")
        lent = self.lent(editor)
        self.assertEqual(self.wish(lent, "pick"), "")
        self.assertEqual(self.kept(), {"tool": "Lasso", "use": "pick"})
        lent.watch({"tool": IDLE})
        self.assertFalse(lent._due)
        self.wish(lent, "")
        self.assertEqual(editor.tool, "Lasso")

    def test_after_a_crash_a_tool_the_artist_took_stays(self):
        editor = Editor("Lasso")
        self.wish(self.lent(editor), "pick")
        editor.tool = "Gradient"
        lent = self.lent(editor)
        lent.watch({"tool": "Gradient"})
        self.wish(lent, "")
        self.assertEqual((editor.tool, self.kept()), ("Gradient", None))

    def test_a_file_that_says_nothing_useful_changes_nothing(self):
        for text in ("", "[]", '{"tool": 3, "use": "pick"}', '{"tool": "Lasso", "use": "other"}'):
            with self.subTest(text):
                (self.folder / FILE).write_text(text, encoding="utf-8")
                editor = Editor(IDLE)
                lent = self.lent(editor)
                lent.watch({"tool": IDLE})
                time.sleep(0.03)
                self.assertEqual((editor.tool, editor.set(), self.kept()), (IDLE, [], None))

    def test_an_older_photocraft_keeps_the_old_card(self):
        editor = Editor("Move", knows=False)
        lent = self.lent(editor)
        self.assertIn("unknown tool", self.wish(lent, "pick"))
        self.assertTrue(lent.refused)
        self.assertEqual((editor.tool, lent.use, self.kept()), ("Move", "", None))
        asked = len(editor.log)
        self.assertTrue(self.wish(lent, "pick"))  # not asked again
        self.assertEqual(len(editor.log), asked)
        self.assertEqual(self.wish(lent, "add"), "")  # Paint works with it as before

    def test_a_photocraft_that_did_not_answer_gets_its_tool_back_later(self):
        editor = Editor("Lasso")
        lent = self.lent(editor)
        self.wish(lent, "pick")
        editor.gone = True
        self.assertIn("not answering", self.wish(lent, ""))
        self.assertEqual(self.kept()["tool"], "Lasso")
        editor.gone = False
        lent.watch({"tool": IDLE})
        until = time.monotonic() + 3
        while lent.use and time.monotonic() < until:
            time.sleep(0.01)
        self.assertEqual((editor.tool, self.kept()), ("Lasso", None))

    def test_a_letter_held_when_pick_goes_off_lends_no_idle_tool(self):
        """PhotoCraft gives back what it had when a held letter is let go: that was the tool that does nothing."""
        editor = Editor("Move")
        lent = self.lent(editor)
        self.wish(lent, "pick")
        editor.tool = "Lasso"  # L is held
        self.wish(lent, "")
        self.assertEqual(editor.tool, "Lasso")
        editor.tool = IDLE  # and let go
        lent.watch({"tool": IDLE})
        until = time.monotonic() + 3
        while editor.tool == IDLE and time.monotonic() < until:
            time.sleep(0.01)
        self.assertEqual(editor.tool, "Move")

    def test_closing_gives_it_back_and_never_waits_long(self):
        editor = Editor("Crop")
        lent = self.lent(editor)
        self.wish(lent, "pick")
        lent.end()
        self.assertEqual((editor.tool, self.kept()), ("Crop", None))
        lent.end()  # again is harmless
        self.wish(lent, "pick")
        editor.call = lambda *_a, **_k: time.sleep(30)
        since = time.monotonic()
        lent.end()
        self.assertLess(time.monotonic() - since, lent_tool.LEAVING + 1.0)
        self.assertEqual(self.kept()["tool"], "Crop")  # the next start mends it

    def test_a_wish_that_waits_is_forgotten_when_roodini_closes(self):
        editor = Editor("Move")
        editor.open = {"dialogs": [{"id": 1}]}
        lent = self.lent(editor)
        lent.want("pick")
        time.sleep(0.05)
        lent.end()
        editor.open = {}
        time.sleep(0.4)
        self.assertEqual(editor.tool, "Move")


if __name__ == "__main__":
    unittest.main()
