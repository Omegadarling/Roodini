# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The results' card speaks plainly: + More shows what it has made, Compare comes near and marks what changed, and the notes
under the results say first what matters, with the button they speak of."""

import sys
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageChops, ImageDraw, ImageStat

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT), str(ROOT.parent / "gimp-roodini")]

import test_after_keep as after  # noqa: E402
import test_canvas_results as cards  # noqa: E402  (it skips by itself where there is no Tk)
import test_v57_scratch as lines  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    added,
    canvas_dropdown,
    canvas_results,
    canvas_say,
    canvas_submit,
    cast,
    closer,
    cloud_jobs,
    howto,
    outcome,
    removal_plan,
    scratch,
    service,
    setup_words,
    spot,
)
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft.bridge import PCImage, PCLayer  # noqa: E402

from roodini.geometry import Rect  # noqa: E402
from roodini.remote_models import ROREM_ID  # noqa: E402

tk = cards.tk


def photo(size):
    """A photo in which every place looks different, with lines one pixel wide."""
    wide, high = size
    picture = Image.merge("RGB", (Image.linear_gradient("L").resize(size), Image.linear_gradient("L").rotate(90).resize(size),
                                  Image.new("L", size, 90)))
    draw = ImageDraw.Draw(picture)
    for x in range(0, wide, 16):
        draw.line((x, 0, x, high), fill=(250, 250, 250))
    return picture


def result(size, box, colour=(255, 0, 0, 255)):
    mask = Image.new("L", size, 0)
    mask.paste(255, box)
    return PCLayer(1, "Result", Rect(0, 0, *size), Image.new("RGBA", size, colour).tobytes(), mask_kind="pixels", mask=mask.tobytes())


class TheView(unittest.TestCase):
    BASE = (100, 100, 900, 700), (400, 300), (400, 300), (0, 0, 2000, 1500)  # half its size

    def seen(self, view, at):
        """The photo's pixel at a place of the frame, given from its middle."""
        scale = view.scale or 0.5
        x, y = view.middle if view.scale else (500, 400)
        return x + at[0] / scale, y + at[1] / scale

    def test_the_place_under_the_pointer_stays(self):
        view, at = closer.View(), (120, -80)
        before = self.seen(view, at)
        for _turn in range(6):
            self.assertTrue(view.turn(1, at, self.BASE))
            for got, wanted in zip(self.seen(view, at), before, strict=True):
                self.assertAlmostEqual(got, wanted, places=6)

    def test_it_stops_at_the_photos_own_pixels_and_at_twice_that_and_goes_no_further_than_most(self):
        view, scales = closer.View(), []
        for _turn in range(20):
            view.turn(1, (0, 0), self.BASE)
            scales.append(view.scale)
        self.assertIn(1.0, scales)
        self.assertIn(2.0, scales)
        self.assertEqual(scales[-1], closer.MOST)
        self.assertGreaterEqual(closer.MOST, 2.0)
        self.assertFalse(view.turn(1, (0, 0), self.BASE), "nothing to draw anew")

    def test_turning_back_shows_all_of_it(self):
        view = closer.View()
        self.assertFalse(view.turn(-1, (0, 0), self.BASE), "it is all there")
        view.turn(3, (150, 100), self.BASE)
        for _turn in range(4):
            view.turn(-1, (-150, 0), self.BASE)
        self.assertIsNone(view.key)

    def test_the_hand_pulls_it_as_far_as_the_photo_goes(self):
        view = closer.View()
        self.assertFalse(view.pull(30, 30, self.BASE), "all of it is there: nothing to pull")
        view.to(1.0, (0, 0), self.BASE)
        self.assertTrue(view.pull(40, -10, self.BASE))
        self.assertEqual(view.middle, (460, 410))
        view.pull(9000, 9000, self.BASE)
        self.assertEqual(view.middle, (200, 150), "its corner lies in the frame's corner")
        self.assertFalse(view.pull(5, 5, self.BASE))

    def test_a_photo_smaller_than_the_frame_lies_in_its_middle(self):
        view, base = closer.View(), ((0, 0, 300, 100), (300, 100), (400, 300), (0, 0, 300, 100))
        view.turn(1, (90, 40), base)
        self.assertEqual(view.middle[1], 50)

    def test_a_turn_of_the_wheel(self):
        self.assertEqual([closer.turns(120, "win32"), closer.turns(-240, "win32"), closer.turns(30, "win32")], [1, -2, 0.25])
        self.assertEqual([closer.turns(1, "darwin"), closer.turns(-9, "darwin"), closer.turns(120, "darwin")], [0.25, -1, 1])


