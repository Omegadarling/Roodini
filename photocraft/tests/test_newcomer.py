# SPDX-License-Identifier: Apache-2.0
"""A removal does not park a new car where the container stood (``newcomer``)."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageChops, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini")]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_auto_removal as auto  # noqa: E402
import test_canvas_results as review_cards  # noqa: E402
import test_v54_work as work  # noqa: E402
from roodini_photocraft import canvas_results, canvas_say, newcomer, outcome, point_at, reach, removal_plan  # noqa: E402
from roodini_photocraft.bridge import PCImage  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.removal_check import RemovalChecks  # noqa: E402
from roodini_photocraft.selection_advice import picture_key  # noqa: E402
from roodini_photocraft.selection_cache import Cut  # noqa: E402
from roodini_photocraft.service import NOT_RIGHT, Service, _note_level  # noqa: E402

from roodini.backend import GenerationCancelled  # noqa: E402

ROREM, PAINTER = "rorem-sdxl", removal_plan.PAINTER
SIZE = (600, 400)
CONTAINER = (200, 120, 360, 260)
BLACK, WHITE, SILVER, RED = (20, 20, 24), (240, 240, 244), (180, 184, 190), (220, 30, 30)
CARS = (BLACK, WHITE, SILVER, RED)  # the colours Select's model knows as cars


_noise = Image.effect_noise((SIZE[0] // 4, SIZE[1] // 4), 160).resize(SIZE, Image.Resampling.NEAREST)
GROUND = Image.merge("RGB", [_noise.point([min(210, max(50, value)) + low for value in range(256)]) for low in (0, 1, 2)])


def yard(*cars):
    """A yard, busy enough that nobody can tell a thing from the ground by its pixels, with ``cars``: (box, colour)."""
    picture = GROUND.copy()
    draw = ImageDraw.Draw(picture)
    for box, colour in cars:
        draw.rectangle(box, fill=colour)
    return picture


BEHIND = ((330, 160, 420, 240), BLACK)  # what shows of it right of the container is 60 px wide
IN_FRONT = ((20, 100, 199, 300), SILVER)  # his own car
EMPTY = yard(BEHIND, IN_FRONT)
PHOTO = EMPTY.copy()
ImageDraw.Draw(PHOTO).rectangle(CONTAINER, fill=(30, 60, 170))


def marking(box=CONTAINER):
    mask = Image.new("L", SIZE)
    ImageDraw.Draw(mask).rectangle(box, fill=255)
    return mask


def result(*cars, ground=EMPTY, whole=False):
    """The photo with a repair of the hole: the yard, the car behind as the container cut it off (or ``whole``), ``cars``."""
    made = ground.copy() if whole else Image.composite(yard(IN_FRONT), ground, marking())
    draw = ImageDraw.Draw(made)
    for box, colour in cars:
        draw.rectangle(box, fill=colour)
    return Image.composite(made, PHOTO, marking())


NEW_CAR = ((215, 150, 345, 245), WHITE)
OTHER_CAR = ((210, 140, 300, 250), RED)


class Model:
    """Select's model, which knows cars by their colours. ``asked``: the pictures it was shown."""

    def __init__(self):
        self.asked = []

    def segment(self, view, words):
        assert words == newcomer.KINDS
        self.asked.append(view)
        found = []
        for colour in CARS:
            planes = [plane.point([255 if value == want else 0 for value in range(256)]) for plane, want in zip(view.split(), colour, strict=True)]
            mask = ImageChops.darker(ImageChops.darker(planes[0], planes[1]), planes[2])
            if mask.histogram()[255] > 50:
                found.append(mask)
        return found


class Merging(Model):
    """As Select's model does with friends who stand arm in arm: with all of them in the view they are one thing."""

    def segment(self, view, words):
        found = super().segment(view, words)
        if len(found) < 2 or view.width < 250:
            return found
        whole = found[0]
        for one in found[1:]:
            whole = ImageChops.lighter(whole, one)
        return [whole]


