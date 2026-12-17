# SPDX-License-Identifier: Apache-2.0
"""Round 1 review fixes, routing. The Edit card names every provider an Automatic Edit of empty canvas may ask. A long
thin banner costs at most about twice the pixels it did. An editor that squashes a long box into its layer (the GIMP
plug-in) still gets the sizes of 0.44.3. A remote engine is used throughout, and nothing here reaches the network."""

import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

if __package__:
    from . import test_r1_money as money
else:
    import test_r1_money as money

from openfill_photocraft import canvas_cloud, cloud_jobs  # noqa: E402
from openfill_photocraft.bridge import PhotoCraftBridge  # noqa: E402
from openfill_photocraft.service import AUTO_EDIT  # noqa: E402

from openfill import workflow  # noqa: E402
from openfill.app import App  # noqa: E402
from openfill.backend import (  # noqa: E402
    FLUX3_KLEIN_EDIT_TEMPLATE,
    IDEOGRAM46_TEMPLATE,
    QWEN21_EDIT_TEMPLATE,
    GenerationResult,
    ModelSpec,
)
from openfill.config import Settings  # noqa: E402

REMOTE = "studio"
BEACH = "A sandy beach continues on."


class EmptyBorderLine(money.Studio):
    """An Automatic Edit whose selection reaches the canvas's rim may fill empty canvas. Magnific is asked only when the
    selection holds all of the empty canvas, which only the pixels tell, so the card names the providers for either
    case: it may name one the run does not ask, never leave one out."""

    asked = money.Prediction.asked
    said = money.Prediction.said

    def build(self, **kw):
        svc = super().build(**kw)
        self.app.settings = SimpleNamespace(remote_fibo=True, hidden_models=[], fibo_source=REMOTE)
        return svc

    def grown(self, size, kept, band):
        """A picture grown on the right and at the bottom: empty canvas outside ``kept``, and only ``band`` selected."""
        self.source = Image.new("RGBA", size)
        self.source.paste(Image.new("RGBA", (kept[2], kept[3]), "#b4b49c"), (0, 0))
        self.mask = Image.new("L", size)
        self.mask.paste(255, band)

    def edit(self, size, kept, band, prompt, providers):
        """What the card said before the run, and whom the run then asked."""
        self.build(automatic=True, providers=providers)
        self.grown(size, kept, band)
        said = self.said("edit", prompt, size=size)
        self.build(automatic=True, providers=providers)
        self.grown(size, kept, band)
        self.svc._outpaint.return_value = [self.local]
        asked = self.asked(lambda case: case.job("fill", dict(money.EDIT, prompt=prompt)))
        return said, asked

    def test_a_thin_band_names_the_provider_the_run_asks(self):
        """The review's case: 2400 x 1600 grown 10 px on the right and at the bottom, only the right band selected
        (0.42% of the picture, so no ordinary Edit is foreseen). Magnific may not expand it, so OpenAI is asked."""
        size = (2400, 1600)
        said, asked = self.edit(size, (0, 0, 2390, 1590), (2390, 0, 2400, 1600), BEACH, ("magnific", "openai"))
        self.assertEqual(asked, ["openai"])
        self.assertEqual(said, ("magnific", "openai"))
        pc = {"document": {"width": size[0], "height": size[1]}, "selection": [2390, 0, 10, 1600]}
        line = canvas_cloud.paid_line(money.fake_bar(self.svc.cloud, AUTO_EDIT), "fill", pc, prompt=BEACH, values={})
        self.assertEqual(line, "This may use Magnific or OpenAI (paid) and send the whole picture.")

    def test_a_band_large_enough_for_an_ordinary_edit_is_named_as_before(self):
        """Grown on two sides, one side's band selected (20% of the picture): the ordinary Edit was foreseen as well."""
        said, asked = self.edit(money.SIZE, (0, 0, 256, 224), (256, 0, 320, 256),
                                "A sandy beach continues to the right.", ("magnific", "openai"))
        self.assertEqual(asked, ["openai"])
        self.assertEqual(said, ("openai", "magnific"))

    def test_either_shape_is_named_from_the_settings_alone(self):
        def named(keys, prompt=BEACH, edge=True):
            # A band on the rim of a 2400 x 1600 picture, too small for an ordinary Edit.
            return cloud_jobs.automatic_providers(keys, "edit", prompt, (2400, 1600), share=0.004, edge=edge)

        self.assertEqual(named(("magnific", "openai")), ("magnific", "openai"))
        self.assertEqual(named(("magnific", "fal")), ("magnific", "fal"))
        # Magnific alone is named, though a selection without all of the empty canvas then stays on this computer.
        self.assertEqual(named(("magnific",)), ("magnific",))
        self.assertEqual(named(("openai",)), ("openai",))
        # An adviser gets the words first and may pick any renderer, of either shape.
        self.assertEqual(named(("anthropic", "magnific", "openai")), ("anthropic", "magnific", "openai"))
        # Words that only ask for more canvas go to no adviser. Away from the rim there is no empty canvas to fill.
        self.assertEqual(named(("anthropic", "magnific", "openai"), prompt="extend the picture"),
                         ("magnific", "openai"))
        self.assertEqual(named(("magnific", "openai"), edge=False), ())


