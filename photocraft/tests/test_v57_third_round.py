# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57, the bars, the cards and the lesson: what the third round of beginners met. Each test is one of their moments."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT.parent / "gimp-roodini")]

import test_canvas_save as saving  # noqa: E402
import test_guide_card as guided  # noqa: E402
import test_make_room as rooms  # noqa: E402
import test_v53_bar as slim  # noqa: E402
import test_v57_next as following  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_layout,
    canvas_results,
    canvas_save,
    canvas_say,
    canvas_select_bar,
    gray_strip,
    guide_card,
    letters,
    make_room,
    next_step,
    scale,
    setup_view,
)
from roodini_photocraft import setup_words as w  # noqa: E402
from roodini_photocraft.service import ASIDE_WORDS  # noqa: E402

KEPT = saving.KEPT


class ALineAboutAnotherPicture(saving.Rig):
    """Her own photo, and over it "In Beach walk.png: The other result was taken out. You can bring it back until you run again."."""

    def aside(self, picture="Beach walk.png"):
        self.state["document"] = picture
        self.pc["document"]["name"] = picture
        self.ws.tell(ASIDE_WORDS("kept", 1), actions=("bring",))

    def test_the_offer_waits_until_that_is_in_front_again(self):
        self.aside()
        self.assertEqual(self.line()[1], ("bring",))
        self.pc["document"]["name"] = "Lake.jpg"
        self.ws.sync()
        self.assertEqual((self.line(), self.ws.said), (None, None))
        self.pc["document"]["name"] = "Beach walk.png"
        self.ws.sync()
        self.assertEqual(self.line()[1], ("bring",))
        self.assertFalse(self.ws.said.line.text["text"].startswith("In "))

    def test_what_is_said_of_the_photo_in_front_shows_meanwhile(self):
        canvas_save.kept(self.ws)
        self.later()
        self.aside()
        self.pc["document"]["name"] = "Lake.jpg"
        self.assertEqual(self.line(), (KEPT, ("save",)))
        self.ws.dismiss()  # its × takes this one alone
        self.assertIsNone(self.line())
        self.pc["document"]["name"] = "Beach walk.png"
        self.assertEqual(self.line()[1], ("bring",))
        self.ws.dismiss()
        self.assertEqual((self.line(), self.ws.told), (None, None))

    def test_a_picture_that_photocraft_has_saved_is_the_same_one(self):
        self.aside("Castle.jpg")
        self.pc["document"]["name"] = "Castle.pcraft"
        self.pc["tabs"] = [{"name": "Castle.pcraft"}]
        self.assertEqual(self.line()[1], ("bring",))
        self.pc["tabs"] = [{"name": "Castle.pcraft"}, {"name": "Castle.jpg"}]  # another one beside it
        self.assertIsNone(self.line())

    def test_what_went_wrong_there_is_said_here_too(self):
        self.state["document"] = "Beach walk.png"
        self.ws.tell("Studio is not answering.", level="fail", actions=("again",))
        self.assertEqual(self.line(), ("Studio is not answering.", ("again",)))


class SaveComesBack(saving.Rig):
    """After Cancel of a removal the line with Save a picture… had gone, and the picture she had kept was not saved yet."""

    def run_(self, state, serial=4, **more):
        self.service.busy.return_value = state == "running"
        self.state.update(state=state, kind="fill", ended="", serial=serial, fraction=0.1, elapsed=1, text="", title="Remove", previewSeq=0,
                          message="Cancelled", **more)
        self.ws.sync()

    def test_after_a_cancel_and_after_a_failure(self):
        canvas_save.kept(self.ws, taken=2)
        self.run_("running")
        self.run_("cancelled")
        self.assertEqual(self.line(), (KEPT, ("save",)), "and nothing that the run has let go is offered")
        self.run_("running", 5)
        self.run_("error", 5, actions=("again",))
        self.assertEqual(self.line()[1], ("again",), "what went wrong comes first")
        self.ws.dismiss()
        self.assertEqual(self.line(), (KEPT, ("save",)))
        self.assertIn("save", self.ws.said.line.buttons)