class ThePictures(unittest.TestCase):
    SIZE = 4000, 3000  # more than a review keeps of a photo at its own size

    @classmethod
    def setUpClass(cls):
        cls.photo = photo(cls.SIZE)
        cls.layer = result(cls.SIZE, (200, 200, 2900, 2800))
        found = service.Service._review_from((cls.photo.convert("RGBA"), (0, 0)), (0, 0), None, [cls.layer])
        cls.review, cls.whole = found, found.whole.open()

    def test_they_come_from_the_full_photo_and_not_from_the_small_one_that_is_shown(self):
        self.assertFalse(self.review.complete)
        self.assertEqual(self.review.limit, (0, 0, *self.SIZE))
        shown = closer.picture(self.review, None, (2990.0, 2200.0, 1.0), (200, 100), whole=self.whole)
        off = ImageChops.difference(shown, self.photo.crop((2890, 2150, 3090, 2250)))
        self.assertLess(max(ImageStat.Stat(off).mean), 2.0)
        without = closer.picture(self.review, None, (2990.0, 2200.0, 1.0), (200, 100))
        self.assertGreater(max(ImageStat.Stat(ImageChops.difference(without, self.photo.crop((2890, 2150, 3090, 2250)))).mean), 4.0)

    def test_where_nothing_was_changed_both_are_the_same(self):
        for key in ((2900.0, 1200.0, 2.0), (2900.3, 1200.7, 1.6)):
            with self.subTest(key):
                before, after = (closer.picture(self.review, layer, key, (200, 100), whole=self.whole) for layer in (None, self.layer))
                edge = round((2900 - key[0]) * key[2]) + 100
                self.assertIsNone(ImageChops.difference(before.crop((edge + 2, 0, 200, 100)), after.crop((edge + 2, 0, 200, 100))).getbbox())
                self.assertEqual(after.getpixel((edge - 6, 50)), (255, 0, 0))

    def test_a_small_photo_is_kept_as_it_is(self):
        small = photo((900, 600))
        found = service.Service._review_from((small.convert("RGBA"), (0, 0)), (0, 0), None, [result((900, 600), (400, 250, 480, 330))])
        self.assertTrue(found.complete)
        self.assertIsNone(found.whole, "nothing to pack")
        self.assertIsNone(ImageChops.difference(closer.picture(found, None, (450.0, 300.0, 1.0), (200, 100)), small.crop((350, 250, 550, 350))).getbbox())

    def test_after_an_expand_it_lies_in_the_larger_picture(self):
        kept = spot.Whole(Image.new("RGBA", (40, 30), (200, 0, 0, 255)), (10, 5), (60, 40)).open()
        self.assertEqual((kept.box, kept.image.size), ((0, 0, 60, 40), (60, 40)))
        self.assertEqual(kept.image.getpixel((2, 2)), spot.GREY)
        self.assertGreater(kept.image.getpixel((30, 20))[0], 190)

    def test_a_photo_that_cannot_be_packed_costs_no_result(self):
        with patch.object(Image.Image, "save", side_effect=OSError("too large")):
            self.assertIsNone(spot.Whole(Image.new("RGB", (40, 30)), (0, 0), (40, 30)).open())

    def test_the_line_lies_just_outside_what_changed(self):
        plain, cover = Image.new("RGB", (60, 40), (90, 90, 90)), Image.new("L", (60, 40), 0)
        cover.paste(255, (20, 10, 40, 30))
        drawn = closer.outline(plain, cover, 1, "#ffffff", "#000000")
        self.assertEqual([drawn.getpixel((x, 20)) for x in (17, 18, 19, 20, 30)], [(90,) * 3, (0,) * 3, (255,) * 3, (90,) * 3, (90,) * 3])
        for nothing in (Image.new("L", (60, 40), 0), Image.new("L", (60, 40), 255)):
            self.assertIs(closer.outline(plain, nothing, 1, "#ffffff", "#000000"), plain)


