# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57, the fourth round of beginners in Edit: the words, and what is selected. Each test is one of their moments."""

import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT.parent / "gimp-roodini")]

import test_after_keep as keeps  # noqa: E402
import test_auto_edit as automatic  # noqa: E402
import test_r2_soft as soft  # noqa: E402
import test_v53_bar as slim  # noqa: E402
import test_v53_contract as contract  # noqa: E402
import test_v57_seams_keys as seams  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_card,
    canvas_select_bar,
    canvas_start,
    canvas_tools,
    edit_plan,
    marked,
    meant,
    my_photo,
    point_at,
    recolor,
    ui,
    writing,
)
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft.after_keep import Saved  # noqa: E402
from roodini_photocraft.bridge import PCImage, PCLayer  # noqa: E402
from roodini_photocraft.edit_plan import AUTO_EDIT  # noqa: E402
from roodini_photocraft.howto import hint  # noqa: E402
from roodini_photocraft.pick_queue import Told  # noqa: E402
from roodini_photocraft.selection_advice import picture_key  # noqa: E402
from roodini_photocraft.selection_cache import Cut  # noqa: E402
from roodini_photocraft.service import Service  # noqa: E402

unseen = unittest.skipIf(sys.platform == "darwin", "a window without a title cannot have the keyboard there, so there is no field that nobody sees")


