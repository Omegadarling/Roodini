# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Words where people look: grey examples in empty boxes, tool hints, dark switched-off buttons that say why,
and the cursor in the prompt after a toolbar click. Withdrawn Tk windows and the Canvas tests' in-memory editor."""

import sys
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock, patch

if __package__:
    from . import test_canvas_bar as canvas
else:
    import test_canvas_bar as canvas

tk = canvas.tk
event = canvas.event
from roodini_photocraft import canvas_layout, canvas_live, canvas_select, canvas_strip, tips, ui  # noqa: E402
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft.howto import hint  # noqa: E402

TOOLS = {"generate": 180, "select": 300, "fill": 390, "remove": 600}  # x of each tool on the wide toolbar (Expand is
# the fourth since round 4 #28, so Remove moved right)
MAC = sys.platform == "darwin"  # its buttons are Tk's themed ones (canvas_widgets._AquaButton)
OFF = cw.FIELD if MAC else cw.FACE  # the dark face of a main button that is switched off


def face(button):
    """The colour a button really shows now. A Mac's has it in its style: a tile for on, and one for off."""
    if not isinstance(button, cw._AquaButton):
        return button.tk.call(button._w, "cget", "-background")
    style = str(button.tk.call(button._w, "cget", "-style"))
    on, off = next(tiles for name, tiles in button._root()._roodini_styles.values() if name == style)[:2]
    return "#{:02x}{:02x}{:02x}".format(*(off if button.cget("state") == "disabled" else on).get(3, 3))


def pictures(button):
    """The name of a button's picture; of a Mac's the one for on, the word "disabled" and the one for off."""
    return [str(part) for part in button.tk.splitlist(button.tk.call(button._w, "cget", "-image"))]


def picture(button):
    """The name of the picture it shows now."""
    return pictures(button)[-1 if str(button["state"]) == "disabled" else 0]


class Fixture(unittest.TestCase):
    def setUp(self):
        self.fixture = canvas.CanvasTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.bar, self.ws, self.pc, self.service = (self.fixture.bar, self.fixture.canvas, self.fixture.pc,
                                                    self.fixture.service)

    def widgets(self, parent, kind):
        return list(self.fixture._widgets(parent, kind))

    def button(self, card, text):
        return next(b for b in self.widgets(card.body, tk.Button) if text in str(b["text"]))

    def toast(self):
        self.assertIsNotNone(self.ws.toast, "no notice")
        return next(self.fixture._widgets(self.ws.toast.body, tk.Label))["text"]

    def tool_hint(self, action):
        card = action == "select" and not canvas_live.possible(self.bar)  # Select on its card, with the small preview
        return hint("mode.select.card" if card else "mode." + action)

    def with_models(self):
        self.bar._model_ids = {"Painter": "test"}
        self.bar.model_choice.set("Painter")


