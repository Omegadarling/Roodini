# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.56, the slider "A click takes" where the artist meets it: what lights up while it stands on a part, what a click
then selects, what the bar, Select's card, the older panel and the browser view make of it.

Pick and its hand, clock and looks are test_v53_pick's, the service on a stand-in PhotoCraft is test_v53_pick_queue's,
the bars are test_canvas_bar's withdrawn windows. No engine, no network."""

import itertools
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_v53_bar as bars  # noqa: E402
import test_v53_pick as pick_rig  # noqa: E402
import test_v53_pick_queue as queue_rig  # noqa: E402
from PIL import Image  # noqa: E402
from roodini_photocraft import canvas_live, canvas_select, canvas_select_bar, ui, web  # noqa: E402
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft.selection import TAKES  # noqa: E402
from roodini_photocraft.selection_advice import picture_key  # noqa: E402
from roodini_photocraft.selection_cache import Cut  # noqa: E402
from roodini_photocraft.service import Light  # noqa: E402
from roodini_photocraft.wevisone import DEEPEST, EngineNotRunning, WeVisOne  # noqa: E402

from roodini import comfy_api  # noqa: E402
from roodini.backend import GenerationCancelled  # noqa: E402

CUP, BOWL, ON_CUP, ON_BOWL, ON_WALL = pick_rig.CUP, pick_rig.BOWL, pick_rig.ON_CUP, pick_rig.ON_BOWL, pick_rig.ON_WALL
EAR = Cut(pick_rig.matte((130, 130, 170, 170)))  # of the cup, under ON_CUP
CRACK = Cut(pick_rig.matte((145, 145, 155, 155)))  # in the ear


class Live(pick_rig.Case):
    """Pick on the picture with the slider. The service gives one list of parts with each question."""

    def setUp(self):
        super().setUp()
        self.depth = self.ws.bar.select_view_panel.depth = Mock(get=Mock(return_value=0))
        self.light = Light(("picture", [CUP, BOWL]))
        self.lists, self.here = [[EAR], [CRACK]], []
        self.service.deepen = Mock(side_effect=self.deepen)
        self.service.deepen_at = Mock(side_effect=self.deepen_at)

    def slide(self, depth):
        self.depth.get.return_value = depth
        self.live.turned()

    def deepen(self, _cancel):
        self.light.listed += tuple(self.lists.pop(0))
        self.light.every = not self.lists

    def deepen_at(self, _at, _cancel):
        self.light.single += tuple(self.here)
        return bool(self.here)

    def point_at(self, at, rests=0.0):
        self.hand.point, self.hand.moved = at, self.clock.now
        self.tick(0.025 + rests)
        for _ in range(4):
            self.tick()

    def shown(self):
        return [cut for cut, _colour in self.lit()]

    def picked(self, no_part=False):
        """The click's pick is over, and PhotoCraft shows what it has selected."""
        self.done()
        self.picks.told.outcome.no_part = no_part
        self.looks(2, documentKey=self.picks.told.outcome.key)
        self.clock.now += 1  # the next click makes no double click

    def ended(self):
        """A question for a list that ends because nobody wants it any more: the error of the engine's real client."""
        client = comfy_api.ComfyClient("http://127.0.0.1:9", timeout=1)
        for name, answer in (("upload_image", "a.png"), ("queue_prompt", "p1"), ("cancel_generation", None),
                             ("_history_patiently", None)):
            setattr(client, name, Mock(return_value=answer))
        model, over = WeVisOne(Path(".")), iter([False] * 6)
        model._client = lambda *_args, **_more: client
        with patch("roodini_photocraft.wevisone.encoder", lambda _client: "enc"), \
                patch.object(comfy_api, "WebSocket", Mock(side_effect=OSError("no socket"))):
            try:
                model.deeper(Mock(), Image.new("RGB", (64, 48)), lambda: next(over, True))
            except Exception as error:  # noqa: BLE001 - whatever it says
                return error
        raise AssertionError("it was not ended")

    def on_its_way(self, at_a_place=False):
        """The slider is at 1, and the question for a list, or for a place, runs in LivePick's own thread, which the test
        holds."""
        self.slide(1)
        self.begin()
        self.point_at(ON_CUP)
        held, error = [], self.ended()

        def deepen(*args):
            self.assertTrue(args[-1](), "nobody ended it")
            raise error

        self.service.deepen.side_effect = self.service.deepen_at.side_effect = deepen
        with patch.object(canvas_live.threading, "Thread",
                          lambda target, **_more: SimpleNamespace(start=lambda: held.append(target))):
            if at_a_place:
                self.point_at(ON_BOWL, rests=2)
            else:
                self.light.every, self.lists = False, [[EAR]]
                self.tick()
        self.assertTrue(self.live.parting)
        return held[0]

    def comes_back(self, thread):
        thread()
        self.service.deepen.side_effect = self.deepen

    def until(self, asked):
        """Seconds until this was asked for."""
        asked.reset_mock()
        began = self.clock.now
        while not asked.called and self.clock.now < began + 60:
            self.tick(0.25)
        return self.clock.now - began

    def to_another_picture(self):
        self.service.glance.side_effect = lambda _cancel: (None, True)
        self.service.things = Mock(side_effect=lambda _cancel: Light(("another", [CUP])))