class TheLook(unittest.TestCase):
    def setUp(self):
        self.model = Model()
        self.look = newcomer.Newcomers(PHOTO, marking(), marking(), self.model.segment)

    def test_a_new_car_and_an_empty_place(self):
        self.assertEqual(self.look.came(result()), "")
        self.assertEqual(self.look.came(result(NEW_CAR)), newcomer.LARGE_ONE)
        self.assertEqual(len(self.model.asked), 2, "the photo is not asked about where the answer is plain without it")
        for _twice in range(2):
            self.assertEqual(self.look.came(result(((215, 150, 285, 215), WHITE))), newcomer.SMALL_ONE)
        self.assertEqual(len(self.model.asked), 5, "and once only")

    def test_the_car_behind_may_be_whole_now(self):
        """The container hid most of it: that is what stood there, and no car the program has made up. One that fills the
        place is none the less in it."""
        photo = yard(((340, 170, 380, 240), BLACK), IN_FRONT)
        ImageDraw.Draw(photo).rectangle(CONTAINER, fill=(30, 60, 170))
        look = newcomer.Newcomers(photo, marking(), marking(), self.model.segment)
        for left, colour, wanted in ((290, BLACK, False), (290, RED, True), (210, BLACK, True)):
            made = Image.composite(yard(), photo, marking())
            ImageDraw.Draw(made).rectangle((left, 170, 380 if colour is BLACK else 359, 240), fill=colour)
            self.assertEqual(bool(look.came(made)), wanted, (left, colour))

    def test_what_stands_beside_the_hole_or_is_small_is_none(self):
        self.assertFalse(self.look.came(result(((320, 200, 359, 240), WHITE))), "a small one")
        self.assertFalse(self.look.came(result(((200, 120, 260, 260), SILVER))), "his own car reaches a little further")

    def test_a_stranger_among_friends(self):
        """She stood arm in arm with the friend beside her, and was shown: the two were one thing, two thirds of it
        outside the hole."""
        left, right, new = ((60, 110, 199, 262), SILVER), ((361, 112, 500, 264), BLACK), ((205, 125, 361, 258), WHITE)
        model, friends = Merging(), yard(left, right)
        photo = friends.copy()
        ImageDraw.Draw(photo).rectangle(CONTAINER, fill=(30, 60, 170))
        look = newcomer.Newcomers(photo, marking(), marking(), model.segment)
        self.assertEqual(look.came(yard(left, right, new)), newcomer.LARGE_ONE)
        self.assertEqual(look.came(friends), "")
        # The pick had left out his feet: she stands on them, just past the edge of the close view.
        self.assertEqual(look.came(yard(left, right, new, ((260, 258, 290, 330), WHITE))), newcomer.LARGE_ONE)
        self.assertIsNone(look.hidden(), "nobody stands behind, and nobody is to go with him")

    def test_the_armchair_somebody_sat_in_is_nothing_new(self):
        """It fills the place, and is the thing around it: it goes on past the edge of the close view."""
        chair = ((120, 90, 440, 290), RED)
        photo = yard(chair)
        ImageDraw.Draw(photo).rectangle(CONTAINER, fill=(30, 60, 170))
        look = newcomer.Newcomers(photo, marking(), marking(), self.model.segment)
        self.assertEqual(look.came(yard(chair)), "")
        # The door behind a bin: the photo shows no such thing, because the model took the two for one.
        look._photo = []
        self.assertEqual(look.came(yard(chair)), "")

    def test_a_shadow_that_went_along_counts_as_the_hole(self):
        """The painter filled the container's place and that of its shadow with one black board."""
        gone, made = marking((200, 120, 360, 380)), PHOTO.copy()
        ImageDraw.Draw(made).rectangle((205, 125, 355, 370), fill=RED)
        self.assertFalse(newcomer.Newcomers(PHOTO, marking(), marking(), self.model.segment).came(made))
        self.assertTrue(newcomer.Newcomers(PHOTO, marking(), gone, self.model.segment).came(made))

    def test_only_what_sticks_out_from_behind_is_hidden_from_the_painter(self):
        hidden = self.look.hidden()
        self.assertEqual(hidden.size, SIZE)
        for spot, there in (((400, 200), True), ((100, 200), False), ((280, 200), False), ((500, 200), False)):
            self.assertEqual(hidden.getpixel(spot) > 127, there, spot)
        for what, beside in (
                ("far away", (500, 300, 560, 380)), ("the next bottle in the row", (372, 122, 440, 258)),
                ("a calendar whose corner is close", (362, 60, 440, 123)), ("somebody in front of it", (330, 180, 420, 300)),
                ("half of somebody, whose other half is not in the view", (340, 160, 520, 250))):
            photo = yard((beside, BLACK))
            if what != "somebody in front of it":
                ImageDraw.Draw(photo).rectangle(CONTAINER, fill=(30, 60, 170))
            self.assertIsNone(newcomer.Newcomers(photo, marking(), marking(), self.model.segment).hidden(), what)

    def test_the_marking_at_the_edge_of_a_large_photo(self):
        photo = PHOTO.resize((3000, 2000), Image.Resampling.NEAREST)
        look = newcomer.Newcomers(photo, marking().resize(photo.size), marking().resize(photo.size), self.model.segment)
        look._others()
        self.assertLessEqual(max(self.model.asked[-1].size), 1536)
        self.assertGreater(look.hidden().getpixel((2000, 1000)), 127)


    def test_each_question_has_a_time_of_its_own(self):
        """The first answer took 26 of the 30 seconds that all of them had, and nobody looked at the other result."""
        given, answers = [], [RuntimeError("timed out"), [], []]

        def within(seconds):
            given.append(seconds)

            def segment(_picture, _words):
                answer = answers.pop(0)
                if isinstance(answer, Exception):
                    raise answer
                return answer
            return segment

        segment = newcomer.patiently(within, 25.0)
        with self.assertRaises(RuntimeError):
            segment(None, "")
        for _again in range(2):
            segment(None, "")
        self.assertEqual(given, [25.0, 25.0, newcomer.NEXT])
        self.assertEqual([newcomer.first_wait(took) for took in (0, 18, 90, 600)], [newcomer.FIRST, newcomer.FIRST, 30, 60])

    def test_what_mark_them_adds(self):
        """What was marked goes along where it is not selected any more, and nothing goes into a photo of another size."""
        behind = self.look.behind(self.look.hidden(), outcome.SOMETHING_NEW)
        now = {"width": SIZE[0], "height": SIZE[1], "hasSelection": True, "selectionBounds": [200, 120, 161, 141]}
        inside, beside = (280, 200), (400, 200)
        for doc, marked in ((now, False), (now | {"selectionBounds": [10, 10, 40, 40]}, True), (now | {"hasSelection": False}, True)):
            cut = behind.for_picture(doc)
            self.assertEqual((cut.getpixel(inside) > 127, cut.getpixel(beside) > 127), (marked, True), doc)
        self.assertIsNone(behind.for_picture(now | {"width": 500}))
        self.assertTrue(self.look.same_place(behind))
        elsewhere = newcomer.Newcomers(PHOTO, marking((20, 100, 199, 300)), marking(), self.model.segment)
        self.assertFalse(elsewhere.same_place(behind))


