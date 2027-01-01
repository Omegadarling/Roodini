# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.53, Paint: PhotoCraft's Selection Brush, lent by the slim bar, the Remove bar and the Select card. It works with
nothing selected yet, and the artist's own tool comes back afterwards.

The bars are test_canvas_bar's withdrawn windows over its stand-in editor. No PhotoCraft."""

import inspect
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_v53_bar as slim  # noqa: E402
from roodini_photocraft import canvas_actions, lent_tool  # noqa: E402
from roodini_photocraft.selection import key_for  # noqa: E402

NOTHING = {"selection": None, "selectionKey": None}
FULL, COMPACT = (1920, 1080), (1100, 700)
BRUSHES = {FULL: ((250, 30), (295, 30)), COMPACT: ((184, 25), (225, 25))}  # the brush and the eraser on the Remove bar


class TheButtons(slim.SlimRig):
    def click(self, at):
        strip, at = self.ws.strips["remove"], slim.contract.canvas.event(*at)
        strip._down(at)
        strip._up(at)

    def test_the_brush_works_with_nothing_selected(self):
        for pc in (NOTHING, {}):
            self.arrange(pc=pc)
            self.ws.open_tool("select")
            self.sync()
            with self.subTest(pc=pc), patch.object(self.ws, "_editor") as editor:
                self.button("Paint").invoke()
                self.ws.navigate("remove")  # without the brush that a press on Remove brings (next_step.entered)
                for size, (brush, _eraser) in BRUSHES.items():
                    self.fixture.tether.rect.return_value = (0, 0, *size)
                    self.sync()
                    self.click(brush)
                self.assertEqual(editor.mock_calls, [call("add", "doc")] * 3)

    def test_the_eraser_needs_a_selection(self):
        self.arrange(pc=NOTHING)
        self.ws.navigate("remove")
        for size, (_brush, eraser) in BRUSHES.items():
            self.fixture.tether.rect.return_value = (0, 0, *size)
            self.arrange(pc=NOTHING)
            self.sync()
            with self.subTest(size=size), patch.object(self.ws, "_editor") as editor:
                self.click(eraser)
                editor.assert_not_called()
                self.assertTrue(self.ws.strips["remove"].state.step_lit)  # what to do is said on the bar itself
                self.arrange()
                self.sync()
                self.click(eraser)
                editor.assert_called_once_with("subtract", "doc")

    def test_paint_takes_away_only_with_the_mode_and_something_selected(self):
        for mode, pc, expected in (("subtract", {}, "subtract"), ("subtract", NOTHING, "add"), ("add", {}, "add"),
                                   ("intersect", {}, "add"), ("replace", {}, "add")):
            self.arrange(pc=pc, live={"on": True, "mode": mode})
            self.sync()
            with self.subTest(mode=mode, pc=pc), patch.object(self.ws, "_editor") as editor:
                self.button("Paint").invoke()
                editor.assert_called_once_with(expected, "doc")
        self.assertEqual(self.toast(), [])  # the line says what to do with it

    def test_pressed_again_while_it_is_lit_it_goes_out(self):
        """As Pick does. A double click counts once, and with − lit it changes from adding to taking away."""
        clock = Mock(return_value=slim.NOW)
        with patch.object(slim.canvas_select_bar.time, "monotonic", clock), patch.object(self.ws, "_editor") as editor:
            for use, mode, after, asked in (("add", "replace", 5, None), ("add", "replace", 0.2, "add"),
                                            ("add", "subtract", 5, "subtract"), ("subtract", "subtract", 5, None),
                                            ("subtract", "add", 5, "add")):
                with self.subTest(use=use, mode=mode, after=after):
                    clock.return_value = slim.NOW
                    self.arrange(live={"on": True, "mode": mode})
                    self.sync()
                    self.arrange_brush(use, mode)
                    self.sync()
                    clock.return_value += after
                    self.sync()
                    editor.reset_mock()
                    self.lent.want.reset_mock()
                    self.button("Paint").invoke()
                    self.assertEqual([c.args[0] for c in editor.call_args_list], [asked] if asked else [])
                    self.assertEqual(self.lent.want.mock_calls, [] if asked else [call("")])

    def arrange_brush(self, use, mode):
        """PhotoCraft has its brush because of Paint: what ``arrange`` sets, without forgetting what was before."""
        vars(self.live).update(on=False, why="", mode=mode)
        self.lent.use = use
        self.pc["tool"] = "SelectionBrush"

    def test_the_line_says_how_to_paint(self):
        self.arrange(pc=dict(NOTHING, tool="SelectionBrush"), live={"on": False, "why": ""}, lent={"use": "add"})
        self.sync()
        self.assertEqual(" ".join(self.line().cget("text").split()), slim.canvas_select_bar.PAINTING)


