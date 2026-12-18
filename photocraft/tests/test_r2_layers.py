# SPDX-License-Identifier: Apache-2.0
"""Round 2, layers (#11): "Do not cover my text and logos".

"This layer and what is below it" reads the layer the artist chose and the layers under it, and puts the result
directly above that layer, so the layers above stay on top. "Whole picture" (``PCImage.place`` None) runs as before.

The stand-in PhotoCraft places a copied layer as PhotoCraft does (confirmed live): directly above the active layer in
its folder; above a clipped layer it goes above the whole clip stack, unclipped; above a clip base it joins the clip."""

import json
import sys
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-openfill"), str(ROOT / "photocraft" / "tests")]

from openfill_photocraft import layer_scope  # noqa: E402
from openfill_photocraft.bridge import BridgeError, LayerPlace, PCImage  # noqa: E402
from openfill_photocraft.control import ControlError  # noqa: E402
from openfill_photocraft.menu import Watcher  # noqa: E402
from openfill_photocraft.service import _check_scope  # noqa: E402
from openfill_photocraft.web import PANEL_OPTIONS, Api  # noqa: E402
from test_quiet_reads import QuietTestCase, chosen  # noqa: E402
from test_r1_results import EDIT, App, Editor, Rig, folder, pixel  # noqa: E402


def text(layer_id, name, visible=True, bounds=(2, 2, 10, 4)):
    return {"id": layer_id, "name": name, "kind": "Type", "visible": visible, "bounds": list(bounds)}


def adjustment(layer_id, name, visible=True):
    return {"id": layer_id, "name": name, "kind": "Adjustment", "visible": visible, "bounds": None}


def clipped(row):
    return {**row, "clipped": True}


def poster():
    """Curves on top, a price over the photo, a background."""
    return [adjustment(20, "Curves 1"), text(10, "Price"), pixel(11, "Photo"), pixel(12, "Background")]


def pc_with(tree, active, selection=None, folders=frozenset()):
    return {"connected": True, "document": {"name": "photo.pcraft", "width": 32, "height": 24},
            "selection": selection, "layers": layer_scope.summary(tree, active, folders)}