class NoticesNobodyCanSee(saving.Rig):
    def test_one_that_was_seen_has_the_rest_of_its_time_alone(self):
        now = [1000.0]
        chrome = {"canvas": None, "window": None, "holes": [], "strip": True, "tab": False}
        with patch("roodini_photocraft.canvas_bar.time.monotonic", lambda: now[0]):
            self.ws.notice("Something to read.")
            for dialog, seconds, there in ((False, 5.0, True), (True, 60.0, True), (False, 1.0, True), (False, 1.5, False)):
                self.pc["chrome"] = {**chrome, "dialog": dialog}
                self.ws.sync()
                now[0] += seconds
                self.ws.sync()
                self.assertEqual(self.ws.toast is not None, there, (dialog, seconds))


class TheLessonLetsGo(guided.InPhotoCraft):
    def to_the_person(self):
        self.begin()
        self.the_balloon()
        self.first_part()
        self.settle(guide_card.STILL + 1)
        self.assertEqual(self.shown(), "person.paint")

    def test_at_a_photo_of_her_own_the_second_task_is_gone_and_comes_back_with_the_sample(self):
        """Four dark cards lay on her tulips, and the large green button called her back to the beach."""
        self.to_the_person()
        self.editor.tab("tulips.jpg", "Pictures/tulips.jpg")
        self.settle(1.0)
        self.assertEqual((self.shown(), self.ws.guide), ("", None))
        self.assertEqual(self.setup.wish.lesson["person"], "going")
        self.editor.active = next(i for i, tab in enumerate(self.editor.tabs) if tab["name"].startswith("Beach walk"))
        self.settle(1.0)
        self.assertEqual(self.shown(), "person.paint")

    def test_nor_does_it_call_her_back_to_a_sample_she_has_closed(self):
        self.to_the_person()
        self.editor.tab("tulips.jpg", "Pictures/tulips.jpg")
        self.editor.run("file.close", document=next(i for i, tab in enumerate(self.editor.tabs) if tab["name"].startswith("Beach walk")))
        self.settle(1.0)
        self.assertEqual(self.shown(), "")

    def test_before_the_first_removal_the_card_stays_with_ordinary_buttons(self):
        self.begin()
        self.assertTrue(guide_card.has_to_come(self.ws))
        self.editor.tab("tulips.jpg", "Pictures/tulips.jpg")
        self.settle(1.0)
        self.assertEqual((self.shown(), self.keeper.view.main), ("sky.other_picture", None))
        self.assertEqual([action for action, _words in self.keeper.view.more], ["activate", "skip"])
        self.assertFalse(guide_card.has_to_come(self.ws), "and covers nothing for it")
        self.tap("activate")
        self.settle(1.0)
        self.assertEqual(self.shown(), "sky.paint")

    def test_the_next_card_comes_with_larger_letters_too(self):
        """She pressed Keep result, and no card was there any more: the next one is taller, and had no room between the canvas' upper edge
        and the toolbar."""
        self.addCleanup(scale.set_scale, scale.SCALE)
        self.tether.rect.return_value = self.tether.client_rect.return_value = (0, 0, 1536, 824)
        self.begin()
        letters.pressed(self.ws, "larger")
        scale.set_scale(1.25)
        self.ws.resized()
        self.settle(1.0)
        corner = canvas_layout.corner

        def low(bounds, size, *args, **more):
            """The room there was over her toolbar."""
            return corner(bounds, size, *args, **more) if size[1] <= 330 else None

        with patch.object(canvas_layout, "corner", low):
            self.ws.last_layout = None
            self.the_balloon()
            self.settle(1.0)
            self.assertEqual(self.shown(), "waiting")
        self.assertIn("own", [spot.action for spot in self.keeper.drawn.spots])


class TheFirstWords(guided.InPhotoCraft):
    def test_they_never_contradict_the_tick(self):
        """Include shadows and reflections was ticked, and below stood "Paint its shadow too": "So which one?"."""
        self.begin()
        waits = self.service.shadow_waits = Mock(return_value="")
        self.keeper.lesson.skip()
        self.keeper.lesson._hers_is_here({})
        for ticked, why, words in ((True, "", w.OWN_FIRST), (False, "", w.SHADOW_FIRST), (True, "not here yet", w.SHADOW_FIRST), (True, "", w.OWN_FIRST)):
            self.bar.remove_cast.set(ticked)
            waits.return_value = why
            self.keeper.lesson.look(self.editor.snapshot(), {"state": "idle"})
            self.assertEqual(self.ws.told["text"], words, (ticked, why))
        self.assertNotIn("shadow", w.OWN_FIRST)