class OnTheCard(unittest.TestCase):
    """The card, on the fixture of the results' card."""

    def setUp(self):
        self.fixture = fixture = cards.ReviewTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.ws, self.bar, self.service = fixture.ws, fixture.bar, fixture.service
        self.bar._save_prefs = Mock()

    def compare(self, **review):
        self.fixture.use_review(**review)
        card = self.fixture.make_card()
        refresh = canvas_results.compare(card)
        self.surface = self.fixture.surface(card)
        self.addCleanup(card.cleanup)
        self.painted = []
        self.fixture.run_callback()
        self.point = 0, 0
        self.surface.winfo_pointerx = lambda: self.surface.winfo_rootx() + self.point[0]
        self.surface.winfo_pointery = lambda: self.surface.winfo_rooty() + self.point[1]
        return card, refresh

    def send(self, sequence, **event):
        """The card's own answer to an event: a window out of sight gets none."""
        name = self.surface.bind(sequence).split("[", 1)[1].split()[0]
        self.surface.tk.call(name, *(str(event.get(part, 0)) for part in
                             ("serial", "num", "focus", "height", "keycode", "state", "time", "width", "x", "y", "char", "sendevent",
                              "keysym", "keysym_num", "type", "widget", "rootx", "rooty")), str(event.get("delta", 0)))

    def drain(self):
        while True:
            try:
                fn, args = self.fixture.callbacks.get(timeout=0.4)
            except cards.queue.Empty:
                return
            fn(*args)

    def test_the_wheel_comes_closer_in_both_pictures_and_a_double_click_shows_all_again(self):
        self.fixture.use_review(size=(1536, 1024), square=(200, 200, 1200, 900))
        card, _refresh = self.compare(size=(1536, 1024), square=(200, 200, 1200, 900))
        self.assertIn(canvas_results.COME_CLOSER, self.fixture.caption(card))
        self.point = 60, 60
        for _turn in range(8):
            self.send("<MouseWheel>", delta=120)
        self.drain()
        caption = self.fixture.caption(card)
        self.assertRegex(caption, r"^Original  /  Result 1 · [12]\d\d% · ")
        self.assertIn(canvas_results.SHOWS_ALL, caption)
        self.assertEqual([self.surface.type(i) for i in self.surface.find_all()], ["image", "image"])
        # Another result is looked at in the same place.
        self.fixture.pick(1)
        _refresh()
        self.drain()
        self.assertRegex(self.fixture.caption(card), r"^Original  /  Result 2 · [12]\d\d% · ")
        self.send("<Double-Button-1>")
        self.drain()
        self.assertIn(canvas_results.COME_CLOSER, self.fixture.caption(card))

    def test_the_hand_moves_both(self):
        card, _refresh = self.compare(size=(1536, 1024), square=(200, 200, 1200, 900))
        with patch.object(closer, "picture", side_effect=closer.picture) as made:
            self.send("<Double-Button-1>")
            self.drain()
            before = {call.args[2] for call in made.call_args_list}
            made.reset_mock()
            self.send("<ButtonPress-1>", x=100, y=100)
            self.send("<B1-Motion>", x=80, y=90)
            self.drain()
        self.assertEqual(len(before), 1, "both show the same place")
        (x, y, scale), (x1, y1, scale1) = before.pop(), made.call_args_list[-1].args[2]
        self.assertEqual((scale, x1 - x, y1 - y), (scale1, 20 / scale, 10 / scale))
        self.assertEqual({call.args[2] for call in made.call_args_list}, {(x1, y1, scale1)})
        self.assertIn("100%", self.fixture.caption(card))

    def before(self, card):
        """What can stand at the left, in the words of the buttons, and the chosen one."""
        buttons = [w for w in cards.every(card.body) if isinstance(w, tk.Button) and w["text"] in (canvas_results.ORIGINAL, canvas_results.STEP, "1", "2", "3")]
        return [b["text"] for b in buttons], next(b["text"] for b in buttons if b["bg"] == cw.ACTIVE), {b["text"]: b for b in buttons}

    def later(self, **more):
        """Compare after a second change of the same photo: what the run has read is not the photo as it was."""
        self.fixture.use_review()
        first = Image.new("RGB", self.service.review.canvas, (0, 200, 0))
        self.first = Mock(return_value=first)
        review = replace(self.service.review, later=True, first=self.first, **more)
        with patch.object(self.fixture, "use_review", lambda **_kw: setattr(self.service, "review", review)):
            return self.compare()

    def green(self, slot):
        """Whether the picture in this column is the photo as it was at first."""
        shown = self.surface.itemcget(self.surface.find_all()[slot], "image")
        return tuple(self.surface.tk.call(shown, "get", 9, 9)) == (0, 200, 0)

    def test_the_original_is_the_photo_before_all_changes(self):
        """"It says Original, but that is not my original! That is the one with the invented car." Three of twelve said so."""
        card, _refresh = self.later()
        texts, chosen, buttons = self.before(card)
        self.assertEqual((texts, chosen), (["Original", "Before this step", "2", "3"], "Original"))
        self.assertRegex(self.fixture.caption(card), "^Original  /  Result 1")
        self.assertEqual((self.green(0), self.green(1)), (True, False))
        with patch.object(spot.Review, "picture", autospec=True, side_effect=spot.Review.picture) as made:
            buttons["Before this step"].invoke()
            self.drain()
        self.assertNotIn((0, 0, *self.service.review.canvas), [call.args[2] for call in made.call_args_list], "the changed place, larger")
        self.assertRegex(self.fixture.caption(card), "^Before this step  /  Result 1")
        self.assertEqual((self.green(0), self.before(card)[1]), (False, "Before this step"))
        self.first.assert_called_once_with()
        card.cleanup()
        self.assertEqual(self.before(self.later()[0])[1], "Before this step", "as they have left it")

    def test_with_hold_the_right_one_is_the_same_as_the_left(self):
        card, refresh = self.later()
        self.ws._hold_original = True
        refresh()
        self.assertEqual((self.green(0), self.green(1)), (True, True))
        self.assertIn("Original  /  Original", self.fixture.caption(card))

    def test_where_its_file_cannot_show_it_nobody_calls_the_step_before_the_original(self):
        for first in (None, Mock(side_effect=OSError("moved")), Mock(return_value=Image.new("RGB", (5, 5)))):
            with self.subTest(first=first):
                self.fixture.use_review()
                review = replace(self.service.review, later=True, first=first)
                with patch.object(self.fixture, "use_review", lambda review=review, **_kw: setattr(self.service, "review", review)):
                    card, _refresh = self.compare()
                self.assertRegex(self.fixture.caption(card), "^Before this step  /  Result 1")
                card.cleanup()

    def test_what_changed_is_marked_when_one_wants_it(self):
        card, _refresh = self.compare()
        tick = next(w for w in cards.every(card.body) if isinstance(w, tk.Checkbutton))
        self.assertEqual(tick["text"], canvas_results.CHANGED)
        with patch.object(closer, "outline", side_effect=closer.outline) as line:
            _refresh()
            line.assert_not_called()  # off at first
            tick.invoke()
            self.assertIs(self.bar.prefs[canvas_results.SHOW_CHANGED], True)
            self.bar._save_prefs.assert_called_once_with()
            self.drain()
            self.assertEqual(line.call_count, 2, "on both pictures")
            shown, cover = line.call_args_list[0].args[:2]
        self.assertEqual(cover.size, shown.size)
        box = cover.getbbox()
        self.assertEqual((box[2] - box[0], box[3] - box[1]), (80, 80), "what its mask lets through, not all of its layer")
        self.assertNotIn(canvas_results.CHANGES_ALL, self.fixture.caption(card))

    def test_a_result_that_changes_all_of_it_says_so(self):
        self.bar.prefs[canvas_results.SHOW_CHANGED] = True  # as it was left
        card, _refresh = self.compare(square=(0, 0, 900, 600))
        self.assertIn(canvas_results.CHANGES_ALL, self.fixture.caption(card))

    # + More ---------------------------------------------------------------------------------------------------------------

    def after_more(self, *, shown=0, pointer=(5, 5), now=None, over=None, record=True):
        """The card as it is made anew after a run of + More: what has been shown by itself, or None."""
        canvas_results.results(self.fixture.card)
        if record:
            self.ws.more_from = 12, 0, pointer
        self.fixture.pick(shown)
        self.fixture.append(3)
        card = self.fixture.make_card()
        card.point, card.settle = (0, 0), Mock()
        canvas_results.results(card)
        made = card.results
        made.card.body.winfo_pointerxy = lambda: now or pointer
        made.card.body.winfo_containing = lambda _x, _y: over(made) if over else None
        made.keep_button.winfo_viewable = lambda: True
        keep, waits = made.keep_button, str(made.keep_button["state"])
        self.service.show_variation.reset_mock()
        made._show_fresh()
        if not made.pending:
            self.service.show_variation.assert_not_called()
            return None, made
        self.assertEqual(waits, "disabled", "nobody keeps the old one while the new one is on its way")
        self.assertEqual(str(keep["state"]), "disabled")
        self.fixture.run_callback()
        card.settle.assert_called_once_with(canvas_results.REST)
        return self.service.show_variation.call_args.args[0], made

    def test_more_shows_the_first_new_one(self):
        place, made = self.after_more()
        self.assertEqual(place, 3)
        made.refresh()
        self.assertEqual((made.keep_button["text"], str(made.keep_button["state"])), ("Keep only 4", "normal"))
        self.assertEqual(made.position["text"], "4 of 6")

    def test_all_the_new_ones_are_in_sight(self):
        """Two and two more: 4 was behind the arrow, beside 1, 2 and 3. All of a run are seen at once now, up to five."""
        del self.service.layers[2:], self.service.state.variations[2:]
        canvas_results.results(self.fixture.card)
        self.fixture.append(2)
        card = self.fixture.make_card()
        card.point, card.settle = None, Mock()
        canvas_results.results(card)
        made = card.results
        self.addCleanup(card.cleanup)

        def numbers():
            return [w.itemcget(w.find_all()[2], "text") for w in made.strip.winfo_children() if isinstance(w, tk.Canvas)]

        self.assertEqual(numbers(), ["1", "2", "3", "4"])
        self.fixture.pick(2)
        made.refresh()
        self.assertEqual(numbers(), ["1", "2", "3", "4"], "and they stay so when the first of them is shown")

    def test_not_when_another_result_was_shown_meanwhile(self):
        self.assertIsNone(self.after_more(shown=1)[0])

    def test_not_under_a_hand_that_has_come_to_the_buttons(self):
        for over in (lambda made: made.keep_button, lambda made: made.strip.winfo_children()[0], lambda made: made.discard):
            with self.subTest():
                self.doCleanups()
                self.setUp()
                place, made = self.after_more(now=(300, 90), over=over)
                self.assertIsNone(place)
                made.refresh()
                self.assertEqual((made.keep_button["text"], str(made.keep_button["state"])), ("Keep only 1", "normal"))

    def test_a_pointer_that_has_not_moved_is_no_hand(self):
        self.assertEqual(self.after_more(over=lambda made: made.all)[0], 3)
        self.doCleanups()
        self.setUp()
        self.assertEqual(self.after_more(now=(300, 90), over=lambda made: made.title)[0], 3, "beside the buttons")

    def test_who_does_something_first_is_not_led_away(self):
        canvas_results.results(self.fixture.card)
        self.ws.more_from = 12, 0, (5, 5)
        self.fixture.append(3)
        card = self.fixture.make_card()
        card.point, card.settle = (0, 0), Mock()
        canvas_results.results(card)
        made = card.results
        self.assertEqual(made.fresh, 3)
        made.step(1)
        self.fixture.run_callback()
        self.assertIsNone(made.fresh)
        self.assertEqual(self.service.show_variation.call_args.args, (1,))
        made._show_fresh()
        self.assertFalse(made.pending)

    def test_it_waits_until_the_card_can_be_seen(self):
        canvas_results.results(self.fixture.card)
        self.fixture.append(1)
        card = self.fixture.make_card()
        card.point, card.settle = None, Mock()
        canvas_results.results(card)
        card.results._show_fresh()
        self.assertEqual((card.results.fresh, card.results.pending), (3, False))
        self.assertIsNotNone(card.results.leads)
        card.cleanup()
        self.assertIsNone(card.results.leads, "and its timer goes with the card")

    # the notes ------------------------------------------------------------------------------------------------------------

    def said(self, made):
        """What the line under the results says, the first note and the ones behind it."""
        told = made.line.told
        return [] if told is None else [told["text"], *(text for text, _level in told.get("more", ()))]

    def test_a_failed_more_hides_the_notes_only_as_long_as_it_is_read(self):
        """The × of what went wrong took away the notes too, which nobody had seen yet."""
        self.service.state.notes = [("Result 1 takes out only the thin line. The other takes all you painted over.", "which")]
        failed = {"text": "The engine stopped.", "level": "fail"}
        self.ws.told, self.ws.told_here = failed, lambda: self.ws.told
        self.ws.dismiss = lambda: setattr(self.ws, "told", None)
        made = canvas_results.results(self.fixture.card).__self__
        self.assertEqual(self.said(made), ["The engine stopped."])
        made.close_line()
        self.assertEqual(self.said(made), [self.service.state.notes[0][0]])
        self.service.notes_read.assert_not_called()
        made.close_line()
        self.assertEqual(self.said(made), [])
        self.service.notes_read.assert_called_once_with()

    def line(self, *notes, layers=()):
        self.service.layers = list(layers)
        made, body = [], tk.Frame(self.fixture.root, bg=cw.BG)
        line = canvas_say.Line(body, SimpleNamespace(bar=self.bar, width=900, sync=Mock()), panels=False,
                               local=dict.fromkeys(("shadow", "reflection", "both"), lambda: made.append(True)))
        first, *rest = canvas_say.ordered(notes)
        line.show(canvas_say.told(first[0], level=first[1], more=rest, actions=canvas_say.answers(first[0], layers)))
        return line, made

    def test_the_button_beside_a_shadow_that_went_too(self):
        gone = SimpleNamespace(cast="shadow", spared=False)
        line, made = self.line((cast.notice("shadow"), "done"), layers=[gone])
        button = line.buttons["shadow"]
        self.assertEqual(button["text"].strip(), "Keep its shadow")
        self.assertEqual(cards.ui.tip_of(button), howto.hint("do.shadow"))
        button.invoke()
        self.assertEqual(made, [True])
        line, _made = self.line((cast.notice("shadow"), "done"), layers=[gone, SimpleNamespace(cast="", spared=True)])
        self.assertNotIn("shadow", line.buttons, "one of them has it")

    def test_it_is_there_too_when_the_note_is_not_the_first(self):
        gone = SimpleNamespace(cast="shadow and reflection", spared=False)
        line, made = self.line(("Result 2 is a new picture, not your photo.", "which"), (cast.notice(gone.cast), "done"), layers=[gone])
        more = line.buttons["more"]
        self.assertEqual(more["text"].strip(), "1 more note")
        more.invoke()
        button = next(w for w in cards.every(line.listing) if isinstance(w, tk.Button))
        self.assertEqual(button["text"].strip(), "Keep shadow and reflection")
        button.invoke()
        self.assertEqual(made, [True])