class ResolveTests(unittest.TestCase):
    def test_the_layers_above_are_hidden_and_named_as_staying_on_top(self):
        scope = layer_scope.resolve(poster(), 11)
        self.assertEqual((scope.id, scope.name, scope.below), (11, "Photo", 11))
        self.assertEqual([i["id"] for i in scope.above], [20, 10])
        self.assertEqual(scope.own, [])
        view = layer_scope.view(pc_with(poster(), 11), "remove", True)
        self.assertTrue(view.show)
        self.assertEqual(view.button, "Photo and below")
        self.assertEqual(view.line, "Curves 1 and Price stay on top of the result.")
        self.assertFalse(view.warn)
        self.assertEqual(view.params, {"scope": "layer", "layer": 11, "layerName": "Photo"})
        self.assertEqual(view.menu, "This layer and what is below it (Photo)")

    def test_whole_picture_names_what_the_result_covers(self):
        view = layer_scope.view(pc_with(poster(), 11, selection=[0, 0, 8, 8]), "remove", False)
        self.assertEqual(view.line, "The result will cover 2 layers: Curves 1, Price.")
        self.assertTrue(view.warn)
        self.assertEqual(view.params, {"scope": "picture"})
        away = layer_scope.view(pc_with(poster(), 11, selection=[20, 16, 4, 4]), "remove", False)
        self.assertEqual(away.line, "The result will cover 1 layer: Curves 1.")  # the price is elsewhere
        self.assertEqual(layer_scope.view(pc_with(poster(), 11), "expand", False, margins=(8, 0, 0, 0)).line,
                         "The result will cover 1 layer: Curves 1.")  # Expand's new margin: only layers that change all

    def test_a_text_layer_chosen_is_covered_in_both_modes(self):
        on = layer_scope.view(pc_with(poster(), 10), "fill", True)
        self.assertEqual(on.line, "The result will cover 1 layer: Price. Curves 1 stays on top of the result.")
        self.assertTrue(on.warn)
        off = layer_scope.view(pc_with(poster(), 10), "fill", False)
        self.assertEqual(off.line, "The result will cover 2 layers: Curves 1, Price.")

    def test_one_visible_layer_offers_no_choice_and_sends_nothing(self):
        tree = [pixel(1, "Background")]
        for mode in ("remove", "fill", "expand", "generate"):
            view = layer_scope.view(pc_with(tree, 1), mode, True)
            self.assertEqual((view.show, view.params), (False, {}))
        self.assertFalse(layer_scope.view(pc_with(poster(), 11), "select", True).show)
        self.assertFalse(layer_scope.view({"document": None}, "remove", True).show)
        self.assertFalse(layer_scope.view({"document": {"name": "x"}, "layers": None}, "remove", True).show)

    def test_hidden_layer_or_folder_is_blocked_with_its_reason(self):
        tree = [text(10, "Price"), pixel(11, "Photo", visible=False)]
        view = layer_scope.view(pc_with(tree, 11), "remove", True)
        self.assertEqual(view.blocked, "Photo is hidden. Show it in the Layers panel, or choose Whole picture.")
        self.assertFalse(layer_scope.view(pc_with(tree, 11), "remove", False).blocked)  # Whole picture still runs
        tree = [folder(5, "Design", [pixel(6, "Title")], visible=False), pixel(7, "Background")]
        self.assertEqual(layer_scope.view(pc_with(tree, 6), "remove", True).blocked,
                         "Title is in the hidden folder Design. Show the folder, or choose Whole picture.")

    def test_inside_a_folder_the_siblings_above_and_everything_above_the_folder_are_hidden(self):
        tree = [text(1, "Logo"), folder(2, "Design", [text(3, "Title"), pixel(4, "Art")]), pixel(5, "Back")]
        scope = layer_scope.resolve(tree, 4)
        self.assertEqual([i["id"] for i in scope.above], [3, 1])
        self.assertEqual((scope.parent, scope.path), (2, ["Design"]))

    def test_a_chosen_folder_names_the_text_inside_it_as_covered(self):
        tree = [text(1, "Logo"), folder(2, "Design", [text(3, "Title"), pixel(4, "Art")]), pixel(5, "Back")]
        scope = layer_scope.resolve(tree, 2)
        self.assertEqual([i["name"] for i in scope.own], ["Title"])
        self.assertEqual([i["id"] for i in scope.above], [1])

    def test_a_layer_in_openfills_folder_counts_as_the_folder(self):
        tree = [folder(30, "Generative Fill", [pixel(31, "Generative Fill (1)")]), pixel(11, "Photo")]
        scope = layer_scope.resolve(tree, 31, frozenset({30}))
        self.assertEqual((scope.id, scope.parent), (30, None))

    def test_clip_base_and_clipped_layers(self):
        tree = [clipped(pixel(41, "Shine")), clipped(pixel(42, "Texture")), pixel(43, "Frame"), pixel(44, "Back")]
        base = layer_scope.resolve(tree, 43)
        self.assertEqual((base.clip, base.base, base.below), ("base", "Frame", 43))
        self.assertEqual([i["id"] for i in base.above], [41, 42])
        top = layer_scope.resolve(tree, 41)
        self.assertEqual((top.clip, top.base, top.below, top.own), ("clipped", "Frame", 41, []))
        lower = layer_scope.resolve(tree, 42)  # the copy lands above the clip stack: Shine is covered, and read
        self.assertEqual((lower.below, [i["id"] for i in lower.own], lower.above), (41, [41], []))
        view = layer_scope.view(pc_with(tree, 43), "remove", True)
        self.assertIn("The result is clipped to Frame, like a layer you add there in PhotoCraft.", view.tip)

    def test_names_are_short_and_lists_stop_at_three(self):
        self.assertEqual(layer_scope.short("  A   very long layer name that goes on  "), "A very long layer name…")
        self.assertEqual(layer_scope.short(""), "Unnamed layer")
        tree = [text(i, f"T{i}") for i in range(1, 6)] + [pixel(9, "Photo")]
        view = layer_scope.view(pc_with(tree, 9), "fill", True)
        self.assertEqual(view.line, "T1, T2, T3 and 2 more stay on top of the result.")
        off = layer_scope.view(pc_with(tree, 9), "fill", False)
        self.assertEqual(off.line, "The result will cover 5 layers: T1, T2, T3 and 2 more.")


