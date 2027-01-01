# SPDX-License-Identifier: Apache-2.0
"""Round 1, banners: an area longer than the models draw (4:1) is filled by cropping the picture, never by squashing
it into the area, and the Generate card says so. Shapes the models draw are sized and placed as before."""

import gc
import io
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image, ImageChops, ImageDraw  # noqa: E402
from roodini_photocraft import generate, generate_size  # noqa: E402
from roodini_photocraft.bridge import PCImage, PhotoCraftBridge  # noqa: E402

from roodini import geometry, workflow  # noqa: E402
from roodini.app import App  # noqa: E402
from roodini.backend import (  # noqa: E402
    FLUX3_KLEIN_EDIT_TEMPLATE,
    H3_IMAGE_EDIT_TEMPLATE,
    IDEOGRAM46_TEMPLATE,
    MOSS_IMAGE_TEMPLATE,
    QWEN21_EDIT_TEMPLATE,
    GenerationResult,
    ModelSpec,
)
from roodini.config import Settings  # noqa: E402
from roodini.geometry import Rect  # noqa: E402
from roodini.remote_models import FLUX3_KLEIN_ID, H3_IMAGE_ID, IDEOGRAM46_INT8_ID  # noqa: E402


def spec(template, arch):
    return ModelSpec(arch=arch, template=template, unet="model.safetensors", clip1="encoder.safetensors",
                     vae="vae.safetensors")


FIBO = spec("fibo2_edit", "fibo2")
QWEN = spec(QWEN21_EDIT_TEMPLATE, "qwen_image")
H3 = spec(H3_IMAGE_EDIT_TEMPLATE, "h3_image")
KLEIN = spec(FLUX3_KLEIN_EDIT_TEMPLATE, "flux3_klein")
MOSS = spec(MOSS_IMAGE_TEMPLATE, "moss_image")
SDXL = ModelSpec(arch="sdxl", template="sdxl_edit", checkpoint="SDXL V1\\base.safetensors")
IDEOGRAM = spec(IDEOGRAM46_TEMPLATE, "ideogram46")
FAMILIES = {"fibo": FIBO, "qwen": QWEN, "h3": H3, "klein": KLEIN, "moss": MOSS, "sdxl": SDXL, "ideogram": IDEOGRAM}

# What 0.44.3 drew for shapes the models can draw. These must not change.
BOXES = [(1024, 1024), (1216, 832), (300, 200), (900, 1600), (4000, 3000), (2000, 500), (500, 2000),
         (1920, 1080), (640, 2400), (2400, 640), (5000, 1300), (64, 64)]
NORMAL = {
    "fibo": [(1024, 1024), (1216, 832), (1248, 832), (800, 1424), (1152, 864), (2048, 512), (512, 2048),
             (1424, 800), (512, 1920), (1920, 512), (2032, 528), (1024, 1024)],
    "qwen": [(1024, 1024), (1216, 832), (1248, 832), (896, 1600), (1536, 1152), (2048, 512), (512, 2048),
             (1760, 992), (640, 2400), (2400, 640), (2592, 672), (1024, 1024)],
    "h3": [(2048, 2048), (2464, 1696), (2496, 1664), (1536, 2720), (2368, 1760), (4096, 1024), (1024, 4096),
           (2720, 1536), (1056, 3968), (3968, 1056), (4032, 1056), (2048, 2048)],
    "klein": [(1024, 1024), (1216, 832), (1248, 832), (896, 1600), (2368, 1776), (2048, 512), (512, 2048),
              (1920, 1088), (640, 2400), (2400, 640), (4016, 1040), (1024, 1024)],
    "moss": [(1024, 1024), (1216, 832), (1248, 832), (768, 1360), (1184, 880), (2048, 512), (512, 2048),
             (1360, 768), (528, 1984), (1984, 528), (2016, 528), (1024, 1024)],
    "sdxl": [(1024, 1024), (1216, 832), (1280, 832), (768, 1344), (1152, 896), (2048, 512), (512, 2048),
             (1344, 768), (512, 1984), (1984, 512), (1984, 512), (1024, 1024)],
    "ideogram": [(1024, 1024), (1216, 832), (1248, 832), (896, 1600), (2368, 1760), (2048, 512), (512, 2048),
                 (1920, 1088), (640, 2400), (2400, 640), (4032, 1056), (1024, 1024)],
}
# What 0.44.3 drew, and squashed into the area, for areas longer than 4:1.
LONG = [(5000, 500), (2000, 250), (3000, 200), (4000, 100), (2001, 500), (2200, 500), (400, 40),
        (500, 5000), (250, 2000), (200, 3000), (100, 4000)]
