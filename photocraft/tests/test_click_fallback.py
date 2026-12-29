# SPDX-License-Identifier: Apache-2.0
"""A click on an object the model's list of objects left out still selects it: a close-up, then a question."""

import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini")]

from roodini_photocraft import wevisone  # noqa: E402
from roodini_photocraft.wevisone import (  # noqa: E402
    DEFAULT_QUERY,
    PEOPLE,
    PEOPLE_QUESTION,
    POINT_QUESTION,
    WeVisOne,
    close_up,
    cut_off,
)

from roodini.backend import GenerationCancelled  # noqa: E402

SIZE = (2000, 1000)
SWAN = (900, 400, 1100, 600)   # around the click at the picture's centre


def matte(size, *boxes):
    mask = Image.new("L", size)
    for box in boxes:
        ImageDraw.Draw(mask).rectangle(box, fill=255)
    return mask


def at(result, x, y):
    """The matte's value at a point given in the picture's pixels (a matte may come back at the model's size)."""
    return result.getpixel((x * result.width // SIZE[0], y * result.height // SIZE[1]))


NOBODY = "<ref>people</ref><point>none</point>\nTotal number: 0."  # as the model answers PEOPLE_QUESTION
TWO = "<ref>people</ref><point><500><500>,<200><500></point>\nTotal number: 2."


def helper(instances, answers=None, named=None, people=NOBODY):
    """A WeVisOne whose model returns ``instances[n]`` for its n-th list of objects, answers a point
    question with ``answers``, the one about people with ``people``, and selects ``named`` for the name it gave."""
    model = WeVisOne.__new__(WeVisOne)
    model._client = Mock(return_value=Mock())
    calls = []
    replies = iter(instances)

    def listed(client, name, source, query, progress, cancel, *, cache=True):
        calls.append((source.size, query, cache))
        return next(replies)

    model._instances = listed
    model._part_lists = Mock(return_value=([], True))  # no parts anywhere (test_v56_depth)
    asked = []

    def fake_questions(client, name, cancel, seconds):
        if isinstance(answers, BaseException):
            raise answers

        def ask(picture, question):
            if question == PEOPLE_QUESTION:
                return people
            asked.append(question)
            return answers

        def segment(picture, description):
            asked.append(description)
            return [m.resize(picture.size) for m in (named or [])]

        return ask, segment

    patches = [patch.object(wevisone, "questions", fake_questions), patch.object(wevisone, "encoder", lambda client: "enc")]
    return model, calls, asked, patches


class GeometryTests(unittest.TestCase):
    def test_the_close_up_is_a_square_around_the_click_inside_the_picture(self):
        self.assertEqual(close_up(SIZE, (0.5, 0.5)), (600, 100, 1400, 900))
        self.assertEqual(close_up(SIZE, (0.0, 0.0)), (0, 0, 800, 800))
        self.assertEqual(close_up(SIZE, (0.99, 0.99)), (1200, 200, 2000, 1000))
        self.assertEqual(close_up((100, 80), (0.5, 0.5)), (18, 8, 82, 72))

    def test_a_matte_that_runs_into_the_close_ups_edge_is_cut_off(self):
        inside = matte((800, 800), (300, 300, 500, 500))
        at_left = matte((800, 800), (0, 300, 200, 500))
        self.assertFalse(cut_off(inside, (True, True, True, True)))
        self.assertTrue(cut_off(at_left, (True, False, False, False)))
        self.assertFalse(cut_off(at_left, (False, True, True, True)))   # there the picture itself ends
        self.assertFalse(cut_off(Image.new("L", (8, 8)), (True, True, True, True)))
        corner, wall = matte((800, 800), (400, 300, 799, 799)), Image.new("L", (800, 800), 255)
        self.assertEqual([cut_off(m, (True, True, True, True)) for m in (at_left, corner, wall)], [1, 2, 4])
        self.assertEqual(cut_off(wall, (True, True, True, False)), 3)
        # The pavement of a square, cut off at both sides, as the model gave it: it faded out a pixel before each edge.
        ground = matte((998, 998), (1, 719, 996, 997))
        self.assertEqual(cut_off(ground, (True, True, True, False)), 2)
        self.assertEqual(cut_off(matte((998, 998), (4, 719, 993, 900)), (True, True, True, True)), 0)


class ClickTests(unittest.TestCase):
    def select(self, model, patches, point=(0.5, 0.5), query=DEFAULT_QUERY):
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        said = []
        result = model.mask(Mock(), Image.new("RGB", SIZE), query, point, lambda fraction, text: said.append(text), lambda: False)
        return result, said

    def test_an_object_in_the_list_is_selected_as_before(self):
        model, calls, asked, patches = helper([[matte(SIZE, SWAN)]])
        result, said = self.select(model, patches)
        self.assertEqual(result.getpixel((1000, 500)), 255)
        self.assertEqual((len(calls), asked, said), (1, [], []))

    def test_a_click_the_list_missed_is_found_in_the_close_up(self):
        # In the close-up (800 px square from x=600, y=100) the swan sits at 300..500.
        model, calls, asked, patches = helper([[], [matte((800, 800), (300, 300, 500, 500))]])
        result, said = self.select(model, patches)
        self.assertEqual(result.size, SIZE)
        self.assertEqual(result.getpixel((1000, 500)), 255)
        self.assertEqual(result.getpixel((620, 120)), 0)
        self.assertEqual(result.getpixel((100, 500)), 0)
        self.assertEqual([c[0] for c in calls], [(1536, 768), (800, 800)])
        self.assertIs(calls[1][2], False)   # a close-up is not the cached full picture
        self.assertEqual((asked, said), ([], ["Looking closer at that point…"]))

    def test_an_object_the_close_up_cuts_off_is_looked_for_in_a_wider_one(self):
        # The first close-up is 800 px square from (600, 100): the man runs out of it at the top. The wider one is
        # the picture's full height, 1400 px wide from x=300: he fits.
        cut = matte((800, 800), (300, 0, 500, 700))
        fits = matte((1400, 1000), (600, 50, 800, 900))
        model, calls, asked, patches = helper([[], [cut], [fits]])
        result, said = self.select(model, patches)
        self.assertEqual(result.size, SIZE)
        self.assertEqual(result.getpixel((1000, 60)), 255)    # his head, above the first close-up
        self.assertEqual(result.getpixel((1000, 950)), 0)
        self.assertEqual([c[0] for c in calls], [(1536, 768), (800, 800), (1400, 1000)])
        self.assertEqual((asked, said), ([], ["Looking closer at that point…"] * 2))

    def test_an_object_both_close_ups_cut_off_is_asked_for_by_name(self):
        cut = matte((800, 800), (0, 300, 500, 500))        # runs out of the close-up on the left
        wider = matte((1400, 1000), (0, 400, 800, 600))    # and out of the wider one
        whole = matte(SIZE, (100, 400, 1100, 600))
        model, _calls, asked, patches = helper([[], [cut], [wider]], answers="<ref>A golden dog</ref><box><1><2><3><4></box>", named=[whole])
        result, said = self.select(model, patches)
        self.assertEqual(at(result, 150, 500), 255)   # the part no close-up could show
        self.assertEqual(asked, [POINT_QUESTION.format(x=500, y=500), "the golden dog"])
        self.assertEqual(said, ["Looking closer at that point…"] * 2 + ["Asking what is at that point…"])

    def test_a_name_that_is_only_a_piece_of_the_object_gives_way_to_what_the_close_up_showed(self):
        cut = matte((800, 800), (0, 200, 500, 700))        # a large thing, cut on the left by both close-ups
        wider = matte((1400, 1000), (0, 300, 800, 800))
        piece = matte(SIZE, (920, 420, 1080, 560))
        model, _calls, asked, patches = helper([[], [cut], [wider]], answers="<ref>A blue shirt</ref>", named=[piece])
        result, _said = self.select(model, patches)
        self.assertEqual(asked[1], "the blue shirt")
        self.assertEqual(result.size, SIZE)
        self.assertEqual(result.getpixel((400, 700)), 255)   # more than the piece: the thing as far as it was seen

    def test_nothing_in_the_close_up_is_asked_for_by_name(self):
        model, _calls, asked, patches = helper([[], []], answers="<ref>The white swan</ref>", named=[matte(SIZE, SWAN)])
        result, _said = self.select(model, patches)
        self.assertEqual(at(result, 1000, 500), 255)
        self.assertEqual(asked[1], "the white swan")

    def test_a_cut_off_part_is_better_than_nothing(self):
        cut = matte((800, 800), (0, 300, 500, 500))
        wider = matte((1400, 1000), (0, 400, 800, 600))
        for answers, selected in (("<ref>A dog</ref>", []), (ValueError("This ComfyUI cannot return the selection model's answers in words."), None),
                                  ("", None)):
            model, _calls, _asked, patches = helper([[], [cut], [wider]], answers=answers, named=selected)
            result, _said = self.select(model, patches)
            self.assertEqual(result.getpixel((1000, 500)), 255)
            self.assertEqual(result.getpixel((250, 500)), 0)   # beyond the wider close-up nothing is known

    def test_a_square_out_of_something_large_is_never_selected(self):
        """A wall, the ground, half a man: cut off in straight lines at two sides or more, and told as a success."""
        for name, box in (("a wall", (0, 0, 799, 799)), ("the ground", (0, 300, 799, 700)),
                          ("half a man", (300, 200, 799, 799))):
            with self.subTest(name):
                cut = matte((800, 800), box)
                point = (0.5, 0.5)
                model, _calls, _asked, patches = helper([[], [cut], []], answers="<ref>A cloud</ref>", named=[])
                with self.assertRaisesRegex(ValueError, "No object found at that point"):
                    self.select(model, patches, point=point)
                # The thing that the model names there has an outline of its own, however small it is.
                jacket = matte(SIZE, (950, 450, 1050, 550))
                model, _calls, _asked, patches = helper([[], [cut], []], answers="<ref>A blue jacket</ref>",
                                                        named=[jacket])
                result, _said = self.select(model, patches, point=point)
                self.assertEqual((at(result, 1000, 500), at(result, 1100, 500)), (255, 0))

    # Two people: one under the click in the middle, one at the left.
    PAIR = (matte((1536, 768), (700, 100, 830, 700)), matte((1536, 768), (280, 100, 340, 700)))

    def test_a_person_the_list_left_out_is_selected(self):
        """The list of a picture of tourists holds their backpacks and shoes. A click on a head found nothing."""
        model, calls, asked, patches = helper([[], [], self.PAIR], people=TWO)
        result, said = self.select(model, patches)
        self.assertEqual((at(result, 1000, 500), at(result, 400, 500)), (255, 0))
        self.assertEqual(calls[2], ((1536, 768), PEOPLE, True))  # kept: a click on the next one asks nothing
        self.assertEqual((asked, said), ([], ["Looking closer at that point…"]))

    def test_the_next_person_is_there_at_once(self):
        """What the first click has brought is looked at before the close-ups, which take seconds each."""
        model = WeVisOne(".")
        client, asked, told = Mock(base_url="u"), [], set()

        def ask(_client, key, source, _data, _progress, _cancel, answers):
            asked.append(key[4])
            if source.size != (1536, 768):
                return []  # a close-up: nothing in it
            masks = list(self.PAIR) if key[4] == PEOPLE else [matte(source.size, (0, 700, 60, 767))]  # somebody's shoe
            answers.put(key, "", masks)
            return masks

        def questions(_client, _name, _cancel, _seconds, answers=None):
            def tell(_picture, question):
                if question not in told:
                    asked.append(question)
                told.add(question)  # kept, as wevisone.questions keeps every answer
                return TWO

            return tell, None

        with patch.object(model, "_client", return_value=client), patch.object(model, "_ask", side_effect=ask), \
                patch.object(wevisone, "encoder", return_value="m"), patch.object(wevisone, "questions", questions):
            for x, y, new in ((0.5, 0.5, [DEFAULT_QUERY, DEFAULT_QUERY, PEOPLE_QUESTION, PEOPLE]), (0.2, 0.5, [])):
                asked.clear()
                found = model.mask(Mock(), Image.new("RGB", SIZE), DEFAULT_QUERY, (x, y), lambda *_: None,
                                   lambda: False)
                self.assertEqual(found.getpixel((int(x * found.width), int(y * found.height))), 255)
                self.assertEqual(asked, new)

    def test_a_person_the_close_ups_cut_off_is_selected_whole(self):
        half = matte((800, 800), (300, 0, 799, 799))
        model, _calls, asked, patches = helper([[], [half], [], self.PAIR], people=TWO)
        result, _said = self.select(model, patches)
        self.assertEqual((at(result, 1000, 160), at(result, 1300, 500), asked), (255, 0, []))

    def test_where_the_model_sees_nobody_its_people_are_not_asked_for(self):
        """Asked for all people it always finds some: nine knives in a kitchen, strips of a mountain lake."""
        for people in (NOBODY, "", "<ref>Are there any people in this picture?</ref>no", "No."):
            with self.subTest(people):
                model, calls, _asked, patches = helper([[], []], answers="<ref>The white swan</ref>",
                                                       named=[matte(SIZE, SWAN)], people=people)
                result, _said = self.select(model, patches)
                self.assertEqual((at(result, 1000, 500), len(calls)), (255, 2))

    def test_a_matte_without_one_of_the_points_is_nobody(self):
        strip = matte((1536, 768), (600, 0, 900, 767))
        elsewhere = "<ref>people</ref><point><100><500></point>\nTotal number: 1."
        model, _calls, _asked, patches = helper([[], [], [strip]], answers="<ref>The white swan</ref>",
                                                named=[matte(SIZE, SWAN)], people=elsewhere)
        result, _said = self.select(model, patches)
        self.assertEqual((at(result, 1000, 500), at(result, 1000, 50)), (255, 0))

    def test_where_it_lists_far_more_than_it_counted_it_guesses(self):
        """An empty boat on a mountain lake: one point, then fifteen strips of the picture, one under the click."""
        one = "<ref>people</ref><point><500><500></point>\nTotal number: 1."
        strips = [matte((1536, 768), (100 * n + 20, 0, 100 * n + 90, 767)) for n in range(15)]
        self.assertTrue(any(strip.getpixel((768, 384)) for strip in strips))
        model, _calls, _asked, patches = helper([[], [], strips], answers="<ref>A cloud</ref>", named=[], people=one)
        with self.assertRaisesRegex(ValueError, "No object found at that point"):
            self.select(model, patches)

    def test_nothing_anywhere_says_so_as_before(self):
        model, _calls, _asked, patches = helper([[], []], answers="<ref>A cloud</ref>", named=[matte(SIZE, (0, 0, 50, 50))])
        with self.assertRaisesRegex(ValueError, "No object found at that point"):
            self.select(model, patches)

    def test_a_click_with_a_description_typed_keeps_to_the_description(self):
        model, calls, asked, patches = helper([[]])
        with self.assertRaisesRegex(wevisone.NothingFound, "No object found at that point"):   # Selection.run then tries without it
            self.select(model, patches, query="the cup")
        self.assertEqual((len(calls), asked), (1, []))

    # The listed matte comes back at the model's frame, as the named one does.
    FRAME = (1536, 768)
    SUBJECT = (150, 0, 1385, 767)   # a woman filling 80% of the picture, the click on her

    def test_a_small_thing_on_the_pictures_main_subject_is_selected(self):
        earring = matte(SIZE, (990, 490, 1010, 510))
        model, calls, asked, patches = helper([[matte(self.FRAME, self.SUBJECT)]], answers="<ref>A gold hoop earring</ref>", named=[earring])
        result, said = self.select(model, patches)
        self.assertEqual(at(result, 1000, 500), 255)
        self.assertEqual(at(result, 400, 500), 0)   # the rest of her
        self.assertEqual(asked, [POINT_QUESTION.format(x=500, y=500), "the gold hoop earring"])
        self.assertEqual((len(calls), said), (1, ["Asking what is at that point…"]))

    def test_a_name_that_is_a_piece_of_the_subject_keeps_the_subject(self):
        shirt = matte(SIZE, (500, 300, 1500, 900))   # 0.4 of her: a piece, not a thing on her
        model, _calls, _asked, patches = helper([[matte(self.FRAME, self.SUBJECT)]], answers="<ref>A blue shirt</ref>", named=[shirt])
        result, _said = self.select(model, patches)
        self.assertEqual(at(result, 400, 500), 255)

    def test_no_answer_about_the_point_keeps_the_subject(self):
        for answers, named in (("", None), (ValueError("This ComfyUI cannot return the selection model's answers in words."), None),
                               ("<ref>A cloud</ref>", [matte(SIZE, (0, 0, 50, 50))])):
            with self.subTest(answers=answers):
                model, _calls, _asked, patches = helper([[matte(self.FRAME, self.SUBJECT)]], answers=answers, named=named)
                result, _said = self.select(model, patches)
                self.assertEqual(at(result, 400, 500), 255)
        model, _calls, _asked, patches = helper([[matte(self.FRAME, self.SUBJECT)]], answers=GenerationCancelled("Selection cancelled."))
        with self.assertRaises(GenerationCancelled):
            self.select(model, patches)

    def test_a_listed_object_under_a_third_of_the_picture_is_not_asked_about(self):
        quarter = matte(self.FRAME, (384, 0, 768, 767))   # 25% of the picture, the click on its edge
        model, _calls, asked, patches = helper([[quarter]], answers="<ref>A button</ref>", named=[matte(SIZE, (990, 490, 1010, 510))])
        result, said = self.select(model, patches)
        self.assertEqual(at(result, 700, 500), 255)
        self.assertEqual((asked, said), ([], []))

    def test_a_description_alone_never_looks_closer(self):
        model, calls, _asked, patches = helper([[]])
        with self.assertRaisesRegex(ValueError, "No matching object found"):
            self.select(model, patches, point=None, query="the cup")
        self.assertEqual(len(calls), 1)

    def test_a_small_picture_has_no_close_up_and_goes_straight_to_the_question(self):
        model = WeVisOne.__new__(WeVisOne)
        model._client = Mock(return_value=Mock())
        sizes = []
        model._instances = lambda client, name, source, query, progress, cancel, *, cache=True: (sizes.append(source.size), [])[1]
        small = (70, 70)   # the 64-pixel close-up would be nearly all of it

        def fake_questions(client, name, cancel, seconds):
            return (lambda picture, question: "<ref>A coin</ref>"), (lambda picture, description: [matte(small, (25, 25, 45, 45))])

        with patch.object(wevisone, "questions", fake_questions), patch.object(wevisone, "encoder", lambda client: "enc"):
            result = model.mask(Mock(), Image.new("RGB", small), DEFAULT_QUERY, (0.5, 0.5), lambda *a: None, lambda: False)
        self.assertEqual(result.getpixel((35, 35)), 255)
        self.assertEqual(sizes, [small])

    def boxed(self, model, patches, box):
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        return model.mask(Mock(), Image.new("RGB", SIZE), DEFAULT_QUERY, None, lambda *_: None, lambda: False, box=box)

    BOX = 0.44, 0.1, 0.56, 0.95  # round the person in the middle: 425 to 665 and 100 to 950 of the crop asked first
    CROP = 1090, 1000

    def test_a_box_round_a_person_does_not_select_their_backpack(self):
        backpack = matte(self.CROP, (500, 300, 580, 420))
        model, calls, _asked, patches = helper([[backpack], self.PAIR], people=TWO)
        result = self.boxed(model, patches, self.BOX)
        self.assertEqual((at(result, 1000, 850), at(result, 400, 500)), (255, 0))
        self.assertEqual(calls[-1][1], PEOPLE)

    def test_a_box_that_the_object_fills_asks_no_more(self):
        lamp = matte(self.CROP, (430, 110, 660, 930))
        model, calls, _asked, patches = helper([[lamp]], people=TWO)
        self.boxed(model, patches, self.BOX)
        self.assertEqual([c[1] for c in calls], [DEFAULT_QUERY])

    def test_a_box_keeps_what_it_found_where_nobody_is(self):
        cup = matte(self.CROP, (500, 300, 580, 420))
        for people, more in ((NOBODY, []), (TWO, [[self.PAIR[1]]])):  # nobody at all; somebody, but not in the box
            with self.subTest(people):
                model, _calls, _asked, patches = helper([[cup], *more], people=people)
                result = self.boxed(model, patches, self.BOX)
                self.assertIsNotNone(result.getbbox())
                self.assertEqual(at(result, 1000, 850), 0)

    def test_an_empty_box_says_so_unless_a_person_is_in_it(self):
        model, _calls, _asked, patches = helper([[], []])
        with self.assertRaisesRegex(wevisone.NothingFound, "No object found in that box"):
            self.boxed(model, patches, self.BOX)
        model, _calls, _asked, patches = helper([[], [], self.PAIR], people=TWO)
        self.assertEqual(at(self.boxed(model, patches, self.BOX), 1000, 850), 255)

    def test_a_cancel_while_asking_is_a_cancel(self):
        model, _calls, _asked, patches = helper([[], []], answers=GenerationCancelled("Selection cancelled."))
        with self.assertRaises(GenerationCancelled):
            self.select(model, patches)


if __name__ == "__main__":
    unittest.main()