class LayerEditor(Editor):
    """Editor with PhotoCraft's clip rules for layer.copyToDocument and layer.createClippingMask."""

    def __init__(self, exchange, layers, *, active=3):
        super().__init__(exchange, layers, active=active)
        self.refuse_clip = False

    def _view(self, doc, tree):
        out = super()._view(doc, tree)
        for item, row in zip(out, tree, strict=True):
            if "clipped" in row:
                item["clipped"] = row["clipped"]
        return out

    def run(self, command, **p):
        doc = self.docs[self.active]
        if command == "layer.copyToDocument" and self.docs[p["document"]] is self.artist and not self.fail_copy:
            target = self.artist
            siblings, k, _ = self.find(target, target["active"])
            active = siblings[k]
            if "children" not in active or not target["open"].get(active["id"], True):
                self.log.append((command, p))
                source = self.docs[p.get("source", self.active)]
                new = self._clone(self.row(p["layers"][0], source), target)
                if active.get("clipped"):
                    top = k
                    while top > 0 and siblings[top - 1].get("clipped"):
                        top -= 1
                    new["clipped"] = False
                    siblings.insert(top, new)
                else:
                    if k > 0 and siblings[k - 1].get("clipped"):
                        new["clipped"] = True  # above a clip base it joins the clip
                    siblings.insert(k, new)
                target["active"] = new["id"]
                self._step(target, "Duplicate Layer")
                return {"layers": [new["id"]]}
        if command == "layer.createClippingMask":
            self.log.append((command, p))
            if self.refuse_clip:
                raise ControlError("engine.execute: unknown command `layer.createClippingMask`")
            self.row(p.get("layer", doc["active"]), doc)["clipped"] = True
            self._step(doc, "Create Clipping Mask")
            return {}
        return super().run(command, **p)


def poster_tree():
    return [text(10, "Price"), pixel(11, "Photo"), pixel(12, "Background")]


class PlacementRig(Rig):
    def editor(self, layers=None, **options):
        pc = LayerEditor(self.profile / "exchange", poster_tree() if layers is None else layers, **options)
        from openfill_photocraft.bridge import PhotoCraftBridge

        bridge = PhotoCraftBridge(pc, self.profile / "exchange", self.profile)
        bridge.notify = self.notes.append
        return pc, bridge

    def setUp(self):
        super().setUp()
        self.notes = []

    def stage(self, bridge, place, count=1):
        image = bridge.track(bridge.active_image())
        image.place = place
        layers = App(bridge)._stage(image, count, "Generative Fill")
        bridge.finish(image)
        return image, layers

    @staticmethod
    def names(siblings):
        return [row["name"] for row in siblings]


