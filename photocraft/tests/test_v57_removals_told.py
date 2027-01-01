# SPDX-License-Identifier: Apache-2.0
"""What a removal says, and does, where beginners of the third round and their reviewer met it (0.57): the sentences under its
results, how many come, what + More does next, and how much of the photo a method is shown."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageChops, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(Path(__file__).resolve().parent)]

import test_generate_discovery as computers  # noqa: E402
import test_r2_soft as figures  # noqa: E402
import test_v57_scratch as lines  # noqa: E402
import test_v57_seams_removal as seams  # noqa: E402
from roodini_photocraft import canvas_dropdown, cast, removal_plan, scratch, service, sharpness  # noqa: E402
from roodini_photocraft.wevisone import SelectModelMissing  # noqa: E402

from roodini import geometry, remote_models  # noqa: E402
from roodini.app import App  # noqa: E402
from roodini.backend import (  # noqa: E402
    FLUX3_KLEIN_EDIT_TEMPLATE,
    IDEOGRAM46_TEMPLATE,
    QWEN21_EDIT_TEMPLATE,
    GenerationCancelled,
    ModelSpec,
)
from roodini.comfy_api import ComfyApiError  # noqa: E402
from roodini.config import Settings  # noqa: E402
from roodini.remote_models import FLUX3_KLEIN_ID, IDEOGRAM46_INT8_ID, LAMA_ID, ROREM_ID  # noqa: E402

LAMA, ROREM, PAINTER = seams.LAMA, seams.ROREM, seams.PAINTER


class OneMethodOnTheBar(seams.Press):
    """Automatic stands for one method where the plan knows none for something of this size (Service._line_and_all)."""

    def cable(self):
        return seams.scratched(width=9, colour=(20, 20, 22), wide=90)

    def test_the_line_stays_when_the_other_one_is_stopped(self):
        self.open(*self.cable(), (LAMA,))
        offered = []

        def stop(_method, what):
            if what == "all":
                offered.append((self.svc.state.candidates_done, self.svc.state.stage[1]))
                self.svc.use_finished()
                raise GenerationCancelled("cancelled by the user")

        self.during = stop
        self.assertEqual([layer.line for layer in self.press()], [True])
        self.assertEqual(offered, [(1, 2)], "Stop and use this one is there")
        self.assertIn(service.STOPPED_EARLY(1), self.notes())

    def test_the_line_stays_when_the_other_one_fails(self):
        self.open(*self.cable(), (LAMA,))

        def fail(_method, what):
            if what == "all":
                raise RuntimeError("out of memory")

        self.during = fail
        self.assertEqual([layer.line for layer in self.press()], [True])
        self.assertTrue([text for text in self.notes() if text.startswith("The other result could not be made")], self.notes())


class WhatMoreTakes(seams.Press):
    def test_a_line_and_a_ball_go_again_without_the_wide_stroke(self):
        """What went with a scratch in the same go is a thing like any other, but the photo under the wide brush stays, the second time too."""
        photo = lines.scene()
        ball = Image.new("L", photo.size)
        ImageDraw.Draw(ball).ellipse((300, 600, 420, 720), fill=255)
        picture = photo.copy()
        picture.paste((190, 40, 30), mask=ball)
        picture, _drawn = lines.line(picture, lines.WAY, 3, lines.PAPER)
        stroke = lines.brush(lines.WAY, 69)
        self.open(picture, photo, ImageChops.lighter(ball, stroke), (LAMA, ROREM))
        for made in (self.press(), self.more(canvas_dropdown.ANOTHER)):
            self.assertLess(lines.count(ImageChops.darker(seams.shown(made[-1]), stroke)), 0.6 * lines.count(stroke))

    def test_what_hangs_together_with_the_line(self):
        """He painted along a wire and down the mast it hung on. The mast had gone, and the card said "Only the thin line under your
        brush was taken out"."""
        photo, tree, crown = lines.scene(), Image.effect_noise((200, 480), 60).convert("RGB"), Image.new("L", (200, 480))
        ImageDraw.Draw(crown).ellipse((20, 0, 180, 479), fill=255)
        photo.paste(tree, (600, 400), crown)
        wire = [(60, 200), (700, 420), (1480, 300)]
        picture, _drawn = lines.line(photo, wire, 3, (30, 30, 34))
        along, down = lines.brush(wire, 69), lines.brush([(700, 420), (700, 840)], 69)
        self.assertTrue(scratch.find(picture, along).sure)
        self.assertFalse(scratch.find(picture, along).rest)
        self.open(picture, photo, ImageChops.lighter(along, down), (LAMA, ROREM))
        self.press()
        self.assertNotIn(service.LINE_ONLY, self.notes())

    def test_where_it_is_not_sure_the_note_does_not_speak_of_the_line_alone(self):
        """Result 1 had taken the wire and the mast. "Result 1 takes out only the thin line"."""
        photo = lines.scene()
        wire = [(60, 200), (1000, 420)]
        picture, _drawn = lines.line(photo, wire, 3, (30, 30, 34))
        ImageDraw.Draw(picture).rectangle((975, 400, 1025, 860), fill=(60, 62, 66))
        paint = ImageChops.lighter(lines.brush(wire, 69), lines.brush([(1000, 420), (1000, 850)], 120))
        found = scratch.find(picture, paint)
        self.assertEqual((found.sure, found.rest), (False, True))
        self.open(picture, photo, paint, (LAMA, ROREM))
        made = self.press()
        number = next(number for number, layer in enumerate(made, 1) if layer.line)
        self.assertIn(service.LINE_OR_ALL(number, len(made), rest=True), self.notes())
        self.assertEqual(service.LINE_OR_ALL(1, 3, rest=True), "Result 1 keeps what lies beside the thin line. The others take all you painted over.")

    def test_a_dab_beside_the_scratch_is_no_thing(self):
        paint = lines.brush(lines.WAY, 69)
        ImageDraw.Draw(paint).ellipse((300, 700, 320, 720), fill=255)
        picture, photo, _stroke = seams.scratched()
        self.open(picture, photo, paint, (LAMA, ROREM))
        self.press()
        self.assertEqual(self.notes(), [service.LINE_ONLY])

    def test_a_method_that_fails_under_more_is_not_the_next_one(self):
        """Another try, and "Something went wrong". It took the same method again, however often it was pressed."""
        street = seams.person()
        self.open(*street, (LAMA, ROREM, PAINTER))
        self.press()

        def next_one():
            return canvas_dropdown.next_method(self.svc, canvas_dropdown.repair_methods(self.panel(), self.svc.layers))[1]

        first = next_one()

        def fail(_method, _what):
            raise RuntimeError("out of memory")

        self.during = fail
        with self.assertRaises(AssertionError):  # the job ends with an error
            self.more(canvas_dropdown.ANOTHER)
        self.assertNotEqual(next_one(), first)