class TheLight(Live):
    def test_at_the_left_nobody_asks_for_parts(self):
        self.begin()
        self.point_at(ON_CUP, rests=5)
        self.assertEqual(self.shown(), [CUP])
        self.service.deepen.assert_not_called()
        self.service.deepen_at.assert_not_called()

    def test_each_step_lights_a_smaller_part(self):
        self.slide(1)
        self.begin()
        self.point_at(ON_CUP)
        self.assertEqual((self.shown(), self.service.deepen.call_count), ([EAR], 2))
        for depth, cut in ((0, CUP), (2, CRACK), (DEEPEST, CRACK), (1, EAR)):
            with self.subTest(depth):
                self.slide(depth)
                self.point_at(ON_CUP)
                self.assertEqual(self.shown(), [cut])
        self.point_at(ON_BOWL)
        self.assertEqual(self.shown(), [BOWL])  # nothing smaller is known there
        self.assertEqual(self.service.deepen.call_count, 2)  # they are all known

    def test_the_bar_hears_that_the_parts_are_looked_for(self):
        self.slide(1)
        held, real = [], self.live._ask
        with patch.object(self.live, "_ask", lambda *a: held.append(a) if a[1] == self.live._deepened else real(*a)):
            self.begin()
            self.assertTrue(held and self.live.parting)
            self.ws.sync.reset_mock()
            self.live._deepened("k1", None, None)
            self.assertFalse(self.live.parting)

    def test_what_lies_under_a_resting_pointer_comes_before_the_lists(self):
        self.slide(1)
        self.lists, self.here = [[], [], []], [EAR]
        self.watcher.look(tool="Lasso")
        self.live.begin()
        self.tick()
        self.hand.point, self.hand.moved = ON_CUP, self.clock.now - 9
        self.looks(2)
        self.tick()
        self.service.deepen_at.assert_called_once()
        self.assertLess(self.service.deepen.call_count, 3)
        self.tick()
        self.assertEqual(self.shown(), [EAR])

    def test_a_place_is_asked_about_once(self):
        self.slide(1)
        self.begin()
        self.point_at(ON_BOWL)
        self.service.deepen_at.assert_not_called()  # it only passes by
        self.point_at(ON_BOWL, rests=canvas_live.PART_REST)
        self.point_at((ON_BOWL[0] + 3, ON_BOWL[1]), rests=2)
        self.assertEqual(self.service.deepen_at.call_count, 1)
        self.point_at((ON_BOWL[0] + 60, ON_BOWL[1]), rests=2)
        self.assertEqual(self.service.deepen_at.call_count, 2)
        self.point_at(ON_WALL, rests=2)  # no thing there: a click looks closer, as ever
        self.point_at(ON_CUP, rests=2)  # a part is known there
        self.assertEqual(self.service.deepen_at.call_count, 2)

    def test_another_picture_does_not_wait_for_the_parts_of_this_one(self):
        self.slide(1)
        ended = []

        def ask(question, then, key):
            """It takes until somebody ends it."""
            self.live._ending = SimpleNamespace(set=lambda: ended.append(key), is_set=lambda: False)

        self.begin()
        self.light.every, self.lists = False, [[EAR]]
        with patch.object(self.live, "_ask", ask):
            self.tick()
            self.assertEqual((self.live.parting, ended), (True, []))
            self.ws.picks.told = SimpleNamespace(outcome=SimpleNamespace(key="k8"), pick=None)
            self.looks(1, documentKey="k8")
            self.assertEqual(ended, [])  # a pick has changed the selection, and nothing else has changed
            self.looks(1, documentKey="k9")
            self.assertTrue(ended)

    def test_the_next_picture_lights_up_at_once_when_the_question_was_ended_for_it(self):
        """It ends with an error, in the words of the engine's client, and that is no failure."""
        thread = self.on_its_way()
        self.to_another_picture()
        self.looks(2, documentKey="k9")
        self.comes_back(thread)
        self.assertLess(self.until(self.service.things), 2)

    def test_a_look_that_has_seen_another_picture_does_not_count(self):
        """The artist went to another picture and straight back while the light looked. It had seen the other one, and this one
        stayed dark until something in it changed."""
        other = Light(("another", [BOWL]))
        other.picture = "another one"
        looks = [(other, True)]
        self.service.glance.side_effect = lambda _cancel: looks.pop() if looks else (self.light, True)
        self.begin()
        self.point_at(ON_CUP)
        self.assertEqual((looks, self.shown()), ([], [CUP]))

    def test_nor_one_that_comes_while_the_other_picture_is_in_front(self):
        """With a pick on its way nobody looks at that one either. Back at the first, everything seemed to be known."""
        a = {"name": "a.png", "path": "C:/art/a.png", "index": 0, "width": 600, "height": 400}
        b, other, held = {**a, "name": "b.png", "path": "C:/art/b.png"}, Light(("another", [BOWL])), []
        for light, picture in ((other, b), (self.light, a)):
            self.watcher.look(document=picture)
            light.picture = picture_key(self.watcher.now)
        self.service.glance.side_effect = lambda _cancel: (self.light if self.watcher.now["document"] is a else other, True)
        self.begin(document=a, documentKey="a1")
        self.click(ON_CUP)
        self.looks(1, document=a, documentKey="a1")
        self.done()
        with patch.object(canvas_live.threading, "Thread", lambda target, **_more: SimpleNamespace(start=lambda: held.append(target))):
            self.looks(1, document=a, documentKey="a2")  # something small has changed, and the light looks again
            self.picks.running = self.made[0]  # the next click is on its way
            self.looks(2, document=b, documentKey="b1")
        held.pop()()
        self.tick()
        self.assertIs(self.live.things, other)
        self.looks(1, document=a, documentKey="a2")
        self.picks.running = None
        for _ in range(4):
            self.looks(2, document=a, documentKey="a2")
        self.point_at(ON_BOWL)
        self.looks(2, document=a, documentKey="a2")
        self.assertIs(self.live.things, self.light)
        self.assertEqual(self.shown(), [BOWL])

    def test_after_a_deselect_the_parts_go_on(self):
        """It is the same picture still, and the question that ended for it is no failure either."""
        thread = self.on_its_way()
        self.looks(1, documentKey="k2")
        self.comes_back(thread)
        self.assertLess(self.until(self.service.deepen), 2)

    def test_to_the_left_and_right_again_the_parts_come(self):
        thread = self.on_its_way()
        self.slide(0)
        self.tick()
        self.comes_back(thread)
        self.tick()
        self.slide(1)
        self.assertLess(self.until(self.service.deepen), 2)

    def test_parts_that_fail_do_not_hold_up_the_next_picture(self):
        self.slide(1)
        self.service.deepen.side_effect = comfy_api.ComfyApiError("the question took too long")
        self.begin()
        self.point_at(ON_CUP)
        self.assertEqual(self.service.deepen.call_count, 1)
        self.to_another_picture()
        self.looks(3, documentKey="k9")
        self.tick()
        self.service.things.assert_called_once()

    def test_a_place_that_fails_leaves_the_lists_their_turn(self):
        """A busy engine does not get to the place in time each time, and the pointer rests there for minutes."""
        self.slide(1)
        self.service.deepen_at.side_effect = comfy_api.ComfyApiError("timed out")
        self.service.deepen.side_effect = comfy_api.ComfyApiError("timed out")
        self.begin()
        self.hand.point, self.hand.moved = ON_BOWL, self.clock.now - 9
        self.looks(2)
        for _ in range(600):
            self.tick(0.5)
        self.assertGreater(min(self.service.deepen.call_count, self.service.deepen_at.call_count), 3)

    def test_after_a_pick_the_parts_do_not_wait(self):
        """The click has started the engine that the light found stopped."""
        self.slide(1)
        self.service.deepen.side_effect = EngineNotRunning("idle for a while")
        self.begin()
        self.point_at(ON_CUP)
        self.service.deepen.side_effect = self.deepen
        self.click(ON_CUP)
        self.looks(1)
        self.picked()
        self.assertLess(self.until(self.service.deepen), 2)

    def test_the_things_that_came_anew_bring_their_parts_at_once(self):
        """The picture was changed while its parts waited for their next turn."""
        self.slide(1)
        self.service.deepen.side_effect = EngineNotRunning("idle for a while")
        self.begin()
        self.point_at(ON_CUP)
        self.service.deepen.side_effect = self.deepen
        self.to_another_picture()
        self.service.things = Mock(side_effect=lambda _cancel: self.light)
        self.looks(2, documentKey="k9")
        self.assertLess(self.until(self.service.deepen), 2)

    def test_pick_pressed_while_it_rests_goes_on(self):
        """The answer of the round before is dropped, so nothing may wait for it."""
        self.on_its_way()
        self.live.turn.rest("menu", self.clock.now)
        self.clock.now += 1.0
        self.assertFalse(self.live.on)
        self.live.toggle()
        self.assertTrue(self.live.picking)
        self.assertEqual((self.live._ending, self.live.parting, self.live.looking), (None, False, False))
        self.service.deepen.side_effect = self.deepen
        self.assertLess(self.until(self.service.deepen), 2)

    def test_moved_back_to_the_left_the_question_ends(self):
        self.slide(1)
        ended = []
        self.begin()
        self.light.every, self.lists = False, [[EAR]]
        with patch.object(self.live, "_ask", lambda *_: setattr(
                self.live, "_ending", SimpleNamespace(set=lambda: ended.append(1), is_set=lambda: False))):
            self.tick()
            self.slide(0)
            self.tick()
        self.assertTrue(ended)

    def test_without_an_engine_it_asks_again_later_and_the_things_stay_lit(self):
        self.slide(1)
        self.service.deepen.side_effect = EngineNotRunning("none")
        self.begin()
        self.point_at(ON_CUP)
        self.assertEqual((self.shown(), self.service.deepen.call_count), ([CUP], 1))
        self.assertFalse(self.live.parting)
        self.assertGreater(self.until(self.service.deepen), canvas_live.AGAIN - 2)
        self.tick()
        self.slide(2)
        self.assertLess(self.until(self.service.deepen), 1)  # whoever moves the slider wants them now

    def test_the_last_click_shows_what_it_would_take_while_the_slider_moves(self):
        self.begin()
        self.click(ON_CUP)
        self.looks(1)
        self.done()
        self.looks(1, documentKey="k2")
        self.hand.point, self.hand.over, self.hand.ours = (500, 760), False, True  # on Roodini's bar
        self.tick()
        self.tick()
        self.assertEqual(self.shown(), [])
        self.slide(1)
        for _ in range(4):
            self.tick()
        self.assertEqual(self.shown(), [EAR])
        self.clock.now += canvas_live.TELLS
        self.tick()
        self.assertEqual(self.shown(), [])