def spec(template):
    return ModelSpec(arch="x", template=template, unet="model.safetensors", clip1="encoder.safetensors",
                     vae="vae.safetensors")


KLEIN, IDEOGRAM, QWEN = spec(FLUX3_KLEIN_EDIT_TEMPLATE), spec(IDEOGRAM46_TEMPLATE), spec(QWEN21_EDIT_TEMPLATE)
# Areas longer than 4:1, wide and tall: thin strips, banners and a few that are only long. The review's are among them.
LONG = [(4096, 256), (256, 4096), (3000, 200), (200, 3000), (6000, 400), (5000, 500), (4096, 64), (8000, 8),
        (16384, 64), (2001, 500), (12000, 1000), (4096, 512)]


def pixels(size):
    return size[0] * size[1]


class BannerCost(unittest.TestCase):
    """A box longer than 4:1 is drawn as the 4:1 box that covers it, then cropped. A thin banner keeps little of that
    picture, so it is drawn at no more than twice the pixels of the picture 0.44.3 squashed into it (TXT2IMG_CROP_COST;
    sides rounded to the model's step), and the part it keeps is still at least as sharp along its length."""

    def test_a_long_area_costs_at_most_twice_the_pixels_it_did(self):
        for model in (KLEIN, IDEOGRAM, QWEN):
            for box in LONG:
                with self.subTest(model=model.template, box=box):
                    before = workflow.txt2img_size(model, *box)  # uncropped: 0.44.3, and the GIMP plug-in today
                    now = workflow.txt2img_size(model, *box, crop=True)
                    self.assertLessEqual(pixels(now), 2 * pixels(before) * 1.05)
                    self.assertGreaterEqual(max(now), max(before))
                    self.assertAlmostEqual(max(now) / min(now), workflow.TXT2IMG_MAX_RATIO, delta=0.1)
                    self.assertEqual(now[0] > now[1], box[0] > box[1])

    def test_the_reviews_banners(self):
        """FLUX 3 Klein and Ideogram 4.6 drew a 4096 x 256 banner at 4096 x 1024, four times the 2048 x 512 of 0.44.3,
        and FLUX 3 Klein drew 3000 x 200 at 3008 x 752, 2.16 times."""
        self.assertEqual(workflow.txt2img_size(KLEIN, 4096, 256), (2048, 512))
        self.assertEqual(workflow.txt2img_size(KLEIN, 4096, 256, crop=True), (2896, 720))
        self.assertEqual(workflow.txt2img_size(KLEIN, 256, 4096, crop=True), (720, 2896))
        self.assertEqual(workflow.txt2img_size(IDEOGRAM, 4096, 256, crop=True), (2912, 736))
        self.assertEqual(workflow.txt2img_size(KLEIN, 3000, 200, crop=True), (2896, 720))
        # Qwen's largest picture is less than twice its least, so it draws banners as round 1 made it.
        self.assertEqual(workflow.txt2img_size(QWEN, 4096, 256, crop=True), (2656, 672))
        # A long area that is not so thin still gets the largest picture the model draws.
        self.assertEqual(workflow.txt2img_size(KLEIN, 5000, 500, crop=True), (4096, 1024))
        self.assertEqual(workflow.txt2img_size(KLEIN, 4096, 512, crop=True), (4096, 1024))