class WithoutAMouse(guided.InPhotoCraft):
    def test_whoever_presses_larger_reads_of_the_keys(self):
        self.addCleanup(scale.set_scale, scale.SCALE)
        self.begin()
        self.assertEqual(self.keeper.view.keys, "")
        with patch.object(self.bar.root, "after"):
            self.tap("larger")
        way = "Preferences › Interface, further down: UI Font Size"
        for system, keys, menu in (("win32", letters.KEYS, "Edit › "), ("linux", letters.KEYS, "Edit › "), ("darwin", "", "")):
            with self.subTest(system), patch.object(letters.sys, "platform", system):
                self.ws.sync()
                theirs = f"PhotoCraft's letters: {menu}{way}"
                self.assertEqual(self.keeper.view.keys, "\n".join(filter(None, (keys, theirs))))
                drawn = [self.keeper.drawn.cv.itemcget(i, "text") for i in self.keeper.drawn.cv.find_all() if self.keeper.drawn.cv.type(i) == "text"]
                self.assertEqual(letters.KEYS in drawn, bool(keys))
                self.assertIn(theirs, " ".join(drawn), "and where PhotoCraft's own are made larger")
        self.assertEqual(setup_view.View("x", "", [], [], None, None, (), ()).keys, "")


class OneMoreThing(following.OrClickOnIt):
    """He had marked the bin with "or click on it", clicked the bicycle in the same way and got a pink dot."""

    def pick(self, operation, key):
        self.pc["tool"], self.lent.use = "EditToolbar", "pick"
        canvas_select_bar.look(self.ws, self.pc, 1000.1)
        self.picks.told = slim.done(key=key, operation=operation)
        self.paint((10, 20, 300, 200) if key == "doc 2" else (10, 20, 600, 200), ("Load Selection",), key=key)
        canvas_select_bar.look(self.ws, self.pc, 1000.2)
        fn, args = self.soon.pop()
        fn(*args)
        self.assertEqual(self.ws.mode, "remove")

    def test_the_row_keeps_a_button_for_the_next(self):
        self.assertNotIn(next_step.MORE, following.drawn(self.strip))
        self.press("click_it")
        self.pick("replace", "doc 2")
        self.assertIs(self.step(), next_step.ONE_MORE)
        self.sync()
        words = following.drawn(self.strip)
        self.assertIn(next_step.MORE, words)
        self.assertTrue(any("result" in word for word in words), "how many results come stands beside it")
        self.paint((10, 20, 310, 210), ("Load Selection", "Selection Brush"), key="doc 3")  # his dot
        self.press("one_more")
        self.assertEqual((self.ws.mode, self.bar.select_view_panel.operation), ("select", "add"))
        self.pick("add", "doc 4")
        self.assertEqual(self.bar.select_view_panel.operation, "replace", "in Select itself a click is a new thing again")
        self.assertIs(self.step(), next_step.ONE_MORE)

    def test_it_goes_with_what_is_marked(self):
        self.press("click_it")
        self.pick("replace", "doc 2")
        self.pc.update(selection=None, selectionKey="", documentKey="doc 5")
        self.sync()
        self.assertIs(self.step(), next_step.NOTHING)
        self.paint((10, 20, 300, 200), key="doc 6")
        self.assertIsNone(self.step(), "this was painted")

    def test_on_the_small_bar_too(self):
        self.bar.prefs["canvasCompact"] = True
        self.press("click_it")
        self.pick("replace", "doc 2")
        self.sync()
        self.assertIn(next_step.MORE, following.drawn(self.strip))


for _name in ("test_one_click_and_remove_goes_on", "test_the_brush_they_take_there_ends_it", "test_edit_keeps_its_own_words"):
    setattr(OneMoreThing, _name, None)  # they run where they stand