class TheClick(Live):
    def pick(self, at):
        self.click(at)
        self.looks(1)
        return self.made[-1]

    def test_it_takes_what_is_lit(self):
        self.slide(1)
        self.begin()
        made = self.pick(ON_CUP)
        self.assertEqual((made.lit, made.depth, made.no_part, made.source), (EAR, 1, False, "picture"))

    def test_a_part_that_is_lit_is_taken_whatever_edits_words_name(self):
        """Edit's "Point at it" with "make the woman laugh": only the face was lit, and the click took all of her."""
        self.ws._select_seen = SimpleNamespace(pointing=("picture", None, None), taken_before=None)
        self.ws.drafts = {"fill": SimpleNamespace(get=lambda: "make the woman laugh")}
        self.slide(1)
        self.begin()
        made = self.pick(ON_CUP)
        self.assertEqual((made.lit, made.named), (EAR, ""))
        self.picked()
        self.slide(0)
        self.assertEqual(self.pick(ON_CUP).named, "the woman")

    def test_at_the_left_it_is_what_it_was(self):
        self.begin()
        made = self.pick(ON_CUP)
        self.assertEqual((made.lit, made.depth, made.no_part), (CUP, 0, False))

    def test_where_no_part_is_known_yet_the_click_looks_for_one(self):
        self.slide(1)
        self.begin()
        self.hand.moved = self.clock.now  # it has not rested there
        made = self.pick(ON_BOWL)
        self.assertEqual((made.lit, made.source, made.depth, made.no_part), (None, None, 1, False))

    def test_where_there_is_none_it_takes_the_whole_thing_at_once_and_knows(self):
        self.slide(1)
        self.begin()
        self.point_at(ON_BOWL, rests=2)
        made = self.pick(ON_BOWL)
        self.assertEqual((made.lit, made.depth, made.no_part), (BOWL, 1, True))

    def test_a_place_that_got_no_answer_was_not_looked_at(self):
        """All the lists are known, and the question about the place under the resting pointer fails or is ended."""
        self.slide(1)
        self.begin()
        self.point_at(ON_CUP)
        self.assertTrue(self.light.every)
        for error in (EngineNotRunning("idle for a while"), GenerationCancelled("the selection changed")):
            with self.subTest(type(error).__name__):
                self.tick()  # the light has asked right after the pick, too, and hears of it now
                self.clock.now += canvas_live.AGAIN
                self.service.deepen_at.reset_mock()
                self.service.deepen_at.side_effect = error
                self.point_at(ON_BOWL, rests=2)
                self.service.deepen_at.assert_called()
                made = self.pick(ON_BOWL)
                self.assertEqual((made.lit, made.no_part), (None, False))  # so the click looks
                self.picked()

    def test_on_a_part_that_nobody_is_sure_of_it_looks_for_itself_once(self):
        """With the slider on the smallest part; one step before, the sure one that is lit is meant."""
        blot = pick_rig.matte((140, 140, 160, 160)).point(lambda ink: 120 if ink else 0)
        self.lists, self.here = [[EAR], [Cut(blot)]], []
        self.slide(2)
        self.begin()
        self.hand.moved = self.clock.now
        self.point_at(ON_CUP)
        self.hand.moved = self.clock.now
        self.assertEqual(self.pick(ON_CUP).lit, EAR)
        self.picked()
        self.slide(3)
        self.hand.moved = self.clock.now
        self.assertIsNone(self.pick(ON_CUP).lit)
        self.picks.running.target = ON_CUP_IN_THE_PICTURE = self.made[-1].target
        self.done()
        self.picks.told.outcome.part = True
        self.looks(2, documentKey="k9")
        self.clock.now += 1
        self.assertEqual(self.pick(ON_CUP).lit, EAR, "nothing smaller was found there")
        self.assertEqual(self.made[-1].target, ON_CUP_IN_THE_PICTURE)

    def test_nor_one_whose_question_was_dropped(self):
        """Pick is pressed while it rests, and the answer of the round before is not taken in."""
        thread = self.on_its_way(at_a_place=True)
        self.live.turn.rest("menu", self.clock.now)
        self.clock.now += 1.0
        self.live.toggle()
        self.comes_back(thread)
        self.service.deepen_at.side_effect = self.deepen_at
        self.assertLess(self.until(self.service.deepen_at), 2)

    def test_what_a_click_has_looked_for_is_known(self):
        """The light has looked 2% of the picture away, and there is no part. This click looks for itself, and the next one
        at the same spot, to take it away again, need not."""
        self.slide(1)
        self.begin()
        self.point_at(ON_BOWL, rests=2)
        beside = ON_BOWL[0] + 11, ON_BOWL[1]
        for looks in (True, False):
            made = self.pick(beside)
            self.assertEqual((made.lit is None, made.no_part), (looks, not looks))
            self.picked(no_part=True)
        self.assertEqual(self.service.deepen_at.call_count, 1)  # the light itself asks no more there

    def test_a_box_has_no_depth(self):
        self.slide(2)
        self.begin()
        self.press((320, 320))
        self.hand.point = (390, 400)
        self.clock.now += 0.1
        self.hand.tell("release", "left")
        self.tick()
        self.looks(2)
        self.assertEqual([(one.action, one.depth) for one in self.made], [("box", 0)])