class PlaceholderTests(Fixture):
    def make_box(self, text="Describe it"):
        variable = tk.StringVar(self.bar.root)
        frame = tk.Frame(self.bar.root)
        frame.pack()
        box = cw.entry(frame, variable, width=30, placeholder=text)
        self.bar.root.update_idletasks()
        return variable, box

    def test_grey_example_is_never_part_of_the_value(self):
        writes = []
        variable, box = self.make_box("What should change? For example: make the coat blue")
        variable.trace_add("write", lambda *_: writes.append(variable.get()))
        hint = box.placeholder
        self.assertTrue(hint.winfo_manager())
        self.assertEqual(hint["fg"], cw.PLACEHOLDER)
        self.assertEqual((variable.get(), box.get()), ("", ""))
        box.insert(0, "sofa")  # typing, and what a paste does
        self.assertFalse(hint.winfo_manager())
        self.assertEqual((variable.get(), box.get()), ("sofa", "sofa"))
        box.delete(0, "end")  # the box is emptied again
        self.assertTrue(hint.winfo_manager())
        variable.set("set by code")
        self.assertFalse(hint.winfo_manager())
        variable.set("")
        self.assertTrue(hint.winfo_manager())
        self.assertEqual(writes, ["sofa", "", "set by code", ""])

    def test_example_fits_the_box_and_its_trace_ends_with_the_box(self):
        text = "A very long example that cannot fit in a narrow box, for example: the red suitcase"
        variable, box = self.make_box(text)
        box.winfo_id()  # Tk delivers events only to a window that exists
        for width in (130, 900):
            with patch.object(box, "winfo_width", return_value=width):
                box.event_generate("<Configure>", width=width, height=30)
            shown = box.placeholder["text"]
            room = width - 2 * (int(box["bd"]) + int(box["highlightthickness"])) - 4
            self.assertLessEqual(ui.fonts(box).body.measure(shown), room)
            self.assertEqual(shown == text, width == 900, shown)
            self.assertTrue(text.startswith(shown.removesuffix("...").rstrip()))
        before = len(variable.trace_info())
        box.destroy()
        self.assertEqual(len(variable.trace_info()), before - 1)
        variable.set("still works")

    def test_click_on_the_example_types_into_the_box_and_never_moves_the_card(self):
        ws = self.ws
        ws.navigate("fill")
        card, field = ws.main, ws.main.field
        hint = field.placeholder
        self.assertTrue(hint.no_drag)
        down = event(3, 3)
        down.widget = hint
        card.down(down)
        self.assertIsNone(card.press)
        handle = tk.Label(card.body, text="handle")
        handle.pack()
        card.body.update_idletasks()
        heard = []
        field.bind("<<PasteSelection>>", lambda e: heard.append(e.widget) or "break")
        # A right-click on the card opens its Reset position menu (round 1, unsteady hand); on the example text it
        # belongs to the box instead.
        # The box's own menu (round 3) is modal on Windows: its popup is stubbed.
        with patch.object(ws, "context_menu") as menu, patch.object(tk.Menu, "tk_popup", autospec=True) as popup:
            hint.event_generate("<<ContextMenu>>", x=4, y=4)
            menu.assert_not_called()
            popup.assert_called_once()  # the box's Cut, Copy, Paste and Select all
            handle.event_generate("<<ContextMenu>>", x=4, y=4)  # the card's own menu still opens
            menu.assert_called_once()
        hint.event_generate("<<PasteSelection>>", x=4, y=4)  # a middle-click paste goes to the box
        self.assertEqual(heard, [field])
        with patch.object(tk.Text, "focus_set", autospec=True) as focus:  # Edit's prompt box (round 3)
            hint.event_generate("<ButtonPress-1>", x=4, y=4)
        focus.assert_called_once_with(field)
        self.assertEqual(field.index("insert"), field.index("end-1c"))
        handle.destroy()
        self.service.start.assert_not_called()

    def test_every_canvas_text_box_shows_an_example(self):
        ws = self.ws
        expected = {"generate": "Describe the picture, for example: a lighthouse at dusk",
                    "fill": "What should change? For example: make the coat blue",
                    "select": "What to select? For example: the red cup",
                    "expand": "Optional: what should the new area show?"}
        for mode, text in expected.items():
            with self.subTest(mode=mode):
                ws.navigate(mode)
                draft = self.bar.select_view_panel.query if mode == "select" else ws.drafts[mode]
                draft.set("")
                hint = ws.main.field.placeholder
                self.assertEqual(hint.examples[0], text)
                # Linux may have wider letters: then the box shows the next example, the first that fits whole.
                self.assertIn(hint["text"], hint.examples if sys.platform == "linux" else hint.examples[:1])
                self.assertTrue(hint.winfo_manager())
                draft.set("a red barn")
                self.assertFalse(hint.winfo_manager())
                draft.set("")
        ws.navigate("generate")
        ws.panel("advanced")
        _, avoid = self.widgets(ws.side.body, tk.Entry)
        self.assertEqual(avoid.placeholder["text"], "Optional. For example: text, people")
        ws.panel("models")
        boxes = [e for e in self.widgets(ws.side.body, tk.Entry) if hasattr(e, "placeholder")]
        # The search box, and the masked Hugging Face key box (it says "Saved" once a key is in the key store).
        self.assertEqual([e.placeholder["text"] for e in boxes], ["Model name", "Paste key"])
        self.service.start.assert_not_called()

    def test_empty_prompts_reach_the_job_and_history_empty(self):
        ws, bar = self.ws, self.bar
        ws.navigate("generate")
        bar.go.disabled = False
        with patch.object(ws, "notice", wraps=ws.notice) as notice:
            ws.submit()
        notice.assert_called_once_with("Describe the picture you want to generate.")
        ws.navigate("fill")
        bar.go.disabled = False
        history = list(bar.prefs.get("prompts", []))
        with patch.object(bar.settings_view, "generation_options", return_value={}):
            ws.submit()
        kind, body = self.service.start.call_args.args
        self.assertEqual((kind, body["prompt"]), ("fill", ""))
        self.assertEqual(bar.prefs.get("prompts", []), history)

    def test_results_note_shows_an_example(self):
        from roodini_photocraft import canvas_results

        self.service.layers = [SimpleNamespace(id=1, origin=SimpleNamespace(width=4, height=4), rgba=bytes(64),
                                               label="Method 1")]
        self.service.state.snapshot.return_value = {"state": "done", "variations": ["a"], "variationSet": 3,
                                                    "shown": 0}
        body = tk.Frame(self.bar.root)
        card = SimpleNamespace(body=body, ws=SimpleNamespace(width=1440, height=900, mode="fill", pins={}),
                               bar=SimpleNamespace(service=self.service, profile=self.bar.profile,
                                                   fonts=self.bar.fonts, go=SimpleNamespace(disabled=False),
                                                   tab=SimpleNamespace(get=lambda: "fill"),
                                                   prefs={canvas_results.RATE_RESULTS: True}))  # Rate results on
        review = canvas_results._Results(card)
        (note,) = self.widgets(body, tk.Entry)
        self.assertEqual(note.placeholder["text"], "Optional comment")
        self.assertTrue(note.placeholder.winfo_manager())
        self.assertEqual(review.note.get(), "")
        self.assertEqual(ui.tip_of(note, None), hint("results.note"))
        self.assertIn(ui.TIP_TAG, note.placeholder.bindtags(), "the note's tooltip also shows over the example")
        self.assertIs(note.placeholder.tip_owner, note)
        review.closed = True


