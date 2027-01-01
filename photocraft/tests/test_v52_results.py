# SPDX-License-Identifier: Apache-2.0
"""0.52.0, results: Bring back after an Expand and after Generate's new picture, + More after a Deselect, Compare with
layers above the chosen one, Cancel in a later step of a large Expand, and the number of results the Remove bar says.

The real Service, PhotoCraftBridge and shared core run against round 1's in-memory PhotoCraft (test_r1_results.Editor)
with real pixels added (``Paper``), so a whole picture can be compared before and after. Engines are stand-ins that
paint one colour. The cards are built in a withdrawn Tk window."""

import copy
import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_auto_removal as auto_removal  # noqa: E402
import test_canvas_work as frames  # noqa: E402
import test_first_edit_revision as keepwork  # noqa: E402 (held, answer: a job whose results wait for the artist)
import test_r1_results as results  # noqa: E402
import test_r2_survive as survive  # noqa: E402
from roodini_photocraft import canvas_submit, canvas_work, layer_scope, outcome, removal_plan  # noqa: E402
from roodini_photocraft import service as service_module  # noqa: E402
from roodini_photocraft.bridge import PCImage, PhotoCraftBridge  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.edit_plan import AUTO_EDIT  # noqa: E402
from roodini_photocraft.selection import key_for  # noqa: E402
from roodini_photocraft.service import (  # noqa: E402
    ASIDE_WORDS,
    BRING_CLOSED,
    BRING_RESIZED,
    CANVAS_STAYS,
    EXPAND_ONE,
    MADE_CLOSED,
    PICTURE_CHANGED,
    WebRunner,
)

from roodini.app import App, NothingSelected  # noqa: E402
from roodini.backend import GenerationResult, ModelSpec  # noqa: E402
from roodini.config import Settings  # noqa: E402
from roodini.remote_models import IDEOGRAM46_INT8_ID, LAMA_ID, QWEN21_LIGHTNING_ID, ROREM_ID  # noqa: E402

SIZE = (64, 48)
FIRST = (8, 6, 24, 20)  # the selection the first results are made with (left, top, right, bottom)
SECOND = (40, 28, 60, 44)  # another one, drawn later
EDIT, REMOVAL = results.EDIT, results.REMOVAL
EXPAND = {"prompt": "", "negative": "", "left": 0, "top": 0, "right": 32, "bottom": 0, "variations": 2, "seed": 7,
          "model": "active"}  # two steps of 16 pixels (geometry.expand_rounds)
UNCHANGED = "Cancelled - the image was left unchanged."
GROWN = ("The canvas of photo.pcraft has already changed. "
         "To go back, use Undo in PhotoCraft until the old canvas returns.")
pixel = results.pixel


def photo(size=SIZE):
    """A picture whose neighbouring pixels differ, so one put back a pixel off is noticed."""
    out = Image.new("RGBA", size)
    out.putdata([(x * 3 % 256, y * 5 % 256, (x * 7 + y * 11) % 256, 255)
                 for y in range(size[1]) for x in range(size[0])])
    return out


def plane(box, size=SIZE):
    out = Image.new("L", size)
    out.paste(255, box)
    return out


def moved(picture, size, at):
    out = Image.new(picture.mode, size)
    out.paste(picture, at)
    return out


def encoded(picture):
    data = io.BytesIO()
    picture.save(data, "PNG")
    return data.getvalue()


class Still:
    """Pixels no step changes in place: the copies the History keeps share them."""

    def __init__(self, image):
        self.image = image

    def __deepcopy__(self, _memo):
        return self


class Paper(results.Editor):
    """Round 1's PhotoCraft with pixels: every layer holds its picture and mask, a crop moves them, the canvas can be
    copied, saved and compared (``flat``), and the selection is part of the History. A new picture has the size of its
    file. ``dialog``: PhotoCraft shows a dialog and refuses every command that changes something."""

    def __init__(self, exchange, layers, *, active=3, size=SIZE):
        self.dialog = False
        super().__init__(exchange, copy.deepcopy(layers), active=active)
        self.docs.clear()
        doc = self._new_doc("photo.pcraft", size, layers, path="C:/art/photo.pcraft")
        doc["active"] = active
        self._step(doc, "Open")

    def _new_doc(self, name, size, layers, path=None):
        doc = super()._new_doc(name, size, layers, path)
        doc.update(selection=None, picked=[], unpicked=[], channels={}, plane=None)
        for row, _, _ in self.rows(layers):
            if "children" not in row and "art" not in row:
                row["art"] = Still(photo(size) if row["name"] == "Background" else Image.new("RGBA", size))
        return doc

    def _step(self, doc, label):
        super()._step(doc, label)
        doc["picked"].append(doc["selection"])
        del doc["picked"][:len(doc["picked"]) - len(doc["states"])]

    def undo(self, doc=None):
        doc = doc or self.artist
        super().undo(doc)
        doc["unpicked"].append(doc["picked"].pop())
        doc["selection"] = doc["picked"][-1]

    def redo(self, doc=None):
        doc = doc or self.artist
        super().redo(doc)
        doc["selection"] = doc["unpicked"].pop()
        doc["picked"].append(doc["selection"])

    def _inspect(self, doc):
        box = doc["selection"].getbbox() if doc["selection"] is not None else None
        return {**super()._inspect(doc), "hasSelection": box is not None,
                "selectionBounds": [box[0], box[1], box[2] - box[0], box[3] - box[1]] if box else None}

    def flat(self, doc=None):
        """What PhotoCraft shows of ``doc``."""
        doc = doc or self.artist
        out = Image.new("RGBA", (doc["width"], doc["height"]))

        def paint(tree):
            for row in reversed(tree):
                if not row["visible"]:
                    continue
                if "children" in row:
                    paint(row["children"])
                    continue
                picture = row["art"].image
                if row.get("mask") is not None:
                    picture = picture.copy()
                    picture.putalpha(ImageChops.multiply(picture.getchannel("A"), row["mask"].image))
                out.alpha_composite(picture)

        paint(doc["layers"])
        return out

    def look(self):
        """Everything of the artist's picture a repair may not change: its size, its pixels, its layers (also the ones
        nothing shows of) and its History."""
        doc = self.artist
        layers = [(row["name"], row["visible"], depth, *(row[key].image.tobytes() if row.get(key) is not None else None
                                                          for key in ("art", "mask")))
                  for row, depth, _ in self.rows(doc["layers"])]
        return (doc["width"], doc["height"]), self.flat().tobytes(), layers, list(doc["history"])

    def call(self, method, **p):
        if method == "app.open":
            self.log.append((method, p))
            path = self.exchange / p["path"]
            with Image.open(path) as im:
                picture = im.convert("RGBA")
            row = {**pixel(next(self.ids), "Layer 0"), "art": Still(picture)}
            doc = self._new_doc(path.name, picture.size, [row])
            doc["active"] = row["id"]
            self._step(doc, "Open")
            return {"name": path.name}
        if method == "app.save":
            self.log.append((method, p))
            doc = self.docs[self.active]
            (self.flat(doc) if doc["plane"] is None else doc["plane"]).save(self.exchange / p["path"])
            return {}
        view = super().call(method, **p)
        return {**view, "dialogs": [{"id": 1}]} if self.dialog else view

    def run(self, command, **p):
        if self.dialog and command not in ("document.inspect", "layer.list"):
            raise ControlError(f"engine.execute: {command}: a modal dialog is open")
        doc = self.docs[self.active]
        if command == "image.crop":
            self.log.append((command, p))
            size, at = (int(p["width"]), int(p["height"])), (-int(p["x"]), -int(p["y"]))
            for row, _, _ in self.rows(doc["layers"]):
                for key in ("art", "mask"):
                    if row.get(key) is not None:
                        row[key] = Still(moved(row[key].image, size, at))
            if doc["selection"] is not None:
                doc["selection"] = moved(doc["selection"], size, at)
            doc["width"], doc["height"] = size
            self._step(doc, "Crop")
            return {}
        if command == "image.duplicate":
            self.log.append((command, p))
            rows = ([{**pixel(next(self.ids), "Merged"), "art": Still(self.flat(doc))}] if p.get("mergedOnly")
                    else [self._clone(row, {"open": {}}) for row in doc["layers"]])
            made = self._new_doc(p["name"], (doc["width"], doc["height"]), rows)
            made["active"] = rows[0]["id"]
            self._step(made, "Open")
            return {}
        if command == "select.saveSelection":
            self.docs[p["document"]]["channels"][p["name"]] = doc["selection"]
            return {}
        if command == "channel.duplicate":
            kept = doc["channels"][p["channel"]]
            made = self._new_doc(p["name"], kept.size, [pixel(next(self.ids), "Mask")])
            made["plane"], made["active"] = kept, made["layers"][0]["id"]
            self._step(made, "Open")
            return {}
        if command == "select.loadSelection":  # a helper's own document: its History does not matter
            doc["selection"] = self.row(p["layer"], self.docs[p["document"]])["art"].image.getchannel("A")
            return {}
        if command == "layer.layerMask.revealSelection":
            self.row(p["layer"], doc)["mask"], doc["selection"] = Still(doc["selection"]), None
            return {}
        reply = super().run(command, **p)
        if command == "history.deleteState":
            del doc["picked"][int(p["state"]):]
            doc["selection"] = doc["picked"][-1]
        return reply

    # what the artist does in PhotoCraft ---------------------------------------------------------
    def pick(self, box):
        """A new selection, drawn with the Rectangular Marquee."""
        self.artist["selection"] = plane(box, (self.artist["width"], self.artist["height"]))
        self._step(self.artist, "Rectangular Marquee")

    def deselect(self):
        self.artist["selection"] = None
        self._step(self.artist, "Deselect")

    def click(self, layer_id):
        """A click on a layer: the revision moves, without a History step."""
        self.artist["active"] = layer_id
        self.artist["revision"] += 1

    def stroke(self):
        """A brush stroke on the Background."""
        row = self.row(3)
        art = row["art"].image.copy()
        art.paste((250, 250, 0, 255), (2, 2, 7, 5))
        row["art"] = Still(art)
        self._step(self.artist, "Brush Tool")

    def picked(self):
        """The bounds of the selection in the artist's picture, or None."""
        chosen = self.artist["selection"]
        return chosen.getbbox() if chosen is not None else None


