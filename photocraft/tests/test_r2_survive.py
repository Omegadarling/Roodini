# SPDX-License-Identifier: Apache-2.0
"""Round 2, survive (#13 with Codex C5 and P6): the results card survives Undo, Save As and a long session, and Roodini
never mixes up two pictures with the same name.

The real Service and PhotoCraftBridge run against round 1's in-memory PhotoCraft (test_r1_results.Editor), extended
with a History cap, Redo, Save As, closing a tab and the multi-select delete. Like PhotoCraft, it gives every layer an
id no other open picture has."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_first_edit_revision as keepwork  # noqa: E402 (held, answer: a job whose results wait for the artist)
import test_r1_results as results  # noqa: E402
from roodini_photocraft import menu  # noqa: E402
from roodini_photocraft import service as service_module  # noqa: E402
from roodini_photocraft.bridge import (  # noqa: E402
    PCImage,
    PictureGone,
    PicturesAlike,
    history_added,
    history_dropped,
)
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.service import (  # noqa: E402
    CANVAS_STAYS,
    DISCARDED,
    MORE_ELSEWHERE,
    PICTURE_CHANGED,
    PICTURE_CLOSED,
    RESULTS_GONE,
    RESULTS_UNDONE,
    TWO_ALIKE,
)

EDIT, REMOVAL, SIZE = results.EDIT, results.REMOVAL, results.SIZE
pixel, folder = results.pixel, results.folder
WRITES = {"layer.copyToDocument", "layer.delete", "layer.setProps", "layer.moveTo", "history.deleteState",
          "history.selectSnapshot", "image.crop", "layer.new.group"}


def ids_in(doc):
    return {row["id"] for row, _, _ in results.Editor.rows(doc["layers"])}


class Rig(results.Rig):
    def look(self, svc, pc, times=2):
        """The menu watcher's looks at PhotoCraft (menu.Watcher.on_view), about 0.4 s apart."""
        for _ in range(times):
            svc.follow_results(pc.call("ui.inspect"))

    def writes(self, pc, since=0):
        return [(command, params) for command, params in pc.log[since:] if command in WRITES]

    def picture(self, pc, name, path=None, layers=None):
        """Another picture the artist opened: a tab after the others, its layers with ids no other picture has."""
        front = pc.active
        doc = pc._new_doc(name, SIZE, layers or [pixel(next(pc.ids), "Background")], path=path)
        doc["active"] = doc["layers"][0]["id"]
        pc._step(doc, "Open")
        pc.active = front
        return doc

    def during(self, svc, action):
        """``action`` runs while the job's model works, before its results go in."""
        stage = svc.app._stage

        def staged(image, count, name, *args):
            action()
            return stage(image, count, name, *args)

        svc.app._stage = staged


class HistoryArithmeticTests(unittest.TestCase):
    def test_dropped(self):
        self.assertEqual(history_dropped(["a", "b"], ["a", "b"]), 0)
        self.assertEqual(history_dropped(["b", "c"], ["a", "b", "c"]), 1)
        self.assertEqual(history_dropped(["Brush Tool"] * 49, ["Brush Tool"] * 50), 1)
        self.assertIsNone(history_dropped(["a", "x"], ["a", "b"]))
        self.assertIsNone(history_dropped([], ["a"]))  # the whole History gone is not "dropped"

    def test_added(self):
        self.assertEqual(history_added(["a", "b", "R"], ["a", "b"], 1), 0)
        self.assertEqual(history_added(["b", "R"], ["a", "b"], 1), 1)  # at the cap the oldest fell off
        self.assertEqual(history_added(["Brush Tool"] * 50, ["Brush Tool"] * 50, 1), 1)
        self.assertIsNone(history_added(["a", "b", "S", "R"], ["a", "b"], 1))  # an artist's step slipped in
        self.assertIsNone(history_added(["a"], ["a", "b"], 1))
        self.assertIsNone(history_added(["R"], ["a"], 1))  # the boundary itself fell off
        self.assertEqual(history_added(["a", "R", "S"], ["a"], 2), 0)


