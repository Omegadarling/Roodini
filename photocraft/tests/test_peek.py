# SPDX-License-Identifier: Apache-2.0
"""0.57: Hold for original in the photo itself (peek), and Left and Right between the results (result_keys)."""

import itertools
import sys
import time
import tkinter
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "tests"), str(ROOT.parent / "gimp-roodini")]

import test_canvas_results as reviews  # noqa: E402
import test_result_switch as switch  # noqa: E402
import test_v52_show as show  # noqa: E402
from roodini_photocraft import canvas_hold, canvas_results, canvas_widgets, pen, result_keys, ui, win_shortcut  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.look_back import LookBack  # noqa: E402
from roodini_photocraft.peek import Peek, earlier  # noqa: E402


class Editor(switch.Editor):
    """All of its results may be switched off for a moment, and a dialog can be open."""

    def __init__(self):
        super().__init__()
        self.undoable, self.dialog = True, False

    def run(self, command, **params):
        if self.dialog:
            raise ControlError("engine.execute: a modal dialog is open")
        if command != "layer.setProps":
            return super().run(command, **params)
        self.calls.append(command)
        next(r for r in self.rows if r["id"] == params["layer"])["visible"] = params["visible"]
        if self.undoable is not False:
            self.doc["history"].append("Layer Visibility")
        self.doc["revision"] += 1
        return self.after_write()

    def eyes(self):
        return [r["visible"] for r in self.rows]