class TheService(queue_rig.Case):
    """What a pick of a part becomes, in a whole service on the stand-in PhotoCraft."""

    PART = queue_rig.v52.soft("ellipse", (150, 110, 190, 150))

    def setUp(self):
        super().setUp()
        self.model.objects.return_value = [Cut(queue_rig.CUP)]
        self.model.deeper = Mock(side_effect=[([Cut(self.PART)], False), ([Cut(self.PART)], True)])
        self.model.part_at = Mock(return_value=None)
        self.model.part, self.parted, real = False, True, self.model.mask
        self.depths = []

        def mask(*args, depth=0, **more):
            self.depths.append(depth)
            self.model.part = depth > 0 and self.parted
            return real(*args, **more)

        self.model.mask = mask

    def pick(self, **more):
        return self.svc.pick({"action": "click", "operation": "replace", "point": [0.4, 0.4],
                              "picture": queue_rig.picture_key(self.snapshot()), **more})

    def test_the_parts_come_list_after_list(self):
        light = self.svc.things(lambda: False)
        self.assertEqual((light.parts, light.every), ((), False))
        for every in (False, True):
            self.svc.deepen(lambda: False)
            self.assertEqual((len(light.parts), light.every), (1, every))
        self.svc.deepen(lambda: False)
        self.assertEqual(self.model.deeper.call_count, 2)  # that was all of them
        self.assertEqual(len(light[1]), 1)  # the things are what they were

    def test_one_part_by_its_place(self):
        light = self.svc.things(lambda: False)
        self.assertFalse(self.svc.deepen_at((0.4, 0.4), lambda: False))
        self.model.part_at.return_value = Cut(self.PART)
        self.assertTrue(self.svc.deepen_at((0.4, 0.4), lambda: False))
        self.assertFalse(self.svc.deepen_at((0.4, 0.4), lambda: False))  # known
        self.model.part_at.return_value = Cut(queue_rig.CUP)
        self.assertFalse(self.svc.deepen_at((0.4, 0.4), lambda: False))  # that is the thing itself
        self.assertEqual(len(light.parts), 1)

    def test_without_a_light_there_is_nothing_to_look_for(self):
        self.svc.deepen(lambda: False)
        self.assertFalse(self.svc.deepen_at((0.4, 0.4), lambda: False))
        self.model.deeper.assert_not_called()

    def test_what_a_click_found_is_a_part_from_then_on_and_never_a_thing(self):
        light = self.svc.things(lambda: False)
        self.model.found = self.PART
        found = self.pick(depth=1)
        self.assertEqual((found.part, found.no_part, self.depths), (True, False, [1]))
        self.assertEqual((len(light[1]), len(light.parts)), (1, 1))
        self.pick(depth=1)
        self.assertEqual(len(light.parts), 1)
        self.model.whole.assert_not_called()  # nothing hangs on a part

    def test_a_click_that_found_no_part_says_so(self):
        self.svc.things(lambda: False)
        self.parted = False
        found = self.pick(depth=2)
        self.assertEqual((found.part, found.no_part), (False, True))
        # Select's card, the browser view and the older panel show this; the slim bar has its own words.
        self.assertEqual(self.svc.state.snapshot()["message"], "Object selected. No smaller part was found there.")
        self.model.unasked = True
        self.assertFalse(self.pick(depth=2).no_part)  # a question failed, so nobody knows
        self.assertEqual(self.svc.state.snapshot()["message"], "Object selected.")
        self.model.unasked = False
        found = self.pick(depth=1, lit=Cut(queue_rig.CUP), source=self.svc.selection.source, noPart=True)
        self.assertEqual((found.part, found.no_part, self.depths), (False, True, [2, 2, 0]))
        self.assertFalse(self.pick(depth=0).no_part)

    def test_only_a_place_of_the_slider_is_taken(self):
        for depth in (4, -1, True, "1", None):
            with self.subTest(depth), self.assertRaisesRegex(ValueError, "slider"):
                self.pick(depth=depth)

    def test_the_line_hands_the_slider_on_and_looks_for_nothing_attached_to_a_part(self):
        self.svc.things(lambda: False)
        self.model.found = self.PART
        self.click(depth=1)
        self.over()
        self.assertEqual((self.depths, self.picks.told.outcome.part), ([1], True))
        with patch.object(queue_rig.pick_queue.time, "monotonic", return_value=queue_rig.time.monotonic() + 2):
            self.picks.pump()
        self.assertIsNone(self.picks._look)
        self.assertIsNone(self.picks.told.outcome.matte)


