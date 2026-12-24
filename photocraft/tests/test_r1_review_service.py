# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 1 review, service group: Keep counts only the results the picture shows, + More stays on this computer also
when the picture of its results was closed, and Cancel says when a paid request had already gone out and which
picture an Expand worked on. A remote engine is used where the engine matters. No network, no real PhotoCraft."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_r1_money as money  # noqa: E402
import test_r1_results as results  # noqa: E402
from roodini_photocraft.service import Service  # noqa: E402

try:
    import test_r1_hand as hand
except unittest.SkipTest:  # no Tk here: the Cancel notices are skipped, the service checks still run
    hand = None

REMOTE = "studio"


def present(pc):
    return {row["id"] for row, _, _ in pc.rows(pc.artist["layers"])}


class KeepCountsWhatShows(results.Rig):
    """After + More each batch has a folder of its own at the root. A result whose eye is on inside a folder the
    artist switched off is not in the picture, so it does not make Keep refuse."""

    def two_batches(self):
        svc, pc = self.service([results.pixel(3, "Background")])
        self.job(svc, "fill", results.EDIT)  # results 1 and 2, in folder A
        self.job(svc, "fill", results.EDIT)  # + More: results 3 and 4, in folder B above A
        return svc, pc, list(svc.layers)

    def test_a_result_under_a_switched_off_folder_does_not_count_as_visible(self):
        svc, pc, layers = self.two_batches()
        first, _, third, _ = layers
        pc.eye(first.group, False)  # folder A off; result 1's own eye stays on
        pc.eye(third.id, True)  # result 3 on: the picture shows result 3 and no other result
        rows = {row["id"]: row for row in svc.bridge._flat_layers(svc.image)}
        self.assertEqual([Service._seen(rows, layer.id) for layer in layers], [False, False, True, False])
        try:
            note = svc.keep("selected")
        except RuntimeError as err:
            self.fail(f"Keep refused although only result 3 shows: {err}")
        self.assertEqual(note, "Kept result 3, the one visible in PhotoCraft.")
        self.assertEqual({layer.id for layer in layers} & present(pc), {third.id})

    def test_with_both_folders_off_nothing_shows_and_keep_keeps_the_selected_result(self):
        svc, pc, layers = self.two_batches()
        first, _, third, _ = layers
        pc.eye(third.id, True)
        pc.eye(first.group, False)
        pc.eye(third.group, False)  # results 1 and 3 have their eyes on, and neither is in the picture
        note = svc.keep("selected")  # the card's button: "Keep only 1"
        self.assertEqual(note, "Kept result 1. It is hidden in PhotoCraft's Layers panel.")
        self.assertEqual({layer.id for layer in layers} & present(pc), {first.id})

    def test_two_results_that_both_show_still_delete_nothing(self):
        svc, pc, layers = self.two_batches()
        pc.eye(layers[2].id, True)  # results 1 and 3 on, both folders on: two results in the picture
        history, deletes = list(pc.artist["history"]), len(pc.commands("layer.delete"))
        with self.assertRaisesRegex(RuntimeError, Service.SEVERAL_VISIBLE):
            svc.keep("selected")
        self.assertEqual((pc.artist["history"], len(pc.commands("layer.delete"))), (history, deletes))
        self.assertEqual(svc.layers, layers)