class WhatIsSaid(seams.Press):
    def test_the_part_that_finds_shadows_was_still_on_its_way(self):
        """The setup had said "This computer can do all of it", and was fetching that part. By the end of the removal it was there, and the
        card said "this computer cannot run Select"."""
        self.answers = {"name": "man"}  # so the tick for shadows is on
        svc = self.open(*seams.person(), (LAMA, ROREM))
        svc.selection.model.questions = Mock(side_effect=SelectModelMissing("not here"))
        with patch.object(service.Service, "shadow_waits", lambda _svc: "It will be here in a minute."):
            self.press()
        self.assertEqual(self.notes(), [cast.missed("coming", "this computer")])
        svc = self.open(*seams.person(), (LAMA, ROREM))
        svc.selection.model.questions = Mock(side_effect=SelectModelMissing("not here"))
        self.press()
        self.assertEqual(self.notes(), [cast.missed("model", "this computer")])

    def test_as_many_results_as_were_said(self):
        """The marking lies just under the size from which one more method adds a result, and what the brush missed brings it over it."""
        available = {ROREM_ID, LAMA_ID, FLUX3_KLEIN_ID, IDEOGRAM46_INT8_ID}
        for took, painted in ((0.012, 0.009), (0.009, 0.012), (0.03, 0.02), (0.004, 0.003)):
            with self.subTest(took=took, painted=painted):
                counted = removal_plan.as_said(took, painted)
                self.assertEqual(removal_plan.planned(counted, available), removal_plan.planned(painted, available))
        self.assertEqual(removal_plan.as_said(0.03, 0.02), 0.03, "else it goes by all that is taken")