class TheBoxThatWent(seams.Walk):
    """He clicked into Your next change, and before he typed the results' card stood in its place: the box was empty, and the eraser was in
    his hand."""

    def setUp(self):
        super().setUp()
        self.now = 1000.0
        self.stub(patch.object(writing.time, "monotonic", side_effect=lambda: self.now))
        self.ws.navigate("fill")
        self.ws.drafts["fill"].set("put cool sunglasses on the cat")
        self.state(**slim.OTHER)
        self.assertEqual(self.ws.main.name, "progress")
        self.box = self.ws.main.field

    def click_into_it(self):
        self.box.focus_set()
        self.sync()

    def come(self, count=3):
        """The results are there."""
        self.service.state.snapshot.return_value = {**slim.IDLE, **slim.OTHER, "previewSeq": 0}
        contract.canvas.CanvasTests._waiting_results(self.fixture)
        self.service.layers = self.service.layers[:1] * count
        self.service.state.snapshot.return_value.update(variations=["Edit"] * count)
        self.service.busy.return_value = False
        self.sync()
        return self.ws.main.name

    def wait(self, seconds):
        for _ in range(round(seconds * 10)):
            self.now += 0.1
            self.sync()
        return self.ws.main.name

    def shown(self, kind):
        return [part["text"] for part in contract.widgets(self.ws.main.body, kind) if part.winfo_manager()]

    def test_they_wait_for_him_and_the_card_says_so(self):
        self.click_into_it()
        self.assertEqual(self.come(), "progress")
        self.assertIs(self.keyboard(), self.box)
        self.assertIn("Your 3 results are ready", self.shown(tk.Label))
        self.assertEqual(self.shown(tk.Button), ["Show them"])
        self.assertEqual(ui.tip_of(next(b for b in contract.widgets(self.ws.main.body, tk.Button) if b["text"] == "Show them")), hint("job.show"))
        self.assertEqual(self.wait(9), "progress", "he has not begun yet")
        self.box.insert("end", "exploding volcano")
        self.assertEqual(self.wait(4), "progress")
        self.box.insert("end", " behind the cat")
        self.assertEqual(self.wait(4), "progress")
        self.assertEqual(self.wait(2), "results")
        self.assertEqual(self.ws.drafts["fill"].get(), "exploding volcano behind the cat")

    def test_not_for_ever_where_he_writes_nothing(self):
        self.click_into_it()
        self.come()
        self.assertEqual(self.wait(writing.FIRST + 1), "results")

    def test_the_button_and_enter_show_them_at_once(self):
        for how in (lambda: next(b for b in contract.widgets(self.ws.main.body, tk.Button) if b["text"] == "Show them").invoke(),
                    lambda: canvas_tools.run_from_prompt(self.ws)):
            with self.subTest(how):
                self.click_into_it()
                self.box.insert("end", "a volcano")
                self.assertEqual(self.come(), "progress")
                with patch.object(self.ws, "submit") as submit:
                    how()
                submit.assert_not_called()
                self.assertEqual((self.ws.main.name, self.ws.drafts["fill"].get()), ("results", "a volcano"))
                self.doCleanups()
                self.setUp()

    def test_not_for_somebody_who_does_not_write(self):
        self.assertEqual(self.come(), "results")
        self.assertIsNone(self.ws.writing._entry)

    def test_he_has_gone_back_to_the_photo(self):
        self.click_into_it()
        self.come()
        self.lost()
        self.assertEqual(self.wait(0.1), "results")

    def test_a_question_waits_too(self):
        self.click_into_it()
        self.state(**seams.HELD)
        self.assertEqual(self.ws.main.name, "progress")
        self.assertIn("Your result is ready", self.shown(tk.Label))
        self.assertEqual(self.wait(writing.FIRST + 1), "held")

    def test_enter_shows_the_question_as_well(self):
        """The job still counts as running while it asks: Enter said that one has to wait for it."""
        self.click_into_it()
        self.box.insert("end", "a volcano")
        self.state(**seams.HELD)
        self.service.busy.return_value = True
        canvas_tools.run_from_prompt(self.ws)
        self.assertEqual(self.ws.main.name, "held")
        self.assertIsNone(self.ws.toast)

    def test_cancel_of_more_shows_the_earlier_results_at_once(self):
        """The cursor is still in the box after Cancel, and the card said for twenty seconds that results are ready."""
        self.click_into_it()
        for how in (self.ws.cancel_job, lambda: next(b for b in contract.widgets(self.ws.main.body, tk.Button) if "Cancel" in b["text"]).invoke()):
            with self.subTest(how):
                self.service.state.cancel_requested = self.service.state.use_finished = False
                self.state(**slim.OTHER)
                how()
                self.service.cancel.assert_called()
                self.assertEqual(self.come(), "results")
                self.doCleanups()
                self.setUp()
                self.click_into_it()

    def test_a_run_that_goes_on_after_a_dialog_has_its_cancel_again(self):
        self.click_into_it()
        before = self.shown(tk.Button)
        self.state(**seams.HELD)
        self.assertEqual(self.shown(tk.Button), ["Show it"])
        self.state(**slim.OTHER)
        self.assertEqual(self.shown(tk.Button), before)

    @unseen
    def test_the_letters_of_the_next_moment_stay_here(self):
        self.click_into_it()
        self.box.insert("end", "a vol")
        self.come()
        self.assertEqual(self.wait(writing.QUIET + 1), "results")
        entry = self.keyboard()
        self.assertIn(entry.winfo_class(), canvas_card.FIELDS)
        self.assertEqual(entry.winfo_toplevel().attributes("-alpha"), 0.0)
        entry.insert("insert", "cano")
        self.assertEqual(self.ws.drafts["fill"].get(), "a volcano")
        self.now += 1.0
        self.ws.writing._typed(None)
        self.now += 1.0
        self.ws.writing._look()
        self.assertIs(self.keyboard(), entry)
        self.now += 10.0
        self.ws.writing._look()
        self.assertIs(self.keyboard(), entry, "the pointer rests where it was: who begins to type now has not seen the card change")
        self.at = self.at[0] + 40, self.at[1]
        self.ws.writing._look()
        self.assertIsNone(self.keyboard(), "PhotoCraft has it again")
        self.tether.give_back.assert_called()

    def test_an_arrow_key_still_shows_the_next_result(self):
        self.click_into_it()
        self.come()
        self.wait(writing.FIRST + 1)
        self.ws.result_keys._wrote = object()  # he was writing as they came, so the next Enter would keep none
        with patch.object(self.ws.main.results, "step") as step:
            self.assertEqual(self.ws.writing._key(1), "break")
        step.assert_called_once_with(1)
        self.assertEqual(self.ws.result_keys._wrote, (), "Enter keeps the one that he has chosen")
        self.assertIsNone(self.ws.writing._entry)

    def test_stop_and_use_these_does_not_wait_for_the_cursor(self):
        self.click_into_it()
        self.ws.writing.wants_them()
        self.assertEqual(self.come(), "results")

    @unseen
    def test_a_run_that_fails_while_he_writes_leaves_the_cursor_in_the_words(self):
        self.click_into_it()
        self.box.insert("end", "a volcano")
        self.sync()
        self.state(**{**slim.OTHER, "state": "error", "message": "It stopped.", "finished": 2.0})
        self.assertEqual(self.ws.main.name, "fill")
        self.assertIs(self.keyboard(), self.ws.main.field)
        self.assertEqual(self.ws.main.field.get(), "a volcano")

    @unseen
    def test_enter_and_a_letter_after_it(self):
        """The tool's own box goes with the press that starts the run."""
        self.state()
        self.ws.main.field.focus_set()
        words = self.ws.drafts["fill"].get()
        with patch.object(self.ws, "_at_job", return_value=False):
            self.state(**slim.OTHER)
        entry = self.keyboard()
        self.assertIsNotNone(entry)
        entry.insert("insert", "x")
        self.assertEqual((self.ws.drafts["fill"].get(), self.ws.next_words["fill"].get()), (words, ""))

    @unseen
    def test_roodini_goes_out_of_sight(self):
        self.click_into_it()
        self.come()
        self.wait(writing.FIRST + 1)
        self.assertIsNotNone(self.ws.writing._entry)
        self.ws.conceal()
        self.assertIsNone(self.ws.writing._entry)


