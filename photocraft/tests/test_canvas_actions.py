# SPDX-License-Identifier: Apache-2.0
"""Canvas command tests with an in-memory control client and no editor."""

import re
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "gimp-roodini")]
from roodini_photocraft import canvas_actions  # noqa: E402
from roodini_photocraft.canvas_actions import SELECT_AND_MASK, grow_selection, run_editor  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.selection import key_for  # noqa: E402


class CanvasActionTests(unittest.TestCase):
    def setUp(self):
        self.doc = {
            "name": "Lake.pcraft", "width": 1600, "height": 900, "revision": 9,
            "hasSelection": True, "selectionBounds": [100, 210, 75, 51], "activeLayer": 3,
        }
        self.key = key_for(0, self.doc)
        self.client = Mock()
        self.client.call.return_value = {"session": {"active": 0}, "document": self.doc}
        self.lock = threading.Lock()
        self.service = SimpleNamespace(
            client=self.client, _operation_lock=self.lock, busy=Mock(return_value=False), layers=[], start=Mock(),
            lent=Mock(),
        )

    def test_known_history_and_view_actions(self):
        for action, command in (
            ("undo", "history.undo"), ("redo", "history.redo"),
            ("fit", "view.fitOnScreen"), ("actual", "view.actualPixels"),
            ("zoom_in", "view.zoomIn"), ("zoom_out", "view.zoomOut"),
            ("edges", "view.show.selectionEdges"), ("screen", "view.screenMode.cycle"),
        ):
            with self.subTest(action=action):
                self.client.reset_mock()
                run_editor(self.service, action, self.key)
                # What changes the picture is run together with a look whether it is in front still (right_tab).
                looks = [call.call("ui.inspect")] * (2 if action in ("undo", "redo") else 1)
                self.assertEqual(self.client.mock_calls, [*looks, call.run(command)])
                self.assertFalse(self.lock.locked())

    def test_the_brushes_are_lent(self):
        """PhotoCraft's Selection Brush goes back to the artist's own tool afterwards (lent_tool.LentTool)."""
        for mode in ("add", "subtract"):
            self.client.reset_mock()
            self.service.lent.reset_mock()
            self.service.lent.take.side_effect = lambda _use: self.assertTrue(self.lock.locked())
            run_editor(self.service, mode, self.key)
            self.assertEqual(self.service.lent.mock_calls, [call.take(mode)])
            self.assertEqual(self.client.mock_calls, [call.call("ui.inspect")])

    def test_select_and_mask_is_a_menu_entry(self):
        run_editor(self.service, SELECT_AND_MASK, self.key)
        self.assertEqual(self.client.mock_calls,
                         [call.call("ui.inspect"), call.call("ui.menu.invoke", id="select.selectAndMask")])
        self.assertFalse(self.lock.locked())

    def test_a_slider_without_a_chosen_layer(self):
        """He had clicked into the photo with PhotoCraft's Move tool. No layer was chosen any more, "Open it" said that PhotoCraft did not open
        it, and in PhotoCraft's menu it was grey."""
        light, one = canvas_actions.photocraft_itself.LIGHT, [{"id": 7, "name": "Background", "children": []}]
        for layers, chosen, said in ((one, 7, ""), (one, None, ""), ([*one, {"id": 8, "name": "Object Removal"}], None, canvas_actions.NO_LAYER),
                                     ([{"id": 7, "name": "Group", "children": one}], None, canvas_actions.NO_LAYER), ([], None, canvas_actions.NOT_THERE.format(where=light.where))):
            with self.subTest(layers=len(layers), chosen=chosen):
                state, ran = {"chosen": chosen, "open": []}, []

                def call(method, state=state, layers=layers, **params):
                    if method == "ui.inspect":
                        return {"document": {"name": "castle.jpg", "layers": layers, "activeLayer": state["chosen"]}, "dialogs": state["open"]}
                    if state["chosen"] is None:
                        raise ControlError("ui.menu.invoke: the command is not available")
                    state["open"] = [params["id"]]

                client = SimpleNamespace(call=call, run=lambda command, state=state, ran=ran, **params: (ran.append(command), state.update(chosen=params["layer"])))
                if said:
                    with self.assertRaisesRegex(ValueError, re.escape(said)):
                        canvas_actions._open(client, light.where)
                else:
                    canvas_actions._open(client, light.where)
                    self.assertEqual((state["open"], ran), ([light.menu], [] if chosen else ["layer.select"]))

    def test_select_and_mask_pressed_twice_or_refused(self):
        """A second press comes before the bars make way for the dialog the first one opened: that is no error."""
        view, asked = self.client.call.return_value, []

        def answer(method, **_params):
            asked.append(method)
            if method == "ui.menu.invoke":
                raise ControlError("ui.menu.invoke: command is unavailable while a modal dialog is open")
            return {**view, "dialogs": dialogs}

        self.client.call.side_effect = answer
        dialogs = [{"key": "select.selectAndMask"}]
        run_editor(self.service, SELECT_AND_MASK, self.key)
        self.assertEqual(asked, ["ui.inspect", "ui.menu.invoke", "ui.inspect"])
        dialogs = []
        with self.assertRaises(ValueError) as caught:
            run_editor(self.service, SELECT_AND_MASK, self.key)
        self.assertEqual(str(caught.exception),
                         "PhotoCraft did not open Select and Mask. Open it from PhotoCraft's Select menu.")
        self.assertFalse(self.lock.locked())

    def test_can_add_but_cannot_subtract_from_nothing(self):
        self.doc.update(hasSelection=False, selectionBounds=None)
        key = key_for(0, self.doc)
        with self.assertRaises(ValueError):
            run_editor(self.service, "subtract", key)
        self.service.lent.take.assert_not_called()
        run_editor(self.service, "add", key)
        self.service.lent.take.assert_called_once_with("add")

    def test_missing_or_stale_document_does_not_run(self):
        with self.assertRaises(ValueError):
            run_editor(self.service, "undo", "")
        self.doc["revision"] += 1
        with self.assertRaises(ValueError):
            run_editor(self.service, "undo", self.key)
        self.client.call.return_value = {}
        with self.assertRaises(ValueError):
            run_editor(self.service, "undo", self.key)
        self.client.run.assert_not_called()
        self.assertFalse(self.lock.locked())

    def test_unsupported_tool_does_not_switch_to_painting(self):
        self.client.call.return_value["tool"] = "Move"
        self.service.lent.take.side_effect = ControlError("No Selection Brush")
        with self.assertRaises(ControlError):
            run_editor(self.service, "add", self.key)
        self.assertEqual(self.client.mock_calls, [call.call("ui.inspect"), call.call("ui.inspect")])
        self.assertFalse(self.lock.locked())

    def test_a_photocraft_that_does_not_say_its_tool_gets_the_brush_as_before(self):
        """Nothing can be lent there (lent_tool.NO_TOOL), so nothing comes back either. It paints all the same."""
        self.service.lent.take.side_effect = ControlError("This PhotoCraft does not tell which tool is on.")
        for mode in ("add", "subtract"):
            self.client.reset_mock()
            run_editor(self.service, mode, self.key)
            self.assertEqual(self.client.mock_calls[-2:], [call.run("tools.select.selectionBrush"),
                                                           call.call("ui.set", selectionBrush={"mode": mode})])
            self.assertFalse(self.lock.locked())

    def test_conflicting_actions_rejected(self):
        with self.lock, self.assertRaises(RuntimeError):
            run_editor(self.service, "undo", self.key)
        with self.assertRaises(ValueError):
            run_editor(self.service, "layer.delete", self.key)
        for busy, layers in ((True, []), (False, [object()])):
            self.service.busy.return_value, self.service.layers = busy, layers
            with self.assertRaises(RuntimeError):
                run_editor(self.service, "redo", self.key)
            with self.assertRaises(RuntimeError):
                grow_selection(self.service, self.key, 4)
        self.assertFalse(self.lock.locked())
        self.assertEqual(self.client.mock_calls, [])
        self.service.start.assert_not_called()

    def test_grow_reuses_existing_checked_job(self):
        self.service.start.side_effect = lambda *_: self.assertFalse(self.lock.locked())
        for pixels in (1, 6, 500):
            grow_selection(self.service, self.key, pixels)
            self.service.start.assert_called_with("select", {"action": "grow", "key": self.key, "pixels": pixels})
        self.assertEqual(self.service.start.call_count, 3)
        self.assertEqual(self.client.mock_calls, [])

    def test_invalid_grow_never_starts(self):
        for pixels in (0, -1, 501, 2.5, "5", None, True):
            with self.assertRaises(ValueError):
                grow_selection(self.service, self.key, pixels)
        with self.assertRaises(ValueError):
            grow_selection(self.service, "", 4)
        self.service.start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