class FindThePictureTests(Rig):
    """PhotoCraftBridge._find: the fast path is unchanged; every other rule fails closed."""

    def test_the_fast_path_reads_nothing_more(self):
        pc, bridge = self.editor()
        image = bridge.track(bridge.active_image())
        pc.log.clear()
        self.assertEqual(bridge._find(image)["index"], 0)
        self.assertEqual([command for command, _ in pc.log], ["ui.inspect"])

    def test_a_twin_that_moved_into_the_closed_pictures_tab_is_not_taken_for_it(self):
        pc, bridge = self.editor()
        pc.artist["name"] = "hero.png"
        twin = self.picture(pc, "hero.png")
        image = bridge.track(bridge.active_image())
        pc.close(pc.artist)  # the twin is now in tab 0, under the same name
        self.assertIs(pc.docs[0], twin)
        with self.assertRaises(PictureGone):
            bridge.confirm(image)

    def test_a_picture_among_twins_is_told_apart_by_its_layers(self):
        pc, bridge = self.editor()
        other = pc.artist
        first = self.picture(pc, "hero.png")
        second = self.picture(pc, "hero.png")
        pc.active = 2
        image = bridge.track(bridge.active_image())
        pc.close(other)  # both twins move one place up
        self.assertEqual(int(bridge.confirm(image)["index"]), pc.docs.index(second))
        self.assertEqual(image.index, 1)
        self.assertIsNot(pc.docs[image.index], first)

    def test_two_that_cannot_be_told_apart_are_left_alone(self):
        pc, bridge = self.editor()
        pc.artist["name"], pc.artist["path"] = "hero.png", None
        self.picture(pc, "hero.png")
        image = PCImage(bridge, "hero.png", 7)  # nothing known about its layers
        with self.assertRaises(PicturesAlike):
            bridge._find(image)

    def test_two_files_of_one_name_are_told_apart_by_their_file(self):
        pc, bridge = self.editor()
        pc.artist["name"], pc.artist["path"] = "IMG_0001.JPG", "C:/Client A/IMG_0001.JPG"
        self.picture(pc, "IMG_0001.JPG", "C:/Client B/IMG_0001.JPG")
        image = PCImage(bridge, "IMG_0001.JPG", 9, path="C:/Client B/IMG_0001.JPG")
        self.assertEqual(int(bridge._find(image)["index"]), 1)

    def test_save_as_in_place_is_followed_by_its_layers(self):
        pc, bridge = self.editor()
        image = bridge.track(bridge.active_image())
        pc.save_as("photo.png", "C:/art/photo.png")
        self.assertEqual(int(bridge._find(image)["index"]), 0)
        self.assertEqual((image.name, image.path, image.renamed), ("photo.png", "C:/art/photo.png", True))

    def test_a_picture_that_holds_none_of_its_layers_is_gone(self):
        pc, bridge = self.editor()
        image = bridge.track(bridge.active_image())
        pc.save_as("photo.png", None)
        pc.artist["layers"] = [pixel(next(pc.ids), "Other")]
        with self.assertRaises(PictureGone):
            bridge._find(image)