class SavedAndTriedOn(keeps.Rig):
    """He had saved that very picture, tried two things more and discarded both: "The new version is not saved yet." Did it not save?"""

    def setUp(self):
        super().setUp()
        self.svc, self.pc = self.made(params=keeps.results.EDIT)
        self.svc.keep("selected")
        self.look()
        picture = self.svc.pictures.look(self.pc.call("ui.inspect"))
        self.file = self.svc.last_save = picture.save = Saved("Lake.jpg", tuple(picture.history), picture=picture)

    def look(self):
        self.svc._follow_look(self.pc.call("ui.inspect"))

    def try_one(self):
        self.pc.select(keeps.OTHER)
        self.job(self.svc, "fill", keeps.results.EDIT)
        self.look()
        self.assertTrue(self.file.changed)

    def discard(self):
        self.svc.keep("none")
        self.look()
        return not self.file.changed

    def test_after_each_discard_it_is_saved(self):
        for _ in range(2):
            self.try_one()
            self.assertTrue(self.discard())
        self.pc.select(None, "Deselect")
        self.look()
        self.assertFalse(self.file.changed)
        self.pc._step(self.pc.artist, "Brush")
        self.look()
        self.assertTrue(self.file.changed)

    def test_an_undo_of_the_discard_brings_the_results_back(self):
        self.try_one()
        self.assertTrue(self.discard())
        self.pc.undo()
        self.look()
        self.assertTrue(self.file.changed)

    def test_not_after_a_stroke_before_or_between(self):
        self.try_one()
        self.pc._step(self.pc.artist, "Brush")
        self.assertFalse(self.discard())
        self.setUp()
        self.pc._step(self.pc.artist, "Brush")
        self.try_one()
        self.assertFalse(self.discard())


class TheNumberThatIsLit(soft.CardRig):
    """1 was lit under "Results, at least", and three came."""

    def lit(self):
        return [b["text"] for b in contract.widgets(self.ws.main.body, tk.Button) if b["text"].isdecimal() and b["bg"] == cw.MINT]

    def sent(self):
        self.service.start.reset_mock()
        self.ws.submit()
        params = self.service.start.call_args.args[1]
        return params["variations"], params.get("exactly")

    def setUp(self):
        super().setUp()
        self.bar.prefs.pop("variationsChosen", None)
        self.bar.count_chosen = False
        self.bar.variations.set(1)

    def test_it_lights_what_automatic_makes(self):
        self.open("fill", "make the cat a tiger", AUTO_EDIT)
        self.assertEqual((self.lit(), self.sent()), (["3"], (3, True)))
        self.pc["selection"] = soft.EVERYTHING if hasattr(soft, "EVERYTHING") else [0, 0, self.pc["document"]["width"], self.pc["document"]["height"]]
        self.service.bridge.selection_area = (self.pc["documentKey"], "100.0%")
        self.sync()
        self.assertEqual((self.lit(), self.sent()), (["2"], (2, True)))

    def test_whoever_presses_one_gets_that(self):
        self.open("fill", "make the cat a tiger", AUTO_EDIT)
        self.run_button("1").invoke()
        self.assertEqual((self.lit(), self.sent()), (["1"], (1, True)))
        self.assertTrue(self.bar.prefs["variationsChosen"], "also after a restart")

    def test_another_model_and_generate_make_the_stored_one(self):
        self.open("fill", "make the cat a tiger", soft.QWEN.id)
        self.assertEqual((self.lit(), self.sent()), (["1"], (1, None)))
        self.assertEqual(self.bar.variation_count("generate"), 1)

    def test_what_somebody_had_chosen_before_holds(self):
        with patch.object(type(self.bar), "_save_prefs"):
            for stored, lit in ((1, 3), (4, 4)):
                self.bar.variations.set(stored)
                self.bar.count_chosen = stored > 1
                self.open("fill", "make the cat a tiger", AUTO_EDIT)
                self.assertEqual(self.lit(), [str(lit)])


