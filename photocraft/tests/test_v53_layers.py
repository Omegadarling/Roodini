# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.53.0, layers: after a Keep the artist has their layer back, and Roodini's results directly above the chosen layer
count as part of it, for reading and for the place of the next result.

Until 0.52.0 a kept result stayed the chosen layer, so PhotoCraft's Object Selection, Quick Selection and Magic Wand
saw only the patch; and after a click on the photo's own layer the next job read the photo without the earlier results
and put its result under them.

The rule itself is tested on layer trees as PhotoCraft lists them. The read, the place and the choice are tested with
the real Service and PhotoCraftBridge on round 1's in-memory PhotoCraft with pixels (test_v52_results.Paper), which here
also treats clipped layers and the chosen layer as PhotoCraft does (``Desk``)."""

import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image, ImageChops, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_v52_results as paper  # noqa: E402
from roodini_photocraft import cloud_jobs, layer_scope, made_with, recolor  # noqa: E402
from roodini_photocraft.bridge import PCImage, PhotoCraftBridge, layer_ids  # noqa: E402
from roodini_photocraft.cloud_settings import PROVIDERS  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402

from roodini.app import _layer_name  # noqa: E402

EDIT, REMOVAL, SIZE = paper.EDIT, paper.REMOVAL, paper.SIZE
GENERATE = {"prompt": "A red kite", "model": "flux3", "width": 0, "height": 0, "variations": 2, "seed": -1}
SERVICES = [name for name, _key in PROVIDERS.values()]


# Layer trees, top first ----------------------------------------------------------------------------------------------


def layer(layer_id, name, kind="Pixel", **more):
    return {"id": layer_id, "name": name, "kind": kind, "visible": True, "clipped": False, "bounds": [0, 0, 16, 12],
            **more}


def folder(layer_id, name, *children, **more):
    return layer(layer_id, name, "Group", bounds=None, children=list(children), **more)


PHOTO, BACK = layer(1, "Photo"), layer(90, "Backdrop")
ONE, TWO = layer(2, "Object Removal"), layer(3, "Generative Fill: make the coat blue")
TEXT, CURVES = layer(9, "Sale", "Type"), layer(8, "Curves 1", "Adjustment", bounds=None)
KEPT_ALL = folder(4, "Object Removal", layer(5, "Object Removal (1)"), layer(6, "Object Removal (2)", visible=False))


def hidden(row):
    return {**row, "visible": False}


def clipped(row):
    return {**row, "clipped": True}


# what the case is: (the tree, the chosen layer), the layers left out of what a job reads, the layer its result goes
# directly above, the choice's button ("": nothing to choose, so the bar has no row for it)
RULE = {
    "a removal kept": (([ONE, PHOTO], 1), [], 2, ""),
    "an edit and a removal kept": (([TWO, ONE, PHOTO], 1), [], 3, ""),
    "with a caption above": (([TEXT, ONE, PHOTO], 1), [9], 2, "Photo and below"),
    "all kept, in their folder": (([KEPT_ALL, PHOTO], 1), [], 4, ""),
    # The result was made with the caption in the picture (on the whole picture, or with the caption chosen), so pieces
    # of the words may be in it.
    "a caption in between, older than the result": (
        ([layer(12, "Object Removal"), TEXT, PHOTO], 1), [12, 9], 1, "Photo and below"),
    # With the photo chosen PhotoCraft puts every new layer directly above it, under the kept results. It numbers layers
    # as they are made: this result cannot have the caption in it, so the job still sees the repair.
    "a caption added after the result": (([ONE, TEXT, PHOTO], 1), [9], 1, "Photo and below"),
    "a Curves and a caption added after two results": (
        ([TWO, ONE, TEXT, CURVES, PHOTO], 1), [9, 8], 1, "Photo and below"),
    "one result older than the caption and one newer": (
        ([layer(12, "Object Removal"), ONE, TEXT, PHOTO], 1), [12, 9], 1, "Photo and below"),
    "a new result under the caption added after the first": (
        ([ONE, TEXT, layer(12, "Object Removal"), PHOTO], 1), [9], 12, "Photo and below"),
    "a Curves clipped to the first result, then a caption": (
        ([clipped(layer(5, "Curves 1", "Adjustment")), ONE, TEXT, PHOTO], 1), [9], 1, "Photo and below"),
    # A folder made later is as old as what shows in it (Layer > Group Layers).
    "a caption older than the result, in a folder since": (
        ([layer(12, "Object Removal"), folder(20, "Group 1", TEXT), PHOTO], 1), [12, 20], 1, "Photo and below"),
    "a caption added after the result, in a folder since": (
        ([layer(7, "Object Removal"), folder(20, "Group 1", TEXT, hidden(layer(3, "Draft"))), PHOTO], 1), [20], 1,
        "Photo and below"),
    "a folder in between in which nothing shows": (([ONE, folder(20, "Group 1", hidden(TEXT)), PHOTO], 1), [], 2, ""),
    "a result chosen on purpose": (([TWO, ONE, PHOTO], 2), [3], 2, "Object Removal and below"),
    "a result the artist renamed": (([layer(2, "sky fix"), PHOTO], 1), [2], 1, "Photo and below"),
    "clipped to the photo, under a clipped Curves": (
        ([clipped(CURVES), clipped(ONE), PHOTO], 1), [8], 2, "Photo and below"),
    "the photo alone": (([PHOTO], 1), [], 1, ""),
    "a paid service's result": (([layer(7, "Edit (OpenAI)"), PHOTO], 1), [], 7, ""),
    "a layer of the artist's own called Edit (2)": (([layer(7, "Edit (2)"), PHOTO], 1), [7], 1, "Photo and below"),
    "a kept result switched off": (([hidden(ONE), PHOTO], 1), [], 2, ""),
    "a caption whose words are a result's name": (
        ([layer(7, "Object Removal made easy", "Type"), PHOTO], 1), [7], 1, "Photo and below"),
    "in a folder of the artist's": (
        ([TEXT, folder(20, "Design", layer(21, "Title", "Type"), ONE, PHOTO), BACK], 1), [21, 9], 2, "Photo and below"),
    "above a folder of the artist's": (([ONE, folder(20, "Design", PHOTO), BACK], 20), [], 2, "Design and below"),
    # Made with the folder chosen, or with nothing to choose: it lies above the folder that the photo is in.
    "above the folder the photo is in": (([ONE, folder(20, "Design", PHOTO), BACK], 1), [], 1, "Photo and below"),
    "above the folder, a caption added in it since": (
        ([ONE, folder(20, "Design", TEXT, PHOTO)], 1), [9], 1, "Photo and below"),
    "above the folder, the caption in it older": (
        ([layer(12, "Object Removal"), folder(20, "Design", TEXT, PHOTO)], 1), [9, 12], 1, "Photo and below"),
    "a result chosen in the folder, another above it": (
        ([TWO, folder(20, "Design", ONE, PHOTO)], 2), [3], 2, "Object Removal and below"),
    # A hidden layer of the artist's shows nothing: a result above it (it went on top of all layers when there was
    # nothing to choose) still belongs to the photo.
    "a hidden caption in between": (([ONE, hidden(TEXT), PHOTO], 1), [], 2, ""),
    "a hidden caption on top": (([hidden(TEXT), ONE, PHOTO], 1), [], 2, ""),
    # Keep all leaves results switched off, and PhotoCraft opens a file with its topmost layer chosen: such a one stands
    # for what it lies on, or Remove would stop at a layer nobody chose.
    "a switched-off result chosen": (([hidden(TWO), ONE, PHOTO], 3), [], 2, ""),
    "a switched-off result chosen, on the photo": (([hidden(ONE), PHOTO], 2), [], 2, ""),
    "a switched-off result chosen, a caption added since": (
        ([hidden(TWO), ONE, TEXT, PHOTO], 3), [], 2, "Object Removal and below"),
    "a switched-off result chosen, a caption on top": (
        ([TEXT, hidden(TWO), ONE, PHOTO], 3), [9], 2, "Object Removal and below"),
    # What the artist clipped to a kept result, say to match its colour, comes with it. The next result goes above both:
    # directly above the kept one it would join that clip and show only inside it.
    "a Curves clipped to the kept result": (([clipped(CURVES), ONE, PHOTO], 1), [], 8, ""),
    "the same under another result": (([TWO, clipped(CURVES), ONE, PHOTO], 1), [], 3, ""),
    "the same with a caption above": (([TEXT, clipped(CURVES), ONE, PHOTO], 1), [9], 8, "Photo and below"),
    "a result above a clip of results only": (([TWO, clipped(ONE), PHOTO], 1), [], 3, ""),
    "a clip with a hidden Curves in between": (
        ([clipped(TWO), hidden(clipped(CURVES)), clipped(ONE), PHOTO], 1), [], 3, ""),
    "a clipped layer chosen, with a result above it": (
        ([clipped(ONE), clipped(layer(30, "Texture")), PHOTO], 30), [], 2, "Texture and below"),
    "a clipped layer chosen, with a Curves in the same clip": (
        ([clipped(CURVES), clipped(ONE), clipped(layer(30, "Texture")), PHOTO], 30), [8], 2, "Texture and below"),
    "a clipped layer chosen, with a result above the whole clip": (
        ([ONE, clipped(layer(30, "Texture")), PHOTO], 30), [], 2, "Texture and below"),
    # A result clipped to another layer of the artist's belongs to that one. Above it the next result would join that
    # clip: nothing of it would show where that layer has no pixels, or is switched off.
    "a result clipped to another layer": (
        ([clipped(ONE), layer(30, "Person"), PHOTO], 1), [2, 30], 1, "Photo and below"),
    "a result clipped to another layer, that one switched off": (
        ([clipped(CURVES), clipped(ONE), hidden(layer(30, "Person")), PHOTO], 1), [], 1, "Photo and below"),
    # Merged with the photo (Layer > Merge Layers) the photo has the result's name: with nothing under it, it is one.
    "merged with the photo": (([TWO, layer(2, "Object Removal")], 2), [], 3, ""),
    "merged with the photo, a Curves clipped to it": (
        ([clipped(CURVES), layer(2, "Object Removal")], 2), [8], 2, "Object Removal and below"),
    "merged with the photo, a caption above": (([TEXT, TWO, layer(2, "Object Removal")], 2), [9], 3,
                                              "Object Removal and below"),
}


# Nothing to choose, yet the result is told its place: on top of all layers it would lie on one the artist switched off.
UNDER_ONE_SWITCHED_OFF = {"a hidden caption on top"}


def card(tree, active, folders=frozenset(), mode="remove", on_layer=True):
    return layer_scope.view({"document": {"name": "photo.pcraft"}, "selection": [0, 0, 8, 8],
                             "layers": layer_scope.summary(tree, active, folders)}, mode, on_layer)


class NameTests(unittest.TestCase):
    """A result is known by its name, which every file format keeps."""

    def known(self, name, kind="Pixel"):
        return layer_scope.is_result({"id": 1, "name": name, "kind": kind})

    def test_every_name_roodini_gives_is_known(self):
        names = [_layer_name(title, prompt) for title in ("Object Removal", "Generative Fill", "Generative Expand")
                 for prompt in ("", "make the coat blue", "x" * 80, "  a (very)  odd: prompt, with - signs ")]
        self.assertEqual(len(names), 12)
        names += self.paid_names()
        self.assertEqual(len(names), 12 + 4 * len(SERVICES))
        ball, round_one = Image.new("RGBA", (280, 210), (180, 180, 180, 255)), Image.new("L", (280, 210))
        ImageDraw.Draw(round_one).ellipse((68, 40, 195, 166), fill=255)
        ball.paste((183, 29, 21, 255), mask=round_one)
        names.append(recolor.make_layer(ball, round_one, "Make the ball blue.").name)
        for name in names:
            # As one of several, as + More numbers it, and as PhotoCraft names a duplicate.
            for given in (name, f"{name} (2)", f"{name} (12)", f"{name} copy", f"{name} copy 2"):
                with self.subTest(name=given):
                    self.assertTrue(self.known(given))
                    self.assertTrue(self.known(given, "Group"))  # their folder has the same name

    def paid_names(self):
        """The names cloud_jobs.fill gives with each service: a removal, an edit of a selection and one of the whole
        picture, and an Expand."""
        picture = Image.new("RGBA", (448, 320), "#b4b49c")
        spot = paper.plane((80, 48, 240, 208), picture.size)
        wide = Image.new("RGBA", (448, 320))
        wide.paste(paper.photo((320, 320)), (0, 0))
        edge = paper.plane((320, 0, 448, 320), picture.size)
        painted = Image.effect_noise(picture.size, 80).convert("RGB")
        found = []
        for service in SERVICES:
            for removing, params, seen in ((True, {}, (picture, spot)), (False, {"prompt": "a hat"}, (picture, spot)),
                                           (False, {"prompt": "Make it night", "wholePicture": True}, (picture, None)),
                                           (False, {"prompt": "more sea"}, (wide, edge))):
                svc = Mock()
                svc.bridge._snapshot.return_value = seen
                session = Mock(spec=cloud_jobs._ManualSession)
                session.attempt.return_value = painted, service, "a model"
                with patch.object(cloud_jobs, "_ready", return_value=session), \
                        patch("roodini_photocraft.removal_check.RemovalChecks") as checks:
                    checks.return_value.object_remains.return_value = False
                    checks.return_value.guide_left.return_value = False
                    (made,) = cloud_jobs.fill(svc, Mock(), PCImage(svc.bridge, "photo", 0), params, -1, 1,
                                              removing=removing)
                found.append(made.name)
        self.assertEqual({name.split(" (")[0] for name in found}, {"Remove", "Edit", "Outpaint"})
        return found

    def test_the_artists_own_names_are_not(self):
        for name in ("Photo", "", None, "Edit", "Edit (2)", "Edit (final)", "Remove", "Remove (dust)", "Outpaint",
                     "Object Removals", "My Object Removal", "Generative Filler", "sky fix", "Retouch",
                     "Generate: a red kite", "Generate (OpenAI)", "Text to Image: a red kite", "object removal"):
            with self.subTest(name=name):
                self.assertFalse(self.known(name))
        # PhotoCraft names a text layer after its words.
        self.assertFalse(self.known("Object Removal", "Type"))

    def test_spaces_do_not_matter(self):
        self.assertTrue(self.known("  Object   Removal  "))


class RuleTests(unittest.TestCase):
    """Which layers count as part of the chosen one."""

    def test_the_rule(self):
        for what, ((tree, chosen), left_out, above, button) in RULE.items():
            with self.subTest(what):
                scope = layer_scope.resolve(tree, chosen)
                self.assertEqual(scope.id, chosen - 1 if what.startswith("a switched-off") else chosen)
                self.assertEqual([item["id"] for item in scope.above], left_out)
                self.assertEqual(scope.below, above)
                view = card(tree, chosen)
                self.assertEqual((view.button if view.show else "", view.blocked), (button, ""))
                self.assertEqual(view.params, {} if not button and what not in UNDER_ONE_SWITCHED_OFF else {
                    "scope": "layer", "layer": scope.id, "layerName": scope.name})
                self.assertFalse(card(tree, chosen, on_layer=False).params.get("layer"))

    def test_no_line_warns_of_a_kept_result(self):
        # Chosen beside a clipped layer, the kept result above it was "covered" by the next one, in amber.
        for what in ("a clipped layer chosen, with a result above it", "above a folder of the artist's"):
            (tree, chosen), *_ = RULE[what]
            for on_layer in (True, False):
                with self.subTest(what, on_layer=on_layer):
                    view = card(tree, chosen, on_layer=on_layer)
                    self.assertEqual((view.line, view.warn), ("", False))
        view = card([TEXT, KEPT_ALL, PHOTO], 1, on_layer=False)  # Whole picture: only the caption is covered
        self.assertEqual(view.line, "The result will cover 1 layer: Sale.")

    def test_the_line_names_all_that_stays_on_top_of_the_result(self):
        # The job sees the older results above a caption, but its own goes under them: made again at the same place, it
        # would not show. The line then names them too.
        again = layer(3, "Object Removal")
        for tree, line in (([ONE, TEXT, PHOTO], "Sale and Object Removal stay on top of the result."),
                           ([again, ONE, TEXT, PHOTO], "Sale and Object Removal stay on top of the result."),
                           ([hidden(ONE), TEXT, PHOTO], "Sale stays on top of the result."),
                           ([TEXT, ONE, PHOTO], "Sale stays on top of the result."),
                           ([ONE, folder(20, "Design", PHOTO), BACK], "Object Removal stays on top of the result."),
                           ([ONE, folder(20, "Design", TEXT, PHOTO)],
                            "Sale and Object Removal stay on top of the result."),
                           ([folder(20, "Group 1", hidden(ONE)), TEXT, PHOTO], "Sale stays on top of the result."),
                           # Switched off with the layer they are clipped to, they are on top of nothing.
                           ([clipped(CURVES), clipped(ONE), hidden(layer(30, "Person")), PHOTO], "")):
            with self.subTest([row["name"] for row in tree], n=len(tree)):
                view = card(tree, 1)
                self.assertEqual((view.line, view.warn), (line, False))

    def test_a_new_layer_under_an_earlier_result_says_how_to_free_it(self):
        # With the photo chosen after a Keep, PhotoCraft puts new text or Curves under the repair: the words are cut off
        # there, and the repair keeps its old colours.
        for kind in ("Type", "Adjustment", "Fill", "Shape"):
            for on_layer in (True, False):
                with self.subTest(kind, on_layer=on_layer):
                    view = card([TWO, ONE, layer(9, "Sale", kind), PHOTO], 9, on_layer=on_layer)
                    self.assertEqual((view.line, view.warn), (
                        "Sale is under Object Removal. Drag it up in the Layers panel.", True))
                    self.assertEqual((view.blocked, view.show), ("", True))
        self.assertEqual(card([ONE, folder(20, "Design", TEXT, PHOTO)], 9).line,
                         "Sale is under Object Removal. Drag it up in the Layers panel.")
        covers = "The result will cover 1 layer: Sale."
        for what, tree, line in (
                ("dragged to the top", [TEXT, ONE, PHOTO], covers),
                ("a result made on it", [layer(12, "Object Removal"), TEXT, PHOTO], covers),
                ("the result switched off", [hidden(ONE), TEXT, PHOTO], covers),
                ("in a clip", [clipped(ONE), clipped(TEXT), PHOTO], covers),
                # A photo gets a new number when it is no longer the Background or becomes a Smart Object.
                ("a picture", [ONE, layer(9, "Sale"), BACK], ""),
                ("a Smart Object", [ONE, layer(9, "Sale", "Smart Object"), BACK], covers)):
            with self.subTest(what):
                self.assertEqual(card(tree, 9).line, line)

    def test_a_layer_in_a_results_folder_counts_as_the_folder_also_after_reopening(self):
        for chosen in (5, 6, 4):
            for folders in (frozenset({4}), frozenset()):  # made in this session, or known by its name alone
                with self.subTest(chosen=chosen, folders=folders):
                    scope = layer_scope.resolve([TEXT, KEPT_ALL, PHOTO], chosen, folders)
                    self.assertEqual((scope.id, scope.parent, [i["id"] for i in scope.above]), (4, None, [9]))
        # A folder of the artist's with a result in it is no folder of Roodini's.
        scope = layer_scope.resolve([folder(20, "Retouch", ONE, layer(22, "Spots")), PHOTO], 22)
        self.assertEqual((scope.id, scope.parent, scope.below), (22, 20, 2))

    def test_a_result_that_covers_the_picture_is_the_photo_from_then_on(self):
        night = layer(12, "Edit (OpenAI)")
        for tree, above in (([ONE, night, PHOTO], 2), ([KEPT_ALL, ONE, night, PHOTO], 4)):
            with self.subTest(above=above):
                scope = layer_scope.resolve(tree, 12, frozenset({12}))
                self.assertEqual((scope.id, scope.above, scope.below), (12, [], above))
                self.assertFalse(card(tree, 12, frozenset({12})).show)
        self.assertEqual(layer_scope.resolve([ONE, night, PHOTO], 1, frozenset({12})).below, 2)  # and part of the photo

    def test_the_clip_words_only_where_the_next_result_is_clipped(self):
        words = "The result is clipped to \u201cPhoto\u201d, like a layer you add there in PhotoCraft."
        self.assertIn(words, card([TEXT, clipped(CURVES), clipped(ONE), PHOTO], 1).tip)
        self.assertIn(words, card([TEXT, clipped(ONE), PHOTO], 1).tip)
        for tree in ([TEXT, TWO, clipped(ONE), PHOTO], [TEXT, clipped(CURVES), ONE, PHOTO], [TEXT, ONE, PHOTO]):
            self.assertNotIn("clipped", card(tree, 1).tip)

    def test_the_tips_have_their_new_words(self):
        self.assertEqual(card([TEXT, ONE, PHOTO], 1).tip, "Roodini looks at \u201cPhoto\u201d and the layers under it. "
                                                          "The result goes directly above it.")
        self.assertEqual(card([TEXT, ONE, PHOTO], 1, on_layer=False).tip,
                         "Roodini looks at everything you see. The result goes on top of all layers.")


# PhotoCraft in memory ------------------------------------------------------------------------------------------------


class Desk(paper.Paper):
    """``Paper`` with what PhotoCraft 0.24.6's engine does with clipped layers and with the chosen layer:

    - a copy goes directly above the chosen layer, and it is clipped when the layer above it is: directly above a layer
      with others clipped to it, or in between those. Above the topmost of them it is not;
    - ``layer.moveTo`` between clipped layers clips the moved one, above the topmost of them it stays as it was, and
      above a layer that is not clipped, or into a folder, it is not clipped any more. The moved layer is chosen;
    - after a deletion the layer under the deleted one is chosen;
    - Undo chooses what was chosen when the step it takes back was made;
    - choosing a layer moves the revision and is no History step.

    ``refused``: commands PhotoCraft refuses in the artist's picture."""

    def __init__(self, exchange, layers, *, active=1, **options):
        self.refused = set()
        super().__init__(exchange, layers, active=active, **options)

    def flat(self, doc=None):
        """What it shows of ``doc``: clipped layers show only where the layer they are clipped to does."""
        doc = doc or self.artist

        def drawn(row):
            if "children" in row:
                return stack(row["children"])
            picture = row["art"].image.copy()
            if row.get("mask") is not None:
                picture.putalpha(ImageChops.multiply(picture.getchannel("A"), row["mask"].image))
            return picture

        def stack(rows):
            out, k = Image.new("RGBA", (doc["width"], doc["height"])), len(rows) - 1
            while k >= 0:
                base, held, k = rows[k], [], k - 1
                while k >= 0 and rows[k].get("clipped"):
                    held.append(rows[k])
                    k -= 1
                if not base["visible"]:
                    continue  # its clip goes with it
                picture = drawn(base)
                shape = picture.getchannel("A")
                for row in held:
                    if row["visible"]:
                        picture.alpha_composite(drawn(row))
                if held:
                    picture.putalpha(shape)
                out.alpha_composite(picture)
            return out

        return stack(doc["layers"])

    def _view(self, doc, tree):
        out = super()._view(doc, tree)
        for item, row in zip(out, tree, strict=True):
            box = row["art"].image.getbbox() if "art" in row else None
            item.update(clipped=bool(row.get("clipped")), selected=row["id"] == doc["active"],
                        bounds=[box[0], box[1], box[2] - box[0], box[3] - box[1]] if box else None)
        return out

    def _flat(self, doc, row, depth, parent):
        return {**super()._flat(doc, row, depth, parent), "active": row["id"] == doc["active"]}

    def _remember_chosen(self, doc):
        layers, _active, *rest = doc["states"][-1]
        doc["states"][-1] = (layers, doc["active"], *rest)

    def click(self, layer_id):
        super().click(layer_id)
        self._remember_chosen(self.artist)

    def run(self, command, **p):
        doc = self.docs[self.active]
        if command in self.refused and doc is self.artist:
            self.log.append((command, p))
            raise ControlError(f"engine.execute: {command}: refused")
        if command == "layer.copyToDocument" and not self.fail_copy and not self.dialog:
            target = self.docs[p["document"]]
            siblings, k, _ = self.find(target, target["active"])
            row = siblings[k]
            if "children" not in row or not target["open"].get(row["id"], True):
                self.log.append((command, p))
                new = self._clone(self.row(p["layers"][0], self.docs[p.get("source", self.active)]), target)
                new["clipped"] = k > 0 and bool(siblings[k - 1].get("clipped"))
                siblings.insert(k, new)
                target["active"] = new["id"]
                self._step(target, "Duplicate Layer")
                return {"layers": [new["id"]]}
        if command == "layer.moveTo" and not self.dialog:
            self.log.append((command, p))
            moved = self._remove(doc, p["layer"])
            siblings, k, _ = self.find(doc, p["target"])
            if p["position"] == "into":
                moved["clipped"] = False
                siblings[k]["children"].insert(0, moved)
            else:
                if k > 0 and siblings[k - 1].get("clipped"):
                    moved["clipped"] = True
                elif not siblings[k].get("clipped"):
                    moved["clipped"] = False
                siblings.insert(k, moved)
            doc["active"] = moved["id"]
            self._step(doc, "Reorder Layers")
            return {}
        if command == "layer.createClippingMask" and not self.dialog:
            self.log.append((command, p))
            self.row(p.get("layer", doc["active"]), doc)["clipped"] = True
            self._step(doc, "Create Clipping Mask")
            return {"layers": [p.get("layer", doc["active"])]}
        if command == "layer.delete" and not self.dialog:
            gone = [p["layer"]] if "layer" in p else list(doc.get("selected") or [doc["active"]])
            if doc["active"] in gone and not self.asks_for_folder(doc, gone):
                top = next(i for i in gone if self.parent(i, doc) not in gone)
                siblings, k, _ = self.find(doc, top)
                left = [row["id"] for row in (*siblings[k + 1:], *reversed(siblings[:k])) if row["id"] not in gone]
                doc["active"] = left[0] if left else doc["layers"][0]["id"]
        reply = super().run(command, **p)
        if command == "layer.select":
            self._remember_chosen(doc)
        return reply

    # what a test asks ------------------------------------------------------------------------------
    def under(self, layer_id):
        """The id of the item directly under ``layer_id`` in its folder, or None."""
        siblings, k, _ = self.find(self.artist, layer_id)
        return siblings[k + 1]["id"] if k + 1 < len(siblings) else None

    def lines(self):
        """The Layers panel, top first: "name", with "(clipped)" and, in a folder, two spaces before it. Without the method
        that a result's name ends with (test_made_with): where the layers lie is what is told here."""
        return ["  " * depth + made_with.unsigned(row["name"]) + (" (clipped)" if row.get("clipped") else "")
                for row, depth, _ in self.rows(self.artist["layers"])]


