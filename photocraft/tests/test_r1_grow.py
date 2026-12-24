# SPDX-License-Identifier: Apache-2.0
"""Round 1 · Grow: the Custom amount, the toolbar and its menu agree, and number fields replace a shown value.

Withdrawn Tk windows with a fake editor. No engine, no network and no input to desktop windows.
"""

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

if __package__:
    from . import test_canvas_bar as canvas
else:
    import test_canvas_bar as canvas

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from roodini_photocraft import canvas_engine, canvas_tools, ui  # noqa: E402
from roodini_photocraft import canvas_widgets as cw  # noqa: E402

from roodini.config import Settings  # noqa: E402

HINT = "Choose 1–500 px, then click Grow."
WRONG = "Use a whole number from 1 to 500."
CLOCK = itertools.count(10_000, 10_000)  # Clicks far apart in time, so Tk never sees a double click.


def widgets(parent, kind):
    for child in parent.winfo_children():
        if isinstance(child, kind):
            yield child
        yield from widgets(child, kind)


def click(field, *, focused):
    """A left click at the start of the field. Tk's own Entry bindings run as for a real click."""
    field.winfo_id()  # Synthetic events reach only a window that Tk has created.
    when = next(CLOCK)
    with patch.object(field, "focus_get", return_value=field if focused else None):
        field.event_generate("<ButtonPress-1>", x=2, y=4, time=when)
    field.event_generate("<ButtonRelease-1>", x=2, y=4, time=when + 50)


def type_in(field, text):
    """Typed characters, through the same procedure as Tk's own key binding."""
    for char in text:
        field.tk.call("tk::EntryInsert", field._w, char)


def selected(field):
    return (field.index("sel.first"), field.index("sel.last")) if field.selection_present() else None


def is_number(field):
    """The shared number behaviour wraps Tk's own Entry bindings, and only those."""
    tags = field.bindtags()
    if "Entry" not in tags:  # Generate's prompt is a box of lines since round 3
        return False
    at = tags.index("Entry")
    return tags[at - 1:at + 2] == (cw.NUMBER_TAGS[0], "Entry", cw.NUMBER_TAGS[1])


