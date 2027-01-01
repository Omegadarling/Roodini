# SPDX-License-Identifier: Apache-2.0
"""Round 2, keep work (#12 "Never throw finished work away").

Finished results are never thrown away without the artist's word: a PhotoCraft dialog makes Roodini wait, a picture
that was closed or changed size offers "Open as new picture", a refused copy offers Try again, and only Discard drops
them. Helper tabs a refused close left open are closed later. The real Service and PhotoCraftBridge run against round
1's in-memory PhotoCraft (test_r1_results.Editor), here with the dialogs PhotoCraft lists in ui.inspect and its
refusal of commands while one is open."""

import gc
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_first_edit_revision as fer  # noqa: E402
import test_r1_results as results  # noqa: E402
from roodini_photocraft import canvas_results  # noqa: E402
from roodini_photocraft import service as service_module  # noqa: E402
from roodini_photocraft.bridge import (  # noqa: E402
    LEFT_OPEN,
    PCImage,
    PCLayer,
    PhotoCraftBridge,
    helper_name,
    history_steps,
)
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.service import (  # noqa: E402
    DIALOG_FIRST,
    DISCARDED,
    HELD_FIRST,
    NEW_PICTURE,
    QUESTIONS,
    READY_WAIT,
    JobState,
    Service,
)

from roodini.geometry import Rect  # noqa: E402

MODAL = "engine.execute: command is unavailable while a modal dialog is open"
EDIT, REMOVAL, GENERATE, SIZE = results.EDIT, results.REMOVAL, results.GENERATE, results.SIZE
held, answer = fer.held, fer.answer
WAIT = threading.Event()


def until(check, seconds=5.0):
    """Wait (not with time.sleep, which some tests patch) until ``check()`` is true."""
    for _ in range(int(seconds * 100)):
        if check():
            return True
        WAIT.wait(0.01)
    return check()


def close_all(pc):
    """The artist closes the only picture: no tab is left in front."""
    pc.close(pc.artist)
    pc.active = None