class PlacementTests(PlacementRig):
    def test_the_result_goes_directly_above_the_chosen_layer_in_one_step(self):
        pc, bridge = self.editor(active=11)
        base = list(pc.artist["history"])
        place = bridge.layer_place(bridge.active_image(), 11, "Photo")
        self.assertEqual((place.target, place.hide), (11, (10,)))
        _, (layer,) = self.stage(bridge, place)
        self.assertEqual(pc.root_names(), ["Price", "Generative Fill", "Photo", "Background"])
        self.assertEqual(pc.artist["history"], [*base, "Duplicate Layer"])
        self.assertEqual((place.anchor, self.notes), (layer.id, []))

    def test_a_second_result_of_the_set_lands_above_the_first(self):
        pc, bridge = self.editor(active=11)
        place = bridge.layer_place(bridge.active_image(), 11)
        self.stage(bridge, place)
        pc.run("layer.select", layer=12)  # a click elsewhere changes nothing
        self.stage(bridge, place)
        self.assertEqual(pc.root_names(), ["Price", "Generative Fill", "Generative Fill", "Photo", "Background"])
        self.assertEqual(self.notes, [])

    def test_whole_picture_still_goes_on_top(self):
        pc, bridge = self.editor(active=11)
        self.stage(bridge, None)
        self.assertEqual(pc.root_names(), ["Generative Fill", "Price", "Photo", "Background"])
        self.assertNotIn("layer.createClippingMask", [c for c, _ in pc.log])

    def test_inside_an_open_folder_it_goes_into_the_folder_directly_above_the_layer(self):
        tree = [folder(1, "Design", [text(2, "Title"), pixel(3, "Art")]), pixel(4, "Background")]
        pc, bridge = self.editor(tree, active=3)
        place = bridge.layer_place(bridge.active_image(), 3)
        self.stage(bridge, place)
        self.assertEqual(self.names(pc.row(1)["children"]), ["Title", "Generative Fill", "Art"])
        self.assertTrue(pc.artist["open"][1])
        self.assertEqual(self.notes, [])

    def test_a_chosen_folder_is_closed_for_the_copy_and_opened_again(self):
        tree = [text(9, "Logo"), folder(1, "Design", [text(2, "Title"), pixel(3, "Art")]), pixel(4, "Background")]
        pc, bridge = self.editor(tree, active=1)
        base = list(pc.artist["history"])
        place = bridge.layer_place(bridge.active_image(), 1)
        self.stage(bridge, place)
        self.assertEqual(pc.root_names(), ["Logo", "Generative Fill", "Design", "Background"])
        self.assertTrue(pc.artist["open"][1])
        self.assertEqual(pc.artist["history"], [*base, "Duplicate Layer"])

    def test_a_chosen_folder_inside_a_folder_is_opened_again_too(self):
        tree = [folder(1, "Page", [text(2, "Title"), folder(3, "Art", [pixel(4, "Sky")])]), pixel(5, "Background")]
        pc, bridge = self.editor(tree, active=3)
        self.stage(bridge, bridge.layer_place(bridge.active_image(), 3))
        self.assertEqual(self.names(pc.row(1)["children"]), ["Title", "Generative Fill", "Art"])
        self.assertTrue(pc.artist["open"][3])
        self.assertEqual(self.notes, [])

    def test_above_a_clip_base_the_result_joins_the_clip(self):
        tree = [clipped(pixel(41, "Texture")), pixel(43, "Frame"), pixel(44, "Back")]
        pc, bridge = self.editor(tree, active=43)
        place = bridge.layer_place(bridge.active_image(), 43)
        image, (layer,) = self.stage(bridge, place)
        self.assertEqual(pc.root_names(), ["Texture", "Generative Fill", "Frame", "Back"])
        self.assertTrue(pc.row(layer.id)["clipped"])
        self.assertEqual((image.steps, self.notes), (1, []))
        self.stage(bridge, place)  # + More: above the base again, so it is clipped too
        self.assertTrue(all(row["clipped"] for row in pc.artist["layers"][:3]))

    def test_above_a_clipped_layer_the_result_is_clipped_afterwards_as_one_counted_step_more(self):
        tree = [clipped(pixel(41, "Texture")), pixel(43, "Frame"), pixel(44, "Back")]
        pc, bridge = self.editor(tree, active=41)
        image, (layer,) = self.stage(bridge, bridge.layer_place(bridge.active_image(), 41))
        self.assertEqual(pc.root_names(), ["Generative Fill", "Texture", "Frame", "Back"])
        self.assertTrue(pc.row(layer.id)["clipped"])
        self.assertEqual(image.steps, 2)  # the copy and the clip: the service makes them one step
        self.assertEqual(self.notes, [])

    def test_a_host_that_cannot_clip_keeps_the_result_and_says_so(self):
        tree = [clipped(pixel(41, "Texture")), pixel(43, "Frame"), pixel(44, "Back")]
        pc, bridge = self.editor(tree, active=41)
        pc.refuse_clip = True
        image, (_layer,) = self.stage(bridge, bridge.layer_place(bridge.active_image(), 41))
        self.assertEqual(pc.root_names()[0], "Generative Fill")
        self.assertEqual(self.notes, ["The result could not be clipped to Frame. Check it in the Layers panel."])
        self.assertEqual(image.steps, 1)

    def test_a_chosen_layer_that_is_gone_puts_the_result_on_top_with_a_notice(self):
        pc, bridge = self.editor(active=11)
        place = bridge.layer_place(bridge.active_image(), 11, "Photo")
        image = bridge.track(bridge.active_image())
        image.place = place
        App(bridge)._stage(image, 1, "Generative Fill")
        pc._remove(pc.artist, 11)  # the artist deleted Photo meanwhile
        bridge.finish(image)
        self.assertEqual(pc.root_names(), ["Generative Fill", "Price", "Background"])
        self.assertEqual(self.notes, ["Photo is no longer in the picture, so the result went on top of all layers."])

    def test_a_layer_found_again_by_its_name_and_folder(self):
        pc, bridge = self.editor(active=11)
        place = LayerPlace(999, "Photo", (10,), ())
        self.stage(bridge, place)
        self.assertEqual(pc.root_names(), ["Price", "Generative Fill", "Photo", "Background"])
        self.assertEqual(place.target, 11)

    def test_a_refused_copy_above_the_layer_puts_the_result_on_top(self):
        pc, bridge = self.editor(active=11)
        place = bridge.layer_place(bridge.active_image(), 11, "Photo")
        image = bridge.track(bridge.active_image())
        image.place = place
        App(bridge)._stage(image, 1, "Generative Fill")
        original = pc.run
        refused = {"n": 0}

        def run(command, **p):
            if command == "layer.copyToDocument" and pc.docs[p["document"]] is pc.artist and not refused["n"]:
                refused["n"] += 1
                pc.log.append((command, p))
                raise ControlError("engine.execute: layer.copyToDocument: the layer is locked")
            return original(command, **p)

        pc.run = run
        bridge.finish(image)
        self.assertEqual(pc.root_names(), ["Generative Fill", "Price", "Photo", "Background"])
        self.assertEqual(self.notes, ["The result could not go above Photo, so it went on top of all layers."])

    def test_a_copy_that_lands_elsewhere_is_said(self):
        pc, bridge = self.editor(active=11)
        place = bridge.layer_place(bridge.active_image(), 11, "Photo")
        original = pc.run

        def run(command, **p):
            if command == "layer.select" and p.get("layer") == 11:
                return original(command, layer=12)  # a host that put the copy somewhere else
            return original(command, **p)

        pc.run = run
        self.stage(bridge, place)
        self.assertEqual(self.notes, [layer_scope.NOT_DIRECTLY_ABOVE.format(name="Photo")])

    def test_keep_puts_the_kept_result_back_directly_above_the_layer_in_one_step(self):
        pc, bridge = self.editor(active=11)
        place = bridge.layer_place(bridge.active_image(), 11)
        before = list(pc.artist["history"])
        image, layers = self.stage(bridge, place, count=3)
        self.assertEqual(pc.root_names(), ["Price", "Generative Fill", "Photo", "Background"])  # their folder
        bridge.keep_one(image, len(before), layers, layers[1], "Generative Fill")
        self.assertEqual(pc.root_names(), ["Price", "Generative Fill", "Photo", "Background"])
        self.assertNotIn("children", pc.artist["layers"][1])
        self.assertEqual(pc.artist["history"], [*before, "Duplicate Layer"])

    def test_ranking_never_lifts_a_result_above_the_layers_on_top(self):
        pc, bridge = self.editor(active=11)
        image = bridge.track(bridge.active_image())
        image.place = bridge.layer_place(image, 11)
        layers = App(bridge)._stage(image, 2, "Generative Fill")
        for layer, number in zip(layers, (500, 501), strict=True):
            layer.id = number
        with self.assertRaises(BridgeError):
            bridge.reorder_variations(image, layers, [1, 0], "Generative Fill")
        self.assertNotIn("layer.arrange.bringToFront", [c for c, _ in pc.log])