def mark(layer_id):
    """Where a layer of a tree (``painted``) has its pixels, and their colour: a square of its own, below the spots."""
    x = layer_id % 15 * 4
    return (x, 40, x + 4, 44), (200, layer_id * 2, 90, 255)


def painted(tree):
    """``tree`` with pixels: the photo and the lowest layer are pictures, every other layer has its ``mark``. A layer
    clipped to a kept result lies on the left half of that one's mark, as it shows nowhere else."""
    def paint(rows, lowest):
        out = []
        for k, row in enumerate(rows):
            row = dict(row)
            if "children" in row:
                row["children"] = paint(row["children"], None)
            elif row["id"] in (1, lowest):
                row["art"] = paper.Still(paper.photo())
            else:
                box, colour = mark(row["id"])
                base = next(r for r in rows[k:] if not r.get("clipped"))
                if row.get("clipped") and base["id"] not in (1, lowest):
                    box = mark(base["id"])[0]
                    box = (box[0], box[1], box[0] + 2, box[3])
                art = Image.new("RGBA", SIZE)
                art.paste(colour, box)
                row["art"] = paper.Still(art)
            out.append(row)
        return out

    return paint(tree, tree[-1]["id"])


def shown(picture):
    """The ids of the layers whose ``mark`` shows in ``picture``."""
    colours = {colour for _count, colour in picture.getcolors(SIZE[0] * SIZE[1])}
    return {i for i in range(2, 90) if mark(i)[1] in colours}