class TheResults(unittest.TestCase):
    """``Service._remove_candidates`` with RORem and the painter of the starter models."""

    def run_auto(self, *painted, eraser=None, behind=True, model=None, select=None):
        self.seen, self.model, self.asked_for = [], model or Model(), []
        pictures = {ROREM: [eraser or result()], PAINTER: list(painted)}
        svc = auto.service(Path("unused"), {}, ())
        svc.bridge = SimpleNamespace(profile=Path("unused"), _snapshot=lambda image: (
            (PHOTO if behind else self.alone).convert("RGBA"), image.widened if image.widened is not None else marking()),
            removal_border=lambda image, selection, origin: self.border(image, selection, origin))

        def generative_fill(image, _prompt, _negative, n, _strength, seed, how, remove=False, as_picked=False):
            self.seen.append((how, seed, image.widened, image.exact))
            layers = []
            for _each in range(n):
                made = pictures[how].pop(0)
                if isinstance(made, BaseException):
                    raise made
                layer = auto.staged(made, marking())
                layer.origin, layer.mask = auto.Rect(0, 0, *SIZE), (image.widened or marking()).tobytes()
                layers.append(layer)
            image.layers.extend(layers)
            image.pending = list(layers)
            return layers

        svc.app.generative_fill = generative_fill
        svc.app.installed_models = lambda _mode: [SimpleNamespace(id=i, name=i) for i in (ROREM, PAINTER)]
        svc._kept_first = lambda kept, _kind: kept
        svc.selection = select or SimpleNamespace(outlined=lambda *_a: None, model=SimpleNamespace(
            questions=lambda _app, _cancel, seconds: self.asked_for.append(seconds) or (None, self.model.segment)))
        self.svc, self.pictures = svc, pictures
        return self.run_again()

    def run_again(self, method=removal_plan.AUTO_REMOVAL, *made, more=False):
        """One more removal of the container, with ``method``. ``more``: + More, while the results wait."""
        svc = self.svc
        self.pictures.get(method, []).extend(made)
        svc.layers = [object()] if more else []
        self.image = PCImage(svc.bridge, "yard.jpg", 0)
        self.image._snapshot, self.image.exact = (1, PHOTO.convert("RGBA"), marking()), marking()
        svc.state.notices, svc.state.notes = [], []
        with patch.object(RemovalChecks, "object_remains", lambda _self, layer: False), \
                patch("roodini_photocraft.cloud_jobs.fill", return_value=None), patch.object(svc, "_know_outline", create=True), \
                patch.object(svc, "_take_line", return_value=False), patch.object(svc, "_by_hand", return_value=False):
            return svc._remove(self.image, {"removal": method, "cast": False}, 7, 1, more=more)

    alone = yard()
    ImageDraw.Draw(alone).rectangle(CONTAINER, fill=(30, 60, 170))

    @staticmethod
    def border(_image, selection, _origin):
        return selection

    def labels(self, layers):
        return [layer.label for layer in layers]

    def test_a_car_the_painter_parked_there_is_not_shown(self):
        layers = self.run_auto(result(NEW_CAR))
        self.assertEqual(self.labels(layers), ["RORem"])
        self.assertEqual(self.svc.state.notices, [NOT_RIGHT])
        self.assertEqual(self.image.layers, layers, "it is not kept in the background either")

    def test_two_results_that_look_alike_cost_no_question(self):
        self.assertEqual(self.labels(self.run_auto(result())), ["RORem", "DreamShaper"])
        self.assertEqual((self.model.asked, self.svc.state.notices), ([], []))

    def test_another_empty_yard_stays(self):
        """The painter's differs, but nothing stands there: that is what a second way is for."""
        other = result(((205, 125, 355, 255), (60, 130, 60)))
        self.assertEqual(self.labels(self.run_auto(other)), ["RORem", "DreamShaper"])
        self.assertEqual((len(self.model.asked), self.svc.state.notices), (1, []))

    def test_where_both_have_a_car_the_card_says_what_helps(self):
        layers = self.run_auto(result(NEW_CAR), eraser=result(OTHER_CAR))
        self.assertEqual((self.labels(layers), len(self.seen)), (["RORem", "DreamShaper"], 2), "a third one would double the time")
        self.assertEqual(self.asked_for, [newcomer.FIRST, newcomer.NEXT, newcomer.NEXT])
        self.assertEqual(self.svc.state.notices, [outcome.SOMETHING_NEW])
        self.assertEqual(self.image.layers, layers)
        self.assertEqual(_note_level(outcome.SOMETHING_NEW), "warn")
        cut = self.svc.behind.cut.image()
        self.assertGreater(cut.getpixel((400, 200)), 127, "Mark them marks the car behind")
        self.assertEqual(cut.getpixel((100, 200)), 0, "and not his own")

    SMALL = ((300, 170, 359, 240), RED)

    def test_a_small_car_in_the_erasers_result(self):
        """It can be one that stuck out from behind and is whole now, or a new one: the result stays, and the line says
        what helps if it is new. Where nothing stands behind, + More is what is left."""
        layers = self.run_auto(result(NEW_CAR), eraser=result(self.SMALL))
        self.assertEqual((self.labels(layers), len(self.seen), self.svc.state.notices), (["RORem"], 2, [outcome.MAYBE_NEW]))
        self.assertEqual(self.svc.behind.words, outcome.MAYBE_NEW)
        self.assertEqual(_note_level(outcome.MAYBE_NEW), "warn")
        layers = self.run_auto(result(NEW_CAR), eraser=result(self.SMALL), behind=False)
        self.assertEqual((self.labels(layers), self.svc.state.notices, self.svc.behind), (["RORem"], [NOT_RIGHT], None))

    def test_nothing_is_said_of_things_behind_where_there_are_none(self):
        layers = self.run_auto(result(NEW_CAR), eraser=result(OTHER_CAR), behind=False)
        self.assertEqual((self.labels(layers), len(self.seen)), (["RORem", "DreamShaper"], 2))
        self.assertEqual((self.svc.state.notices, self.svc.behind), ([NOT_RIGHT], None))

    def test_the_results_stay_when_nobody_can_be_asked(self):
        def questions(*_a, **_k):
            raise RuntimeError("Select's model is not here yet")

        layers = self.run_auto(result(NEW_CAR), select=SimpleNamespace(outlined=lambda *_a: None, model=SimpleNamespace(questions=questions)))
        self.assertEqual((self.labels(layers), self.svc.state.notices), (["RORem", "DreamShaper"], []))

    def test_a_question_that_comes_back_too_late_does_not_bring_the_car_back(self):
        model, ask = Model(), Model().segment

        def segment(view, words):
            model.asked.append(view)
            if len(model.asked) in model.late:  # the painter's result was looked at, the eraser's not in time
                raise RuntimeError("timed out waiting for the backend")
            return ask(view, words)

        model.segment = segment
        # Two cars came, nobody looked at the second one, and + More was all the card offered: a third car.
        for model.late, words in (((2,), outcome.MAYBE_NEW), ((2, 3), NOT_RIGHT)):
            model.asked.clear()
            layers = self.run_auto(result(NEW_CAR), eraser=result(OTHER_CAR), model=model)
            self.assertEqual((self.labels(layers), self.svc.state.notices), (["RORem"], [words]))
            self.assertEqual(self.svc.behind is None, words == NOT_RIGHT)
        # Both have a car in them, and what stands behind was not said in time: the line comes all the same.
        model.late = (3,)
        model.asked.clear()
        layers = self.run_auto(result(NEW_CAR), eraser=result(OTHER_CAR), model=model)
        self.assertEqual((self.labels(layers), self.svc.state.notices), (["RORem", "DreamShaper"], [outcome.SOMETHING_NEW]))
        self.assertIsNone(self.svc.behind.for_picture({"width": SIZE[0], "height": SIZE[1]}))

    def test_more_results_with_a_car_leave_the_line_there(self):
        """+ More brought a third car, and the one line that helps was gone with its button."""
        self.run_auto(result(NEW_CAR), eraser=result(OTHER_CAR))
        found = self.svc.behind
        for made, still in ((result(NEW_CAR), True), (result(self.SMALL), True), (result(), False)):
            self.assertEqual(len(self.run_again(ROREM, made, more=True)), 1)
            self.assertEqual(self.svc.state.notices, [outcome.SOMETHING_NEW] if still else [])
            self.assertIs(self.svc.behind, found if still else None)

    def test_more_results_nobody_can_look_at_leave_it_there_too(self):
        self.run_auto(result(NEW_CAR), eraser=result(OTHER_CAR))
        self.model.segment = Mock(side_effect=RuntimeError("timed out waiting for the backend"))
        self.run_again(ROREM, result(NEW_CAR), more=True)
        self.assertEqual(self.svc.state.notices, [outcome.SOMETHING_NEW])
        self.model.segment.side_effect = GenerationCancelled("Selection cancelled.")
        self.svc.state.cancel_requested = True
        with self.assertRaises(GenerationCancelled):
            self.run_again(ROREM, result(NEW_CAR), more=True)

    def test_a_new_removal_knows_nothing_of_it(self):
        self.run_auto(result(NEW_CAR), eraser=result(OTHER_CAR))
        asked = len(self.model.asked)
        self.run_again(ROREM, result())
        self.assertEqual((self.svc.state.notices, self.svc.behind, len(self.model.asked)), ([], None, asked))

    def test_cancel_ends_it_and_stop_and_use_keeps_what_is_there(self):
        for flag, wanted in (("cancel_requested", None), ("use_finished", ["RORem", "DreamShaper"])):
            model = Model()

            def segment(view, _words, flag=flag):
                setattr(self.svc.state, flag, True)
                raise GenerationCancelled("Selection cancelled.")

            model.segment = segment
            if wanted is None:
                with self.assertRaises(GenerationCancelled):
                    self.run_auto(result(NEW_CAR), model=model)
            else:
                self.assertEqual(self.labels(self.run_auto(result(NEW_CAR), model=model)), wanted)

    def test_only_the_painter_is_looked_at(self):
        """The models of a strong computer hardly ever do it, and each question takes its time."""
        svc, checks = Service.__new__(Service), Mock()
        kept = [object(), object()]
        self.assertEqual(svc._without_newcomers(None, None, 7, checks, kept, [ROREM, "lama-big"], [], []), (kept, [ROREM, "lama-big"]))
        self.assertEqual(svc._without_newcomers(None, None, 7, checks, kept, ["lama-big", PAINTER], [], []), (kept, ["lama-big", PAINTER]))
        checks.differ.assert_not_called()

    def test_results_differ_or_do_not(self):
        checks = RemovalChecks(PHOTO, marking())
        one, same, other = (auto.staged(picture, marking()) for picture in (result(), result(), result(NEW_CAR)))
        for layer in (one, same, other):
            layer.origin = auto.Rect(0, 0, *SIZE)
        self.assertFalse(checks.differ(same, one))
        self.assertTrue(checks.differ(other, one))
        self.assertFalse(checks.differ(SimpleNamespace(rgba=None), one))
        line = Image.new("L", SIZE)
        ImageDraw.Draw(line).line((50, 50, 500, 90), fill=255, width=6)
        self.assertFalse(RemovalChecks(PHOTO, line).differ(other, one))