class JustSoMany(automatic.AutomaticTests):
    def auto(self, count, prompt="Make the sofa mustard yellow.", results=None, **where):
        svc = automatic.service(self.profile, results or {automatic.QWEN21_LIGHTNING_ID: "red", automatic.TURBO_ID: "blue"}, **where)
        image = PCImage(svc.bridge, "picture.png", 0)
        return svc, image, svc._edit_auto(image, svc.app, prompt, "", None, 7, count, exactly=True)

    def test_the_likeliest_first(self):
        for count, labels in ((1, ["Qwen"]), (2, ["Qwen", "FIBO Preserve"]), (3, ["Qwen", "FIBO Preserve", "FIBO Replace"])):
            _svc, image, layers = self.auto(count)
            self.assertEqual([layer.label for layer in layers], labels)
            self.assertEqual(image.pending, layers)
        self.assertEqual(len(self.auto(5)[2]), 5)
        self.assertEqual([layer.label for layer in self.auto(1, "Replace the bicycle with a red Vespa scooter.")[2]], ["FIBO Replace"])

    def test_a_model_that_fails_gives_way_to_the_next(self):
        _svc, _image, layers = self.auto(1, results={automatic.QWEN21_LIGHTNING_ID: RuntimeError("no"), automatic.TURBO_ID: "blue"})
        self.assertEqual([layer.label for layer in layers], ["FIBO Preserve"])

    def test_the_one_made_without_ai_is_one_of_them(self):
        def local(*_args, **_more):
            return PCLayer(None, "Color", automatic.Rect(0, 0, *automatic.SIZE), automatic.Image.new("RGBA", automatic.SIZE, "gold").tobytes(), label="Color without AI")

        with patch.object(recolor, "make_layer", local):
            for count, labels in ((1, {"Qwen"}), (2, {"Qwen", "Color without AI"}), (3, {"Qwen", "FIBO Preserve", "Color without AI"})):
                _svc, _image, layers = self.auto(count)
                self.assertEqual((len(layers), {layer.label for layer in layers}), (count, labels))

    def test_the_plan_is_as_long_as_the_card_says(self):
        known = frozenset({automatic.QWEN21_LIGHTNING_ID, automatic.TURBO_ID, automatic.H3_IMAGE_ID})
        for words, share, count in (("make the coat blue", 0.5, 3), ("add a hat", 0.5, 3), ("make it night", 1.0, 2), ("remove the people", 1.0, 2)):
            self.assertEqual(len(edit_plan.plan(words, share, known)), count, words)


for _name in [name for name in dir(automatic.AutomaticTests) if name.startswith("test_")]:
    setattr(JustSoMany, _name, None)  # they run where they stand


def patch_of(box, size=(300, 200)):
    mask = Image.new("L", size)
    ImageDraw.Draw(mask).rectangle(box, fill=255)
    return Cut(mask)


BOARD, CAT, WHOLE_CAT = patch_of((40, 150, 260, 180)), patch_of((90, 20, 180, 149)), patch_of((60, 10, 280, 190))


