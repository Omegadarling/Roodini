# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What the first removal needs of the rest of Roodini: quiet notes under it, no line in the choices, a job whose end is known, the open
pictures in every look, and a selection that is read again after a dialog. No PhotoCraft, no engine."""

import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_auto_removal as auto  # noqa: E402
import test_r1_review_identity as identity  # noqa: E402
from PIL import Image  # noqa: E402
from roodini_photocraft import canvas_say, menu, removal_table, selection_advice, setup_words  # noqa: E402
from roodini_photocraft.bridge import PCImage  # noqa: E402
from roodini_photocraft.removal_advice import TEXTURE_REMOVAL  # noqa: E402
from roodini_photocraft.setup_run import Setup  # noqa: E402

from roodini.remote_models import ROREM_ID  # noqa: E402
from roodini.setup_state import Wish  # noqa: E402

LONG = "The AI engine on this computer is not running, so no shadow was looked for."


class QuietNotes(unittest.TestCase):
    def setUp(self):
        fixture = self.fixture = auto.AutomaticTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.svc = auto.service(fixture.profile, {}, installed=())
        self.svc.app.settings.remote_fibo = False
        self.said = []  # what Setup has said once already
        self.setup = self.svc.setup = Mock(spec=Setup)
        self.setup.wish = Wish(made=1.0)
        self.setup.beginner.return_value = True
        self.setup.until.side_effect = lambda part: f"about 12 minutes ({part})"
        self.setup.once.side_effect = lambda key: key not in self.said and not self.said.append(key)
        self.svc._take_rim_along = Mock()
        self.svc._check_document = Mock()
        self.missed = "off"  # why nobody could look for a shadow
        self.svc._take_cast_along = lambda *_a: setattr(self.svc, "_cast_missed", self.missed)

    def remove(self, name="IMG_2031.JPG", how=TEXTURE_REMOVAL, box=None, mask=None):
        """The notes under one removal."""
        svc = self.svc
        svc.state.notices.clear()
        svc.state.notes.clear()
        svc._remove_with = lambda *_a, **_k: ["a result"]
        image = PCImage(svc.bridge, name, 0)
        if box or mask is not None:
            image._snapshot = (None, None, mask or Mock(getbbox=lambda: box))
        with patch("roodini_photocraft.service.cast.missed", return_value=LONG):
            self.assertEqual(svc._remove(image, {"removal": how}, 7, 1), ["a result"])
        return svc.state.notices[:]

    def test_an_artist_reads_what_was_missed(self):
        self.setup.beginner.return_value = False
        self.assertEqual(self.remove(), [LONG])
        self.svc.setup = None  # the private build has no setup
        self.assertEqual(self.remove(), [LONG])

    def test_somebody_new_reads_two_things_and_each_once(self):
        first = self.remove()
        self.assertEqual(first, [setup_words.WITHOUT_AI.format(soon="about 12 minutes (small)"), setup_words.SHADOW])
        self.assertEqual(self.remove(), [])

    def test_under_something_large_it_names_the_part_that_does_it_well(self):
        """A whole car: beside Remove stood "in about 5 minutes", and under the smeared result "in about a minute", which was the part for
        small things. Whoever waited that minute got fog once more."""
        for size, models, words, part in ((320, ("lama-big", "rorem-sdxl"), setup_words.WITHOUT_AI_LARGE, "people"), (20, ("lama-big", "rorem-sdxl"), setup_words.WITHOUT_AI, "small"),
                                          (320, ("lama-big",), setup_words.WITHOUT_AI, "small")):  # that part does not come here
            with self.subTest(size=size, models=models), patch.object(removal_table, "SIZES", ((0.01, (("lama", 1),)), (1.01, (("rorem", 1),)))):
                self.said.clear()
                self.setup.wish = Wish(made=1.0, models=list(models))
                mask = Image.new("L", (800, 600))
                mask.paste(255, (200, 200, 200 + size, 200 + size))
                self.assertEqual(self.remove(mask=mask)[0], words.format(soon=f"about 12 minutes ({part})"))

    def test_where_the_shadow_was_looked_for_nobody_is_told_to_paint_it(self):
        self.missed = ""
        self.assertEqual(self.remove(how="lama-big"), [])
        self.assertEqual(self.said, [])
        self.missed = "off"
        self.assertEqual(self.remove(how="lama-big"), [setup_words.SHADOW], "nor that it was made without AI")

    def test_that_it_was_made_without_ai_comes_before_everything_else(self):
        """A melted TV, and what mattered stood behind "2 more". Also where a shadow went along and some of the thing is left."""
        def looked(*_a):
            self.svc._cast_words, self.svc._cast_looked, self.svc._some_left = "shadow", "found", True

        self.svc._take_cast_along = looked
        self.assertEqual(len(self.remove()), 3)
        first = canvas_say.ordered(self.svc.state.notes)[0]
        self.assertEqual(first, (setup_words.WITHOUT_AI.format(soon="about 12 minutes (small)"), "which"))

    def test_with_the_ai_there_nothing_is_said_about_it(self):
        self.svc.app.installed_models = lambda mode: [SimpleNamespace(id="lama-big", name="LaMa")]
        self.assertEqual(self.remove(), [setup_words.SHADOW])

    def test_nor_where_no_ai_is_on_its_way(self):
        """Somebody who works with a paid service, or without anything, has a wish as well."""
        self.setup.wish = Wish(made=1.0, way="paid")
        self.assertNotIn("without_ai", self.said)
        self.remove()
        self.assertNotIn("without_ai", self.said)

    def test_nothing_under_a_step_of_the_lesson(self):
        """Its card says what there is to say."""
        self.setup.wish.lesson["sky"] = "going"
        balloon, elsewhere = (344, 112, 434, 376), (100, 700, 190, 760)
        self.assertEqual(self.remove("Beach walk.png", box=balloon), [])
        self.assertEqual(self.said, [])
        self.assertEqual(len(self.remove("Beach walk.png", box=elsewhere)), 2, "something else in the picture is her own removal")
        self.setup.wish.lesson["sky"] = "done"
        self.said.clear()
        self.assertEqual(len(self.remove("Beach walk.png", box=balloon)), 2)

    def test_no_word_about_methods_that_are_missing(self):
        """"None of the methods that rated best for one that size is installed here": true, and no help."""
        svc = self.svc
        svc.app.installed_models = lambda mode: [SimpleNamespace(id=ROREM_ID, name="RORem (SDXL)")]
        svc._remove_with = lambda *_a, **_k: ["a result"]
        with patch("roodini_photocraft.service.removal_plan.rated", return_value=[]), patch("roodini_photocraft.service.removal_plan.steps", return_value=[]), \
                patch("roodini_photocraft.service._older_method", return_value=ROREM_ID):
            for new, notes in ((True, 0), (False, 1)):
                svc.state.notices.clear()
                self.setup.beginner.return_value = new
                svc._remove_auto(PCImage(svc.bridge, "IMG_2031.JPG", 0), svc.app, 7, 1)
                self.assertEqual(len(svc.state.notices), notes)

    def elsewhere(self):
        """Remove works on another computer, and the setup of this one is paused."""
        self.other = self.svc._job_app = SimpleNamespace(
            settings=SimpleNamespace(remote_fibo=True, hidden_models=[], model_modes={}), log=self.svc.app.log, source_label=lambda: "Studio computer",
            installed_models=lambda mode: [SimpleNamespace(id=ROREM_ID, name="RORem (SDXL)")])
        self.setup.wish = Wish(made=1.0, paused=True)

    def test_another_computer_says_what_it_did_not_do(self):
        """The setup of this computer is not its concern."""
        self.elsewhere()
        self.missed = "busy"
        self.assertEqual([self.remove(how=ROREM_ID) for _ in range(3)], [[LONG]] * 3)
        self.assertEqual(self.said, [])

    def test_the_first_removal_is_led_wherever_it_is_made(self):
        """Under a step of the lesson its card says what there is to say, also where Remove works on another computer."""
        self.elsewhere()
        self.setup.wish = Wish(made=1.0, lesson={"sky": "going"})
        self.assertEqual(self.remove("Beach walk.png", how=ROREM_ID, box=(344, 112, 434, 376)), [])
        self.assertEqual(self.said, [])

    def test_the_methods_another_computer_lacks(self):
        self.elsewhere()
        svc = self.svc
        svc._remove_with = lambda *_a, **_k: ["a result"]
        with patch("roodini_photocraft.service.removal_plan.rated", return_value=[]), patch("roodini_photocraft.service.removal_plan.steps", return_value=[]), \
                patch("roodini_photocraft.service._older_method", return_value=ROREM_ID):
            for app, notes in ((self.other, 1), (svc.app, 0)):
                svc.app.installed_models = lambda mode: [SimpleNamespace(id=ROREM_ID, name="RORem (SDXL)")]
                svc.state.notices.clear()
                svc._remove_auto(PCImage(svc.bridge, "IMG_2031.JPG", 0), app, 7, 1)
                self.assertEqual(len(svc.state.notices), notes, svc.state.notices)


class TheChoices(unittest.TestCase):
    def test_the_sample_teaches_automatic_nothing(self):
        fixture = auto.AutomaticTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        svc = auto.service(fixture.profile, {})
        svc.layers = [auto.staged(auto.wall(), fixture.selection, "RORem"), auto.staged(auto.wall(), fixture.selection, "LaMa")]
        svc._choice_kind, svc._choice_info = "fill", {"automatic": True, "share": 0.01}
        log = fixture.profile / "removal-choices.jsonl"
        svc.image = PCImage(svc.bridge, "Beach walk.png", 0)
        svc._log_choice("selected")
        self.assertFalse(log.exists())
        svc.image = PCImage(svc.bridge, "Beach walk.png", 0, path="Pictures/Beach walk.png")  # saved: a picture of hers by now
        svc._log_choice("selected")
        self.assertEqual(len(log.read_text(encoding="utf-8").splitlines()), 1)


class AJobsEnd(unittest.TestCase):
    def test_a_new_run_has_not_ended_yet(self):
        """How the last one ended would else be read as the end of this one."""
        fixture = auto.AutomaticTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        svc = auto.service(fixture.profile, {})
        svc.state.ended = "kept"
        with patch("roodini_photocraft.service.threading.Thread"):
            svc._start("fill", {"remove": True})
        self.assertEqual((svc.state.tool, svc.state.ended), ("remove", ""))


class TheOpenPictures(unittest.TestCase):
    def test_every_look_names_them(self):
        """The one behind too: the first removal's picture is still open when another one is in front."""
        client = identity.Tabs(identity.photo(identity.CAMERA_A), identity.photo(None, width=1536, height=1024))
        watcher = menu.Watcher(client, lambda _action: None)
        watcher.poll()
        front, behind = watcher.snapshot()["tabs"]
        self.assertEqual({key: front[key] for key in ("index", "path")}, {"index": 0, "path": identity.CAMERA_A})
        self.assertEqual({key: behind[key] for key in ("index", "path", "width", "height")}, {"index": 1, "path": "", "width": 1536, "height": 1024})

    def test_an_answer_without_them(self):
        for ui in ({}, {"session": None}, {"session": {"documents": None}}, {"session": {"documents": [None, "?"]}}):
            self.assertEqual(menu.tabs_of(ui), ())