class MoreStaysOnThisComputer(money.Studio):
    """+ More runs while results wait. The card then shows no paid line (canvas_cloud.automatic_route) and its hint is
    the plain one, so Automatic must not go to a paid provider, also when the picture of those results was closed and
    the job forgets them. The Automatic switch is on and fal.ai has a key; a remote engine is used."""

    def build(self, **kw):
        svc = super().build(**kw)
        self.app.settings = SimpleNamespace(remote_fibo=True, hidden_models=[], fibo_source=REMOTE)
        return svc

    def waiting(self, *, closed):
        """Results of an earlier Edit wait. ``closed``: their picture was closed and another one is in front."""
        self.build(automatic=True, providers=("fal",))
        svc = self.svc
        old = money.PCImage(self.bridge, "Closed.pcraft", 1) if closed else self.image
        svc.layers, svc.image, svc._choice_kind = [self.local], old, "fill"
        svc._job_base, svc._expected_history, svc._expected_revision = ["Open"], ["Open"], 42
        self.bridge.has_image.side_effect = lambda image: image is not old or not closed
        pc = {"document": {"width": money.SIZE[0], "height": money.SIZE[1]},
              "selection": [money.BOX[0], money.BOX[1], money.BOX[2] - money.BOX[0], money.BOX[3] - money.BOX[1]]}
        for mode, request in (("fill", money.EDIT), ("remove", money.REMOVE)):
            bar = money.fake_bar(svc.cloud, money.AUTO_EDIT if mode == "fill" else "", layers=svc.layers)
            line = money.canvas_cloud.paid_line(bar, mode, pc, prompt=request.get("prompt", ""), values={})
            self.assertEqual(line, "", f"the {mode} card names a paid provider for + More")
        return old

    def test_the_guard_sees_a_first_edit_and_removal_go_to_fal(self):
        for request in (money.EDIT, money.REMOVE):
            with self.subTest(request):
                self.build(automatic=True, providers=("fal",))
                self.job("fill", request)
                self.assertEqual(self.wire.clients, ["fal"])

    def test_more_on_a_picture_still_open_stays_here(self):
        for request, local in ((money.EDIT, "_edit_auto"), (money.REMOVE, "_remove_auto")):
            with self.subTest(request):
                self.waiting(closed=False)
                self.job("fill", request)
                self.assertEqual(self.wire.sent, [])
                getattr(self.svc, local).assert_called_once()
                self.assertEqual(len(self.svc.layers), 2)  # added to the waiting result

    def test_more_after_the_picture_of_the_results_was_closed_stays_here(self):
        for request, local in ((money.EDIT, "_edit_auto"), (money.REMOVE, "_remove_auto")):
            with self.subTest(request):
                self.waiting(closed=True)
                self.job("fill", request)
                self.assertEqual(self.wire.sent, [], "+ More went to a paid provider without a line on the card")
                getattr(self.svc, local).assert_called_once()
                # The closed picture's results are forgotten: the new result is the first of the picture in front.
                self.assertIs(self.svc.image, self.image)
                self.assertEqual(self.svc.layers, [self.local])
                self.assertFalse(any("paid" in notice for notice in self.svc.state.notices), self.svc.state.notices)