class HintTests(Fixture):
    def test_toolbar_tools_explain_what_they_do(self):
        strip = self.ws.strips["operations"]
        for action, x in TOOLS.items():
            with self.subTest(action=action):
                self.assertEqual(strip._hit(event(x, 27))[0], action)
                self.assertEqual(strip._tip(event(x, 27)), self.tool_hint(action))
        self.fixture.tether.rect.return_value = (0, 0, 1000, 700)
        self.ws.sync()
        compact = self.ws.strips["operations"]
        self.assertEqual(compact.width, 401)   # five tools with their names under them (0.57)
        order = [tool[0] for tool in canvas_strip.TOOLBAR]  # Expand right after Edit (round 4 #28)
        for action in TOOLS:
            i = order.index(action)
            self.assertEqual(compact._tip(event(72 + 59 * i, 27)), self.tool_hint(action))

    def test_one_icon_gets_a_different_hint_for_each_thing_it_stands_for(self):
        self.fixture.tether.rect.return_value = (0, 0, 1000, 700)
        self.ws.sync()
        layout = self.ws.strips["operations"]._tip(event(375, 27))
        tool = self.ws.strips["operations"]._tip(event(255, 27))   # Expand, the fourth tool (round 4 #28)
        self.ws.navigate("expand")
        expand = ui.tip_of(self.button(self.ws.main, "Expand"), None)
        self.assertEqual((layout, tool, expand), (hint("bar.layout"), hint("mode.expand"), hint("go.expand")))
        remove = self.ws.strips["remove"]
        brushes = remove._tip(event(185, 25)), remove._tip(event(225, 25))
        self.assertEqual(brushes, (hint("remove.brush"), hint("remove.less")))
        # Four people took the rubber for one that rubs out the photo, or the thing in it.
        self.assertTrue(str(brushes[0]).startswith("Mark"))
        self.assertTrue(str(brushes[1]).startswith("Unmark"))
        self.assertEqual([h.title.split()[0] for h in brushes], ["Mark", "Unmark"])
        self.assertNotEqual(brushes[1], hint("mode.remove"))

    def test_wide_remove_bar_and_select_card_use_the_written_explanations(self):
        remove = self.ws.strips["remove"]
        self.assertEqual(remove._tip(event(30, 90)), hint("remove.cast"))
        self.ws.navigate("select")
        for op in ("replace", "add", "subtract"):
            tip = ui.tip_of(self.button(self.ws.main, op.title()), None)
            self.assertTrue(hint("select." + op).startswith(tip) and tip, tip)
            self.assertNotIn("Quicker", tip)  # this card's preview knows neither Shift nor Alt
        self.assertIn("With nothing typed", ui.tip_of(self.button(self.ws.main, "Select"), None))

    def test_no_file_name_bar_photocraft_shows_the_name(self):
        # Round 3 #20: PhotoCraft's own tab says the file name, so Roodini has no bar for it.
        name = "2026-12 Client campaign, second round, final retouch.pcraft"
        self.pc["document"] = dict(self.pc["document"], name=name)
        self.ws.sync()
        self.assertNotIn("document", self.ws.strips)
        drawn = [s.cv.itemcget(i, "text") for s in self.ws.strips.values() for i in s.cv.find_all()
                 if s.cv.type(i) == "text"]
        self.assertFalse(any(name[:12] in text for text in drawn))


