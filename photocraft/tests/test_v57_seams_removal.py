# SPDX-License-Identifier: Apache-2.0
"""Review of 0.57, area 3: a removal from the press to the results, where its parts meet.

Each test is a fault that is there now. A removal runs from the press on Remove to the card with the real Service, bridge, look
for a thin line, plan, checks, notes and menu, on the in-memory PhotoCraft of test_r1_results. Made up are only the photo, what
the engines draw (``Press.clean``, the photo as it was without the thing) and what the model of Select answers."""

import io
import json
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageChops, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(Path(__file__).resolve().parent)]

import test_after_keep as after  # noqa: E402
import test_cast_projection as projection  # noqa: E402
import test_v57_scratch as lines  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    bar,
    canvas_dropdown,
    canvas_say,
    canvas_submit,
    cast,
    keep_order,
    removal_advice,
    removal_plan,
    repair_fit,
    scratch,
    selection_advice,
    service,
    setup_words,
)
from roodini_photocraft.setup_run import Setup  # noqa: E402

from roodini.backend import BackendUnavailable, GenerationCancelled  # noqa: E402
from roodini.geometry import Rect  # noqa: E402
from roodini.remote_models import FLUX3_KLEIN_ID, IDEOGRAM46_INT8_ID, LAMA_ID, ROREM_ID  # noqa: E402
from roodini.setup_state import Wish  # noqa: E402

results = after.results
LAMA, ROREM, PAINTER = "lama-big", "rorem-sdxl", removal_plan.PAINTER  # what the setup gets, in this order
LAMP = [(400, 500), (800, 505), (1200, 500)]


def lamp():
    """The arm of a lamp before a plain wall, with its joint: (the photo, the wall, a stroke of the brush along it). Whether the
    arm alone is meant is not sure."""
    wall = Image.new("RGB", lines.PHOTO, (205, 212, 205))
    arm, _drawn = lines.line(wall, LAMP, 8, (45, 48, 52))
    ImageDraw.Draw(arm).ellipse((760, 480, 800, 530), fill=(35, 36, 40))
    return arm, wall, lines.brush(LAMP, 60)


