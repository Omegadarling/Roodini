# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 1 review, words: what the artist must see on screen, not only in a tooltip, in the app's own words.

The compact Remove bar's line before a paid run, the selection badge's handle, whole grey examples on the small
cards, the CMYK and Lab note, "picture" in the checks, one wording for the cost, and the Edit card's paid line beside
a reference issue, wrapped instead of cut. Withdrawn Tk windows over the Canvas tests' mock editor and a real cloud
profile that never reaches the network; the example checks map their card on the test desktop for real box widths."""

import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

if __package__:
    from . import key_ring  # noqa: F401  (no test asks for real keys)
    from . import test_canvas_bar as canvas
else:
    import key_ring  # noqa: F401
    import test_canvas_bar as canvas

tk = canvas.tk
event = canvas.event
ORIGINAL_DEICONIFY = tk.Wm.deiconify  # the Canvas fixture stubs it: the example checks map their card

from roodini_photocraft import (  # noqa: E402
    canvas_actions,
    canvas_cloud,
    canvas_engine,
    canvas_layout,
    canvas_select,
    canvas_strip,
    cloud_settings,
    cloud_view,
    edit_plan,
    generate,
    next_step,
    selection,
    ui,
    web,
)
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft.bridge import CONVERTED  # noqa: E402
from roodini_photocraft.cloud_settings import CloudSettings  # noqa: E402
from roodini_photocraft.edit_plan import AUTO_EDIT  # noqa: E402
from roodini_photocraft.removal_advice import AUTO  # noqa: E402
from roodini_photocraft.removal_plan import AUTO_REMOVAL  # noqa: E402
from roodini_photocraft.tips import NO_PICTURE, SELECTED  # noqa: E402

SHORT = "May use fal.ai (paid) · sends the whole picture"
LONG = "This may use fal.ai (paid) and send the whole picture."
# Round 2: the references Automatic cannot use have a line of their own, under Run, which says it goes without them.
SKIPPED = "Automatic can't use your references."


def widgets(parent, kind=None):
    for child in parent.winfo_children():
        if kind is None or isinstance(child, kind):
            yield child
        yield from widgets(child, kind)


class Fixture(unittest.TestCase):
    """The real Canvas bar over test_canvas_bar's mock editor."""

    width, height = 1920, 1080

    def setUp(self):
        self.fixture = canvas.CanvasTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.bar, self.ws, self.service, self.pc = (self.fixture.bar, self.fixture.canvas, self.fixture.service,
                                                    self.fixture.pc)
        self.fixture.tether.rect.return_value = (0, 0, self.width, self.height)
        self.errors = []
        self.bar.root.report_callback_exception = lambda kind, value, tb: self.errors.append(value)

    def tearDown(self):
        self.assertEqual(self.errors, [])
        del self.bar, self.ws, self.service

    def sync(self):
        self.ws.last_layout = None
        self.ws.sync()

    def toast(self):
        return [w.cget("text") for w in widgets(self.ws.toast.body, tk.Label)] if self.ws.toast else []