class Rig(paper.Rig):
    """The real service and bridge on a ``Desk``. ``PHOTO`` is the layer the artist works on."""

    SPOTS = ((2, 2, 10, 10), (14, 2, 22, 10), (26, 2, 34, 10), (38, 2, 46, 10), (50, 2, 58, 10))

    def editor(self, layers=None, **options):
        pc = Desk(self.profile / "exchange", painted([PHOTO] if layers is None else layers), **options)
        return pc, PhotoCraftBridge(pc, self.profile / "exchange", self.profile)

    def service(self, layers=None, **options):
        svc, pc = super().service(layers, **options)
        self.notes = []
        svc.bridge.notify = self.notes.append
        return svc, pc

    def card(self, svc, pc, mode="remove", on_layer=True):
        """What the bar or the card shows, from what the watcher sees."""
        doc = pc._inspect(pc.artist)
        return layer_scope.view({"document": {"name": doc["name"]}, "selection": doc["selectionBounds"],
                                 "layers": layer_scope.summary(doc["layers"], doc["activeLayer"],
                                                               svc.bridge.result_groups(doc["name"]))}, mode, on_layer)

    def remove(self, svc, pc, spot=0, count=1, on_layer=True, **more):
        """Select ``spot`` and press Remove; the job is sent what the bar shows. Returns that. ``pc.before`` is the
        picture as the artist saw it then."""
        pc.pick(self.SPOTS[spot] if isinstance(spot, int) else spot)
        view, pc.before = self.card(svc, pc, on_layer=on_layer), pc.flat()
        self.job(svc, "fill", {**REMOVAL, "variations": count, **view.params, **more})
        return view

    def during(self, svc, action):
        """``action``: what the artist does while the job's model works, after the job read the picture."""
        fill = svc.app.generative_fill

        def working(*args, **options):
            made = fill(*args, **options)
            action()
            return made

        svc.app.generative_fill = working

    def saw(self, svc, run=-1):
        """The picture a run of ``svc`` was shown."""
        return Image.frombytes("RGBA", SIZE, svc.app.seen[run][2])

    def repaired(self, svc, run=-1):
        """The numbers of the spots a run was shown repaired already."""
        picture, photo = self.saw(svc, run), paper.photo()
        return [n for n, box in enumerate(self.SPOTS) if picture.crop(box).tobytes() != photo.crop(box).tobytes()]

    def chosen(self, pc):
        return made_with.unsigned(pc.row(pc.artist["active"])["name"])

    def shows(self, pc, spot=0):
        """Whether the artist sees the result of a job on ``spot``: all of it looks different from before the job."""
        now, then = pc.flat().crop(self.SPOTS[spot]), pc.before.crop(self.SPOTS[spot])
        return all(a != b for a, b in zip(now.getdata(), then.getdata(), strict=True))


