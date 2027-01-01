# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 3, item 24 "Offer me what I usually keep": an Automatic run's results in the order of the artist's own record
(keep_order), and Expand on a shared computer making one Wide and one Close result, with + More after it."""

import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_auto_edit as edits  # noqa: E402
import test_auto_removal as removals  # noqa: E402
import test_canvas_work as frames  # noqa: E402
import test_outpaint as outpaints  # noqa: E402
from roodini_photocraft import canvas_results, canvas_work, keep_order, outpaint, removal_table  # noqa: E402
from roodini_photocraft.bridge import PCImage, PCLayer  # noqa: E402
from roodini_photocraft.edit_plan import AUTO_EDIT  # noqa: E402
from roodini_photocraft.removal_plan import AUTO_REMOVAL  # noqa: E402
from roodini_photocraft.selection import key_for  # noqa: E402
from roodini_photocraft.service import EXPAND_ONE, PICTURE_CHANGED, JobState, Service  # noqa: E402

from roodini.geometry import Rect  # noqa: E402
from roodini.remote_models import FLUX3_KLEIN_ID, LAMA_ID, QWEN21_LIGHTNING_ID, ROREM_ID, TURBO_ID  # noqa: E402

EDIT = ["Qwen", "FIBO Preserve", "FIBO Replace"]
VIEWS = ["Wide · FIBO Turbo", "Close · FIBO Turbo"]
CLOSE_FIRST = "Close · FIBO Turbo is shown first: you kept it 3 of 3 times for this kind of edit."


def kept(label, offered, **extra):
    """A line of the choice log as Service._log_choice writes it."""
    return {"t": 1, "kept": label, "offered": list(offered), "automatic": True, "share": 0.05, **extra}


def write_log(profile, name, rows):
    (profile / name).write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def write_review(profile, name, operation, results, kind=None):
    folder = profile / "canvas-reviews"
    folder.mkdir(exist_ok=True)
    record = {"time": 1, "operation": operation, "results": results}
    if kind:
        record["kind"] = kind
    (folder / f"{name}.json").write_text(json.dumps(record), encoding="utf-8")


class ArrangeTests(unittest.TestCase):
    """keep_order.arrange: the order alone, from the records."""

    def test_a_short_record_keeps_automatics_order(self):
        rows = [kept("FIBO Replace", EDIT)] * 2
        self.assertEqual(keep_order.arrange(EDIT, rows, [], "edit:object"), keep_order.Offer([0, 1, 2]))

    def test_the_result_kept_most_often_for_this_kind_comes_first_and_none_is_dropped(self):
        # The artist's log: FIBO Replace kept four times, each time shown third.
        rows = [kept("FIBO Preserve", ["FIBO Replace", "Qwen", "FIBO Preserve"]), *[kept("FIBO Replace", EDIT)] * 4,
                kept("Qwen", EDIT), kept("none", EDIT), {**kept("Qwen", EDIT), "automatic": False}]
        offer = keep_order.arrange(EDIT, rows, [], "edit:object")
        self.assertEqual(offer.order, [2, 0, 1])   # a tie (one keep each) keeps Automatic's order
        self.assertEqual(offer.note, "FIBO Replace is shown first: you kept it 4 of 6 times for this kind of edit.")

    def test_lines_of_another_kind_do_not_count(self):
        rows = [kept("FIBO Replace", EDIT, kind="edit:look")] * 5 + [kept("Qwen", ["Qwen", "H3"])] * 5
        self.assertEqual(keep_order.arrange(EDIT, rows, [], "edit:object").order, [0, 1, 2])
        self.assertEqual(keep_order.arrange(EDIT, rows, [], "edit:look").order, [2, 0, 1])

    def test_something_taken_out_of_the_whole_photo_says_nothing_about_other_edits_of_it(self):
        """Qwen makes both edits then, so whichever is kept is Qwen's: three of them undid the artist's own order."""
        pair, whole, away = ["Qwen", "H3"], keep_order.edit_kind("Make it night", 1.0), keep_order.edit_kind("Remove the van", 1.0)
        self.assertEqual((whole, keep_order.edit_kind("Remove the van", 0.1)), ("edit:whole", "edit:look"))
        rows = [kept("H3", pair, kind=whole)] * 4 + [kept("Qwen", pair, kind=whole)] + [kept("Qwen", ["Qwen", "Qwen"], kind=away)] * 9
        ratings = [{"kind": away, "method": "Qwen", "rating": 5}] * 9
        offer = keep_order.arrange(pair, rows, ratings, whole)
        self.assertEqual(offer.order, [1, 0])
        self.assertEqual(offer.note, "H3 is shown first: you kept it 4 of 5 times for this kind of edit.")

    def test_a_removal_counts_lines_for_a_selection_the_same_size(self):
        labels = ["RORem", "Qwen"]
        rows = [kept("Qwen", labels, share=0.03)] * 3 + [kept("RORem", labels, share=0.5)] * 9
        with patch.object(removal_table, "SIZES", removals.TABLE):
            offer = keep_order.arrange(labels, rows, [], keep_order.removal_kind(0.035))
        self.assertEqual(offer.order, [1, 0])
        self.assertEqual(offer.note, "Qwen is shown first: you kept it 3 of 3 times for a selection this size.")

    def test_the_artists_stars_outrank_what_was_kept(self):
        rows = [kept("FIBO Replace", EDIT)] * 5
        ratings = [{"operation": "fill", "method": "Qwen", "rating": 5}, {"operation": "fill", "method": "Qwen",
                   "rating": 4}, {"operation": "fill", "method": "FIBO Replace", "rating": 2}]
        offer = keep_order.arrange(EDIT, rows, ratings, "edit:object")
        # Qwen 4.5 stars, FIBO Preserve unrated (3), FIBO Replace 2: stars first, keeps only between equal stars.
        self.assertEqual(offer.order, [0, 1, 2])
        ratings.append({"operation": "fill", "method": "FIBO Preserve", "rating": 5})
        offer = keep_order.arrange(EDIT, rows, ratings, "edit:object")
        self.assertEqual(offer.order, [1, 0, 2])
        self.assertEqual(offer.note, "FIBO Preserve is shown first: you gave it the most stars for this kind of edit.")

    def test_ratings_of_another_tool_or_kind_and_paid_names(self):
        labels = ["Made by fal.ai · paid", "Qwen"]
        ratings = [{"operation": "remove", "method": "fal.ai cloud", "rating": 5}] * 3
        self.assertEqual(keep_order.arrange(labels, [], ratings, "edit:look").order, [0, 1])
        ratings = [{"operation": "fill", "kind": "edit:whole", "method": "Qwen", "rating": 5}] * 3
        self.assertEqual(keep_order.arrange(labels, [], ratings, "edit:look").order, [0, 1])
        ratings = [{"operation": "fill", "method": "fal.ai cloud", "rating": 1}] * 3   # filed under the earlier name
        self.assertEqual(keep_order.arrange(labels, [], ratings, "edit:look").order, [1, 0])

    def test_the_expand_views_by_the_artists_three_keeps(self):
        rows = [kept("Close · FIBO Turbo", VIEWS)] * 3
        offer = keep_order.arrange(VIEWS, rows, [], keep_order.EXPAND)
        self.assertEqual(offer.order, [1, 0])
        self.assertEqual(offer.note, CLOSE_FIRST)

    def test_offer_reads_the_profile_and_survives_broken_lines(self):
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder)
            self.assertEqual(keep_order.offer(EDIT, profile, "edit:object").order, [0, 1, 2])   # no record yet
            lines = "".join(json.dumps(kept("FIBO Replace", EDIT)) + "\n" for _ in range(3))
            (profile / "edit-choices.jsonl").write_text(lines + '{"cut short', encoding="utf-8")
            self.assertEqual(keep_order.offer(EDIT, profile, "edit:object").order, [2, 0, 1])
            five = {"method": "Qwen", "rating": 5}
            write_review(profile, "a", "fill", {"1": five, "2": five, "3": five})
            (profile / "canvas-reviews" / "b.json").write_text("not json", encoding="utf-8")
            self.assertEqual(keep_order.offer(EDIT, profile, "edit:object").order, [0, 2, 1])
            self.assertEqual(keep_order.offer(EDIT, None, "edit:object").order, [0, 1, 2])


class EditOrderTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profile = Path(folder.name)

    def run_auto(self, svc, prompt="Make the sofa mustard yellow."):
        image = PCImage(svc.bridge, "picture.png", 0)
        return image, svc._edit_auto(image, svc.app, prompt, "", None, 7, 1)

    def test_automatic_edits_come_in_the_order_the_artist_keeps(self):
        write_log(self.profile, "edit-choices.jsonl", [kept("FIBO Replace", EDIT)] * 3)
        svc = edits.service(self.profile, {QWEN21_LIGHTNING_ID: "red", TURBO_ID: "blue"})
        image, layers = self.run_auto(svc)
        self.assertEqual([layer.label for layer in layers], ["FIBO Replace", "Qwen", "FIBO Preserve"])
        self.assertEqual([layer.name for layer in layers], [f"Generative Fill ({n})" for n in (1, 2, 3)])
        self.assertEqual([layer.visible for layer in layers], [True, False, False])
        self.assertEqual(image.pending, layers)
        self.assertEqual(svc.state.notices,
                         ["FIBO Replace is shown first: you kept it 3 of 3 times for this kind of edit."])
        self.assertEqual(svc._order_kind, "edit:look")

    def test_two_keeps_are_only_a_hint(self):
        write_log(self.profile, "edit-choices.jsonl", [kept("FIBO Replace", EDIT)] * 2)
        svc = edits.service(self.profile, {QWEN21_LIGHTNING_ID: "red", TURBO_ID: "blue"})
        _image, layers = self.run_auto(svc)
        self.assertEqual([layer.label for layer in layers], EDIT)
        self.assertEqual(svc.state.notices, [])

    def test_more_results_are_never_reordered(self):
        write_log(self.profile, "edit-choices.jsonl", [kept("FIBO Replace", EDIT)] * 3)
        svc = edits.service(self.profile, {QWEN21_LIGHTNING_ID: "red", TURBO_ID: "blue"})
        svc.layers = [object()]   # + More: results are waiting
        _image, layers = self.run_auto(svc)
        self.assertEqual([layer.label for layer in layers], EDIT)


class RemovalOrderTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profile = Path(folder.name)
        pinned = patch.object(removal_table, "SIZES", removals.TABLE)
        pinned.start()
        self.addCleanup(pinned.stop)

    def test_automatic_repairs_come_in_the_order_the_artist_keeps_for_a_selection_this_size(self):
        write_log(self.profile, "removal-choices.jsonl", [kept("Qwen", ["RORem", "Qwen"], share=0.03)] * 3)
        svc = removals.service(self.profile, {ROREM_ID: removals.wall(), QWEN21_LIGHTNING_ID: removals.wall(),
                                              LAMA_ID: removals.wall()})
        image = PCImage(svc.bridge, "picture.png", 0)
        layers = svc._remove(image, {"removal": AUTO_REMOVAL}, 7, 1)
        self.assertEqual([layer.label for layer in layers], ["Qwen", "RORem"])
        self.assertEqual([layer.name for layer in layers], ["Object Removal (1)", "Object Removal (2)"])
        self.assertEqual([layer.visible for layer in layers], [True, False])
        self.assertEqual(svc._order_kind, "remove:1")


class LogTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profile = Path(folder.name)

    def service(self, kind, labels, info):
        svc = Service.__new__(Service)
        svc.state = JobState()
        svc.bridge = SimpleNamespace(profile=self.profile)
        svc._choice_kind, svc._choice_info = kind, info
        svc.layers = [PCLayer(None, "r", Rect(0, 0, 1, 1), b"", label=label) for label in labels]
        return svc

    def test_an_expand_is_logged_with_its_kind(self):
        svc = self.service("expand", VIEWS, {"edit": True, "automatic": True, "share": 0.1, "kind": "expand"})
        svc.state.shown = 1
        svc._log_choice("selected")
        row = json.loads((self.profile / "edit-choices.jsonl").read_text(encoding="utf-8"))
        self.assertEqual((row["kept"], row["offered"], row["kind"]), ("Close · FIBO Turbo", VIEWS, "expand"))

    def test_the_kind_goes_into_the_job_info_once_the_results_are_in(self):
        # Read back by keep_order: the line of a run whose kind is known counts for that kind alone.
        svc = self.service("fill", EDIT, {"edit": True, "automatic": True, "share": 0.1, "kind": "edit:object"})
        svc._log_choice("selected")
        row = json.loads((self.profile / "edit-choices.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(row["kind"], "edit:object")
        self.assertTrue(keep_order._same_kind(row, "edit:object", ["Different", "Labels"]))

    def test_the_review_card_files_stars_with_the_kind(self):
        review = canvas_results._Review(self.profile, 1, "fill", "edit:object")
        review.set(1, "Qwen", 4, "")
        review.save()
        record = json.loads(review.path.read_text(encoding="utf-8"))
        self.assertEqual((record["operation"], record["kind"]), ("fill", "edit:object"))
        plain = canvas_results._Review(self.profile, 2, "remove")   # a batch of no known kind: as before
        plain.set(1, "LaMa", 3, "")
        plain.save()
        self.assertNotIn("kind", json.loads(plain.path.read_text(encoding="utf-8")))
        self.assertEqual(canvas_results._filed_as("Made by fal.ai · paid"), "fal.ai cloud")


class ExpandViewsTests(unittest.TestCase):
    def outpaint(self, app, canvas=outpaints.ARTIST, profile=None, **kw):
        svc, image = outpaints.service(app, *canvas)
        if profile is not None:
            svc.bridge.profile = profile
        return svc, image, svc._outpaint(image, app, {"prompt": "outpaint"}, 7, 1, AUTO_EDIT, **kw)

    def test_views_go_on_from_the_results_already_made(self):
        self.assertEqual(outpaint.views(TURBO_ID, 2, 1), ["close", "wide"])
        self.assertEqual(outpaint.views(TURBO_ID, 2, 2), ["wide", "close"])
        self.assertEqual(outpaint.views(FLUX3_KLEIN_ID, 2, 1), ["close", "close"])

    def test_the_expand_tool_makes_one_wide_and_one_close_result(self):
        app = outpaints.FakeApp()
        svc, _image, layers = self.outpaint(app, both=True)
        self.assertIn(" carried the picture on into the new area.", svc.state.notices[0])  # nobody selected anything
        self.assertEqual([layer.label for layer in layers], VIEWS)
        self.assertEqual([call.seed for call in app.seen], [7, 7, 8])
        _svc, _image, layers = self.outpaint(outpaints.FakeApp(), both=False)
        self.assertEqual([layer.label for layer in layers], ["Wide · FIBO Turbo"])   # an Edit of empty canvas: as asked

    def test_one_result_where_the_computer_offers_one_view(self):
        _svc, _image, layers = self.outpaint(outpaints.FakeApp((FLUX3_KLEIN_ID,)), both=True)
        self.assertEqual([layer.label for layer in layers], ["FLUX 3"])
        size, kept_box = (1224, 1024), (0, 0, 1024, 1024)
        small = outpaints.grown(size, kept_box), outpaints.chosen(size, (1017, 0, 1224, 1024))
        _svc, _image, layers = self.outpaint(outpaints.FakeApp(), canvas=small, both=True)
        self.assertEqual([layer.label for layer in layers], ["FIBO Turbo"])

    def test_more_goes_on_with_the_next_views_and_seeds(self):
        app = outpaints.FakeApp()
        _svc, _image, layers = self.outpaint(app, both=True, first=1)
        self.assertEqual([layer.label for layer in layers], ["Close · FIBO Turbo", "Wide · FIBO Turbo"])
        self.assertEqual([call.seed for call in app.seen], [8, 9, 9])

    def test_the_view_the_artist_keeps_comes_first(self):
        with tempfile.TemporaryDirectory() as folder:
            write_log(Path(folder), "edit-choices.jsonl", [kept("Close · FIBO Turbo", VIEWS)] * 3)
            svc, image, layers = self.outpaint(outpaints.FakeApp(), profile=Path(folder), both=True)
            self.assertEqual([layer.label for layer in layers], ["Close · FIBO Turbo", "Wide · FIBO Turbo"])
            self.assertEqual([layer.visible for layer in layers], [True, False])
            self.assertEqual(image.pending, layers)
            self.assertEqual(svc._order_kind, keep_order.EXPAND)
            self.assertIn(CLOSE_FIRST, svc.state.notices)
            # + More's results go after the earlier ones, as drawn.
            svc, _image, layers = self.outpaint(outpaints.FakeApp(), profile=Path(folder), both=True, first=2)
            self.assertEqual([layer.label for layer in layers], VIEWS)


class ExpandMoreTests(unittest.TestCase):
    """+ More after an Expand on a shared computer, through the real job (test_canvas_work's doubles)."""

    setUp = frames.ExpansionTests.setUp

    def finish(self, image):
        self.assertIs(image, self.image)
        self.assertTrue(image.pending)
        history = self.bridge.history.return_value
        self.bridge.history.return_value = ["Open", "Canvas", "Layers"] if history == ["Open"] else [*history, "More"]
        self.doc["revision"] += 2
        image.steps += 1

    def expand(self):
        self.svc._follow_now = lambda: ""
        self.image.steps = 0   # each job reads its picture afresh (a new PCImage) and counts its own steps
        self.request.document = key_for(0, self.doc)   # the card's key follows the picture (Workspace.sync)
        self.svc._job("fill", self.params)
        self.assertEqual(self.svc.state.state, "done", self.svc.state.message)

    def test_more_draws_the_first_runs_frame_again_on_the_grown_canvas(self):
        self.expand()
        self.assertEqual(self.svc._choice_kind, "expand")
        self.assertEqual(self.svc.expand_more(), "")
        frame = self.svc._expand_frame
        self.assertEqual(frame["margins"], (0, 0, 64, 0))
        first = list(self.svc.layers)
        self.expand()   # + More
        self.svc.client.run.assert_called_once_with("image.crop", x=0, y=0, width=384, height=240)   # grown once
        self.assertEqual(self.bridge.finish.call_count, 2)
        self.assertEqual(len(self.svc.layers), 2)
        self.assertEqual(self.svc.layers[0], first[0])
        self.assertEqual(self.svc.layers[1].name, "Generative Expand: more beach · FIBO Turbo (2)")
        self.assertFalse(self.svc.layers[1].visible)
        self.assertEqual(self.svc._choice_kind, "expand")
        self.assertIs(self.svc._expand_frame, frame)
        visible = self.engine.seen[1][0]
        self.assertEqual(visible.size, (384, 240))
        self.assertEqual(visible.getpixel((360, 120))[3], 0)   # the new area empty again, not the first result
        self.assertEqual([row[3] for row in self.engine.seen], [37, 38])   # the next seed

    def test_more_refuses_another_frame_and_after_this_computers_own_expand(self):
        self.expand()
        other = canvas_work.CanvasRequest(margins=(0, 0, 96, 0), document=self.request.document)
        self.params["_canvas_request"] = other
        self.svc._job("fill", self.params)
        self.assertEqual(self.svc.state.state, "error")
        self.assertEqual((len(self.engine.seen), len(self.svc.layers), self.bridge.finish.call_count), (1, 1, 1))
        self.svc._expand_frame = None   # as after this computer's own Expand or results opened as a new picture
        self.assertEqual(self.svc.expand_more(), EXPAND_ONE)

    def test_a_dark_more_after_the_picture_changed(self):
        self.expand()
        history, revision = self.bridge.history.return_value, self.svc._expected_revision
        self.assertEqual(self.svc._more_blocked(self.image, history, revision), "")
        self.assertEqual(self.svc._more_blocked(self.image, [*history, "Brush"], revision + 1), PICTURE_CHANGED)
        self.svc._expand_frame = None   # nothing + More could add: no reason of this kind (expand_more says why)
        self.assertEqual(self.svc._more_blocked(self.image, [*history, "Brush"], revision + 1), "")

    def test_the_frame_ends_with_the_batch_and_comes_back_with_redo(self):
        self.expand()
        frame = self.svc._expand_frame
        self.svc.restore_view = Mock()
        self.svc._clear_choices("undone")
        self.assertIsNone(self.svc._expand_frame)
        self.assertIs(self.svc._last_batch["expand_frame"], frame)
        self.svc._operation_lock = threading.Lock()
        self.svc.busy = lambda: False
        for layer, number in zip(self.svc._last_batch["layers"], (20,), strict=False):
            layer.id = number
        view = {"session": {"active": 0}, "document": {"name": "Bay.png", "layers": [{"id": 20}]}}
        self.svc._look_for_redo(view)
        self.svc._look_for_redo(view)
        self.assertIs(self.svc._expand_frame, frame)
        self.assertEqual(self.svc.expand_more(), "")


class CardTests(unittest.TestCase):
    def results(self, mode, tab, more="", kind="expand"):
        bar = SimpleNamespace(tab=SimpleNamespace(get=lambda: tab), go=SimpleNamespace(disabled=False),
                              _model=lambda: AUTO_EDIT)
        card = SimpleNamespace(ws=SimpleNamespace(mode=mode, notice=Mock()), bar=bar)
        service = SimpleNamespace(_choice_kind=kind, expand_more=lambda: more, busy=lambda: False, layers=[object()])
        results = canvas_results._Results.__new__(canvas_results._Results)
        results.card, results.service, results.more = card, service, Mock(cget=Mock(return_value="+ More"))
        return results

    def test_more_after_an_expand_on_a_shared_computer(self):
        self.assertTrue(self.results("expand", "fill").can_append())
        self.assertFalse(self.results("expand", "expand", EXPAND_ONE).can_append())   # this computer's own Expand
        self.assertFalse(self.results("expand", "fill", kind="fill").can_append())
        self.assertTrue(self.results("fill", "fill", kind="fill").can_append())
        self.assertEqual(self.results("expand", "fill")._more_tip(), canvas_results.EXPAND_MORE_TIP)

    def test_a_dark_more_says_why_after_an_expand(self):
        results = self.results("expand", "expand", EXPAND_ONE)
        with patch.object(canvas_results.cw, "enable") as enable:
            results._more_state(False)
        self.assertEqual(enable.call_args.args[1:3], (False, EXPAND_ONE))
        results = self.results("expand", "fill")
        with patch.object(canvas_results.cw, "enable") as enable:
            results._more_state(False)
        self.assertEqual(enable.call_args.args[1:3], (True, ""))


class SubmitTests(unittest.TestCase):
    def setUp(self):
        from roodini_photocraft import canvas_submit

        self.submit = canvas_submit.submit
        ws = self.ws = Mock(active=True, pending=False, document_key="doc", selection_key="mask", mode="expand")
        bar = ws.bar
        bar.tab.get.return_value = ws._tab.return_value = "fill"
        bar.watcher.snapshot.return_value = {"connected": True, "documentKey": "doc", "selectionKey": "mask",
                                             "document": {"name": "Bay.png"}}
        bar.go.disabled = False
        bar.refresher.get.return_value = {}
        bar._model.return_value = AUTO_EDIT
        bar.variation_count.return_value = 1
        bar.settings_view.generation_options.return_value = {}
        service = self.service = bar.service
        service.busy.return_value = False
        service.layers = [object()]
        service._choice_kind = "expand"
        service.expand_more.return_value = ""
        service._expand_frame = {"margins": (0, 0, 64, 0)}
        service.app_for.return_value.settings.remote_fibo = True
        ws.drafts = {"expand": Mock()}
        ws.drafts["expand"].get.return_value = ""
        ws.settings = {"expand": {}}
        view = patch("roodini_photocraft.canvas_submit.layer_scope.view",
                     return_value=SimpleNamespace(blocked="", params={}))
        view.start()
        self.addCleanup(view.stop)

    def test_more_sends_the_first_runs_frame(self):
        self.submit(self.ws)
        kind, params = self.service.start.call_args.args
        self.assertEqual(kind, "fill")
        self.assertEqual(params["_canvas_request"].margins, (0, 0, 64, 0))
        self.assertEqual((params["model"], params["prompt"]), (AUTO_EDIT, "outpaint"))

    def test_more_that_cannot_add_says_why(self):
        self.service.expand_more.return_value = EXPAND_ONE
        self.submit(self.ws)
        self.service.start.assert_not_called()
        self.ws.notice.assert_called_with(EXPAND_ONE)


if __name__ == "__main__":
    unittest.main()