class MarkThem(review_cards.ReviewTests):
    """The button under *Something new stands there*: the results go, and what else stands there is marked too."""

    HERE = ("C:/photos/yard.jpg", "yard.jpg", *SIZE)

    def setUp(self):
        super().setUp()
        self.ws.open_tool, self.ws.bar = Mock(return_value=True), self.bar
        self.bar.select_view_panel = SimpleNamespace(operation="replace")
        self.ws.picks, self.behind = Mock(), Cut(marking((361, 160, 420, 240)))
        self.service.mark_behind.return_value = "", (self.behind, self.HERE)
        self.service.aside_words = Mock(return_value="The results are gone.")
        begins = patch.object(point_at, "begin", return_value=True)
        self.begin = begins.start()
        self.addCleanup(begins.stop)

    def press(self):
        review = canvas_results.results(self.card).__self__
        self.service.state.notes = [(outcome.SOMETHING_NEW, "warn")]
        review.refresh()
        review.line.buttons["mark"].invoke()
        self.run_callback()

    def test_the_notes_have_the_button(self):
        for text in (outcome.SOMETHING_NEW, outcome.MAYBE_NEW):
            self.assertEqual(canvas_say.answers(text), ("mark",))
        self.assertIn("mark", outcome.ACTIONS)

    def test_it_puts_the_results_away_and_marks_them(self):
        """He was in Select then, with nine buttons and no Remove it."""
        self.press()
        self.service.mark_behind.assert_called_once_with()
        self.begin.assert_called_once_with(self.ws, "remove", more=True)
        pick = self.ws.picks.add.call_args.args[0]
        self.assertEqual((pick.action, pick.operation, pick.lit, pick.picture), ("parts", "add", self.behind, self.HERE))

    def test_where_nothing_is_known_to_stand_there_they_click_it(self):
        self.service.mark_behind.return_value = "", (None, self.HERE)
        self.press()
        self.begin.assert_called_once_with(self.ws, "remove", more=True)
        self.ws.picks.add.assert_not_called()

    def test_without_its_picture_in_front_nothing_opens(self):
        for answer in ({"return_value": ("The picture was closed.", None)}, {"side_effect": RuntimeError("PhotoCraft is busy.")}):
            self.service.mark_behind.configure_mock(**answer)
            self.press()
        self.begin.assert_not_called()

    def test_discard_by_itself_opens_nothing(self):
        self.service.keep.return_value = ""
        canvas_results.results(self.card).__self__.act("none")
        self.run_callback()
        self.service.mark_behind.assert_not_called()
        self.begin.assert_not_called()

    def test_select_that_does_not_open_marks_nothing(self):
        self.begin.return_value = False
        point_at.add_more(self.ws, self.behind, self.HERE)
        self.ws.picks.add.assert_not_called()