class Painter(results.App):
    """Edits and removals that read the picture and its selection as App.generative_fill does, and paint the bounds one
    colour. ``seen``: (bounds, selection, picture) of each."""

    def __init__(self, bridge):
        super().__init__(bridge)
        self.seen = []

    def pictures(self, count, size):
        first = 20 * len(self.seen)
        return [encoded(Image.new("RGBA", size, (200, first, 60 * index, 255))) for index in range(count)]

    def generative_fill(self, image, prompt, negative, variations, strength, seed, model, remove=False, **_):
        rect = self.bridge.selection_rect(image)
        if rect is None:
            raise NothingSelected("nothing is selected")
        visible, chosen = self.bridge._snapshot(image)
        self.bridge.export_selection_mask(image, rect)
        self.seen.append(((rect.x, rect.y, rect.right, rect.bottom), chosen.tobytes(), visible.tobytes()))
        return self.bridge.insert_results(image, self.pictures(variations, (rect.width, rect.height)), rect,
                                          "Object Removal" if remove else "Generative Fill", 0.0, None)

    def text_to_image(self, image, prompt, negative, width, height, variations, seed, model, target, **_):
        if image is None:
            self.bridge.new_image_from_pngs(self.pictures(variations, (width, height)), f"Generate: {prompt}", None,
                                            size=(width, height))
        else:
            super().text_to_image(image, prompt, negative, width, height, variations, seed, model, target)


class Shared(frames._Engine):
    """A shared computer's Edit engine (test_canvas_work), which draws each result in a colour of its own."""

    def __init__(self):
        super().__init__()
        self._active_backend = None

    def generative_fill(self, image, prompt, negative, variations, strength, seed, how, remove=False):
        (layer,) = super().generative_fill(image, prompt, negative, variations, strength, seed, how, remove)
        layer.rgba = Image.new("RGBA", (layer.origin.width, layer.origin.height),
                               (40 * len(self.seen), 90, 200, 255)).tobytes()
        return [layer]


class Rig(survive.Rig):
    def editor(self, layers=None, **options):
        pc = Paper(self.profile / "exchange", results.artist_layers() if layers is None else layers, **options)
        return pc, PhotoCraftBridge(pc, self.profile / "exchange", self.profile)

    def service(self, layers=None, **options):
        svc, pc = super().service(layers, **options)
        svc.app = svc._job_app = Painter(svc.bridge)
        svc.bridge.before_open = svc._before_new_picture  # as Service sets it
        return svc, pc

    def shared(self, svc, pc, margins=(16, 0, 24, 8)):
        """The parameters of an Expand on a shared computer, as the Expand card sends them (canvas_submit)."""
        if not isinstance(svc.app, Shared):
            svc.app = svc._job_app = Shared()
        request = canvas_work.CanvasRequest(margins=margins, document=key_for(0, pc._inspect(pc.artist)))
        return {"_canvas_request": request, "prompt": "more beach", "model": AUTO_EDIT, "seed": 37, "variations": 2}

    def own(self, svc, during=None):
        """This computer's own engine behind the real App.generative_expand. ``during``: {step: what happens while the
        engine draws it}."""
        app = App.__new__(App)
        app.settings = Settings(remote_fibo=False, seam_correction=False, expand_detail=False)
        app.job_state, app.runner_cls, app.interactive = svc.state, WebRunner, True
        app.log, app.server, app._after_generation = Mock(), Mock(), Mock()
        app.paths, app.io, app._active_backend = SimpleNamespace(temp=None), svc.bridge, None
        app.resolve_model = Mock(return_value=(None, ModelSpec(arch="sdxl", template="sdxl_fooocus", checkpoint="m")))
        app.steps_drawn = 0

        def outpaint(request, _progress, _preview, _cancel):
            app.steps_drawn += 1
            action = (during or {}).get(app.steps_drawn)
            if action is not None:
                action()
            size, first = (request.width, request.height), 60 * app.steps_drawn
            return GenerationResult([encoded(Image.new("RGBA", size, (first, 50 + 60 * i, 30, 255)))
                                     for i in range(request.sampling.batch)], 7)

        app.backend = Mock(return_value=SimpleNamespace(outpaint=outpaint))
        svc.app = svc._job_app = app
        return app

    def assert_same(self, pc, before, *, history=True):
        """The artist's picture is ``before`` (``Paper.look``) again."""
        size, pixels, layers, steps = pc.look()
        self.assertEqual(size, before[0])
        self.assertTrue(pixels == before[1], "other pixels than before")
        self.assertEqual([row[:3] for row in layers], [row[:3] for row in before[2]])
        self.assertTrue(layers == before[2], "a layer holds other pixels, or has them in another place")
        if history:
            self.assertEqual(steps, before[3])