class PlaceTests(Rig):
    """What a job reads, and where its result goes."""

    def test_the_rule_for_the_read_and_the_place(self):
        for what, ((tree, chosen), left_out, above, button) in RULE.items():
            for forced in (False, True):  # as the bar sends it, and "this layer" also where there is nothing to choose
                with self.subTest(what, forced=forced):
                    svc, pc = self.service(tree, active=chosen)
                    was = {row["id"] for row, _, _ in pc.rows(pc.artist["layers"])}
                    gone = {i for row, _, _ in pc.rows(pc.artist["layers"]) if row["id"] in left_out
                            for i in layer_ids([row])}
                    ever = shown(pc.flat())
                    history = [*pc.artist["history"], "Rectangular Marquee"]
                    self.remove(svc, pc, **({"scope": "layer", "layer": chosen} if forced else {}))
                    self.assertEqual(shown(self.saw(svc)), ever - gone)
                    (made,) = svc.layers
                    in_layer_mode = forced or button or what in UNDER_ONE_SWITCHED_OFF
                    self.assertEqual(pc.under(made.id), above if in_layer_mode else tree[0]["id"], pc.lines())
                    self.assertEqual({row["id"] for row, _, _ in pc.rows(pc.artist["layers"])} - was, {made.id})
                    self.assertEqual(len(pc.artist["history"]), len(history) + 1)  # one step, whatever it took
                    self.assertEqual(pc.artist["history"][:-1], history)
                    self.assertTrue(self.shows(pc), pc.lines())
                    self.assertEqual(self.notes, [])
                    svc.keep("selected")
                    self.assertEqual(len(pc.artist["history"]), len(history) + 1)
                    self.assertEqual(pc.under(made.id), above if in_layer_mode else tree[0]["id"], pc.lines())
                    self.assertTrue(self.shows(pc), pc.lines())

    def test_a_layer_switched_off_meanwhile_is_not_covered_when_it_is_shown_again(self):
        """A cut-out person before a background that is repaired: the first time with the person in the picture, then
        with it switched off. There is nothing to choose then, and "on top of all layers" was on top of the person."""
        person = {**layer(30, "Person"), "art": paper.Still(Image.new("RGBA", SIZE, (90, 60, 30, 255)))}
        for first in (True, False):  # with a result under the person already, and without one
            with self.subTest(first=first):
                svc, pc = self.service()
                pc.artist["layers"].insert(0, dict(person))
                pc._step(pc.artist, "Place Image")
                whole = pc.flat()
                if first:
                    self.assertTrue(self.remove(svc, pc, 0).show)
                    svc.keep("selected")
                pc.eye(30, False)
                view = self.remove(svc, pc, 1, 2)
                self.assertEqual((view.show, view.line), (False, ""))
                self.assertEqual(self.repaired(svc), [0] if first else [])
                self.assertTrue(self.shows(pc, 1))
                svc.keep("selected")
                self.assertEqual((pc.lines(), self.chosen(pc)), (
                    ["Person", *["Object Removal"] * (1 + first), "Photo"], "Photo"))
                pc.eye(30, True)
                self.assertEqual(pc.flat().tobytes(), whole.tobytes())
                self.assertEqual(self.notes, [])
        # With "Whole picture" chosen it goes on top of all layers, as its tip says.
        view = card([hidden(TEXT), PHOTO], 1, on_layer=False)
        self.assertEqual((view.show, view.params), (False, {}))
        # Under an older result it would not show: on top, as before.
        self.assertEqual(card([ONE, hidden(TEXT), folder(20, "Design", PHOTO)], 1).params, {})

    def test_clipped_results_stay_in_order_and_one_step(self):
        tree = [TEXT, clipped(CURVES), PHOTO]
        for keep in ("selected", "all"):
            with self.subTest(keep=keep):
                svc, pc = self.service(tree)
                done = []
                for spot, count in ((0, 1), (1, 2), (2, 1)):
                    before = len(pc.artist["history"]) + 1  # with the selection
                    self.remove(svc, pc, spot, count)
                    self.assertEqual(len(pc.artist["history"]), before + 1, pc.artist["history"])
                    self.assertEqual(self.repaired(svc), [n for n, _count in enumerate(done)])
                    svc.keep(keep)
                    self.assertEqual(len(pc.artist["history"]), before + 1, pc.artist["history"])
                    done.append(count)
                rows = pc.artist["layers"]
                self.assertEqual([made_with.unsigned(row["name"]) for row in rows], ["Sale", "Curves 1", *["Object Removal"] * 3, "Photo"])
                self.assertEqual([bool(row.get("clipped")) for row in rows], [False, True, True, True, True, False])
                # The newest on top: each was made on the picture with the ones before it.
                ids = [row["id"] for row in rows[2:5]]
                self.assertEqual(ids, sorted(ids, reverse=True))
                self.assertEqual(self.notes, [])
                for _ in range(2 * 3):  # each selection and each result, one Undo each
                    pc.undo()
                self.assertEqual(pc.lines(), ["Sale", "Curves 1 (clipped)", "Photo"])

    def test_more_results_in_a_clip_go_above_the_first_ones(self):
        svc, pc = self.service([clipped(CURVES), clipped(ONE), PHOTO])
        self.remove(svc, pc, 0, 2)
        self.remove(svc, pc, 0, 1)  # + More
        first, _second, more = svc.layers
        self.assertEqual([row["id"] for row in pc.artist["layers"]], [8, more.id, first.group, 2, 1])
        self.assertTrue(all(row["clipped"] for row in pc.artist["layers"][:-1]))
        self.assertEqual(self.notes, [])

    def test_a_result_is_clipped_only_where_photocraft_does_not_do_it(self):
        texture = clipped(layer(30, "Texture"))
        for tree, chosen, asked in (([clipped(CURVES), PHOTO], 1, 0), ([clipped(CURVES), clipped(ONE), PHOTO], 1, 0),
                                    ([TEXT, clipped(ONE), PHOTO], 1, 1), ([texture, PHOTO], 30, 1),
                                    ([clipped(CURVES), texture, PHOTO], 30, 0)):
            with self.subTest(tree=[row["name"] for row in tree]):
                svc, pc = self.service(tree, active=chosen)
                self.remove(svc, pc)
                self.assertTrue(pc.row(svc.layers[0].id)["clipped"])
                self.assertEqual(len(pc.commands("layer.createClippingMask")), asked)
                self.assertEqual((len(pc.artist["history"]), self.notes), (3, []))

    def test_a_clip_photocraft_refuses_is_said_and_nothing_is_lost_or_doubled(self):
        svc, pc = self.service([TEXT, clipped(ONE), PHOTO])
        pc.refused.add("layer.createClippingMask")
        self.remove(svc, pc)
        self.assertEqual(pc.lines(), ["Sale", "Object Removal", "Object Removal (clipped)", "Photo"])
        self.assertEqual(self.notes, [layer_scope.NOT_CLIPPED.format(base="Photo")])
        self.assertEqual(len(pc.artist["history"]), 3)

    def test_a_corrected_result_stays_in_its_place(self):
        """``set_layer_rgba`` for a result that is in the picture already: a copy with the new pixels, then the old one
        goes."""
        for tree, chosen, steps in (([TEXT, PHOTO], 1, 2), ([clipped(CURVES), clipped(ONE), PHOTO], 1, 2),
                                    ([TEXT, clipped(ONE), PHOTO], 1, 3), ([TEXT, clipped(layer(30, "Texture")), PHOTO],
                                                                          30, 3)):
            with self.subTest(tree=[row["name"] for row in tree]):
                svc, pc = self.service(tree, active=chosen)
                self.remove(svc, pc)
                (made,), before, lines = svc.layers, len(pc.artist["history"]), pc.lines()
                old, under = made.id, pc.under(made.id)
                white = b"\xff" * len(made.rgba)
                svc.bridge.set_layer_rgba(made, white)
                self.assertNotEqual(made.id, old)
                self.assertEqual((pc.lines(), pc.under(made.id)), (lines, under))
                self.assertEqual(len(pc.artist["history"]) - before, steps)
                self.assertEqual(pc.flat().getpixel((4, 4)), (255, 255, 255, 255))

    def test_keep_after_a_change_leaves_a_clipped_result_clipped(self):
        # Keep then moves the result out of its folder. Out of the topmost folder of a clip it came unclipped, and the
        # next job would not have counted it as part of the photo.
        for tree, chosen in (([TEXT, clipped(ONE), PHOTO], 1), ([TEXT, clipped(layer(30, "Texture")), PHOTO], 30)):
            with self.subTest(chosen=chosen):
                svc, pc = self.service(tree, active=chosen)
                self.remove(svc, pc, 0, 2)
                self.assertTrue(pc.row(svc.layers[0].group)["clipped"])
                pc.deselect()
                before = len(pc.artist["history"])
                kept = svc.layers[0]
                svc.keep("selected")
                self.assertEqual((pc.artist["layers"][1]["id"], pc.under(kept.id)), (kept.id, tree[1]["id"]))
                self.assertTrue(pc.row(kept.id)["clipped"])
                self.assertEqual(len(pc.artist["history"]), before + 1)
                self.remove(svc, pc, 1)
                self.assertEqual(self.repaired(svc), [0])
                self.assertEqual(pc.under(svc.layers[0].id), kept.id)
                self.assertEqual(self.notes, [])

    def test_a_refused_clip_does_not_stop_a_keep_half_way(self):
        svc, pc = self.service([TEXT, clipped(ONE), PHOTO])
        self.remove(svc, pc, 0, 2)
        pc.deselect()
        pc.refused.add("layer.createClippingMask")
        self.assertEqual(svc.keep("selected"), "")
        self.assertEqual(pc.lines(), ["Sale", "Object Removal", "Object Removal (clipped)", "Photo"])
        self.assertEqual(self.notes, [layer_scope.NOT_CLIPPED.format(base="Photo")])
        self.assertEqual((pc.artist["history"][-1], self.chosen(pc)), ("Keep result", "Photo"))

    def test_the_layers_as_they_lie_when_the_result_is_ready(self):
        """What the artist did to an earlier result while the job ran."""
        def moved(pc):  # onto the caption, by hand
            rows = pc.artist["layers"]
            rows.insert(0, rows.pop(1))
            pc._step(pc.artist, "Reorder Layers")

        def corrected(pc):  # a colour correction clipped to it
            pc.artist["layers"].insert(1, clipped(CURVES) | {"art": paper.Still(Image.new("RGBA", SIZE))})
            pc._step(pc.artist, "New Curves Layer")

        def deleted(pc):
            pc.run("layer.delete", layer=2)

        for what, act, lines in (("moved", moved, ["Object Removal", "Sale", "Object Removal", "Photo"]),
                                 ("corrected", corrected, ["Sale", "Object Removal", "Curves 1 (clipped)",
                                                           "Object Removal", "Photo"]),
                                 ("deleted", deleted, ["Sale", "Object Removal", "Photo"])):
            with self.subTest(what):
                svc, pc = self.service([TEXT, ONE, PHOTO])
                pc.pick(self.SPOTS[0])
                view = self.card(svc, pc)
                self.during(svc, lambda act=act, pc=pc: act(pc))
                thread = paper.keepwork.held(svc, "fill", {**REMOVAL, "variations": 1, **view.params})
                self.assertEqual(svc.state.held, "changed", svc.state.message)
                paper.keepwork.answer(svc, thread, "add")
                self.assertEqual((svc.state.state, self.notes), ("done", []), svc.state.message)
                self.assertEqual(pc.lines(), lines)
                self.assertNotIn("clipped", pc.lines()[lines.index("Object Removal")])

    def test_brought_back_results_go_above_the_kept_ones(self):
        for keep, change in (("none", False), ("none", True), ("selected", False), ("selected", True)):
            with self.subTest(keep=keep, change=change):
                svc, pc = self.service([TEXT, ONE, PHOTO])
                self.remove(svc, pc, 0, 2)
                kept = svc.layers[0]
                if change:
                    pc.deselect()  # Keep and Discard then work by layer
                svc.keep(keep)
                svc.bring_back()
                back = svc.layers[0]
                top = back.id if back.group is None else back.group
                self.assertEqual(pc.under(top), kept.id if keep == "selected" else 2, pc.lines())
                self.assertEqual((pc.artist["layers"][0]["id"], self.notes), (9, []))