class TheBar(bars.SlimRig):
    def slider(self):
        return next(w for w in self.packed(tk.Canvas) if isinstance(w, cw.Steps))

    def words(self):
        return [w.cget("text") for w in self.packed(tk.Label)]

    def test_it_says_what_a_click_takes(self):
        slider, depth = self.slider(), self.bar.select_view_panel.depth
        self.assertEqual(depth.get(), 0)
        for place, words in enumerate(TAKES):
            slider.move(place)
            self.assertEqual(depth.get(), place)
            self.assertIn("A click takes", self.words())
            self.assertEqual([one for one in self.words() if one in TAKES], [words])
        self.assertEqual(self.live.turned.call_count, 0)  # Pick is off
        self.live.picking = True
        slider.move(0)
        self.live.turned.assert_called_once_with()

    def test_mouse_wheel_and_keys(self):
        slider, depth = self.slider(), self.bar.select_view_panel.depth
        with patch.object(slider, "winfo_width", return_value=220):
            for x, place in ((0, 0), (75, 1), (145, 2), (500, 3), (-20, 0)):
                slider._drag(SimpleNamespace(x=x))
                self.assertEqual(depth.get(), place, x)
        slider.move(-3)
        self.assertEqual(depth.get(), 0)
        slider.move(99)
        self.assertEqual(depth.get(), DEEPEST)
        self.assertTrue({"<Key-Left>", "<Key-Right>", "<Key-Home>", "<Key-End>", "<MouseWheel>"} <= set(slider.bind()))

    def test_a_wheel_that_only_passes_over_it_moves_nothing(self):
        slider, depth = self.slider(), self.bar.select_view_panel.depth
        with patch.object(slider, "winfo_width", return_value=220):
            slider._wheel(1)
            self.assertEqual(depth.get(), 0)
            slider._press(SimpleNamespace(x=75))
            slider._wheel(1)
            self.assertEqual(depth.get(), 2)  # it was clicked. The bar has no keyboard then either
            slider.event_generate("<Leave>")
            slider._wheel(1)
            self.assertEqual(depth.get(), 2)

    def test_the_line_follows_it(self):
        big, part, none = bars.done(large=True), bars.done(part=True), bars.done(no_part=True)
        part.pick.depth = none.pick.depth = 1
        selected = "Selected: 4.6% of the picture."
        for told, live, more in (
                (big, {}, canvas_select_bar.LARGE), (big, {"depth": 1}, canvas_select_bar.NOW_THE_PART),
                (big, {"depth": 1, "parting": True}, canvas_select_bar.STILL_PARTING), (part, {"depth": 1}, ""),
                (part, {"depth": 2}, ""), (none, {"depth": 1}, canvas_select_bar.NO_PART)):
            with self.subTest(more=more, live=live):
                self.arrange(picks=dict(told=told), live={"depth": 0, "parting": False, **live})
                self.assertEqual(self.say()[0], f"{selected} {more}".strip())
        self.arrange(live={"parting": True, "depth": 1}, pc={"selection": None})
        self.assertEqual(self.say()[0], canvas_select_bar.PARTING)