class TheStripOverTheResults(following.RemoveRig):
    """It lay on the feet of her dragon, and the offer to hide it came after the next stroke."""

    def setUp(self):
        super().setUp()
        self.ws.room = SimpleNamespace(photo_on_screen=lambda _pc: (400, 200, 1000, 700), look=Mock(), made=None)
        here = patch.object(self.ws, "results_here", return_value=True)
        here.start()
        self.addCleanup(here.stop)
        self.pc["chrome"] = {**following.CANVAS, "holes": [[600, 500, 860, 536]]}

    def card(self, notes=()):
        return SimpleNamespace(closed=False, problem="", notes=list(notes), notes_closed=False, notes_batch=7, line=Mock(),
                               card=SimpleNamespace(ws=self.ws), service=SimpleNamespace(layers=[], notes_read=Mock()))

    def shown(self, card):
        canvas_results._Results.refresh_line(card)
        return card.line.show.call_args.args[0]

    def test_it_is_offered_there_once(self):
        card = self.card([("A little around it was taken out too.", "info")])
        item = self.shown(card)
        self.assertEqual((item["text"], item["actions"], len(item["more"])), (gray_strip.OVER, (gray_strip.ACTION,), 1))
        self.assertEqual(self.shown(card)["text"], gray_strip.OVER, "as long as these results wait")
        card.notes_batch = 8
        self.assertNotEqual(self.shown(card)["text"], gray_strip.OVER, "not with the next ones")

    def test_not_before_what_matters_more(self):
        item = self.shown(self.card([("Look at faces.", "warn")]))
        self.assertEqual((item["text"], item["more"]), ("Look at faces.", ((gray_strip.OVER, "info"),)))
        self.assertFalse(getattr(self.ws, "_strip_said", False), "few open the other notes: it is still to be said after the next stroke")

    def test_its_cross_is_an_answer(self):
        card = self.card()
        self.shown(card)
        card.refresh_line = lambda: None
        canvas_results._Results.close_line(card)
        self.assertTrue(self.bar.prefs[gray_strip.KNOWN])
        self.assertIsNone(self.shown(card))

    def test_not_where_it_lies_beside_the_photo(self):
        self.pc["chrome"]["holes"] = [[600, 690, 860, 726]]
        self.assertIsNone(self.shown(self.card()))

    def test_to_hide_it_takes_no_other_line_along(self):
        self.ws.told = canvas_say.told("Kept.", tool=canvas_say.EVERY, document="Lake.jpg")
        with patch.object(gray_strip.threading, "Thread"):
            gray_strip.hide(self.ws)
        self.assertEqual(self.ws.told["text"], "Kept.")

    def test_the_line_about_the_photo_outlives_a_closed_note(self):
        """The cross of a note under the results took away what stood on the tool meanwhile, unseen."""
        canvas_save.kept(self.ws)
        self.assertTrue(self.ws.told_here()["text"].startswith("Kept."))
        card = self.card([("Look at faces.", "warn")])
        card.refresh_line = lambda: None
        canvas_results._Results.close_line(card)
        self.assertTrue(self.ws.told_here()["text"].startswith("Kept."))


class AtAHundredPercent(unittest.TestCase):
    """Ctrl+1 to look closely, and the results' card lay on the place where the bin had stood."""

    def test_the_place_comes_beside_the_card(self):
        card, spot = (418.0, 558.0, 1042.0, 776.0), (300, 300, 640, 700)
        now = make_room.lies(rooms.view({"zoom": 1.0, "center": [789.0, 902.0]}), rooms.PHOTO)
        middle, found = make_room.closer_view(now, spot), make_room.beside_view(now, card, spot, 10.0, 24.0)
        self.assertLess(make_room.in_sight(middle, [card], spot), 0.95)
        self.assertGreater(make_room.in_sight(found, [card], spot), 0.99)
        self.assertEqual(found.scale, 1.0, "no smaller: they have chosen how large")
        self.assertEqual(make_room.righted(found), found, "PhotoCraft leaves it so")

    def test_what_stood_at_the_foot_of_the_photo_is_lifted(self):
        card, spot = (300.0, 540.0, 960.0, 776.0), (400, 600, 700, 1000)
        now = make_room.lies(rooms.view({"zoom": 1.0, "center": [789.0, 902.0]}), rooms.PHOTO)
        found = make_room.beside_view(now, card, spot, 10.0, 24.0)
        self.assertLess(make_room.in_sight(make_room.righted(found), [card], spot), 0.95)
        self.assertGreater(make_room.in_sight(found, [card], spot), 0.95)

    def test_where_the_card_hides_nothing_it_is_the_middle(self):
        now = make_room.lies(rooms.view({"zoom": 1.0, "center": [789.0, 902.0]}), rooms.PHOTO)
        for spot in ((700, 300, 760, 340), (1130, 200, 1200, 260)):
            card = (418.0, 700.0, 1042.0, 776.0)
            self.assertEqual(make_room.beside_view(now, card, spot, 10.0, 24.0).center, make_room.closer_view(now, spot).center)


class TheHintOfSelect(unittest.TestCase):
    def test_one_can_type_what_one_means(self):
        from roodini_photocraft import howto

        for name in ("mode.select", "mode.select.card"):
            self.assertIn("type what", howto.hint(name))


if __name__ == "__main__":
    unittest.main()