# The cards' own tests run in their own module.
for _name in [name for name in dir(review_cards.ReviewTests) if name.startswith("test_")]:
    if _name not in vars(MarkThem):
        setattr(MarkThem, _name, None)


class FromAnotherPicture(work.Rig):
    """The card stays while the artist is in another picture. Mark them, pressed there, marked the cars in that one."""

    def switched(self):
        svc, pc = self.service()
        self.other = self.picture(pc, "castle.jpg")
        self.job(svc, "fill", work.REMOVAL)
        size, box = work.results.SIZE, (4, 4, 12, 12)
        self.cars, marked = Image.new("L", size), Image.new("L", size)
        self.cars.paste(255, (14, 6, 20, 12))
        marked.paste(255, box)
        svc.behind = newcomer.Behind(Cut(self.cars), Cut(marked), outcome.SOMETHING_NEW)
        pc.active = 1
        return svc, pc

    def test_the_picture_of_the_results_comes_to_the_front(self):
        svc, pc = self.switched()
        _note, (behind, picture) = svc.mark_behind()
        self.assertIs(pc.docs[pc.active], pc.artist)
        self.assertEqual((svc.layers, svc.behind), ([], None))
        doc = pc.call("ui.inspect")["document"]
        self.assertEqual(picture, picture_key({"document": doc | {"path": pc.artist["path"], "index": pc.active}}))
        self.assertGreater(behind.getpixel((16, 8)), 127)

    def test_closed_meanwhile_nothing_is_marked_anywhere(self):
        svc, pc = self.switched()
        pc.close(pc.artist)
        note, found = svc.mark_behind()
        self.assertTrue(note)
        self.assertIsNone(found)

    def test_a_picture_that_does_not_come_loses_no_result(self):
        svc, pc = self.switched()
        run, waiting = pc.run, list(svc.layers)

        def refuses(command, **params):
            if command == "document.activate":
                raise ControlError("engine.execute: a dialog is open")
            return run(command, **params)

        with patch.object(pc, "run", side_effect=refuses), self.assertRaises(ControlError):
            svc.mark_behind()
        self.assertEqual(svc.layers, waiting)
        self.assertIsNotNone(svc.behind)


class TheOutline(unittest.TestCase):
    def test_a_photo_of_an_odd_size_at_its_edge(self):
        """The outline of a photo that somebody has cropped ended a hair before the photo, and the removal failed there."""
        for size in ((1727, 1036), (1810, 1086), (1822, 1093), (1874, 1124), (1036, 1727), (4000, 3000)):
            outline = reach.small(Image.new("L", size, 255))
            part = reach.part_of(outline, size, (size[0] - 300, size[1] - 200, *size))
            self.assertEqual((part.size, part.getextrema()), ((300, 200), (255, 255)))


if __name__ == "__main__":
    unittest.main()