class Runner:
    def __init__(self, *args, **kwargs):
        pass

    def run(self, job):
        return job(None, None, None)

    def done(self, message):
        pass

    def fail(self, error):
        pass


class SquashingEditor:
    """The calls App.text_to_image makes of the GIMP plug-in's gimp_io for Text to Image. It has no crops_long_boxes
    and scales the picture to the layer (layer.scale), so a long picture is squashed there."""

    def __init__(self):
        self.made = []

    def is_indexed(self, image):
        return False

    def selection_rect(self, image):
        return None

    def insert_results(self, image, images, origin, name, feather, temp, use_selection_mask=True,
                       scale_to_origin=False):
        self.made.append(("layer", (origin.width, origin.height)))

    def new_image_from_pngs(self, images, name, temp):
        self.made.append(("image", None))


class CroppingEditor(SquashingEditor):
    crops_long_boxes = True  # as PhotoCraft's bridge says


class EditorsThatSquash(unittest.TestCase):
    """The gate on the crop, through App.text_to_image: an editor without crops_long_boxes gets 0.44.3's 4:1 picture for
    a long box, so the GIMP plug-in costs what it did. One that crops gets the cover."""

    def drawn(self, editor, box, target):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        app = App.__new__(App)
        app.settings = Settings(remote_fibo=True, fibo_source=REMOTE)
        app.io, app.runner_cls, app.interactive = editor, Runner, False
        app.log, app.server = Mock(), Mock()
        app.paths = SimpleNamespace(temp=Path(folder.name))
        entry = SimpleNamespace(id="m", name="FLUX 3 Klein", capabilities=("txt2img",))
        app.resolve_model = Mock(return_value=(entry, KLEIN))
        asked = []

        def txt2img(request, progress, preview, cancel):
            asked.append((request.width, request.height))
            out = io.BytesIO()
            Image.new("RGB", (request.width, request.height), "white").save(out, "PNG")
            return GenerationResult([out.getvalue()], 7, {})

        app.backend = lambda progress=None, cancel=None: SimpleNamespace(txt2img=txt2img)
        image = object() if target == "layer" else None
        app.text_to_image(image, "a row of round red balls", "", box[0], box[1], 1, 7, "m", target)
        self.assertEqual(len(asked), 1)
        return asked[0]

    def test_the_gimp_plugin_draws_what_it_did(self):
        for target in ("layer", "image"):
            for box, before in (((4096, 256), (2048, 512)), ((4096, 64), (2048, 512)), ((5000, 500), (3168, 784))):
                with self.subTest(target=target, box=box):
                    editor = SquashingEditor()
                    self.assertEqual(self.drawn(editor, box, target), before)
                    self.assertEqual([kind for kind, _ in editor.made], [target])

    def test_an_editor_that_crops_gets_the_cover(self):
        self.assertIs(PhotoCraftBridge.crops_long_boxes, True)
        for box in ((4096, 256), (5000, 500), (2000, 500)):
            with self.subTest(box=box):
                self.assertEqual(self.drawn(CroppingEditor(), box, "layer"),
                                 workflow.txt2img_size(KLEIN, *box, crop=True))


if __name__ == "__main__":
    unittest.main()