class BringBackAfterExpandTests(Rig):
    """Repair 12: Discard after an Expand took the larger canvas and the results for good."""

    def expanded(self, engine="shared"):
        svc, pc = self.service()
        before = pc.look()
        if engine == "shared":
            self.job(svc, "fill", self.shared(svc, pc))
        else:
            self.own(svc)
            self.job(svc, "expand", EXPAND)
            self.assertEqual(svc.app.steps_drawn, 2)
        self.assertEqual((svc._choice_kind, len(svc.layers)), ("expand", 2))
        return svc, pc, before, pc.look()

    def test_its_layers_are_called_an_expand_on_every_computer(self):
        """0.57: another computer makes the new border as an Edit, and the layers said "Generative Fill"."""
        for engine in ("shared", "own"):
            with self.subTest(engine):
                _svc, pc, *_ = self.expanded(engine)
                folder = pc.artist["layers"][0]
                names = [folder["name"], *(row["name"] for row in folder["children"])]
                self.assertEqual([name.split(":")[0].split(" · ")[0].removesuffix(" (1)").removesuffix(" (2)") for name in names],
                                 ["Generative Expand"] * 3, names)

    def test_discard_then_bring_back_enlarges_the_picture_again_with_the_same_pixels(self):
        for engine in ("shared", "own"):
            with self.subTest(engine=engine):
                svc, pc, before, after = self.expanded(engine)
                self.assertNotEqual(after[0], before[0])
                self.assertEqual(svc.keep("none"), "")
                self.assert_same(pc, before)
                self.assertEqual(svc.aside_words(), ASIDE_WORDS("discarded", 2))
                svc.bring_back()
                self.assert_same(pc, after)  # as Expand left it, and again one History step
                self.assertEqual(svc._choice_kind, "expand")
                self.assertTrue(svc._unchanged_since_job())
                self.assertEqual(svc.aside_words(), "")  # they are the card's results again
                self.assertEqual(svc.keep("none"), "")
                self.assert_same(pc, before)
                self.assertNotEqual(svc.aside_words(), "")

    def test_the_layers_of_the_earlier_steps_come_back_under_the_results(self):
        svc, pc, _before, after = self.expanded("own")
        names = pc.root_names()
        self.assertEqual(names, ["Generative Expand", "Generative Expand", "Logos", "Background"])
        svc.keep("none")
        svc.bring_back()
        self.assertEqual(pc.root_names(), names)
        svc.show_variation(1)
        self.assertNotEqual(pc.look()[1], after[1])  # the other result shows
        svc.keep("selected")
        self.assertEqual(pc.root_names(), ["Generative Expand · m", *names[1:]])  # m: the model these jobs run with
        self.assertEqual(pc.look()[0], after[0])

    def test_again_and_again_also_with_more_results(self):
        svc, pc, before, after = self.expanded()
        for _ in range(2):
            svc.keep("none")
            self.assert_same(pc, before)
            svc.bring_back()
            self.assert_same(pc, after)
        self.job(svc, "fill", self.shared(svc, pc))
        more = pc.look()
        svc.keep("none")  # all four and the canvas, as one
        self.assert_same(pc, before)
        svc.bring_back()
        self.assertEqual((len(svc.layers), pc.look()[:2]), (4, more[:2]))

    def test_another_picture_in_front_is_left_alone(self):
        for engine in ("shared", "own"):
            with self.subTest(engine=engine):
                svc, pc, before, after = self.expanded(engine)
                other = self.picture(pc, "other.png")
                pc.active = 1
                svc.keep("none")
                self.assert_same(pc, before)
                pc.active = 1
                svc.bring_back()
                self.assert_same(pc, after)
                self.assertEqual((other["history"], len(other["layers"])), (["Open"], 1))

    def test_the_help_card_says_bring_back_for_an_expand(self):
        # Ctrl+Z after this Discard takes back what the artist did before the Expand, not the Discard.
        try:
            from roodini_photocraft import canvas_help
        except ImportError:
            self.skipTest("Tk not installed")
        self.assertIn("After Expand, press Bring back", dict(canvas_help.SHORTCUTS)[canvas_help.UNDO_KEYS])

    def test_left_and_top_margins_put_the_old_picture_back_where_it_was(self):
        svc, pc = self.service()
        before = pc.look()
        self.own(svc)
        self.job(svc, "expand", {**EXPAND, "left": 20, "top": 14, "right": 0})
        after = pc.look()
        self.assertEqual(after[0], (84, 62))
        svc.keep("none")
        self.assert_same(pc, before)
        svc.bring_back()
        self.assert_same(pc, after)  # with the first step's layer where the second step had moved it
        old = photo().crop((34, 32, 64, 48))  # off the results' soft edges
        self.assertEqual(pc.flat().crop((54, 46, 84, 62)).tobytes(), old.tobytes())

    def test_more_works_again_after_bring_back(self):
        svc, pc, _before, _after = self.expanded()
        svc.keep("none")
        svc.bring_back()
        self.assertEqual(svc.expand_more(), "")
        self.look(svc, pc)
        self.assertEqual(svc.state.more_blocked, "")
        self.job(svc, "fill", self.shared(svc, pc))
        self.assertEqual(len(svc.layers), 4)
        self.assertEqual(pc.look()[0], (104, 56))  # the canvas is enlarged once only
        self.assertEqual(len(pc.commands("image.crop")), 2)  # by the Expand and by Bring back

    def test_the_other_results_of_a_keep_come_back(self):
        svc, pc, _before, after = self.expanded("own")
        first = [pc.row(svc.layers[0].id)[key].image.tobytes() for key in ("art", "mask")]
        svc.show_variation(1)
        svc.keep("selected")
        kept = pc.artist["layers"][0]["id"]
        self.assertEqual(svc.aside_words(), ASIDE_WORDS("kept", 1))
        svc.bring_back()
        self.assertEqual((len(svc.layers), svc._choice_kind), (1, "expand"))
        self.assertEqual(pc.look()[0], after[0])
        back, under = pc.artist["layers"][:2]
        self.assertEqual((back["id"], under["id"]), (svc.layers[0].id, kept))  # above the kept one
        self.assertEqual([back[key].image.tobytes() for key in ("art", "mask")], first)

    def test_a_click_on_a_layer_or_a_new_selection_does_not_leave_the_larger_canvas(self):
        for engine in ("shared", "own"):
            for name, act in (("a click on a layer", lambda pc: pc.click(3)), ("Deselect", lambda pc: pc.deselect()),
                              ("both", lambda pc: (pc.click(3), pc.deselect()))):
                with self.subTest(name, engine=engine):
                    svc, pc, before, after = self.expanded(engine)
                    act(pc)
                    self.assertEqual(svc.keep("none"), "")
                    self.assert_same(pc, before)
                    svc.bring_back()
                    self.assert_same(pc, after)
                    svc.keep("none")
                    self.assert_same(pc, before)

    def test_the_same_in_a_full_history_that_repeats(self):
        svc, pc = self.service()
        for _ in range(4):
            pc.stroke()
        pc.cap = 6  # Open, four strokes and the Expand
        before = pc.look()
        self.job(svc, "fill", self.shared(svc, pc))
        pc.deselect()  # Open goes, and with the next one the first stroke
        pc.click(3)
        pc.deselect()
        self.assertEqual(svc.keep("none"), "")
        self.assert_same(pc, before, history=False)
        self.assertEqual(pc.look()[3], ["Brush Tool"] * 3)

    def test_a_discard_that_left_the_larger_canvas_brings_back_only_the_results(self):
        svc, pc, _before, _after = self.expanded()
        pc.stroke()
        shown = pc.flat().tobytes()
        self.assertEqual(svc.keep("none"), CANVAS_STAYS)
        size = pc.look()[0]
        crops = len(pc.commands("image.crop"))
        svc.bring_back()
        self.assertEqual((pc.look()[0], len(pc.commands("image.crop"))), (size, crops))
        self.assertEqual(pc.flat().tobytes(), shown)
        pc.stroke()
        self.assertEqual(svc.keep("none"), "")  # this time nothing of Roodini's enlarged the canvas

    def test_a_frame_that_was_only_moved(self):
        # 20 pixels cut off on the left and as many added on the right: the canvas has its old size.
        svc, pc = self.service(size=(96, 72))
        before = pc.look()
        self.own(svc)
        self.job(svc, "expand", {**EXPAND, "left": -20, "right": 20})
        after = pc.look()
        self.assertEqual(after[0], before[0])
        self.assertNotEqual(after[1], before[1])
        svc.keep("none")
        self.assert_same(pc, before)
        svc.bring_back()
        self.assert_same(pc, after)
        svc.keep("selected")
        crops = len(pc.commands("image.crop"))
        svc.bring_back()  # the other result, into the canvas that is still moved
        self.assertEqual(len(pc.commands("image.crop")), crops)
        self.assertEqual(len(svc.layers), 1)
        svc.keep("none")
        while len(pc.artist["history"]) > 1:
            pc.undo()
        with self.assertRaisesRegex(RuntimeError, service_module.BRING_MOVED):
            svc.bring_back()

    def test_after_undoing_a_keep_the_canvas_is_enlarged_again(self):
        svc, pc, before, after = self.expanded("own")
        svc.keep("selected")
        while pc.artist["width"] != SIZE[0]:
            pc.undo()
        self.assert_same(pc, before)
        svc.bring_back()
        self.assertEqual(len(svc.layers), 1)
        self.assertEqual(pc.look()[0], after[0])
        self.assertEqual(pc.root_names()[-3:], ["Generative Expand", "Logos", "Background"])

    def test_another_size_or_a_closed_picture_is_said_as_for_an_edit(self):
        svc, pc, _before, after = self.expanded()
        svc.keep("none")
        pc.artist["width"] += 8
        with self.assertRaisesRegex(RuntimeError, BRING_RESIZED):
            svc.bring_back()
        self.assertNotEqual(svc.aside_words(), "")
        pc.artist["width"] -= 8
        svc.bring_back()
        self.assertEqual(pc.look()[0], after[0])
        svc.keep("none")
        self.picture(pc, "other.png")
        pc.close(pc.artist)
        with self.assertRaisesRegex(RuntimeError, BRING_CLOSED):
            svc.bring_back()
        self.assertEqual(svc.aside_words(), "")

    def test_the_frame_for_more_results_goes_first_when_memory_is_short(self):
        svc, _pc, _before, _after = self.expanded()
        held = svc._held_bytes(svc.layers)
        with patch.object(service_module, "SET_ASIDE_LIMIT", held):
            svc.keep("none")
        self.assertNotEqual(svc.aside_words(), "")
        svc.bring_back()
        self.assertEqual(svc.expand_more(), EXPAND_ONE)
        with patch.object(service_module, "SET_ASIDE_LIMIT", held - 1):
            svc.keep("none")
        self.assertEqual(svc.aside_words(), "")  # not offered at all

    def test_a_refused_copy_never_leaves_the_larger_canvas_behind(self):
        svc, pc, before, after = self.expanded("own")
        svc.keep("none")
        pc.fail_copy = True
        with self.assertRaises(ControlError):
            svc.bring_back()
        self.assert_same(pc, before)
        self.assertNotEqual(svc.aside_words(), "")
        pc.fail_copy = False
        svc.bring_back()
        self.assert_same(pc, after)

    def test_a_dialog_that_stops_it_halfway_is_put_right_by_the_next_try(self):
        svc, pc, before, after = self.expanded("own")
        svc.keep("none")
        build = svc.bridge._build

        def stopped(*args):
            pc.dialog = True  # opened after the canvas was enlarged
            return build(*args)

        with patch.object(svc.bridge, "_build", side_effect=stopped), self.assertRaises(RuntimeError):
            svc.bring_back()
        self.assertEqual(pc.look()[0], after[0])  # it could not be taken back while the dialog was open
        pc.dialog = False
        svc.bring_back()
        self.assert_same(pc, after)
        svc.keep("none")
        self.assert_same(pc, before)

    def test_discard_on_the_waiting_card_can_be_brought_back(self):
        svc, pc = self.service()
        before = pc.look()
        params = self.shared(svc, pc)
        svc.app.after_fill.side_effect = lambda: pc.stroke() if len(svc.app.seen) == 1 else None
        thread = keepwork.held(svc, "fill", params)
        self.assertEqual(svc.state.held, "changed", svc.state.message)
        keepwork.answer(svc, thread, "discard")
        self.assertEqual(pc.look()[0], before[0])
        self.assertEqual(svc.aside_words(), ASIDE_WORDS("held", 2))
        svc.bring_back()
        self.assertEqual(pc.look()[0], (104, 56))
        self.assertEqual(len(svc.layers), 2)
        self.assertEqual(svc.expand_more(), "")
        svc.keep("none")
        self.assertEqual(pc.look()[0], before[0])