class DialogEditor(results.Editor):
    """PhotoCraft with its dialogs: ui.inspect lists them, and every engine command is refused while one is open.
    ``refuse`` refuses a command that many times more with the same words, with no dialog listed (Camera Raw, a crop
    in progress: modal states PhotoCraft does not list)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.dialogs, self.refuse = [], {}

    def call(self, method, **params):
        reply = super().call(method, **params)
        if method == "ui.inspect":
            reply["dialogs"] = [{"title": title} for title in self.dialogs]
        return reply

    def run(self, command, **p):
        if self.dialogs or self.refuse.get(command, 0) > 0:
            if not self.dialogs:
                self.refuse[command] -= 1
            self.log.append((command, p))
            raise ControlError(MODAL)
        return super().run(command, **p)


class Rig(results.Rig):
    def editor(self, layers=None, **options):
        pc = DialogEditor(self.profile / "exchange", results.artist_layers() if layers is None else layers, **options)
        bridge = PhotoCraftBridge(pc, self.profile / "exchange", self.profile)
        bridge.notify = Mock()
        return pc, bridge

    def service(self, layers=None, **options):
        svc, pc = super().service(layers, **options)
        svc.ASK_TIMEOUT = 10
        return svc, pc

    def during(self, svc, action, *, kept=False):
        """``action`` runs while the job's model works, before its results go in. ``kept``: the job read its picture
        (PCImage._snapshot), as an Edit or a removal does."""
        stage = svc.app._stage

        def staged(image, count, name, *args):
            layers = stage(image, count, name, *args)
            if kept:
                image._snapshot = (0, Image.new("RGBA", SIZE, (20, 90, 200, 255)), None)
            action()
            return layers

        svc.app._stage = staged

    @staticmethod
    def ids(doc):
        return {row["id"] for row, _, _ in results.Editor.rows(doc["layers"])}


class HistoryStepsTests(unittest.TestCase):
    def test_steps_since(self):
        self.assertEqual(history_steps(["a", "b"], ["a", "b"]), [])
        self.assertEqual(history_steps(["a", "b"], ["a", "b", "Lasso"]), ["Lasso"])
        self.assertEqual(history_steps(["a", "b"], ["b", "Lasso"]), ["Lasso"])   # a full History dropped "a"
        self.assertEqual(history_steps(["a", "b", "c"], ["b", "c"]), [])
        self.assertIsNone(history_steps(["a", "b"], ["a"]))   # an Undo
        self.assertIsNone(history_steps(["a", "b"], ["a", "x"]))
        self.assertEqual(history_steps([], ["a"]), ["a"])


class DialogTests(Rig):
    """A PhotoCraft dialog open when the results are finished: Roodini waits, then adds them once."""

    def test_the_results_wait_for_the_dialog_and_go_in_once_when_it_closes(self):
        svc, pc = self.service()
        self.during(svc, lambda: pc.dialogs.append("Image Size"))
        thread = held(svc, "fill", EDIT)
        st = svc.state.snapshot()
        self.assertEqual((st["held"], st["heldChoices"], st["text"]), ("dialog", ["discard"], READY_WAIT(2)))
        self.assertEqual(READY_WAIT(2), "Your results are ready. Close the dialog to add them.")
        mark = len(pc.log)
        WAIT.wait(0.3)
        self.assertEqual([c for c, _ in pc.log[mark:] if c not in ("ui.inspect",)], [])   # nothing tried meanwhile
        svc.cancel()   # Cancel and Esc do nothing to finished results
        self.assertFalse(svc.state.cancel_requested)
        pc.dialogs.clear()
        thread.join(10)
        self.assertEqual(svc.state.state, "done", svc.state.message)
        self.assertEqual(len(pc.commands("layer.copyToDocument")), 2)   # one into the scratch, once into theirs
        self.assertEqual(len(svc.layers), 2)
        self.assertTrue({layer.id for layer in svc.layers} <= self.ids(pc.artist))
        self.assertEqual([d["name"] for d in pc.docs], ["photo.pcraft"])   # no helper tab left open

    def test_discard_while_the_dialog_is_open_adds_nothing(self):
        svc, pc = self.service()
        before = list(pc.artist["history"])
        self.during(svc, lambda: pc.dialogs.append("Preferences"))
        thread = held(svc, "fill", EDIT)
        answer(svc, thread, "discard")
        self.assertEqual((svc.state.state, svc.state.message), ("cancelled", DISCARDED))
        self.assertEqual(pc.artist["history"], before)
        self.assertEqual(svc.layers, [])

    def test_unlisted_refusals_are_tried_again_then_the_artist_is_asked(self):
        svc, pc = self.service()
        self.during(svc, lambda: pc.refuse.update({"layer.copyToDocument": 99}))
        thread = held(svc, "fill", REMOVAL, patches=[patch("roodini_photocraft.service.time.sleep")])
        st = svc.state.snapshot()
        self.assertEqual((st["held"], st["text"]), ("blocked", QUESTIONS["blocked"](3)))
        self.assertEqual(st["heldChoices"], ["add", "discard"])   # no copy of the picture was kept: no new one
        pc.refuse.clear()
        answer(svc, thread, "add")
        self.assertEqual(svc.state.state, "done", svc.state.message)
        self.assertEqual(len([p for p in pc.commands("layer.copyToDocument") if p["document"] == 0]), 1)
        self.assertEqual([d["name"] for d in pc.docs], ["photo.pcraft"])   # every helper tab closed in the end

    def test_generate_on_a_layer_refused_is_asked_too(self):
        svc, pc = self.service()
        self.during(svc, lambda: pc.refuse.update({"layer.copyToDocument": 99}))
        thread = held(svc, "generate", GENERATE, patches=[patch("roodini_photocraft.service.time.sleep")])
        self.assertEqual(svc.state.held, "blocked")
        self.assertEqual(svc.state.held_name, "photo.pcraft")
        pc.refuse.clear()
        answer(svc, thread, "add")
        self.assertEqual(svc.state.state, "done", svc.state.message)

    def test_keep_and_a_thumbnail_wait_for_the_dialog(self):
        svc, pc = self.service()
        self.job(svc, "fill", REMOVAL)
        before = list(pc.artist["history"])
        pc.dialogs.append("Canvas Size")
        for act in (lambda: svc.keep("selected"), lambda: svc.show_variation(1)):
            with self.assertRaisesRegex(RuntimeError, DIALOG_FIRST):
                act()
        self.assertEqual(pc.artist["history"], before)
        self.assertEqual(len(svc.layers), 3)
        pc.dialogs.clear()
        svc.keep("selected")
        self.assertEqual(len(svc.layers), 0)

    def test_no_new_job_while_results_wait(self):
        svc, _pc = self.service()
        svc.state.held = "changed"
        with self.assertRaisesRegex(RuntimeError, HELD_FIRST):
            svc._start("fill", {"prompt": "blue"})

    def test_a_helper_tab_is_not_opened_while_a_dialog_is_open(self):
        svc, pc = self.service()
        bridge = svc.bridge
        bridge.before_helpers = svc._dialog_gate
        pc.dialogs.append("Image Size")
        opened = []
        thread = threading.Thread(target=lambda: opened.append(bridge._open(Image.new("RGBA", SIZE), "mask")))
        svc._thread = thread
        thread.start()
        self.assertTrue(until(lambda: svc.state.text == "PhotoCraft has a dialog open. Close it to go on."))
        self.assertEqual(pc.commands("app.open"), [])
        pc.dialogs.clear()
        thread.join(10)
        self.assertEqual(len(opened), 1)


class ElsewhereTests(Rig):
    """The artist has gone on in another picture when the results are finished. Adding them pulled the job's picture to
    the front for good, and with helper tabs in front for seconds the strokes made meanwhile were lost."""

    def setUp(self):
        super().setUp()
        self.svc, self.pc = self.service()
        self.during(self.svc, self.go_on_in_the_kitchen)
        self.thread = held(self.svc, "fill", EDIT)

    def go_on_in_the_kitchen(self):
        layers = results.artist_layers()
        for row, _depth, _parent in results.Editor.rows(layers):
            row["id"] += 500  # PhotoCraft gives each layer an id that no other open picture has
        self.kitchen = self.pc._new_doc("kitchen.png", SIZE, layers, path="C:/art/kitchen.png")
        self.pc._step(self.kitchen, "Open")

    def test_the_results_wait_and_go_in_when_they_are_back(self):
        st = self.svc.state.snapshot()
        self.assertEqual((st["held"], st["heldChoices"], st["heldName"], st["text"]),
                         ("elsewhere", ["add", "discard"], "photo.pcraft",
                          "Your results are ready. They go in as soon as you are back in the picture."))
        mark = len(self.pc.log)
        self.pc._step(self.kitchen, "Brush Tool")
        WAIT.wait(0.5)
        self.assertEqual({c for c, _ in self.pc.log[mark:]} - {"ui.inspect", "document.inspect"}, set())
        self.assertIs(self.pc.docs[self.pc.active], self.kitchen)
        self.pc.active = 0
        self.thread.join(10)
        self.assertEqual(self.svc.state.state, "done", self.svc.state.message)
        self.assertEqual((self.svc.state.held, len(self.svc.layers)), ("", 2))
        self.assertTrue({layer.id for layer in self.svc.layers} <= self.ids(self.pc.artist))
        self.assertEqual(self.kitchen["history"], ["Open", "Brush Tool"])
        self.assertEqual([d["name"] for d in self.pc.docs], ["photo.pcraft", "kitchen.png"])

    def test_add_brings_them_in_at_once_and_discard_drops_them(self):
        answer(self.svc, self.thread, "add")
        self.assertEqual((self.svc.state.state, len(self.svc.layers), self.pc.active), ("done", 2, 0))
        self.assertEqual(self.kitchen["history"], ["Open"])
        svc, pc = self.svc, self.pc = self.service()
        self.during(svc, self.go_on_in_the_kitchen)
        before = list(pc.artist["history"])
        answer(svc, held(svc, "fill", EDIT), "discard")
        self.assertEqual((svc.state.state, svc.state.message, svc.layers), ("cancelled", DISCARDED, []))
        self.assertEqual((pc.artist["history"], pc.docs[pc.active]["name"]), (before, "kitchen.png"))

    def test_a_picture_closed_meanwhile_is_asked_about(self):
        self.pc.close(self.pc.artist)
        self.pc.active = 0
        self.assertTrue(until(lambda: self.svc.state.held == "closed"), self.svc.state.message)
        answer(self.svc, self.thread, "discard")
        self.assertEqual(self.svc.state.message, DISCARDED)


class TheHandTests(Rig):
    """The artist draws the next selection in the same picture while the results arrive."""

    def go(self, svc, kind="fill", params=EDIT):
        thread = threading.Thread(target=lambda: svc._job(kind, dict(params)), daemon=True)
        svc._thread = thread
        thread.start()
        return thread

    def test_nothing_goes_in_while_a_button_is_down_nor_between_two_strokes(self):
        svc, pc = self.service()
        down, made = threading.Event(), threading.Event()
        down.set()
        svc.hand_down = down.is_set
        self.during(svc, made.set)
        with patch.object(service_module, "SHORT_RUN", 0.0):
            thread = self.go(svc)
            self.assertTrue(made.wait(5))
            for _stroke in range(3):
                WAIT.wait(0.3)
                st = svc.state.snapshot()
                self.assertEqual((st["held"], st["heldChoices"], st["heldName"], st["text"]),
                                 ("drawing", ["add", "discard"], "photo.pcraft",
                                  "Your results are ready. They go in as soon as your hand rests."))
                down.clear()
                WAIT.wait(0.6)
                self.assertEqual(pc.commands("app.open"), [])
                down.set()
            down.clear()
            thread.join(10)
        self.assertEqual((svc.state.state, svc.state.held, len(svc.layers)), ("done", "", 2))

    def test_whoever_draws_on_can_have_them_at_once_or_drop_them(self):
        for choice, state, results_ in (("add", "done", 2), ("discard", "cancelled", 0)):
            with self.subTest(choice), patch.object(service_module, "SHORT_RUN", 0.0):
                svc, _pc = self.service()
                svc.hand_down = lambda: True
                answer(svc, held(svc, "fill", EDIT), choice)
                self.assertEqual((svc.state.state, len(svc.layers)), (state, results_))

    def test_a_hand_that_does_not_draw_waits_half_a_second_at_most_and_after_a_short_run_not_at_all(self):
        """Remove is ready half a second after a selection: the hand has just let go of its button."""
        svc, _pc = self.service()
        svc.hand_down = lambda: False
        with patch.object(service_module.time, "sleep") as sleep:
            svc.state.started = time.time()
            svc._wait_while_drawing(1)
            sleep.assert_not_called()
        svc.state.started, began = 0.0, time.monotonic()
        svc._wait_while_drawing(1)
        self.assertTrue(0.45 <= time.monotonic() - began < 1.0)
        self.assertEqual(svc.state.held, "")

    def test_a_pick_waits_for_the_lasso_but_not_for_the_next_pick(self):
        for use, hand, left, slept in (("pick", [True, True, False], 3, False), ("", [True, True, False], 0, True),
                                       ("", [False], 0, False)):
            with self.subTest(use, hand=hand), patch.object(service_module.time, "sleep") as sleep:
                svc, _pc = self.service()
                svc.lent, answers = SimpleNamespace(use=use, transforming=""), list(hand)
                svc.hand_down = lambda answers=answers: answers.pop(0)
                svc._before_select_commit()
                self.assertEqual((len(answers), svc.state.committing), (left, True))
                # PhotoCraft gets a moment to close the lasso that has just been let go.
                self.assertIs(sleep.call_args is not None and sleep.call_args.args == (service_module.LASSO_ENDS,), slept)


class NewPictureTests(Rig):
    """Decision 1: the picture closed or changed size while an Edit or a removal ran: "Open as new picture"."""

    def test_a_closed_picture_offers_a_new_picture_with_the_results(self):
        svc, pc = self.service()
        self.during(svc, lambda: close_all(pc), kept=True)
        thread = held(svc, "fill", EDIT)
        st = svc.state.snapshot()
        self.assertEqual((st["held"], st["heldChoices"]), ("closed", ["new", "discard"]))
        self.assertEqual(st["text"], "Your picture was closed while this ran. Open the results as a new picture?")
        answer(svc, thread, "new")
        self.assertEqual(svc.state.state, "done", svc.state.message)
        self.assertEqual([d["name"] for d in pc.docs], ["photo with results.png"])
        made = pc.docs[0]
        self.assertEqual(svc.image.name, "photo with results.png")
        self.assertTrue({layer.id for layer in svc.layers} <= self.ids(made))
        svc.keep("selected")   # Keep works there as anywhere
        self.assertEqual(len(self.ids(made)), 2)   # its own layer and the kept result

    def test_a_resized_picture_offers_a_new_picture_and_discard_leaves_it_alone(self):
        svc, pc = self.service()
        self.during(svc, lambda: pc.artist.update(width=64, height=48), kept=True)
        thread = held(svc, "fill", REMOVAL)
        self.assertEqual(svc.state.held, "resized")
        self.assertEqual(svc.state.text,
                         "Your picture changed size while this ran. Open the results as a new picture?")
        answer(svc, thread, "discard")
        self.assertEqual(svc.state.message, DISCARDED)
        self.assertEqual(len(pc.docs), 1)

    def test_add_after_a_change_asks_again_when_the_picture_closed_meanwhile(self):
        svc, pc = self.service()
        self.during(svc, lambda: pc._step(pc.artist, "Brush Tool"), kept=True)
        thread = held(svc, "fill", EDIT)
        self.assertEqual(svc.state.held, "changed")
        close_all(pc)
        svc.decide("add")
        self.assertTrue(until(lambda: svc.state.held == "closed"))
        answer(svc, thread, "discard")
        self.assertEqual(svc.state.message, DISCARDED)

    def test_generate_opens_a_new_picture_without_asking(self):
        svc, pc = self.service()
        self.during(svc, lambda: close_all(pc))
        svc._job("generate", dict(GENERATE))
        self.assertEqual(svc.state.state, "done", svc.state.message)
        self.assertIn(NEW_PICTURE["closed"](2), svc.state.notices)
        self.assertEqual([d["name"] for d in pc.docs], ["Generate.png"])
        self.assertEqual(len(self.ids(pc.docs[0])), 2)   # both results, the second hidden


class BridgeTests(Rig):
    def test_a_refused_close_is_noted_only_for_helper_tabs_and_closed_later(self):
        pc, bridge = self.editor()
        mask = pc._new_doc("OpenFill mask.png", SIZE, [results.pixel(next(pc.ids), "Layer 0")])
        pc.refuse = {"file.close": 1}
        bridge._close(1)
        bridge._close(0)   # the artist's picture: not even asked for
        self.assertEqual(bridge._leftovers, [(1, "OpenFill mask.png", mask["revision"])])
        self.assertTrue(bridge.sweep())
        self.assertEqual([d["name"] for d in pc.docs], ["photo.pcraft"])

    def test_a_noted_tab_found_by_name_after_it_moved_and_one_worked_in_is_left_open(self):
        pc, bridge = self.editor()
        other = pc._new_doc("other.png", SIZE, [results.pixel(next(pc.ids), "Layer 0")])
        pc._new_doc("OpenFill layer.png", SIZE, [results.pixel(next(pc.ids), "Layer 0")])
        pc.refuse = {"file.close": 1}
        bridge._close(2)
        pc.close(other)   # the helper tab moves to index 1
        self.assertTrue(bridge.sweep())
        self.assertEqual([d["name"] for d in pc.docs], ["photo.pcraft"])
        worked = pc._new_doc("OpenFill layer.png", SIZE, [results.pixel(next(pc.ids), "Layer 0")])
        pc.refuse = {"file.close": 1}
        bridge._close(1)
        worked["revision"] += 1   # the artist painted in it
        self.assertTrue(bridge.sweep())
        self.assertEqual(len(pc.docs), 2)
        bridge.notify.assert_called_once_with(LEFT_OPEN.format(name="OpenFill layer.png"))

    def test_helper_names(self):
        for name in ("OpenFill mask.png", "OpenFill layer 2.png", "OpenFill texture samples.png", "OpenFill export",
                     "OpenFill mask", "OpenFill mask 4108-7.png"):
            self.assertTrue(helper_name(name), name)
        for name in ("photo.pcraft", "OpenFill.png", "My OpenFill mask.png", None):
            self.assertFalse(helper_name(name), name)

    def test_open_closes_its_tab_when_reading_it_fails(self):
        pc, bridge = self.editor()
        pc.refuse = {"layer.list": 1}
        with self.assertRaises(ControlError):
            bridge._open(Image.new("RGBA", SIZE), "mask")
        self.assertEqual([d["name"] for d in pc.docs], ["photo.pcraft"])

    def test_build_closes_the_layer_tab_when_its_copy_fails(self):
        pc, bridge = self.editor()
        image = bridge.track(bridge.active_image())
        layers = [PCLayer(None, f"R ({i})", Rect(0, 0, *SIZE), Image.new("RGBA", SIZE, "red").tobytes())
                  for i in (1, 2)]
        pc.refuse = {"layer.copyToDocument": 1}
        with self.assertRaises(ControlError):
            bridge._build(image, layers, "R")
        self.assertEqual([d["name"] for d in pc.docs], ["photo.pcraft"])

    def test_finish_waits_for_a_dialog_and_tries_other_refusals_once(self):
        _pc, bridge = self.editor()
        image = PCImage(bridge, "photo.pcraft", 0)
        image._snapshot = (0, Image.new("RGBA", SIZE), None)
        bridge.commit = Mock(side_effect=ControlError(MODAL))
        with self.assertRaises(ControlError):
            bridge.finish(image)
        self.assertEqual(bridge.commit.call_count, 1)
        self.assertIsNotNone(image._snapshot)   # kept for another try or a new picture
        bridge.commit = Mock(side_effect=[ControlError("engine.execute: busy"), None])
        with patch("roodini_photocraft.bridge.time.sleep"):
            bridge.finish(image)
        self.assertEqual(bridge.commit.call_count, 2)
        self.assertIsNone(image._snapshot)

    def test_a_commit_refused_after_the_copy_only_takes_the_ids_the_second_time(self):
        _pc, bridge = self.editor()
        image = PCImage(bridge, "photo.pcraft", 0)
        image.pending = [PCLayer(None, "R", Rect(0, 0, *SIZE), Image.new("RGBA", SIZE).tobytes())]
        bridge.confirm, bridge.activate, bridge._close = Mock(), Mock(), Mock()
        bridge._build = Mock(return_value=(5, [1], 1))
        bridge._copy_on_top = Mock(return_value=42)
        bridge._take_ids = Mock(side_effect=[ControlError(MODAL), None])
        with self.assertRaises(ControlError):
            bridge.commit(image)
        self.assertEqual((image.pending, image.landed[2]), ([], 42))
        bridge.commit(image)
        self.assertEqual(bridge._copy_on_top.call_count, 1)   # copied once
        self.assertEqual(bridge._take_ids.call_args.args[3], 42)
        self.assertIsNone(image.landed)

    def test_a_pinned_job_reads_its_picture_once(self):
        pc, bridge = self.editor()
        image = bridge.active_image()
        image.pinned = True
        self.assertEqual(bridge.image_rect(image), Rect(0, 0, *SIZE))
        pc.artist.update(width=64, height=48)
        self.assertEqual(bridge.image_rect(image), Rect(0, 0, *SIZE))   # the job's picture as it found it
        self.assertEqual(bridge.image_rect(bridge.active_image()), Rect(0, 0, 64, 48))   # not pinned: live
        kept = Image.new("RGBA", SIZE, "green")
        image._snapshot = (0, kept, None)
        pc._step(pc.artist, "Brush Tool")   # the revision moves
        mark = len(pc.log)
        self.assertIs(bridge._read_snapshot(image)[0], kept)
        self.assertEqual(pc.log[mark:], [])   # nothing read, no tab brought forward

    def test_dialog_open(self):
        pc, bridge = self.editor()
        self.assertFalse(bridge.dialog_open())
        pc.dialogs.append("Preferences")
        self.assertTrue(bridge.dialog_open())
        bridge.client = Mock()   # a reply without the list
        self.assertFalse(bridge.dialog_open())


class ServiceWithoutBridgeTests(unittest.TestCase):
    """A Mock bridge (other modules' tests) is never taken for one that shows a dialog or can say what changed."""

    def test_mock_bridges_neither_wait_nor_compare(self):
        svc = Service.__new__(Service)
        svc.bridge, svc.state = Mock(), JobState()
        self.assertFalse(svc._dialog_open())
        self.assertIsNone(svc._picture_now(SimpleNamespace(), 3, ["Open"]))

    def test_decide_needs_a_question_and_one_of_its_answers(self):
        svc = Service.__new__(Service)
        svc.state = JobState()
        with self.assertRaisesRegex(RuntimeError, "Nothing is waiting"):
            svc.decide("add")
        svc.state.held, svc.state.held_choices = "resized", ("new", "discard")
        with self.assertRaisesRegex(RuntimeError, "Nothing is waiting"):
            svc.decide("add")
        svc.decide("new")
        svc.decide("discard")   # a second answer changes nothing
        self.assertEqual(svc._choice, "new")


class BrowserTests(unittest.TestCase):
    def test_the_held_route_answers_the_question(self):
        from roodini_photocraft.web import Api

        svc = SimpleNamespace(decide=Mock(), app=Mock())
        self.assertEqual(Api(svc).post("/api/held", {"choice": "new"}), {"ok": True})
        svc.decide.assert_called_once_with("new")

    def test_the_page_has_the_held_block_and_its_route(self):
        page = (ROOT / "photocraft" / "roodini_photocraft" / "static" / "index.html").read_text(encoding="utf-8")
        for needle in ('id="held"', 'data-held="discard"', 'data-held="new"', 'data-held="add"', '"/api/held"',
                       "!!j.ready", "j.heldChoices"):
            self.assertIn(needle, page)


class SubmitTests(unittest.TestCase):
    def setUp(self):
        from roodini_photocraft.canvas_submit import submit

        self.submit = submit
        ws = self.ws = Mock(active=True, pending=False, document_key="doc", selection_key="mask", mode="generate",
                            target="image")
        bar = ws.bar
        bar.tab.get.return_value = ws._tab.return_value = "generate"
        bar.watcher.snapshot.return_value = {"connected": True, "documentKey": "other", "selectionKey": "mask",
                                             "document": {"name": "photo.pcraft"}}
        bar.go.disabled = False
        bar.refresher.get.return_value = {}
        bar.creation_params.return_value = {}
        bar.variation_count.return_value = 1
        self.service = bar.service
        self.service.busy.return_value = False
        self.service.reference_rows.return_value = []
        self.service.layers = []
        ws.drafts = {"generate": Mock(), "fill": Mock()}
        ws.drafts["generate"].get.return_value = "A red kite"
        ws.drafts["fill"].get.return_value = "Blue"
        ws.settings = {"generate": {}, "fill": {}}

    def test_generate_new_image_is_not_stopped_by_the_picture_in_front(self):
        self.submit(self.ws)
        self.service.start.assert_called_once()

    def test_an_edit_on_a_changed_picture_is_still_refused(self):
        self.ws.mode = "fill"
        self.ws.bar.tab.get.return_value = self.ws._tab.return_value = "fill"
        self.submit(self.ws)
        self.service.start.assert_not_called()
        self.ws.notice.assert_called_once_with("The document changed. Check the current image and try again.")

    def test_photocraft_not_answering_says_so(self):
        self.ws.bar.watcher.snapshot.return_value["waiting"] = True
        self.submit(self.ws)
        self.service.start.assert_not_called()
        self.ws.notice.assert_called_once_with(
            "PhotoCraft is not answering. If its window is minimized or covered, bring it into view.")


class CardTests(unittest.TestCase):
    """The waiting card (canvas_results.held), the progress card's Cancel and Esc once results are finished."""

    def setUp(self):
        import tkinter as tk

        from roodini_photocraft import ui

        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.root.withdraw()
        # Cleanups run last first: the window goes, then its Python objects. The root sits in reference cycles
        # (ui.Tips on root._roodini_tips, the cards' closures), so only the cyclic collector frees it. Collect here,
        # on the thread that made it: left to chance, a later test's worker thread runs the collection and Tcl
        # aborts ("Tcl_AsyncDelete: async handler deleted by the wrong thread").
        self.addCleanup(self.free_widgets)
        self.addCleanup(self.dispose)
        ui.FONTS = None   # fonts of an earlier test's window are gone with it
        self.service = Mock()
        self.service.state = JobState(state="running", kind="fill", text=QUESTIONS["changed"](2), held="changed",
                                      held_count=2, held_choices=("add", "discard"), held_name="photo.pcraft",
                                      ready=True)
        self.bar = SimpleNamespace(service=self.service, fonts=ui.fonts(self.root))
        self.ws = SimpleNamespace(width=1440, height=900, notice=Mock())
        body = tk.Frame(self.root, bg="#152127")
        body.pack()
        self.card = SimpleNamespace(body=body, ws=self.ws, bar=self.bar, close=Mock())

    def dispose(self):
        from roodini_photocraft import ui

        self.root.update_idletasks()   # run the window's pending idle work (ttk::ThemeChanged) while it exists
        ui._cache.clear()
        ui.FONTS = None
        self.root.destroy()

    def free_widgets(self):
        for name in ("root", "card", "bar", "ws", "service"):
            vars(self).pop(name, None)
        gc.collect()

    def shown(self, actions):
        return {child["text"]: child for child in actions.winfo_children() if child.winfo_manager()}

    def test_the_card_offers_only_the_answers_of_its_question(self):
        refresh = canvas_results.held(self.card)
        actions = self.card.body.winfo_children()[-1]
        self.root.update_idletasks()
        self.assertEqual(set(self.shown(actions)), {"Discard", "Add results"})
        self.shown(actions)["Add results"].invoke()
        self.service.decide.assert_called_once_with("add")
        st = self.service.state
        for held_reason, count, choices, expected in (
                ("blocked", 1, ("add", "new", "discard"), {"Discard", "Try again", "New picture"}),
                ("closed", 1, ("new", "discard"), {"Discard", "Open as new picture"}),
                ("dialog", 2, ("discard",), {"Discard"}),
                ("elsewhere", 2, ("add", "discard"), {"Discard", "Add results"}),
                ("drawing", 1, ("add", "discard"), {"Discard", "Add result"}),
                ("changed", 1, ("add", "discard"), {"Discard", "Add result"})):
            st.held, st.held_count, st.held_choices = held_reason, count, choices
            refresh()
            self.assertEqual(set(self.shown(actions)), expected, held_reason)
        self.service.decide.side_effect = RuntimeError("Nothing is waiting for that answer.")
        self.shown(actions)["Discard"].invoke()
        self.ws.notice.assert_called_once_with("Nothing is waiting for that answer.")

    def test_progress_cancel_is_dark_once_the_results_are_ready(self):
        self.service.state.held = ""
        canvas_results.progress(self.card)
        cancel = self.card.body.winfo_children()[-1].winfo_children()[1]
        self.assertEqual(cancel["state"], "disabled")

    def test_the_workspace_shows_the_waiting_card_and_esc_leaves_it(self):
        from roodini_photocraft import canvas_bar

        ws = SimpleNamespace(growing=False, bar=SimpleNamespace(service=self.service), sync=Mock())
        self.assertEqual(canvas_bar.Workspace._job_view(ws, self.service.state.snapshot()), "held")
        self.assertIs(canvas_bar.builder("held"), canvas_results.held)
        self.assertFalse(canvas_bar.Workspace.cancel_job(ws))
        self.service.cancel.assert_not_called()


if __name__ == "__main__":
    unittest.main()