class DuringAJobTests(Rig):
    """Codex C5 and P6: the results never go into another picture."""

    def test_closing_the_jobs_picture_puts_nothing_into_its_twin(self):
        svc, pc = self.service()
        pc.artist["name"] = "hero.png"
        twin = self.picture(pc, "hero.png")
        before = (list(twin["history"]), ids_in(twin))
        self.during(svc, lambda: pc.close(pc.artist))
        # Round 2 keep work: the finished results are held and the artist is asked; nothing goes into the twin.
        thread = keepwork.held(svc, "fill", EDIT)
        self.assertEqual(svc.state.held, "closed")
        keepwork.answer(svc, thread, "discard")
        self.assertEqual(svc.state.message, DISCARDED)
        self.assertEqual((twin["history"], ids_in(twin)), before)
        self.assertEqual([p for c, p in pc.log if c == "layer.copyToDocument" and p["document"] == 0], [])
        self.assertEqual(svc.layers, [])

    def test_a_new_picture_opened_in_its_place_gets_nothing(self):
        svc, pc = self.service()

        def close_and_open():
            pc.close(pc.artist)
            pc.active = None
            self.picture(pc, "photo.pcraft", "C:/art/photo.pcraft")
            pc.active = 0

        self.during(svc, close_and_open)
        thread = keepwork.held(svc, "fill", EDIT)
        self.assertEqual(svc.state.held, "closed")
        keepwork.answer(svc, thread, "discard")
        self.assertEqual(svc.state.message, DISCARDED)
        self.assertEqual(pc.docs[0]["history"], ["Open"])

    def test_save_as_during_a_job_the_results_land_in_the_renamed_picture(self):
        for params in (EDIT, REMOVAL):
            with self.subTest(params=params):
                svc, pc = self.service()
                self.during(svc, lambda pc=pc: pc.save_as("photo.png", "C:/art/photo.png"))
                self.job(svc, "fill", params)
                self.assertEqual(svc.image.name, "photo.png")
                self.assertTrue({layer.id for layer in svc.layers} <= ids_in(pc.artist))

    def test_a_stroke_during_the_insertion_is_never_collapsed_or_rewound(self):
        svc, pc = self.service()
        base = list(pc.artist["history"])
        run = pc.run

        def stroke_after_the_copy(command, **params):
            reply = run(command, **params)
            if command == "layer.copyToDocument" and params["document"] == 0:
                pc._step(pc.artist, "Brush Tool")  # the artist paints while the result goes in
            return reply

        pc.run = stroke_after_the_copy
        self.job(svc, "fill", REMOVAL)
        pc.run = run
        self.assertEqual(pc.artist["history"], [*base, "Duplicate Layer", "Brush Tool"])
        self.assertEqual(svc._expected_history, [])  # not the job's alone: nothing to take back
        svc.keep("none")
        self.assertEqual(pc.artist["history"], [*base, "Duplicate Layer", "Brush Tool", "Delete Layers"])
        self.assertFalse({layer.id for layer in svc.layers} & ids_in(pc.artist))

    def test_each_job_counts_the_steps_it_adds(self):
        for kind, params, steps in (("fill", EDIT, 1), ("fill", REMOVAL, 1),
                                    ("expand", {"prompt": "", "left": 8, "variations": 1}, 2)):
            with self.subTest(kind=kind, params=params):
                svc, _pc = self.service()
                image = {}
                track = svc.bridge.track
                svc.bridge.track = lambda found, track=track, image=image: image.setdefault("it", track(found))
                self.job(svc, kind, params)
                self.assertEqual(image["it"].steps, steps)

    def test_no_collapsed_step_is_named_roodini(self):
        svc, pc = self.service()
        self.job(svc, "expand", {"prompt": "", "left": 8, "variations": 1})
        self.assertEqual(pc.artist["history"][-1], "Roodini result")
        self.assertNotIn("Roodini", pc.artist["history"])  # the menu watcher deletes a step of that name