class InThePhoto(unittest.TestCase):
    def setUp(self):
        with patch.object(switch, "Editor", Editor):
            rig = switch.PickerTests("test_repeated_switches_keep_undo_history_and_skip_extra_reads")
            rig.setUp()
        self.service, self.editor = rig.service, rig.editor
        self.service._history_left, self.service._job_base = [], ["Open"]
        self.service.bridge.dialog_open = lambda: self.editor.dialog
        self.peek = self.service.peek = Peek(self.service)
        self.cannot = Mock()

    def hold(self, on, seconds=5):
        self.peek.want(on, self.cannot)
        end = time.monotonic() + seconds
        while self.peek._working and time.monotonic() < end:
            time.sleep(0.005)
        self.assertFalse(self.peek._working)

    def test_the_result_goes_and_comes_back_and_nothing_else_has_changed(self):
        svc, editor = self.service, self.editor
        history = list(editor.doc["history"])
        for shown in (0, 2):
            svc.show_variation(shown)
            self.assertTrue(self.peek.possible())
            before = editor.eyes()
            self.hold(True)
            self.assertEqual(editor.eyes(), [False] * 3)
            self.hold(False)
            self.assertEqual((editor.eyes(), editor.undoable, editor.doc["history"]), (before, True, history))
            # As it was made, for Keep, Discard and + More: the revision they compare went along.
            self.assertEqual((svc._expected_history, svc._expected_revision), (history, editor.doc["revision"] - 2))
        self.cannot.assert_not_called()

    def test_a_change_of_the_artists_stays_one(self):
        self.editor.doc["revision"] += 1  # a stroke since the results came
        self.hold(True)
        self.hold(False)
        self.assertNotEqual(self.service._expected_revision, self.editor.doc["revision"] - 2)
        self.assertEqual(self.editor.eyes(), [True, False, False])

    def test_let_go_before_it_was_there(self):
        self.service._operation_lock.acquire()
        self.peek.want(True, self.cannot)
        self.peek.want(False)
        self.service._operation_lock.release()
        end = time.monotonic() + 5
        while self.peek._working and time.monotonic() < end:
            time.sleep(0.005)
        self.assertEqual((self.editor.eyes(), self.peek.hidden), ([True, False, False], None))

    def test_where_the_photo_cannot_show_it_the_card_does(self):
        for what, change in (("a dialog", lambda: setattr(self.editor, "dialog", True)),
                             ("eyes that count", lambda: setattr(self.editor, "undoable", None)),
                             ("switched off already", lambda: self.editor.rows[0].update(visible=False))):
            with self.subTest(what):
                self.setUp()
                change()
                self.hold(True)
                self.cannot.assert_called_once_with()
                self.assertEqual((self.peek.hidden, self.peek.wanted, self.editor.calls.count("layer.setProps")), (None, False, 0))

    def test_a_result_of_the_same_run_that_was_kept_before_goes_too(self):
        """Keep only 3, Bring back the others, Hold for original: it showed result 3 as the original."""
        svc, editor = self.service, self.editor
        kept = editor.doc["layers"][1]  # 9: it lies under the ones that wait, outside their folder
        svc._batch = {"beneath": (9, 77)}  # 77 was deleted by hand since
        run = editor.run
        editor.run = lambda command, **p: self.eye(run, command, p)
        history = list(editor.doc["history"])
        self.hold(True)
        self.assertEqual((editor.eyes(), kept["visible"]), ([False] * 3, False))
        self.hold(False)
        self.assertEqual((editor.eyes(), kept["visible"], self.peek.hidden), ([True, False, False], True, None))
        self.assertEqual((editor.doc["history"], svc._expected_revision), (history, editor.doc["revision"] - 2))
        kept["visible"] = False  # switched off by the person: it stays so
        self.hold(True)
        self.hold(False)
        self.assertFalse(kept["visible"])
        self.cannot.assert_not_called()

    def test_stopped_halfway_all_of_it_comes_back(self):
        svc, editor = self.service, self.editor
        kept = editor.doc["layers"][1]
        svc._batch = {"beneath": (9,)}
        run, shut = editor.run, [False]

        def one_then_a_dialog(command, **params):
            made = self.eye(run, command, params)
            editor.dialog = editor.dialog or (command == "layer.setProps" and not shut[0])
            return made

        editor.run = one_then_a_dialog
        self.hold(True)
        self.cannot.assert_called_once_with()
        self.assertEqual((kept["visible"], editor.eyes(), self.peek.hidden), (False, [True, False, False], {9: True, 11: True}))
        editor.dialog, shut[0] = False, True
        self.peek.look()  # the watcher's next look
        self.wait()
        self.assertEqual((kept["visible"], editor.eyes(), self.peek.hidden), (True, [True, False, False], None))

    def test_what_roodini_has_changed_before_goes_too(self):
        """Room with all the cables, taken out one after the other: "Original" was the room with one cable left. "Where is room with
        heap of cables?" asked one, and two more said that it was not their original."""
        svc, editor = self.service, self.editor
        editor.doc["layers"][0]["name"] = "Object Removal"  # the folder the results wait in
        rows = [{"id": 21, "name": "Object Removal \u00b7 LaMa", "visible": True, "kind": "Pixel"},
                {"id": 22, "name": "Object Removal", "visible": False, "kind": "Pixel"},  # switched off by the person
                {"id": 23, "name": "Generative Fill: a hat", "visible": True, "kind": "Pixel"},
                {"id": 24, "name": "My own", "visible": True, "kind": "Pixel"}]
        editor.doc["layers"][1:] = [*rows, {"id": 1, "name": "Background", "visible": True, "kind": "Pixel"}]
        run, together = editor.run, []

        def several(command, **params):
            if command != "layer.setProps" or "layers" not in params:
                return run(command, **params)
            together.append((tuple(params["layers"]), params["visible"]))
            for row in rows:
                if row["id"] in params["layers"]:
                    row["visible"] = params["visible"]
            editor.doc["revision"] += 1
            return None

        editor.run = several
        history, before = list(editor.doc["history"]), [row["visible"] for row in rows]
        self.hold(True)
        self.assertEqual((editor.eyes(), [row["visible"] for row in rows]), ([False] * 3, [False, False, False, True]))
        self.hold(False)
        self.assertEqual((editor.eyes(), [row["visible"] for row in rows]), ([True, False, False], before))
        self.assertEqual(together, [((21, 23), False), ((21, 23), True)])
        self.assertEqual((self.peek.hidden, editor.doc["history"], svc._expected_revision), (None, history, editor.doc["revision"] - 2))
        # One that the person switches meanwhile stays as they have it.
        self.hold(True)
        rows[0]["visible"] = True
        editor.run = lambda command, **params: self.one_of(rows, several, command, params)
        self.hold(False)
        self.assertEqual([row["visible"] for row in rows], before)
        self.cannot.assert_not_called()

    def test_an_undo_while_it_is_held_leaves_nothing_switched_off(self):
        """The results are gone then, and nobody would have switched the steps before them on again. The result itself waits for a
        Redo, which brings it back switched off."""
        svc, editor = self.service, self.editor
        before = {"id": 21, "name": "Object Removal", "visible": True, "kind": "Pixel"}
        editor.doc["layers"][0]["name"] = "Generative Fill"
        editor.doc["layers"][1:] = [before, {"id": 1, "name": "Background", "visible": True, "kind": "Pixel"}]
        run = editor.run

        def eyes(command, **params):
            if command != "layer.setProps" or 21 not in params.get("layers", [params.get("layer")]):
                return run(command, **params)
            before["visible"] = params["visible"]
            editor.doc["revision"] += 1
            return None

        editor.run, svc.look_back = eyes, LookBack(svc)
        self.hold(True)
        self.assertFalse(before["visible"])
        del editor.doc["layers"][0]  # the results, by an Undo
        svc.uncover = svc.lent = None
        svc._clear_choices("undone")
        svc.layers = []
        self.assertEqual((self.peek.hidden, svc.look_back.pending()), (None, True))
        with editor.sequence():
            view = editor.call("ui.inspect")
        svc.look_back.look(view)
        end = time.monotonic() + 5
        while svc.look_back._working and time.monotonic() < end:
            time.sleep(0.005)
        self.assertEqual((before["visible"], [gone for _layers, gone in svc.look_back.owed.values()]), (True, [frozenset({11})]))
        view["document"]["canRedo"] = False
        svc.look_back.look(view)
        self.assertFalse(svc.look_back.pending(), "it never comes again")

    @staticmethod
    def one_of(rows, run, command, params):
        if command == "layer.setProps" and params.get("layer") == 23:
            return run(command, layers=[23], visible=params["visible"])
        return run(command, **params)

    def test_which_layers_were_there_before(self):
        def row(layer, name, visible=True, children=(), kind="Pixel"):
            made = {"id": layer, "name": name, "visible": visible, "kind": "Group" if children else kind}
            return {**made, "children": list(children)} if children else made

        photo, bridge = row(1, "Background"), SimpleNamespace(cut_outs={"a.jpg": {6: (1,)}})
        waiting = row(5, "Generative Fill", True, [row(4, "Generative Fill (1)"), row(3, "Generative Fill (2)", False)])

        def before(*layers, mine=(3, 4)):
            return earlier({"document": {"name": "a.jpg", "layers": list(layers)}}, set(mine), bridge)

        self.assertEqual(before(waiting, photo), ((), ()))
        self.assertEqual(before(waiting, row(2, "Object Removal"), photo), ((2,), ()))
        self.assertEqual(before(row(8, "Work", True, [row(4, "Object Removal"), row(7, "Object Removal")]), photo, mine=(4,)), ((7,), ()))
        cut = row(6, "Cut out"), row(1, "Background", False)
        self.assertEqual(before(waiting, *cut), ((6,), (1,)), "a cut-out has hidden the photo: it is seen again")

    def eye(self, run, command, params):
        """The rig knows the eyes of the results alone."""
        if command != "layer.setProps" or params["layer"] != 9 or self.editor.dialog:
            return run(command, **params)
        self.editor.doc["layers"][1]["visible"] = params["visible"]
        self.editor.doc["revision"] += 1
        return None

    def test_only_edits_and_removals_in_the_picture_in_front(self):
        svc = self.service
        for change in ({"_choice_kind": "expand"}, {"_choice_kind": "generate"}, {"layers": []}):
            with self.subTest(change), patch.multiple(svc, **change):
                self.assertFalse(self.peek.possible())
        svc.state.review_where = "Lake.jpg"
        self.assertFalse(self.peek.possible())

    def test_a_dialog_that_opened_meanwhile_only_delays_it(self):
        self.hold(True)
        self.editor.dialog = True
        self.hold(False)
        self.assertEqual(self.editor.eyes(), [False] * 3)
        with patch.object(self.service, "_look", return_value=False), patch.object(self.service, "_look_made_left"), \
                patch.object(self.service, "_look_for_part_redo"):
            self.service._follow_look({})  # the watcher looks on: still open
            self.wait()
            self.assertEqual(self.editor.eyes(), [False] * 3)
            self.editor.dialog = False
            self.service._follow_look({})
            self.wait()
        self.assertEqual((self.editor.eyes(), self.peek.hidden), ([True, False, False], None))
        self.assertEqual(self.service._expected_revision, self.editor.doc["revision"] - 2)

    def wait(self):
        end = time.monotonic() + 5
        while self.peek._working and time.monotonic() < end:
            time.sleep(0.005)

    def test_while_it_is_held_nothing_brings_it_back(self):
        self.hold(True)
        self.peek.look()
        self.wait()
        self.assertEqual(self.editor.eyes(), [False] * 3)

    def test_another_result_and_a_keep_find_it_there_again(self):
        self.hold(True)
        self.service.show_variation(1)
        self.assertEqual((self.editor.eyes(), self.peek.hidden), ([False, True, False], None))
        self.hold(True)
        seen = []
        with patch.object(self.service, "_keep", side_effect=lambda _which: seen.append(self.editor.eyes()) or ""):
            self.service.keep("selected")
        self.assertEqual((seen, self.peek.hidden, self.peek.wanted), ([[False, True, False]], None, False))

    def test_closing_brings_it_back_and_results_that_end_are_forgotten(self):
        self.service.uncover = self.service.lent = None
        self.hold(True)
        self.service.leave_view()
        self.assertEqual(self.editor.eyes(), [True, False, False])
        self.hold(True)
        rows = deepcopy(self.editor.rows)
        self.service._clear_choices("undone")
        self.peek.look()
        self.wait()
        self.assertEqual((self.peek.hidden, self.editor.rows), (None, rows), "they are no longer Roodini's to switch")