class CustomGrowTests(unittest.TestCase):
    def setUp(self):
        self.fixture = canvas.CanvasTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.bar, self.ws = self.fixture.bar, self.fixture.canvas
        # A card that opens under the pointer takes no press at first, and this computer's pointer may rest anywhere.
        elsewhere = patch.object(self.ws, "under_pointer", return_value=False)
        elsewhere.start()
        self.addCleanup(elsewhere.stop)
        self.service = self.bar.service
        self.errors = []
        self.bar.root.report_callback_exception = lambda kind, value, tb: self.errors.append(value)

    def tearDown(self):
        self.assertEqual(self.errors, [])
        del self.bar, self.ws, self.service, self.fixture

    def menu(self):
        """Open the toolbar's Grow amount menu. It never replaces an open card."""
        before = self.ws.side
        strip = self.ws.strips["remove"]
        x, y, w, h, *_ = next(r for r in strip.hits if r[4] == "pixels")
        point = canvas.event(x + w // 2, y + h // 2)
        strip._down(point)
        with patch.object(tk.Menu, "tk_popup", autospec=True) as show:
            strip._up(point)
        show.assert_called_once()
        self.assertIs(self.ws.side, before)
        return show.call_args.args[0]

    def pick(self, label):
        menu = self.menu()
        menu.invoke(label)
        self.bar.root.update_idletasks()
        self.assertFalse(menu.winfo_exists())

    def custom(self):
        self.pick("Custom…")
        self.assertEqual(self.ws.side_key, "pixels")
        card = self.ws.side
        field = next(widgets(card.body, tk.Entry))
        presets = {int(b["text"]): b for b in widgets(card.body, tk.Button) if b["text"].isdigit()}
        info = next(label for label in widgets(card.body, tk.Label)
                    if label["text"].startswith(("Choose", "Not set", "Use a")))
        return card, field, presets, info

    def button(self, card, text):
        return next(b for b in widgets(card.body, tk.Button) if b["text"] == text)

    @staticmethod
    def lit(presets):
        return [n for n, b in presets.items() if b["bg"] == cw.ACTIVE]

    def agree(self, amount):
        """The toolbar label and the menu's check mark show the amount Grow uses."""
        self.assertEqual(self.ws.pixels, amount)
        self.assertEqual(self.ws.strips["remove"].state.grow, amount)
        menu = self.menu()
        self.assertEqual(menu.selected.get(), amount)
        self.bar.root.update_idletasks()

    def test_clean_field_follows_the_menu_in_both_layouts(self):
        for compact in (False, True):
            with self.subTest(compact=compact):
                self.bar.prefs["canvasCompact"] = compact
                self.ws._amount(4)
                card, field, presets, info = self.custom()
                self.assertEqual((field.get(), self.lit(presets), info["text"]), ("4", [4], HINT))
                self.pick("8 px")
                self.assertIs(self.ws.side, card)
                self.agree(8)
                self.assertEqual((field.get(), self.lit(presets), info["text"]), ("8", [8], HINT))
                self.assertTrue(is_number(field))
                # Choosing Custom again raises the same card, which now shows the current amount.
                self.pick("Custom…")
                self.assertIs(self.ws.side, card)
                self.assertEqual(field.get(), "8")
                self.button(card, "Set amount").invoke()
                self.assertIsNone(self.ws.side)
                self.agree(8)
        self.service.start.assert_not_called()

    def test_typed_draft_stays_marked_and_set_amount_applies_it(self):
        for compact in (False, True):
            with self.subTest(compact=compact):
                self.bar.prefs["canvasCompact"] = compact
                self.ws._amount(4)
                card, field, presets, info = self.custom()
                click(field, focused=False)
                type_in(field, "10")
                self.assertEqual((field.get(), info["text"]), ("10", "Not set yet. Grow uses 4 px."))
                self.pick("8 px")
                self.agree(8)
                for _ in range(3):  # The regular refresh leaves the draft alone.
                    self.ws.sync()
                self.assertEqual((field.get(), self.lit(presets)), ("10", []))
                self.assertEqual((info["text"], info["fg"]), ("Not set yet. Grow uses 8 px.", cw.MINT))
                self.pick("Custom…")
                self.assertIs(self.ws.side, card)
                self.assertEqual(field.get(), "10")
                self.button(card, "Set amount").invoke()
                self.assertIsNone(self.ws.side)
                self.agree(10)
                self.assertEqual(self.bar.prefs["canvasGrow"], 10)
        self.service.start.assert_not_called()

    def test_typing_replaces_the_amount_and_set_amount_checks_it(self):
        self.ws._amount(4)
        card, field, _presets, info = self.custom()
        self.assertTrue(field.bind("<Return>"))  # Return still sets the amount, like the button.
        click(field, focused=False)
        type_in(field, "620")
        self.assertEqual(field.get(), "620")  # Typing replaced the 4.
        self.button(card, "Set amount").invoke()
        self.assertIs(self.ws.side, card)
        self.assertEqual((info["text"], info["fg"]), (WRONG, "#ffbd73"))
        click(field, focused=False)
        type_in(field, "62")
        self.button(card, "Set amount").invoke()
        self.assertIsNone(self.ws.side)
        self.agree(62)
        self.service.start.assert_not_called()

    def test_whole_selection_stays_whole_while_the_menu_changes_the_field(self):
        self.ws._amount(4)
        card, field, presets, info = self.custom()
        click(field, focused=False)
        self.assertEqual(selected(field), (0, 1))
        self.pick("8 px")
        self.pick("12 px")
        self.assertEqual((field.get(), selected(field)), ("12", (0, 2)))
        type_in(field, "6")
        self.assertEqual((field.get(), self.lit(presets), info["text"]), ("6", [6], "Not set yet. Grow uses 12 px."))
        self.button(card, "Set amount").invoke()
        self.agree(6)
        self.service.start.assert_not_called()

    def test_card_presets_make_a_draft_until_the_toolbar_matches(self):
        self.ws._amount(4)
        card, field, presets, info = self.custom()
        presets[12].invoke()
        self.assertEqual((field.get(), self.lit(presets)), ("12", [12]))
        self.assertEqual(info["text"], "Not set yet. Grow uses 4 px.")
        self.agree(4)
        self.pick("12 px")
        self.assertEqual((field.get(), self.lit(presets), info["text"]), ("12", [12], HINT))
        # The field matches the toolbar again, so it follows the next choice.
        self.pick("2 px")
        self.assertEqual((field.get(), self.lit(presets), info["text"]), ("2", [2], HINT))
        # A draft typed back to an older amount is still the artist's value.
        field.delete(0, "end")
        field.insert(0, "4")
        self.pick("6 px")
        self.assertEqual((field.get(), info["text"]), ("4", "Not set yet. Grow uses 6 px."))
        self.button(card, "Cancel").invoke()
        self.assertIsNone(self.ws.side)
        self.agree(6)
        self.service.start.assert_not_called()

    def test_the_same_number_with_spaces_is_not_a_draft(self):
        self.ws._amount(4)
        _card, field, presets, info = self.custom()
        field.delete(0, "end")
        field.insert(0, " 4 ")
        self.assertEqual((self.lit(presets), info["text"]), ([4], HINT))
        self.pick("8 px")
        self.assertEqual((field.get(), self.lit(presets), info["text"]), ("8", [8], HINT))
        self.service.start.assert_not_called()

    def test_set_amount_takes_only_a_whole_number_as_shown(self):
        self.ws._amount(4)
        card, field, _presets, info = self.custom()
        for text in ("", "abc", "0", "501", "+5", "1_0", "５", "2.5", "-3"):
            with self.subTest(text=text):
                field.delete(0, "end")
                field.insert(0, text)
                self.button(card, "Set amount").invoke()
                self.assertIs(self.ws.side, card)
                self.assertEqual((info["text"], info["fg"]), (WRONG, "#ffbd73"))
                self.agree(4)
        # The warning stays through refreshes, then gives way to the draft line when the field changes.
        self.ws.sync()
        self.assertEqual(info["text"], WRONG)
        field.delete(0, "end")
        field.insert(0, " 12 ")
        self.assertEqual(info["text"], "Not set yet. Grow uses 4 px.")
        self.button(card, "Set amount").invoke()
        self.assertIsNone(self.ws.side)
        self.agree(12)
        self.assertEqual([canvas_tools._whole(t) for t in ("007", " 9", "9 ", "x9")], [7, 9, 9, None])

    def test_only_the_grow_action_changes_the_selection(self):
        self.ws._amount(4)
        card, field, _presets, _info = self.custom()
        field.delete(0, "end")
        field.insert(0, "40")
        self.pick("8 px")
        self.service.start.assert_not_called()
        self.ws.invoke("grow", None, None)
        self.service.start.assert_called_once_with("select", {"action": "grow", "key": "doc", "pixels": 8})
        self.assertIs(self.ws.side, card)
        self.assertEqual(field.get(), "40")

    def test_card_size_holds_while_the_line_below_the_presets_changes(self):
        self.ws._amount(4)
        card, field, _presets, info = self.custom()
        sizes = {}
        for text in ("4", "10", "abc"):
            field.delete(0, "end")
            field.insert(0, text)
            if text == "abc":
                self.button(card, "Set amount").invoke()
            sizes[info["text"]] = card.measure()
        self.assertEqual(set(sizes), {HINT, "Not set yet. Grow uses 4 px.", WRONG})
        self.assertEqual(len(set(sizes.values())), 1, sizes)

    def test_expand_margin_replaces_a_shown_zero_and_steps_still_work(self):
        self.ws.navigate("expand")
        panel = self.ws.main.refresh.__self__
        fields = self.ws.main.numeric_fields
        self.assertTrue(all(map(is_number, fields)))
        left = fields[0]
        click(left, focused=False)
        self.assertEqual(selected(left), (0, 1))
        type_in(left, "200")
        self.assertEqual(panel.margins(), (200, 0, 0, 0))
        # A click into the focused field still places the cursor.
        click(left, focused=True)
        self.assertIsNone(selected(left))
        # Arrow keys keep their own bindings, and the steppers still add and remove 8 px.
        for field in fields:
            self.assertTrue(field.bind("<Up>") and field.bind("<Down>") and field.bind("<Return>"))
        plus = next(b for b in widgets(left.master, tk.Button) if b["text"] == "+")
        minus = next(b for b in widgets(left.master, tk.Button) if b["text"] == "−")
        plus.invoke()
        plus.invoke()
        minus.invoke()
        self.assertEqual(panel.margins(), (208, 0, 0, 0))
        # A fully selected value stays selected through a step to a longer number.
        right = fields[2]
        click(right, focused=False)
        for _ in range(2):
            panel.step(2, 8)
        self.assertEqual((right.get(), selected(right)), ("16", (0, 2)))
        type_in(right, "64")
        self.assertEqual(panel.margins(), (208, 0, 64, 0))
        self.service.start.assert_not_called()

    def test_every_canvas_number_field_uses_the_shared_behaviour(self):
        self.ws.target = "image"
        self.ws.navigate("generate")
        mp = self.ws.main.numeric_fields[0]
        self.assertTrue(is_number(mp))
        click(mp, focused=False)
        type_in(mp, "2")
        self.assertEqual(self.bar.megapixels.get(), "2")
        self.assertFalse(is_number(self.ws.main.field))
        self.ws.panel("advanced")
        seed = next(e for e in widgets(self.ws.side.body, tk.Entry) if e.get() == "Random")
        self.assertTrue(is_number(seed))
        click(seed, focused=False)
        type_in(seed, "77")
        self.assertEqual(seed.get(), "77")
        self.ws.navigate("expand")
        self.assertTrue(all(map(is_number, self.ws.main.numeric_fields)))
        self.assertFalse(is_number(self.ws.main.field))
        self.service.start.assert_not_called()


class NumberFieldTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.root.withdraw()
        self.addCleanup(self.dispose)
        self.errors = []
        self.root.report_callback_exception = lambda kind, value, tb: self.errors.append(value)
        self.var = tk.StringVar(self.root, "0")
        self.field = cw.number(cw.frame(self.root), self.var, width=4)
        self.field.winfo_id()  # Synthetic events reach only a window that Tk has created.

    def dispose(self):
        self.root.update_idletasks()
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)
        ui._cache.clear()
        ui.FONTS = None
        self.root.destroy()
        self.assertEqual(self.errors, [])

    def test_click_into_a_field_without_focus_selects_so_typing_replaces(self):
        click(self.field, focused=False)
        self.assertEqual((selected(self.field), self.field.index("insert")), ((0, 1), 1))
        type_in(self.field, "200")
        self.assertEqual(self.var.get(), "200")

    def test_click_into_the_focused_field_places_the_cursor(self):
        self.var.set("128")
        click(self.field, focused=True)
        self.assertIsNone(selected(self.field))
        type_in(self.field, "5")
        self.assertEqual(sorted(self.var.get()), sorted("1285"))  # Inserted at the cursor, nothing replaced.

    def test_focus_that_arrives_with_the_click_counts_as_a_click_in(self):
        # Windows gives a window's last field focus just before the click that brings the window forward.
        self.var.set("620")
        with patch.object(self.field, "focus_get", return_value=self.field):
            self.field.event_generate("<FocusIn>")
            click(self.field, focused=True)
        self.assertEqual(selected(self.field), (0, 3))
        type_in(self.field, "12")
        self.assertEqual(self.var.get(), "12")
        self.root.update_idletasks()
        click(self.field, focused=True)
        self.assertIsNone(selected(self.field))

    def test_focus_from_the_program_keeps_the_cursor(self):
        # A resize rebuilds a card and returns focus to the field the artist was editing.
        self.var.set("1280")
        self.field.icursor(2)
        self.field.event_generate("<FocusIn>")
        self.root.update_idletasks()
        self.assertEqual((selected(self.field), self.field.index("insert")), (None, 2))

    def test_tab_selects_the_value(self):
        self.var.set("1.87")
        self.field.icursor(0)
        self.field.event_generate("<<TraverseIn>>")
        self.assertEqual((selected(self.field), self.field.index("insert")), ((0, 4), 4))
        self.assertTrue(is_number(self.field))

    def test_disabled_field_is_left_alone(self):
        self.field.configure(state="disabled")
        click(self.field, focused=False)
        self.assertIsNone(selected(self.field))

    def test_tooltip_still_hides_on_a_click(self):
        # A tooltip listens with a bind tag of its own, before the field's: no binding of the field replaces it.
        ui.tip(self.field, "Target megapixels")
        self.assertEqual(self.field.bindtags()[0], ui.TIP_TAG)
        with patch.object(ui.Tips, "hide") as hide:
            click(self.field, focused=False)
        hide.assert_called()
        self.assertEqual(selected(self.field), (0, 1))

    def test_own_click_bindings_run_first(self):
        own = []
        self.field.bind("<ButtonPress-1>", lambda _: own.append(selected(self.field)))
        click(self.field, focused=False)
        self.assertEqual((own, selected(self.field)), ([None], (0, 1)))

    def test_keys_and_the_wheel_pass_through(self):
        # Only the left button, focus and closing are handled. Arrow keys, Return, Tab and the wheel are not.
        self.assertEqual(set(self.root.bind_class(cw.NUMBER_TAGS[0])), {"<Button-1>", "<FocusIn>", "<Destroy>", "<<Paste>>"})
        self.assertEqual(set(self.root.bind_class(cw.NUMBER_TAGS[1])), {"<Button-1>"})
        wheel = []
        self.root.bind("<MouseWheel>", lambda _: wheel.append("scroll"))  # As a card's window scrolls.
        click(self.field, focused=False)
        self.field.event_generate("<MouseWheel>", delta=120)
        self.assertEqual(wheel, ["scroll"])

    def test_steps_keep_a_whole_selection_whole(self):
        self.field.selection_range(0, "end")
        for value in ("8", "16", "128", "1024", "64"):
            self.var.set(value)
            self.assertEqual(selected(self.field), (0, len(value)), value)
        type_in(self.field, "9")
        self.assertEqual(self.var.get(), "9")
        # A partial selection and a plain cursor are left as they are.
        self.var.set("1280")
        self.field.selection_range(0, 1)
        self.var.set("12800")
        self.assertEqual(selected(self.field), (0, 1))
        self.field.selection_clear()
        self.var.set("5")
        self.assertIsNone(selected(self.field))

    def test_closing_the_field_releases_a_shared_value(self):
        traces = len(self.var.trace_info())
        self.field.destroy()
        self.assertEqual(len(self.var.trace_info()), traces - 1)
        self.var.set("3")
        second = cw.number(cw.frame(self.root), self.var, width=4)
        self.assertEqual(second.get(), "3")
        second.selection_range(0, "end")
        self.var.set("300")
        self.assertEqual(selected(second), (0, 3))
        # Closing the window around a field releases the value too.
        second.master.destroy()
        self.assertEqual(len(self.var.trace_info()), traces - 1)


class SettingsNumberTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.root.withdraw()
        self.addCleanup(self.dispose)
        self.errors = []
        self.root.report_callback_exception = lambda kind, value, tb: self.errors.append(value)
        bar = Mock()
        bar.fonts = ui.fonts(self.root)
        bar.refresher.get.return_value = {"comfy_ok": True, "rows": []}
        bar.service.busy.return_value = False
        bar.service.app_for.return_value = bar.service.app
        bar.service.app.settings = Settings(remote_fibo=False, comfy_dir="old", steps=21, idle_timeout_minutes=0)
        ws = SimpleNamespace(mode="fill", width=1280, height=720, panel=Mock())
        self.card = SimpleNamespace(bar=bar, body=tk.Frame(self.root, bg=cw.BG), ws=ws, close=Mock())
        self.card.body.pack()

    def dispose(self):
        self.root.update_idletasks()
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)
        ui._cache.clear()
        ui.FONTS = None
        self.root.destroy()
        self.assertEqual(self.errors, [])

    def test_generation_and_idle_fields_replace_a_shown_value(self):
        canvas_engine.generation(self.card)
        numbers = list(widgets(self.card.body, tk.Entry))
        self.assertEqual(len(numbers), 4)
        self.assertTrue(all(map(is_number, numbers)))
        steps = next(e for e in numbers if e.get() == "21")
        click(steps, focused=False)
        type_in(steps, "30")
        self.assertEqual(steps.get(), "30")
        for child in self.card.body.winfo_children():
            child.destroy()
        canvas_engine.local_engine(self.card)
        idle = next(e for e in widgets(self.card.body, tk.Entry) if e.get() == "0")
        self.assertTrue(is_number(idle))
        self.assertEqual([is_number(e) for e in widgets(self.card.body, tk.Entry)].count(True), 1)
        click(idle, focused=False)
        type_in(idle, "15")
        self.assertEqual(idle.get(), "15")


if __name__ == "__main__":
    unittest.main()