BEFORE = {
    "fibo": [(2048, 512)] * 6 + [(2128, 528)] + [(512, 2048)] * 4,
    "qwen": [(2656, 672), (2048, 512), (2048, 512), (2048, 512), (2048, 512), (2112, 512), (2048, 512),
             (672, 2656), (512, 2048), (512, 2048), (512, 2048)],
    "h3": [(4096, 1024)] * 7 + [(1024, 4096)] * 4,
    "klein": [(3168, 784), (2048, 512), (2048, 512), (2048, 512), (2048, 512), (2096, 528), (2048, 512),
              (784, 3168), (512, 2048), (512, 2048), (512, 2048)],
    "moss": [(2048, 512)] * 7 + [(512, 2048)] * 4,
    "sdxl": [(2048, 512)] * 7 + [(512, 2048)] * 4,
    "ideogram": [(3168, 800), (2048, 512), (2048, 512), (2048, 512), (2048, 512), (2112, 512), (2048, 512),
                 (800, 3168), (512, 2048), (512, 2048), (512, 2048)],
}
WIDE = "This area is very wide. Roodini draws a 4:1 picture and crops it to fit."
TALL = "This area is very tall. Roodini draws a 1:4 picture and crops it to fit."


def ball(size, diameter):
    """A red ball in the middle of a white picture."""
    picture = Image.new("RGBA", size, "white")
    w, h = size
    ImageDraw.Draw(picture).ellipse(((w - diameter) / 2, (h - diameter) / 2, (w + diameter) / 2, (h + diameter) / 2),
                                    fill="red")
    return picture


def ball_for(drawn, box):
    """A picture of the drawn size whose ball fits well inside the part that fills ``box``."""
    left, top, right, bottom = geometry.cover_box(*drawn, *box)
    return ball(drawn, round(0.6 * min(right - left, bottom - top)))


def sharpness(drawn, box):
    """Pixels the model drew for each pixel of ``box`` in the part of a ``drawn`` picture that fills it, the same both
    ways; at most 1, as more pixels than the area has add nothing to it."""
    return min(1.0, 1 / max(box[0] / drawn[0], box[1] / drawn[1]))


def png(picture):
    out = io.BytesIO()
    picture.save(out, "PNG")
    return out.getvalue()


def ball_shape(picture):
    """Width over height of the red ball in ``picture``, and its box."""
    rgb = picture.convert("RGB")
    red, green, _blue = (band.point(lambda v: 255 if v > 128 else 0) for band in rgb.split())
    box = ImageChops.subtract(red, green).getbbox()
    return (box[2] - box[0]) / (box[3] - box[1]), box


def bridge_in(folder):
    bridge = PhotoCraftBridge(Mock(), Path(folder) / "exchange", Path(folder))
    bridge.commit = Mock()  # nothing reaches a document in these tests
    return bridge