class OnTheCard(reviews.ReviewTests):
    """The results' card (canvas_results), with a peek that only listens. Its own tests run in their own module."""

    locals().update(dict.fromkeys(name for name in dir(reviews.ReviewTests) if name.startswith("test_")))

    def setUp(self):
        super().setUp()
        self.service.peek = Peek(self.service)
        self.service.peek.possible = lambda: True
        self.service.peek.want = Mock()

    def test_hold_and_let_go(self):
        review = canvas_results.results(self.card).__self__
        review.hold(None)
        on, cannot = self.service.peek.want.call_args.args
        self.assertEqual((on, self.ws._hold_original, review._ready(), str(review.hold_button["state"])), (True, True, False, "normal"))
        self.assertEqual(review.hold_button["bg"], canvas_widgets.ACTIVE)
        self.ws.panel.assert_not_called()  # no card: the photo itself shows it
        review.refresh()
        self.assertEqual((str(review.hold_button["state"]), review.position["text"]), ("normal", "1 of 3"))
        review.act("selected")
        self.service.keep.assert_not_called()
        review.release(None)
        self.assertEqual(self.service.peek.want.call_args.args, (False,))
        self.assertEqual((self.ws._hold_original, review._ready(), review.hold_button["bg"]), (False, True, canvas_widgets.BG))
        self.ws.panel.assert_not_called()
        # The photo cannot show it: then the card with the old picture, as long as the button is held.
        review.hold(None)
        cannot()
        self.run_callback()
        self.ws.panel.assert_called_once_with("compare")
        review.release(None)
        self.ws.panel.assert_called_with(None)
        self.ws.panel.reset_mock()
        cannot()  # that came late
        self.run_callback()
        self.ws.panel.assert_not_called()

    def test_by_key(self):
        """Enter did nothing on this button, and a key that is held repeats itself: the photo must not flicker."""
        review = canvas_results.results(self.card).__self__
        keys, wanted = review.hold_keys, lambda: [call.args[0] for call in self.service.peek.want.call_args_list]
        for name in canvas_hold.KEYS:
            with self.subTest(name), patch.object(canvas_hold, "REPEATS", 20):
                self.service.peek.want.reset_mock()
                event = SimpleNamespace(keysym=name)
                ui.enter_is_up(self.root)
                for _ in range(4):
                    self.assertEqual(keys.down(event), "break")
                    keys.up(event)
                keys.down(event)
                self.assertEqual((wanted(), self.ws._hold_original), ([True], True))
                keys.up(event)
                until = time.monotonic() + 2
                while self.ws._hold_original and time.monotonic() < until:
                    self.root.update()
                self.assertEqual((wanted(), self.ws._hold_original), ([True, False], False))
                keys.down(SimpleNamespace(keysym="space"))
                keys.gone(None)  # another control has the keyboard now
                self.assertEqual(self.ws._hold_original, False)
        ui.enter_is_up(self.root)
        ui.enter_counts(review.hold_button)  # this Enter has pressed what stood here before, and is still down
        keys.down(SimpleNamespace(keysym="Return"))
        self.assertFalse(self.ws._hold_original)
        ui.enter_is_up(self.root)

    def test_the_card_goes_while_the_button_is_held(self):
        review = canvas_results.results(self.card).__self__
        review.hold(None)
        review.cleanup()
        self.assertEqual((self.service.peek.want.call_args.args, self.ws._hold_original), ((False,), False))

    def test_after_an_expand_it_is_a_card(self):
        self.service.peek.possible = lambda: False
        review = canvas_results.results(self.card).__self__
        review.hold(None)
        self.ws.panel.assert_called_once_with("compare")
        review.release(None)
        self.ws.panel.assert_called_with(None)

    def test_after_more_the_page_turns_to_the_first_new_one(self):
        review = canvas_results.results(self.card).__self__
        self.assertEqual(review.page, 0)
        review.cleanup()
        self.append(3)  # + More: the card is made anew after the run
        review = canvas_results.results(self.make_card()).__self__
        self.assertEqual((review.page, review.position["text"], review.keep_button["text"]), (1, "1 of 6", "Keep only 1"))
        self.service.show_variation.assert_not_called()  # the picture stays as it is
        review.turn(-1)
        review.refresh()
        self.assertEqual(review.page, 0, "and it turns once")
        self.service.state.variation_set += 1  # another run
        self.append(3)
        review.cleanup()
        self.assertEqual(canvas_results.results(self.make_card()).__self__.page, 0)

    def test_a_new_result_stands_beside_the_ones_before_it(self):
        """One more after three was alone on its page, and the chosen one was out of sight."""
        def numbers(review):
            return [w.itemcget(next(i for i in w.find_all() if w.type(i) == "text" and w.itemcget(i, "text").isdigit()), "text")
                    for w in review.strip.winfo_children() if w.winfo_class() == "Canvas"]

        self.pick(1)
        canvas_results.results(self.card).__self__.cleanup()
        self.append(1)
        review = canvas_results.results(self.make_card()).__self__
        self.assertEqual(numbers(review), ["1", "2", "3", "4"], "all of a run are seen at once, up to five")
        review.cleanup()
        self.append(3)
        review = canvas_results.results(self.make_card()).__self__
        self.assertEqual(numbers(review), ["3", "4", "5", "6", "7"])
        self.pick(3)
        review.refresh()
        self.assertEqual(numbers(review), ["3", "4", "5", "6", "7"], "one that is in sight turns no page")
        self.pick(0)
        review.refresh()
        self.assertEqual(numbers(review), ["1", "2", "3", "4", "5"])

    def test_the_arrow_keys(self):
        review = canvas_results.results(self.card).__self__
        self.ws.sync.side_effect = review.refresh
        review.step(-1)
        self.service.show_variation.assert_not_called()  # there is none before the first
        review.step(1)
        review.step(1)  # while PhotoCraft still switches to the second
        review.step(1)
        self.run_callback()
        self.assertEqual([call.args for call in self.service.show_variation.call_args_list][:1], [(1,)])
        while review.pending:
            self.run_callback()
        self.assertEqual(self.service.state.shown, 2)
        event, keys = SimpleNamespace(widget=tk_entry(self.card.body), keysym="Left"), SimpleNamespace(walking=False)
        card = SimpleNamespace(results=review, ws=SimpleNamespace(keys=keys))
        self.assertFalse(result_keys._pressed(card, event))  # in the note they move the cursor
        event.widget, keys.walking = self.card.body, True
        self.assertFalse(result_keys._pressed(card, event))  # and without a mouse the frame
        event.keysym, keys.walking = "Up", False
        self.assertFalse(result_keys._pressed(card, event))
        event.keysym = "Left"
        self.assertTrue(result_keys._pressed(card, event))
        self.run_callback()
        self.assertEqual(self.service.state.shown, 1)

    def test_an_arrow_that_shows_nothing_new_is_forgotten(self):
        """A click on a small picture came back to where the arrow had wanted to go."""
        review = canvas_results.results(self.card).__self__
        self.ws.sync.side_effect = review.refresh

        def switch(what, *args):
            what(*args)
            while review.pending:
                self.run_callback()
            return self.service.state.shown

        self.assertEqual([switch(review.step, 1) for _ in range(3)], [1, 2, 2])  # there is none after the last
        self.assertEqual(switch(review.act, 0), 0)
        self.assertEqual([switch(review.step, -1), switch(review.act, 2)], [0, 2])  # nor before the first
        self.ws._hold_original = True
        self.assertEqual(switch(review.step, -1), 2)  # the original is held in sight
        self.ws._hold_original = False
        self.assertEqual(switch(review.act, 0), 0)

    def test_an_arrow_during_a_change_that_failed_is_forgotten(self):
        """Change this one keeps the result first. An arrow pressed meanwhile led the next click on a small picture astray."""
        review = canvas_results.results(self.card).__self__
        self.ws.sync.side_effect = review.refresh
        self.service.change_this_one = Mock(side_effect=RuntimeError("PhotoCraft is busy."))
        review.act("change")
        review.step(1)
        self.run_callback()
        self.assertEqual((review.pending, review.problem, self.service.state.shown), (False, "PhotoCraft is busy.", 0))
        review.act(2)
        while review.pending:
            self.run_callback()
        self.assertEqual(self.service.state.shown, 2)

    def test_compare_puts_another_result_at_the_left(self):
        card = self.make_card()
        self.ws._hold_original = False
        refresh = canvas_results.compare(card)
        self.run_callback()

        def buttons():
            return {b["text"]: b for b in every(card.body) if isinstance(b, tkinter.Button) and b["text"]}

        self.assertEqual(list(buttons()), ["Original", "2", "3"])  # 1 is the one in the picture, at the right
        self.assertTrue(self.caption(card).startswith("Original  /  Result 1"))
        buttons()["3"].invoke()
        self.run_callback()
        self.assertTrue(self.caption(card).startswith("Result 3  /  Result 1"), self.caption(card))
        self.pick(2)  # the small pictures choose the right one: it cannot stand on both sides
        refresh()
        self.run_callback()
        self.assertTrue(self.caption(card).startswith("Original  /  Result 3"), self.caption(card))
        self.assertEqual(list(buttons()), ["Original", "1", "2"])

    def test_its_buttons_take_their_room_from_the_pictures(self):
        """With them the card was taller than the room above the bar: no caption, and a white scroll bar."""
        self.ws._hold_original = False
        several = self.make_card()
        canvas_results.compare(several)
        self.run_callback()
        tall = several.body.winfo_reqheight()
        self.service.layers = self.service.layers[:1]
        self.service.state.variations = self.service.state.variations[:1]
        self.service.state.shown = 0
        one = self.make_card()
        canvas_results.compare(one)
        self.run_callback()
        for card in (several, one):
            card.body.update_idletasks()
        self.assertLessEqual(several.body.winfo_reqheight(), one.body.winfo_reqheight())
        self.assertLess(one.body.winfo_reqheight() - tall, 12)

    def caption(self, card):
        return [w["text"] for w in every(card.body) if w.winfo_class() == "Label"][-1]