class LayerPlaceTests(PlacementRig):
    def test_another_layer_selected_since_the_card_was_drawn_is_refused(self):
        _pc, bridge = self.editor(active=12)
        with self.assertRaises(RuntimeError) as caught:
            bridge.layer_place(bridge.active_image(), 11, "Photo")
        self.assertEqual(str(caught.exception), layer_scope.LAYER_CHANGED)

    def test_a_layer_inside_openfills_results_folder_is_that_folder_on_the_card_and_in_the_job(self):
        # Live (round 3): after Keep all and Recent showing picture 2, the active layer was a result inside
        # OpenFill's folder; the card named the folder (resolve) and every run was refused with LAYER_CHANGED.
        tree = [folder(1, "Generate: balloon", [pixel(2, "Generate: balloon (1)"), pixel(3, "Generate: balloon (2)")]),
                pixel(4, "Background")]
        pc, bridge = self.editor(tree, active=3)
        bridge._made_groups = {pc.artist["name"]: {1}}
        place = bridge.layer_place(bridge.active_image(), 1)
        self.assertIsNotNone(place)
        with self.assertRaises(RuntimeError) as caught:  # another layer altogether is still refused
            bridge.layer_place(bridge.active_image(), 4)
        self.assertEqual(str(caught.exception), layer_scope.LAYER_CHANGED)

    def test_a_hidden_layer_is_refused(self):
        _pc, bridge = self.editor([text(10, "Price"), pixel(11, "Photo", visible=False)], active=11)
        with self.assertRaises(RuntimeError) as caught:
            bridge.layer_place(bridge.active_image(), 11)
        self.assertIn("Photo is hidden.", str(caught.exception))

    def test_a_host_without_a_layer_tree_works_on_the_whole_picture_and_says_so_once(self):
        pc, bridge = self.editor(active=11)
        original = pc._inspect
        pc._inspect = lambda doc: {k: v for k, v in original(doc).items() if k != "layers"}
        self.assertIsNone(bridge.layer_place(bridge.active_image(), 11))
        self.assertIsNone(bridge.layer_place(bridge.active_image(), 11))
        self.assertEqual(self.notes, [layer_scope.NO_TREE])

    def test_the_layer_is_read_without_bringing_the_picture_forward(self):
        pc, bridge = self.editor(active=11)
        bridge.layer_place(bridge.active_image(), 11)
        self.assertEqual(pc.commands("document.activate"), [])
        self.assertIn({"document": 0}, pc.commands("document.inspect"))