class PaidRig(Fixture):
    """The artist's setup: a remote engine, cloud services on with keys, picture sending allowed and Automatic
    allowed to use paid services."""

    providers = ("fal",)

    def setUp(self):
        super().setUp()
        # A remote engine saved in Settings, as the artist's own is. The address is for documentation only (TEST-NET-1)
        # and is never reached: nothing here goes to the network.
        self.service.app.settings.comfy_servers = [{"id": "studio", "label": "Studio", "url": "http://192.0.2.10:8188"}]
        self.service.app.settings.fibo_source = "studio"
        self.service.app.source_label.return_value = "Studio"
        for target in (patch.object(cloud_settings, "_key", return_value=("fake", "environment")),
                       patch.object(generate, "offered", return_value=True),
                       patch.object(edit_plan, "offered", return_value=True)):
            target.start()
            self.addCleanup(target.stop)
        self.profile = self.service.app.paths.config.parent.parent
        self.cloud = self.service.cloud = CloudSettings(self.profile)
        self.cloud.configure({"enabled": True, "allow_images": True, "allow_automatic": True,
                              "providers": {p: {"enabled": True} for p in self.providers}})
        self.bar.prefs["generateModel"] = generate.AUTO
        self.bar.refresher.get()["models"].update(txt2img=[("klein", "FLUX Klein")], fill=[("fibo", "FIBO")])

    def automatic_removal(self, box=(100, 100, 1200, 900)):
        """Remove set to Automatic, which compares repairs. The box covers 36 % of the 2000 x 1500 picture."""
        self.bar.refresher.get()["models"]["remove"] = [("lama-big", "Big-LaMa")]
        self.service.removal_advice.return_value = {
            "status": "ready", "method": AUTO_REMOVAL, "displayMethod": "lama-big", "key": "sel", "source": "test",
            "tip": "Automatic compares repairs."}
        self.pc["selection"] = list(box) if box else None
        self.ws.navigate("remove")
        self.ws._method(AUTO)
        self.bar._update()
        self.sync()
        return self.ws.strips["remove"]

    def open(self, mode, prompt, model):
        self.ws.navigate(mode)
        self.bar._update()
        self.bar._model_picked(next(n for n, i in self.bar._model_ids.items() if i == model))
        self.ws.drafts[mode].set(prompt)
        self.sync()

    def paid_status(self):
        """The card's line under its run button while it says the run may be paid, else ""."""
        line = [w for w in widgets(self.ws.main.body, tk.Label) if w.cget("fg") == canvas_cloud.PAID]
        return line[0].cget("text") if line and line[0].winfo_manager() and line[0].master.winfo_manager() else ""

    def run_button(self, text):
        return next(b for b in widgets(self.ws.main.body, tk.Button) if b.cget("text").strip() == text)


def drawn(strip):
    """(text, colour) of every word on a toolbar."""
    return [(strip.cv.itemcget(i, "text"), strip.cv.itemcget(i, "fill")) for i in strip.cv.find_all()
            if strip.cv.type(i) == "text"]