class BringBackAfterGenerateTests(Rig):
    """Repair 12: a new picture of Generate's that Discard closed was gone for good."""

    def generated(self, new=True, variations=2):
        svc, pc = self.service()
        params = {"prompt": "A red kite", "model": "flux3", "width": 40, "height": 30, "variations": variations,
                  "seed": -1, "_canvas_request": canvas_work.CanvasRequest(new_image=new)}
        if not new:
            params["_canvas_request"].document = key_for(0, pc._inspect(pc.artist))
        self.job(svc, "generate", params)
        self.assertEqual((svc._choice_kind, len(svc.layers)), ("generate", variations))
        return svc, pc

    def test_a_closed_new_picture_opens_again_with_its_pictures(self):
        for variations in (1, 2):
            with self.subTest(variations=variations):
                svc, pc = self.generated(variations=variations)
                name, pictures = pc.docs[1]["name"], [layer.rgba for layer in svc.layers]
                if variations > 1:
                    svc.show_variation(1)
                shown = pc.flat(pc.docs[1]).tobytes()
                self.assertEqual(svc.keep("none"), MADE_CLOSED)
                self.assertEqual(len(pc.docs), 1)
                self.assertEqual(svc.aside_words(), "You can bring them back until you run again." if variations > 1
                                 else "You can bring it back until you run again.")
                svc.bring_back()
                self.assertEqual([doc["name"] for doc in pc.docs], ["photo.pcraft", name])
                self.assertEqual([layer.rgba for layer in svc.layers], pictures)
                self.assertEqual(pc.flat(pc.docs[1]).tobytes(), shown)  # the picture the card showed is in front
                self.assertEqual((svc._choice_kind, svc.state.shown), ("generate", variations - 1))
                self.assertEqual(len(svc.state.variations), variations)
                self.assertFalse(svc.state.ready or svc.state.committing)  # no job ran for it
                self.assertEqual(svc.keep("none"), MADE_CLOSED)  # and it can be discarded again
                self.assertEqual(len(pc.docs), 1)

    def test_a_new_picture_that_stayed_open_is_not_offered(self):
        svc, pc = self.generated()
        pc.docs[1]["revision"] += 1  # the artist worked in it
        self.assertEqual(svc.keep("none"), service_module.MADE_STAYS)
        self.assertEqual((len(pc.docs), svc.aside_words()), (2, ""))

    def test_a_new_layer_comes_back_into_its_picture(self):
        svc, pc = self.generated(new=False)
        before = pc.look()
        self.assertEqual(svc.keep("none"), "")
        self.assertEqual(pc.root_names(), ["Logos", "Background"])
        self.assertEqual(svc.aside_words(), ASIDE_WORDS("discarded", 2))
        svc.bring_back()
        self.assert_same(pc, before, history=False)
        self.assertEqual(svc._choice_kind, "generate")

    def test_the_other_pictures_of_a_keep_come_back(self):
        svc, pc = self.generated()
        other = svc.layers[1].rgba
        svc.keep("selected")
        self.assertEqual(svc.aside_words(), ASIDE_WORDS("kept", 1))
        svc.bring_back()
        self.assertEqual([layer.rgba for layer in svc.layers], [other])
        self.assertEqual(len(pc.docs[1]["layers"]), 2)

    def test_change_this_one_offers_the_others(self):
        """"The other three foxes are gone from the list!" It had not said so, and nothing brought them back (0.57)."""
        svc, _pc = self.generated()
        svc.bridge.select_all = Mock()
        svc.change_this_one()
        self.assertEqual(svc.aside_words(), "The other result was taken out. You can bring it back until you run again.")