class RatioTests(unittest.TestCase):
    def test_shapes_the_models_draw_are_drawn_as_before(self):
        for name, model in FAMILIES.items():
            for box, size in zip(BOXES, NORMAL[name], strict=True):
                with self.subTest(model=name, box=box):
                    self.assertEqual(workflow.txt2img_size(model, *box, crop=True), size)
                    self.assertFalse(workflow.txt2img_crops(*box))

    def test_only_an_area_longer_than_four_to_one_is_cropped(self):
        for box in ((2000, 500), (500, 2000), (1024, 1024), (1, 4), (4, 1)):
            self.assertFalse(workflow.txt2img_crops(*box), box)
        for box in ((2001, 500), (500, 2001), (5000, 500), (100, 4000), (5, 1)):
            self.assertTrue(workflow.txt2img_crops(*box), box)

    def test_a_longer_area_is_drawn_at_four_to_one_and_covered_without_squashing(self):
        for name, model in FAMILIES.items():
            for box in LONG:
                with self.subTest(model=name, box=box):
                    size = workflow.txt2img_size(model, *box, crop=True)
                    self.assertEqual(size[0] > size[1], box[0] > box[1])
                    shape = max(size) / min(size)
                    self.assertAlmostEqual(shape, 4.0, delta=0.1)
                    # Less elongated than the area: only its short side is cropped, nothing is squashed.
                    self.assertLess(shape, max(box) / min(box))

    def test_extreme_areas_are_drawn_at_four_to_one_too(self):
        for name, model in FAMILIES.items():
            for box in ((8000, 8), (8, 8000), (16384, 64), (64, 16384), (5, 1)):
                with self.subTest(model=name, box=box):
                    size = workflow.txt2img_size(model, *box, crop=True)
                    self.assertEqual(size[0] > size[1], box[0] > box[1])
                    self.assertAlmostEqual(max(size) / min(size), 4.0, delta=0.1)

    def test_the_kept_part_is_as_sharp_as_before_or_sharper(self):
        slack = workflow.TXT2IMG_AREA_SLACK
        for name, model in FAMILIES.items():
            most = workflow.TXT2IMG_SIZES[model.effective_template].high
            for box, before in zip(LONG, BEFORE[name], strict=True):
                with self.subTest(model=name, box=box):
                    size = workflow.txt2img_size(model, *box, crop=True)
                    # Never fewer pixels than before (FIBO's trained sizes vary within their own tenth).
                    self.assertGreaterEqual(size[0] * size[1], before[0] * before[1] * (1 - slack))
                    # Along its length the area was drawn at max(before) pixels before; now the part that fills it
                    # has at least as many, the same both ways.
                    was = min(1.0, max(before) / max(box))
                    self.assertGreaterEqual(sharpness(size, box) + 1e-9, was)
                    if before[0] * before[1] < most * (1 - slack) and was < 1:
                        # Where the model could draw more, it does: the part kept is sharper than before.
                        self.assertGreater(sharpness(size, box), was)
        # The part FLUX 3 Klein keeps of a 3000 x 200 banner is drawn at nearly the banner's own length, with twice the
        # pixels of the picture it would squash (TXT2IMG_CROP_COST)...
        self.assertEqual(workflow.txt2img_size(KLEIN, 3000, 200, crop=True), (2896, 720))
        # ...and a larger one at the most it is run at. A fixed-size model keeps its trained 4:1 size.
        self.assertEqual(workflow.txt2img_size(KLEIN, 5000, 500, crop=True), (4096, 1024))
        self.assertEqual(workflow.txt2img_size(FIBO, 5000, 500, crop=True), (2048, 512))

    def test_an_editor_that_does_not_crop_keeps_the_old_sizes(self):
        # The GIMP plug-in squashes the picture into its box itself: it keeps 0.44.3's 4:1 picture at the model's
        # area, so a long banner costs no more there than before.
        for model, box in ((KLEIN, (5000, 500)), (KLEIN, (3000, 200)), (FIBO, (5000, 500)), (QWEN, (3000, 200))):
            with self.subTest(model=model.arch, box=box):
                old = workflow.txt2img_size(model, *box)
                self.assertLessEqual(max(old) / min(old), workflow.TXT2IMG_MAX_RATIO * 1.05)  # sides round to the step
                self.assertEqual(old, workflow.txt2img_size(model, *box, crop=False))
        self.assertEqual(workflow.txt2img_size(KLEIN, 5000, 500), (3168, 784))
        self.assertEqual(workflow.txt2img_size(KLEIN, 3000, 200), (2048, 512))

    def test_only_the_photocraft_bridge_asks_for_the_crop(self):
        from roodini_photocraft.bridge import PhotoCraftBridge

        self.assertIs(PhotoCraftBridge.crops_long_boxes, True)