class ServiceTests(PlacementRig):
    def test_scope_values_are_checked(self):
        _check_scope({})
        _check_scope({"scope": "picture"})
        _check_scope({"scope": "layer", "layer": 3, "layerName": "Photo"})
        for bad in ({"scope": "all"}, {"scope": "layer", "layer": True}, {"scope": "layer", "layer": "3"},
                    {"scope": "layer", "layerName": 4}):
            with self.subTest(bad=bad), self.assertRaises(ValueError) as caught:
                _check_scope(bad)
            self.assertEqual(str(caught.exception), layer_scope.BAD_SCOPE)

    def test_an_edit_in_layer_mode_lands_above_the_chosen_layer_and_more_stacks_above_it(self):
        svc, pc = self.service(active=11)
        self.job(svc, "fill", {**EDIT, "scope": "layer", "layer": 11, "layerName": "Photo"})
        first = svc.image.place
        self.assertEqual(first.target, 11)
        self.assertEqual(pc.root_names(), ["Price", "Generative Fill", "Photo", "Background"])
        self.job(svc, "fill", {**EDIT, "scope": "layer", "layer": 12})  # + More ignores the panel's layer
        self.assertIs(svc.image.place, first)
        self.assertEqual(pc.root_names()[:3], ["Price", "Generative Fill", "Generative Fill"])

    def test_without_a_scope_the_job_runs_as_before(self):
        svc, pc = self.service(active=11)
        self.job(svc, "fill", EDIT)
        self.assertIsNone(svc.image.place)
        self.assertEqual(pc.root_names()[0], "Generative Fill")

    def test_a_stale_card_is_refused_before_any_work(self):
        svc, pc = self.service(active=12)
        before = list(pc.artist["history"])
        svc._job("fill", {**EDIT, "scope": "layer", "layer": 11})
        self.assertEqual((svc.state.state, svc.state.message), ("error", layer_scope.LAYER_CHANGED))
        self.assertEqual(pc.artist["history"], before)