class TheNotes(unittest.TestCase):
    def test_which_result_is_which_comes_first(self):
        notes = [("how", "info"), ("done", "done"), ("careful", "warn"), ("which", "which"), ("failed", "fail")]
        self.assertEqual([level for _text, level in canvas_say.ordered(notes)], ["fail", "which", "warn", "done", "info"])
        self.assertEqual([canvas_say.more_notes(n) for n in (1, 2)], ["1 more note", "2 more notes"])

    def test_a_thin_line_has_neither_an_edge_nor_a_shadow_to_speak_of(self):
        """"Its edge was removed too. If a shadow is left, paint over it too" stood over a face, and what mattered behind "1 more"."""
        lines.RemovalTests.setUpClass()
        case = lines.RemovalTests()

        def rim(svc):
            def take(*_a, **_k):
                svc._cast_words = service.FOOT_WORDS
            return take

        real = service.Service._remove

        def with_an_edge(svc, *args, **kw):
            svc._take_rim_along = rim(svc)
            return real(svc, *args, **kw)

        with patch.object(service.Service, "_remove", with_an_edge):
            svc, _image, _made, _taken = case.job(removal_plan.AUTO_REMOVAL, case.found(False))
            self.assertEqual(svc.state.notes, [(service.LINE_OR_ALL(1, 2), "which")])
            svc, _image, _made, _taken = case.job(removal_plan.AUTO_REMOVAL, None)
            self.assertEqual(svc.state.notes, [(cast.notice(service.FOOT_WORDS), "done")], "and of everything else it does say it")

    def removed(self, words, **asked):
        """A removal that took ``words`` along: its notes and its results."""
        lines.RemovalTests.setUpClass()
        case, real = lines.RemovalTests(), service.Service._remove

        def looked(svc, *args, **kw):
            def take(*_a, shadows=True, **_k):
                if shadows:
                    svc._cast_words, svc._cast_looked = words, "found"
            svc._take_cast_along = Mock(side_effect=take)
            return real(svc, *args, **kw)

        with patch.object(service.Service, "_remove", looked):
            svc, _image, made, _taken = case.job(ROREM_ID, asked.pop("line", None), more=bool(asked.get("layers")), **asked)
        return svc, made

    def test_the_results_know_what_went_with_the_thing(self):
        svc, made = self.removed("shadow")
        self.assertEqual(([layer.cast for layer in made], cast.along(made)), (["shadow"], "shadow"))
        self.assertEqual(svc.state.notes, [("Its shadow was removed too.", "done")])

    def test_one_that_leaves_the_shadow_in(self):
        waiting = [PCLayer(1, "Object Removal", Rect(0, 0, 1, 1), b"", label="RORem", cast="shadow")]
        svc, made = self.removed("shadow", cast=False, spared="shadow", layers=waiting)
        self.assertEqual([call.kwargs for call in svc._take_cast_along.call_args_list], [{"shadows": False}], "only what the brush missed")
        svc._take_rim_along.assert_not_called()
        self.assertTrue(made[0].spared)
        self.assertEqual(svc.state.notes, [("Result 2 keeps the shadow.", "which")])
        self.assertEqual(cast.along([*waiting, *made]), "", "then nobody has to ask for it")
        svc, made = self.removed("shadow", cast=False, spared="<b>anything a page sends</b>", layers=waiting)
        self.assertEqual((svc.state.notes, made[0].spared), ([], False))

    def test_a_cable_whose_shadow_went_too(self):
        found = scratch.Line(Image.new("L", lines.PHOTO, 0), True, True, 1, 3.0, light=False)
        found.mask.paste(255, (100, 100, 400, 104))
        svc, _made = self.removed("shadow", line=found)
        self.assertEqual(svc.state.notes, [(service.LINE_AND.format("shadow"), "which")])

    def test_what_may_be_something_new_is_named_by_its_number(self):
        svc = service.Service.__new__(service.Service)
        svc.layers, svc.beginner_ = [], False
        self.assertEqual(service.NEW_THING(3), "Result 3 may show something new in its place.")
        lines.RemovalTests.setUpClass()
        case = lines.RemovalTests()
        with patch("roodini_photocraft.removal_check.RemovalChecks.replacements", return_value={0}), \
                patch("roodini_photocraft.removal_check.RemovalChecks.preferred_order", side_effect=lambda kept, *_a, **_k: kept), \
                patch("roodini_photocraft.removal_check.RemovalChecks.object_remains", return_value=False):
            svc, _image, made, _taken = case.job(removal_plan.AUTO_REMOVAL, None)
        self.assertEqual([note for note in svc.state.notes if note[1] == "warn"], [(service.NEW_THING(len(made)), "warn")])

    def test_no_note_sends_anybody_to_a_box_that_is_not_there(self):
        notes = [cast.notice(words) for words in ("shadow", "shadow and reflection", service.FOOT_WORDS, service.RIM_WORDS)]
        for text in (*notes, cast.NOT_FOUND, cast.CLOUD_NO_SHADOW, cast.BUSY, service.SOME_LEFT, service.PART_APART, service.LINE_ONLY, service.NOT_RIGHT_SHADOW,
                     service.LETTERING_NOTE, cloud_jobs.REMAINS):
            self.assertNotIn(cast.OPTION, text)
            self.assertNotRegex(text, "[Ee]dge was|contact|selection|object|paint over it")

    def beside(self, looked, *, not_right=False):
        """The notes where a little beside the paint went too, by how the look for the thing's shadow ended."""
        lines.RemovalTests.setUpClass()
        case, real = lines.RemovalTests(), service.Service._remove

        def looking(svc, *args, **kw):
            svc._take_cast_along = lambda *_a, **_k: setattr(svc, "_cast_looked", looked)
            svc._take_rim_along = lambda *_a, **_k: setattr(svc, "_cast_words", service.RIM_WORDS)
            if not_right:
                svc._noted(service.NOT_RIGHT, "done")
            return real(svc, *args, **kw)

        with patch.object(service.Service, "_remove", looking):
            return canvas_say.ordered(case.job(ROREM_ID, None)[0].state.notes)

    def test_nobody_is_sent_to_look_for_the_shadow_of_a_sticker(self):
        """"If you still see its shadow…" stood under an orange painted on a mug and under a patch of a napkin."""
        for looked in ("covered", "whole", ""):
            with self.subTest(looked):
                self.assertEqual(self.beside(looked), [])
        # What Roodini has no name for may have more to it than was painted (half a mast): what to do then, and nothing of a shadow.
        self.assertEqual(self.beside("unnamed"), [(cast.A_PART_LEFT, "info")])
        # A thing whose shadow was looked for and not found may have one all the same (the mug): that is there, and quiet.
        self.assertEqual(self.beside("none"), [(cast.NOT_FOUND, "info")])
        self.assertEqual(self.beside("unnamed", not_right=True), [(service.NOT_RIGHT, "done")])
        self.assertEqual(self.beside("none", not_right=True), [(service.NOT_RIGHT_SHADOW, "done")])

    def test_a_paid_service_that_was_no_help_is_named(self):
        """"The cloud result left the selection unfilled": which cloud, and what is that?"""
        photo_ = photo((800, 600)).convert("RGBA")
        paint = Image.new("L", photo_.size, 0)
        paint.paste(255, (200, 150, 600, 450))
        other = Image.effect_noise(photo_.size, 90).convert("RGB")
        for made_, kind, remains, sentence in ((photo_, cloud_jobs._Session, False, "did not fill the marked area"),
                                               (other, cloud_jobs._Session, True, "left part of it in the photo"),
                                               (other, cloud_jobs._ManualSession, True, "")):
            svc, session = Mock(_job_app=None), Mock(spec=kind)
            svc.bridge._snapshot.return_value = photo_, paint
            session.attempt.return_value = made_, "fal.ai", "a model"
            with self.subTest(sentence), patch.object(cloud_jobs, "_ready", return_value=session), \
                    patch("roodini_photocraft.removal_check.RemovalChecks") as checks:
                checks.return_value.object_remains.return_value = remains
                checks.return_value.guide_left.return_value = False
                made = cloud_jobs.fill(svc, Mock(), PCImage(svc.bridge, "photo", 0), {}, -1, 1, removing=True)
                if sentence:
                    self.assertIsNone(made)
                    svc._notice.assert_called_once_with(f"fal.ai, a paid service, {sentence}, so its result is not shown. "
                                                        "Automatic used the AI on this computer instead.")
                else:
                    self.assertEqual(len(made), 1)
                    svc._noted.assert_called_once_with(cloud_jobs.REMAINS, "warn")