class CoverBoxTests(unittest.TestCase):
    def test_a_banner_takes_the_middle_band_of_a_four_to_one_picture(self):
        for got, expected in zip(geometry.cover_box(2048, 512, 5000, 500), (0, 153.6, 2048, 358.4), strict=True):
            self.assertAlmostEqual(got, expected)
        for got, expected in zip(geometry.cover_box(512, 2048, 500, 5000), (153.6, 0, 358.4, 2048), strict=True):
            self.assertAlmostEqual(got, expected)

    def test_a_wider_picture_loses_its_sides_and_a_picture_of_the_same_shape_nothing(self):
        self.assertEqual(geometry.cover_box(2048, 512, 3000, 800), (64.0, 0.0, 1984.0, 512.0))
        self.assertEqual(geometry.cover_box(4096, 1024, 2048, 512), (0.0, 0.0, 4096.0, 1024.0))

    def test_the_part_is_centred_inside_the_picture_and_scaled_the_same_both_ways(self):
        for picture in ((2048, 512), (512, 2048), (1000, 1000), (2656, 672), (37, 5)):
            for box in ((5000, 500), (500, 5000), (1200, 800), (64, 64), (7, 3000)):
                left, top, right, bottom = geometry.cover_box(*picture, *box)
                self.assertGreaterEqual(min(left, top), -1e-9)
                self.assertLessEqual(right, picture[0] + 1e-9)
                self.assertLessEqual(bottom, picture[1] + 1e-9)
                self.assertAlmostEqual(left, picture[0] - right)
                self.assertAlmostEqual(top, picture[1] - bottom)
                self.assertAlmostEqual(box[0] / (right - left), box[1] / (bottom - top))
                self.assertTrue(right - left == picture[0] or bottom - top == picture[1])

    def test_empty_sizes_are_refused(self):
        for sizes in ((0, 512, 100, 100), (512, 512, 0, 100), (512, -1, 100, 100)):
            with self.assertRaises(ValueError):
                geometry.cover_box(*sizes)


class PlacementTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.bridge = bridge_in(folder.name)
        self.image = PCImage(self.bridge, "Banner.pcraft", 0)

    def placed(self, picture, box):
        origin = Rect(10, 20, *box)
        layers = self.bridge.insert_results(self.image, [png(picture)], origin, "Generate: balls", 0.0, None,
                                            use_selection_mask=False, scale_to_origin=True)
        self.assertEqual(layers[0].origin, origin)
        return Image.frombytes("RGBA", box, layers[0].rgba)

    def test_a_ball_stays_round_in_a_banner_layer(self):
        for model in (KLEIN, FIBO, H3, QWEN):
            for box in ((5000, 500), (2000, 250), (3000, 200), (500, 5000), (200, 3000)):
                with self.subTest(model=model.template, box=box):
                    drawn = workflow.txt2img_size(model, *box, crop=True)
                    shape, _ = ball_shape(self.placed(ball_for(drawn, box), box))
                    self.assertAlmostEqual(shape, 1.0, delta=0.03)

    def test_the_ball_is_placed_at_the_same_scale_both_ways_in_the_middle(self):
        drawn, box = (2048, 512), (5000, 500)
        diameter = 200
        _, (left, top, right, bottom) = ball_shape(self.placed(ball(drawn, diameter), box))
        scale = 5000 / 2048
        self.assertAlmostEqual(right - left, diameter * scale, delta=3)
        self.assertAlmostEqual(bottom - top, diameter * scale, delta=3)
        self.assertAlmostEqual((left + right) / 2, 2500, delta=2)
        self.assertAlmostEqual((top + bottom) / 2, 250, delta=2)

    def test_a_new_image_of_a_banner_size_is_cropped_too(self):
        for box in ((3000, 200), (200, 3000)):
            drawn = workflow.txt2img_size(KLEIN, *box, crop=True)
            with Image.open(io.BytesIO(PhotoCraftBridge._sized_png(png(ball_for(drawn, box)), box))) as picture:
                self.assertEqual(picture.size, box)
                self.assertAlmostEqual(ball_shape(picture)[0], 1.0, delta=0.03)

    def test_a_shape_the_models_draw_is_resized_as_before(self):
        for drawn, box in (((1216, 832), (1200, 800)), ((1024, 1024), (1024, 768)), ((2048, 512), (2000, 500))):
            with self.subTest(drawn=drawn, box=box):
                picture = ball(drawn, 300)
                expected = picture.resize(box, Image.LANCZOS)
                self.assertEqual(self.placed(picture, box).tobytes(), expected.tobytes())
                with Image.open(io.BytesIO(PhotoCraftBridge._sized_png(png(picture), box))) as fitted:
                    self.assertEqual(fitted.convert("RGBA").tobytes(), expected.tobytes())
        same = png(ball((1024, 1024), 300))
        self.assertIs(PhotoCraftBridge._sized_png(same, (1024, 1024)), same)