class TheSentences(bars.TheBar):
    """The new ones after everything a pick can have done, on both bars, at each interface size: none is cut off."""

    for _name in [name for name in dir(bars.TheBar) if name.startswith("test_")]:
        locals()[_name] = None
    del _name

    def test_they_fit(self):
        for size, factor in itertools.product(((1920, 1080), (780, 620)), (1.0, 1.25, 1.5, 1.75)):
            self.at(size, factor)
            for before, share, words in itertools.product(
                    ("", "Added. ", "Taken away. ", "Kept the overlap. "),
                    ("Selected.", "Selected: 14.6% of the picture."),
                    (canvas_select_bar.LARGE, canvas_select_bar.NOW_THE_PART, canvas_select_bar.STILL_PARTING,
                     canvas_select_bar.NO_PART)):
                said = f"{before}{share} {words}"
                with self.subTest(said, size=size[0], factor=factor):
                    self.shown((said, "done", ("undo",)))
                    self.assertEqual(" ".join(self.line().cget("text").split()), said)
            self.shown((canvas_select_bar.PARTING, "", ()))
            self.assertEqual(" ".join(self.line().cget("text").split()), canvas_select_bar.PARTING)


class TheCard(unittest.TestCase):
    def test_a_click_in_the_preview_sends_the_place_of_the_slider(self):
        view = SimpleNamespace(operation="replace", query=Mock(get=Mock(return_value="")),
                               whole=Mock(get=Mock(return_value=True)), depth=Mock(get=Mock(return_value=2)))
        bar = SimpleNamespace(select_view_panel=view)
        with patch.object(canvas_select, "_document", return_value={"documentKey": "k", "selection": None}):
            self.assertEqual(canvas_select._request(bar, "click", "k", (0.5, 0.5))["depth"], 2)
            self.assertNotIn("depth", canvas_select._request(bar, "box", "k", (0, 0, 1, 1)))