class TheWordsAndTheSelection(soft.CardRig):
    """He wrote "gold chain on the cat", and the skateboard was still selected: a minute, three pictures, no chain and not a word."""

    def setUp(self):
        super().setUp()
        self.selected, self.cut, self.soon = ("the board",), BOARD, []
        self.bar.call_soon = lambda job, *args: self.soon.append((job, args))
        self.service.app.log = Mock()
        self.service.look_for = Mock(return_value=CAT)
        for what in (patch.object(marked, "known", side_effect=lambda *_: marked.Known("", self.selected, self.cut) if self.selected else None),
                     patch.object(canvas_start, "select_lacks", return_value="")):
            what.start()
            self.addCleanup(what.stop)
        self.open("fill", "skateboard with rocket engines and fire", AUTO_EDIT)
        writes = patch.object(self.ws.keys, "_writes", return_value=True)
        writes.start()
        self.addCleanup(writes.stop)
        self.ws._meant = None  # he had written that before he pointed at it
        meant.look(self.ws, self.pc)
        self.ws.drafts["fill"].set("gold chain on the cat")

    def threads(self):
        for thread in [one for one in threading.enumerate() if one.name.startswith("Roodini what the words")]:
            thread.join(5)
        while self.soon:
            job, args = self.soon.pop(0)
            job(*args)

    def run_it(self):
        """A press of Run edit, until the thing was looked for. Whether it runs."""
        self.service.start.reset_mock()
        self.ws.submit()
        self.threads()
        self.sync()
        return self.service.start.called

    def said(self):
        return [" ".join(w["text"].split()) for w in contract.widgets(self.ws.main.body, tk.Label) if w.winfo_manager() and w.master.winfo_manager()]

    ASKS = "You wrote the cat, but something else is selected."

    def test_it_asks_before_the_run_and_selects_what_he_wrote(self):
        self.assertFalse(self.run_it())
        self.service.look_for.assert_called_once()
        self.assertEqual(self.service.look_for.call_args.args[0], "the cat")
        self.assertIn(self.ASKS, self.said())
        self.assertIsNone(self.ws.toast, "said once")
        with patch.object(self.ws, "picks") as picks:
            picks.busy, picks.running = False, None
            self.run_button("Select the cat").invoke()
        self.assertIs(picks.add.call_args.args[0].lit, CAT)
        self.assertTrue(picks.then.called or self.service.start.called, "behind the pick (Workspace._after_picks)")

    def test_to_keep_the_selection_runs_at_once(self):
        self.assertFalse(self.run_it())
        self.assertEqual(ui.tip_of(self.run_button("Select the cat")), hint("edit.select"))
        self.assertEqual(ui.tip_of(self.run_button(meant.KEEP)), hint("edit.keep"))
        self.run_button(meant.KEEP).invoke()
        self.service.start.assert_called_once()
        self.assertNotIn(self.ASKS, self.said())
        self.service.look_for.reset_mock()
        self.assertTrue(self.run_it(), "never a second time")
        self.service.look_for.assert_not_called()

    def test_once_the_words_rest_the_question_is_there_before_the_press(self):
        now = [1000.0]
        with patch.object(meant.time, "monotonic", side_effect=lambda: now[0]):
            self.sync()
            self.service.look_for.assert_not_called()
            now[0] += meant.QUIET + 0.1
            self.sync()
            self.threads()
            self.sync()
            self.service.look_for.assert_called_once()
            self.assertIn(self.ASKS, self.said())
            with patch.object(self.ws, "picks") as picks:
                picks.busy, picks.running = False, None
                self.run_button("Select the cat").invoke()
            picks.add.assert_called_once()
            self.service.start.assert_not_called()  # nobody has pressed Run yet

    def test_while_it_is_looked_for_the_card_says_so_and_a_second_press_runs(self):
        now = [1000.0]
        with patch.object(meant.threading, "Thread"), patch.object(meant.time, "monotonic", side_effect=lambda: now[0]):
            self.ws.submit()
            self.ws.submit()  # a double click
            self.assertIn("Looking for the cat…", self.said())
            self.service.start.assert_not_called()
            now[0] += meant.LONG + 1
            self.sync()
            self.assertIn(f"Looking for the cat… {meant.AGAIN}", self.said())
            self.ws.submit()
        self.service.start.assert_called_once()

    def test_not_where_one_contains_the_other_or_nothing_is_found(self):
        for found in (WHOLE_CAT, patch_of((60, 155, 90, 170)), None):
            with self.subTest(found and found.box):
                self.service.look_for = Mock(return_value=found)
                self.assertTrue(self.run_it())
                meant._memory(self.ws).answers.clear()
        self.service.look_for = Mock(side_effect=RuntimeError("busy"))
        self.assertTrue(self.run_it())

    def test_nobody_is_asked_who_goes_on_with_the_same_thing(self):
        for words in ("make the skateboard green", "a flame on it", "skateboard with rocket engines and fire"):
            self.ws.drafts["fill"].set(words)
            self.assertTrue(self.run_it(), words)
        self.service.look_for.assert_not_called()

    def test_nor_after_picking_first_and_writing_then(self):
        """What people do all day: it was picked just now for these words."""
        self.ws.drafts["fill"].set("")
        self.selected = ("another",)
        meant.look(self.ws, self.pc)
        self.ws.drafts["fill"].set("make the jacket green")
        self.assertTrue(self.run_it())
        self.service.look_for.assert_not_called()

    def test_but_after_it_had_served_for_something_else(self):
        self.ws.drafts["fill"].set("")
        self.selected = ("another",)
        meant.look(self.ws, self.pc)
        self.service.state.snapshot.return_value = {**self.service.state.snapshot.return_value, "serial": 99}
        self.ws.drafts["fill"].set("make the jacket green")
        self.assertFalse(self.run_it())
        self.service.look_for.assert_called_once()

    def test_what_roodini_had_selected_gives_way_by_itself(self):
        meant._memory(self.ws).own = True
        with patch.object(self.ws, "picks") as picks, patch.object(self.ws, "_good_news") as news:
            picks.busy, picks.running = False, None
            self.assertTrue(self.run_it())
        self.assertIs(picks.add.call_args.args[0].lit, CAT)
        news.assert_called_once_with("The cat is selected now, as you wrote.")
        self.assertNotIn(self.ASKS, self.said())

    def test_a_selection_drawn_by_hand_is_no_question(self):
        self.selected = ()
        meant.look(self.ws, self.pc)
        self.assertTrue(self.run_it())
        self.service.look_for.assert_not_called()

    def test_the_words_that_were_there_at_the_press_run(self):
        """He goes on writing while the cat is looked for: that is for the next run, as behind a pick."""
        self.service.look_for.return_value = WHOLE_CAT
        self.ws.submit()
        self.ws.drafts["fill"].set("gold chain on the cat and a h")
        self.threads()
        self.assertEqual(self.service.start.call_args.args[1]["prompt"], "gold chain on the cat")

    def test_no_run_begins_after_they_have_left_edit_and_come_back(self):
        self.service.look_for.return_value = WHOLE_CAT
        self.ws.submit()
        self.ws.navigate("remove")
        self.sync()
        self.ws.navigate("fill")
        self.sync()
        self.threads()
        self.service.start.assert_not_called()

    def test_only_what_that_pick_has_selected_is_roodinis(self):
        """Select the cat failed, and then he has clicked the dog himself: that does not give way without a question."""
        self.assertFalse(self.run_it())
        picks = self.ws.picks = Mock(busy=False, running=None, waiting=(), told=None)
        self.run_button("Select the cat").invoke()
        picks.told = Told("failed", picks.add.call_args.args[0])
        self.selected = ("the dog",)
        meant.look(self.ws, self.pc)
        self.assertFalse(meant._memory(self.ws).own)

    def test_what_that_pick_has_selected_is(self):
        self.assertFalse(self.run_it())
        self.ws.picks = Mock(busy=False, running=None, waiting=(), told=None)
        self.run_button("Select the cat").invoke()
        for now in ((), ("the cat",)):  # live PhotoCraft has nothing selected for a moment in between
            self.selected = now
            meant.look(self.ws, self.pc)
        self.assertTrue(meant._memory(self.ws).own)
        self.selected = ("the dog",)
        meant.look(self.ws, self.pc)
        self.assertFalse(meant._memory(self.ws).own)

    def test_what_was_taken_by_its_name_is_also_where_the_look_was_quicker_than_the_pick(self):
        self.selected = ("the cat",)
        meant.look(self.ws, self.pc)
        self.assertFalse(meant._memory(self.ws).own)
        canvas_select_bar.seen(self.ws).done = Mock(named="the cat", key=self.pc.get("documentKey"))
        meant.look(self.ws, self.pc)
        self.assertTrue(meant._memory(self.ws).own)

    def test_not_once_they_have_gone_to_the_picture(self):
        """They take the lasso for the cat themselves: reading a picture with layers brings a copy of it to the front for a moment, and
        the line under way would be gone."""
        now = [1000.0]
        with patch.object(meant.time, "monotonic", side_effect=lambda: now[0]), patch.object(self.ws.keys, "_writes", return_value=False):
            self.sync()
            now[0] += meant.QUIET + 0.1
            self.sync()
            self.threads()
        self.service.look_for.assert_not_called()

    def test_one_look_at_the_resting_words_is_awaited_and_no_more(self):
        """Every look of the bars while somebody writes asked for one more, and each of those for the next: after half a minute of writing
        there were dozens a second."""
        root, asked = self.bar.root, []
        with patch.object(root, "after", side_effect=lambda ms, *job: asked.append(ms) or "a timer"):
            for letter in "abcdef":
                self.ws.drafts["fill"].set("gold chain on the cat " + letter)
                self.sync()
        self.assertEqual(asked.count(round(meant.QUIET * 1000) + 50), 1)

    def test_the_look_waits_for_a_stroke(self):
        service, order = Mock(), []
        service._wait_for_the_lasso.side_effect = lambda: order.append("stroke")
        service._picture.side_effect = lambda *_args, **_more: order.append("read") or (object(), ("this one",))
        service.selection.model.mask.return_value = Image.new("L", (4, 4), 255)
        Service.look_for(service, "the cat", ("this one",), lambda: False)
        self.assertEqual(order, ["stroke", "read"])

    def test_a_press_that_was_on_its_way_to_run_is_no_answer(self):
        """The question comes while the words rest, and Keep this selection comes where Run edit was."""
        now = [1000.0]
        with patch.object(meant.time, "monotonic", side_effect=lambda: now[0]):
            self.sync()
            now[0] += meant.QUIET + 0.1
            self.sync()
            self.assertFalse(self.ws.main.settling())
            self.threads()
            self.assertIn(self.ASKS, self.said())
            self.assertTrue(self.ws.main.settling())
            now[0] += meant.REST + 0.1
            self.assertFalse(self.ws.main.settling())

    def test_only_the_photo_it_was_asked_of_is_searched(self):
        """He looks into another photo and comes back: its cat is none of this one."""
        service = Mock()
        service._picture.return_value = object(), ("another photo",)
        with self.assertRaises(ValueError):
            Service.look_for(service, "the cat", ("this one",), lambda: False)
        service.selection.model.mask.assert_not_called()
        self.ws.submit()
        self.threads()
        self.assertEqual(self.service.look_for.call_args.args[1], picture_key(self.pc))

    def test_they_have_gone_on_meanwhile(self):
        self.ws.submit()
        self.ws.drafts["fill"].set("make it night")
        self.threads()
        self.service.start.assert_not_called()
        self.sync()
        self.assertNotIn(self.ASKS, self.said())

    def test_which_thing_the_words_are_about(self):
        for words, name in (("gold chain on the cat", "the cat"), ("give the cat a gold chain", "the cat"), ("make the red jacket green", "the red jacket"),
                            ("a scarf around the neck of the dog", "the neck of the dog"), ("put the mug on the chair", ""), ("add a vase on the table", ""),
                            ("make it blue", ""), ("change the background to a beach", ""), ("exploding volcano behind the cat", ""),
                            ("move the cat to the sofa", ""), ("the man on the bench should smile", ""), ("tie the scarf around the neck of the dog", "")):
            self.assertEqual(meant.thing(words), name, words)