class ASelectionThatCouldNotBeRead(unittest.TestCase):
    """PhotoCraft refuses the eyedropper while a dialog is open. Remove stayed off until the selection was made anew."""

    SELECTED = {"session": {"active": 0}, "document": {"name": "a.png", "revision": 1, "width": 64, "height": 64, "hasSelection": True, "selectionBounds": [8, 8, 20, 20]}}

    def test_it_is_read_again(self):
        self.dialog, clock, tries = True, SimpleNamespace(now=100.0), []

        def color(_name, **_k):
            tries.append(clock.now)
            if self.dialog:
                raise RuntimeError("command is unavailable while a modal dialog is open")
            return 0.2, 0.4, 0.6, 1

        client = SimpleNamespace(call=lambda _name: self.SELECTED, run=color)
        sampler = selection_advice.SelectionSampler(client)
        look = {"document": {"width": 64, "height": 64}, "selection": [8, 8, 20, 20], "selectionKey": selection_advice.live_selection_key(client)}
        with patch.object(selection_advice, "time", SimpleNamespace(monotonic=lambda: clock.now)):
            self.assertEqual(self.answer(sampler, look), "unavailable")
            clock.now += selection_advice.LOOK_AGAIN - 0.1
            before = len(tries)
            self.assertEqual(sampler.request(look)["status"], "unavailable")
            for thread in [t for t in threading.enumerate() if t.name == "roodini-advice"]:
                thread.join(5)
            self.assertEqual(len(tries), before, "not at every look")
            self.dialog = False
            clock.now += selection_advice.LOOK_AGAIN
            self.assertEqual(sampler.request(look)["status"], "unavailable", "what is known, until there is more")
            self.assertEqual(self.answer(sampler, look, "unavailable"), "ready")

    def answer(self, sampler, look, until="sampling"):
        end = time.monotonic() + 5
        while (status := sampler.request(look)["status"]) == until and time.monotonic() < end:
            time.sleep(0.005)
        return status


if __name__ == "__main__":
    unittest.main()