class Shared(unittest.TestCase):
    """One value for the bars, the older panel and the browser view, kept for the next start."""

    def api(self, folder):
        return web.Api(SimpleNamespace(bridge=SimpleNamespace(profile=folder)))

    def test_it_is_kept(self):
        with tempfile.TemporaryDirectory() as folder:
            api = self.api(folder)
            self.assertEqual(api.option("selectDepth", 0), 0)
            self.assertEqual(api.set_options({"selectDepth": 2})["selectDepth"], 2)
            self.assertEqual(self.api(folder).option("selectDepth", 0), 2)
            self.assertEqual(json.loads((Path(folder) / web.OPTIONS_FILE).read_text("utf-8"))["selectDepth"], 2)
            for wrong in ({"selectDepth": 4}, {"selectDepth": True}, {"selectDepth": "1"}, {"removeCast": 1}, {"x": 1}):
                with self.subTest(wrong), self.assertRaises(ValueError):
                    api.set_options(wrong)
            (Path(folder) / web.OPTIONS_FILE).write_text('{"selectDepth": 9, "removeCast": false}', "utf-8")
            self.assertEqual(self.api(folder).options, {"removeCast": False})

    def test_the_page_says_the_same_words(self):
        page = (ROOT / "roodini_photocraft/static/index.html").read_text("utf-8")
        self.assertIn(f"const TAKES={json.dumps(list(TAKES), separators=(',', ':'))};", page)
        self.assertIn(f'<input id="select-depth" type="range" min="0" max="{DEEPEST}"', page)