def every(root):
    for child in root.winfo_children():
        yield child
        yield from every(child)


def tk_entry(parent):
    import tkinter as tk

    return tk.Entry(parent)


LEFT, RIGHT = 0x01, 0x02  # Windows' codes of the mouse's buttons


class TheHand(unittest.TestCase):
    """win_shortcut.Hand: where the last press of a mouse button went, and whether Alt has led to PhotoCraft's menu bar. The
    arrow keys go by it."""

    def setUp(self):
        self.keys, self.at, self.clock = set(), ("photocraft", (5, 5)), itertools.count(1, 0.01)
        self.front = True
        self.hand = win_shortcut.Hand(SimpleNamespace(
            pointer=lambda: (*self.at[1], pen.SHOWN), under=lambda x, y: self.at[0], front=lambda: self.front,
            state=lambda code: (code in self.keys, False), others=lambda: False, swapped=lambda: False))
        patched = patch.object(win_shortcut, "time", SimpleNamespace(monotonic=lambda: next(self.clock)))
        patched.start()
        self.addCleanup(patched.stop)

    def look(self, *keys, at=None, front=True):
        self.keys, self.at, self.front = {*keys}, at or self.at, front
        self.hand.look()
        return self.hand.press and self.hand.press[1:]

    def tap(self, *keys):
        self.look(*keys)
        self.look()
        return self.hand.on_bar > (self.hand.press or (win_shortcut.NEVER,))[0]

    def test_only_a_new_press_on_one_of_the_two_counts(self):
        left, right = LEFT, RIGHT
        mine, theirs, nobody = ("roodini", (9, 9)), ("photocraft", (5, 5)), ("", (1, 1))
        self.assertIsNone(self.look(left), "it was down before anybody looked")
        for keys, at, wanted in (((), theirs, None), ((left,), theirs, theirs), ((left,), mine, theirs),  # it is drawn along
                                 ((), nobody, theirs), ((right,), nobody, theirs), ((), mine, theirs), ((right,), mine, mine)):
            self.assertEqual(self.look(*keys, at=at), wanted)

    def test_alt_leads_to_the_menu_bar(self):
        w = win_shortcut
        self.look()
        for key in (w.ALT, w.F10):
            for end in (key, w.ESC, w.ENTER, LEFT):
                with self.subTest(key=key, end=end):
                    self.assertTrue(self.tap(key))
                    self.look()
                    self.assertFalse(self.tap(end))
        for keys in ((w.ALT, w.CTRL), (w.ALT, LEFT)):  # AltGr, and Alt with a click
            self.assertFalse(self.tap(*keys))
        for _ in range(70):
            self.look(w.ALT)  # held for the wheel: a zoom
        self.assertFalse(self.tap())
        self.look(w.ALT)  # Alt+Tab, there and back
        self.look(w.ALT, front=False)
        self.assertFalse(self.tap())

    def test_the_worker_looks(self):
        tether, hand = Mock(), Mock()
        tether.focused_thread.return_value = 0  # also while another program is in front: that is how a press on PhotoCraft begins
        toggle = win_shortcut.WinToggle(tether, Mock(), hand)
        toggle._step()
        hand.look.assert_called_once_with()
        self.assertIs(toggle.hand, hand)