class MoreStaysOnTests(Rig):
    """Repair 13: + More went dark for good after a Deselect, a new selection or a click on another layer."""

    def edited(self, params=EDIT):
        svc, pc = self.service()
        pc.pick(FIRST)
        self.job(svc, "fill", params)
        self.look(svc, pc)
        self.assertEqual(svc.state.more_blocked, "")
        return svc, pc

    def blocked(self, svc, pc):
        self.look(svc, pc)
        return svc.state.more_blocked

    def test_selecting_and_clicking_leave_it_on(self):
        steps = {"a Deselect": lambda pc: pc.deselect(), "a new selection": lambda pc: pc.pick(SECOND),
                 "a click on another layer": lambda pc: pc.click(3),
                 "a click on the same layer": lambda pc: pc.click(pc.artist["active"]),
                 "a Deselect taken back": lambda pc: (pc.deselect(), pc.undo()),
                 "several": lambda pc: (pc.deselect(), pc.click(1), pc.pick(SECOND), pc.click(3))}
        for what, step in steps.items():
            with self.subTest(what=what):
                svc, pc = self.edited()
                step(pc)
                self.assertEqual(self.blocked(svc, pc), "")
                self.job(svc, "fill", EDIT)  # and the run it offers goes through
                self.assertEqual(len(svc.layers), 4)
                self.assertEqual(self.blocked(svc, pc), "")

    def test_a_change_of_the_picture_switches_it_off_and_taking_it_back_on_again(self):
        svc, pc = self.edited()
        pc.stroke()
        self.assertEqual(self.blocked(svc, pc), PICTURE_CHANGED)
        svc._job("fill", dict(EDIT))
        self.assertEqual((svc.state.state, svc.state.message), ("error", PICTURE_CHANGED))
        self.assertEqual(len(svc.layers), 2)
        pc.undo()
        self.assertEqual(self.blocked(svc, pc), "")
        pc.deselect()
        pc.stroke()
        self.assertEqual(self.blocked(svc, pc), PICTURE_CHANGED)

    def test_a_thumbnail_after_a_deselect_keeps_it_on(self):
        svc, pc = self.edited()
        pc.deselect()
        svc.show_variation(1)
        self.assertEqual(self.blocked(svc, pc), "")
        pc.stroke()
        svc.show_variation(0)  # Roodini's own step after the stroke does not make the change unseen
        self.assertEqual(self.blocked(svc, pc), PICTURE_CHANGED)

    def test_undo_after_a_thumbnail_takes_back_only_what_shows(self):
        svc, pc = self.edited()
        pc.deselect()
        svc.show_variation(1)
        for _ in range(3):  # Roodini's two eye switches, then the Deselect
            pc.undo()
            self.assertEqual(self.blocked(svc, pc), "")
        self.assertEqual((svc.state.shown, pc.picked()), (0, FIRST))
        pc.pick(SECOND)
        self.assertEqual(self.blocked(svc, pc), "")
        pc.stroke()
        self.assertEqual(self.blocked(svc, pc), PICTURE_CHANGED)
        pc.undo()
        self.job(svc, "fill", EDIT)
        self.assertEqual((len(svc.layers), svc.app.seen[-1][0]), (4, FIRST))

    def test_more_works_on_the_selection_the_results_were_made_with(self):
        for params in (EDIT, REMOVAL):
            for step in (lambda pc: pc.deselect(), lambda pc: pc.pick(SECOND)):
                with self.subTest(remove=bool(params.get("remove"))):
                    svc, pc = self.edited(params)
                    step(pc)
                    now, count = pc.picked(), len(svc.layers)
                    self.job(svc, "fill", params)
                    first, more = svc.app.seen
                    self.assertEqual(more[0], FIRST)
                    self.assertEqual(more[1:], first[1:])  # the same selection, on the picture without the results
                    self.assertEqual(len(svc.layers), 2 * count)
                    for layer in svc.layers:
                        self.assertEqual(pc.row(layer.id)["mask"].image.getbbox(), FIRST)
                    self.assertEqual(pc.picked(), now)  # what the artist selected since stays selected

    def test_keep_and_discard_leave_the_selection_made_in_between(self):
        for which in ("none", "selected"):
            with self.subTest(which=which):
                svc, pc = self.edited()
                pc.pick(SECOND)
                self.job(svc, "fill", EDIT)
                svc.keep(which)
                self.assertEqual(pc.picked(), SECOND)
                self.assertEqual(pc.artist["history"].count("Rectangular Marquee"), 2)
                left = ["Logos", "Background"]
                self.assertEqual(pc.root_names(), left if which == "none" else ["Generative Fill", *left])

    def test_without_a_step_in_between_discard_is_still_one_clean_step_back(self):
        svc, pc = self.service()
        pc.pick(FIRST)
        before = pc.look()
        self.job(svc, "fill", EDIT)
        pc.click(3)
        self.job(svc, "fill", EDIT)
        svc.keep("none")
        self.assert_same(pc, before, history=False)

    def test_more_again_after_an_undo_took_only_its_step(self):
        svc, pc = self.edited()
        self.job(svc, "fill", EDIT)
        pc.undo()
        self.assertEqual(self.blocked(svc, pc), "")
        self.assertEqual(len(svc.layers), 2)
        self.job(svc, "fill", EDIT)
        self.assertEqual(len(svc.layers), 4)

    def test_a_keep_that_failed_leaves_it_on(self):
        # Results clipped to their layer take two steps, made one. After a Keep PhotoCraft refused they are back in the
        # picture, as the two steps again.
        svc, pc = self.service()
        pc.pick(FIRST)
        place, refused = svc.bridge._copy_in_place, []

        def clipped(image, *args):
            if refused:
                raise refused.pop()
            copied = place(image, *args)
            pc._step(pc.artist, "Create Clipping Mask")
            image.steps += 1
            return copied

        svc.bridge._copy_in_place = clipped
        self.job(svc, "fill", EDIT)
        self.assertEqual((self.blocked(svc, pc), len(pc.artist["history"])), ("", 3))
        refused.append(ControlError("engine.execute: layer.copyToDocument: the document is busy"))
        with self.assertRaises(ControlError):
            svc.keep("selected")
        self.assertEqual((len(svc.layers), len(pc.artist["history"])), (2, 4))
        self.assertEqual(self.blocked(svc, pc), "")
        self.job(svc, "fill", EDIT)
        self.assertEqual(len(svc.layers), 4)

    def test_one_that_was_cancelled_or_failed_leaves_it_on(self):
        for how in ("cancelled", "error"):
            with self.subTest(how=how):
                svc, pc = self.edited()
                pc.deselect()
                fill = svc.app.generative_fill

                def stopped(*_args, svc=svc, how=how, **_options):
                    if how == "cancelled":
                        svc.cancel()
                        raise service_module.GenerationCancelled("synthetic")
                    raise ValueError("Synthetic failure")

                svc.app.generative_fill = stopped
                svc._job("fill", dict(EDIT))
                self.assertEqual((svc.state.state, len(svc.layers)), (how, 2))
                svc.app.generative_fill, svc.state.cancel_requested = fill, False
                self.assertEqual(self.blocked(svc, pc), "")
                self.job(svc, "fill", EDIT)
                self.assertEqual((len(svc.layers), svc.app.seen[-1][0]), (4, FIRST))

    def test_bring_back_and_redo_keep_the_selection(self):
        svc, pc = self.edited()
        svc.keep("none")
        pc.deselect()
        svc.bring_back()
        self.assertEqual(svc.made_on(), ([FIRST[0], FIRST[1], FIRST[2] - FIRST[0], FIRST[3] - FIRST[1]],))
        self.job(svc, "fill", EDIT)
        self.assertEqual(svc.app.seen[-1][0], FIRST)
        svc, pc = self.edited()
        pc.undo()
        self.look(svc, pc)
        self.assertEqual((svc.layers, svc.made_on()), ([], None))
        pc.redo()
        self.look(svc, pc)
        self.assertEqual(len(svc.layers), 2)
        self.assertIsNotNone(svc.made_on())
        self.assertEqual(self.blocked(svc, pc), "")

    def test_an_undo_in_a_full_history_that_repeats(self):
        # PhotoCraft drops the oldest states of a full History, so the same steps can stand in more than one place.
        svc, _pc = self.edited()
        batch = ["Rectangular Marquee", "Duplicate Layer", "Layer Visibility", "Layer Visibility"]
        full = batch * 4  # Keep all, three times; now two eye switches after new results
        svc._history_left = full
        for now, same in ((full, True), (full[:-1], True), (full[:-2], True), ([*full[:-2], "Deselect"], True),
                          ([*full[1:], "Deselect"], True), (full[1:], True), ([], False),
                          ([*full[1:], "Brush Tool"], False), ([*full[:-2], "Brush Tool"], False)):
            with self.subTest(now=now[-4:], length=len(now)):
                self.assertIs(svc._same_picture(now), same)
        svc._history_left = ["Open", *batch]
        self.assertFalse(svc._same_picture(["Open", "Rectangular Marquee"]))  # the results' own step was undone

    def test_select_and_mask_counts_only_where_it_put_out_a_selection(self):
        # PhotoCraft gives its step one name, also when it makes a layer mask or a new layer.
        svc, pc = self.edited()
        steps = ["Open", "Rectangular Marquee", "Duplicate Layer"]
        svc._history_left = steps
        for now, selected, same in (([*steps, "Select and Mask"], True, True), ([*steps, "Select and Mask"], False, False),
                                    ([*steps, "Select and Mask", "Deselect"], True, False)):
            with self.subTest(now=now[3:], selected=selected):
                pc.artist["selection"] = Image.new("L", (pc.artist["width"], pc.artist["height"]), 255) if selected else None
                self.assertIs(svc._same_picture(now), same)
        svc._history_left = [*steps, "Select and Mask"]
        self.assertFalse(svc._same_picture(steps))  # taken back: what it had made is gone too

    def test_the_next_run_takes_the_new_selection(self):
        svc, pc = self.edited()
        svc.keep("selected")
        pc.pick(SECOND)
        self.job(svc, "fill", EDIT)
        self.assertEqual(svc.app.seen[-1][0], SECOND)

    def test_an_expand_too(self):
        svc, pc = self.service()
        self.job(svc, "fill", self.shared(svc, pc))
        pc.pick(FIRST)
        pc.click(3)
        self.assertEqual(self.blocked(svc, pc), "")
        self.job(svc, "fill", self.shared(svc, pc))
        self.assertEqual(len(svc.layers), 4)
        self.assertEqual(pc.picked(), FIRST)