class SnapshotTests(QuietTestCase):
    def test_a_scoped_read_hides_the_layers_above_in_a_copy(self):
        pc, bridge = self.photocraft(layers=2, selection=chosen())
        image = PCImage(bridge, "photo.png", 0)
        image.place = LayerPlace(1, "Layer 1", hide=(2,))
        visible, _selection = bridge._read_snapshot(image)
        self.assertEqual(visible.getpixel((0, 0)), (30, 60, 200, 255))  # the red layer above is not in it
        self.assertEqual([entry[3] for entry in pc.saves()], ["merged", "mask"])
        self.assertTrue(all(row["visible"] for row in pc.artist.layers))
        self.assert_left_as_found(pc)

    def test_nothing_to_hide_keeps_the_single_merged_read(self):
        pc, bridge = self.photocraft(layers=2, selection=chosen())
        image = PCImage(bridge, "photo.png", 0)
        image.place = LayerPlace(2, "Layer 2")
        bridge._read_snapshot(image)
        self.assertEqual(len(pc.calls("image.duplicate")), 1)

    def test_another_tab_in_front_before_the_hide_stops_without_touching_the_artists_layers(self):
        pc, bridge = self.photocraft(layers=2, selection=chosen())
        image = PCImage(bridge, "photo.png", 0)
        image.place = LayerPlace(1, "Layer 1", hide=(2,))
        original = pc.run

        def run(command, **params):
            reply = original(command, **params)
            if command == "layer.list" and pc.front().kind == "copy":
                pc.active = 0  # a click on the artist's tab just then
            return reply

        pc.run = run
        with self.assertRaises(BridgeError) as caught:
            bridge._read_snapshot(image)
        self.assertEqual(str(caught.exception), layer_scope.READ_CHANGED)
        self.assertEqual([e for e in pc.calls("layer.setProps") if e[3] == "artist"], [])
        self.assertEqual([doc.kind for doc in pc.docs], ["artist"])


class WatcherTests(unittest.TestCase):
    def test_the_snapshot_carries_the_chosen_layer(self):
        tree = poster()
        doc = {"name": "photo.pcraft", "width": 32, "height": 24, "revision": 3, "activeLayer": 11,
               "hasSelection": False, "history": ["Open"], "layers": tree}
        client = SimpleNamespace(call=lambda method, **_: {"session": {"active": 0, "documents": [
            {"index": 0, "name": "photo.pcraft", "revision": 3}]}, "document": doc}, run=Mock())
        watcher = Watcher(client, on_pick=lambda _action: None)
        watcher.result_groups = lambda name: frozenset()
        watcher.poll()
        layers = watcher.snapshot()["layers"]
        self.assertEqual((layers["id"], layers["count"], [i["name"] for i in layers["above"]]),
                         (11, 4, ["Curves 1", "Price"]))
        doc["activeLayer"] = 10
        watcher.poll()
        self.assertEqual(watcher.snapshot()["layers"]["id"], 10)
        doc.pop("layers")
        doc["activeLayer"] = 11
        watcher.poll()
        self.assertIsNone(watcher.snapshot()["layers"])


class BrowserTests(unittest.TestCase):
    def test_the_choice_is_shared_and_kept(self):
        import tempfile

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        service = Mock()
        service.bridge.profile = Path(tmp.name)
        service.photocraft.return_value = pc_with(poster(), 11)
        self.assertIn("layerAndBelow", PANEL_OPTIONS)
        api = Api(service)
        state = api.state("remove")
        self.assertIs(state["layerAndBelow"], True)
        self.assertEqual(state["layerScope"]["line"], "Curves 1 and Price stay on top of the result.")
        self.assertNotIn("layers", state["photocraft"])
        api.post("/api/options", {"layerAndBelow": False})
        self.assertIs(Api(service).state("fill")["layerScope"]["scope"], "picture")
        saved = json.loads((Path(tmp.name) / "panel-options.json").read_text(encoding="utf-8"))
        self.assertEqual(saved, {"layerAndBelow": False})

    def test_the_page_sends_the_choice_and_knows_its_tip(self):
        page = (ROOT / "photocraft/openfill_photocraft/static/index.html").read_text(encoding="utf-8")
        self.assertIn('<select id="scope" data-tip="scope">', page)
        self.assertIn("Object.assign(body, scopeParams(kind));", page)
        self.assertIn('post("/api/options",{layerAndBelow:', page)
        from openfill_photocraft.tips import CONTROLS

        self.assertIn("scope", CONTROLS)