class HowMuchAMethodIsShown(unittest.TestCase):
    """A branch lay over the wing of a bird, in a photo of 6000 x 4000. He painted over 1300 px of it. The model was shown 3950 x 3510 and drew
    the wing at 26 % of the photo's resolution."""

    WING, PHOTO = (3200, 1638, 1318, 874), (6000, 4000)
    SPECS = {"FLUX 3": ModelSpec(arch="flux3_klein", template=FLUX3_KLEIN_EDIT_TEMPLATE), "Ideogram": ModelSpec(arch="ideogram46", template=IDEOGRAM46_TEMPLATE),
             "RORem": ModelSpec(arch="sdxl", template="sdxl_eraser"), "Qwen": ModelSpec(arch="qwen_image", template=QWEN21_EDIT_TEMPLATE, unet="qwen_image_2.1_lightning.safetensors")}

    def drawn(self, spec, photo, marked):
        """The crop a job shows the model, and the share of the photo's resolution it says that it drew."""
        method = SimpleNamespace(id="method", name="method", capabilities=("remove",))
        app, _request, crop, _layers = figures.fill(spec, photo, marked, entry_=method, remove=True)
        return crop, app.io.drawn_at.call_args.args[1]

    def test_no_more_than_it_needs(self):
        for name, least in (("FLUX 3", sharpness.SOFT), ("Ideogram", sharpness.SOFT), ("RORem", 0.44), ("Qwen", 0.5)):
            with self.subTest(name):
                crop, share = self.drawn(self.SPECS[name], self.PHOTO, self.WING)
                self.assertGreaterEqual(share, least)
                room = round(geometry.NEAR * self.WING[2])
                self.assertGreaterEqual(crop.width, self.WING[2] + 2 * room, "and enough to see what goes on beside it")

    def test_as_before_where_that_is_sharp(self):
        for photo, marked in (((1536, 1024), (1160, 301, 201, 379)), ((6000, 4000), (500, 300, 300, 200))):
            for name, spec in self.SPECS.items():
                with self.subTest(name, photo=photo):
                    crop, _share = self.drawn(spec, photo, marked)
                    whole = geometry.Rect(0, 0, *photo)
                    self.assertEqual(crop, geometry.context_rect(geometry.Rect(*marked), whole, App.profile_for(SimpleNamespace(settings=Settings()), spec), 1.0))

    def test_the_bar_says_it_before(self):
        """He learned of the 41 % from a hint, after two minutes of work."""
        lama = ModelSpec(arch="inpaint_model", template="lama_rmbg")
        profile = lambda spec: App.profile_for(SimpleNamespace(settings=Settings()), spec)  # noqa: E731
        for marked in (self.WING, (467, 398, 5533, 3602), (500, 300, 300, 200)):
            for name, spec in {**self.SPECS, "LaMa": lama}.items():
                with self.subTest(name, marked=marked):
                    said = sharpness.removal_scale(spec.effective_template, self.PHOTO, marked, profile=profile(spec))
                    self.assertAlmostEqual(said, self.drawn(spec, self.PHOTO, marked)[1])

    def test_only_where_the_sharpest_is_blurry(self):
        app = SimpleNamespace(settings=Settings(remote_fibo=True), profile_for=lambda spec: App.profile_for(app, spec),
                              catalog=[SimpleNamespace(id=name, template=spec.template, arch=spec.arch) for name, spec in self.SPECS.items()])

        def said(marked, *methods):
            pc = {"document": {"width": self.PHOTO[0], "height": self.PHOTO[1]}, "selection": list(marked)}
            return sharpness.removal_line(app, pc, methods, "about 2 results")

        line, hint = said((348, 0, 5652, 4000), "FLUX 3", "RORem")
        self.assertEqual(line, "about 2 results, drawn at 41%")
        self.assertIn("41%", hint)
        self.assertNotIn("smaller", hint, "one thing in pieces comes back")
        self.assertEqual(said(self.WING, "FLUX 3", "RORem"), ("", ""))
        self.assertEqual(said((348, 0, 5652, 4000), "a paid one"), ("", ""))
        app.settings.remote_fibo = False
        self.assertEqual(said((348, 0, 5652, 4000), "FLUX 3"), ("", ""), "the own engine works at the photo's own pixels")


class AModelThatIsThere(unittest.TestCase):
    """He chose Ideogram in the list. "Studio computer is missing a file this model needs", said the job, the button had another
    name and was gray, and five minutes later the model was there again. The computer had been too busy for one question."""

    def setUp(self):
        self.client, self.info, _node = computers.engine()
        self.client.is_alive.return_value = True
        self.now, self.lost = 1000.0, set()

        def answer(name):
            if name in self.lost:
                raise ComfyApiError(f"GET /object_info/{name} failed: timed out")
            return self.info.get(name, {})

        self.client.object_info.side_effect = answer
        clock = patch.object(remote_models.time, "monotonic", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.models = remote_models.RemoteModels("http://studio", self.client, source_label="Studio")

    def look(self):
        self.now += 11
        return [entry.id for entry in self.models.refresh()]

    def test_stays_when_a_question_gets_no_answer(self):
        before = self.look()
        self.assertIn(remote_models.IDEOGRAM46_BF16_ID, before)
        self.lost = {remote_models.IDEOGRAM46_NODES[1], "UNETLoader"}
        for _ in range(5):
            self.assertEqual(self.look(), before)

    def test_goes_with_a_good_answer(self):
        self.look()
        self.lost = {"UNETLoader"}
        self.look()
        self.lost, self.info[remote_models.IDEOGRAM46_NODES[1]] = set(), {}
        self.assertNotIn(remote_models.IDEOGRAM46_BF16_ID, self.look())
        self.lost = {remote_models.IDEOGRAM46_NODES[1]}
        self.assertNotIn(remote_models.IDEOGRAM46_BF16_ID, self.look(), "and an old answer does not bring it back")

    def test_stays_for_a_moment_when_the_whole_computer_does_not_answer(self):
        before = self.look()
        self.client.is_alive.return_value = False
        self.assertEqual(self.look(), before)
        self.assertIn("not answering", self.models.error)
        self.now += remote_models.STAY_KNOWN
        self.assertEqual(self.look(), [])


if __name__ == "__main__":
    unittest.main()