class MoreButtonTests(unittest.TestCase):
    """Repair 13: the ways to press + More that asked for a selection."""

    BOUNDS = [8, 6, 16, 14]

    def setUp(self):
        import test_canvas_submit as seeds

        fixture = seeds.CanvasSeedTests()
        fixture.setUp()
        self.ws, self.service = fixture.ws, fixture.service
        self.snapshot = self.ws.bar.watcher.snapshot.return_value
        self.snapshot["document"] = {"name": "Lake.pcraft", "width": 64, "height": 48}
        self.snapshot["selection"] = None
        self.service.layers = [object()]
        self.service.made_on.return_value = (self.BOUNDS,)

    def test_edit_without_a_selection_now(self):
        canvas_submit.submit(self.ws)
        self.service.start.assert_called_once()
        self.assertNotIn("wholePicture", self.service.start.call_args.args[1])
        self.service.start.reset_mock()
        self.service.layers = []  # no results wait: a run of its own still needs one
        canvas_submit.submit(self.ws)
        self.service.start.assert_not_called()

    def test_an_edit_of_the_whole_picture_stays_one_with_a_selection_now(self):
        self.snapshot["selection"] = [1, 1, 4, 4]
        self.service.made_on.return_value = (None,)
        with patch("roodini_photocraft.canvas_cloud.whole_edit",
                   side_effect=lambda bar, pc, prompt: not pc["selection"]):
            canvas_submit.submit(self.ws)
        self.assertIs(self.service.start.call_args.args[1]["wholePicture"], True)

    def test_the_references_of_a_cloud_model(self):
        # Ideogram Edit takes them only inside a selection: after a Deselect + More refused the references.
        from roodini_photocraft import canvas_cloud, cloud_fal, cloud_magnific

        models = [*cloud_magnific.catalog(), *cloud_fal.catalog()]
        inside = next(m for m in models if m.references.get("edit") and "instruct" not in m.tasks)
        both = next(m for m in models if 0 < m.references.get("edit", 0) < m.references.get("instruct", 0))
        bar = Mock()
        bar.tab.get.return_value, bar.canvas_bars.mode, bar.canvas_bars.edit_whole_for = "fill", "fill", None
        bar.service = SimpleNamespace(cloud=Mock(revision=1), layers=[object()], made_on=lambda: (self.BOUNDS,))
        for model in (inside, both):
            bar._model.return_value = f"cloud:{model.provider}:{model.model}"
            bar.service.cloud.describe.return_value = {"tasks": list(model.tasks), "references": dict(model.references)}
            for selected in (self.BOUNDS, None, [1, 1, 4, 4]):
                with self.subTest(model=model.name, selected=selected):
                    bar.watcher.snapshot.return_value = {"document": {"name": "Lake", "width": 64, "height": 48},
                                                         "selection": selected}
                    bar.service.layers, limit = [object()], model.references["edit"]
                    self.assertEqual(canvas_cloud.reference_limit(bar), limit)
                    bar.service.layers = []  # no results wait: what is selected now decides
                    self.assertEqual(canvas_cloud.reference_limit(bar),
                                     limit if selected else model.references.get("instruct", 0))

    def test_a_repair_from_the_menu(self):
        self.ws.mode = "remove"
        self.ws.bar._model_ids = {"RORem": ROREM_ID}
        self.service.app_for.return_value.settings.remote_fibo = True
        canvas_submit.add_repair(self.ws, ROREM_ID)
        self.service.start.assert_called_once()
        self.assertEqual(self.service.start.call_args.args[1]["removal"], ROREM_ID)

    def test_a_removal_with_a_method_picked_by_hand(self):
        try:
            import test_canvas_bar as bars
        except unittest.SkipTest:
            self.skipTest("Tk not installed")
        fixture = bars.CanvasTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        bar, service = fixture.bar, fixture.service
        bar.select_tab("remove")
        bar._model_ids, bar.remove_scene, bar.go.disabled = {"RORem": ROREM_ID}, "", False
        bar.model_choice.set("RORem")
        fixture.pc["selection"] = None
        service.made_on.return_value = (self.BOUNDS,)
        bar.generate(canvas=True)
        service.start.assert_not_called()  # no results wait: it asks for a selection
        service.layers = [object()]
        bar.generate(canvas=True)
        kind, body = service.start.call_args.args
        self.assertEqual((kind, body["remove"], body["removal"]), ("fill", True, ROREM_ID))
        del bar, service, fixture

    def test_the_browser_page_does_not_ask_for_a_selection_either(self):
        page = (Path(service_module.__file__).parent / "static/index.html").read_text("utf-8")
        self.assertIn("if(!sel&&!pendingVariations){say(", page)

    def test_the_hint_names_the_selection_only_where_there_is_one(self):
        from roodini_photocraft import canvas_results

        card = SimpleNamespace(bar=SimpleNamespace(_model=lambda: "auto"))
        for found, words in (((self.BOUNDS,), "Makes more to compare, with the same settings and the same selection."),
                             ((None,), "Makes more to compare, with the same settings."),
                             (None, "Makes more to compare, with the same settings.")):
            card.service = service = SimpleNamespace(made_on=lambda found=found: found)
            self.assertEqual(canvas_results._Results._more_tip(SimpleNamespace(card=card, service=service)), words)


