# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 3, mind (#25 "Let me change my mind"): Bring back, Stop and use this one, and Discard's place.

Bring back runs the real Service and PhotoCraftBridge against round 1's in-memory PhotoCraft (test_r1_results.Editor),
as round 2's survive tests do. Stop and use this one runs the real Automatic loops with the stand-in engines of
test_auto_removal and test_auto_edit. The cards are built in a withdrawn Tk window."""

import queue
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_auto_edit as auto_edit  # noqa: E402
import test_auto_removal as auto_removal  # noqa: E402
import test_first_edit_revision as keepwork  # noqa: E402
import test_r1_results as results  # noqa: E402
import test_r2_survive as survive  # noqa: E402
from roodini_photocraft import canvas_bar, canvas_results, canvas_say, outcome  # noqa: E402
from roodini_photocraft import service as service_module  # noqa: E402
from roodini_photocraft.bridge import PCImage  # noqa: E402
from roodini_photocraft.howto import hint  # noqa: E402
from roodini_photocraft.service import (  # noqa: E402
    ASIDE_WORDS,
    BRING_CLOSED,
    BRING_FIRST,
    BRING_RESIZED,
    DISCARDED,
    NOTHING_FINISHED,
    NOTHING_TO_BRING,
    STOPPED_EARLY,
    JobState,
    Service,
    WebRunner,
)

from roodini.backend import GenerationCancelled  # noqa: E402
from roodini.remote_models import QWEN21_LIGHTNING_ID, ROREM_ID, TURBO_ID  # noqa: E402

EDIT, REMOVAL = results.EDIT, results.REMOVAL


def copies_into(pc, doc):
    return [p for c, p in pc.log if c == "layer.copyToDocument" and p["document"] == pc.docs.index(doc)]


class WordsTests(unittest.TestCase):
    def test_the_line_after_a_discard_a_keep_and_a_held_discard(self):
        self.assertEqual(ASIDE_WORDS("discarded", 3),
                         "Results discarded. You can bring them back until you run again.")
        self.assertEqual(ASIDE_WORDS("discarded", 1), "Result discarded. You can bring it back until you run again.")
        self.assertEqual(ASIDE_WORDS("kept", 2),
                         "The other results were taken out. You can bring them back until you run again.")
        self.assertEqual(ASIDE_WORDS("kept", 1),
                         "The other result was taken out. You can bring it back until you run again.")
        self.assertEqual(ASIDE_WORDS("held", 2), f"{DISCARDED} You can bring them back until you run again.")
        self.assertEqual(outcome.ACTIONS["bring"], "Bring back")

    def test_a_shared_selection_is_counted_once(self):
        selection = bytes(100)
        layers = [SimpleNamespace(rgba=bytes(40), mask=None, selection=selection),
                  SimpleNamespace(rgba=bytes(40), mask=bytes(10), selection=selection)]
        self.assertEqual(Service._held_bytes(layers), 40 + 40 + 10 + 100)

    def test_the_limit_holds_five_whole_picture_results_of_a_24_megapixel_photo(self):
        pixels = 6000 * 4000
        self.assertGreaterEqual(service_module.SET_ASIDE_LIMIT, 5 * 4 * pixels + pixels)
        self.assertLessEqual(service_module.SET_ASIDE_LIMIT, 512 * 1024 * 1024)


class BringBackTests(survive.Rig):
    """Item 1: the last set Discard or Keep took out stays in memory until the next run, and Bring back puts it back
    as layers with a working results card."""

    def test_discard_then_bring_back_puts_the_same_pixels_back_as_one_step(self):
        svc, pc = self.service()
        base = list(pc.artist["history"])
        self.job(svc, "fill", EDIT)
        pixels = [layer.rgba for layer in svc.layers]
        before = {layer.id for layer in svc.layers}
        svc.keep("none")
        self.assertEqual(pc.root_names(), ["Logos", "Background"])
        self.assertEqual(svc.aside_words(), ASIDE_WORDS("discarded", 2))
        copies = len(copies_into(pc, pc.artist))
        svc.bring_back()
        self.assertEqual(len(copies_into(pc, pc.artist)), copies + 1)  # both in one copy: their folder
        self.assertEqual(pc.artist["history"], [*base, "Duplicate Layer", "Delete Layers", "Duplicate Layer"])
        self.assertEqual([layer.rgba for layer in svc.layers], pixels)  # from Roodini's memory
        self.assertTrue({layer.id for layer in svc.layers}.isdisjoint(before))
        self.assert_on_top(pc, svc.layers[0].group, "Generative Fill")
        self.assertEqual([pc.row(layer.id)["visible"] for layer in svc.layers], [True, False])
        self.assertEqual(svc.state.variations, ["Generative Fill (1)", "Generative Fill (2)"])
        self.assertEqual((svc.state.shown, svc._choice_kind), (0, "fill"))
        self.assertEqual(svc.aside_words(), "")  # they are the card's results again
        self.assertTrue(svc._unchanged_since_job())  # Discard is one clean step back, + More can add to them
        svc.keep("none")
        self.assertEqual(pc.root_names(), ["Logos", "Background"])
        self.assertEqual(svc.aside_words(), ASIDE_WORDS("discarded", 2))
        self.assert_artist_untouched(pc)

    def test_the_card_works_after_bring_back(self):
        svc, pc = self.service()
        self.job(svc, "fill", EDIT)
        svc.keep("none")
        svc.bring_back()
        svc.show_variation(1)
        chosen = svc.layers[1]
        svc.keep("selected")
        self.assert_on_top(pc, chosen.id, "Generative Fill")
        self.assertEqual(pc.root_names(), ["Generative Fill", "Logos", "Background"])
        self.assertEqual(svc.aside_words(), ASIDE_WORDS("kept", 1))

    def test_keep_sets_the_others_aside_and_bring_back_returns_only_them(self):
        svc, pc = self.service([results.pixel(3, "Background")])
        self.job(svc, "fill", REMOVAL)
        svc.show_variation(1)
        kept = svc.layers[1]
        others = [svc.layers[0].rgba, svc.layers[2].rgba]
        svc.keep("selected")
        self.assertEqual(svc.aside_words(), ASIDE_WORDS("kept", 2))
        svc.bring_back()
        self.assertEqual([layer.rgba for layer in svc.layers], others)
        self.assertEqual(svc.state.variations, ["Object Removal · RORem (1)", "Object Removal · RORem (2)"])
        self.assertIsNotNone(pc.row(kept.id))  # the kept result stays as it was
        self.assertEqual(len(svc.layers), 2)

    def test_after_an_undo_of_the_discard_bring_back_takes_the_layers_that_are_back(self):
        svc, pc = self.service()
        self.job(svc, "fill", EDIT)
        ids = [layer.id for layer in svc.layers]
        svc.keep("none")
        pc.undo()  # PhotoCraft brings them back with their ids, without the card
        copies, history = len(copies_into(pc, pc.artist)), list(pc.artist["history"])
        svc.bring_back()
        self.assertEqual(len(copies_into(pc, pc.artist)), copies)  # nothing copied twice
        self.assertEqual(pc.artist["history"], history)
        self.assertEqual([layer.id for layer in svc.layers], ids)
        svc.keep("none")  # by layer
        self.assertEqual(pc.root_names(), ["Logos", "Background"])

    def test_the_next_run_forgets_the_set(self):
        svc, _pc = self.service()
        self.job(svc, "fill", EDIT)
        svc.keep("none")
        self.job(svc, "fill", EDIT)
        self.assertEqual(svc.aside_words(), "")
        svc.keep("all")
        with self.assertRaisesRegex(RuntimeError, NOTHING_TO_BRING):
            svc.bring_back()

    def test_a_set_over_the_limit_is_not_kept(self):
        svc, _pc = self.service()
        self.job(svc, "fill", EDIT)
        with patch.object(service_module, "SET_ASIDE_LIMIT", 100):
            svc.keep("none")
        self.assertEqual(svc.aside_words(), "")
        with self.assertRaisesRegex(RuntimeError, NOTHING_TO_BRING):
            svc.bring_back()

    def test_keep_all_takes_nothing_out(self):
        svc, _pc = self.service()
        self.job(svc, "fill", EDIT)
        svc.keep("all")
        self.assertEqual(svc.aside_words(), "")

    def test_a_closed_picture_cannot_take_them_back(self):
        svc, pc = self.service()
        self.picture(pc, "other.png")
        self.job(svc, "fill", EDIT)
        svc.keep("none")
        pc.close(pc.artist)
        copies = len(pc.commands("layer.copyToDocument"))
        with self.assertRaisesRegex(RuntimeError, BRING_CLOSED):
            svc.bring_back()
        self.assertEqual(svc.aside_words(), "")  # forgotten
        self.assertEqual(len(pc.commands("layer.copyToDocument")), copies)  # nothing went into the other picture

    def test_a_picture_that_changed_size_is_refused_and_the_set_stays(self):
        svc, pc = self.service()
        self.job(svc, "fill", EDIT)
        svc.keep("none")
        pc.artist["width"] += 8
        with self.assertRaisesRegex(RuntimeError, BRING_RESIZED):
            svc.bring_back()
        self.assertEqual(svc.aside_words(), ASIDE_WORDS("discarded", 2))
        pc.artist["width"] -= 8
        svc.bring_back()
        self.assertEqual(len(svc.layers), 2)

    def test_results_waiting_come_first(self):
        svc, _pc = self.service()
        self.job(svc, "fill", EDIT)
        svc.keep("none")
        aside = svc._aside
        self.job(svc, "fill", EDIT)
        svc._aside = aside
        with self.assertRaisesRegex(RuntimeError, BRING_FIRST):
            svc.bring_back()

    def test_a_discard_on_the_waiting_card_can_be_brought_back(self):
        svc, pc = self.service()
        self.during(svc, lambda: pc.eye(1, True))  # a real change while the edit ran: the results are held
        thread = keepwork.held(svc, "fill", EDIT)
        self.assertEqual(svc.state.held, "changed")
        keepwork.answer(svc, thread, "discard")
        self.assertEqual(svc.state.message, DISCARDED)
        self.assertEqual(svc.aside_words(), ASIDE_WORDS("held", 2))
        self.assertEqual(pc.root_names(), ["Logos", "Background"])
        svc.bring_back()
        self.assert_on_top(pc, svc.layers[0].group, "Generative Fill")
        self.assertEqual(len(svc.layers), 2)
        self.assertEqual(svc.state.variations, ["Generative Fill (1)", "Generative Fill (2)"])


class StopAndUseTests(unittest.TestCase):
    """Item 2: Stop and use this one stops the candidates Automatic has not finished and keeps the finished ones."""

    def setUp(self):
        import gc
        import tempfile

        gc.collect()  # here, on the main thread: a window of an earlier test that another thread collects ends it
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profile = Path(folder.name)

    @staticmethod
    def stop_at(svc, call):
        """The artist presses Stop and use while the ``call``-th candidate is made; the engine then stops it."""
        real = svc.app.generative_fill
        count = [0]

        def generative_fill(*args, **kwargs):
            count[0] += 1
            if count[0] == call:
                svc.use_finished()
                raise GenerationCancelled("cancelled by the user")
            return real(*args, **kwargs)

        svc.app.generative_fill = generative_fill

    def test_automatic_remove_keeps_the_repair_already_made(self):
        wall = auto_removal.wall
        svc = auto_removal.service(self.profile, {ROREM_ID: wall(), QWEN21_LIGHTNING_ID: wall(),
                                                  auto_removal.LAMA_ID: wall()})
        self.stop_at(svc, 2)
        image = PCImage(svc.bridge, "picture.png", 0)
        with patch.object(auto_removal.removal_table, "SIZES", auto_removal.TABLE):  # RORem, then Qwen
            layers = svc._remove_auto(image, svc.app, 7, 1)
        self.assertEqual([layer.label for layer in layers], ["RORem"])
        self.assertEqual(svc.calls, [(ROREM_ID, 1)])
        self.assertEqual((image.pending, layers[0].name, layers[0].visible), (layers, "Object Removal", True))
        self.assertIn(STOPPED_EARLY(1), svc.state.notices)
        self.assertEqual(svc.state.candidates_done, 1)

    def test_automatic_edit_keeps_the_edit_already_made(self):
        svc = auto_edit.service(self.profile, {QWEN21_LIGHTNING_ID: "red", TURBO_ID: "blue"})
        self.stop_at(svc, 2)
        image = PCImage(svc.bridge, "picture.png", 0)
        layers = svc._edit_auto(image, svc.app, "Make the sofa mustard yellow.", "", None, 7, 1)
        self.assertEqual([layer.label for layer in layers], ["Qwen"])
        self.assertEqual(svc.calls, [(QWEN21_LIGHTNING_ID, 1)])
        self.assertEqual(image.pending, layers)
        self.assertIn(STOPPED_EARLY(1), svc.state.notices)

    def test_without_stop_and_use_a_stopped_candidate_still_cancels(self):
        svc = auto_edit.service(self.profile, {QWEN21_LIGHTNING_ID: "red", TURBO_ID: "blue"})
        real = svc.app.generative_fill
        count = [0]

        def cancelled(*args, **kwargs):
            count[0] += 1
            if count[0] == 2:
                svc.state.cancel_requested = True
                raise GenerationCancelled("cancelled by the user")
            return real(*args, **kwargs)

        svc.app.generative_fill = cancelled
        with self.assertRaises(GenerationCancelled):
            svc._edit_auto(PCImage(svc.bridge, "picture.png", 0), svc.app, "Make the sofa mustard yellow.", "", None,
                           7, 1)

    def bare(self):
        svc = Service.__new__(Service)
        svc.state = JobState(state="running", kind="fill")
        svc.app = svc._job_app = SimpleNamespace(_active_backend=None)
        svc._thread = None
        return svc

    def test_it_needs_a_finished_candidate_and_cancel_then_keeps_them(self):
        svc = self.bare()
        with self.assertRaisesRegex(RuntimeError, NOTHING_FINISHED):
            svc.use_finished()
        svc._candidates(1)
        runner = WebRunner.__new__(WebRunner)
        runner.state = svc.state
        self.assertFalse(runner._cancelled())
        svc.use_finished()
        self.assertTrue(svc.state.use_finished and runner._cancelled())
        self.assertEqual(svc.state.snapshot()["usingFinished"], True)
        svc.cancel()  # Esc or Cancel afterwards drops nothing
        self.assertFalse(svc.state.cancel_requested)
        self.assertTrue(svc._using_finished())

    def test_the_computer_is_told_to_stop_the_running_candidate(self):
        svc = self.bare()
        backend = Mock()
        stopped = threading.Event()
        backend.cancel.side_effect = lambda **_: stopped.set()
        svc.app._active_backend = backend
        svc._thread = threading.current_thread()
        svc._candidates(2)
        svc.use_finished()
        self.assertTrue(stopped.wait(5))
        backend.cancel.assert_called_once_with(stop_running=True)

    def test_a_new_run_starts_without_it(self):
        state = JobState()
        state.candidates_done, state.use_finished = 2, True
        snap = state.snapshot()
        self.assertEqual((snap["candidatesDone"], snap["usingFinished"]), (2, True))


class TkCase(unittest.TestCase):
    def setUp(self):
        import tkinter as tk

        from roodini_photocraft import ui

        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.addCleanup(ui._cache.clear)  # icons belong to this window
        ui.FONTS = None
        ui._cache.clear()
        self.ui, self.tk = ui, tk
        self.callbacks = queue.Queue()

    def body(self):
        frame = self.tk.Frame(self.root, bg="#152127")
        frame.pack()
        return frame

    def run_callback(self):
        fn, args = self.callbacks.get(timeout=5)
        fn(*args)


class ProgressCardTests(TkCase):
    """Item 2 on the progress card: Stop and use this one beside Preview while Automatic has more to make."""

    def card(self, **state):
        self.service = Mock()
        self.service.state = JobState(state="running", kind="fill", text="Edit 2 of 3", fraction=0.4, **state)
        bar = SimpleNamespace(service=self.service, fonts=self.ui.fonts(self.root))
        self.ws = SimpleNamespace(width=1440, height=900, notice=Mock(), panel=Mock())
        card = SimpleNamespace(body=self.body(), ws=self.ws, bar=bar, close=Mock())
        refresh = canvas_results.progress(card)
        actions = card.body.winfo_children()[-1]
        return refresh, actions

    def offered(self, actions):
        """The Stop and use button while it is shown, else None."""
        return next((child for child in actions.winfo_children()
                     if child.winfo_manager() and str(child["text"]).startswith("Stop and use")), None)

    def test_the_row_is_unchanged_until_it_is_offered(self):
        _refresh, actions = self.card(stage=(0, 3), candidates_done=0)
        self.assertEqual(len(actions.winfo_children()), 3)  # Preview, Cancel and the percent, as before

    def test_it_is_offered_once_a_candidate_is_finished(self):
        refresh, actions = self.card(stage=(1, 3), candidates_done=1)
        preview, cancel = (next(child for child in actions.winfo_children() if words in child["text"]) for words in ("review", "Cancel"))
        use = self.offered(actions)
        self.assertEqual(use["text"], "Stop and use this one")
        buttons = [child for child in actions.winfo_children() if child in (preview, use, cancel)]
        self.assertEqual(buttons, [preview, use, cancel])  # as the arrow keys go through them: from left to right
        slaves = actions.pack_slaves()
        self.assertEqual(slaves.index(use), slaves.index(preview) + 1)  # beside Preview, away from Cancel
        self.assertEqual(self.ui.tip_of(use), hint("job.finished"))
        self.assertEqual(self.ui.tip_of(cancel), canvas_results.cancel_tip(1))
        use.invoke()
        self.service.use_finished.assert_called_once()
        self.service.state.candidates_done = 2
        refresh()
        self.assertEqual(self.offered(actions)["text"], "Stop and use these 2")

    def test_it_is_not_offered_without_a_finished_candidate_or_more_to_make(self):
        for stage, done in (((0, 3), 0), ((0, 1), 1)):
            with self.subTest(stage=stage, done=done):
                _refresh, actions = self.card(stage=stage, candidates_done=done)
                self.assertIsNone(self.offered(actions))
                cancel = actions.winfo_children()[1]
                self.assertEqual(self.ui.tip_of(cancel), hint("job.cancel"))

    def test_once_pressed_the_card_says_so_and_cancel_goes_dark(self):
        _refresh, actions = self.card(stage=(1, 3), candidates_done=1, use_finished=True)
        self.assertIsNone(self.offered(actions))
        self.assertEqual(actions.winfo_children()[1]["state"], "disabled")
        head = actions.master.winfo_children()[0]
        self.assertIn(canvas_results.STOPPING_REST, [w["text"] for w in head.winfo_children()])

    def test_a_refusal_is_said(self):
        _refresh, actions = self.card(stage=(1, 3), candidates_done=1)
        self.service.use_finished.side_effect = RuntimeError(NOTHING_FINISHED)
        self.offered(actions).invoke()
        self.ws.notice.assert_called_once_with(NOTHING_FINISHED)


    def test_no_percentage_while_nothing_is_counted(self):
        """"0%" stood there for two minutes on a busy computer, and the card looked dead."""
        refresh, actions = self.card(stage=(0, 2))
        percent = actions.winfo_children()[2]
        track = next(c for c in actions.master.winfo_children() if isinstance(c, self.tk.Canvas))
        said = lambda: " ".join(w["text"] for w in actions.master.winfo_children() if isinstance(w, self.tk.Label) and w.winfo_manager())  # noqa: E731
        state = self.service.state
        self.assertEqual(percent["text"], "40%")
        state.fraction, places = 0.0, set()
        for elapsed, words in ((2.0, ""), (20.5, canvas_results.ABOUT_A_MINUTE), (72.5, canvas_results.FIRST_TIME.lower()), (185.0, canvas_results.TAKES_LONGER)):
            state.started = time.time() - elapsed
            with patch.object(JobState, "snapshot", lambda s, real=JobState.snapshot, at=elapsed: {**real(s), "elapsed": at}):
                refresh()
            places.add(track.coords(track.find_all()[-1])[0])
            self.assertEqual(percent["text"], "", elapsed)
            self.assertIn(words, said().lower() if words else said())
            self.assertEqual("minute" in said() or "longer" in said(), bool(words), elapsed)
        self.assertGreater(len(places), 1, "the bar moves, so that one sees that it goes on")
        state.text = "Starting the AI engine (the first time takes about a minute)..."  # that minute is said once
        for elapsed in (20.5, 72.5):
            with patch.object(JobState, "snapshot", lambda s, real=JobState.snapshot, at=elapsed: {**real(s), "elapsed": at}):
                refresh()
            self.assertFalse("minute" in said() or "longer" in said(), said())
        state.text = ""
        state.fraction = 0.02
        refresh()
        self.assertEqual(percent["text"], "2%")
        self.assertNotIn("minute", said())


class ResultsCardTests(TkCase):
    """Item 3: Discard alone at the far left of the results card; item 1: its line offers Bring back."""

    def review(self, width=1440):
        service = Mock()
        service.busy.return_value = False
        service._choice_kind = "fill"
        service.state = JobState(state="done", kind="fill", model="Method 1", variation_set=3)
        service.layers = []
        for i in range(3):
            service.layers.append(SimpleNamespace(id=i + 1, origin=SimpleNamespace(width=24, height=24),
                                                  rgba=bytes(24 * 24 * 4), label=f"Method {i + 1}"))
            service.state.variations.append(f"Result {i + 1}")
        service.review = None
        import tempfile

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        bar = SimpleNamespace(service=service, profile=Path(folder.name), fonts=self.ui.fonts(self.root),
                              go=SimpleNamespace(disabled=False), tab=SimpleNamespace(get=lambda: "fill"),
                              call_soon=lambda fn, *args: self.callbacks.put((fn, args)))
        self.ws = SimpleNamespace(width=width, height=900, mode="fill", panel=Mock(), sync=Mock(), notice=Mock(),
                                  submit=Mock(), tell=Mock(), pins={})
        card = SimpleNamespace(body=self.body(), ws=self.ws, bar=bar, close=Mock())
        review = canvas_results.results(card).__self__
        self.addCleanup(lambda: review.closed or review.cleanup())
        return card, review, service

    def test_discard_is_alone_at_the_left_end_away_from_more(self):
        for width in (420, 700, 1440):
            with self.subTest(width=width):
                card, review, _service = self.review(width)
                row = review.discard.master
                self.assertIs(row.master, card.body)  # a row across the whole card, under the thumbnails too
                self.assertIs(row.pack_slaves()[0], review.discard)
                self.assertEqual(review.discard.pack_info()["side"], "left")
                group = review.more.master
                self.assertIsNot(group, row)
                self.assertIs(review.keep_button.master, group)
                gap = canvas_results.DISCARD_GAP // 2 if width < 560 else canvas_results.DISCARD_GAP
                pad = group.pack_info()["padx"]
                first = pad[0] if isinstance(pad, (tuple, list)) else str(pad).split()[0]
                self.assertEqual(int(str(first)), gap)
                self.assertEqual(self.ui.tip_of(review.discard), hint("results.discard"))
                self.root.update_idletasks()
                self.assertLessEqual(card.body.winfo_reqwidth(), width - 14)

    def test_discard_leaves_the_line_with_bring_back(self):
        _card, review, service = self.review()
        service.keep.return_value = ""
        service.aside_words.return_value = ASIDE_WORDS("discarded", 3)
        review.act("none")
        self.run_callback()
        service.keep.assert_called_once_with("none")
        self.ws.tell.assert_called_once_with(ASIDE_WORDS("discarded", 3), actions=("bring",))

    def test_a_keep_note_comes_first(self):
        _card, review, service = self.review()
        service.keep.return_value = "Kept result 3, the one visible in PhotoCraft."
        service.aside_words.return_value = ASIDE_WORDS("kept", 2)
        review.act("selected")
        self.run_callback()
        self.ws.tell.assert_called_once_with(
            "Kept result 3, the one visible in PhotoCraft. " + ASIDE_WORDS("kept", 2), actions=("bring",))

    def test_nothing_kept_leaves_the_old_words(self):
        _card, review, service = self.review()
        service.keep.return_value = "Kept result 3, the one visible in PhotoCraft."
        service.aside_words.return_value = ""
        review.act("selected")
        self.run_callback()
        self.ws.tell.assert_called_once_with("Kept result 3, the one visible in PhotoCraft.")


class LineTests(TkCase):
    """Bring back on the line under a tool (canvas_say.Line) and what it does (canvas_results.bring_back)."""

    def workspace(self, service):
        soon = lambda fn, *a: self.callbacks.put((fn, a))  # noqa: E731
        return SimpleNamespace(bar=SimpleNamespace(service=service, call_soon=soon),
                               width=900, notice=Mock(), dismiss=Mock(), sync=Mock(), pending=False)

    def test_the_line_shows_bring_back_and_runs_it(self):
        service = Mock(spec=["bring_back", "busy", "layers"])
        service.busy.return_value, service.layers = False, []
        ws = self.workspace(service)
        line = canvas_say.Line(self.body(), ws)
        line.show(canvas_say.told(ASIDE_WORDS("discarded", 2), actions=("bring",)))
        self.assertEqual(line.buttons["bring"]["text"], "Bring back")
        with patch.object(canvas_results, "bring_back") as bring:
            line.buttons["bring"].invoke()
        bring.assert_called_once_with(ws)

    def test_without_the_service_call_there_is_no_button(self):
        ws = self.workspace(Mock(spec=["busy", "layers"]))
        line = canvas_say.Line(self.body(), ws)
        line.show(canvas_say.told("Results discarded.", actions=("bring",)))
        self.assertNotIn("bring", line.buttons)

    def test_bring_back_closes_the_line_or_says_why_not(self):
        service = Mock(spec=["bring_back", "busy", "layers"])
        service.busy.return_value, service.layers = False, []
        ws = self.workspace(service)
        canvas_results.bring_back(ws)
        self.run_callback()
        service.bring_back.assert_called_once()
        ws.dismiss.assert_called_once()
        service.bring_back.side_effect = RuntimeError(BRING_CLOSED)
        canvas_results.bring_back(ws)
        self.run_callback()
        ws.notice.assert_called_once_with(BRING_CLOSED)
        self.assertEqual(ws.dismiss.call_count, 1)

    def test_while_results_wait_it_is_refused_at_once(self):
        service = Mock(spec=["bring_back", "busy", "layers"])
        service.busy.return_value, service.layers = False, [object()]
        ws = self.workspace(service)
        canvas_results.bring_back(ws)
        service.bring_back.assert_not_called()
        ws.notice.assert_called_once()


class HeldDiscardLineTests(unittest.TestCase):
    """Discard on the waiting card: the line offers Bring back while the results are kept, else the old notice."""

    def workspace(self, words):
        service = Mock(spec=["aside_words", "layers"])
        service.aside_words.return_value, service.layers = words, []
        return SimpleNamespace(_run=("fill", (32, 24), (0, "photo.pcraft")), _paid=[], tell=Mock(), notice=Mock(),
                               bar=SimpleNamespace(service=service))

    def test_the_line_offers_bring_back(self):
        st = {"state": "cancelled", "message": DISCARDED}
        ws = self.workspace(ASIDE_WORDS("held", 2))
        canvas_bar.Workspace._cancelled(ws, st, {})
        ws.tell.assert_called_once_with(ASIDE_WORDS("held", 2), actions=("bring",))
        ws.notice.assert_not_called()
        ws = self.workspace("")
        canvas_bar.Workspace._cancelled(ws, st, {})
        ws.notice.assert_called_once_with(DISCARDED)
        ws.tell.assert_not_called()


if __name__ == "__main__":
    unittest.main()