class ImmediateRunner:
    def __init__(self, app, title, *args, **kwargs):
        pass

    def run(self, job):
        return job(None, None, None)

    def done(self, message):
        pass

    def fail(self, error):
        pass


class WholeJobTests(unittest.TestCase):
    """App.text_to_image with the real layer code of the bridge, and an engine that draws a ball."""

    def run_job(self, model, selection, canvas=(6000, 3000)):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        bridge = bridge_in(folder.name)
        bridge.is_indexed = lambda image: False
        bridge.selection_rect = lambda image: selection
        bridge.image_rect = lambda image: Rect(0, 0, *canvas)
        bridge.capture_selection = lambda image: True
        app = App.__new__(App)
        app.settings = Settings(remote_fibo=True)
        app.io, app.runner_cls, app.interactive = bridge, ImmediateRunner, False
        app.log, app.server = Mock(), Mock()
        app.paths = SimpleNamespace(temp=Path(folder.name))
        app.resolve_model = Mock(return_value=(SimpleNamespace(id="m", name="Model", capabilities=("txt2img",)), model))
        requests = []
        box = selection.size if selection else canvas

        def txt2img(request, progress, preview, cancel):
            requests.append(request)
            return GenerationResult([png(ball_for((request.width, request.height), box))], 7, {})

        app.backend = lambda progress=None, cancel=None: SimpleNamespace(txt2img=txt2img)
        image = PCImage(bridge, "Banner.pcraft", 0)
        app.text_to_image(image, "a row of round red balls", "", 0, 0, 1, 7, "m", "generate")
        layer = image.pending[0]
        return requests[0], layer, Image.frombytes("RGBA", (layer.origin.width, layer.origin.height), layer.rgba)

    def test_round_balls_in_a_banner_selection_stay_round(self):
        selection = Rect(300, 1200, 5000, 500)
        request, layer, picture = self.run_job(KLEIN, selection)
        self.assertEqual((request.width, request.height), (4096, 1024))
        self.assertEqual(layer.origin, selection)
        self.assertEqual(layer.mask_kind, "selection")
        self.assertAlmostEqual(ball_shape(picture)[0], 1.0, delta=0.03)

    def test_a_tall_canvas_without_a_selection_is_filled_the_same_way(self):
        request, layer, picture = self.run_job(H3, None, canvas=(400, 4000))
        self.assertEqual((request.width, request.height), (1024, 4096))
        self.assertEqual(layer.origin, Rect(0, 0, 400, 4000))
        self.assertAlmostEqual(ball_shape(picture)[0], 1.0, delta=0.03)


def catalog_entry(ident, template, arch="flux"):
    return SimpleNamespace(id=ident, name=ident, template=template, arch=arch, capabilities=("txt2img",))


def server():
    app = Mock()
    app.settings = SimpleNamespace(remote_fibo=True, fibo_source="test", hidden_models=[], model_modes={})
    app.catalog = [catalog_entry(FLUX3_KLEIN_ID, "flux3_klein_edit"), catalog_entry(H3_IMAGE_ID, "h3_image_edit"),
                   catalog_entry(IDEOGRAM46_INT8_ID, "ideogram46_txt2img")]
    return app