class ChoiceTests(Rig):
    """After Keep, Keep all and Discard the artist's own layer is the chosen one again."""

    def test_keep_keep_all_and_discard_give_the_layer_back(self):
        for tree in ([PHOTO], [TEXT, PHOTO], [TEXT, ONE, PHOTO], [clipped(CURVES), clipped(ONE), PHOTO]):
            for which in ("selected", "all", "none"):
                for count, changed in ((1, False), (2, False), (2, True)):
                    with self.subTest(tree=[row["name"] for row in tree], which=which, count=count, changed=changed):
                        svc, pc = self.service(tree)
                        self.remove(svc, pc, 0, count)
                        self.assertNotEqual(pc.artist["active"], 1)  # the result the card shows, as before
                        if changed:
                            pc.deselect()
                        steps = len(pc.artist["history"])
                        self.assertEqual(svc.keep(which), "")
                        self.assertEqual(self.chosen(pc), "Photo")
                        # Choosing a layer is no step: Keep makes the results' step the kept one's, or adds one.
                        self.assertEqual(len(pc.artist["history"]) - steps, int(which == "none" or (
                            which == "selected" and changed)))
                        self.assertEqual(self.notes, [])

    def test_no_extra_row_after_the_first_keep(self):
        svc, pc = self.service()
        for spot in range(3):
            view = self.remove(svc, pc, spot, 2)
            self.assertEqual((view.show, view.params), (False, {}))
            self.assertEqual(self.repaired(svc), list(range(spot)))  # it sees the earlier ones
            svc.keep("selected")
            self.assertEqual(pc.lines(), [*["Object Removal"] * (spot + 1), "Photo"])
            self.assertEqual((self.chosen(pc), self.card(svc, pc).show), ("Photo", False))

    def test_a_caption_added_after_the_first_keeps(self):
        """The row appears; the caption stays on top of the result and is not in what the job reads, the earlier repairs
        are. PhotoCraft puts it directly above the photo, the chosen layer; the artist may drag it to the top."""
        for dragged in (False, True):
            with self.subTest(dragged=dragged):
                svc, pc = self.service()
                for spot in range(2):
                    self.remove(svc, pc, spot)
                    svc.keep("selected")
                caption = {**painted([TEXT, PHOTO])[0], "id": next(pc.ids)}
                pc.artist["layers"].insert(0 if dragged else -1, caption)
                pc.artist["active"] = caption["id"]
                pc._step(pc.artist, "New Type Layer")
                pc.click(1)
                for spot in (2, 3):
                    view = self.remove(svc, pc, spot)
                    self.assertEqual((view.button, view.line), (
                        "Photo and below", "Sale stays on top of the result." if dragged else
                        "Sale and Object Removal · RORem stay on top of the result."))
                    self.assertEqual((self.repaired(svc), shown(self.saw(svc))), (list(range(spot)), set()))
                    svc.keep("selected")
                    self.assertEqual(self.chosen(pc), "Photo")
                self.assertEqual(pc.lines(), ["Sale", *["Object Removal"] * 4, "Photo"] if dragged else
                                 [*["Object Removal"] * 2, "Sale", *["Object Removal"] * 2, "Photo"])
                self.assertEqual(self.notes, [])

    def test_edit_and_expand_too(self):
        svc, pc = self.service()
        pc.pick(self.SPOTS[0])
        self.job(svc, "fill", EDIT)
        svc.keep("selected")
        self.assertEqual((pc.lines(), self.chosen(pc)), (["Generative Fill", "Photo"], "Photo"))
        for engine in ("shared", "own"):
            for which in ("selected", "none"):
                for changed in (False, True):
                    with self.subTest(engine=engine, which=which, changed=changed):
                        svc, pc = self.service()
                        if engine == "shared":
                            self.job(svc, "fill", self.shared(svc, pc))
                        else:
                            self.own(svc)
                            self.job(svc, "expand", paper.EXPAND)
                        if changed:
                            pc.pick(self.SPOTS[1])
                        svc.keep(which)
                        self.assertEqual(self.chosen(pc), "Photo")
                        self.assertFalse(self.card(svc, pc).show)

    def test_a_layer_chosen_meanwhile_stays(self):
        tree = [TEXT, layer(20, "Logo"), PHOTO]
        for which in ("selected", "all", "none"):
            for when in ("while the job runs", "while the results wait", "both"):
                with self.subTest(which=which, when=when):
                    svc, pc = self.service(tree)
                    if when != "while the results wait":
                        self.during(svc, lambda pc=pc: pc.click(20))
                    self.remove(svc, pc, 0, 2)
                    if when != "while the job runs":
                        pc.click(9)
                    svc.keep(which)
                    self.assertEqual(self.chosen(pc), "Logo" if when == "while the job runs" else "Sale")

    def test_a_layer_below_the_one_worked_on_chosen_meanwhile_stays_too(self):
        # Its next run does not see the result just kept, as its line says. It is the artist's choice all the same.
        for which in ("selected", "all", "none"):
            for when in ("while the job runs", "while the results wait"):
                with self.subTest(which=which, when=when):
                    svc, pc = self.service([TEXT, layer(20, "Retouch"), PHOTO], active=20)
                    if when == "while the job runs":
                        self.during(svc, lambda pc=pc: pc.click(1))
                    self.remove(svc, pc, 0, 2)
                    if when == "while the results wait":
                        pc.click(1)
                    svc.keep(which)
                    self.assertEqual(self.chosen(pc), "Photo")

    def test_a_layer_clicked_right_after_keep_was_pressed_stays(self):
        # Keep builds the layer first, half a second or more, and only then takes the job's step back.
        for tree in ([TEXT, PHOTO], [TEXT, ONE, PHOTO]):
            for count in (1, 2):
                with self.subTest(tree=len(tree), count=count):
                    svc, pc = self.service(tree)
                    self.remove(svc, pc, 0, count)
                    build = svc.bridge._build

                    def building(*args, pc=pc, build=build):
                        made = build(*args)
                        pc.click(9)
                        return made

                    svc.bridge._build = building
                    svc.keep("selected")
                    self.assertEqual((self.chosen(pc), self.notes), ("Sale", []))
                    self.assertEqual(pc.lines(), ["Sale", *["Object Removal"] * (len(tree) - 1), "Photo"])

    def test_a_result_dragged_away_while_it_waits_changes_nothing(self):
        svc, pc = self.service([TEXT, PHOTO])
        self.remove(svc, pc)
        rows = pc.artist["layers"]
        rows.insert(0, rows.pop(1))  # onto the caption, by hand
        pc._step(pc.artist, "Reorder Layers")
        svc.keep("selected")
        self.assertEqual((pc.lines(), self.chosen(pc)), (["Object Removal", "Sale", "Photo"], "Photo"))

    def test_a_layer_of_the_artists_in_a_folder_of_results_is_chosen_again(self):
        # With a result of that folder chosen, PhotoCraft puts new text into the folder.
        mixed = folder(4, "Object Removal", TEXT, layer(5, "Object Removal (1)"))
        for which in ("selected", "all", "none"):
            with self.subTest(which=which):
                svc, pc = self.service([mixed, PHOTO], active=9)
                self.remove(svc, pc, 0, 2)
                self.assertEqual(pc.artist["layers"][1]["id"], 4)  # above the folder, not in it
                svc.keep(which)
                self.assertEqual(self.chosen(pc), "Sale")

    def test_a_click_on_a_result_or_their_folder_is_not_another_layer(self):
        for click in ("the other result", "their folder"):
            for which in ("selected", "all", "none"):
                with self.subTest(click=click, which=which):
                    svc, pc = self.service()
                    self.remove(svc, pc, 0, 2)
                    pc.click(svc.layers[1].id if click == "the other result" else svc.layers[0].group)
                    svc.keep(which)
                    self.assertEqual(self.chosen(pc), "Photo")

    def test_the_folder_of_the_artists_a_result_went_into_is_one(self):
        svc, pc = self.service([folder(20, "Design", TEXT, PHOTO), BACK])
        self.remove(svc, pc)
        pc.click(20)
        svc.keep("selected")
        self.assertEqual(self.chosen(pc), "Design")

    def test_a_result_over_the_whole_picture_stays_chosen(self):
        for which, count in (("selected", 1), ("selected", 2), ("all", 1)):
            with self.subTest(which=which, count=count):
                svc, pc = self.service()
                self.remove(svc, pc, (0, 0, *SIZE), count)
                night = svc.layers[0]
                svc.keep(which)
                self.assertEqual(pc.artist["active"], night.id)
                self.assertFalse(self.card(svc, pc).show)
                # It is the photo from then on: later results count as part of it, and it is chosen again after them.
                for spot in range(2):
                    self.assertFalse(self.remove(svc, pc, spot).show)
                    self.assertEqual(self.saw(svc).tobytes(), pc.before.tobytes())
                    svc.keep("selected")
                    self.assertEqual(pc.artist["active"], night.id)
                    self.assertFalse(self.card(svc, pc).show)

    def test_all_kept_with_one_over_the_whole_picture(self):
        svc, pc = self.service()
        self.remove(svc, pc, (0, 0, *SIZE), 2)
        night = svc.layers[0]
        svc.keep("all")
        self.assertEqual(pc.artist["active"], night.id)  # in the results' folder
        self.remove(svc, pc, 0)
        svc.keep("selected")
        self.remove(svc, pc, 1)
        self.assertEqual(self.saw(svc).tobytes(), pc.before.tobytes())  # with the one just kept

    def test_a_hidden_or_soft_result_does_not_cover_it(self):
        svc, pc = self.service()
        self.remove(svc, pc, (0, 0, *SIZE), 2)
        for result in svc.layers:
            pc.eye(result.id, False)
        svc.keep("all")
        self.assertEqual(self.chosen(pc), "Photo")
        svc, pc = self.service()
        self.remove(svc, pc, (0, 0, SIZE[0], SIZE[1] - 1))
        svc.keep("selected")
        self.assertEqual(self.chosen(pc), "Photo")

    def test_generate_keeps_its_layer(self):
        for which in ("selected", "all"):
            with self.subTest(which=which):
                svc, pc = self.generated()
                made = svc.layers[0]
                svc.keep(which)
                self.assertEqual(pc.artist["active"], made.id)
        svc, pc = self.generated()
        svc.keep("none")  # nothing of it is left to be chosen
        self.assertEqual(self.chosen(pc), "Photo")

    def generated(self):
        svc, pc = self.service([TEXT, ONE, PHOTO])
        request = paper.canvas_work.CanvasRequest(document=paper.key_for(0, pc._inspect(pc.artist)))
        self.job(svc, "generate", {**GENERATE, "_canvas_request": request, **self.card(svc, pc, "generate").params})
        self.assertEqual(pc.root_names(), ["Sale", "Generate", "Object Removal", "Photo"])
        return svc, pc

    def test_more_uses_the_first_runs_layer(self):
        for click in (False, True):
            with self.subTest(click=click):
                svc, pc = self.service([TEXT, ONE, PHOTO])
                self.remove(svc, pc, 0, 2)
                if click:
                    pc.click(9)  # the artist's own choice before + More, which chooses a result again
                self.remove(svc, pc, 0, 2)
                self.assertEqual(len(svc.layers), 4)
                svc.show_variation(3)
                svc.keep("selected")
                self.assertEqual(self.chosen(pc), "Sale" if click else "Photo")

    def test_a_refusal_never_fails_a_keep(self):
        for which in ("selected", "all", "none"):
            for what in ("the choice is refused", "the picture cannot be read", "the layer is gone",
                         "nothing is known"):
                with self.subTest(which=which, what=what):
                    svc, pc = self.service([TEXT, PHOTO] if what == "the layer is gone" else None)
                    self.remove(svc, pc, 0, 2)
                    kept = svc.layers[0]
                    again = svc.bridge.choose_again

                    def late(image, results, svc=svc, pc=pc, what=what, again=again):
                        if what == "the choice is refused":
                            pc.refused.add("layer.select")
                        elif what == "the picture cannot be read":
                            pc.refused.add("document.inspect")
                        elif what == "nothing is known":
                            image.home = None
                        return again(image, results)

                    svc.bridge.choose_again = Mock(side_effect=late)
                    if what == "the layer is gone":
                        pc._remove(pc.artist, 1)
                        pc._step(pc.artist, "Delete Layer")
                    self.assertEqual(svc.keep(which), "")
                    svc.bridge.choose_again.assert_called_once()
                    self.assertEqual((svc.layers, svc._choice_kind), ([], ""))
                    self.assertEqual("Object Removal" in " ".join(pc.lines()), which != "none")
                    if which == "selected":
                        self.assertEqual(pc.artist["active"], kept.id)  # the kept result stays the chosen layer

    def test_a_bridge_without_it_keeps_as_before(self):
        svc = paper.keepwork.service()
        svc._job("fill", {"prompt": "x", "model": "active", "variations": 1})
        self.assertFalse(hasattr(type(svc.bridge), "choose_again"))
        self.assertEqual((svc.keep("selected"), svc.layers), ("", []))

    def test_a_try_photocraft_refused_does_not_count_as_a_choice(self):
        # The layer Roodini chose for the copy is still the chosen one when it tries again.
        for tree in ([TEXT, ONE, PHOTO], [ONE, PHOTO]):
            with self.subTest(tree=[row["name"] for row in tree]):
                svc, pc = self.service(tree)
                refused, run = [], pc.run

                def busy(command, refused=refused, run=run, pc=pc, **p):
                    if command == "layer.copyToDocument" and p["document"] == 0 and len(refused) < 2:
                        refused.append(pc.artist["active"])
                        raise ControlError("engine.execute: layer.copyToDocument: a modal dialog is open")
                    return run(command, **p)

                pc.run = busy
                with patch("roodini_photocraft.service.time.sleep"):
                    self.remove(svc, pc)
                self.assertEqual(refused, [2, 2])
                self.assertEqual(svc.image.home, 1)
                svc.keep("selected")
                self.assertEqual(self.chosen(pc), "Photo")

    def test_another_picture_in_front_stays_in_front(self):
        svc, pc = self.service()
        self.remove(svc, pc, 0, 2)
        other = self.picture(pc, "other.pcraft")
        pc.active = 1
        svc.keep("all")  # nothing of it changes the results' picture
        self.assertEqual((pc.active, other["active"], self.chosen(pc)), (1, other["layers"][0]["id"], "Photo"))

    def test_nothing_is_asked_of_photocraft_when_it_is_chosen_already(self):
        svc, pc = self.service()
        self.remove(svc, pc, 0, 2)
        pc.click(1)
        count = len(pc.commands("layer.select"))
        svc.keep("all")
        self.assertEqual((len(pc.commands("layer.select")), self.chosen(pc)), (count, "Photo"))

    def test_after_an_undo_of_the_results_the_next_keep_still_gives_it_back(self):
        # PhotoCraft's Undo chooses the layer the results went above, the patch of the run before; Roodini the artist's.
        svc, pc = self.service()
        self.remove(svc, pc, 0)
        svc.keep("selected")
        self.remove(svc, pc, 1, 2)
        pc.undo()
        self.look(svc, pc)
        self.assertEqual((svc.layers, self.chosen(pc)), ([], "Photo"))
        self.remove(svc, pc, 2)
        self.assertEqual(self.repaired(svc), [0])
        svc.keep("selected")
        self.assertEqual(self.chosen(pc), "Photo")