class TheCardFollowsTests(Rig):
    """Undo, Redo, Save As, closing and deleting in PhotoCraft while results wait."""

    def test_ctrl_z_on_the_results_closes_the_card_and_says_so(self):
        svc, pc = self.service()
        self.job(svc, "fill", REMOVAL)
        layers = list(svc.layers)
        pc.undo()
        since = len(pc.log)
        self.look(svc, pc, 1)
        self.assertEqual(svc.layers, layers)  # one look is not enough
        self.look(svc, pc, 1)
        self.assertEqual(svc.layers, [])
        note = svc.state.snapshot()["reviewNote"]
        self.assertEqual((note["text"], note["seq"]), (RESULTS_UNDONE, 1))
        self.assertEqual(self.writes(pc, since), [])
        self.look(svc, pc, 3)
        self.assertEqual(svc.state.snapshot()["reviewNote"]["seq"], 1)  # said once

    def test_redo_brings_the_card_back_and_keep_is_then_one_step(self):
        svc, pc = self.service()
        self.job(svc, "fill", REMOVAL)
        layers, labels = list(svc.layers), list(svc.state.variations)
        pc.undo()
        self.look(svc, pc)
        pc.redo()
        self.look(svc, pc)
        self.assertEqual((svc.layers, svc.state.variations), (layers, labels))
        # Redo brought back the very History the batch left (live, round 3): the batch is whole again, so + More can
        # add to it and Keep makes the batch's own step the kept result, still one step.
        self.look(svc, pc)
        self.assertEqual(svc.state.snapshot().get("moreBlocked") or "", "")
        before = list(pc.artist["history"])
        kept = layers[0]
        svc.keep("selected")
        self.assertEqual(len(pc.artist["history"]), len(before))
        self.assertEqual(pc.artist["history"][:-1], before[:-1])
        self.assertEqual(pc.parent(kept.id), None)
        self.assertEqual(pc.row(kept.id)["name"], "Object Removal · RORem")
        self.assertFalse({layer.id for layer in layers[1:]} & ids_in(pc.artist))
        self.assertNotIn(kept.group, ids_in(pc.artist))  # no empty folder left behind

    def test_the_picture_closed_while_results_wait(self):
        svc, pc = self.service()
        self.job(svc, "fill", REMOVAL)
        self.picture(pc, "other.png")
        pc.close(pc.artist)
        self.look(svc, pc)
        self.assertEqual(svc.layers, [])
        self.assertEqual(svc.state.snapshot()["reviewNote"]["text"], PICTURE_CLOSED)

    def test_keep_pressed_after_the_picture_closed_says_so_and_writes_nothing(self):
        svc, pc = self.service()
        self.job(svc, "fill", REMOVAL)
        self.picture(pc, "other.png")
        pc.close(pc.artist)
        since = len(pc.log)
        self.assertEqual(svc.keep("selected"), PICTURE_CLOSED)
        self.assertEqual(self.writes(pc, since), [])

    def test_all_results_deleted_by_hand(self):
        svc, pc = self.service([pixel(3, "Background")])
        self.job(svc, "fill", REMOVAL)
        pc.confirm_folders = False  # the artist answered PhotoCraft's Delete Group dialog
        pc.run("layer.delete", layer=svc.layers[0].group)
        self.look(svc, pc)
        self.assertEqual(svc.state.snapshot()["reviewNote"]["text"], RESULTS_GONE)

    def test_a_result_deleted_by_hand_leaves_the_rest_in_review(self):
        svc, pc = self.service()
        self.job(svc, "fill", REMOVAL)
        first, second, third = svc.layers
        pc.run("layer.delete", layer=second.id)
        self.look(svc, pc)
        self.assertEqual(svc.layers, [first, third])
        self.assertEqual(len(svc.state.variations), 2)

    def test_an_eye_clicked_in_photocraft_moves_the_shown_result(self):
        svc, pc = self.service()
        self.job(svc, "fill", REMOVAL)
        first, _, third = svc.layers
        pc.eye(first.id, False)
        pc.eye(third.id, True)
        self.look(svc, pc, 1)
        self.assertEqual(svc.state.shown, 2)

    def test_gone_is_never_concluded_from_a_failed_or_layerless_reply(self):
        svc, pc = self.service()
        self.job(svc, "fill", REMOVAL)
        layers = list(svc.layers)
        pc.undo()
        svc.bridge.presence = Mock(side_effect=ControlError("PhotoCraft is busy"))
        self.look(svc, pc, 4)
        self.assertEqual(svc.layers, layers)
        del svc.bridge.presence
        view = pc.call("ui.inspect")
        del view["document"]["layers"]
        for _ in range(3):
            svc.follow_results(view)
        self.assertEqual(svc.layers, layers)

    def test_a_look_waits_for_keep_and_never_blocks_it(self):
        svc, pc = self.service()
        self.job(svc, "fill", REMOVAL)
        layers = list(svc.layers)
        pc.undo()
        with svc._operation_lock:  # Keep or a thumbnail is running
            self.look(svc, pc, 3)
            self.assertEqual(svc.layers, layers)
        self.look(svc, pc, 1)
        self.assertEqual(svc.layers, [])

    def test_save_as_while_results_wait_then_discard_is_one_step_that_undo_takes_back(self):
        svc, pc = self.service()
        self.job(svc, "fill", REMOVAL)
        layers = list(svc.layers)
        before = list(pc.artist["history"])
        pc.save_as("photo.png", "C:/art/photo.png")
        self.look(svc, pc)
        self.assertEqual((svc.layers, svc.image.name), (layers, "photo.png"))
        svc.keep("none")
        self.assertEqual(pc.artist["history"], [*before, "Delete Layers"])
        self.assertFalse(({layer.id for layer in layers} | {layers[0].group}) & ids_in(pc.artist))
        pc.undo()
        self.assertTrue({layer.id for layer in layers} <= ids_in(pc.artist))

    def test_save_as_then_a_change_keep_leaves_one_step_no_folder_and_no_number(self):
        svc, pc = self.service()
        self.job(svc, "fill", REMOVAL)
        kept = svc.layers[0]
        pc.save_as("photo.png", None)
        pc._step(pc.artist, "Deselect")  # anything done in the picture since
        before = list(pc.artist["history"])
        svc.keep("selected")
        self.assertEqual(pc.artist["history"], [*before, "Keep result"])
        self.assertEqual((pc.parent(kept.id), pc.row(kept.id)["name"]), (None, "Object Removal · RORem"))
        self.assertEqual(pc.root_names(), ["Object Removal · RORem", "Logos", "Background"])