class AcrossMore(after.Rig):
    """What the notes say is true of the card as it is after + More, and what was said before is not lost."""

    BUSY = cast.BUSY, "warn"

    def setUp(self):
        super().setUp()
        self.svc, self.pc = self.made(params={**after.results.REMOVAL, "variations": 2})
        self.svc._beginning, self.svc._take_rim_along = threading.Lock(), Mock()
        self.svc.app_for, self.svc.tester, self.svc.setup = lambda _mode: self.svc.app, None, None

    def waiting(self, *lines_, notes=()):
        """The results that wait: whether each took only the line."""
        svc = self.svc
        for layer, line in zip(svc.layers, lines_, strict=True):
            layer.line = line
        svc.state.notes, svc.state.notices = [], []
        svc._tell_apart(svc.layers, lines=True)
        for text, level in notes:
            svc._noted(text, level)

    def more(self, line=False, *, during=lambda svc: None, state="done", **asked):
        """+ More, from the press to the end; ``line``: it takes the thin line alone."""
        svc = self.svc

        def take_line(image, _how, _more, _all_painted=None):
            during(svc)
            image.line = SimpleNamespace(light=True) if line else None
            return line

        with patch("roodini_photocraft.service.threading.Thread") as thread, patch.object(svc, "_take_line", take_line, create=True):
            params = {**after.ONE, **asked}
            with patch("roodini_photocraft.service.engine_link.for_app", return_value=None):
                svc._start("fill", params)
            job, args = thread.call_args.kwargs["target"], thread.call_args.kwargs["args"]
            job(*args)
        svc._thread = None  # it has ended
        self.assertEqual(svc.state.state, state, svc.state.message)
        return [text for text, _level in canvas_say.ordered(svc.state.notes)]

    def test_which_result_took_only_the_line(self):
        """After + More the card said "Only the thin line under your brush was taken out", with one on it that had taken it all."""
        self.waiting(True, False, notes=[self.BUSY])
        self.assertEqual(self.more(line=True),
                         ["Results 1 and 3 take out only the thin line. The other takes all you painted over.", self.BUSY[0]])
        self.assertEqual(self.more(), ["Results 1 and 3 take out only the thin line. The others take all you painted over.", self.BUSY[0]])

    def test_and_when_all_that_was_painted_goes_afterwards(self):
        self.waiting(True, True)
        self.assertEqual([text for text, _level in self.svc.state.notes], [service.LINE_ONLY])
        self.assertEqual(self.more(line=True), [service.LINE_ONLY])
        self.assertEqual(self.more(allPainted=True), ["Results 1, 2 and 3 take out only the thin line. The other takes all you painted over."])

    def test_when_nothing_came_of_it_everything_is_as_it_was(self):
        self.waiting(True, False, notes=[self.BUSY])
        before = list(self.svc.state.notes)

        def fails(svc):
            svc._noted("of a run that failed", "info")
            raise RuntimeError("no")

        self.more(during=fails, state="error")
        self.assertEqual(self.svc.state.notes, before)
        self.assertEqual(self.more(line=True)[0], "Results 1 and 3 take out only the thin line. The other takes all you painted over.")

    def test_what_was_closed_is_not_said_again(self):
        self.waiting(False, False, notes=[self.BUSY])
        self.svc.notes_read()
        self.assertEqual(self.more(), [])

    def test_a_note_that_was_true_only_then_goes(self):
        self.waiting(False, False, notes=[(setup_words.WITHOUT_AI.format(soon="about 4 minutes"), "which"), (setup_words.SHADOW, "info"), self.BUSY])
        self.assertEqual(self.more(), [self.BUSY[0]], "the AI is here by now, or the time is another")

    def test_the_numbers_follow_the_results(self):
        self.waiting(True, False)
        self.assertEqual(self.more(cast=False, spared="shadow")[1], "Result 3 keeps the shadow.")
        self.pc.run("layer.delete", layer=self.svc.layers[1].id)
        self.svc._follow_now()
        said = "Result 1 takes out only the thin line. The other takes all you painted over.", "Result 2 keeps the shadow."
        self.assertEqual([text for text, _level in self.svc.state.notes], [*said])
        self.svc.show_variation(0)
        self.svc.keep("selected")
        self.svc.bring_back()
        self.assertEqual([text for text, _level in self.svc.state.notes], ["Result 1 keeps the shadow."])

    def test_the_line_about_what_is_missing_is_said_once(self):
        self.waiting(False, False)
        for number, layer in enumerate(self.svc.layers, 1):
            layer.found = added.Found("plant", number == 2, False, False)
        look = added.Look(self.svc, self.svc.image, added.Wish("plant", False, "plant"))
        look._say([])
        self.assertEqual([text for text, _level in self.svc.state.notes], ["The plant is missing in result 2."])
        self.assertEqual(self.more(), ["The plant is missing in result 2."], "a run that did not look")
        fill = self.svc.app.generative_fill

        def looked_at(*args, **kw):
            made = fill(*args, **kw)
            made[0].found = added.Found("plant", True, False, False)
            look._say(made)
            return made

        self.svc.app.generative_fill = looked_at
        self.assertEqual(self.more(), ["The plant is missing in results 2 and 4."])
        self.assertEqual(self.svc._added_said[1], "The plant is missing in results 2 and 4.")