class PointAtSomethingElse(soft.CardRig):
    """The skateboard was selected, Point at it had gone, and a click on the cat did nothing."""

    def points(self):
        return [b for b in contract.widgets(self.ws.main.body, tk.Button) if b["text"].strip() == canvas_tools.POINT_AT and b.winfo_manager() and b.master.winfo_manager()]

    def test_the_way_stays_beside_what_is_selected(self):
        self.open("fill", "gold chain on it", AUTO_EDIT)
        for selected in ([10, 10, 200, 200], None, [10, 10, 200, 200]):
            self.pc["selection"] = selected
            self.sync()
            self.assertEqual(len(self.points()), 1, selected)
        with patch.object(point_at, "begin") as begin:
            self.points()[0].invoke()
        begin.assert_called_once_with(self.ws)

    def test_not_twice(self):
        self.open("fill", "gold chain on it", AUTO_EDIT)
        canvas_select_bar.seen(self.ws).taken = point_at.Taken(self.pc["documentKey"], "It is selected.")
        self.sync()
        self.assertEqual(self.points(), [], "Something else does that")

    def test_a_click_takes_the_place_of_what_is_selected(self):
        self.open("fill", "gold chain on it", AUTO_EDIT)
        self.bar.select_view_panel.operation = "add"
        point_at.begin(self.ws)
        self.assertEqual((self.ws.mode, self.bar.select_view_panel.operation), ("select", "replace"))