class DiscardIsOneStepTests(Rig):
    """Decision 1: Discard is one History step, every time; one Undo brings all results back."""

    def test_after_a_change_discard_is_one_step_and_one_undo_brings_all_back(self):
        svc, pc = self.service()
        self.job(svc, "fill", REMOVAL)
        layers = list(svc.layers)
        pc._step(pc.artist, "Deselect")
        before = list(pc.artist["history"])
        svc.keep("none")
        self.assertEqual(pc.artist["history"], [*before, "Delete Layers"])
        self.assertNotIn(layers[0].group, ids_in(pc.artist))
        pc.undo()
        self.assertTrue({layer.id for layer in layers} | {layers[0].group} <= ids_in(pc.artist))

    def test_a_host_without_the_multi_select_deletes_one_by_one_made_one_step(self):
        svc, pc = self.service()
        self.job(svc, "fill", REMOVAL)
        first = svc.layers[0]
        pc.run("layer.moveTo", layer=first.id, target=first.group, position="above")  # two places to delete
        pc.multi_select = False
        before = list(pc.artist["history"])
        svc.keep("none")
        self.assertEqual(pc.artist["history"], [*before, "Discard results"])
        self.assertFalse(({layer.id for layer in svc.layers} | {first.id, first.group}) & ids_in(pc.artist))

    def test_a_folder_goes_with_its_layers_without_photocrafts_delete_group_dialog(self):
        # Live (round 3): layer.delete of a folder alone waits for PhotoCraft's Delete Group dialog and deletes
        # nothing; the folder selected with all its layers goes at once. Discard (and Discard after Bring back) did the
        # first and left the results in the picture with the dialog open.
        svc, pc = self.service()
        self.job(svc, "fill", REMOVAL)
        layers = list(svc.layers)
        group = layers[0].group
        before = list(pc.artist["history"])
        svc.keep("none")
        self.assertEqual(pc.artist["history"], [*before, "Delete Layers"])
        self.assertFalse(({layer.id for layer in layers} | {group}) & ids_in(pc.artist))
        self.assertEqual(pc.artist["selected"], [3])  # the layer the artist had chosen, no result (test_v53_layers)
        selects = [params["layers"] for command, params in pc.log if command == "layer.select" and "layers" in params]
        self.assertEqual(set(selects[-1]), {layer.id for layer in layers} | {group})

    def test_a_folder_with_an_artists_layer_stays(self):
        svc, pc = self.service()
        self.job(svc, "fill", REMOVAL)
        group = svc.layers[0].group
        sketch = pixel(next(pc.ids), "Sketch")
        pc.row(group)["children"].append(sketch)
        pc._step(pc.artist, "Layer Order")
        svc.keep("none")
        self.assertEqual([row["id"] for row in pc.row(group)["children"]], [sketch["id"]])

    def test_a_result_moved_out_by_the_artist_stays_where_it_is(self):
        svc, pc = self.service()
        self.job(svc, "fill", REMOVAL)
        first = svc.layers[0]
        pc.run("layer.moveTo", layer=first.id, target=first.group, position="above")
        svc.keep("selected")
        self.assertEqual(pc.parent(first.id), None)
        self.assertNotIn(first.group, ids_in(pc.artist))

    def test_expand_discard_after_a_change_keeps_the_canvas_and_says_so(self):
        svc, pc = self.service()
        self.job(svc, "expand", {"prompt": "", "left": 8, "variations": 1})
        pc._step(pc.artist, "Brush Tool")  # a Deselect is no change of the picture (test_v52_results)
        self.assertEqual(svc.keep("none"), CANVAS_STAYS)
        self.assertEqual(pc.artist["width"], SIZE[0] + 8)

    def test_expand_discard_unchanged_still_rewinds(self):
        svc, pc = self.service()
        base = list(pc.artist["history"])
        self.job(svc, "expand", {"prompt": "", "left": 8, "variations": 1})
        self.assertEqual(svc.keep("none"), "")
        self.assertEqual((pc.artist["history"], pc.artist["width"]), (base, SIZE[0]))

    def test_keep_with_two_pictures_alike_changes_neither(self):
        svc, pc = self.service()
        self.job(svc, "fill", REMOVAL)
        svc.bridge.presence = Mock(return_value="alike")
        since = len(pc.log)
        with self.assertRaisesRegex(RuntimeError, TWO_ALIKE):
            svc.keep("none")
        self.assertEqual(self.writes(pc, since), [])
        self.assertTrue(svc.layers)