class SwitchedOffTests(Fixture):
    def test_main_button_turns_dark_and_its_icon_grey_when_off(self):
        frame = tk.Frame(self.bar.root)
        run = cw.button(frame, "Run edit", Mock(), tone="go", icon="canvas-wand")
        self.assertEqual((face(run), run.cget("bg"), run["bg"]), (cw.MINT, cw.MINT, cw.MINT))
        bright = picture(run)
        run.configure(state="disabled")
        self.assertEqual(face(run), OFF)
        self.assertEqual(run.cget("bg"), cw.MINT)
        self.assertNotEqual(picture(run), bright)
        run["state"] = "normal"
        self.assertEqual(face(run), cw.MINT)
        self.assertEqual(picture(run), bright)
        run.configure(bg=cw.ACTIVE, state="disabled")
        self.assertEqual((run.cget("bg"), face(run)), (cw.ACTIVE, OFF))
        run.configure(state="normal")
        self.assertEqual(face(run), cw.ACTIVE)
        plain = cw.button(frame, "Overlay", Mock())
        self.assertIs(type(plain), cw._AquaButton if MAC else tk.Button)

    @unittest.skipIf(MAC, "canvas_widgets._Button, which a Mac does not have")
    def test_a_card_drag_never_flashes_the_held_button_dark(self):
        frame = tk.Frame(self.bar.root)
        command = Mock()
        run = cw.button(frame, "Done", command, tone="go")
        run.winfo_id()  # Tk delivers events only to a window that exists
        run.event_generate("<ButtonPress-1>", x=1, y=1)
        run.configure(state="disabled")  # what a card drag does while the button is held
        self.assertEqual(face(run), cw.MINT)
        run.event_generate("<ButtonRelease-1>", x=1, y=1)
        self.bar.root.update_idletasks()
        self.assertEqual(face(run), cw.FACE)
        command.assert_not_called()

    def test_a_picture_set_by_the_caller_stays(self):
        frame = tk.Frame(self.bar.root)
        b = cw.button(frame, "", Mock(), tone="active", icon="canvas-wand")
        picture = tk.PhotoImage(master=frame, width=4, height=4)
        b.configure(image=picture, state="disabled")
        self.assertEqual(pictures(b), [str(picture)])

    def test_aqua_icon_has_a_switched_off_picture(self):
        with patch.object(cw.sys, "platform", "darwin"):
            b = cw.button(tk.Frame(self.bar.root), "Run edit", Mock(), tone="go", icon="canvas-wand")
        self.assertIsInstance(b, cw._AquaButton)
        spec = pictures(b)
        self.assertEqual(spec[1], "disabled")
        self.assertNotEqual(spec[0], spec[2])
        self.assertEqual(face(b), cw.MINT)
        b.configure(state="disabled")
        self.assertEqual(b.cget("state"), "disabled")
        self.assertEqual(face(b), cw.FIELD)

    def test_card_control_says_why_on_hover_and_click(self):
        frame = tk.Frame(self.bar.root)
        frame.pack()
        explain = Mock()
        run = cw.button(frame, "Select", Mock(), tone="go")
        ui.tip(run, "Usual hint")
        cw.enable(run, False, tips.NO_PICTURE, explain)
        run.winfo_id()  # Tk delivers events only to a window that exists
        self.assertEqual(str(run["state"]), "disabled")
        self.assertEqual(ui.tip_of(run, None), "Usual hint\n" + tips.NO_PICTURE)  # what it is for, then why it is off
        with patch.object(run, "winfo_width", return_value=120), patch.object(run, "winfo_height", return_value=32):
            run.event_generate("<ButtonPress-1>", x=5, y=5)
            run.event_generate("<ButtonRelease-1>", x=5, y=5)
            self.bar.root.update_idletasks()
            explain.assert_called_once_with(tips.NO_PICTURE)
            run.event_generate("<ButtonPress-1>", x=5, y=5, rootx=10, rooty=10)
            run.event_generate("<ButtonRelease-1>", x=5, y=5, rootx=60, rooty=10)  # a card drag says nothing
            run.event_generate("<ButtonPress-1>", x=5, y=5)
            run.event_generate("<ButtonRelease-1>", x=150, y=5)  # released outside the button
            self.bar.root.update_idletasks()
        explain.assert_called_once()
        cw.enable(run, True, tips.NO_PICTURE, explain)
        self.assertEqual(str(run["state"]), "normal")
        self.assertEqual(ui.tip_of(run, None), "Usual hint")

    def test_blocked_names_the_first_thing_in_the_way(self):
        service = Mock(layers=[])
        service.busy.return_value = False
        pc = {"connected": True, "documentKey": "doc"}
        self.assertEqual(cw.blocked(service, pc), "")
        self.assertEqual(cw.blocked(service, {"connected": True}), tips.NO_PICTURE)
        self.assertEqual(cw.blocked(service, {"connected": True, "waiting": True}), tips.NOT_ANSWERING)
        self.assertEqual(cw.blocked(service, {"connected": False}), tips.NOT_CONNECTED)
        self.assertEqual(cw.blocked(service, pc, pending=True), tips.WAIT_EDITOR)
        service.layers = ["result"]
        self.assertEqual(cw.blocked(service, pc, pending=True), tips.KEEP_FIRST)
        service.busy.return_value = True
        self.assertEqual(cw.blocked(service), tips.WAIT_JOB)

    def wait_for_results(self):
        self.service.layers = [SimpleNamespace(label="Edit")]
        self.service.state.snapshot.return_value.update(state="done", variations=["Edit"], variationSet=1, shown=0)
        with patch("roodini_photocraft.canvas_results.threading.Thread"):
            self.ws.sync()

    def test_the_toolbar_makes_way_while_results_wait_and_the_remove_bar_says_why_it_is_off(self):
        ws = self.ws
        point = ws.strips["operations"].point
        self.wait_for_results()
        self.assertIsNone(ws.strips["operations"].point)  # every tool would only say this
        self.assertIsNone(ws.strips["engine"].point)
        self.assertIsNotNone(ws.main.point)
        self.service.layers = []
        self.service.state.snapshot.return_value.update(state="idle", variations=[])
        ws.sync()
        self.assertEqual(ws.strips["operations"].point, point)  # back where it was
        self.pc["selection"] = None
        ws.sync()
        strip = ws.strips["remove"]
        x, y, w, h, *_ = next(hit for hit in strip.hits if hit[5] == tips.NO_SELECTION)
        off = x + w // 2, y + h // 2
        strip._move(event(*off))
        self.assertEqual(str(strip.cv["cursor"]), "arrow")
        strip._down(event(*off))
        strip._up(event(*off))
        self.assertTrue(strip.state.step_lit)  # the sentence beside it says what to do (next_step)
        self.assertIsNone(ws.toast)
        strip._down(event(*off))
        strip._drag(event(*off, 15, 23))  # a control that is off still lets the bar be pulled by it
        strip._up(event(*off, 15, 23))
        self.assertIn(canvas_layout.PLACE, ws.pins)
        self.assertIsNone(ws.toast)
        self.service.start.assert_not_called()

    def test_switching_tools_while_blocked_names_the_reason(self):
        ws = self.ws
        self.wait_for_results()
        self.assertFalse(ws.navigate("fill"))
        self.assertEqual(self.toast(), tips.KEEP_FIRST)
        self.bar.show("fill")  # PhotoCraft's menu
        self.assertEqual(self.toast(), tips.KEEP_FIRST)
        self.service.layers = []
        self.service.busy.return_value = True
        self.assertFalse(ws.navigate("fill"))
        self.assertEqual(self.toast(), tips.WAIT_JOB)
        self.service.busy.return_value = False
        ws.pending = True
        self.assertFalse(ws.navigate("fill"))
        self.assertEqual(self.toast(), tips.WAIT_EDITOR)

    def test_remove_bar_names_a_missing_selection(self):
        self.pc["selection"] = None
        self.ws.sync()
        remove = self.ws.strips["remove"]
        for x in (295, 405, 587):  # subtract, Grow, Remove
            self.assertEqual(remove._hit(event(x, 30)), ("explain", tips.NO_SELECTION))
        self.assertEqual(remove._hit(event(344, 30)), ("explain", canvas_select.NO_ROUGH))  # Make exact
        self.assertEqual(remove._hit(event(250, 30))[0], "add")
        remove._down(event(590, 30))
        remove._up(event(590, 30))
        self.assertTrue(remove.state.step_lit)
        self.assertEqual(remove.state.step.text, "Paint over what should go")
        self.service.start.assert_not_called()

    def test_edit_and_select_cards_without_a_picture(self):
        ws = self.ws
        self.pc.clear()
        self.pc.update(connected=True, document=None, waiting=False)
        ws.navigate("fill")
        self.with_models()
        ws.sync()
        run = self.button(ws.main, "Run edit")
        self.assertEqual(str(run["state"]), "disabled")
        self.assertEqual(face(run), OFF)
        self.assertEqual((ui.tip_of(run, None), ui.tip_of(run, None).reason), (hint("go.fill"), tips.NO_PICTURE))
        ws.navigate("expand")
        expand = self.button(ws.main, "Expand")
        self.assertEqual((str(expand["state"]), ui.tip_of(expand, None), ui.tip_of(expand, None).reason),
                         ("disabled", hint("go.expand"), tips.NO_PICTURE))
        ws.navigate("generate")
        destination = self.button(ws.main, "New image")
        self.assertEqual(str(destination["state"]), "disabled")
        self.assertIn("Generate makes a new image", ui.tip_of(destination, None).reason)
        ws.navigate("select")
        go = self.button(ws.main, "Select")
        self.assertEqual((str(go["state"]), ui.tip_of(go, None)),
                         ("disabled", ui.tip_off(hint("select.go"), tips.NO_PICTURE)))
        self.assertIn("With nothing typed", ui.tip_of(go, None))
        self.pc.update(document={"name": "Lake.pcraft", "width": 20, "height": 10}, documentKey="doc")
        ws.sync()
        self.assertEqual(str(go["state"]), "normal")
        self.assertIn("With nothing typed", ui.tip_of(go, None))

    def test_remove_without_a_picture_says_so(self):
        ws = self.ws
        ws.navigate("generate")
        self.pc.clear()
        self.pc.update(connected=True, document=None, waiting=False)
        ws.invoke("remove", ws.strips["operations"], event(TOOLS["remove"], 27))
        self.assertEqual(ws.mode, "remove")
        self.assertEqual(self.toast(), tips.NO_PICTURE)


