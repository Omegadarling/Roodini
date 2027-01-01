# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""An unsteady hand: buttons never drag, swapped cards settle, Esc never hides Roodini, right-click
opens a menu and quick Undo or Grow clicks wait their turn. Withdrawn windows, no editor, no network."""

import queue
import threading
import time
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

if __package__:
    from . import test_canvas_bar as canvas
else:
    import test_canvas_bar as canvas

from roodini_photocraft import canvas_actions, canvas_bar, canvas_card, canvas_layout, canvas_save
from roodini_photocraft import canvas_widgets as cw
from roodini_photocraft.canvas_strip import SETTLE, SLACK, near
from roodini_photocraft.selection import STALE, key_for

event = canvas.event


class Fixture(unittest.TestCase):
    def setUp(self):
        fixture = canvas.CanvasTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.bar, self.ws, self.service, self.pc = fixture.bar, fixture.canvas, fixture.service, fixture.pc
        self.service.state.cancel_requested = False

    def tearDown(self):
        del self.bar, self.ws, self.service, self.pc

    def widgets(self, parent, kind):
        for child in parent.winfo_children():
            if isinstance(child, kind):
                yield child
            yield from self.widgets(child, kind)

    def button(self, card, text):
        return next(b for b in self.widgets(card.body, tk.Button) if str(b["text"]).strip().startswith(text))

    def calls(self, until, limit=5.0):
        """Run what worker threads hand to the interface thread until ``until()`` holds."""
        end = time.monotonic() + limit
        while not until():
            if time.monotonic() > end:
                self.fail("timed out waiting for the interface thread")
            try:
                fn, args = self.bar.calls.get(timeout=0.02)
            except queue.Empty:
                continue
            fn(*args)

    def toast(self):
        t = self.ws.toast
        return " ".join(c["text"] for c in self.widgets(t.body, tk.Label)) if t and not t.closed else None

    def run_job(self, kind="fill", **extra):
        self.service.busy.return_value = True
        self.service.state.snapshot.return_value.update(
            state="running", fraction=0.3, elapsed=4, text="Painting", kind=kind, title="Edit", previewSeq=1,
            model="", message="", **extra)
        self.ws.sync()


class ButtonsNeverDragTests(Fixture):
    def test_slip_on_a_strip_control_clicks_and_keeps_the_bar_still(self):
        tools = self.ws.strips["remove"]   # the Undo bar is gone (round 3 #20): the Remove bar's Selection Brush
        point, pins = tools.point, dict(self.ws.pins)
        with patch.object(self.ws, "_editor") as editor:
            tools._down(event(250, 30))                    # Selection Brush, add
            tools._drag(event(250, 30, SLACK - 1, 3))
            tools._up(event(250, 30, SLACK - 1, 3))
            editor.assert_called_once_with("add", self.pc["documentKey"])
            editor.reset_mock()
            tools._down(event(250, 30))
            tools._up(event(250, 30, 60, 0))              # released well away: nothing happens
            editor.assert_not_called()
        self.assertEqual((tools.point, self.ws.pins), (point, pins))

    def test_the_name_hides_after_a_slip_and_takes_the_toolbar_along_when_it_is_pulled(self):
        ops = self.ws.strips["operations"]
        ops._down(event(40, 20))
        ops._up(event(40, 20, 5, 6))
        self.assertTrue(self.bar.gui_hidden)
        self.bar.toggle_gui()
        self.assertFalse(self.bar.gui_hidden)
        before = {name: strip.point for name, strip in self.ws.strips.items()}
        for x in (40, 90):  # the kangaroo, and the word
            ops._down(event(x, 20))
            ops._drag(event(x, 20, 60, -30))
            ops._up(event(x, 20, 60, -30))
        self.assertFalse(self.bar.gui_hidden)
        self.assertEqual({name: strip.point for name, strip in self.ws.strips.items()},
                         {name: (x + 120, y - 60) for name, (x, y) in before.items()})
        self.assertEqual(set(self.ws.pins), {canvas_layout.PLACE})

    def test_menu_opens_where_the_slipped_press_was(self):
        from roodini_photocraft import canvas_dropdown

        remove = self.ws.strips["remove"]
        # The repair-count link at the right of the second row (beside the selection's words since round 3).
        x, y, w, h = next(hit[:4] for hit in remove.hits if hit[4] == "method" and hit[1] > 60)
        with patch.object(canvas_dropdown, "show") as show:
            remove._down(event(x + w // 2, 90))           # the repair-count link opens the method menu
            remove._up(event(x + w // 2, 90, 0, 20))      # released just below the link
            show.assert_called_once()
            self.assertEqual(show.call_args.args[3], (x, y + h))

    def test_selection_words_refine_and_the_bar_drags_by_its_dots(self):
        # The size label left the picture for the Remove bar (round 3, #21); it keeps the label's click and press.
        bar = self.ws.strips["remove"]
        x, y, w, h = next(hit[:4] for hit in bar.hits if hit[4] == "refine")
        cx, cy = x + w // 2, y + h // 2
        with patch.object(self.ws, "panel") as panel:
            bar._down(event(cx, cy))
            bar._drag(event(cx, cy, 0, 30))               # pulled off the words: neither a click nor a move
            bar._up(event(cx, cy, 0, 30))
            panel.assert_not_called()
            self.assertEqual(self.ws.pins, {})
            bar._down(event(cx, cy))
            bar._up(event(cx, cy, 3, 2))
            panel.assert_called_once_with("refine")
        bar._down(event(15, 30))                          # the dots
        bar._drag(event(15, 30, 30, 0))
        bar._up(event(15, 30, 30, 0))
        self.assertIn(canvas_layout.PLACE, self.ws.pins)

    def test_card_buttons_click_when_released_just_outside(self):
        self.ws.navigate("fill")
        card = self.ws.main
        run = self.button(card, "Run edit")
        run.configure(state="normal")
        start = card.point
        with patch.object(run, "invoke") as invoke, \
                patch.object(run, "winfo_rootx", return_value=500), \
                patch.object(run, "winfo_rooty", return_value=300), \
                patch.object(run, "winfo_width", return_value=110), patch.object(run, "winfo_height", return_value=34):
            for (x, y), clicks in (((540, 320), 0), ((612, 320), 1), ((540, 338), 1), ((540, 360), 0)):
                with self.subTest(release=(x, y)):
                    invoke.reset_mock()
                    press = SimpleNamespace(widget=run, x_root=540, y_root=320)
                    card.down(press)
                    self.assertIsNone(card.press)              # never a drag
                    card.motion(SimpleNamespace(widget=run, x_root=x, y_root=y))
                    card.up(SimpleNamespace(widget=run, x_root=x, y_root=y))
                    # Inside, Tk's own button binding clicks; just outside, the card does; far away, nobody.
                    self.assertEqual(invoke.call_count, clicks)
                    self.assertIsNone(card.tap)
        self.assertEqual(card.point, start)
        self.assertEqual(self.ws.pins, {})
        self.assertTrue(near((0, 0, 10, 10), (17, -8)))
        self.assertFalse(near((0, 0, 10, 10), (18, 0)))

    def test_card_background_still_drags(self):
        self.ws.navigate("fill")
        card = self.ws.main
        x, y = card.point
        press = SimpleNamespace(widget=card.body, x_root=x, y_root=y)
        card.down(press)
        card.motion(SimpleNamespace(widget=card.body, x_root=x - 80, y_root=y))
        card.up(SimpleNamespace(widget=card.body, x_root=x - 80, y_root=y))
        self.assertIn(canvas_layout.PLACE, self.ws.pins)
        self.assertEqual(self.ws.strips["operations"].point[0], x - 80)  # the tools went along


class SettleTests(Fixture):
    def test_a_settling_card_swallows_a_press_and_its_release(self):
        self.ws.navigate("fill")
        card = self.ws.main
        run = self.button(card, "Run edit")
        card.settle(SETTLE)
        self.assertEqual(run.bindtags()[0], canvas_card.SETTLING)
        press = SimpleNamespace(widget=run)
        self.assertEqual(canvas_card._swallow_press(press), "break")
        self.assertEqual(canvas_card._swallow_rest(press), "break")
        card.settle_until = 0
        self.assertEqual(canvas_card._swallow_release(press), "break")   # the release of the swallowed press
        self.assertIsNone(canvas_card._swallow_press(press))
        self.assertIsNone(canvas_card._swallow_release(press))
        self.assertIsNone(canvas_card._swallow_press(SimpleNamespace(widget="no such widget")))

    def test_a_card_that_appears_under_the_pointer_settles(self):
        with patch.object(self.ws, "under_pointer", return_value=False):
            self.ws.navigate("generate")
        self.assertFalse(self.ws.main.settling())
        with patch.object(self.ws, "under_pointer", return_value=True):
            self.ws.navigate("fill")
        card = self.ws.main
        self.assertTrue(card.settling())
        self.assertLessEqual(card.settle_until - time.monotonic(), SETTLE)

    def test_run_edit_leaves_the_edit_card_greyed_under_the_progress_card(self):
        ws = self.ws
        ws.navigate("fill")
        old = ws.main
        run = self.button(old, "Run edit")
        with patch.object(ws, "under_pointer", return_value=True), \
                patch.object(old.window, "focus_get", return_value=old.field), \
                patch.object(old.window, "focus_set") as focus:
            self.run_job()
        focus.assert_called_once_with()                    # typing no longer reaches its prompt
        self.assertEqual(ws.main.name, "progress")
        self.assertTrue(ws.main.settling())
        self.assertIn(old, [card for _, card in ws._lingering])
        self.assertTrue(old.closed and old.window.winfo_exists() and old.settling())
        self.assertEqual(str(run["state"]), "disabled")
        self.assertEqual(run.bindtags()[0], canvas_card.SETTLING)
        ws._lingering = [(time.monotonic() - 1, card) for _, card in ws._lingering]
        ws.sync()
        self.assertFalse(old.window.winfo_exists())
        self.assertEqual(ws._lingering, [])
        self.service.cancel.assert_not_called()

    def test_a_swap_away_from_the_pointer_drops_the_card_at_once(self):
        ws = self.ws
        ws.navigate("fill")
        old = ws.main
        with patch.object(ws, "under_pointer", return_value=False):
            self.run_job()
        self.assertFalse(old.window.winfo_exists())
        self.assertEqual(ws._lingering, [])
        self.assertFalse(ws.main.settling())

    def test_remove_bar_stays_still_and_deaf_while_its_job_starts(self):
        ws, service = self.ws, self.service
        remove = ws.strips["remove"]
        point = remove.point

        def start(*_args):
            service.busy.return_value = True
            service.state.snapshot.return_value.update(state="running", fraction=0.0, elapsed=0, text="", model="",
                                                        message="", kind="fill", title="Object Removal", previewSeq=0)

        service.start.side_effect = start
        with patch.object(ws, "under_pointer", return_value=True):
            remove._down(event(541, 30))
            remove._up(event(541, 30))
        service.start.assert_called_once()
        self.assertEqual(ws.main.name, "progress")
        self.assertEqual(remove.point, point)            # not hidden yet
        self.assertTrue(remove.settling())
        self.assertFalse(remove.state.can_remove)        # drawn as busy
        remove._down(event(541, 30))                      # the second click of a double-click
        self.assertIsNone(remove.press)
        remove._up(event(541, 30))
        service.start.assert_called_once()
        ws._linger = {name: time.monotonic() - 1 for name in ws._linger}
        ws.sync()
        self.assertIsNone(remove.point)
        self.assertFalse(remove.settling())

    def test_a_remove_that_starts_nothing_leaves_the_bar_live(self):
        ws, service = self.ws, self.service
        remove = ws.strips["remove"]
        with patch.object(ws, "under_pointer", return_value=True):
            remove._down(event(541, 30))
            remove._up(event(541, 30))
        self.assertEqual(service.start.call_count, 1)    # the stand-in service starts no job
        self.assertFalse(remove.settling())
        ws._linger_asked -= 2
        ws.sync()
        self.assertEqual(ws._linger, {})
        remove._down(event(541, 30))
        remove._up(event(541, 30))
        self.assertEqual(service.start.call_count, 2)

    def test_a_job_started_without_a_click_hides_the_remove_bar_at_once(self):
        with patch.object(self.ws, "under_pointer", return_value=True):
            self.run_job()
        self.assertIsNone(self.ws.strips["remove"].point)

    def test_a_lost_release_does_not_eat_the_next_click(self):
        self.ws.navigate("fill")
        card = self.ws.main
        run = self.button(card, "Run edit")
        card.settle(SETTLE)
        press = SimpleNamespace(widget=run)
        self.assertEqual(canvas_card._swallow_press(press), "break")
        card.settle_until = 0                             # its release never came; later a normal press
        self.assertIsNone(canvas_card._swallow_press(press))
        self.assertIsNone(canvas_card._swallow_rest(press))
        self.assertIsNone(canvas_card._swallow_release(press))


class EscapeTests(Fixture):
    def test_escape_in_a_field_leaves_it_and_hides_nothing(self):
        ws = self.ws
        ws.navigate("fill")
        card = ws.main
        with patch.object(card.window, "focus_set") as focus:
            self.assertEqual(card.escape(SimpleNamespace(widget=card.field)), "break")
        focus.assert_called_once_with()
        self.assertFalse(self.bar.gui_hidden)
        self.assertIs(ws.main, card)
        self.service.cancel.assert_not_called()

    def test_escape_on_an_idle_card_or_bar_does_nothing(self):
        ws = self.ws
        ws.navigate("fill")
        self.assertEqual(ws.main.escape(SimpleNamespace(widget=ws.main.body)), "break")
        self.assertEqual(ws.escape(), "break")
        self.assertFalse(self.bar.gui_hidden)
        self.assertTrue(all(s.point is not None for n, s in ws.strips.items() if n != "remove"))
        self.service.cancel.assert_not_called()

    def test_escape_stops_a_running_job_like_cancel(self):
        ws, state = self.ws, self.service.state
        self.run_job()
        card = ws.main
        self.assertEqual(card.name, "progress")
        for committing, stopping, cancels in ((True, False, 0), (False, True, 0), (False, False, 1)):
            with self.subTest(committing=committing, stopping=stopping):
                self.service.cancel.reset_mock()
                state.snapshot.return_value["committing"] = committing
                state.cancel_requested = stopping
                card.escape(SimpleNamespace(widget=card.body))
                self.assertEqual(self.service.cancel.call_count, cancels)
        self.service.cancel.reset_mock()
        state.snapshot.return_value["committing"] = False
        state.cancel_requested = False
        ws.strips["operations"].cv.event_generate("<Escape>")   # a toolbar with the keyboard
        self.assertFalse(self.bar.gui_hidden)

    def test_escape_on_a_panel_closes_it_after_leaving_its_field(self):
        ws = self.ws
        ws.panel("pixels")
        card = ws.side
        field = next(self.widgets(card.body, tk.Entry))
        card.escape(SimpleNamespace(widget=field))
        self.assertIs(ws.side, card)
        card.escape(SimpleNamespace(widget=card.window))
        self.assertIsNone(ws.side)
        self.assertFalse(self.bar.gui_hidden)

    def test_close_button_and_logo_still_hide(self):
        ws = self.ws
        ws.invoke("fold", None, None)
        self.assertTrue(self.bar.gui_hidden)
        self.bar.toggle_gui()
        ws.invoke("visibility", None, None)
        self.assertTrue(self.bar.gui_hidden)


class CancelledNoticeTests(Fixture):
    def end(self, state="cancelled"):
        self.service.busy.return_value = False
        self.service.state.snapshot.return_value["state"] = state
        self.ws.sync()

    def test_cancel_says_nothing_was_changed(self):
        self.run_job()
        self.end()
        self.assertEqual(self.toast(), canvas_bar.CANCELLED)

    def test_cancel_of_more_results_keeps_the_earlier_ones(self):
        self.service.layers = [SimpleNamespace(label="Edit")]
        self.run_job()
        self.end()
        self.assertEqual(self.toast(), "Cancelled. Your earlier results are still here.")

    def test_cancel_after_the_canvas_grew_does_not_claim_nothing_changed(self):
        # The service takes a stopped Expand back; what it could not take back is its own sentence (0.52.0).
        left = ("The canvas of Lake.pcraft has already changed. "
                "To go back, use Undo in PhotoCraft until the old canvas returns.")
        self.run_job("expand")
        self.pc["document"] = {**self.pc["document"], "width": 2256}
        self.service.state.snapshot.return_value.update(message=f"Cancelled. {left}", left=left)
        self.end()
        self.assertEqual(self.ws.told_here()["text"], f"Cancelled. {left}")  # on the tool's line, until it is closed
        self.assertIsNone(self.toast())

    def test_finished_failed_and_unseen_jobs_say_no_such_thing(self):
        self.run_job()
        self.end("done")
        self.assertIsNone(self.toast())
        self.end("cancelled")                         # no running job was seen before this
        self.assertIsNone(self.toast())
        self.ws.growing = True
        self.run_job("select")
        self.end()
        self.assertIsNone(self.toast())


class RightClickTests(Fixture):
    def menu(self, name, widget):
        with patch.object(cw, "popup") as popup:
            self.ws.context_menu(name, widget, SimpleNamespace(x_root=widget.winfo_rootx() + 5,
                                                               y_root=widget.winfo_rooty() + 6))
        popup.assert_called_once()
        menu = popup.call_args.args[1]
        self.assertEqual(popup.call_args.kwargs["offset"], (5, 6))
        items = {menu.entrycget(i, "label"): menu.entrycget(i, "state") for i in range(menu.index("end") + 1)
                 if menu.type(i) != "separator"}
        return menu, items

    @staticmethod
    def choose(menu, label):
        menu.invoke(next(i for i in range(menu.index("end") + 1)
                         if menu.type(i) != "separator" and menu.entrycget(i, "label") == label))

    def test_menu_resets_one_position_or_all_and_nothing_else(self):
        ws = self.ws
        ws.pins.update({canvas_layout.PLACE: [0.5, 0.5], "panel:engine": [0.2, 0.1]})
        strip = ws.strips["engine"]
        menu, items = self.menu("engine", strip.cv)
        # The selection outline's switch came from the Undo bar (round 3 #20).
        self.assertEqual(items, {canvas_save.MENU: "normal", canvas_bar.EDGES_MENU: "normal", "Reset position": "normal",
                                 "Reset all positions": "normal"})
        menu, items = self.menu("remove", ws.strips["remove"].cv)
        self.assertEqual(items["Reset position"], "normal")
        self.choose(menu, "Reset position")  # one place, whichever part of the block was asked
        self.assertEqual(set(ws.pins), {"panel:engine"})
        menu, _ = self.menu("operations", ws.strips["operations"].cv)
        self.choose(menu, "Reset all positions")
        self.assertEqual(ws.pins, {})
        _, items = self.menu("operations", ws.strips["operations"].cv)
        self.assertEqual({k: v for k, v in items.items() if k not in (canvas_bar.EDGES_MENU, canvas_save.MENU)},
                         {"Reset position": "disabled", "Reset all positions": "disabled"})

    def test_right_click_on_a_card_opens_the_menu_instead_of_resetting(self):
        ws = self.ws
        ws.navigate("fill")
        card = ws.main
        ws.pins[canvas_layout.PLACE] = [0.1, 0.1]
        with patch.object(ws, "context_menu") as menu, patch.object(ws, "reset") as reset:
            card.context_menu(SimpleNamespace(widget=self.button(card, "Run edit"), state=1, x_root=1, y_root=2))
            card.context_menu(SimpleNamespace(widget=card.field, state=0, x_root=1, y_root=2))
        menu.assert_called_once()
        self.assertEqual(menu.call_args.args[0], "fill")
        reset.assert_not_called()
        self.assertIn(canvas_layout.PLACE, ws.pins)

    def test_bar_tooltip_no_longer_mentions_shift(self):
        tip = self.ws.strips["engine"]._tip(event(3, 20))
        self.assertIn("Right-click", tip)
        self.assertNotIn("Shift", tip)


class QuickCommandTests(Fixture):
    def setUp(self):
        super().setUp()
        self.gates, self.ran = {}, []

        def fake(service, action, key, *, name=None, wait=0.0, tab=None, gone_on=None):
            self.ran.append((action, key, name, wait))
            gate = self.gates.setdefault(len(self.ran), threading.Event())
            if not gate.wait(5):
                raise RuntimeError("test gate never opened")

        p = patch.object(canvas_actions, "run_editor", side_effect=fake)
        self.addCleanup(p.stop)
        p.start()

    def open(self, n):
        self.gates.setdefault(n, threading.Event()).set()

    def test_quick_undo_clicks_run_one_after_another(self):
        # Undo is PhotoCraft's own now (round 3 #20); the queue still serves Roodini's quick commands.
        ws, tools = self.ws, self.ws.strips["operations"]
        key = self.pc["documentKey"]
        for _ in range(3):
            ws.invoke("undo", None, None)
        self.calls(lambda: len(self.ran) == 1)
        self.assertEqual(len(ws._queue), 2)
        self.assertTrue(ws.pending)
        self.assertTrue(tools.state.editable)                 # the arrows stay live while their clicks wait
        self.assertFalse(ws.strips["remove"].state.can_remove)
        for n in (1, 2, 3):
            self.open(n)
            self.calls(lambda n=n: len(self.ran) == n + 1 or (n == 3 and not ws._running))
        self.assertEqual(self.ran, [("undo", key, "Lake.pcraft", 10.0)] * 3)
        self.assertFalse(ws.pending)
        self.assertIsNone(self.toast())

    def test_a_refused_command_drops_the_clicks_behind_it(self):
        ws = self.ws
        canvas_actions.run_editor.side_effect = [ValueError(canvas_actions.MOVED)]
        ws.invoke("undo", None, None)
        ws._editor("redo", self.pc["documentKey"])
        self.calls(lambda: not ws._running)
        self.assertEqual(self.toast(), canvas_actions.MOVED)
        self.assertEqual(len(ws._queue), 0)
        self.assertFalse(ws.pending)
        self.assertEqual(canvas_actions.run_editor.call_count, 1)

    def test_quick_grow_clicks_each_grow_once_on_the_selection_in_front(self):
        ws, service = self.ws, self.service
        doc = {"name": "Lake.pcraft", "width": 2000, "height": 1500, "revision": 12, "hasSelection": True,
               "selectionBounds": [114, 374, 312, 192], "activeLayer": 3}
        service.client.call.return_value = {"session": {"active": 0}, "document": doc}
        service.start.side_effect = lambda *_: setattr(service.busy, "return_value", True)  # its job runs
        ws._amount(4)
        ws.invoke("grow", None, None)
        service.start.assert_called_once_with("select", {"action": "grow", "key": key_for(0, doc), "pixels": 4})
        self.assertTrue(ws.growing)
        service.busy.return_value = True                        # the first Grow is still running
        self.pc["selectionKey"] = "grown"                       # and the watcher has seen part of it
        ws.invoke("grow", None, None)
        ws.invoke("undo", None, None)
        self.assertEqual(service.start.call_count, 1)
        self.assertEqual([item[0] for item in ws._queue], ["grow", "undo"])
        self.assertIsNone(self.toast())
        doc.update(revision=13, selectionBounds=[110, 370, 320, 200])
        service.busy.return_value = False
        service.state.snapshot.return_value["state"] = "done"
        ws.sync()
        self.assertEqual(service.start.call_count, 2)
        self.assertEqual(service.start.call_args.args[1]["key"], key_for(0, doc))
        self.assertEqual([item[0] for item in ws._queue], ["undo"])
        service.busy.return_value = False
        ws.sync()
        self.calls(lambda: len(self.ran) == 1)
        self.open(1)
        self.calls(lambda: not ws._running)
        self.assertFalse(ws.pending)

    def test_a_grow_long_after_any_quick_command_is_still_checked(self):
        self.pc["selectionKey"] = "changed"
        self.ws.invoke("grow", None, None)
        self.service.start.assert_not_called()
        self.assertIn("Selection changed", self.toast())

    def test_hiding_drops_waiting_clicks(self):
        ws = self.ws
        for _ in range(3):
            ws.invoke("undo", None, None)
        self.calls(lambda: len(self.ran) == 1)
        self.bar.toggle_gui()
        self.assertEqual(len(ws._queue), 0)
        self.open(1)
        self.calls(lambda: not ws._running)
        self.assertEqual(len(self.ran), 1)
        self.assertFalse(ws.pending)


class SamePictureTests(unittest.TestCase):
    def setUp(self):
        self.doc = {"name": "Lake.pcraft", "width": 1600, "height": 900, "revision": 9,
                    "hasSelection": True, "selectionBounds": [100, 210, 75, 51], "activeLayer": 3}
        self.key = key_for(0, self.doc)
        self.client = Mock()
        self.client.call.return_value = {"session": {"active": 0}, "document": self.doc}
        self.lock = threading.Lock()
        self.service = SimpleNamespace(client=self.client, _operation_lock=self.lock, busy=Mock(return_value=False),
                                       layers=[])

    def test_a_queued_click_accepts_its_own_document_moved_on(self):
        self.doc["revision"] += 2
        with self.assertRaisesRegex(ValueError, STALE):
            canvas_actions.run_editor(self.service, "undo", self.key)
        canvas_actions.run_editor(self.service, "undo", self.key, name="Lake.pcraft")
        self.client.run.assert_called_once_with("history.undo")
        self.doc["name"] = "Portrait.pcraft"
        with self.assertRaisesRegex(ValueError, canvas_actions.MOVED):
            canvas_actions.run_editor(self.service, "redo", self.key, name="Lake.pcraft")
        with self.assertRaises(ValueError):
            canvas_actions.run_editor(self.service, "redo", self.key, name="")
        self.client.run.assert_called_once()

    def test_a_queued_click_waits_for_a_short_canvas_operation(self):
        self.lock.acquire()
        threading.Timer(0.2, self.lock.release).start()
        canvas_actions.run_editor(self.service, "redo", self.key, name="Lake.pcraft", wait=2.0)
        self.client.run.assert_called_once_with("history.redo")
        self.assertFalse(self.lock.locked())
        with self.lock, self.assertRaisesRegex(RuntimeError, "using the canvas"):
            canvas_actions.run_editor(self.service, "redo", self.key, name="Lake.pcraft", wait=0.05)

    def test_front_names_the_selection_in_front_only(self):
        self.assertEqual(canvas_actions.front(self.service, "Lake.pcraft"), self.key)
        self.assertEqual(canvas_actions.front(self.service, "Portrait.pcraft"), "")
        self.assertEqual(canvas_actions.front(self.service, ""), "")
        self.doc["hasSelection"] = False
        self.assertEqual(canvas_actions.front(self.service, "Lake.pcraft"), "")


if __name__ == "__main__":
    unittest.main()