class LongSessionTests(Rig):
    """A full History (PhotoCraft keeps 50 states; here fewer): the oldest states fall off, nothing else changes."""

    def full(self, cap=8):
        svc, pc = self.service()
        pc.cap = cap
        while len(pc.artist["history"]) < cap:
            pc._step(pc.artist, "Brush Tool")
        return svc, pc

    def test_more_thumbnails_and_keep_work_at_the_cap(self):
        svc, pc = self.full()
        self.job(svc, "fill", EDIT)
        self.assertTrue(svc._expected_history)
        self.job(svc, "fill", EDIT)  # + More: no "The picture changed"
        self.assertEqual(len(svc.layers), 4)
        svc.show_variation(2)
        svc.show_variation(3)
        self.assertTrue(svc._expected_history)
        kept = svc.layers[3]
        svc.keep("selected")
        self.assertEqual(pc.artist["history"].count("Duplicate Layer"), 1)
        self.assertEqual(pc.artist["history"][-1], "Duplicate Layer")
        self.assertEqual(pc.root_names(), ["Generative Fill", "Logos", "Background"])
        self.assertEqual(pc.artist["layers"][0]["id"], kept.id)

    def test_more_refuses_with_its_reason_after_a_change(self):
        svc, pc = self.full()
        self.job(svc, "fill", EDIT)
        pc._step(pc.artist, "Brush Tool")
        svc._job("fill", dict(EDIT))
        self.assertIn(PICTURE_CHANGED, svc.state.message)