class PlainWhite(soft.CardRig):
    """She looked for the word, and found it only after she had written a sentence."""

    def test_it_stands_there_once_the_background_is_selected(self):
        self.open("fill", "", AUTO_EDIT)
        memory = canvas_select_bar.seen(self.ws)
        for around in (False, True):
            memory.taken = point_at.Taken(self.pc["documentKey"], "Everything but the mug is selected.", around=around)
            self.sync()
            found = [b for b in contract.widgets(self.ws.main.body, tk.Button) if b["text"] == "Plain white"]
            self.assertEqual(len(found), int(around))
        self.assertEqual(ui.tip_of(found[0]), hint("edit.plain"))
        with patch.object(self.ws, "picks") as picks:
            picks.busy, picks.running = False, None
            found[0].invoke()
        pick = picks.add.call_args.args[0]
        self.assertEqual((pick.action, pick.tool, pick.colour), ("blank", "fill", ("#ffffff", "white")))


ORDERS = """put cool sunglasses on the cat
add a hat to the man
make the sky purple
turn my dog into a lion
remove the people in the background
give him a beard
change the background to a beach
can you remove the trash can?
add snow
replace the mug with a glass of juice
take off his hat
make everyone smile
turn it into a painting
put us on a beach
just add two balloons
make us look like vikings
could you make the water turquoise
give this photo more contrast
get rid of the red eyes
draw a mustache on his face
make me look thinner
erase her tattoo
blur the background
fix the scratches on my old photo
put a bow tie on the dog
paint the car matte black
swap the red car for a blue one
take the trash away
write happy birthday on the cake
clean up the table
make the poster on the wall bigger
make the cover of my book red"""
DESCRIPTIONS = """a lighthouse at dusk
running horse on a beach at sunrise
turning leaves in an autumn park
cut flowers in a vase on the table
open book on a wooden desk
make a poster for a summer party
make me a dragon flying over a castle
paint splashes on a white wall
change of seasons, four trees in a row
place setting on the table, top view
set of three mugs on the shelf
give me a picture of a fox in the snow
add to cart button, flat design
draw a fox in the style of a children's book
turn of the century street in Paris
clean kitchen with marble and brass
swing in the garden under an oak
sunglasses on a cat, studio photo
a man putting a hat on his son
paint a red barn in the fields
remove before flight tag on a jet
close up of a bee on a flower
change the world, protest poster
covered bridge in the woods
put option chart on a trading screen
take off of a plane at sunset
give way sign at a crossroads
cover art for a jazz album
delete key on a keyboard, macro
my dream house by the sea
make the coolest dragon ever
make the cover of a magazine about dogs
make the logo of a coffee shop
make the poster for a jazz festival"""