class AnotherWithTheShadow(unittest.TestCase):
    """Keep its shadow, on the note and in the menu of + More."""

    def workspace(self, layers, shown=0):
        service_ = Mock(layers=layers, _choice_kind="fill")
        service_.busy.return_value = False
        service_.made_on.return_value = None
        service_.app_for.return_value.settings.remote_fibo = True
        service_.state.snapshot.return_value = {"shown": shown, "variationSet": 7}
        bar = SimpleNamespace(service=service_, _model_ids={"RORem": ROREM_ID, "Banana": "cloud:banana"}, remove_cast=Mock(get=lambda: True),
                              refresher=SimpleNamespace(get=dict), _say=Mock(), root=Mock(winfo_pointerxy=lambda: (3, 4)),
                              watcher=SimpleNamespace(snapshot=lambda: {"connected": True, "documentKey": "a", "selection": [1, 1, 2, 2]}))
        ws = SimpleNamespace(bar=bar, active=True, pending=False, mode="remove", document_key="a", notice=Mock(), sync=Mock())
        ws.add_repair = lambda method, **more: canvas_submit.add_repair(ws, method, **more)
        return ws

    def test_it_is_made_as_the_one_that_is_shown(self):
        ws = self.workspace([PCLayer(1, "", Rect(0, 0, 1, 1), b"", label="RORem", cast="shadow")])
        canvas_dropdown.keep_shadow(ws)
        sent = ws.bar.service.start.call_args.args[1]
        self.assertEqual((sent["removal"], sent["cast"], sent["spared"]), (ROREM_ID, False, "shadow"))
        self.assertEqual(ws.more_from, (7, 0, (3, 4)), "and it is shown when it comes")

    def test_not_where_there_was_none(self):
        for layers in ([], [PCLayer(1, "", Rect(0, 0, 1, 1), b"", label="RORem")]):
            ws = self.workspace(layers)
            canvas_dropdown.keep_shadow(ws)
            ws.bar.service.start.assert_not_called()

    def test_every_button_has_a_name_and_a_hint(self):
        for words in ("shadow", "reflection", "shadow and reflection", "shadow or reflection"):
            key = cast.keeps(words)
            self.assertIn(key, outcome.ACTIONS)
            self.assertIn(canvas_say.ABOUT.get(key, "do." + key), howto.HINTS)


if __name__ == "__main__":
    unittest.main()