class ReopenedTests(Rig):
    """The picture was saved, closed and opened again: the layers have other ids, nothing is known of their making, and
    PhotoCraft chooses the topmost layer, whichever was chosen before (0.24.6, .pcraft, .psd, .psb and .tif)."""

    def reopened(self, tree):
        numbers = iter(range(40, 89))

        def again(rows):
            return [{**row, "id": 1 if row["name"] == "Photo" else next(numbers),
                     **({"children": again(row["children"])} if "children" in row else {})} for row in rows]

        rows = again(tree)
        return self.service(rows, active=rows[0]["id"])

    def test_the_kept_results_are_known_again(self):
        svc, pc = self.reopened([KEPT_ALL, TWO, PHOTO])
        self.assertFalse(self.card(svc, pc).show)  # the topmost one is chosen: there is nothing to choose
        pc.click(1)
        self.assertFalse(self.card(svc, pc).show)
        ever = shown(pc.flat())
        self.assertEqual(len(ever), 2)
        self.remove(svc, pc, 0, scope="layer", layer=1)
        self.assertEqual(shown(self.saw(svc)), ever)
        self.assertEqual(pc.lines()[0], "Object Removal")
        self.assertEqual(pc.under(svc.layers[0].id), pc.artist["layers"][1]["id"])

    def test_the_first_keep_gives_the_photo_not_the_patch_photocraft_had_chosen(self):
        for tree in ([ONE, PHOTO], [TWO, ONE, PHOTO], [KEPT_ALL, PHOTO], [ONE, hidden(TEXT), PHOTO],
                     [ONE, layer(20, "Retouch"), PHOTO], [hidden(TWO), ONE, PHOTO], [hidden(ONE), PHOTO]):
            for which in ("selected", "all", "none"):
                with self.subTest(tree=[row["name"] for row in tree], which=which):
                    svc, pc = self.reopened(tree)
                    first = pc.artist["active"]
                    self.remove(svc, pc, 0, 2)
                    svc.keep(which)
                    if which == "none":
                        self.assertEqual(pc.artist["active"], first)  # as it was found
                        continue
                    self.assertEqual(self.chosen(pc), "Retouch" if tree[1]["name"] == "Retouch" else "Photo")
                    self.remove(svc, pc, 1)
                    self.assertEqual(self.repaired(svc), [0])  # the one just kept is in what the next one sees

    def test_a_switched_off_result_on_top_stops_nothing(self):
        # As Keep all left it, with a caption typed since. PhotoCraft has the switched-off one chosen.
        svc, pc = self.reopened([hidden(TWO), ONE, TEXT, PHOTO])
        view = self.card(svc, pc)
        self.assertEqual((view.button, view.blocked, view.line), ("Object Removal and below", "", ""))
        self.remove(svc, pc, 0)
        self.assertEqual(self.saw(svc).tobytes(), pc.before.tobytes())
        self.assertEqual(pc.under(svc.layers[0].id), pc.artist["layers"][2]["id"])
        self.assertEqual(self.notes, [])

    def test_a_patch_chosen_on_purpose_leaves_the_next_one_chosen(self):
        # With a newer result above it the artist chose this one on purpose. Choosing it again would leave the result
        # just kept out of what the next run sees.
        svc, pc = self.service([TWO, ONE, PHOTO], active=2)
        view = self.remove(svc, pc, 0)
        self.assertEqual(view.button, "Object Removal and below")
        made = svc.layers[0]
        svc.keep("selected")
        self.assertEqual((pc.artist["active"], pc.under(made.id)), (made.id, 2))
        self.remove(svc, pc, 1)
        self.assertEqual((self.repaired(svc), shown(self.saw(svc))), ([0], {2}))
        self.assertEqual(pc.under(svc.layers[0].id), made.id)

    def test_a_result_that_may_cover_the_photo_is_not_passed_over(self):
        # After reopening nothing tells a night made of the whole picture from a patch as large as it: the photo under
        # it may be invisible, so the kept result stays chosen.
        tree = [ONE, layer(12, "Edit (OpenAI)"), PHOTO]
        svc, pc = self.reopened(tree)
        pc.artist["layers"][1]["art"] = paper.Still(Image.new("RGBA", SIZE, (0, 0, 60, 255)))
        self.remove(svc, pc, 0)
        made = svc.layers[0]
        svc.keep("selected")
        self.assertEqual(pc.artist["active"], made.id)
        self.remove(svc, pc, 1)
        self.assertEqual(self.saw(svc).tobytes(), pc.before.tobytes())


class TrackTests(Rig):
    def test_the_layer_a_job_starts_on_is_noted_in_its_one_read(self):
        pc, bridge = self.editor([TEXT, PHOTO])
        since = len(pc.log)
        image = bridge.track(bridge.active_image())
        self.assertEqual((image.home, [c for c, _ in pc.log[since:]]), (1, ["ui.inspect", "document.inspect"]))

    def test_an_older_photocraft_that_does_not_say_what_is_chosen(self):
        svc, pc = self.service()
        inspect, flat = pc._inspect, pc._flat
        pc._inspect = lambda doc: {k: v for k, v in inspect(doc).items() if k != "activeLayer"}
        pc._flat = lambda *args: {k: v for k, v in flat(*args).items() if k != "active"}
        pc.pick(self.SPOTS[0])
        self.job(svc, "fill", REMOVAL)
        self.assertEqual(svc.keep("selected"), "")
        self.assertEqual(self.chosen(pc), "Object Removal")


if __name__ == "__main__":
    unittest.main()