def at_end(field):
    """Whether the text cursor is after the last letter, in a field or in a prompt box (round 3)."""
    if isinstance(field, tk.Text):
        return field.index("insert") == field.index("end-1c")
    return field.index("insert") == len(field.get())


@contextmanager
def fields_patched(name, **options):
    """Patch ``name`` on fields and on prompt boxes (Generate and Edit since round 3) with one mock."""
    with patch.object(tk.Entry, name, autospec=True, **options) as mock, patch.object(tk.Text, name, mock):
        yield mock


class CursorTests(Fixture):
    def test_toolbar_click_puts_the_cursor_in_the_tool_box(self):
        ws = self.ws
        ws.drafts["fill"].set("make it night")
        self.bar.select_view_panel.query.set("")
        strip = ws.strips["operations"]
        for action in ("fill", "generate", "select"):
            with self.subTest(action=action), fields_patched("focus_force") as focus:
                strip._down(event(TOOLS[action], 27))
                strip._up(event(TOOLS[action], 27))
                self.assertEqual(ws.mode, action)
                focus.assert_called_once_with(ws.main.field)
                self.assertTrue(at_end(ws.main.field))
        with fields_patched("focus_force") as focus:
            ws.invoke("remove", strip, event(TOOLS["remove"], 27))
        focus.assert_not_called()
        self.service.start.assert_not_called()

    def test_card_links_to_expand_and_back_put_the_cursor_in_the_box(self):
        ws = self.ws
        ws.navigate("fill")
        with fields_patched("focus_force") as focus:
            self.button(ws.main, "Expand canvas").invoke()
            self.assertEqual(ws.mode, "expand")
            focus.assert_called_once_with(ws.main.field)
            focus.reset_mock()
            self.button(ws.main, "Edit").invoke()
            self.assertEqual(ws.mode, "fill")
            focus.assert_called_once_with(ws.main.field)

    def test_other_tool_changes_leave_the_keyboard_alone(self):
        ws, bar = self.ws, self.bar
        with fields_patched("focus_force") as force, fields_patched("focus_set") as focus:
            ws.navigate("fill")  # as the Mac menu does
            bar.show("generate")  # PhotoCraft's menu
            self.service.state.snapshot.return_value.update(state="done", kind="generate")
            ws.sync()  # a finished job
            self.fixture.tether.rect.return_value = (0, 0, 799, 700)
            ws.sync()  # a resize that rebuilds the card
            bar.root.update_idletasks()
        force.assert_not_called()
        focus.assert_not_called()

    def test_focus_returning_to_the_card_is_put_back_in_the_box(self):
        from roodini_photocraft.canvas_bar import _settle_focus

        ws = self.ws
        ws.navigate("fill")
        field = ws.main.field  # Edit's prompt box (round 3)
        with patch.object(tk.Text, "focus_get", return_value=ws.main.window), \
                patch.object(tk.Text, "focus_set", autospec=True) as focus:
            _settle_focus(field)
        focus.assert_called_once_with(field)
        with patch.object(tk.Text, "focus_get", return_value=self.bar.root), \
                patch.object(tk.Text, "focus_set", autospec=True) as focus:
            _settle_focus(field)  # another window has the keyboard
        focus.assert_not_called()


if __name__ == "__main__":
    unittest.main()