class WhereAndMoreTests(Rig):
    """The card says where its picture is, and + More why it is dark."""

    def test_more_is_dark_with_its_reason(self):
        svc, pc = self.service()
        self.job(svc, "fill", EDIT)
        self.look(svc, pc, 1)
        self.assertEqual(svc.state.snapshot()["moreBlocked"], "")
        pc._step(pc.artist, "Brush Tool")
        self.look(svc, pc, 1)
        self.assertEqual(svc.state.snapshot()["moreBlocked"], PICTURE_CHANGED)
        self.picture(pc, "Lake.pcraft")
        pc.active = 1
        self.look(svc, pc, 1)
        st = svc.state.snapshot()
        self.assertEqual((st["reviewWhere"], st["moreBlocked"]),
                         ("photo.pcraft", MORE_ELSEWHERE.format(name="photo.pcraft")))
        self.assertTrue(svc.layers)

    def test_a_twin_name_adds_the_folder(self):
        svc, pc = self.service()
        pc.artist["path"] = "C:/Client B/photo.pcraft"
        self.job(svc, "fill", EDIT)
        self.picture(pc, "photo.pcraft", "C:/Client A/photo.pcraft")
        pc.active = 1
        self.look(svc, pc, 1)
        self.assertEqual(svc.state.snapshot()["reviewWhere"], "photo.pcraft (Client B)")

    def test_keep_in_a_background_picture_with_a_twin_acts_only_on_theirs(self):
        svc, pc = self.service()
        pc.artist["name"], pc.artist["path"] = "hero.png", None
        twin = self.picture(pc, "hero.png")
        self.job(svc, "fill", REMOVAL)
        pc.active = 1
        before = (list(twin["history"]), ids_in(twin))
        svc.keep("none")
        self.assertEqual((twin["history"], ids_in(twin)), before)
        self.assertFalse({layer.id for layer in svc.layers} & ids_in(pc.artist))


class WatcherRenameTests(unittest.TestCase):
    def watcher(self):
        watcher = menu.Watcher(Mock(), lambda _action: None)
        watcher._own, watcher._seen = {(0, "a.png"): 2}, {(0, "a.png"): 7}
        return watcher

    def test_pick_counts_move_to_a_tab_renamed_in_place(self):
        watcher = self.watcher()
        watcher._follow([{"index": 0, "name": "b.png", "revision": 7}])
        self.assertEqual(watcher._own, {(0, "b.png"): 2})

    def test_another_picture_in_that_place_gets_no_count(self):
        watcher = self.watcher()
        watcher._follow([{"index": 0, "name": "b.png", "revision": 3}])
        self.assertEqual(watcher._own, {})

    def test_a_tab_of_the_same_name_still_takes_it_first(self):
        watcher = self.watcher()
        watcher._follow([{"index": 0, "name": "b.png", "revision": 7}, {"index": 1, "name": "a.png", "revision": 9}])
        self.assertEqual(watcher._own, {(1, "a.png"): 2})

    def test_poll_tells_every_look(self):
        client = Mock()
        client.call.return_value = {"session": {"active": None, "documents": []}}
        watcher = menu.Watcher(client, lambda _action: None)
        seen = []
        watcher.on_view = seen.append
        watcher.poll()
        watcher.on_view = Mock(side_effect=RuntimeError("never stops the watcher"))
        watcher.poll()
        self.assertEqual(len(seen), 1)


@unittest.skipIf(results.tk is None, "Tk not installed")
class CardTests(results.KeepButtonTests):
    """The results card: where its picture is, and a dark + More with its reason."""

    def test_more_is_dark_with_its_reason_and_the_position_names_the_picture(self):
        self.bar.tab = SimpleNamespace(get=lambda: "fill")
        self.ws.mode = "fill"
        self.append(3)
        self.service.state.review_where = "Lake.pcraft"
        self.service.state.more_blocked = MORE_ELSEWHERE.format(name="Lake.pcraft")
        _card, review = self.review()
        review.refresh()
        self.assertEqual(review.position.cget("text"), "1 of 3 · in Lake.pcraft")
        self.assertEqual(str(review.more.cget("state")), "disabled")
        self.assertEqual(review.more.why, MORE_ELSEWHERE.format(name="Lake.pcraft"))
        self.service.state.review_where = self.service.state.more_blocked = ""
        review.refresh()
        self.assertEqual(review.position.cget("text"), "1 of 3")
        self.assertEqual(str(review.more.cget("state")), "normal")


for _name in [n for n in vars(results.KeepButtonTests) if n.startswith("test_")]:
    setattr(CardTests, _name, None)


class SnapshotTests(unittest.TestCase):
    def test_new_keys_are_additive(self):
        st = service_module.JobState().snapshot()
        self.assertEqual((st["reviewNote"], st["reviewWhere"], st["moreBlocked"]), ({"seq": 0, "text": ""}, "", ""))


if __name__ == "__main__":
    unittest.main()