class TheKeys(show.Rig):
    """While results wait and the pointer is on the picture or on Roodini, Left and Right are Roodini's."""

    def setUp(self):
        super().setUp()
        self.fixture._waiting_results()
        self.tether = self.bar.tether
        self.tether.available, self.tether.front = True, Mock(return_value="photocraft")
        self.tether.want, self.tether.pressed = Mock(), Mock(return_value=False)
        self.hand = win_shortcut.Hand(None)
        self.tether.hand = lambda: self.hand
        self.pc["chrome"] = {"canvas": [72, 100, 1192, 800]}
        self.clock = itertools.count(1)
        self.at, self.over = (500, 500), None
        for name, answer in (("winfo_pointerxy", lambda: self.at), ("winfo_containing", lambda *_: self.over),
                             ("focus_get", lambda: None)):
            patched = patch.object(self.bar.root, name, answer)
            patched.start()
            self.addCleanup(patched.stop)
        patched = patch.object(self.ws, "_canvas_area", lambda _pc: ((80, 100, 1200, 800), []))
        patched.start()
        self.addCleanup(patched.stop)
        self.ws.sync()
        self.keys = self.ws.result_keys
        self.look()

    def tearDown(self):
        del self.tether, self.keys
        super().tearDown()

    def look(self):
        if self.keys._next is not None:
            self.bar.root.after_cancel(self.keys._next)
        self.keys._look()
        return self.keys.on

    def test_they_are_borrowed_while_they_are_meant(self):
        self.assertEqual(self.ws.main.name, "results")
        self.assertTrue(self.look())
        self.assertEqual([call.args for call in self.tether.want.call_args_list], [("previous", True), ("next", True)])
        self.at = 1300, 500  # over PhotoCraft's panels
        self.assertFalse(self.look())
        self.assertEqual([call.args for call in self.tether.want.call_args_list[2:]], [("previous", False), ("next", False)])
        self.over = self.ws.main.body  # over the card, wherever it lies
        self.assertTrue(self.look())
        self.over, self.at = None, (500, 500)
        for change in ({"menuOpen": True}, {"chrome": {"dialog": True}}):
            with patch.dict(self.pc, change):
                self.assertFalse(self.look(), change)
        self.tether.front.return_value = ""  # another program
        self.assertFalse(self.look())

    def test_not_in_another_picture(self):
        """The results wait in Lake, somebody works on in Castle: Left nudges what is selected there."""
        state = self.service.state.snapshot.return_value
        state["reviewWhere"] = "Lake.pcraft"
        self.assertFalse(self.look())
        self.over = self.ws.main.body  # on the results' own card they are still its keys
        self.assertTrue(self.look())
        state["reviewWhere"] = ""
        self.over = None
        self.assertTrue(self.look())

    def press(self, *at, whose="photocraft"):
        self.hand.press = next(self.clock), whose, at

    def test_not_in_photocrafts_fields_and_menus(self):
        """It tells of neither. The last press of the mouse does: the pointer may rest on the picture all the while."""
        for where in ((1290, 200), (52, 17), (400, 52), (20, 150)):  # the hex field of the color panel, File, options bar, tools
            with self.subTest(where):
                self.press(*where)
                self.assertFalse(self.look())
                self.over = self.ws.main.body
                self.assertFalse(self.look(), "resting the pointer on Roodini takes no cursor out of a field")
                self.over = None
                self.press(500, 500)
                self.assertTrue(self.look())
        self.press(1290, 200)
        self.press(1290, 500, whose="roodini")  # one of its cards may lie over the panels
        self.assertTrue(self.look())
        self.press(300, 85)  # the tab of the picture, right above the canvas: a way back to it
        self.assertTrue(self.look())

    def test_not_while_a_menu_of_photocrafts_is_open(self):
        """File, then Export with its arrow: that row lies over the picture, and Roodini is out of sight."""
        self.press(52, 17)
        self.ws.menu_open(True)
        self.press(300, 300)
        self.assertFalse(self.look())
        self.over = self.ws.main.body
        self.assertFalse(self.look())
        self.ws._menu = None  # it is gone
        self.assertTrue(self.look())

    def test_not_during_a_transform_or_a_crop(self):
        """There they nudge the frame, also while the pointer rests on Roodini."""
        self.press(500, 500)
        with patch.dict(self.pc, unfinished=True):
            self.assertFalse(self.look())
            self.over = self.ws.main.body
            self.assertFalse(self.look())
        self.assertTrue(self.look())

    def test_not_on_the_menu_bar_by_alt(self):
        self.press(500, 500)
        self.hand.on_bar = next(self.clock)
        self.assertFalse(self.look())
        self.press(500, 500)
        self.assertTrue(self.look())

    def test_not_for_somebody_who_walks_without_a_mouse(self):
        """There the arrows move the frame from one button to the next (canvas_keys)."""
        with patch.object(type(self.ws.keys), "walking", True):
            self.assertFalse(self.look())
        self.assertTrue(self.look())

    def test_not_while_somebody_writes(self):
        field = Mock()
        field.winfo_class.return_value = "Entry"
        with patch.object(self.bar.root, "focus_get", return_value=field):
            self.assertFalse(self.look())

    def test_a_press_shows_the_next_one(self):
        self.tether.pressed.side_effect = lambda name: name == "next"
        with patch.object(self.ws.main.results, "step") as step:
            self.look()
        step.assert_called_once_with(1)

    def test_they_go_back_with_the_results(self):
        self.assertTrue(self.keys.on)
        self.service.layers = []
        self.service.state.snapshot.return_value.update(state="idle", variations=[], spot=None)
        self.ws.sync()
        self.look()
        self.assertEqual((self.keys.on, self.keys._next), (False, None))  # and nothing looks any more
        self.assertEqual([call.args for call in self.tether.want.call_args_list[-2:]], [("previous", False), ("next", False)])

    def test_elsewhere_no_key_is_borrowed(self):
        self.look()
        self.keys._next, self.tether.available = None, False
        self.keys.follow()
        self.assertIsNone(self.keys._next)

    def test_windows_gets_two_keys_of_their_own(self):
        codes = [code for code, _key in win_shortcut.KEYS.values()]
        self.assertEqual(len(set(codes)), len(codes))
        self.assertEqual([win_shortcut.KEYS[name][1] for name in result_keys.KEYS], [0x25, 0x27])


if __name__ == "__main__":
    unittest.main()