class CardLineTests(unittest.TestCase):
    def test_each_server_model_says_it_crops_a_long_area_and_how(self):
        app = server()
        for model in (FLUX3_KLEIN_ID, H3_IMAGE_ID, IDEOGRAM46_INT8_ID, generate.AUTO, "active"):
            with self.subTest(model=model):
                balls = generate_size.crop_note(app, model, 5000, 500, prompt="a row of round red balls")
                self.assertEqual(balls, WIDE)
                self.assertEqual(generate_size.crop_note(app, model, 2000, 250), WIDE)
                self.assertEqual(generate_size.crop_note(app, model, 500, 5000), TALL)
        app.installed_models.assert_not_called()  # the inventory is not scanned again while the card refreshes

    def test_an_area_the_models_draw_has_no_line(self):
        app = server()
        for box in ((2000, 500), (500, 2000), (1920, 1080), (300, 200), (0, 500), (500, 0)):
            self.assertEqual(generate_size.crop_note(app, FLUX3_KLEIN_ID, *box), "", box)

    def test_the_card_inventory_is_used_as_the_size_preview_uses_it(self):
        app = server()
        app.catalog = ()  # an inventory still on its way: the rows' templates decide
        rows = {"painter": {"name": "Painter", "template": "qwen21_edit"}}
        self.assertEqual(generate_size.crop_note(app, "painter", 6000, 400, rows=rows), WIDE)
        self.assertEqual(generate_size.crop_note(app, "gone", 6000, 400, rows=rows), "")
        self.assertEqual(generate_size.crop_note(app, "painter", 6000, 400, rows={"painter": {"name": "Odd"}}), "")

    def test_cloud_models_and_checkpoints_have_no_line(self):
        app = server()
        for model in ("cloud:openai:gpt-image-2.5-flare", "cloud:openrouter:any/model"):
            self.assertEqual(generate_size.crop_note(app, model, 5000, 500), "")
        local = Mock()
        local.settings = SimpleNamespace(remote_fibo=False, fibo_source="", hidden_models=[], model_modes={})
        local.catalog = [catalog_entry("dreamshaper-8-inpainting", "sd15_inpaint", "sd15")]
        rows = {"dreamshaper-8-inpainting": {"name": "DreamShaper 8", "template": "sd15_inpaint"}}
        # A checkpoint draws the area in its own shape, so nothing is cropped worth saying.
        self.assertEqual(generate_size.crop_note(local, "dreamshaper-8-inpainting", 5000, 500, rows=rows), "")

    def test_references_that_no_model_takes_leave_the_line_out(self):
        app = server()
        self.assertEqual(generate_size.crop_note(app, generate.AUTO, 5000, 500, references=9), "")


try:
    import tkinter as tk
except ImportError:  # pragma: no cover - Tk is part of the runtime
    tk = None