def scratched(ways=(lines.WAY,), width=3, colour=lines.PAPER, wide=69):
    """A lively photo with a scratch, a cable or several wires: (the photo, the same without them, one stroke of a brush ``wide``
    px along the middle one)."""
    photo = picture = lines.scene()
    for way in ways:
        picture, _drawn = lines.line(picture, way, width, colour)
    return picture, photo, lines.brush(ways[len(ways) // 2], wide)


def person():
    """Somebody in a street, a tenth of the photo: (the photo, the street, the person)."""
    photo, somebody = lines.scene(), Image.new("L", lines.PHOTO)
    ImageDraw.Draw(somebody).rounded_rectangle((600, 160, 860, 800), radius=90, fill=255)
    picture = photo.copy()
    picture.paste((160, 60, 40), mask=somebody)
    return picture, photo, somebody


def violin(shadow=True):
    """A violin that hangs before a wall, with its shadow beside it: (the photo, the wall, the violin)."""
    photo, thing, _shade = projection.projected_scene()
    wall = Image.new("RGB", (160, 124), (140, 145, 150))
    draw = ImageDraw.Draw(wall)
    for y in range(0, 124, 6):
        draw.line((0, y, 159, y), fill=(88, 93, 98))
    wall = wall.resize(photo.size, Image.Resampling.NEAREST)
    return photo if shadow else Image.composite(photo, wall, thing), wall, thing


def shown(layer):
    """What a result paints over, in black and white, as large as the photo."""
    whole, mask = Image.new("L", results.SIZE), Image.frombytes("L", (layer.origin.width, layer.origin.height), layer.mask)
    whole.paste(mask.point(lambda value: 255 if value >= 128 else 0), (layer.origin.x, layer.origin.y))
    return whole


class PhotoCraft(after.Editor):
    """It takes masks for the results too, and fills a place by itself (what it saves is ``pixels``)."""

    def run(self, command, **p):
        done = ("select.loadSelection", "layer.layerMask.revealSelection", "select.saveSelection", "edit.contentAwareFill")
        return {} if command in done else super().run(command, **p)


class Press(after.Rig):
    """A removal from the press to the card, and + More after it."""

    def setUp(self):
        super().setUp()
        self.took = []  # (method, "line" or "all") of every picture that an engine was asked for
        self.during = lambda method, what: None  # runs while an engine works
        self.said = []  # why a press was refused
        self.answers = {}  # what Select's model says of the picture ("name"), and the masks it has for what it is asked for
        self.sharp = {}  # the share of the photo's resolution that a method draws at

    def open(self, picture, clean, paint, installed):
        """A photo with something painted over, on a computer that has the parts ``installed``."""
        for name, value in (("Editor", PhotoCraft), ("SIZE", picture.size)):
            patched = patch.object(results, name, value)
            patched.start()
            self.addCleanup(patched.stop)
        self.took.clear()
        svc, pc = self.service([results.pixel(3, "Background")])
        self.svc, self.clean, self.installed, self.marked, pc.pixels = svc, clean, installed, (picture, paint), clean.convert("RGBA")
        left, top, right, bottom = paint.getbbox()
        pc.select([left, top, right - left, bottom - top])
        svc._beginning, svc.tester, svc.setup, svc.watcher = threading.Lock(), None, None, None
        svc.app_for = lambda _mode: svc.app
        svc.app.installed_models = lambda _mode: [SimpleNamespace(id=method, name=removal_plan.short_label(method)) for method in self.installed]
        svc.app.removal_model_available = lambda: SimpleNamespace(id=LAMA) if LAMA in self.installed else None
        svc.app.source_label, svc.app.job_state, svc.app.generative_fill = lambda: "Studio", svc.state, self.draw
        svc.selection = SimpleNamespace(outlined=lambda *_a: None, outline=None, outlines=(), model=SimpleNamespace(questions=self.questions))
        svc.advice_sampler = SimpleNamespace(request=self.look)

        def read(image):
            if not image._snapshot:
                image._snapshot, image.chosen = (1, picture.convert("RGBA"), paint), paint
                image.source, image.read = (image._snapshot[1], (0, 0)), (list(pc.artist["history"]), image.steps)
            return image._snapshot[1:]

        svc.bridge._read_snapshot = read
        return svc

    def questions(self, *_a, **_k):
        if not self.answers:
            raise RuntimeError("there is no model for Select")
        return (lambda _picture, _question: self.answers["name"]), (lambda _picture, asked: [self.answers[asked]] if asked in self.answers else [])

    def draw(self, image, _prompt, _negative, variations, _strength, _seed, how, **_):
        """App.generative_fill with an engine whose pictures are all ``clean``."""
        chosen, bridge, line = self.svc.bridge._snapshot(image)[1], self.svc.bridge, getattr(image, "line", None)
        what = "line" if line is not None and lines.count(chosen) < 2 * lines.count(line.mask) else "all"
        self.took.append((removal_plan.short_label(LAMA if how == "active" else how), what))
        self.during(how, what)
        drawn = io.BytesIO()
        self.clean.save(drawn, "PNG", compress_level=1)
        mask = bridge.prepare_removal_mask(chosen.size, chosen.tobytes(), image=image)
        made = bridge.insert_results(image, [drawn.getvalue()] * variations, Rect(0, 0, *chosen.size), "Object Removal", 0.0, None, mask_pixels=mask)
        bridge.drawn_at(made, self.sharp.get(how, 1.0))
        return made

    def look(self, snapshot):
        """The colors around the marking, as SelectionSampler reads them in PhotoCraft."""
        picture = self.marked[0].convert("RGBA")
        found = selection_advice.inspect_pixels(picture.size, snapshot["selection"], lambda x, y: tuple(value / 255 for value in picture.getpixel((x, y))))
        return {"status": "ready", "key": snapshot["selectionKey"], "features": found}

    def panel(self):
        """As much of the Remove bar, with Automatic on it, as a press on Remove it and the menu of + More ask."""
        svc, value = self.svc, lambda what: SimpleNamespace(get=lambda: what)
        facts = {"models": {"remove": [(method, removal_plan.short_label(method)) for method in self.installed]}}
        return SimpleNamespace(
            service=svc, _model_ids=bar.removal_choices(facts, existing_server=svc.app.settings.remote_fibo), remove_scene=removal_advice.AUTO,
            _advice=svc.removal_advice(list(self.installed)), _model=lambda: "default", model_choice=value(""), variation_count=lambda _tool: 1,
            go=SimpleNamespace(disabled=False), tab=value("remove"), prompt=value(""), refresher=value({}), remove_cast=value(bool(self.answers)),
            watcher=SimpleNamespace(snapshot=svc.photocraft), settings_view=Mock(generation_options=dict), scope_params=lambda _tool: {},
            _say=lambda text, *_: text and self.said.append(text), _save_prefs=Mock(), _update=Mock())

    def job(self, press):
        """What ``press`` starts, up to the results on the card."""
        svc = self.svc
        with patch("roodini_photocraft.service.engine_link.for_app", return_value=None):
            with patch("roodini_photocraft.service.threading.Thread") as thread:
                press()
            self.assertEqual(self.said, [], "nothing was refused")
            thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
        svc._thread = None
        self.assertEqual(svc.state.state, "done", svc.state.message)
        return svc.layers

    def press(self):
        """Remove it."""
        return self.job(lambda: bar.Bar.generate(self.panel(), canvas=True))

    def menu(self):
        """What + More has above its list of methods, as {words: (the method, whether it takes all that was painted, or None)}."""
        here = self.panel()
        method = canvas_dropdown.next_method(self.svc, canvas_dropdown.repair_methods(here, self.svc.layers))[1]
        return {canvas_dropdown.ANOTHER: (method, None),
                **{words: (method, whole) for words, method, whole in canvas_dropdown.painted_ways(here._model_ids, self.svc.layers)}}

    def more(self, words):
        """An entry of + More."""
        (method, whole), here = self.menu()[words], self.panel()
        ws = SimpleNamespace(bar=here, active=True, pending=False, mode="remove", document_key=here.watcher.snapshot()["documentKey"],
                             notice=self.said.append, sync=Mock())
        return self.job(lambda: canvas_submit.add_repair(ws, method, all_painted=whole))

    def notes(self):
        """What stands under the results, the most important first."""
        return [text for text, _level in canvas_say.ordered(self.svc.state.notes)]


class WhatIsFinishedStays(Press):
    """Where it is not sure that only the line was meant, the line alone is one step more, between the patch without AI and the
    others. What stops the others leaves what is finished. What stops this one took it away."""

    def test_stop_and_use_this_one_while_the_line_alone_is_made(self):
        """The patch without AI is finished, the card offers Stop and use this one, and an engine works on the line. The button
        threw the patch away: "Cancelled. Nothing was changed."."""
        self.open(*lamp(), (LAMA, ROREM))
        offered = []

        def stop(_method, what):
            if what == "line":
                offered.append((self.svc.state.candidates_done, self.svc.state.stage[1]))
                self.svc.use_finished()
                raise GenerationCancelled("cancelled by the user")

        self.during = stop
        with self.subTest("the job"):
            self.press()
        self.assertEqual(offered, [(1, 2)], "one of two is finished, so the button is there")
        self.assertEqual([layer.label for layer in self.svc.layers], ["Local"])

    def test_a_computer_that_stops_answering_after_the_line(self):
        """The line alone had come from that computer. With the next picture the computer went, and the finished one with it. Where
        it went a picture later, the card spoke of one result too few."""
        gone = patch.object(service.Service, "_engine_lost", staticmethod(lambda _app, err: isinstance(err, BackendUnavailable)))
        cable = scratched(width=9, colour=(20, 20, 22), wide=90)
        for installed, finished in (((LAMA_ID, ROREM_ID), 1), ((LAMA_ID, ROREM_ID, FLUX3_KLEIN_ID, IDEOGRAM46_INT8_ID), 2)):
            def lost(_method, _what, finished=finished):
                if len(self.took) > finished:
                    raise BackendUnavailable("no answer")

            with self.subTest(finished=finished), gone:
                self.open(*cable, installed).app.settings.remote_fibo = True
                self.during = lost
                made = self.press()
                self.assertEqual((len(made), [layer.label for layer in made if layer.line]), (finished, ["LaMa"]))
                self.assertIn(service.LOST_LATER("Studio", finished, removal_plan.planned(0.08, installed)), self.notes())


class BeforeThePartForPeople(Press):
    """That part is still on its way, or the computer is too weak for it. LaMa is the best there is for a line, and yet a line fares
    worst here: for a place this large the bar sends one method in place of the plan, and the plan knows none."""

    def setting_up(self, *marked):
        """No part is here yet. The first is three minutes away, the one for people twelve."""
        svc = self.open(*marked, ())
        svc.setup = Mock(spec=Setup)
        svc.setup.wish = Wish(made=1.0, models=[LAMA, ROREM])
        svc.setup.beginner.return_value = svc.setup.once.return_value = True
        svc.setup.until.side_effect = {"small": "about 3 minutes", "people": "about 12 minutes"}.get
        self.press()
        self.assertEqual([layer.label for layer in svc.layers], ["Local"])
        return svc

    def test_the_line_and_all_of_it_are_shown_where_it_is_not_sure(self):
        """"Where Roodini is not sure, it shows both: the line alone, and all you painted over." With Automatic on the bar the cable
        went with all that lay beside it under the brush, and nothing said that there was another way."""
        cable = scratched(width=9, colour=(20, 20, 22), wide=90)
        self.assertFalse(scratch.find(cable[0], cable[2]).sure)
        self.open(*cable, (LAMA,))
        self.press()
        self.assertEqual(sorted(what for _method, what in self.took), ["all", "line"])
        self.assertEqual(sorted(layer.line for layer in self.svc.layers), [False, True])

    def test_all_i_painted_over_is_where_the_note_sends_them(self):
        """"Only the thin line under your brush was taken out. For all you painted over, press + More." The help names the entry, All I
        painted over. It was not there, and after a short line every other entry took the line again."""
        short = scratched([[(600, 500), (830, 506)]], wide=40)
        for named, marked, parts in (("a long scratch", scratched(), (LAMA,)), ("a short one", short, (LAMA,)), ("with the painter", scratched(), (LAMA, PAINTER))):
            with self.subTest(named):
                self.open(*marked, parts)
                self.press()
                self.assertEqual(self.notes(), [service.LINE_ONLY])
                self.assertIn(canvas_dropdown.ALL_PAINTED, self.menu())

    def test_another_try_goes_on_with_the_line(self):
        """The scratch was gone, the face it ran across was as it had been, and they wanted the skin a little better. Another try
        painted all of the broad stroke anew, and the face with it. The same when the AI had just come, and "Press + More" stood there."""
        for named, before, later in (("LaMa and the painter", (LAMA, PAINTER), (LAMA, PAINTER)), ("LaMa alone", (LAMA,), (LAMA,)), ("LaMa has just come", (), (LAMA,))):
            with self.subTest(named):
                self.open(*scratched(), before)
                self.assertEqual([layer.line for layer in self.press()], [True])
                self.installed = later
                self.assertEqual([layer.line for layer in self.more(canvas_dropdown.ANOTHER)], [True, True])

    def test_a_scratch_under_a_wide_brush_is_nothing_large(self):
        """While the setup ran, the patch without AI took the scratch out. "The AI for people and large things will be here in about 12
        minutes", said the card. The part that does a scratch well was there in three."""
        svc = self.setting_up(*scratched())
        self.assertTrue(svc.layers[0].line)
        self.assertFalse(svc.results_wait_for_people())
        self.assertIn(setup_words.WITHOUT_AI.format(soon="about 3 minutes"), self.notes())

    def test_nobody_is_sent_to_more_with_something_large(self):
        """The patch had melted a whole person, and the part for small things came. "The AI is here. Press + More, and it tries the same
        spot." It did, and left fog. What was marked is not kept once the result is in the photo, so it was never large."""
        svc = self.setting_up(*person())
        self.assertIn(setup_words.WITHOUT_AI_LARGE.format(soon="about 12 minutes"), self.notes())
        self.assertTrue(svc.results_wait_for_people())

    def test_more_says_which_method_is_not_made_for_it(self):
        """"+ More says which one is too large or too small for your marking." Not here, where a whole person is left to LaMa and to the
        patch without AI: the menu had them without a word, for only the plan measures what was marked and looks around it."""
        for named, before, later, method, why in (("LaMa has just come", (), (LAMA,), "default", repair_fit.TOO_LARGE),
                                                  ("LaMa alone", (LAMA,), (LAMA,), removal_plan.TEXTURE_REMOVAL, repair_fit.NOT_PLAIN)):
            with self.subTest(named):
                self.open(*person(), before)
                self.press()
                self.installed = later
                offers = canvas_dropdown.repair_methods(self.panel(), self.svc.layers)
                self.assertEqual({key: reason for _label, key, _again, reason in repair_fit.in_order(self.svc, offers)}[method], why)


class ALine(Press):
    def test_a_ball_beside_the_scratch_goes_as_it_goes_alone(self):
        """They painted over a scratch and a ball, and pressed Remove once. "Only the thin line under your brush was taken out", said the
        card. The ball had gone too, but for the slice the brush had missed, and its shadow lay on the lawn."""
        photo = lines.scene()
        ball, shade, paint = (Image.new("L", photo.size) for _ in range(3))
        ImageDraw.Draw(ball).ellipse((300, 600, 420, 720), fill=255)
        ImageDraw.Draw(shade).ellipse((330, 690, 520, 742), fill=255)
        ImageDraw.Draw(paint).ellipse((300, 600, 400, 725), fill=255)
        picture = photo.copy()
        picture.paste(photo.point(lambda value: value // 3), mask=shade)
        picture.paste((190, 40, 30), mask=ball)
        for named, both in (("the ball alone", False), ("the ball and the scratch", True)):
            if both:
                picture, _drawn = lines.line(picture, lines.WAY, 3, lines.PAPER)
                paint = ImageChops.lighter(paint, lines.brush(lines.WAY, 69))
            self.open(picture, photo, paint, (LAMA, ROREM))
            self.answers = {"name": "ball", "the ball": ball, "the shadow of the ball": shade}
            made = self.press()
            with self.subTest(named, of="what is said"):
                self.assertNotIn(service.LINE_ONLY, self.notes())
            for what, thing in (("the ball", ball), ("its shadow", shade)):
                with self.subTest(named, of=what):
                    self.assertIsNone(ImageChops.subtract(thing, shown(made[0])).getbbox())

    def test_another_try_suits_what_the_last_result_took(self):
        """+ More goes on with the line or with all that was painted, whatever came last. But Another try chose the method by the
        first run: for all of it the one that had just made one, and for a line the painter, which leaves a pale band along it."""
        with self.subTest("all that was painted, after a sure line"):
            self.open(*scratched(), (LAMA, ROREM, PAINTER))
            self.press()
            self.more(canvas_dropdown.ALL_PAINTED)
            made = self.took[-1][0]
            self.assertEqual(self.took, [("LaMa", "line"), ("RORem", "line"), (made, "all")])
            self.more(canvas_dropdown.ANOTHER)
            self.assertEqual(self.took[-1][1], "all")
            self.assertNotEqual(self.took[-1][0], made, "a second try with it was the first one again")
        with self.subTest("the line, after one that was not sure"):
            self.open(*lamp(), (LAMA, ROREM, PAINTER))
            self.press()
            self.more(canvas_dropdown.LINE_ALONE)
            self.more(canvas_dropdown.ANOTHER)
            self.assertEqual(self.took[-1][1], "line")
            self.assertNotEqual(self.took[-1][0], removal_plan.short_label(PAINTER))

    def test_a_thin_brush_is_not_looked_at_many_times_as_large_as_the_photo(self):
        """"Take a brush hardly wider than the scratch", says the help. Along a long one the look for the line then took eight seconds
        in place of 0.3, with "Starting..." on the card, and Cancel was not heard: to see whether the stroke had been filled by going
        back and forth, it was blown up to 70 megapixels."""
        way = [(20, 40), (700, 420), (1500, 980)]
        picture, _drawn = lines.line(lines.scene(), way, 2, (20, 20, 20))
        looked_at = []

        def disc(mask, _radius):
            looked_at.append(mask.width * mask.height)
            return Image.new("L", mask.size)

        with patch.object(scratch, "_disc", disc):
            for wide in (69, 8, 5):
                with self.subTest(brush=wide):
                    looked_at.clear()
                    scratch.find(picture, lines.brush(way, wide, off=0.0))
                    self.assertLessEqual(max(looked_at, default=0), 4 * picture.width * picture.height)


class WhatIsLeftOfIt(Press):
    def test_another_try_is_not_the_method_that_has_just_failed(self):
        """RORem left the person standing, so its result was not shown. "Not right? Press + More to try another way." And Another try
        took RORem once more, for it had made none of the results on the card: there the person stood."""
        street = person()

        def left(how, _what):
            self.clean = street[0] if how == ROREM else street[1]

        def failed(how, _what):
            if how == ROREM:
                raise RuntimeError("out of memory")

        for named, during in (("it left the person", left), ("it ran out of memory", failed)):
            with self.subTest(named):
                self.open(*street, (LAMA, ROREM, PAINTER))
                self.during = during
                self.assertEqual([layer.label for layer in self.press()], ["DreamShaper"])
                stands = self.more(canvas_dropdown.ANOTHER)[-1].rgba == street[0].convert("RGBA").tobytes()
                self.assertFalse(stands, "the person is still there")

    def test_nobody_is_sent_to_more_for_what_was_not_marked(self):
        """A man was painted over, and not his hand on the far side of a post. "Part of it may still be there. Press + More to try
        another way": it takes what was marked, whatever the method, and the hand is not."""
        picture, street, body = person()
        man = body.copy()
        ImageDraw.Draw(man).ellipse((1000, 420, 1080, 500), fill=255)
        picture.paste((160, 60, 40), mask=man)
        self.open(picture, street, body, (LAMA, ROREM, PAINTER))
        self.answers = {"name": "man", "the man": man}
        self.press()
        sent = [text for text in self.notes() if "Press + More" in text]
        made = self.more(canvas_dropdown.ANOTHER)
        self.assertFalse(sent and ImageChops.subtract(man, shown(made[-1])).getbbox(), sent)

    def test_what_the_brush_missed_goes_too(self):
        """The end of the neck was not painted over. Without a shadow it went along with the violin. With one that was found by its
        shape it stayed on the wall, and nothing was said."""
        for shadow in (False, True):
            with self.subTest(shadow=shadow):
                photo, wall, thing = violin(shadow)
                paint = thing.copy()
                ImageDraw.Draw(paint).rectangle((0, 0, 640, 52), fill=0)
                self.open(photo, wall, paint, (LAMA, ROREM))
                self.answers = {"name": "violin", "the violin": thing}
                made = self.press()
                self.assertEqual([layer.cast for layer in made], ["shadow" if shadow else ""] * len(made))
                for layer in made:
                    self.assertIsNone(ImageChops.subtract(thing, shown(layer)).getbbox(), layer.label)


class TheCardAfterMore(Press):
    def test_what_was_said_of_the_first_results_is_not_said_of_the_new_one(self):
        """The notes of both runs stand together now, and only a few say which result they are about. Automatic finds a shadow by its
        shape, a method of + More does not: it lay on the wall in the new result, under "Its shadow was removed too." and "No shadow was
        found." The new one was perfect, under "Part of it may still be there. Press + More". And of two: "This is the result"."""
        with self.subTest("the shadow"):
            photo, wall, thing = violin()
            self.open(photo, wall, thing, (LAMA, ROREM))
            self.answers = {"name": "violin", "the violin": thing}
            self.press()
            self.assertEqual(self.notes(), [cast.notice("shadow")])
            self.more(canvas_dropdown.ANOTHER)
            self.assertFalse({cast.notice("shadow"), cast.NOT_FOUND}.issubset(self.notes()), self.notes())
        self.answers = {}
        picture, street, somebody = person()
        with self.subTest("what is left"):
            self.open(picture, picture, somebody, (LAMA, ROREM, PAINTER))
            self.press()
            self.assertEqual(self.notes(), [service.SOME_LEFT])
            self.clean = street
            self.more(canvas_dropdown.ANOTHER)
            self.assertNotIn(service.SOME_LEFT, self.notes())
        with self.subTest("stopped early"):
            self.open(picture, street, somebody, (LAMA, ROREM, PAINTER))

            def stop(_method, _what):
                if len(self.took) == 2:
                    self.svc.use_finished()
                    raise GenerationCancelled("cancelled by the user")

            self.during = stop
            self.press()
            self.assertEqual(self.notes(), [service.STOPPED_EARLY(1)])
            self.during = lambda _method, _what: None
            self.assertEqual(len(self.more(canvas_dropdown.ANOTHER)), 2)
            self.assertNotIn(service.STOPPED_EARLY(1), self.notes())

    def test_keep_its_shadow_is_made_as_the_result_that_is_shown(self):
        """A ball on the lawn: they look at LaMa's result, like it, and want its shadow back. It came with another method, for the
        menu calls LaMa "LaMa (default)" on this computer, and that is not the name under the picture."""
        photo = lines.scene()
        ball, shade = Image.new("L", photo.size), Image.new("L", photo.size)
        ImageDraw.Draw(ball).ellipse((600, 500, 690, 590), fill=255)
        ImageDraw.Draw(shade).ellipse((640, 562, 770, 600), fill=255)
        picture = photo.copy()
        picture.paste(photo.point(lambda value: value // 3), mask=shade)
        picture.paste((190, 40, 30), mask=ball)
        self.open(picture, photo, ball, (LAMA, ROREM))
        self.answers = {"name": "ball", "the ball": ball, "the shadow of the ball": shade}
        made = self.press()
        self.assertEqual([(layer.label, layer.cast) for layer in made], [("RORem", "shadow"), ("LaMa", "shadow")])
        for number, layer in enumerate(made):
            with self.subTest(shown=layer.label):
                self.svc.state.shown = number
                ws = SimpleNamespace(bar=self.panel(), add_repair=Mock(), notice=Mock())
                canvas_dropdown.keep_shadow(ws)
                method = ws.add_repair.call_args.args[0]
                self.assertEqual(removal_plan.short_label(LAMA if method == "default" else method), layer.label)

    def test_the_one_that_is_said_to_be_first_is_first(self):
        """Their own record brings DreamShaper to the front, and the card says so. Then the sharper one goes before it."""
        photo = lines.scene()
        picture, thing = photo.copy(), Image.new("L", photo.size)
        ImageDraw.Draw(thing).rectangle((500, 400, 760, 580), fill=255)
        ImageDraw.Draw(picture).rectangle((510, 410, 750, 570), fill=(150, 40, 40))
        self.open(picture, photo, thing, (LAMA, ROREM, PAINTER))
        self.sharp = {ROREM: 0.5, PAINTER: 0.25}  # as they draw a large place in a large photo
        row = {"t": 1, "kept": "DreamShaper", "offered": ["RORem", "DreamShaper"], "automatic": True, "share": 0.03, "kind": keep_order.removal_kind(0.03)}
        (self.profile / "removal-choices.jsonl").write_text(f"{json.dumps(row)}\n" * 4, encoding="utf-8")
        first = self.press()[0].label
        said = [text for text in self.notes() if " is shown first" in text]
        self.assertEqual([text for text in said if not text.startswith(first)], [], f"{first} is the first")


if __name__ == "__main__":
    unittest.main()