@unittest.skipIf(hand is None, "Tk not installed")
class CancelledPaidRequest(hand.Fixture if hand else unittest.TestCase):
    """Cancel does not take back a request already sent to a paid provider: cloud_http keeps reading it on a daemon
    thread and the provider may bill it. While it is out the job's model names the provider (cloud_jobs._Session)."""

    def step(self, **fields):
        self.service.state.snapshot.return_value.update(fields)
        self.ws.sync()

    def end(self, state="cancelled"):
        self.service.busy.return_value = False
        self.step(state=state, model="")  # the session clears the model when the request ends

    def test_a_cancelled_request_to_a_cloud_model_picked_by_hand_names_the_provider(self):
        self.bar._model = lambda: "cloud:openai:gpt-image-2.5-sunburst"  # "This uses OpenAI (paid) and sends ..."
        self.run_job()
        self.step(model="OpenAI", text="Rendering with OpenAI...")
        self.end()
        self.assertEqual(self.toast(), "Cancelled. Nothing was changed in PhotoCraft. "
                                       "OpenAI may still charge for the request already sent.")

    def test_automatic_names_the_adviser_and_the_renderer_it_asked(self):
        self.run_job()
        self.step(model="Anthropic", text="Choosing a method with Anthropic...")
        self.step(model="", text="Choosing a method...")
        self.step(model="fal.ai", text="Rendering with fal.ai...")
        self.end()
        self.assertEqual(self.toast(), "Cancelled. Nothing was changed in PhotoCraft. "
                                       "Anthropic and fal.ai may still charge for the requests already sent.")

    def test_a_cancelled_paid_more_keeps_the_earlier_results_and_says_so(self):
        self.service.layers = [SimpleNamespace(label="OpenAI · GPT Image 2.5 Sunburst · paid")]
        self.run_job()
        self.step(model="OpenAI", text="Rendering with OpenAI...")
        self.end()
        self.assertEqual(self.toast(), "Cancelled. Your earlier results are still here. "
                                       "OpenAI may still charge for the request already sent.")

    def test_cancelled_before_a_request_went_out_nothing_is_said_about_charges(self):
        self.bar._model = lambda: "cloud:openai:gpt-image-2.5-sunburst"
        self.run_job()  # still reading the picture: no request has gone out
        self.step(model="FIBO Edit", text="Painting")  # a local model's name is no provider
        self.end()
        self.assertEqual(self.toast(), hand.canvas_bar.CANCELLED)

    def test_a_paid_run_that_finished_says_nothing_about_the_next_one(self):
        self.run_job()
        self.step(model="OpenAI", text="Rendering with OpenAI...")
        self.end("done")
        self.assertIsNone(self.toast())
        self.run_job()
        self.end()
        self.assertEqual(self.toast(), hand.canvas_bar.CANCELLED)


@unittest.skipIf(hand is None, "Tk not installed")
class CancelledExpandOfAnotherPicture(hand.Fixture if hand else unittest.TestCase):
    """A local Expand grows its picture round by round, and the artist may look at another picture meanwhile: a job
    does not hold the tab. The service takes a stopped Expand back and says what it could not (0.52.0,
    test_v52_results); the notice repeats that, and never guesses from the size of the picture in front."""

    LEFT = ("The canvas of Lake.pcraft has already changed. "
            "To go back, use Undo in PhotoCraft until the old canvas returns.")

    def front(self, name, width, height, **more):
        self.pc["document"] = {"name": name, "width": width, "height": height, **more}
        self.pc["documentKey"] = f"{name} {width} {more}"

    def end(self, left=""):
        self.service.busy.return_value = False
        self.service.state.snapshot.return_value.update(
            state="cancelled", left=left,
            message=f"Cancelled. {left}" if left else "Cancelled - the image was left unchanged.")
        self.ws.sync()

    def test_another_picture_in_front_is_not_said_to_have_grown(self):
        self.run_job("expand")
        self.front("Portrait.pcraft", 1200, 1600)  # Lake is as it was
        self.end()
        self.assertEqual(self.toast(), hand.canvas_bar.CANCELLED)

    def test_another_picture_of_the_old_size_is_not_said_to_be_unchanged(self):
        self.run_job("expand")
        self.front("Lake copy.pcraft", 2000, 1500)  # Lake's first round stayed; this one has Lake's old size
        self.end(self.LEFT)
        self.assertEqual(self.ws.told_here()["text"], f"Cancelled. {self.LEFT}")
        self.assertIsNone(self.toast())

    def test_a_picture_of_the_same_name_in_another_tab(self):
        self.front("Lake.pcraft", 2000, 1500, index=0)  # the watcher's snapshot says the tab where it knows it
        self.run_job("expand")
        self.front("Lake.pcraft", 2400, 1500, index=1)
        self.end()
        self.assertEqual(self.toast(), hand.canvas_bar.CANCELLED)

    def test_back_on_its_own_picture_the_size_decides_again(self):
        self.run_job("expand")
        self.front("Portrait.pcraft", 1200, 1600)
        self.ws.sync()
        self.front("Lake.pcraft", 2000, 1500)
        self.end()
        self.assertEqual(self.toast(), hand.canvas_bar.CANCELLED)


if __name__ == "__main__":
    unittest.main()