class TheToolComesBack(slim.SlimRig):
    def paint(self, tool):
        """``tool`` is open, and its brush button was pressed."""
        self.arrange(live={"on": False, "why": ""}, pc={"tool": "SelectionBrush"})
        self.ws.open_tool(tool)
        with patch.object(self.ws, "_editor"):
            self.ws.invoke("add", None, None)
        self.lent.use = "add"
        self.lent.want.reset_mock()
        self.sync()
        self.lent.want.assert_not_called()

    def test_on_leaving(self):
        for tool, other in (("select", "remove"), ("remove", "select"), ("remove", "fill")):
            with self.subTest(tool):
                self.paint(tool)
                self.ws.open_tool(other)
                self.sync()
                self.sync()
                self.lent.want.assert_called_once_with("")  # asked once
                self.lent.use = ""
                self.sync()
                self.lent.want.assert_called_once_with("")

    def test_on_a_run(self):
        self.paint("remove")
        self.arrange(job=slim.OTHER, pc={"tool": "SelectionBrush"}, live={"on": False, "why": ""}, lent={"use": "add"})
        self.sync()
        self.sync()
        self.lent.want.assert_called_once_with("")  # so that its pink never lies over the results

    def test_not_for_a_pick_or_grow(self):
        for name, state in (("a pick", dict(picks=slim.running(), job=slim.JOB)),
                            ("Grow", dict(job=dict(slim.OTHER, kind="select")))):
            with self.subTest(name):
                self.paint("remove")
                self.arrange(pc={"tool": "SelectionBrush"}, live={"on": False, "why": ""}, lent={"use": "add"}, **state)
                self.ws.growing = name == "Grow"
                self.sync()
                self.lent.want.assert_not_called()
                self.ws.growing = False

    def test_the_other_tools_own_brush_stays(self):
        self.paint("select")
        self.ws.open_tool("remove")
        self.lent.want.assert_called_once_with("")
        with patch.object(self.ws, "_editor"):
            self.ws.invoke("subtract", None, None)
        self.lent.use = "subtract"
        self.sync()
        self.lent.want.assert_called_once_with("")

    def test_a_brush_that_waited_for_a_pick_is_not_for_the_next_tool(self):
        """Paint pressed while a pick runs waits behind it. By then the artist has gone on to Edit."""
        self.arrange(picks=slim.running(), job=slim.JOB, live={"on": False, "why": ""})
        self.ws.open_tool("select")
        with patch.object(self.ws, "_command") as command:
            self.ws.invoke("add", None, None)
            self.ws.open_tool("fill")
            self.sync()
            command.assert_not_called()
            command.side_effect = lambda action, *_: setattr(self.ws, "_running", action)
            self.arrange(live={"on": False, "why": ""})
            self.sync()
            self.assertEqual(command.call_args.args[0], "add")
            self.lent.use, self.ws._running = "add", None  # PhotoCraft has the brush now
            self.sync()
        self.lent.want.assert_called_once_with("")

    def test_pick_takes_it_over(self):
        self.paint("select")
        vars(self.live).update(on=True)
        self.lent.use = "pick"  # LivePick has asked for it
        self.sync()
        self.ws.open_tool("remove")
        self.sync()
        self.lent.want.assert_not_called()  # LivePick gives the tool back itself

    def test_a_hidden_roodini_keeps_the_brush(self):
        self.paint("remove")
        self.bar.gui_hidden = True
        self.ws.conceal()
        self.ws.sync()
        self.lent.want.assert_not_called()  # the artist is painting
        self.bar.gui_hidden = False
        self.sync()
        self.lent.want.assert_not_called()

    def test_an_error_in_it_never_closes_the_bars(self):
        self.paint("select")
        self.lent.want.side_effect = RuntimeError("gone")
        with patch("roodini_photocraft.canvas_bar.traceback.print_exc") as printed:
            self.ws.open_tool("remove")
            self.sync()
            self.sync()
        self.assertTrue(self.ws.active)
        self.assertEqual(printed.call_count, 1)