@unittest.skipIf(tk is None, "Tk not installed")
class GenerateCardTests(unittest.TestCase):
    """The Canvas Generate card on a withdrawn Tk window, with a pretend editor."""

    def setUp(self):
        from roodini_photocraft import scale, ui
        from roodini_photocraft.bar import Bar
        from roodini_photocraft.engine_routes import EngineRoutes
        from roodini_photocraft.references import ReferenceImages
        from roodini_photocraft.service import TEXTURE_REMOVAL

        self.ui = ui
        self.addCleanup(self.free_widgets)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        prefs = '{"canvasEnabled":false,"collapsed":false,"canvasFolded":true}'
        (folder / "bar.json").write_text(prefs, encoding="utf-8")
        service = self.service = Mock()
        service.app.settings = Settings(remote_fibo=True, active_model="test")
        service.app.paths.config = folder / "roodini/config.json"
        service.app.source_label.return_value = "Studio"
        service.routes = EngineRoutes(service.app, folder)
        service.app_for.side_effect = service.routes.app_for
        service.engine = "ready"
        service.layers = []
        service.selection.grow_pixels = 6
        service.busy.return_value = False
        service.state.lock = threading.Lock()
        service.state.preview = None
        service.selection_preview.side_effect = ValueError("No preview for this test")
        service.state.snapshot.return_value = {"state": "idle", "variations": []}
        service.references = ReferenceImages()
        service.generate_references = ReferenceImages()
        service.reference_rows.side_effect = lambda mode="fill": (
            service.generate_references if mode == "generate" else service.references).rows()
        service.removal_advice.return_value = {
            "status": "ready", "method": TEXTURE_REMOVAL, "displayMethod": TEXTURE_REMOVAL,
            "key": "sel", "source": "test", "tip": "Repair the background.",
        }
        self.pc = {
            "connected": True, "document": {"name": "Banner.pcraft", "width": 6000, "height": 3000},
            "selection": [300, 1200, 5000, 500], "selectionKey": "sel", "documentKey": "doc",
        }
        watcher = Mock()
        watcher.snapshot.return_value = self.pc
        rows = [{"id": FLUX3_KLEIN_ID, "name": "FLUX 3 Klein", "template": "flux3_klein_edit", "installed": True,
                 "runnable": True}]
        refresher = Mock()
        refresher.get.return_value = {"comfy_ok": True, "models": {"fill": [], "remove": [],
                                                                   "txt2img": [(FLUX3_KLEIN_ID, "FLUX 3 Klein")]},
                                      "rows": rows, "active": "test", "source": "test"}
        native = tk.Tk

        def hidden(*a, **kw):
            try:
                w = native(*a, **kw)
            except tk.TclError as exc:
                raise unittest.SkipTest("Tk needs a display") from exc
            w.withdraw()
            self.addCleanup(self.dispose, w)
            return w

        def stub(*args, **kwargs):
            p = patch(*args, **kwargs)
            self.addCleanup(p.stop)
            return p.start()

        stub("tkinter.Tk", side_effect=hidden)
        stub("tkinter.Wm.deiconify")
        stub("roodini_photocraft.bar.Refresher", return_value=refresher)
        stub("roodini_photocraft.canvas_expand._thumbnail", side_effect=lambda _svc, _key, done: done(None))
        stub("roodini_photocraft.ui.message")
        stub("roodini_photocraft.canvas_bar.work_area", side_effect=lambda r: r)
        self.tether = stub("roodini_photocraft.tether.Tether").return_value
        self.tether.available, self.tether.hwnd = True, 123
        self.tether.attach.return_value = True
        self.tether.rect.return_value = (0, 0, 1920, 1080)
        with patch.object(scale, "screen_aware", return_value=False):  # sizes as at 100% on any screen: a Bar would make the process see a 125% screen's pixels
            self.bar = Bar(service, watcher, "", folder)
        self.canvas = self.bar.canvas_bars

    def free_widgets(self):
        for name in ("bar", "canvas", "service", "tether"):
            vars(self).pop(name, None)
        gc.collect()

    def dispose(self, root):
        root.update_idletasks()
        for job in root.tk.splitlist(root.tk.call("after", "info")):
            root.after_cancel(job)
        self.ui._cache.clear()
        self.ui.FONTS = None
        root.destroy()

    def labels(self, parent):
        for child in parent.winfo_children():
            if isinstance(child, tk.Label):
                yield child
            yield from self.labels(child)

    def line(self):
        """The crop line as the card shows it right below the size row, or None while it is hidden."""
        unit = next(label for label in self.labels(self.canvas.main.body) if label.cget("text") == "MP")
        sizing = unit.master  # the size row: ratio, megapixels and the size itself
        rows = sizing.master.pack_slaves()
        below = rows[rows.index(sizing) + 1]
        texts = [str(label.cget("text")) for label in self.labels(below)]
        if texts and texts[0].startswith("This area is very"):
            return " ".join(texts[0].split())
        return None

    def test_the_line_shows_only_while_the_area_is_longer_than_the_model_draws(self):
        ws = self.canvas
        ws.target = "auto"  # New layer was chosen: without a selection Generate makes a new image else
        ws.navigate("generate")
        ws.sync()
        self.assertEqual(self.line(), WIDE)
        self.bar.root.update_idletasks()
        self.assertLessEqual(ws.main.body.winfo_reqwidth(), 850)
        self.pc["selection"] = [300, 1200, 2000, 500]  # exactly 4:1: drawn as it is
        ws.sync()
        self.assertIsNone(self.line())
        self.pc["selection"] = [300, 100, 400, 2800]
        ws.sync()
        self.assertEqual(self.line(), TALL)
        self.pc["selection"] = None  # the whole canvas, which is 2:1
        ws.sync()
        self.assertIsNone(self.line())
        self.pc["document"] = {"name": "Banner.pcraft", "width": 6000, "height": 500}
        ws.sync()
        self.assertEqual(self.line(), WIDE)
        ws.target = "image"  # a new image takes a listed shape, at most 4:1
        ws.sync()
        self.assertIsNone(self.line())
        self.service.start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
