# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 3, #26: "Change this one", from Generate straight to Edit.

Generate's pictures go to the same results card as Edit's and Remove's (thumbnails, Keep and Discard), for a new layer
and for a new picture; the card's "Change this one" keeps the picture shown, selects all of it and opens Edit; and with
a selection Generate says in large type that it fills only the selection, with "Whole picture" beside it. No engine,
no network, no PhotoCraft: the stand-ins of test_first_edit_revision and the Canvas tests' mock editor. The engine is a
remote computer called "studio" here."""

import io
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_first_edit_revision as rig  # noqa: E402
from PIL import Image  # noqa: E402
from roodini_photocraft import canvas_recents, canvas_submit, generate  # noqa: E402
from roodini_photocraft import service as service_module  # noqa: E402
from roodini_photocraft.bridge import PCImage, PCLayer, PhotoCraftBridge  # noqa: E402
from roodini_photocraft.canvas_work import CanvasRequest  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.service import JobState  # noqa: E402

from roodini.geometry import Rect  # noqa: E402

try:
    import tkinter as tk
except ImportError:  # pragma: no cover
    tk = None

TWO = dict(rig.GENERATE, variations=2)


def png(color, size=rig.SIZE):
    data = io.BytesIO()
    Image.new("RGB", size, color).save(data, "PNG")
    return data.getvalue()


class MadeBridge(rig.FakeBridge):
    """FakeBridge with what PhotoCraftBridge does for a new picture Generate made: its pictures as layers with their
    pixels (``PCImage.layers``), closing a picture, and Select All."""

    def __init__(self):
        super().__init__()
        self.closed, self.selected_all, self.selected_mask = [], [], []
        self.refuse_delete = False

    def new_image_from_pngs(self, images, base_name, temp_dir, size=None):
        doc = rig.Document(len(self.documents), f"{base_name}.png")
        doc.history, doc.revision = ["Open"], 1
        doc.layers = []
        made = []
        for number, data in enumerate(images, start=1):
            with Image.open(io.BytesIO(data)) as im:
                rgba = im.convert("RGBA")
            layer = PCLayer(next(self.ids), f"{base_name} ({number})", Rect(0, 0, *rgba.size), rgba.tobytes(),
                            visible=number == 1)
            doc.layers.append({"id": layer.id, "name": layer.name, "visible": layer.visible, "step": 0})
            made.append(layer)
        self.documents.append(doc)
        self.active = doc.index
        image = PCImage(self, doc.name, doc.index)
        image.layers = made
        if getattr(self, "on_canvas_image", None):
            self.on_canvas_image(images, image, tuple(layer.id for layer in made))
        return image

    def close_picture(self, image):
        doc = self.document(image)
        self.documents = [d for d in self.documents if d is not doc]
        self.closed.append(doc.name)

    def select_all(self, image):
        self.selected_all.append(self.document(image).name)

    def select_mask(self, image, layer):
        self.selected_mask.append((self.document(image).name, layer.id))

    def tidy(self, image, layers, keep=None, name=""):
        if self.refuse_delete:
            raise ControlError("layer.delete: the background cannot be deleted")
        return super().tidy(image, layers, keep, name)


def service(bridge=None):
    svc = rig.service(bridge=bridge or MadeBridge())
    svc.app.settings.fibo_source = "studio"
    return svc


def new_picture(svc, colors=("red", "blue")):
    """A Generate run that makes a new picture of ``colors``."""
    pictures = [png(color) for color in colors]
    svc.app.text_to_image = lambda image, *args, **kwargs: svc.bridge.new_image_from_pngs(pictures, "Generate", None)
    with patch.object(canvas_recents, "record", return_value=True):
        svc._job("generate", dict(TWO, variations=len(colors), _canvas_request=CanvasRequest(new_image=True)))
    return svc


class LayerResultsTests(unittest.TestCase):
    """A new layer in the open picture: the card, Keep and Discard, as for Edit."""

    def run_layer(self, params=TWO):
        svc = service()
        with patch.object(canvas_recents, "record", return_value=True):
            svc._job("generate", dict(params))
        self.assertEqual(svc.state.state, "done", svc.state.message)
        return svc

    def test_the_layers_wait_on_the_results_card(self):
        svc = self.run_layer()
        self.assertEqual(len(svc.layers), 2)
        self.assertEqual(svc._choice_kind, generate.KIND)
        self.assertEqual(svc.state.variations, [layer.name for layer in svc.layers])
        self.assertIsNone(svc._made_picture)   # the picture was the artist's: Discard never closes it
        self.assertEqual(svc.state.message, "2 pictures made.")   # no "Choose a thumbnail in Recent"

    def test_keep_keeps_the_one_shown_and_discard_takes_both(self):
        svc = self.run_layer()
        doc = svc.bridge.documents[0]
        svc.keep("selected")
        self.assertEqual((svc.layers, svc._choice_kind), ([], ""))
        self.assertEqual(next(row["id"] for row in doc.layers), 1)
        self.assertEqual(len(doc.layers), 2)   # the background and the one kept
        svc = self.run_layer()
        doc = svc.bridge.documents[0]
        svc.keep("none")
        self.assertEqual([row["id"] for row in doc.layers], [1])

    def test_keep_all_lets_recent_switch_the_pictures_again(self):
        svc = self.run_layer()
        image, ids = svc.image, tuple(layer.id for layer in svc.layers)
        svc.state.shown = 1
        calls = []
        with patch.object(canvas_recents, "bind_batch", side_effect=lambda *a: calls.append(("bind", a))) as bind, \
                patch.object(svc.client, "run", side_effect=lambda name, **o: calls.append((name, o))):
            svc.keep("all")
        bind.assert_called_once_with(svc, image, ids)
        # Live (round 3): after the card PhotoCraft's active layer was the results' folder, so Recent never linked.
        # The shown picture is selected first, as Recent's link needs.
        self.assertEqual(calls[0], ("layer.select", {"layer": ids[1]}))
        self.assertEqual(calls[1][0], "bind")
        self.assertEqual(svc.layers, [])

    def test_whole_picture_reaches_the_job_and_hides_the_selection(self):
        svc = service()
        with patch.object(canvas_recents, "record", return_value=True):
            svc._job("generate", dict(TWO, wholePicture=True))
        image, target = svc.app.pictures[0]
        self.assertEqual(target, "generate")
        self.assertTrue(image.whole)
        svc = service()
        with patch.object(canvas_recents, "record", return_value=True):
            svc._job("generate", dict(TWO))
        self.assertFalse(svc.app.pictures[0][0].whole)


class NewPictureTests(unittest.TestCase):
    """A new picture Generate made: its pictures on the card; Discard closes it while it is as made."""

    def test_the_new_pictures_wait_on_the_results_card(self):
        svc = new_picture(service())
        self.assertEqual(svc.state.state, "done", svc.state.message)
        self.assertEqual(len(svc.layers), 2)
        self.assertIs(svc._made_picture, svc.image)
        self.assertEqual(svc.image.name, "Generate.png")

    def test_discard_closes_the_new_picture(self):
        svc = new_picture(service())
        self.assertEqual(svc.keep("none"), service_module.MADE_CLOSED)
        self.assertEqual(svc.bridge.closed, ["Generate.png"])
        self.assertEqual((svc.layers, svc._made_picture), ([], None))

    def test_a_switch_on_the_card_still_lets_discard_close_it(self):
        svc = new_picture(service())
        svc.show_variation(1)
        self.assertEqual(svc.keep("none"), service_module.MADE_CLOSED)

    def test_a_changed_new_picture_stays_open(self):
        svc = new_picture(service())
        doc = svc.bridge.document(svc.image)
        doc.step("Brush Tool")   # the artist painted in it
        self.assertEqual(svc.keep("none"), service_module.MADE_STAYS)
        self.assertEqual(svc.bridge.closed, [])
        self.assertEqual(svc.layers, [])

    def test_keep_deletes_the_other_pictures(self):
        svc = new_picture(service(), ("red", "blue", "green"))
        doc = svc.bridge.document(svc.image)
        first = svc.layers[0].id
        self.assertEqual(svc.keep("selected"), "")
        self.assertEqual([row["id"] for row in doc.layers], [first])

    def test_a_picture_photocraft_will_not_delete_stays_hidden(self):
        bridge = MadeBridge()
        svc = new_picture(service(bridge))
        doc, ids = bridge.document(svc.image), [layer.id for layer in svc.layers]
        bridge.refuse_delete = True
        svc.show_variation(1)
        self.assertEqual(svc.keep("selected"), service_module.MADE_HIDDEN)
        self.assertEqual([row["id"] for row in doc.layers], ids)   # nothing deleted, the second one shown
        self.assertEqual(svc.layers, [])


class ChangeThisOneTests(unittest.TestCase):
    def test_keeps_the_picture_and_selects_all_of_it(self):
        svc = new_picture(service())
        note, selected = svc.change_this_one()
        self.assertEqual((note, selected), ("", True))
        self.assertEqual(svc.bridge.selected_all, ["Generate.png"])
        self.assertEqual(len(svc.bridge.document(PCImage(svc.bridge, "Generate.png", 2)).layers), 1)

    def test_on_a_layer_too(self):
        svc = service()
        with patch.object(canvas_recents, "record", return_value=True):
            svc._job("generate", dict(TWO))
        for layer in svc.layers:
            layer.mask_kind = ""   # made over the whole picture
        self.assertEqual(svc.change_this_one(), ("", True))
        self.assertEqual((svc.bridge.selected_all, svc.bridge.selected_mask), (["photo.png"], []))

    def test_a_picture_made_inside_a_selection_selects_that_and_not_the_photo(self):
        # Select All until 0.54.0: the next Edit repainted the whole photo, and softer (live, 2026-12-24).
        svc = service()
        with patch.object(canvas_recents, "record", return_value=True):
            svc._job("generate", dict(TWO))
        svc.state.shown = 1
        kept = svc.layers[1]
        self.assertEqual(svc.change_this_one(), ("", True))
        self.assertEqual((svc.bridge.selected_all, svc.bridge.selected_mask), ([], [("photo.png", kept.id)]))

    def test_without_select_all_it_still_keeps(self):
        svc = new_picture(service())
        svc.bridge.select_all = Mock(side_effect=ControlError("select.all refused"))
        self.assertEqual(svc.change_this_one(), ("", False))
        self.assertEqual(svc.layers, [])

    def test_only_for_generated_pictures(self):
        svc = service()
        with self.assertRaisesRegex(RuntimeError, service_module.CHANGE_NONE):
            svc.change_this_one()


class BridgeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.bridge = PhotoCraftBridge(Mock(), Path(folder.name), Path(folder.name))

    def test_a_new_picture_keeps_its_pictures_as_layers(self):
        bridge = self.bridge
        bridge.session = lambda: {"active": 0, "documents": [{"index": 0, "name": "New"}]}
        bridge.client.run.return_value = {"activeLayer": 7}
        bridge.client.call.return_value = {"name": "New"}
        bridge._build = Mock(return_value=(12, [11], 11))
        bridge._close = Mock()
        bridge.activate = Mock()
        bridge._copy_in = Mock(side_effect=[21, 22])
        pictures = [png(color, (32, 24)) for color in ("red", "green", "blue")]
        image = bridge.new_image_from_pngs(pictures, "Kite", None)
        self.assertEqual([layer.id for layer in image.layers], [7, 21, 22])
        self.assertEqual([layer.name for layer in image.layers], ["Kite (1)", "Kite (2)", "Kite (3)"])
        self.assertEqual([layer.visible for layer in image.layers], [True, False, False])
        self.assertTrue(all(len(layer.rgba) == 32 * 24 * 4 for layer in image.layers))
        self.assertTrue({7, 21, 22} <= image.anchors)

    def test_whole_picture_hides_the_selection_from_the_job(self):
        image = PCImage(self.bridge, "Lake", 0, pinned=True)
        image.facts["doc"] = {"width": 400, "height": 300, "hasSelection": True, "selectionBounds": [10, 20, 30, 40]}
        self.assertEqual(self.bridge.selection_rect(image), Rect(10, 20, 30, 40))
        image.whole = True
        self.assertIsNone(self.bridge.selection_rect(image))

    def test_close_and_select_all(self):
        bridge = self.bridge
        image = PCImage(bridge, "Kite.png", 3)
        bridge.confirm = Mock(return_value={"index": 3, "name": "Kite.png"})
        session = {"active": 3, "documents": [{"index": 3, "name": "Kite.png"}]}
        bridge.session = lambda: session
        bridge.close_picture(image)
        bridge.select_all(image)
        self.assertEqual(bridge.client.run.call_args_list[0].args, ("file.close",))
        self.assertEqual(bridge.client.run.call_args_list[0].kwargs, {"document": 3})
        self.assertEqual(bridge.client.run.call_args_list[1].args, ("select.all",))
        bridge.select_mask(image, PCLayer(7, "Kite", Rect(3, 4, 5, 6), b"", mask_kind="selection"))
        bridge.client.run.assert_called_with("select.loadSelection", channel="mask", layer=7)


class SubmitTests(unittest.TestCase):
    def test_whole_picture_belongs_to_one_selection(self):
        pc = {"document": {"name": "Lake.pcraft", "width": 400, "height": 300, "index": 0}, "selection": [1, 2, 30, 40]}
        ws = SimpleNamespace()
        self.assertIsNone(canvas_submit.selection_id({"document": pc["document"], "selection": None}))
        self.assertFalse(canvas_submit.whole_picture(ws, pc))
        ws.whole_for = canvas_submit.selection_id(pc)
        self.assertTrue(canvas_submit.whole_picture(ws, pc))
        self.assertTrue(canvas_submit.whole_picture(ws, dict(pc, selectionKey="after a stroke")))
        self.assertFalse(canvas_submit.whole_picture(ws, dict(pc, selection=[5, 5, 30, 40])))   # a new selection


def widgets(parent, kind=None):
    found = []
    for child in parent.winfo_children():
        if kind is None or isinstance(child, kind):
            found.append(child)
        found.extend(widgets(child, kind))
    return found


@unittest.skipIf(tk is None, "Tk not installed")
class ResultsCardTests(unittest.TestCase):
    def setUp(self):
        from roodini_photocraft import ui

        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.addCleanup(setattr, ui, "FONTS", None)
        self.addCleanup(ui._cache.clear)
        rgba = Image.new("RGBA", (300, 150), "red").tobytes()
        layers = [PCLayer(5 + i, f"Generate ({i + 1})", Rect(0, 0, 300, 150), rgba, visible=i == 0) for i in range(2)]
        state = JobState(state="done", kind="generate")
        state.variations = [layer.name for layer in layers]
        state.variation_set = 4
        svc = self.svc = SimpleNamespace(layers=layers, state=state, _choice_kind=generate.KIND, review=None,
                                         busy=lambda: False, change_this_one=Mock(return_value=("", True)))
        self.calls = []
        bar = SimpleNamespace(service=svc, profile=Path(tempfile.mkdtemp()), fonts=ui.fonts(self.root), tab=Mock(),
                              go=SimpleNamespace(disabled=False), call_soon=lambda f, *a: self.calls.append((f, a)))
        self.ws = SimpleNamespace(width=1200, mode="generate", pins={}, open_tool=Mock(), tell=Mock(), notice=Mock(),
                                  sync=Mock())
        self.card = SimpleNamespace(body=tk.Frame(self.root), bar=bar, ws=self.ws, point=None)

    def build(self):
        from roodini_photocraft import canvas_results

        review = canvas_results.results(self.card).__self__
        self.addCleanup(review.cleanup)
        return review

    def test_generated_pictures_get_keep_discard_and_change_this_one(self):
        self.build()
        texts = [b.cget("text").strip() for b in widgets(self.card.body, tk.Button)]
        self.assertIn("Change this one", texts)
        self.assertIn("Keep only 1", texts)
        self.assertIn("Discard", texts)
        for absent in ("+ More", "Hold for original", "Compare"):
            self.assertNotIn(absent, texts)
        thumbs = [c for c in widgets(self.card.body, tk.Canvas) if getattr(c, "thumbnail", None) is not None]
        self.assertEqual(len(thumbs), 2)
        self.assertEqual((thumbs[0].thumbnail.width(), thumbs[0].thumbnail.height()), (105, 52))   # its own shape

    def test_change_this_one_opens_edit(self):
        self.build()
        change = next(b for b in widgets(self.card.body, tk.Button) if b.cget("text").strip() == "Change this one")
        change.invoke()
        for thread in [t for t in threading.enumerate() if t.name == "Roodini change this one"]:
            thread.join(5)
        for function, args in self.calls:
            function(*args)
        self.svc.change_this_one.assert_called_once_with()
        self.ws.open_tool.assert_called_once_with("fill")
        self.ws.tell.assert_not_called()

    def test_without_the_select_all_the_edit_card_says_what_to_do(self):
        self.svc.change_this_one.return_value = ("", False)
        self.build()
        change = next(b for b in widgets(self.card.body, tk.Button) if b.cget("text").strip() == "Change this one")
        change.invoke()
        for thread in [t for t in threading.enumerate() if t.name == "Roodini change this one"]:
            thread.join(5)
        for function, args in self.calls:
            function(*args)
        self.ws.open_tool.assert_called_once_with("fill")
        self.ws.tell.assert_called_once_with(service_module.CHANGE_SELECT)

    def test_edit_results_keep_hold_compare_and_more(self):
        self.svc._choice_kind = "fill"
        self.ws.mode = "fill"
        self.build()
        texts = [b.cget("text").strip() for b in widgets(self.card.body, tk.Button)]
        for present in ("+ More", "Hold for original", "Compare"):
            self.assertIn(present, texts)
        self.assertNotIn("Change this one", texts)


if tk is not None:
    from test_r2_soft import FLUX3, CardRig

    class GenerateCardTests(CardRig):
        """With a selection Generate says in large type that it fills only the selection, with Whole picture."""

        def labels(self):
            return [w.cget("text") for w in widgets(self.ws.main.body, tk.Label) if w.winfo_manager()
                    and w.master.winfo_manager()]

        def button(self, text):
            return next(b for b in widgets(self.ws.main.body, tk.Button) if b.cget("text").strip() == text)

        def test_the_selection_is_said_large_and_whole_picture_beside_it(self):
            from roodini_photocraft import canvas_tools

            self.pc["document"] = {"name": "Lake.pcraft", "width": 6000, "height": 4000}
            self.pc["selection"] = [100, 100, 1500, 1000]
            self.ws.target = "auto"
            self.open("generate", "A basket of flowers.", FLUX3.id)
            labels = self.labels()
            self.assertIn(canvas_tools.FILLS_SELECTION, labels)
            self.assertIn("Selection layer", labels)
            self.assertIn("1500 × 1000 px  ·  Matches selection", labels)
            big = next(w for w in widgets(self.ws.main.body, tk.Label)
                       if w.cget("text") == canvas_tools.FILLS_SELECTION)
            from roodini_photocraft import ui

            large = ui.fonts(self.bar.root).large
            self.assertGreaterEqual(-int(large.cget("size")), 16)
            self.assertEqual(str(big.cget("font")), str(large))
            self.button(canvas_tools.WHOLE_PICTURE).invoke()
            self.sync()
            labels = self.labels()
            self.assertIn(canvas_tools.FILLS_WHOLE, labels)
            self.assertIn("New layer", labels)
            self.assertIn("6000 × 4000 px  ·  Matches canvas  ·  drawn at 42%", labels)
            self.button("Generate").invoke()
            kind, params = self.service.start.call_args.args
            self.assertEqual((kind, params.get("wholePicture")), ("generate", True))
            self.button(canvas_tools.ONLY_SELECTION).invoke()
            self.sync()
            self.assertIn(canvas_tools.FILLS_SELECTION, self.labels())

        def test_a_new_selection_fills_only_itself_again_and_none_says_nothing(self):
            from roodini_photocraft import canvas_tools

            self.pc["document"] = {"name": "Lake.pcraft", "width": 6000, "height": 4000}
            self.pc["selection"] = [100, 100, 1500, 1000]
            self.ws.target = "auto"
            self.open("generate", "A basket of flowers.", FLUX3.id)
            self.button(canvas_tools.WHOLE_PICTURE).invoke()
            self.pc["selection"] = [200, 100, 1500, 1000]
            self.sync()
            self.assertIn(canvas_tools.FILLS_SELECTION, self.labels())
            self.pc["selection"] = None
            self.sync()
            labels = self.labels()
            self.assertNotIn(canvas_tools.FILLS_SELECTION, labels)
            self.assertNotIn(canvas_tools.FILLS_WHOLE, labels)
            self.ws.target = "image"   # a new image takes nothing from the selection either
            self.pc["selection"] = [100, 100, 1500, 1000]
            self.sync()
            self.assertNotIn(canvas_tools.FILLS_SELECTION, self.labels())


if __name__ == "__main__":
    unittest.main()