class ThePhotoCraftSide(unittest.TestCase):
    """``canvas_actions.run_editor`` lends the brush; ``lent_tool.LentTool`` gives the artist's tool back."""

    def service(self, selected):
        doc = {"name": "Lake.pcraft", "width": 1600, "height": 900, "revision": 9, "hasSelection": selected,
               "selectionBounds": [1, 2, 3, 4] if selected else None, "activeLayer": 3}
        client = Mock()
        client.call.return_value = {"session": {"active": 0}, "document": doc}
        return SimpleNamespace(client=client, _operation_lock=threading.Lock(), busy=lambda: False, layers=[],
                               lent=Mock()), key_for(0, doc)

    def test_run_editor_lends_it(self):
        for selected in (True, False):
            service, key = self.service(selected)
            canvas_actions.run_editor(service, "add", key)
            service.lent.take.assert_called_once_with("add")
            service.lent.reset_mock()
            if selected:
                canvas_actions.run_editor(service, "subtract", key)
                service.lent.take.assert_called_once_with("subtract")
            else:
                with self.assertRaises(ValueError):
                    canvas_actions.run_editor(service, "subtract", key)
                service.lent.take.assert_not_called()

    @unittest.skipUnless("groupTools" in inspect.getsource(lent_tool), "PhotoCraft's tool is not lent yet")
    def test_the_letter_l_brings_the_lasso_again(self):
        """PhotoCraft remembers the brush as the tool of the letter L: the one that was used last for it before is there
        again afterwards."""
        for lasso in ("Lasso", "MagneticLasso", "SelectionBrush"):
            with self.subTest(lasso):
                editor = Editor("Move", ["Move", lasso, "Brush"])
                tool = lent_tool.LentTool(editor)
                tool.take("add")
                self.assertEqual((editor.tool, tool.use, editor.letter()), ("SelectionBrush", "add", "SelectionBrush"))
                tool.take("")
                editor.call("ui.inspect")
                self.assertEqual((editor.tool, tool.use, editor.letter()), ("Move", "", lasso))


class Editor:
    """PhotoCraft's tool, and the ones it remembers for the letters: it notes a tool once a frame, as at a look."""

    def __init__(self, tool, used):
        self.tool, self.used = tool, used

    def letter(self):
        self.call("ui.inspect")
        return next(tool for tool in self.used if tool.endswith("Lasso") or tool == "SelectionBrush")

    def call(self, method, **params):
        if method == "ui.inspect":
            self.used = [self.tool, *(tool for tool in self.used if tool != self.tool)]
        self.tool = params.get("tool", self.tool)
        return {"tool": self.tool}

    def run(self, command, **params):
        if command == "prefs.get":
            return {"value": list(self.used)} if params == {"path": "groupTools"} else {}
        assert command == "tools.select.selectionBrush", command
        self.tool = "SelectionBrush"
        return {}


if __name__ == "__main__":
    unittest.main()
