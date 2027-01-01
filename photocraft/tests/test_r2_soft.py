# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 2, #18: say when a result will be soft.

A model draws at its own working size (about a megapixel for FIBO and Qwen, four for FLUX 3 and H3), and a crop larger
than that comes back enlarged and soft. The cards now say so before the run (under 70% of the picture's resolution),
each result shows its figure (under 85%), and Expand paints a deep band in the parts that keep the most detail instead
of one enlarged piece. No engine, no network, no PhotoCraft: stand-ins, and withdrawn Tk windows over the Canvas tests'
mock editor. The engine is a remote computer called "studio" here."""

import itertools
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import key_ring  # noqa: E402, F401  (no test asks for real keys)
import test_outpaint as op  # noqa: E402  (its outpaint stand-ins, and through it the removal plan's job harness)
from PIL import Image, ImageDraw  # noqa: E402
from roodini_photocraft import generate_size, outpaint, sharpness  # noqa: E402
from roodini_photocraft.bridge import PCLayer, PhotoCraftBridge  # noqa: E402
from roodini_photocraft.edit_plan import AUTO_EDIT  # noqa: E402

from roodini import geometry, workflow  # noqa: E402
from roodini.app import App  # noqa: E402
from roodini.backend import (  # noqa: E402
    FLUX3_KLEIN_EDIT_TEMPLATE,
    H3_IMAGE_EDIT_TEMPLATE,
    MOSS_ANYPAINT_TEMPLATE,
    QWEN21_EDIT_TEMPLATE,
    GenerationResult,
    ModelSpec,
)
from roodini.config import Settings  # noqa: E402
from roodini.geometry import Rect  # noqa: E402
from roodini.remote_models import FLUX3_KLEIN_ID, H3_IMAGE_ID, QWEN21_LIGHTNING_ID, TURBO_ID  # noqa: E402
from roodini.sources import Source  # noqa: E402

plan_harness = op.plan

try:
    import tkinter as tk
except ImportError:  # the pure tests still run
    tk = None

FIBO = outpaint.working(TURBO_ID)   # FIBO's own working size for a crop
MP = outpaint.ONE_MEGAPIXEL


def entry(ident, template, arch, capabilities=("fill", "edit", "remove")):
    return SimpleNamespace(id=ident, name=ident, template=template, arch=arch, capabilities=capabilities)


QWEN = entry(QWEN21_LIGHTNING_ID, QWEN21_EDIT_TEMPLATE, "qwen_image")
TURBO = entry(TURBO_ID, "fibo2_edit", "fibo2")
H3 = entry(H3_IMAGE_ID, H3_IMAGE_EDIT_TEMPLATE, "h3_image", ("fill", "edit", "remove", "txt2img"))
FLUX3 = entry(FLUX3_KLEIN_ID, FLUX3_KLEIN_EDIT_TEMPLATE, "flux3_klein", ("fill", "edit", "remove", "txt2img"))
SDXL_PAINTER = entry("an-sd15-painter", "sd15_inpaint", "sd15", ("fill",))


def engine(*entries, remote=True, **settings):
    """An engine's App as the cards read it: its settings and its inventory in memory."""
    app = SimpleNamespace(settings=Settings(remote_fibo=remote, fibo_source="studio", **settings),
                          catalog=list(entries))
    app.profile_for = lambda spec: App.profile_for(app, spec)
    return app


PICTURE = {"name": "Lake.pcraft", "width": 4096, "height": 4096}
ARTIST_BOX = (1578, 1689, 940, 718)   # the artist's 940 x 718 marquee on a 4096 x 4096 picture
EDIT_58 = "This area will be drawn at 58%. Select a smaller area for more detail."
WHOLE_50 = "The whole picture will be drawn at 50%. A smaller area comes out sharper."
ENLARGED = "A result drawn below 100% is enlarged to fit and looks blurry at 100% zoom."
SMALLER = " Select a smaller area for more detail."  # the cards' hint (howto, "card.soft") goes on so


def snapshot(selection, document=PICTURE):
    return {"connected": True, "document": dict(document), "selection": list(selection) if selection else None,
            "documentKey": "doc", "selectionKey": "sel" if selection else ""}


def frame(size, margins):
    """canvas_work.render's frame: an opaque picture of ``size`` with ``margins`` of nothing around it, all selected."""
    width, height = size
    left, top, right, bottom = margins
    picture = Image.new("RGBA", size, (120, 130, 140, 255))
    draw = ImageDraw.Draw(picture)
    for x in range(0, width, 12):
        draw.line((x, 0, x, height), fill=(90, 100, 110, 255))
    full = Image.new("RGBA", (width + left + right, height + top + bottom))
    full.paste(picture, (left, top))
    chosen = Image.new("L", full.size, 255)
    chosen.paste(0, (left, top, left + width, top + height))
    return full, chosen


def split_scales(found, band, megapixel=MP, sized=FIBO):
    """Each split of ``band`` into n parts (n from 2) as plan builds it, by its coarsest part; and one piece's scale."""
    width, height = found.size
    reach = outpaint._reach(band.depth)
    across = width if band.upright else height
    beside = max(outpaint.BESIDE[0], min(outpaint.BESIDE[1], round(outpaint.RATIO * band.depth)))
    deep = min(across, band.depth + reach + beside)
    start, end = (band.box[1], band.box[3]) if band.upright else (band.box[0], band.box[2])
    length = end - start

    def scale(along):
        return (outpaint._scale(deep, along, megapixel, sized) if band.upright
                else outpaint._scale(along, deep, megapixel, sized))

    splits = {}
    for count in range(2, length // outpaint.SHORTEST + 1):
        step = -(-length // count)
        alongs = []
        for index in range(count):
            first, last = start + index * step, min(end, start + (index + 1) * step)
            alongs.append(last - (max(start, first - outpaint.LAP) if index else first))
        splits[count] = min(scale(along) for along in alongs)
    return splits, scale(length)


def inside(part, band):
    return (band.box[0] <= part.box[0] and band.box[1] <= part.box[1] and part.box[2] <= band.box[2]
            and part.box[3] <= band.box[3])


class PlannerTests(unittest.TestCase):
    """A band too deep for any split to reach MIN_SCALE is painted in the fewest parts within NEAR of the sharpest
    split, not in one enlarged piece (outpaint._band_parts)."""

    def plan(self, size, margins, model=TURBO_ID):
        return outpaint.plan(outpaint.framed(size, margins), outpaint.megapixels(model), sized=outpaint.working(model))

    def test_eight_more_pixels_no_longer_halve_the_detail(self):
        # 3000 x 2000 grown on the right: 1,200 px was 6 parts at 0.90 and 1,208 px one piece at 0.46.
        lows = []
        for margin in range(1000, 2001, 8):
            parts = self.plan((3000, 2000), (0, 0, margin, 0))
            lows.append((margin, min(part.scale for part in parts)))
        steps = [abs(a[1] - b[1]) for a, b in itertools.pairwise(lows)]
        self.assertLessEqual(max(steps), 0.12, max(zip(steps, lows[1:], strict=True)))
        self.assertGreaterEqual(min(low for _margin, low in lows), 0.75)
        before = self.plan((3000, 2000), (0, 0, 1200, 0))
        self.assertEqual(len(before), 6)
        self.assertGreaterEqual(min(part.scale for part in before), outpaint.MIN_SCALE)   # as it was
        after = self.plan((3000, 2000), (0, 0, 1208, 0))
        self.assertEqual(len(after), 5)
        self.assertGreaterEqual(min(part.scale for part in after), 0.87)

    def test_the_fewest_parts_near_the_best(self):
        found = outpaint.framed((3000, 2000), (0, 0, 1208, 0))
        (band,) = found.bands
        parts = outpaint.plan(found, MP, sized=FIBO)
        splits, whole = split_scales(found, band)
        best = max(splits.values())
        self.assertLess(best, outpaint.MIN_SCALE)               # no split is sharp enough
        self.assertGreater(best, min(part.scale for part in parts))   # a finer split is a little sharper...
        self.assertGreaterEqual(min(part.scale for part in parts), best - outpaint.NEAR)   # ...but within NEAR
        self.assertEqual(min(part.scale for part in parts), splits[len(parts)])
        for fewer in range(2, len(parts)):   # and no fewer parts come that close
            self.assertTrue(splits[fewer] <= whole or splits[fewer] < best - outpaint.NEAR, fewer)
        for before, part in itertools.pairwise(parts):
            self.assertEqual(part.box[1], before.box[3])   # no gap and no part painted twice
        self.assertEqual((parts[0].box[1], parts[-1].box[3]), (0, 2000))
        # A band shorter than two parts stays one piece, however deep.
        (single,) = self.plan((1000, 500), (0, 0, 4096, 0))
        self.assertLess(single.scale, outpaint.MIN_SCALE)

    def test_bands_on_every_side_each_get_their_own_split(self):
        found = outpaint.framed((3000, 2000), (2048, 2048, 2048, 2048))
        parts = outpaint.plan(found, MP, sized=FIBO)
        for band in found.bands:
            mine = [part for part in parts if inside(part, band)]
            splits, whole = split_scales(found, band)
            best = max(splits.values())
            self.assertGreaterEqual(min(part.scale for part in mine), best - outpaint.NEAR, band.side)
            self.assertGreater(min(part.scale for part in mine), whole, band.side)
        self.assertGreater(min(part.scale for part in parts), 0.75)   # one enlarged piece a side was 0.23

    def test_framed_matches_find(self):
        for size, margins in (((640, 480), (0, 0, 200, 0)), ((640, 480), (0, 120, 200, 0)),
                              ((640, 480), (96, 64, 200, 40)), ((300, 900), (16, 0, 0, 8))):
            with self.subTest(size=size, margins=margins):
                self.assertEqual(outpaint.framed(size, margins), outpaint.find(*frame(size, margins)))
        self.assertIsNone(outpaint.framed((640, 480), (0, 0, 7, 0)))   # thinner than a band: no outpaint
        self.assertIsNone(outpaint.framed((640, 480), (0, 0, 0, 0)))


class FigureTests(unittest.TestCase):
    """One source for the numbers and the words (sharpness)."""

    def test_figures_round_and_show_under_85(self):
        for drawn, shown in ((0.845, "84%"), (0.58, "58%"), (0.004, "1%"), (0.85, ""), (0.849, ""), (1.4, ""),
                             (None, ""), (True, ""), (float("nan"), ""), (0, ""), ("0.5", "")):
            with self.subTest(drawn=drawn):
                self.assertEqual(sharpness.figure(drawn), shown)
        self.assertEqual(sharpness.caption("Qwen", 0.58), "Qwen · blurry")
        self.assertEqual(sharpness.caption("Wide · FIBO Turbo", 0.79), "Wide · FIBO Turbo · a bit blurry")
        self.assertEqual(sharpness.caption("Qwen", 0.9), "Qwen")
        self.assertEqual(sharpness.caption("Qwen", None), "Qwen")

    def test_a_word_stands_where_the_figure_would(self):
        """0.57: "40%" was taken for how far it is, for a mark, or for how sure the AI is. The figure is in the hint."""
        for drawn, word in ((0.845, "a bit blurry"), (0.70, "a bit blurry"), (0.69, "blurry"), (0.17, "blurry"), (0.85, ""), (1.4, ""),
                            (None, ""), (True, ""), ("0.5", "")):
            with self.subTest(drawn=drawn):
                self.assertEqual((sharpness.word(drawn), bool(sharpness.figure(drawn))), (word, bool(word)))

    def test_the_measured_share_or_the_box(self):
        picture = (1000, 1000)
        self.assertAlmostEqual(sharpness.share_of("33.3%", (0, 0, 10, 10), picture), 0.333)
        self.assertAlmostEqual(sharpness.share_of("<0.1%", (0, 0, 10, 10), picture), 0.001)
        self.assertAlmostEqual(sharpness.share_of(">99.9%", (0, 0, 10, 10), picture), 0.999)
        self.assertAlmostEqual(sharpness.share_of("", (0, 0, 500, 400), picture), 0.2)

    def test_the_words(self):
        self.assertEqual(sharpness.generate_line(0.4187),
                         "This picture will be drawn at 42% and enlarged to fit. A smaller area comes out sharper.")
        self.assertEqual(sharpness.generate_line(0.75), "")
        self.assertEqual(sharpness.expand_line(0.679),
                         "The new area will be drawn at 68%. Expand in two smaller steps for more detail.")
        self.assertEqual(sharpness.expand_line(0.877), "")
        self.assertEqual(sharpness.expand_line(None), "")
        self.assertEqual(sharpness.expand_notice(0.571),
                         "The new area is deep, so it was drawn at 57%. Add the space in two smaller steps for more "
                         "detail.")


class Runner:
    def __init__(self, *args, **kwargs):
        pass

    def run(self, fn):
        return fn(None, None, None)

    def done(self, message):
        pass

    def fail(self, error):
        pass

    def next_round(self):
        pass


def fill(model, picture, selection, io=None, job=None, entry_=None, remove=False, **settings):
    """App.generative_fill (on a shared engine unless ``settings`` say otherwise) with an editor stand-in, the job
    choosing ``job`` as Automatic's steps do: (app, request, crop, layers)."""
    app = App.__new__(App)
    values = dict(remote_fibo=True, fibo_boundary_match=False, auto_feather=False, rank_variations=False,
                  seam_correction=False, grain_match=False)
    values.update(settings)
    app.settings = Settings(**values)
    app.io = io or Mock()
    app.io.image_rect.return_value = Rect(0, 0, *picture)
    app.io.selection_rect.return_value = Rect(*selection)
    app.io.export_region.side_effect = lambda _image, rect: (b"image", b"")
    # A removal checks that some background is left outside the selection: the mask's own bytes, all clear here.
    app.io.export_selection_mask.side_effect = lambda _image, rect: (b"mask", bytes(rect.area) if remove else b"")
    app.io.prepare_edit_mask = None  # the border of an edit is not what is looked at here (test_v57_reach)
    if remove:
        app.io.prepare_removal_mask.side_effect = lambda _size, pixels, **_place: pixels
    layers = [Mock(name="result")]
    app.io.insert_results.return_value = layers
    app._check_image = Mock()
    app.resolve_model = Mock(return_value=(entry_, model))
    app.log, app.server = Mock(), Mock()
    app.paths = SimpleNamespace(temp=Path("unused"))
    app.runner_cls, app.interactive = Runner, False
    backend = Mock()
    backend.inpaint.return_value = GenerationResult([], 123)
    app.backend = Mock(return_value=backend)
    app._after_generation, app._debug_dump = Mock(), Mock()
    with app.choosing(**(job or {})):
        returned = app.generative_fill(object(), "Make the shirt green", "", 1, None, 123, "active", remove=remove)
    return app, backend.inpaint.call_args.args[0], app.io.export_region.call_args.args[1], returned


class EditFigureTests(unittest.TestCase):
    """The Edit card's figure follows App.generative_fill exactly, and the engine tells each result its own."""

    SPECS = {
        "fibo": ModelSpec(arch="fibo2", template="fibo2_edit", unet="fibo2_edit_turbo_nvfp4.safetensors"),
        "qwen": ModelSpec(arch="qwen_image", template=QWEN21_EDIT_TEMPLATE, unet="qwen.safetensors"),
        "h3": ModelSpec(arch="h3_image", template=H3_IMAGE_EDIT_TEMPLATE),
        "flux3": ModelSpec(arch="flux3_klein", template=FLUX3_KLEIN_EDIT_TEMPLATE),
        "moss": ModelSpec(arch="moss_image", template=MOSS_ANYPAINT_TEMPLATE),
        "sdxl": ModelSpec(arch="sdxl", template="sdxl_edit"),
    }

    def test_the_figure_is_the_one_generative_fill_draws_at(self):
        cases = (((4096, 4096), ARTIST_BOX), ((4096, 4096), (0, 0, 4096, 4096)), ((3376, 1440), (3100, 0, 276, 1440)),
                 ((6000, 4000), (500, 300, 300, 200)), ((2400, 1600), (100, 1200, 2000, 300)),
                 ((1000, 800), (400, 300, 100, 80)))
        settings = (("fibo", {"fibo_context_mode": "local", "fibo_context_percent": 100.0}, 1.0, False, None),
                    ("fibo", {"fibo_context_mode": "full"}, 1.0, True, None),
                    ("fibo", {"fibo_context_mode": "local", "fibo_context_percent": 25.0}, 0.25, False, None),
                    ("qwen", {}, 0.5, False, None), ("qwen", {}, 0.2, False, 0.2), ("h3", {}, 0.5, False, None),
                    ("flux3", {}, 0.5, False, None), ("moss", {}, 0.5, False, None), ("sdxl", {}, 0.5, False, None))
        compared = 0
        for picture, selection in cases:
            for name, saved, padding, full, chosen in settings:
                with self.subTest(picture=picture, selection=selection, model=name, saved=saved, padding=padding):
                    spec = self.SPECS[name]
                    job = {} if chosen is None else {"context_padding": chosen}   # Qwen's tight crop round a box
                    app, request, crop, layers = fill(spec, picture, selection, job=job, **saved)
                    told = app.io.drawn_at.call_args_list
                    self.assertEqual(len(told), 1)                   # once, for the results it returns
                    self.assertIs(told[0].args[0], layers)
                    predicted = sharpness.edit_size(spec.effective_template, picture, selection, padding,
                                                    profile=App.profile_for(app, spec), full=full)
                    self.assertEqual(predicted[0], crop)
                    self.assertEqual((request.width, request.height), crop.size)
                    self.assertAlmostEqual(predicted[1], told[0].args[1], places=9)
                    compared += 1
        self.assertEqual(compared, 54)

    def test_the_artists_numbers(self):
        app = engine(QWEN, TURBO, H3)
        self.assertEqual(sharpness.line_for(app, snapshot(ARTIST_BOX), AUTO_EDIT),
                         (EDIT_58, f"Qwen 58% · FIBO Preserve 25% · FIBO Replace 36%. {ENLARGED}"))
        whole = sharpness.line_for(app, snapshot((0, 0, 4096, 4096)), AUTO_EDIT, "100.0%")
        self.assertEqual(whole, (WHOLE_50, f"Qwen 25% · H3 50%. {ENLARGED}"))
        # The sharpest result decides: a small area on the large picture is drawn at its own pixels by Qwen, while
        # FIBO Preserve, which sees the whole picture, is at 25% there whatever is selected.
        self.assertEqual(sharpness.line_for(app, snapshot((300, 300, 300, 200)), AUTO_EDIT), ("", ""))
        # On a picture whose H3 crop is drawn near its own pixels, nothing is said.
        wide = {"name": "Wide.png", "width": 3376, "height": 1440}
        self.assertEqual(sharpness.line_for(app, snapshot((0, 0, 3376, 1440), wide), AUTO_EDIT, "100.0%"), ("", ""))

    def test_a_model_picked_by_hand(self):
        self.assertEqual(sharpness.line_for(engine(QWEN, TURBO), snapshot(ARTIST_BOX), QWEN21_LIGHTNING_ID),
                         (EDIT_58, ENLARGED))
        replace = sharpness.line_for(engine(QWEN, TURBO), snapshot(ARTIST_BOX), TURBO_ID)
        self.assertEqual(replace, ("This area will be drawn at 36%. Select a smaller area for more detail.", ENLARGED))
        full = sharpness.line_for(engine(QWEN, TURBO, fibo_context_mode="full"), snapshot(ARTIST_BOX), TURBO_ID)
        self.assertEqual(full[0], "This area will be drawn at 25%. Select a smaller area for more detail.")
        # The engine's active model, where none is picked.
        self.assertEqual(sharpness.line_for(engine(QWEN, TURBO), snapshot(ARTIST_BOX), "active", "",
                                            QWEN21_LIGHTNING_ID)[0], EDIT_58)
        # Automatic with FIBO alone: its two modes, the sharper one counts.
        alone = sharpness.line_for(engine(TURBO), snapshot(ARTIST_BOX), AUTO_EDIT)
        self.assertEqual(alone, ("This area will be drawn at 36%. Select a smaller area for more detail.",
                                 f"FIBO Preserve 25% · FIBO Replace 36%. {ENLARGED}"))

    def test_nothing_is_said_where_it_cannot_be_told(self):
        app, pc = engine(QWEN, TURBO), snapshot(ARTIST_BOX)
        managed = engine(QWEN, TURBO, remote=False)
        mock = engine(QWEN, TURBO)
        mock.catalog = Mock()   # an inventory that is not a list: never iterated, never refreshed
        for name, args in (("the managed engine", (managed, pc, AUTO_EDIT)),
                           ("a cloud model", (app, pc, "cloud:fal:fal-ai/flux-pro/v1/fill")),
                           ("no picture", (app, {"connected": True, "document": None}, AUTO_EDIT)),
                           ("no selection", (app, snapshot(None), AUTO_EDIT)),
                           ("an inventory not yet read", (mock, pc, AUTO_EDIT)),
                           ("a model of unknown size", (engine(QWEN, SDXL_PAINTER), pc, SDXL_PAINTER.id)),
                           ("a model not shown", (engine(QWEN, TURBO, hidden_models=[QWEN.id]), pc, QWEN.id))):
            with self.subTest(name):
                self.assertEqual(sharpness.line_for(*args), ("", ""))

    def test_automatics_edits_are_listed_in_the_order_it_makes_them(self):
        swap = sharpness.line_for(engine(QWEN, TURBO), snapshot(ARTIST_BOX), AUTO_EDIT, prompt="Replace the boat with "
                                  "a swan.")
        self.assertEqual(swap, (EDIT_58, f"FIBO Replace 36% · Qwen 58% · FIBO Preserve 25%. {ENLARGED}"))

    def test_expand_runs_with_fibo_then_flux_3_as_shown(self):
        self.assertEqual(sharpness.outpaint_model(engine(QWEN, FLUX3, TURBO)), TURBO_ID)
        self.assertEqual(sharpness.outpaint_model(engine(QWEN, FLUX3, TURBO, hidden_models=[TURBO_ID])), FLUX3_KLEIN_ID)
        self.assertIsNone(sharpness.outpaint_model(engine(QWEN)))
        self.assertIsNone(sharpness.outpaint_model(engine(QWEN, TURBO, remote=False)))

    def test_what_an_expand_will_be_drawn_at(self):
        self.assertEqual(sharpness.expand_line(sharpness.expand_scale((3000, 2000), (0, 0, 3000, 0), TURBO_ID)),
                         "The new area will be drawn at 68%. Expand in two smaller steps for more detail.")
        self.assertEqual(sharpness.expand_line(sharpness.expand_scale((3000, 2000), (0, 0, 1208, 0), TURBO_ID)), "")
        self.assertEqual(sharpness.expand_line(sharpness.expand_scale((1000, 1000), (0, 0, 4096, 0), TURBO_ID)),
                         "The new area will be drawn at 57%. Expand in two smaller steps for more detail.")
        self.assertIsNone(sharpness.expand_scale((1000, 1000), (0, 0, 4, 0), TURBO_ID))


class EngineTellsTests(unittest.TestCase):
    """App tells an editor that shows it what its results were drawn at (``drawn_at``); GIMP's io has no such method."""

    def test_an_editor_without_the_hook_is_left_alone(self):
        io = Mock(spec=["image_rect", "selection_rect", "export_region", "export_selection_mask", "insert_results"])
        _app, _request, _crop, layers = fill(EditFigureTests.SPECS["qwen"], (4096, 4096), ARTIST_BOX, io=io)
        self.assertEqual(len(layers), 1)
        self.assertFalse(hasattr(io, "drawn_at"))

    def test_a_removal_reports_its_figure_too(self):
        # Remove uses the same review card. LaMa on the shared engine works its crop at 1536 px at most.
        lama = ModelSpec(arch="inpaint_model", template="lama_rmbg")
        method = SimpleNamespace(id="lama-rmbg", name="LaMa", capabilities=("remove",))
        app, _request, crop, layers = fill(lama, (4000, 3000), (1250, 1000, 1500, 1000), entry_=method, remove=True)
        app.io.drawn_at.assert_called_once_with(layers, min(1.0, 1536 / max(crop.size)))
        self.assertEqual(sharpness.figure(app.io.drawn_at.call_args.args[1]), "51%")

    def test_tiles_and_a_refine_pass_report_the_detail_they_draw(self):
        model = ModelSpec(arch="sd15", template="sd15_inpaint")
        work = geometry.WorkingSize(512, 512, 0.5)
        tile = geometry.Tile(Rect(0, 0, 512, 512), 384, 384)
        for plan, expected in ((geometry.FillPlan(Rect(0, 0, 1024, 1024), work), 0.5),
                               (geometry.FillPlan(Rect(0, 0, 1024, 1024), work, (tile,), 0.6), 0.6),
                               (geometry.FillPlan(Rect(0, 0, 1024, 1024), work, (tile,), 0.6, (tile,)), 1.0)):
            with self.subTest(expected=expected), patch.object(geometry, "plan_fill", return_value=plan):
                app, _request, _crop, layers = fill(model, (1024, 1024), (100, 100, 800, 800), remote_fibo=False)
                app.io.drawn_at.assert_called_once_with(layers, expected)

    def test_a_local_expand_round_reports_its_detail_windows(self):
        for detail, expected in ((False, None), (True, 1.0)):
            with self.subTest(detail=detail):
                app = App.__new__(App)
                app.settings = Settings(remote_fibo=False, expand_detail=detail, seam_correction=False)
                app.io = Mock()
                app.io.export_region.return_value = (b"image", b"")
                app.io.mask_png_from_bytes.return_value = b"mask"
                layers = [Mock(name="result")]
                app.io.insert_results.return_value = layers
                backend = Mock()
                backend.outpaint.return_value = GenerationResult([b""], 7)
                app.backend = Mock(return_value=backend)
                app.server, app.log, app._after_generation = Mock(), Mock(), Mock()
                app.paths = SimpleNamespace(temp=Path("unused"))
                image = Mock()
                image.get_width.return_value, image.get_height.return_value = 1000, 1000
                model = ModelSpec(arch="sdxl", template="sdxl_fooocus")
                app._expand_round(image, "hills", "", (0, 0, 2000, 0), (0, 0, 0, 0), 1, 7, None, model, Runner(),
                                  Mock())
                (call,) = app.io.drawn_at.call_args_list
                self.assertIs(call.args[0], layers)
                if expected is None:
                    request = backend.outpaint.call_args.args[0]
                    self.assertAlmostEqual(call.args[1], min(1.0, request.work_width / request.width))
                    self.assertLess(call.args[1], 0.95)
                else:
                    self.assertEqual(call.args[1], expected)


class LayerTests(unittest.TestCase):
    def test_a_layer_knows_what_it_was_drawn_at_once_told(self):
        layer = PCLayer(None, "Generative Fill", Rect(0, 0, 4, 4), bytes(64))
        self.assertIsNone(layer.drawn)
        other = SimpleNamespace(drawn="untouched")
        PhotoCraftBridge.drawn_at([layer, other], 0.57834)
        self.assertEqual((layer.drawn, other.drawn), (0.57834, "untouched"))
        # A merged outpaint result is built with twelve fields, as before; its figure is set beside it (Service).
        merged = PCLayer(None, "n", Rect(0, 0, 1, 1), bytes(4), None, True, "pixels", 0, 0.0, bytes(1), None,
                         "FIBO Turbo")
        self.assertEqual((merged.label, merged.drawn), ("FIBO Turbo", None))


class TellingApp(op.FakeApp):
    """op.FakeApp whose parts say what they were drawn at, as App.generative_fill tells the bridge."""

    def generative_fill(self, image, prompt, negative, variations, strength, seed, how, remove=False):
        layers = super().generative_fill(image, prompt, negative, variations, strength, seed, how, remove)
        for layer in layers:
            layer.drawn = 0.5 + 0.01 * len(self.seen)
        return layers


class OutpaintResultTests(unittest.TestCase):
    """Every result of an Edit of empty canvas or an Expand carries the figure it was drawn at."""

    def outpaint(self, app, canvas, variations=1):
        svc, image = op.service(app, *canvas)
        return svc, image, svc._outpaint(image, app, {"prompt": "outpaint"}, 7, variations, AUTO_EDIT)

    def test_each_result_carries_what_it_was_drawn_at(self):
        canvas = frame((1000, 1000), (0, 0, 4096, 0))
        parts = outpaint.plan(outpaint.find(*canvas), MP, sized=FIBO)
        svc, _image, layers = self.outpaint(op.FakeApp(), canvas)
        self.assertEqual(len(parts), 3)
        self.assertEqual([layer.drawn for layer in layers], [min(part.scale for part in parts)])   # the plan's
        self.assertEqual(sharpness.figure(layers[0].drawn), "57%")
        self.assertIn("The new area is deep, so it was drawn at 57%. Add the space in two smaller steps for more "
                      "detail.", svc.state.notices[0])
        told = TellingApp()
        svc, _image, layers = self.outpaint(told, canvas)
        self.assertEqual([layer.drawn for layer in layers], [0.51])   # the coarsest part, as the engine said it
        self.assertEqual(sharpness.figure(layers[0].drawn), "51%")

    def test_cancel_stops_between_parts(self):
        from roodini.backend import GenerationCancelled

        canvas = frame((1000, 1000), (0, 0, 4096, 0))   # three parts

        class CancelledAfterOne(op.FakeApp):
            def generative_fill(self, *args, **kwargs):
                layers = super().generative_fill(*args, **kwargs)
                svc.state.cancel_requested = True   # the artist presses Cancel while the first part is drawn
                return layers

        app = CancelledAfterOne()
        svc, image = op.service(app, *canvas)
        with self.assertRaises(GenerationCancelled):
            svc._outpaint(image, app, {"prompt": "outpaint"}, 7, 1, AUTO_EDIT)
        self.assertEqual(len(app.seen), 1)
        self.assertEqual((image.widened, image.painted, image.pending), (None, None, []))

    def test_a_sharp_enough_area_needs_no_note(self):
        size, kept = (4000, 2000), (0, 0, 2400, 2000)
        canvas = op.grown(size, kept), op.chosen(size, (2400, 0, 4000, 2000))
        svc, _image, layers = self.outpaint(op.FakeApp(), canvas)
        self.assertTrue(0.85 <= layers[0].drawn < outpaint.MIN_SCALE)
        self.assertNotIn("The new area is deep", svc.state.notices[0])
        self.assertEqual(sharpness.figure(layers[0].drawn), "")   # 86%: the result shows nothing


class JobFigureTests(unittest.TestCase):
    """The results' figures in the job state (for the browser too), forgotten with the results, kept in the log."""

    def job(self, drawn):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for target in (patch.dict(plan_harness.NAMES, {TURBO_ID: "FIBO 2.0 Edit Turbo"}),
                       patch.object(plan_harness, "SIZE", (280, 200))):
            target.start()
            self.addCleanup(target.stop)
        svc = plan_harness.service({TURBO_ID, QWEN21_LIGHTNING_ID}, (60, 40, 80, 80))
        selection = op.chosen((280, 200), (60, 40, 140, 120))
        svc.bridge.picture, svc.bridge.selection = op.grown((280, 200), (0, 0, 280, 200)), selection
        svc.bridge.profile = Path(folder.name)
        svc.app.active_model_id = lambda: QWEN21_LIGHTNING_ID
        made = [plan_harness.repair(selection, label) for label in ("Qwen", "FIBO Preserve", "FIBO Replace")]
        for layer, value in zip(made, drawn, strict=True):
            layer.drawn = value
        svc._edit_auto = Mock(return_value=made)
        svc._job("fill", {"model": AUTO_EDIT, "prompt": "make the shirt green", "variations": 1, "seed": 7})
        self.assertEqual(svc.state.state, "done", svc.state.message)
        return svc, Path(folder.name)

    def test_the_figures_go_with_the_results(self):
        svc, profile = self.job((0.5787, 0.25, None))
        self.assertEqual(svc.state.variation_figures, ["58%", "25%", ""])
        self.assertEqual(svc.state.snapshot()["variationFigures"], ["58%", "25%", ""])
        self.assertEqual(svc.state.variation_labels, ["Qwen", "FIBO Preserve", "FIBO Replace"])   # labels as they were
        svc.state.shown = 0
        svc._log_choice("selected")
        row = json.loads((profile / "edit-choices.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(row["drawn"], [0.579, 0.25, None])
        self.assertEqual(row["kept"], "Qwen")
        svc._clear_choices()
        self.assertEqual(svc.state.snapshot()["variationFigures"], [])

    def test_a_log_row_without_figures_is_as_it_was(self):
        svc, profile = self.job((None, None, None))
        self.assertEqual(svc.state.variation_figures, ["", "", ""])
        svc._log_choice("selected")
        row = json.loads((profile / "edit-choices.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(set(row), {"t", "kept", "offered", "automatic", "share"})


class GenerateLayerTests(unittest.TestCase):
    """What Generate draws for a layer, as App.text_to_image asks for it (crops_long_boxes included)."""

    def test_the_layer_share_is_the_size_the_job_asks_for(self):
        app = SimpleNamespace(settings=Settings(remote_fibo=True, fibo_source="studio"), io=PhotoCraftBridge,
                              catalog=[FLUX3, H3, entry(TURBO_ID, "fibo2_edit", "fibo2", ("fill", "txt2img"))])
        app.profile_for = lambda spec: App.profile_for(app, spec)
        for model, width, height in ((FLUX3_KLEIN_ID, 6000, 4000), (H3_IMAGE_ID, 6000, 4000), (TURBO_ID, 6000, 4000),
                                     (FLUX3_KLEIN_ID, 3376, 1440), (FLUX3_KLEIN_ID, 6000, 400), (TURBO_ID, 5000, 500)):
            with self.subTest(model=model, width=width, height=height):
                drawn = generate_size.layer(app, model, width, height)
                spec = next(ModelSpec(arch=e.arch, template=e.template) for e in app.catalog if e.id == model)
                size = workflow.txt2img_size(spec, width, height, crop=True)
                self.assertEqual((drawn["width"], drawn["height"]), size)
                self.assertAlmostEqual(drawn["share"], min(1.0, size[0] / width, size[1] / height))
        flux = generate_size.layer(app, FLUX3_KLEIN_ID, 6000, 4000)
        self.assertEqual((flux["width"], flux["height"], sharpness.figure(flux["share"])), (2512, 1680, "42%"))
        self.assertIsNone(generate_size.layer(app, "cloud:openai:gpt-image-2.5-flare", 6000, 4000))
        self.assertIsNone(generate_size.layer(app, "gone", 6000, 4000))

    def test_automatic_sizes_the_layer_with_the_model_it_runs(self):
        from roodini_photocraft import generate

        from roodini.backend import IDEOGRAM46_TEMPLATE
        from roodini.remote_models import IDEOGRAM46_INT8_ID

        ideogram = entry(IDEOGRAM46_INT8_ID, IDEOGRAM46_TEMPLATE, "ideogram46", ("txt2img",))
        app = SimpleNamespace(settings=Settings(remote_fibo=True, fibo_source="studio"), io=PhotoCraftBridge,
                              catalog=[FLUX3, ideogram])
        app.profile_for = lambda spec: App.profile_for(app, spec)
        picked = []
        for prompt in ("A lighthouse at dusk.", 'A poster with the headline "Summer Jazz Festival" and three lines '
                                                "of event details."):
            with self.subTest(prompt=prompt):
                chosen = generate.choose([FLUX3_KLEIN_ID, IDEOGRAM46_INT8_ID], prompt)
                drawn = generate_size.layer(app, generate.AUTO, 6000, 4000, prompt=prompt)
                plan = generate_size.resolve(app, generate.AUTO, "1:1", "1", prompt=prompt)
                self.assertEqual((drawn["model"], plan["model"]), (chosen, chosen))   # entry() names a model by its id
                spec = next(ModelSpec(arch=e.arch, template=e.template) for e in app.catalog if e.id == chosen)
                self.assertEqual((drawn["width"], drawn["height"]), workflow.txt2img_size(spec, 6000, 4000, crop=True))
                picked.append(chosen)
        self.assertEqual(picked, [FLUX3_KLEIN_ID, IDEOGRAM46_INT8_ID])   # lettering goes to plain Ideogram

    def test_a_new_picture_says_its_size_without_the_models_step(self):
        plan = {"width": 1024, "height": 1024, "megapixels": 1.048576, "step": 16}
        self.assertEqual(generate_size.caption(plan), "1024 × 1024  ·  1.05 MP")
        self.assertEqual(generate_size.caption(plan, compact=True), "1024 × 1024  ·  1.05 MP")


class BrowserRouteTests(unittest.TestCase):
    def test_the_browser_gets_the_edit_cards_words(self):
        from roodini_photocraft import web

        app = engine(QWEN, TURBO)
        api = web.Api.__new__(web.Api)
        api.service = SimpleNamespace(app=app, photocraft=lambda: snapshot(ARTIST_BOX),
                                      bridge=SimpleNamespace(selection_area=None))
        self.assertEqual(api.post("/api/edit/drawn", {"model": AUTO_EDIT}),
                         {"line": EDIT_58, "tip": f"Qwen 58% · FIBO Preserve 25% · FIBO Replace 36%. {ENLARGED}"})
        self.assertEqual(api.post("/api/edit/drawn", {"model": "cloud:fal:fal-ai/flux-pro/v1/fill"}),
                         {"line": "", "tip": ""})


class BrowserPageTests(unittest.TestCase):
    """The browser page shows each result's figure on its thumbnail and the Edit line, worded by the server."""

    def setUp(self):
        import re

        import test_generate_browser as page

        self.prelude = page.PRELUDE
        script = re.search(r"<script>(.*?)</script>", page.PAGE.read_text(encoding="utf-8"), re.DOTALL).group(1)
        start = script.index("function showVariations(job)")
        self.code = script[start:script.index("const engineModes=")]

    def node(self, code):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node is required for the page's behaviour")
        run = subprocess.run([node, "-e", self.prelude + code], check=False, text=True, encoding="utf-8",
                             capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_thumbnails_and_the_edit_line(self):
        self.node(r"""
Object.defineProperty(El.prototype, "classList", {get(){return {toggle(){}}}});
Object.defineProperty(El.prototype, "lastChild", {get(){return this._last || (this._last = new El())}});
let pendingVariations=false, variationSet=null, spotKey="", busy=false, mode="fill", doc={name:"a"}, sel=[0,0,9,9];
let pc={documentKey:"d", selectionKey:"s"}; const H={}, posts=[], AUTO_EDIT="roodini-auto-edit";
function fetch(){return Promise.resolve({status:204})}
function post(path, body){
  posts.push([path, body]);
  return Promise.resolve({line:"This area will be drawn at 58%.", tip:"Qwen 58%"});
}
""" + self.code + r"""
showVariations({variations:["a (1)","a (2)"], variationLabels:["Qwen","FIBO Replace"], variationFigures:["58%",""],
                variationSet:1, shown:0});
const [one, two] = $("thumbs").children;
assert.equal(one.attrs["aria-label"], "Variation 1, Qwen, drawn at 58%");
assert.ok(one._html.includes('class="drawn"'));
assert.equal(two.attrs["aria-label"], "Variation 2, FIBO Replace");
assert.ok(!two._html.includes("drawn"));
$("model").value = "roodini-auto-edit"; $("prompt").value = " Replace the boat with a swan. ";
updateDrawn(); updateDrawn();   // the same key asks once
setTimeout(() => {
  assert.equal(posts.length, 1);
  assert.deepEqual(posts[0], ["/api/edit/drawn", {model:"roodini-auto-edit", prompt:"Replace the boat with a swan."}]);
  assert.equal($("drawn").textContent, "This area will be drawn at 58%.");
  assert.equal($("drawn").hidden, false);
  $("model").value = "qwen"; updateDrawn();   // a model picked by hand draws the same whatever the words
  setTimeout(() => {
    assert.deepEqual(posts[1], ["/api/edit/drawn", {model:"qwen", prompt:""}]);
    $("model").value = "cloud:fal:x"; updateDrawn();
    assert.equal($("drawn").hidden, true);
  }, 400);
}, 400);
""")


@unittest.skipIf(tk is None, "Tk not installed")
class ResultsCardTests(unittest.TestCase):
    """The review card: "Qwen · 58%" in the title, a corner figure on the thumbnail, and its tooltips."""

    def setUp(self):
        import test_canvas_results as results

        self.fixture = results.ReviewTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.service, self.card = self.fixture.service, self.fixture.card
        for layer, drawn in zip(self.service.layers, (0.5787, None, 0.95), strict=True):
            layer.drawn = drawn

    def test_a_soft_result_says_by_how_much(self):
        from roodini_photocraft import canvas_results, ui

        review = canvas_results.results(self.card).__self__
        self.assertEqual(review.title.cget("text"), "Method 1 · blurry")
        self.assertIn("Drawn at 58% of the picture's resolution and enlarged to fit.", ui.tip_of(review.title))
        self.assertEqual(review.method, "Method 1")   # ratings keep the plain method
        thumbs = [w for w in review.strip.winfo_children() if isinstance(w, tk.Canvas)]
        figures = [[thumb.itemcget(i, "text") for i in thumb.find_withtag("drawn") if thumb.type(i) == "text"]
                   for thumb in thumbs]
        self.assertEqual(figures, [["blurry"], [], []])
        self.assertIn("drawn at 58% of the picture's resolution", ui.tip_of(thumbs[0]))
        order = list(thumbs[0].find_all())
        image = next(i for i in order if thumbs[0].type(i) == "image")
        backing = next(i for i in thumbs[0].find_withtag("drawn") if thumbs[0].type(i) == "rectangle")
        text = next(i for i in thumbs[0].find_withtag("drawn") if thumbs[0].type(i) == "text")
        self.assertLess(order.index(image), order.index(backing))   # over the picture...
        self.assertLess(order.index(backing), order.index(text))    # ...and under its figure
        self.assertEqual(thumbs[0].itemcget(backing, "fill"), "#152127")
        shows = "\nPuts it into your picture. The others stay hidden."
        self.assertEqual(ui.tip_of(thumbs[0]), "Method 1 · drawn at 58% of the picture's resolution" + shows)
        self.assertEqual(ui.tip_of(thumbs[1]), "Method 2" + shows)
        review.rate(4)
        self.assertEqual(review.book.items[1]["method"], "Method 1")
        self.fixture.pick(1)
        review.refresh()
        self.assertEqual(review.title.cget("text"), "Method 2")
        self.assertNotIn("Drawn at", ui.tip_of(review.title))
        review.cleanup()

    def test_the_card_keeps_its_width_with_figures(self):
        from roodini_photocraft import canvas_results

        for width in (480, 680, 1440):
            with self.subTest(width=width):
                self.fixture.ws.width = width
                card = self.fixture.make_card()
                canvas_results.results(card)
                card.body.update_idletasks()
                self.assertLess(card.body.winfo_reqwidth(), width)
                card.cleanup()


def widgets(parent, kind=None):
    for child in parent.winfo_children():
        if kind is None or isinstance(child, kind):
            yield child
        yield from widgets(child, kind)


@unittest.skipIf(tk is None, "Tk not installed")
class CardRig(unittest.TestCase):
    """The real Canvas bar over test_canvas_bar's mock editor, on a remote engine with Qwen, FIBO Turbo and FLUX 3."""

    width, height = 1920, 1080

    def setUp(self):
        import test_canvas_bar as canvas

        self.fixture = canvas.CanvasTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.bar, self.ws, self.service, self.pc = (self.fixture.bar, self.fixture.canvas, self.fixture.service,
                                                    self.fixture.pc)
        self.fixture.tether.rect.return_value = (0, 0, self.width, self.height)
        self.errors = []
        self.bar.root.report_callback_exception = lambda kind, value, tb: self.errors.append(value)
        app = self.service.app
        app.settings.fibo_source = "studio"
        # A remote engine is a saved server in the public tree (engine_routes.describe reads its label).
        app.settings.comfy_servers = [asdict(Source("studio", "Studio", "http://127.0.0.1:18490"))]
        app.catalog = [QWEN, TURBO, H3, FLUX3]
        app.profile_for.side_effect = lambda spec: App.profile_for(SimpleNamespace(settings=app.settings), spec)
        app.io = PhotoCraftBridge   # crops_long_boxes
        self.bar.refresher.get()["models"].update(
            fill=[(QWEN.id, "Qwen Image 2.1 Lightning"), (TURBO.id, "FIBO 2.0 Edit Turbo"), (H3.id, "MiniMax H3")],
            txt2img=[(FLUX3.id, "FLUX 3 Klein")])
        self.bar.pick_variations(1)
        self.pc["document"] = dict(PICTURE)
        self.pc["selection"] = list(ARTIST_BOX)

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def sync(self):
        self.ws.last_layout = None
        self.ws.sync()

    def open(self, mode, prompt, model):
        self.ws.navigate(mode)
        self.bar._update()
        self.bar._model_picked(next(n for n, i in self.bar._model_ids.items() if i == model))
        self.ws.drafts[mode].set(prompt)
        self.sync()

    def amber(self):
        """The line under the run button while it is in the cards' amber, else None."""
        from roodini_photocraft import canvas_cloud

        lines = [w for w in widgets(self.ws.main.body, tk.Label) if w.cget("fg") == canvas_cloud.PAID]
        return lines[0] if lines and lines[0].winfo_manager() and lines[0].master.winfo_manager() else None

    def text(self, label):
        return " ".join(label.cget("text").split()) if label is not None else ""

    def run_button(self, text):
        return next(b for b in widgets(self.ws.main.body, tk.Button) if b.cget("text").strip() == text)


class EditCardTests(CardRig):
    def test_a_large_area_says_how_soft_and_still_runs(self):
        from roodini_photocraft import ui

        self.open("fill", "Make the shirt green.", AUTO_EDIT)
        line = self.amber()
        self.assertEqual(self.text(line), EDIT_58)
        self.assertEqual(ui.tip_of(line, None),
                         f"Qwen 58% · FIBO Preserve 25% · FIBO Replace 36%. {ENLARGED}{SMALLER}")
        self.assertEqual(str(self.run_button("Run edit")["state"]), "normal")   # a warning, never an issue
        self.service.start.assert_not_called()
        self.pc["selection"] = [300, 300, 300, 200]   # Qwen draws this at its own pixels
        self.sync()
        self.assertIsNone(self.amber())
        self.service.bridge.selection_area = ("doc", "100.0%")   # Select All, as measured
        self.pc["selection"] = [0, 0, 4096, 4096]
        self.sync()
        self.assertEqual(self.text(self.amber()), WHOLE_50)

    def test_an_issue_that_stops_the_run_is_said_alone(self):
        self.open("fill", "Make the shirt green.", AUTO_EDIT)
        self.pc["selection"] = None
        self.sync()
        self.assertIsNone(self.amber())
        lines = [w.cget("text") for w in widgets(self.ws.main.body, tk.Label)]
        self.assertIn("Nothing is selected yet. Point at what should change, or take the whole photo.",
                      [" ".join(line.split()) for line in lines])

    def test_a_reference_issue_comes_after_the_soft_line_and_both_fit(self):
        self.open("fill", "Make the shirt green.", AUTO_EDIT)
        picture = Path(tempfile.mkdtemp()) / "reference.png"
        self.addCleanup(shutil.rmtree, picture.parent, True)
        Image.new("RGB", (12, 12), "red").save(picture)
        self.service.references.add_files([picture])
        self.bar._update()
        self.sync()
        line = self.amber()
        # Round 2's extras: the references Automatic cannot use get a row of their own under Run, so the soft line
        # stays alone in amber and fits.
        self.assertEqual(self.text(line), EDIT_58)
        room = max(280, min(670, self.ws.width - 74))
        self.assertTrue(all(self.bar.fonts.small.measure(part) <= room for part in line.cget("text").split("\n")))
        texts = [self.text(w) for w in widgets(self.ws.main.body, tk.Label)]
        self.assertIn("Automatic can't use your references.", texts)
        self.assertEqual(str(self.run_button("Run without references")["state"]), "normal")


class NarrowEditCardTests(CardRig):
    width = 560

    def test_the_soft_line_wraps_at_its_sentences(self):
        self.open("fill", "Make the shirt green.", AUTO_EDIT)
        line = self.amber()
        self.assertEqual(self.text(line), EDIT_58)
        room = max(280, min(670, self.ws.width - 74))
        parts = line.cget("text").split("\n")
        self.assertTrue(all(self.bar.fonts.small.measure(part) <= room for part in parts), parts)
        self.assertNotIn("...", line.cget("text"))


class PaidEditCardTests(CardRig):
    """A run Automatic may send to a paid service: the paid line takes the row (the provider's size is its own)."""

    def setUp(self):
        super().setUp()
        import test_r1_review_words as words
        from roodini_photocraft import cloud_settings, edit_plan, generate
        from roodini_photocraft.cloud_settings import CloudSettings

        for target in (patch.object(cloud_settings, "_key", return_value=("fake", "environment")),
                       patch.object(generate, "offered", return_value=True),
                       patch.object(edit_plan, "offered", return_value=True)):
            target.start()
            self.addCleanup(target.stop)
        self.service.cloud = CloudSettings(self.service.app.paths.config.parent.parent)
        self.service.cloud.configure({"enabled": True, "allow_images": True, "allow_automatic": True,
                                      "providers": {"fal": {"enabled": True}}})
        self.paid = words.LONG

    def test_the_paid_line_wins(self):
        self.open("fill", "Replace the boat with a swan.", AUTO_EDIT)   # an edit fal.ai may make
        self.assertEqual(self.text(self.amber()), self.paid)
        from roodini_photocraft import ui

        self.assertEqual(ui.tip_of(self.amber(), None), "")
        # Without the paid switch the same run says how soft it will be, its edits in the order Automatic makes them.
        self.service.cloud.configure({"enabled": True, "allow_images": True, "allow_automatic": False,
                                      "providers": {"fal": {"enabled": True}}})
        self.bar._update()
        self.sync()
        line = self.amber()
        self.assertEqual(self.text(line), EDIT_58)
        self.assertEqual(ui.tip_of(line, None),
                         f"FIBO Replace 36% · Qwen 58% · FIBO Preserve 25%. {ENLARGED}{SMALLER}")

    def test_a_layer_that_may_go_to_a_paid_service_shows_no_figure(self):
        from roodini_photocraft import generate

        self.pc["document"] = {"name": "Lake.pcraft", "width": 5000, "height": 3000}   # under the 20 MP cloud limit
        self.pc["selection"] = None
        self.ws.target = "auto"  # New layer was chosen: without a selection Generate makes a new image else
        self.open("generate", "A boat on a lake at dusk.", generate.AUTO)
        self.assertTrue(self.text(self.amber()).startswith("This may use fal.ai (paid)."))
        labels = [w.cget("text") for w in widgets(self.ws.main.body, tk.Label)]
        self.assertIn("5000 × 3000 px  ·  Matches canvas", labels)   # the provider draws at its own size
        self.service.cloud.configure({"enabled": True, "allow_images": True, "allow_automatic": False,
                                      "providers": {"fal": {"enabled": True}}})
        self.bar._update()
        self.sync()
        width, height = workflow.txt2img_size(ModelSpec(arch=FLUX3.arch, template=FLUX3.template), 5000, 3000,
                                              crop=True)
        shown = sharpness.figure(min(1.0, width / 5000, height / 3000))
        self.assertEqual(shown, "53%")
        labels = [w.cget("text") for w in widgets(self.ws.main.body, tk.Label)]
        self.assertIn(f"5000 × 3000 px  ·  Matches canvas  ·  drawn at {shown}", labels)   # Automatic picks FLUX 3
        self.assertTrue(self.text(self.amber()).startswith(f"This picture will be drawn at {shown}"))


class GenerateCardTests(CardRig):
    def test_a_large_layer_says_what_it_is_drawn_at(self):
        self.pc["document"] = {"name": "Lake.pcraft", "width": 6000, "height": 4000}
        self.pc["selection"] = None
        self.ws.target = "auto"
        self.open("generate", "A boat on a lake at dusk.", FLUX3.id)
        labels = [w.cget("text") for w in widgets(self.ws.main.body, tk.Label)]
        self.assertIn("6000 × 4000 px  ·  Matches canvas  ·  drawn at 42%", labels)
        line = self.amber()
        self.assertEqual(self.text(line), "This picture will be drawn at 42% and enlarged to fit. A smaller area comes "
                                          "out sharper.")
        from roodini_photocraft import ui

        self.assertTrue(ui.tip_of(line, None).startswith("FLUX 3 Klein draws this layer at 2512 × 1680 px."))
        self.assertEqual(str(self.run_button("Generate")["state"]), "normal")
        self.pc["selection"] = [100, 100, 1500, 1000]   # drawn near its own pixels
        self.sync()
        labels = [w.cget("text") for w in widgets(self.ws.main.body, tk.Label)]
        self.assertIn("1500 × 1000 px  ·  Matches selection", labels)
        self.assertIsNone(self.amber())

    def test_a_new_picture_shows_no_steps(self):
        self.pc.clear()
        self.pc.update({"connected": True, "document": None})
        self.open("generate", "A boat on a lake at dusk.", FLUX3.id)
        labels = [w.cget("text") for w in widgets(self.ws.main.body, tk.Label)]
        self.assertTrue(any(" MP" in text and "×" in text for text in labels), labels)
        self.assertFalse(any("px steps" in text for text in labels), labels)


@unittest.skipIf(tk is None, "Tk not installed")
class ExpandCardTests(unittest.TestCase):
    """The Expand card says before the run when its new area will be drawn soft, worked out off the UI thread."""

    def setUp(self):
        from roodini_photocraft import canvas_expand, ui

        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.root.withdraw()
        self.addCleanup(self.dispose)
        self.expand, self.ui = canvas_expand, ui
        self.pc = {"connected": True, "documentKey": "d", "document": {"name": "Lake.pcraft", "width": 1000,
                                                                          "height": 1000}}
        self.app = engine(QWEN, TURBO)
        service = Mock()
        service.busy.return_value = False
        service.layers = []
        service.app_for.return_value = self.app
        self.model = AUTO_EDIT
        self.bar = SimpleNamespace(service=service, watcher=SimpleNamespace(snapshot=lambda: self.pc.copy()),
                                   call_soon=lambda fn, *args: fn(*args), fonts=ui.fonts(self.root),
                                   _model=lambda: self.model)
        self.ws = SimpleNamespace(width=1200, submit=Mock(), panel=Mock(), notice=Mock(), open_tool=Mock(),
                                  drafts={"expand": tk.StringVar(self.root, "")})
        for target in (patch.object(canvas_expand, "_thumbnail"), patch.object(canvas_expand, "PLAN_DELAY", 0)):
            target.start()
            self.addCleanup(target.stop)
        self.asked = []

        def plan(model, size, margins, deliver):   # at once, and remembered
            self.asked.append((model, size, margins, deliver))
            if self.answer:
                deliver(sharpness.expand_scale(size, margins, model))

        self.answer = True
        stub = patch.object(canvas_expand, "_plan", side_effect=plan)
        stub.start()
        self.addCleanup(stub.stop)

    def dispose(self):
        self.root.update_idletasks()
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)
        self.ui._cache.clear()
        self.ui.FONTS = None
        self.root.destroy()

    def card(self, width=1200):
        self.ws.width = width
        body = tk.Frame(self.root)
        body.pack()
        card = SimpleNamespace(ws=self.ws, bar=self.bar, body=body)
        panel = self.expand._Expand(card)
        return card, panel

    def settle(self):
        self.root.update()

    def shown(self, panel):
        return panel.soft.cget("text") if panel.soft_row.winfo_manager() else ""

    def test_a_deep_expand_says_how_soft_before_the_run(self):
        card, panel = self.card()
        panel.values[2].set("4096")
        self.settle()
        self.assertEqual(self.shown(panel),
                         "The new area will be drawn at 57%. Expand in two smaller steps for more detail.")
        self.assertEqual(self.ui.tip_of(panel.soft), sharpness.ENLARGED)
        self.assertEqual(self.asked[-1][:3], (TURBO_ID, (1000, 1000), (0, 0, 4096, 0)))
        card.body.update_idletasks()
        self.assertLessEqual(card.body.winfo_reqheight(), 310)
        panel.values[2].set("384")
        self.settle()
        self.assertEqual(self.shown(panel), "")
        card.body.update_idletasks()
        self.assertLessEqual(card.body.winfo_reqheight(), 292)
        panel.close()

    def test_the_compact_card_has_room_for_the_line(self):
        card, panel = self.card(600)
        panel.values[2].set("4096")
        self.settle()
        self.assertTrue(self.shown(panel))
        card.body.update_idletasks()
        self.assertLessEqual(card.body.winfo_reqwidth(), 390)
        self.assertLessEqual(card.body.winfo_reqheight(), 310)
        panel.close()

    def test_a_late_answer_for_other_margins_or_another_picture_is_dropped(self):
        self.answer = False
        _card, panel = self.card()
        panel.values[2].set("4096")
        self.settle()
        stale = self.asked[-1][3]
        panel.values[2].set("384")
        self.settle()
        stale(0.3)                       # the answer for 4096 px arrives after the margins changed
        self.assertEqual(self.shown(panel), "")
        panel.values[2].set("4096")
        self.settle()
        pending = self.asked[-1][3]
        self.pc["document"] = {"name": "Other.png", "width": 1000, "height": 1000}
        self.pc["documentKey"] = "e"
        panel.refresh()
        self.settle()
        pending(0.3)                     # an answer for the picture before
        self.assertEqual(self.shown(panel), "")
        panel.close()

    def test_close_cancels_the_check(self):
        with patch.object(self.expand, "PLAN_DELAY", 60_000):
            _card, panel = self.card()
            panel.values[2].set("4096")
            timer = panel.plan_timer
            self.assertIsNotNone(timer)
            panel.close()
        self.assertIsNone(panel.plan_timer)
        self.assertNotIn(timer, self.root.tk.splitlist(self.root.tk.call("after", "info")))

    def test_no_line_where_it_cannot_be_planned(self):
        for name, change in (("a cloud model picked", lambda: setattr(self, "model", "cloud:fal:fal-ai/x")),
                             ("the managed engine", lambda: setattr(self.app.settings, "remote_fibo", False)),
                             ("no FIBO or FLUX 3 shown", lambda: setattr(self.app, "catalog", [QWEN]))):
            with self.subTest(name):
                change()
                before = len(self.asked)
                _card, panel = self.card()
                panel.values[2].set("4096")
                self.settle()
                self.assertEqual((len(self.asked), self.shown(panel)), (before, ""))
                panel.close()
                self.model, self.app = AUTO_EDIT, engine(QWEN, TURBO)
                self.bar.service.app_for.return_value = self.app


if __name__ == "__main__":
    unittest.main()