try:
    import test_canvas_bar as _canvas_rig  # noqa: E402 - Tk; skipped without it (not its tests: only its rig)

    CanvasTests = _canvas_rig.CanvasTests
except unittest.SkipTest:  # pragma: no cover
    CanvasTests = None


@unittest.skipIf(CanvasTests is None, "Tk not installed")
class CanvasCardTests(unittest.TestCase):
    """The Canvas Remove bar and cards, on withdrawn Tk surfaces (test_canvas_bar's rig)."""

    setUp = CanvasTests.setUp if CanvasTests else None
    free_widgets = CanvasTests.free_widgets if CanvasTests else None
    dispose = staticmethod(CanvasTests.dispose) if CanvasTests else None

    def layered(self, tree=None, active=11):
        self.pc["layers"] = layer_scope.summary(poster() if tree is None else tree, active)

    def test_the_remove_bar_shows_the_choice_and_sends_it(self):
        from openfill_photocraft import canvas_bar
        from openfill_photocraft.service import TEXTURE_REMOVAL

        ws, bar = self.canvas, self.bar
        self.layered()
        ws.navigate("remove")
        state = canvas_bar.describe(bar, self.pc, ws.pixels, False)
        self.assertEqual(state.scope, "Photo and below")
        self.assertEqual(state.scope_line, "Curves 1 and Price stay on top of the result.")
        name = next(n for n, i in bar._model_ids.items() if i == TEXTURE_REMOVAL)
        ws._method(name)
        self.service.start.reset_mock()
        ws.submit()
        body = self.service.start.call_args.args[1]
        self.assertEqual((body["scope"], body["layer"], body["layerName"]), ("layer", 11, "Photo"))

    def test_without_layers_the_bodies_are_as_before(self):
        from openfill_photocraft import canvas_bar

        ws, bar = self.canvas, self.bar
        ws.navigate("expand")
        bar.go.disabled = False
        with unittest.mock.patch.object(bar.settings_view, "generation_options", return_value={}):
            ws.submit(margins=(128, 0, 0, 0))
        self.assertNotIn("scope", self.service.start.call_args.args[1])
        self.assertEqual(canvas_bar.describe(bar, self.pc, ws.pixels, False).scope, "")

    def test_expand_sends_the_choice(self):
        ws, bar = self.canvas, self.bar
        self.layered()
        ws.navigate("expand")
        bar.go.disabled = False
        with unittest.mock.patch.object(bar.settings_view, "generation_options", return_value={}):
            ws.submit(margins=(128, 0, 0, 0))
        self.assertEqual(self.service.start.call_args.args[1]["scope"], "layer")

    def test_a_hidden_chosen_layer_switches_remove_off_with_its_reason(self):
        from openfill_photocraft import canvas_bar

        ws, bar = self.canvas, self.bar
        self.layered([text(10, "Price"), pixel(11, "Photo", visible=False)])
        ws.navigate("remove")
        state = canvas_bar.describe(bar, self.pc, ws.pixels, False)
        self.assertFalse(state.can_remove)
        self.assertEqual(state.remove_reason, layer_scope.HIDDEN.format(name="Photo"))

    def test_whole_picture_is_kept_for_both_panels(self):
        from openfill_photocraft import canvas_bar

        ws, bar = self.canvas, self.bar
        self.layered()
        ws.navigate("remove")
        ws._scope(False)
        self.assertIs(bar.api.option(layer_scope.OPTION), False)
        state = canvas_bar.describe(bar, self.pc, ws.pixels, False)
        # The selection is away from the price; the colour layer changes everything under it.
        self.assertEqual((state.scope, state.scope_line), ("Whole picture", "The result will cover 1 layer: Curves 1."))
        ws._scope(True)
        self.assertIs(bar.api.option(layer_scope.OPTION), True)


del CanvasTests  # its own tests run in test_canvas_bar, not again here


if __name__ == "__main__":
    unittest.main()