class MyPhotoOrANewPicture(soft.CardRig):
    """He wrote it into Generate, with his cat open on the screen, and got a stranger's."""

    def setUp(self):
        super().setUp()
        self.pc["selection"] = None
        self.open("generate", ORDERS.splitlines()[0], soft.FLUX3.id)
        self.ws.chosen_target = ""
        self.sync()

    def buttons(self):
        return [b["text"].strip() for b in contract.widgets(self.ws.main.body, tk.Button) if b.winfo_manager() and b.master.winfo_manager()]

    def press(self, text):
        next(b for b in contract.widgets(self.ws.main.body, tk.Button) if b["text"].strip() == text and b.winfo_manager()).invoke()

    def test_the_press_asks_and_a_new_picture_is_one_of_the_answers(self):
        self.assertNotIn(my_photo.MINE, self.buttons())
        self.ws.submit()
        self.service.start.assert_not_called()
        self.assertIn(my_photo.MINE, self.buttons())
        self.assertNotIn("Generate", self.buttons(), "a second press would paint the stranger's cat after all")
        self.press(my_photo.NEW)
        self.service.start.assert_called_once()
        self.assertEqual(self.service.start.call_args.args[0], "generate")
        self.sync()
        self.assertIn("Generate", self.buttons())
        self.ws.submit()
        self.assertEqual(self.service.start.call_count, 2, "not asked twice")

    def test_the_second_press_of_a_double_click_is_no_answer(self):
        """Live the card became narrower under it, and the second press went to PhotoCraft."""
        self.ws.main.window.update_idletasks()
        wide = self.ws.main.size[0]
        self.assertFalse(self.ws.main.settling())
        self.ws.submit()
        self.assertTrue(self.ws.main.settling())
        self.assertGreaterEqual(self.ws.main.size[0], wide)
        self.ws.drafts["generate"].set("a lighthouse at dusk")
        self.sync()
        self.assertEqual(self.ws.main.size[0], wide)

    def test_change_my_photo_goes_to_edit_with_the_words(self):
        self.ws.submit()
        self.press(my_photo.MINE)
        self.assertEqual((self.ws.mode, self.ws.drafts["fill"].get()), ("fill", "put cool sunglasses on the cat"))
        self.service.start.assert_not_called()

    def test_with_something_selected_edit_runs(self):
        self.ws.submit()
        self.pc["selection"] = [10, 10, 200, 200]
        with patch.object(canvas_tools, "run_from_prompt") as run, patch.object(type(self.ws), "target", "image"):
            self.bar.go.disabled = False
            self.press(my_photo.MINE)
        run.assert_called_once_with(self.ws)

    def test_other_words_and_it_is_gone(self):
        self.ws.submit()
        self.ws.drafts["generate"].set("a lighthouse at dusk")
        self.sync()
        self.assertNotIn(my_photo.MINE, self.buttons())
        self.ws.submit()
        self.service.start.assert_called_once()

    def test_not_of_whoever_has_chosen_where_it_goes_nor_without_a_photo_of_their_own(self):
        self.ws.chosen_target = "image"
        self.assertFalse(my_photo.asks(self.ws, "add a hat"))
        self.ws.chosen_target = ""
        self.assertTrue(my_photo.asks(self.ws, "add a hat"))
        self.pc["document"]["name"] = "Generate A fox.png"
        self.assertFalse(my_photo.asks(self.ws, "add a hat"))
        self.pc["document"] = None
        self.assertFalse(my_photo.asks(self.ws, "add a hat"))

    def test_orders_and_descriptions(self):
        self.assertEqual([words for words in ORDERS.splitlines() if not my_photo.order(words)], [])
        self.assertEqual([words for words in DESCRIPTIONS.splitlines() if my_photo.order(words)], [])


if __name__ == "__main__":
    unittest.main()