class LayersAboveTests(Rig):
    """Repair 14: with a visible layer above the chosen one, Compare and Hold had nothing to show."""

    def test_before_and_after_without_the_layers_above_and_said_so(self):
        text = {**pixel(5, "Headline"), "art": Still(moved(Image.new("RGBA", (64, 10), "white"), SIZE, (0, 0)))}
        svc, pc = self.service([text, pixel(3, "Background")])
        pc.pick(FIRST)
        bare = photo()  # the picture without the headline
        self.assertNotEqual(pc.flat().tobytes(), bare.tobytes())
        self.job(svc, "fill", {**EDIT, "scope": layer_scope.LAYER, "layer": 3, "layerName": "Background"})
        self.assertEqual(svc.review.above, "Background")
        self.assertEqual(svc.state.spot, FIRST)  # the card makes room for it, as on any other batch
        whole = (0, 0, *SIZE)
        self.assertEqual(svc.review.picture(None, whole, SIZE).tobytes(), bare.convert("RGB").tobytes())
        shown = svc.review.picture(svc.layers[0], whole, SIZE)
        self.assertEqual(shown.getpixel((FIRST[0] + 2, FIRST[1] + 2)), (200, 20, 0))
        svc.keep("none")
        svc.bring_back()
        self.assertEqual(svc.review.above, "Background")

    def test_nothing_is_said_where_no_layer_is_left_out(self):
        svc, pc = self.service([pixel(3, "Background")])
        pc.pick(FIRST)
        self.job(svc, "fill", {**EDIT, "scope": layer_scope.LAYER, "layer": 3, "layerName": "Background"})
        self.assertEqual(svc.review.above, "")
        svc, pc = self.service()
        pc.pick(FIRST)
        self.job(svc, "fill", EDIT)
        self.assertEqual(svc.review.above, "")

    def test_the_cards_say_it(self):
        from dataclasses import replace

        try:
            import test_canvas_results as cards
        except unittest.SkipTest:
            self.skipTest("Tk not installed")
        from roodini_photocraft import canvas_results

        fixture = cards.ReviewTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.service.review = replace(fixture.use_review(), above="Photo")
        card = fixture.make_card()
        refresh = canvas_results.compare(card)
        fixture.run_callback()
        self.assertEqual(fixture.caption(card),
                         "Original  /  Result 1 · shown at full size · without the layers above Photo")
        fixture.ws._hold_original = True
        refresh()
        self.assertEqual(fixture.caption(card),
                         "Original  /  Original · release to see Result 1 · without the layers above Photo")
        card.cleanup()
        held = fixture.make_card()  # Hold without Compare open
        canvas_results.compare(held)
        fixture.run_callback()
        self.assertEqual(fixture.caption(held), "Release to return to your result · without the layers above Photo")
        held.cleanup()


class StoppedExpandTests(Rig):
    """Repair 15: Cancel, or an error, in a later step of a large Expand on this computer's own engine left the canvas
    of the steps before it, under the words "the image was left unchanged"."""

    def stopped(self, during):
        svc, pc = self.service()
        before = pc.look()
        app = self.own(svc, {step: (lambda action=action: action(svc, pc)) for step, action in during.items()})
        svc._job("expand", dict(EXPAND))
        self.assertEqual(svc.layers, [])
        return svc, pc, before, app

    @staticmethod
    def cancel(svc, _pc=None):
        svc.cancel()

    @staticmethod
    def break_down(_svc, _pc):
        raise ValueError("Synthetic failure")

    def test_cancel_in_the_second_step_brings_the_picture_back_in_one_go(self):
        svc, pc, before, app = self.stopped({2: self.cancel})
        self.assertEqual((svc.state.state, app.steps_drawn), ("cancelled", 2))
        self.assert_same(pc, before)
        self.assertEqual(len(pc.commands("history.deleteState")), 1)
        self.assertEqual((svc.state.message, svc.state.left), (UNCHANGED, ""))

    def test_cancel_in_the_first_step_touches_nothing(self):
        svc, pc, before, _app = self.stopped({1: self.cancel})
        self.assert_same(pc, before)
        self.assertEqual(pc.commands("history.deleteState"), [])
        self.assertEqual((svc.state.message, svc.state.left), (UNCHANGED, ""))

    def test_an_error_in_the_second_step_does_too(self):
        svc, pc, before, _app = self.stopped({2: self.break_down})
        self.assertEqual(svc.state.state, "error")
        self.assert_same(pc, before)
        self.assertEqual((svc.state.message, svc.state.left), (outcome.SOMETHING, ""))

    def test_a_full_history_loses_its_oldest_states_only(self):
        svc, pc = self.service()
        for _ in range(4):
            pc.stroke()
        pc.cap = 6  # the Expand's steps push the oldest two out
        before = pc.look()
        self.own(svc, {2: lambda: svc.cancel()})
        svc._job("expand", dict(EXPAND))
        self.assert_same(pc, before, history=False)
        self.assertEqual(pc.artist["history"], before[3][-4:])
        self.assertEqual((svc.state.message, svc.state.left), (UNCHANGED, ""))

    def test_nothing_the_artist_did_meanwhile_is_touched_and_the_way_back_is_said(self):
        def paint_then_cancel(svc, pc):
            pc.stroke()
            svc.cancel()

        svc, pc, before, _app = self.stopped({2: paint_then_cancel})
        self.assertEqual(svc.state.state, "cancelled")
        self.assertEqual(pc.commands("history.deleteState"), [])
        self.assertEqual(pc.artist["history"][-1], "Brush Tool")
        self.assertEqual(svc.state.message, f"Cancelled. {GROWN}")
        self.assertEqual(svc.state.snapshot()["left"], GROWN)
        while pc.artist["width"] != SIZE[0]:  # as the sentence says
            pc.undo()
        self.assert_same(pc, before)

    def test_what_was_done_while_the_first_step_was_drawn_stays_and_the_expand_goes(self):
        # It lies under the Expand's steps, not on top of them.
        for what, step in (("a stroke", Paper.stroke), ("a new selection", lambda pc: pc.pick(SECOND)),
                           ("an Undo", Paper.undo), ("a stroke for another one", lambda pc: (pc.undo(), pc.stroke()))):
            with self.subTest(what=what):
                svc, pc = self.service()
                pc.pick(FIRST)
                pc.stroke()
                then = []
                self.own(svc, {1: lambda pc=pc, step=step, then=then: (step(pc), then.append(pc.look())),
                               2: svc.cancel})
                svc._job("expand", dict(EXPAND))
                self.assertEqual(svc.app.steps_drawn, 2)
                self.assert_same(pc, then[0])
                self.assertEqual((svc.state.message, svc.state.left), (UNCHANGED, ""))
                # And when PhotoCraft refuses the first results: only the larger canvas is there.
                pc.fail_copy, then[:], svc.state.cancel_requested = True, [], False
                self.own(svc, {1: lambda pc=pc, then=then: (pc.stroke(), then.append(pc.look()))})
                svc._job("expand", dict(EXPAND))
                self.assertEqual((svc.state.state, svc.app.steps_drawn, svc.state.left), ("error", 1, ""))
                self.assert_same(pc, then[0])

    def test_discard_behind_a_dialog_never_says_nothing_was_changed(self):
        # On a shared computer the canvas is enlarged once, just before the results go in: a dialog came in between.
        # The job waits for it before a helper tab (the gate the companion sets), or after a refused command.
        for gate in (True, False):
            with self.subTest(gate=gate):
                svc, pc = self.service()
                svc.bridge.before_helpers = svc._dialog_gate if gate else None
                build = svc.bridge._build

                def stopped(*args, pc=pc, build=build):
                    pc.dialog = True
                    return build(*args)

                with patch.object(svc.bridge, "_build", side_effect=stopped):
                    thread = keepwork.held(svc, "fill", self.shared(svc, pc))
                    self.assertEqual((svc.state.held, pc.look()[0]), ("dialog", (104, 56)))
                    keepwork.answer(svc, thread, "discard")  # once is enough
                self.assertEqual((svc.state.state, svc.state.message), ("error", service_module.FRAME_LEFT))
                self.assertEqual(svc.aside_words(), "")

    def test_steps_the_artist_took_back_already_are_not_said_to_be_there(self):
        svc, pc, before, _app = self.stopped({2: lambda svc, pc: (pc.undo(), pc.undo(), svc.cancel())})
        self.assert_same(pc, before)
        self.assertEqual(pc.commands("history.deleteState"), [])
        self.assertEqual((svc.state.message, svc.state.left), (UNCHANGED, ""))

    def test_a_stroke_in_place_of_a_step_taken_back_is_kept(self):
        # As many steps as Roodini made, but not all of them its own.
        for undone, size in ((1, (80, 48)), (2, SIZE)):
            with self.subTest(undone=undone):
                def paint_instead(svc, pc, undone=undone):
                    for _ in range(undone):
                        pc.undo()
                    for _ in range(undone):
                        pc.stroke()
                    svc.cancel()

                svc, pc, _before, _app = self.stopped({2: paint_instead})
                self.assertEqual(pc.commands("history.deleteState"), [])
                self.assertEqual(pc.artist["history"][-undone:], ["Brush Tool"] * undone)
                self.assertEqual(pc.look()[0], size)
                self.assertEqual(svc.state.left, GROWN if undone == 1 else "")

    def test_a_frame_that_was_only_moved(self):
        # The size stays, so only the steps tell that something is there.
        params = {**EXPAND, "left": -30, "right": 30}  # two steps: the first cuts off, both add
        for during, left in ((lambda svc, pc: svc.cancel(), ""), (lambda svc, pc: (pc.stroke(), svc.cancel()), GROWN)):
            svc, pc = self.service(size=(96, 72))
            before = pc.look()
            app = self.own(svc, {2: lambda during=during, svc=svc, pc=pc: during(svc, pc)})
            svc._job("expand", dict(params))
            self.assertEqual((app.steps_drawn, svc.state.left), (2, left))
            if not left:
                self.assert_same(pc, before)

    def test_a_dialog_in_the_way_is_said_as_well(self):
        def cancel_behind_a_dialog(svc, pc):
            svc.cancel()
            pc.dialog = True

        svc, pc, _before, _app = self.stopped({2: cancel_behind_a_dialog})
        self.assertEqual(svc.state.message, f"Cancelled. {GROWN}")
        self.assertEqual(pc.look()[0], (80, 48))

    def test_an_error_that_leaves_something_never_says_nothing_was_changed(self):
        def paint_then_fail(svc, pc):
            pc.stroke()
            self.break_down(svc, pc)

        svc, _pc, _before, _app = self.stopped({2: paint_then_fail})
        self.assertEqual(svc.state.message, f"Something went wrong. {GROWN}")

    def test_a_picture_closed_meanwhile(self):
        svc, pc = self.service()
        self.picture(pc, "other.png")
        self.own(svc, {2: lambda: pc.close(pc.artist)})
        svc._job("expand", dict(EXPAND))
        self.assertEqual(svc.state.message, "The picture was closed before the results were ready. If you saved "
                                            "photo.pcraft before closing it, the file already has the new canvas.")
        svc, pc = self.service()
        self.picture(pc, "other.png")
        self.own(svc, {1: lambda: pc.close(pc.artist)})  # nothing had gone in yet
        svc._job("expand", dict(EXPAND))
        self.assertEqual(svc.state.message, service_module.CLOSED_DURING_JOB)

    def test_a_failure_while_the_last_results_go_in_is_taken_back_and_said_so(self):
        svc, pc = self.service()
        before = pc.look()
        self.own(svc)
        take, calls = svc.bridge._take_ids, []

        def broken(*args):
            calls.append(args)
            if len(calls) > 1:  # the second step's results, copied already
                raise ValueError("Synthetic failure")
            return take(*args)

        with patch.object(svc.bridge, "_take_ids", side_effect=broken):
            svc._job("expand", dict(EXPAND))
        self.assertEqual(svc.state.state, "error")
        self.assert_same(pc, before)
        self.assertEqual(svc.state.message, outcome.SOMETHING)  # not "Undo in PhotoCraft takes it back"

    def test_the_next_run_starts_without_the_old_sentence(self):
        svc, pc, _before, _app = self.stopped({2: lambda svc, pc: (pc.stroke(), svc.cancel())})
        self.assertNotEqual(svc.state.left, "")
        svc.state.cancel_requested = False
        svc.app = svc._job_app = Painter(svc.bridge)
        pc.pick(FIRST)
        svc._job("fill", {**EDIT, "removal": None})
        self.assertEqual((svc.state.state, svc.state.message), ("done", svc.state.text))

    def test_no_sentence_of_a_stopped_job_keeps_its_claim(self):
        from roodini_photocraft.service import CLOSED_DURING_JOB, DISCARDED

        for text in (UNCHANGED, DISCARDED, CLOSED_DURING_JOB, outcome.SOMETHING,
                     "The AI engine on this computer stopped during the job, so your picture was not changed.",
                     "Studio stopped answering. Nothing was changed.",
                     "PhotoCraft did not answer, so nothing was added. Try again."):
            said = outcome.but_left(text, GROWN)
            self.assertTrue(said.endswith(GROWN), said)
            head = said[:-len(GROWN)]
            for claim in ("unchanged", "not changed", "Nothing was", "nothing was"):
                self.assertNotIn(claim, head)
            self.assertRegex(head, r"\. $")