class CompactRemoveBarSaysItIsPaid(PaidRig):
    """Below 1160 x 560 px, or with Compact toolbar ticked, the Remove bar is the compact one. Before an Automatic
    removal that may go to fal.ai, it must say so on screen, as the full bar does."""

    def test_a_third_row_holds_the_line_before_the_run(self):
        self.bar.prefs["canvasCompact"] = True
        strip = self.automatic_removal()
        self.assertEqual(strip.state.source, "Studio")  # the engine; Automatic may still go to fal.ai
        self.assertEqual(strip.state.count, SHORT)
        self.assertIn((SHORT, canvas_cloud.PAID), drawn(strip), "nothing on the compact Remove bar says it is paid")
        self.assertEqual((strip.width, strip.height), canvas_strip.COMPACT_PAID)
        self.assertTrue(strip.state.paid)
        item = next(i for i in strip.cv.find_all() if strip.cv.type(i) == "text"
                    and strip.cv.itemcget(i, "text") == SHORT)
        x, y, right, bottom = strip.cv.bbox(item)
        self.assertTrue(x >= 0 and right <= strip.width and y > 92 and bottom <= strip.height, (x, y, right, bottom))
        # As on the full bar, the line explains in full on hover and opens the method menu.
        # Beside the selection's words since round 3 (#21): the line is at the right of the third row.
        on_line = event(380, 110)
        self.assertEqual(strip._hit(on_line), ("method", strip.state.explanation))
        self.assertIn(LONG, strip._tip(on_line))
        # The two rows of buttons are where they were.
        self.assertEqual(strip._hit(event(300, 70))[0], "go")
        self.assertEqual(strip._hit(event(50, 25))[0], "method")
        self.service.start.assert_not_called()

    def test_a_small_window_gets_the_same_line(self):
        self.fixture.tether.rect.return_value = (0, 0, 1100, 700)
        strip = self.automatic_removal()
        self.assertEqual(strip.width, 401)
        self.assertIn((SHORT, canvas_cloud.PAID), drawn(strip))
        self.assertEqual((strip.width, strip.height), canvas_strip.COMPACT_PAID)

    def test_while_nothing_is_selected_the_row_says_what_remove_waits_for(self):
        self.bar.prefs["canvasCompact"] = True
        strip = self.automatic_removal(box=None)
        self.assertIn((next_step.PAINT, canvas_strip.TEXT), drawn(strip))
        self.assertEqual(strip.height, canvas_strip.COMPACT_PAID[1])
        self.assertFalse(strip.state.paid)

    def test_without_a_paid_route_the_third_row_says_what_to_do(self):
        self.bar.prefs["canvasCompact"] = True
        self.cloud.configure({"allow_automatic": False})
        strip = self.automatic_removal(box=None)
        self.assertEqual((strip.width, strip.height), canvas_strip.COMPACT_PAID)
        self.assertNotIn("paid", " ".join(text for text, _ in drawn(strip)))
        self.assertNotIn(strip.state.count, [text for text, _ in drawn(strip)])  # no word of a price

    def test_without_a_paid_route_a_selection_gets_the_third_row_for_its_size(self):
        # Round 3 (#21): the size left the picture; on the compact bar it is the third row, without the count.
        self.bar.prefs["canvasCompact"] = True
        self.cloud.configure({"allow_automatic": False})
        strip = self.automatic_removal()
        self.assertEqual((strip.width, strip.height), canvas_strip.COMPACT_PAID)
        texts = [text for text, _ in drawn(strip)]
        self.assertIn(SELECTED, texts)  # not measured yet: no figure of the rectangle around it
        self.assertNotIn("paid", " ".join(texts))
        self.assertNotIn(strip.state.count, texts)

    def test_the_full_bar_draws_the_line_in_the_colour_of_the_cards(self):
        strip = self.automatic_removal()
        self.assertEqual((strip.width, strip.height), canvas_strip.SIZES["remove"])
        self.assertIn((SHORT, canvas_cloud.PAID), drawn(strip))
        self.assertEqual(canvas_strip.PAID, canvas_cloud.PAID)
        self.cloud.configure({"allow_automatic": False})
        self.bar._update()
        self.sync()
        count = strip.state.count
        self.assertNotIn("paid", count)
        self.assertIn((count, canvas_strip.DIM), drawn(strip))