class ThePanel(unittest.TestCase):
    def test_the_older_panel_has_it_too(self):
        from roodini_photocraft import select_view

        ui.FONTS = None  # those of a window that another test has closed
        root = tk.Tk()
        self.addCleanup(root.destroy)
        self.addCleanup(setattr, ui, "FONTS", None)
        self.addCleanup(ui._cache.clear)
        root.withdraw()
        kept = Mock()
        bar = SimpleNamespace(
            service=SimpleNamespace(selection=SimpleNamespace(grow_pixels=4), start=Mock(), busy=lambda: False, layers=[]),
            api=SimpleNamespace(option=lambda name, default: 1 if name == "selectDepth" else default), prefs={},
            _option_changed=kept, fonts=ui.fonts(root), go=Mock(),
            watcher=SimpleNamespace(snapshot=lambda: {"documentKey": "k"}))
        view = select_view.SelectView(bar, root)
        self.assertEqual((view.depth.get(), view.depth_words.cget("text")), (1, "A click takes a part of it"))
        view.depth_scale.set(3)
        self.assertEqual((view.depth.get(), view.depth_words.cget("text")), (3, "A click takes the smallest part"))
        kept.assert_called_with("selectDepth", 3)
        view.key = "k"
        view.submit("click", [0.5, 0.5])
        self.assertEqual(bar.service.start.call_args[0][1]["depth"], 3)
        view.submit("box", [0, 0, 1, 1])
        self.assertNotIn("depth", bar.service.start.call_args[0][1])


if __name__ == "__main__":
    unittest.main()