class ResultCountTests(unittest.TestCase):
    """Repair 16: the Remove bar said "2 results" where Automatic makes three."""

    def setUp(self):
        import tempfile

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profile = Path(folder.name)

    def test_the_run_makes_as_many_as_are_said(self):
        wall, scene = auto_removal.wall, auto_removal.scene
        everything = {method: wall() for method in (ROREM_ID, LAMA_ID, QWEN21_LIGHTNING_ID, IDEOGRAM46_INT8_ID)}
        tiny = (100, 80, 116, 96)
        for installed, hole, count in (((ROREM_ID, LAMA_ID, QWEN21_LIGHTNING_ID), auto_removal.HOLE, 2),
                                       ((ROREM_ID, LAMA_ID, QWEN21_LIGHTNING_ID, IDEOGRAM46_INT8_ID),
                                        auto_removal.HOLE, 3),
                                       ((ROREM_ID, LAMA_ID, QWEN21_LIGHTNING_ID, IDEOGRAM46_INT8_ID), tiny, 2),
                                       ((QWEN21_LIGHTNING_ID,), auto_removal.HOLE, 1),
                                       ((QWEN21_LIGHTNING_ID, IDEOGRAM46_INT8_ID), auto_removal.HOLE, 2)):
            with self.subTest(installed=len(installed), hole=hole), \
                    patch.object(auto_removal.removal_table, "SIZES", auto_removal.TABLE):
                svc = auto_removal.service(self.profile, everything, installed=installed) \
                    if IDEOGRAM46_INT8_ID not in installed else self.with_ideogram(everything, installed)
                svc.bridge.picture, svc.bridge.selection = scene(hole)
                stages = []
                fill = svc.app.generative_fill
                svc.app.generative_fill = lambda *a, stages=stages, svc=svc, fill=fill, **k: (
                    stages.append(svc.state.stage), fill(*a, **k))[1]
                made = svc._remove_auto(PCImage(svc.bridge, "picture.png", 0), svc.app, 7, 1)
                share = svc._removal_share
                self.assertEqual(removal_plan.planned(share, set(installed)), count)
                self.assertEqual(len(made), count)
                self.assertEqual({total for _done, total in stages}, {count})  # the progress line counts the same

    def with_ideogram(self, pictures, installed):
        svc = auto_removal.service(self.profile, pictures, installed=())
        svc.app.installed_models = lambda mode: [SimpleNamespace(id=i, name=i) for i in installed]
        return svc

    def test_an_older_method_and_more_variations(self):
        with patch.object(auto_removal.removal_table, "SIZES", auto_removal.TABLE):
            self.assertEqual(removal_plan.planned(0.03, {IDEOGRAM46_INT8_ID}), 2)  # beside the older method's
            self.assertEqual(removal_plan.planned(0.03, set()), 1)
            self.assertEqual(removal_plan.planned(0.03, {ROREM_ID, LAMA_ID, QWEN21_LIGHTNING_ID}, 3), 3)

    def test_the_remove_bar_says_it(self):
        try:
            import test_canvas_bar as bars
        except unittest.SkipTest:
            self.skipTest("Tk not installed")
        from roodini_photocraft import canvas_bar

        fixture = bars.CanvasTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        bar, ws, pc = fixture.bar, fixture.canvas, fixture.pc
        models = [(ROREM_ID, "RORem"), (LAMA_ID, "LaMa"), (QWEN21_LIGHTNING_ID, "Qwen")]
        facts = bar.refresher.get.return_value
        bar.remove_scene = canvas_bar.AUTO
        bar._advice = {"status": "ready", "method": removal_plan.AUTO_REMOVAL, "key": "sel", "tip": ""}
        bar.go.disabled = False
        with patch.object(auto_removal.removal_table, "SIZES", auto_removal.TABLE):
            for extra, words in ((), "about 2 results"), (((IDEOGRAM46_INT8_ID, "Ideogram"),), "about 3 results"):
                facts["models"] = {"fill": [], "remove": [*models, *extra]}
                self.assertEqual(canvas_bar.describe(bar, pc, ws.pixels, False).count, words)
        del bar, ws, pc, facts, fixture


if __name__ == "__main__":
    unittest.main()