class SelectionBadgeHandle(Fixture):
    def test_the_handle_says_drag_and_points_to_the_size(self):
        # Round 3 (#21): the size is the Remove bar's words; the bar's dots are the handle.
        self.service.bridge.selection_area = ("doc", "0.9%")
        self.sync()
        bar = self.ws.strips["remove"]
        x, y, w, h = next(hit[:4] for hit in bar.hits if hit[4] == "refine")
        handle, size = event(15, 30), event(x + w // 2, y + h // 2)
        self.assertIsNone(bar._hit(handle)[0])  # a press here drags; a click does nothing
        self.assertNotIn("Click to correct", bar._tip(handle))
        self.assertEqual(bar._hit(size)[0], "refine")
        self.assertIn("Click to correct the edge.", bar._tip(size))
        bar._down(handle)
        bar._drag(event(15, 30, 20, 9))
        bar._up(event(15, 30, 20, 9))
        self.assertIn(canvas_layout.PLACE, self.ws.pins)
        self.service.selection_preview.assert_not_called()


class WholeExamples(unittest.TestCase):
    """A box shows the first of its examples that fits it whole."""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.root.withdraw()
        self.addCleanup(self.dispose)

    def dispose(self):
        self.root.update_idletasks()
        ui._cache.clear()
        ui.FONTS = None
        self.root.destroy()

    def test_the_first_example_that_fits_or_the_last_cut(self):
        examples = ("What to select? For example: the red cup", "For example: the red cup")
        frame = tk.Frame(self.root)
        frame.pack()
        box = cw.entry(frame, tk.StringVar(self.root), width=30, placeholder=examples)
        box.winfo_id()  # Tk delivers events only to a window that exists
        font = ui.fonts(box).body
        chrome = 2 * (int(box["bd"]) + int(box["highlightthickness"])) + 4
        self.assertEqual(box.placeholder["text"], examples[0])  # before the box has its width
        self.assertEqual(box.placeholder.examples, examples)
        for width, shown in ((font.measure(examples[0]) + chrome, examples[0]),
                             (font.measure(examples[0]) + chrome - 1, examples[1]),
                             (font.measure(examples[1]) + chrome, examples[1])):
            with patch.object(box, "winfo_width", return_value=width):
                box.event_generate("<Configure>", width=width, height=30)
            self.assertEqual(box.placeholder["text"], shown, width)
        width = font.measure(examples[1]) + chrome - 20
        with patch.object(box, "winfo_width", return_value=width):
            box.event_generate("<Configure>", width=width, height=30)
        cut = box.placeholder["text"]
        self.assertTrue(cut.endswith("...") and examples[1].startswith(cut.removesuffix("...").rstrip()), cut)
        self.assertLessEqual(font.measure(cut), width - chrome)


class WholeExamplesOnTheCards(PaidRig):
    """Under 800 px the cards are compact: their boxes are about 190 to 360 px wide. Each example must show whole."""

    def shown(self, mode):
        self.ws.navigate(mode)
        self.bar._update()
        self.sync()
        card = self.ws.main
        ORIGINAL_DEICONIFY(card.window)  # map it on the test desktop, so the box has its real width
        self.bar.root.update()
        field = card.field
        room = field.winfo_width() - 2 * (int(field["bd"]) + int(field["highlightthickness"])) - 4
        return field.placeholder, room

    def check(self, width, expected=None):
        self.fixture.tether.rect.return_value = (0, 0, width, 900)
        font = self.bar.fonts.body
        found = {}
        for mode in ("generate", "fill", "select", "expand"):
            hint, room = self.shown(mode)
            text = hint.cget("text")
            with self.subTest(width=width, mode=mode):
                self.assertGreater(room, 0)
                self.assertFalse(text.endswith("..."), f"cut to fit a box with {room} px of room: {text!r}")
                self.assertLessEqual(font.measure(text), room)
                self.assertIn(text, hint.examples)
                found[mode] = text
        if expected:
            self.assertEqual({mode: found[mode] for mode in expected}, expected)
        return found

    def test_compact_cards(self):
        # The reviewer's case: Select lost its whole example, Expand and Edit were cut.
        found = self.check(760, {"select": "For example: the red cup", "expand": "Optional: what goes there?"})
        self.assertTrue(found["fill"].startswith(("What should change?", "For example")))

    def test_the_smallest_workspace(self):
        self.check(480)

    def test_wide_cards_keep_the_round_1_examples(self):
        # Select's example fills its box to the last pixel in Segoe UI; with another font a shorter one shows.
        found = self.check(1920, {"generate": "Describe the picture, for example: a lighthouse at dusk",
                                  "fill": "What should change? For example: make the coat blue",
                                  "expand": "Optional: what should the new area show?"})
        self.assertTrue(found["select"].startswith("What to select?"), found["select"])


class ConversionNote(Fixture):
    """A CMYK or Lab picture: PhotoCraft converts the RGB result. The job says so once per picture
    (bridge.check_mode). The Canvas shows it as a notice, once per run, not only in a title's tooltip."""

    def snapshot(self, state="running", notices=(), **extra):
        st = self.service.state
        st.cancel_requested, st.candidate_at, st.stage, st.stage_word = False, None, (0, 1), "Edit"
        self.service.state.snapshot.return_value = dict(
            {"state": state, "kind": "fill", "text": "Rendering…", "title": "Generative Fill", "fraction": 0.4,
             "elapsed": 12, "variations": [], "notices": list(notices), "variationSet": 1, "shown": 0}, **extra)
        self.sync()

    def test_a_notice_once_per_run(self):
        note = CONVERTED["cmyk"]
        self.ws.navigate("fill")
        self.snapshot(notices=[note])
        self.assertEqual(self.ws.main.name, "progress")
        self.assertEqual(self.toast(), [note])
        shown = self.ws.toast
        self.snapshot(notices=[note, "Automatic gave the new object room around the selection."])
        self.assertIs(self.ws.toast, shown)  # not said again while the run goes on
        self.ws.notice("")  # closed, or timed out
        self.snapshot(state="done", notices=[note])
        self.assertIsNone(self.ws.toast)
        # The next run on another CMYK picture says it again.
        self.snapshot(notices=[])
        self.snapshot(notices=[CONVERTED["cmyk"]])
        self.assertEqual(self.toast(), [note])
        self.service.start.assert_not_called()

    def test_a_run_that_ended_before_the_canvas_looked(self):
        self.snapshot(state="done", notices=[CONVERTED["lab"]])
        self.assertEqual(self.toast(), [CONVERTED["lab"]])

    def test_an_error_of_the_same_moment_stays_on_the_card(self):
        # Round 2 (#15): the failure is the tool card's line, which stays; the conversion note is still its notice.
        self.snapshot(state="error", notices=[CONVERTED["cmyk"]], message="The engine stopped.", finished=5.0)
        self.assertEqual(self.toast(), [CONVERTED["cmyk"]])
        self.assertEqual(self.ws.told["text"], "The engine stopped.")
        self.snapshot(state="error", notices=[CONVERTED["cmyk"]], message="The engine stopped.", finished=5.0)
        self.assertEqual(self.ws.told["text"], "The engine stopped.")

    def test_other_notes_stay_where_they_were(self):
        self.snapshot(notices=["Part of it may still be there."])
        self.assertIsNone(self.ws.toast)


class PictureWord(unittest.TestCase):
    """The checks say "picture", as the tooltips and notices of round 1 do (tips.NO_PICTURE)."""

    def test_every_check_without_a_picture_says_picture(self):
        client = Mock()
        client.call.return_value = {"session": {"active": None}, "document": {}}
        service = Mock(layers=[], client=client)
        service._operation_lock = threading.Lock()
        service.busy.return_value = False
        bar = SimpleNamespace(watcher=SimpleNamespace(snapshot=lambda: {"connected": True}), service=service)
        checks = {
            "queued Undo": lambda: canvas_actions.run_editor(service, "undo", "doc", name="Lake.pcraft"),
            "toolbar command": lambda: canvas_actions.run_editor(service, "undo", ""),
            "Grow": lambda: canvas_actions.grow_selection(service, "", 6),
            "Select pick": lambda: selection.still(client, ("anchor",)),
            "selection command": lambda: selection.active(client, "doc"),
            "Select card": lambda: canvas_select._document(bar),
        }
        said = {}
        for name, check in checks.items():
            with self.assertRaises(ValueError, msg=name) as caught:
                check()
            said[name] = str(caught.exception)
        self.assertEqual(said, dict.fromkeys(checks, NO_PICTURE))
        self.assertEqual(NO_PICTURE, "Open a picture in PhotoCraft first.")


class OneWordingForTheCost(Fixture):
    """The Canvas Cloud card, the older engine panel, the browser, the provider page and + More."""

    def test_charges_may_apply_and_never_api(self):
        fal = {"name": "fal.ai", "enabled": True, "source": "environment", "configured": True, "env": "FAL_KEY"}
        self.service.cloud_status.return_value = {"enabled": True, "allow_images": True, "can_save": True,
                                                  "providers": {"fal": fal}}
        self.ws.panel("cloud")
        card = [w.cget("text") for w in widgets(self.ws.side.body, tk.Label)]
        self.assertIn(canvas_engine.PRICES, card)
        self.assertTrue(canvas_engine.PRICES.startswith("Charges may apply. "), "and who knows how much")
        self.assertIn("Cloud models you add can send prompts to enabled providers.", card)
        panel = cloud_view._switch(tk.Frame(self.bar.root), "Cloud services", Mock())
        older = [cloud_view.NOTICE, ui.tip_of(panel, None)]
        self.assertEqual(older, ["Cloud models you add, and Automatic if you allow it, can send prompts to enabled "
                                 "providers. Charges may apply.", "Use configured online services. Charges may apply."])
        page = (web.STATIC / "index.html").read_text("utf-8")
        self.assertIn(f'<div class="small">{cloud_view.NOTICE}</div>', page)  # the browser says the same
        self.assertEqual(canvas_cloud.NOTE, "1 result · charges may apply")
        for where, text in (("Canvas Cloud card", " ".join(card)), ("older panel", " ".join(older)),
                            ("browser", page), ("provider page", canvas_cloud.NOTE)):
            for programmer in ("API charges", "API fees"):
                self.assertNotIn(programmer, text, where)

    def test_the_edit_card_without_a_model(self):
        self.ws.navigate("fill")
        self.bar._model_ids = {"Painter": "test"}
        self.bar.model_choice.set("")
        self.sync()
        lines = [w.cget("text") for w in widgets(self.ws.main.body, tk.Label)]
        self.assertIn("Choose a model to continue. Charges may apply to cloud models.", lines)


class LineLength(unittest.TestCase):
    def test_canvas_select_keeps_to_120_characters(self):
        text = Path(canvas_select.__file__).read_text("utf-8")
        self.assertEqual([(n, len(line)) for n, line in enumerate(text.splitlines(), 1) if len(line) > 120], [])


class EditCardPaidLine(PaidRig):
    """An Edit reference that Automatic skips must not hide that the run may be paid and send the whole picture."""

    providers = ("fal",)

    def test_the_paid_line_stays_beside_the_reference_issue(self):
        self.bar.pick_variations(1)
        self.open("fill", "Replace the boat with a swan.", AUTO_EDIT)
        self.assertEqual(self.paid_status(), LONG)
        picture = self.profile / "reference.png"
        Image.new("RGB", (12, 12), "red").save(picture)
        self.service.references.add_files([picture])
        self.bar._update()
        self.sync()
        self.assertEqual(self.paid_status(), LONG)  # still said, on its own row
        lines = [w.cget("text") for w in widgets(self.ws.main.body, tk.Label) if w.winfo_manager()
                 and w.master.winfo_manager()]
        self.assertIn(SKIPPED, lines)  # and the references have a line of theirs
        run = self.run_button("Run without references")
        self.assertEqual(str(run["state"]), "normal")  # the run still goes, and may still go to fal.ai
        self.service.start.assert_not_called()

    def test_generate_with_references_stays_off_and_says_nothing_of_money(self):
        self.bar.pick_variations(1)
        self.open("generate", "A boat on a lake at dusk.", generate.AUTO)
        self.assertTrue(self.paid_status())
        picture = self.profile / "reference.png"
        Image.new("RGB", (12, 12), "red").save(picture)
        self.service.generate_references.add_files([picture])
        self.bar._update()
        self.sync()
        self.assertEqual(self.paid_status(), "")  # Automatic Generate with references stays here
        self.assertEqual(str(self.run_button("Generate")["state"]), "disabled")


class PaidLineWraps(PaidRig):
    """The end of the paid line says what is sent. On a narrow card it goes onto a second line, never cut."""

    providers = ("fal", "openai", "magnific", "anthropic", "openrouter")
    width = 560

    def test_generate_on_a_narrow_card(self):
        self.bar.pick_variations(1)
        self.open("generate", "A boat on a lake at dusk.", generate.AUTO)
        text = self.paid_status()
        full = "This may use Anthropic, fal.ai, OpenAI, Magnific or OpenRouter (paid). Only your words are sent."
        self.assertEqual(" ".join(text.split()), full)
        # Broken at its sentences, so what is sent stays together.
        self.assertEqual(text.split("\n"), ["This may use Anthropic, fal.ai, OpenAI, Magnific or OpenRouter (paid).",
                                            "Only your words are sent."])
        room = max(280, min(670, self.ws.width - 74))
        self.assertTrue(all(self.bar.fonts.small.measure(line) <= room for line in text.split("\n")), text)
        self.assertNotIn("...", text)


class PaidLineOnAWideCard(PaidRig):
    def test_one_line_where_it_fits(self):
        self.bar.pick_variations(1)
        self.open("fill", "Replace the boat with a swan.", AUTO_EDIT)
        self.assertEqual(self.paid_status(), LONG)


if __name__ == "__main__":
    unittest.main()
