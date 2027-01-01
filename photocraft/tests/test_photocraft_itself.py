# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Which wishes are PhotoCraft's own work (photocraft_itself.py), and what the Edit card does with them."""

import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

from roodini_photocraft import canvas_actions, canvas_start, canvas_tools, menu  # noqa: E402
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft import photocraft_itself as own  # noqa: E402
from roodini_photocraft.howto import hint  # noqa: E402

from roodini import catalog  # noqa: E402

try:
    import tkinter as tk
except ImportError:  # pragma: no cover - the Tk tests skip
    tk = None


CATALOG = catalog.load_catalog(ROOT / "models" / "catalog.json")


class TheWishes(unittest.TestCase):
    PHOTO = {
        own.LIGHT: ("make the photo brighter", "brighter", "Please make it a little bit brighter!", "the picture is too dark", "more contrast", "increase the brightness by 20%",
                    "can you lighten the whole photo?", "make everything darker"),
        own.GREY: ("make it black and white", "change the photo to black & white", "greyscale", "take out the colours"),
        own.COLOUR: ("make the colours more vivid", "more colour please", "the photo looks washed out", "make it colorful", "add color to this photo", "colorize the photo"),
        own.WARMTH: ("make the picture warmer", "it is too yellow"),
        own.TURN: ("straighten the horizon", "rotate the photo 90 degrees to the left", "the picture is crooked"),
        own.CROP: ("crop it", "crop the photo"),
        own.SHARP: ("sharpen", "make the image less blurry"),
        own.NOISE: ("less noise", "remove the grain"),
        own.SIZE: ("make the photo smaller", "resize the image"),
    }
    # What people write who do not write "make it brighter". The first one was not known, went to the starter model with everything selected,
    # and a castle became a woman in a meadow.
    BRIGHTER = ("The photo should be brighter", "photo should be brighter", "the photo must be brighter", "make it bright", "make the photo bright", "make the photo more bright",
                "not so dark", "why is it so dark?", "make it dark", "make the photo light", "make it light", "make my photo lighter thanks", "It's too dark", "it\u2019s really dark",
                "the photo shouldn't be so dark", "My pictures are too dark.", "the picture isn't bright enough", "I'd like it a lot brighter, thank you", "make mine brighter",
                "the lighting is bad", "fix the lighting", "this photo is quite dark, can you please help")
    EDITS = ("make the coat brighter", "make the sky darker", "make the light wood of the table darker", "make it look like night", "make it dark walnut", "a red door", "make it blue",
             "turn the light on", "add light", "remove the light", "make it light up", "turn it light blue", "make it bright red", "make it dark blue", "make him brighter",
             "make her face brighter", "make the light brighter", "a dark night", "make the shadows lighter", "a bright kitchen", "darker hair", "a dark coat", "add a horizon",
             "colorful flowers", "color it red", "improve the photo", "restore the old photo", "clear it", "put it back", "make it brighter and remove the hose", "put cool sunglasses on the cat", "make the background plain white",
             "change the color", "remove the shadows", "make the red leather jacket emerald green, same jacket, same person, same face", "a lush green meadow with soft grass, sunny day",
             "a green dragon in a blue sky", "", "   ", "the", "make it", "photo")

    def test_what_a_slider_does(self):
        for way, said in self.PHOTO.items():
            for words in said:
                with self.subTest(words):
                    self.assertEqual(own.wish(words), way)

    def test_black_and_white_can_be_what_the_photo_is(self):
        """Whoever wanted color was shown the slider that takes it away, with a bright button."""
        for way, said in {
                own.COLOUR: ("add color to this black and white photo", "make this black and white photo colorful", "bring back the colors in this black and white photo",
                             "give this black and white photo some color", "colorize this black and white photo", "make it not black and white", "I don't want it black and white",
                             "my photo is black and white, can you add color?", "change it from black and white to colorful", "please don't make it look black and white",
                             "the photo is too colorless", "my photo looks colorless", "this is not black and white, make it more vivid", "make a black and white photo colorful"),
                own.LIGHT: ("make this black and white photo brighter", "the black and white picture is too dark"),
                own.SHARP: ("sharpen this black and white photo",),
                own.NOISE: ("reduce the noise in this b&w photo",),
                own.GREY: ("make it a black and white photo", "change the colors to black and white", "make it a b&w picture with more contrast", "make the photo B&W",
                           "the photo is too colorful, make it black and white", "the picture should be black and white, not so colorful",
                           "it is still not black and white", "it's not black and white", "why not black and white", "why not make it black and white", "the photo still isn't black and white",
                           "make this colorful photo a black and white photo", "make this colorful picture a black and white picture", "black and white photo please",
                           "can I have a black and white photo", "convert to black and white photo", "make it look like an old black and white photo", "make it colorless",
                           "make it black and white with some grain")}.items():
            for words in said:
                with self.subTest(words):
                    self.assertEqual(own.wish(words), way)

    def test_an_old_black_and_white_photo_can_need_repair(self):
        """It was answered with the slider that takes color away, although it says nothing of that."""
        for words in ("restore this old black and white photo", "fix this black and white photo", "improve this old black and white picture", "make this black and white photo look better",
                      "the photo is only in black and white, please fix", "why is it black and white", "why is the photo black and white?", "I have a black and white photo, can you restore it"):
            with self.subTest(words):
                self.assertIsNone(own.wish(words))

    def test_a_limit_or_a_complaint_is_no_opposite_wish(self):
        """"Sharper, but not too sharp" went to Edit, which painted a new picture."""
        for way, said in {
                own.SHARP: ("make it sharper but not too sharp", "sharpen it, but not too sharp", "not too sharp, but sharper", "sharpen the photo but not too crisp",
                            "make it sharper, but don't make it too sharp"),
                own.NOISE: ("photo with a lot of noise, fix it", "the photo has more noise than before", "why does my photo have more noise", "fix this photo with some noise", "remove more noise"),
                own.LIGHT: ("the photo is too dark and too sharp", "make it brighter and add some grain")}.items():
            for words in said:
                with self.subTest(words):
                    self.assertEqual(own.wish(words), way)
        for words in ("make it look old with a lot of grain", "it should have more grain", "can I have more grain", "I want it with some noise", "don't make it too sharp"):
            with self.subTest(words):
                self.assertIsNone(own.wish(words))

    def test_the_opposite_of_sharper_and_cleaner(self):
        for words in ("make it blurry", "make the photo a bit blurry", "I want it blurry", "make it less sharp", "make it less crisp", "the photo is too sharp", "add noise",
                      "add some grain", "give it some grain", "make it more grainy", "more grain please"):
            with self.subTest(words):
                self.assertIsNone(own.wish(words))
        for words, way in (("make it less blurry", own.SHARP), ("make this blurry old photo sharper", own.SHARP), ("make it not so blurry", own.SHARP), ("the photo is not sharp", own.SHARP),
                           ("why does it look blurry", own.SHARP), ("remove the noise", own.NOISE), ("it is too noisy", own.NOISE), ("there is some grain in the photo", own.NOISE)):
            with self.subTest(words):
                self.assertEqual(own.wish(words), way)

    def test_in_everybodys_words(self):
        for words in self.BRIGHTER:
            for part in (False, True):
                with self.subTest(words, part=part):
                    self.assertEqual(own.wish(words, part), own.LIGHT)

    def test_a_long_sentence_is_read_in_a_moment(self):
        """At every key that is pressed."""
        for words in ("it light " * 12 + "zebra", "the photo is so very light " * 4 + "zebra"):
            began = time.perf_counter()
            self.assertIsNone(own.wish(words))
            self.assertLess(time.perf_counter() - began, 0.2, words)

    def test_what_names_a_thing_is_edits(self):
        """Somebody's wish must never be taken away from them because of one word in it."""
        for words in self.EDITS:
            for part in (False, True):
                with self.subTest(words, part=part):
                    self.assertIsNone(own.wish(words, part))

    def test_it_is_the_part_that_is_selected(self):
        for words, whole, part in (("make it brighter", own.LIGHT, own.LIGHT), ("make it smaller", own.SIZE, None), ("rotate it", own.TURN, None),
                                   ("make the photo smaller", own.SIZE, own.SIZE)):
            self.assertEqual((own.wish(words), own.wish(words, True)), (whole, part), words)

    def test_the_line(self):
        self.assertEqual(own.line(own.LIGHT, anew=True), "PhotoCraft does this itself: Image, Adjustments, Brightness/Contrast. Edit would paint a new picture instead.")
        self.assertEqual(own.line(own.LIGHT, anew=False, several=True), "PhotoCraft does this itself: Image, Adjustments, Brightness/Contrast. "
                         "Only the chosen layer changes there: for the whole photo choose Layer, Flatten Image first.")
        self.assertNotIn("layer", own.line(own.SIZE, anew=True, several=True))
        self.assertEqual(own.line(own.LIGHT, anew=True, several=True, part=True), "PhotoCraft does this itself: Image, Adjustments, Brightness/Contrast. "
                         "Only what is selected changes there. Edit would paint something new there instead.")
        self.assertEqual(own.line(own.COLOUR, anew=False), "PhotoCraft does this itself: Image, Adjustments, Vibrance. "
                         "That makes the colors stronger that are there: a black and white photo stays as it is.", "nobody can color the great-grandparents with that slider")
        self.assertNotIn("selected", own.line(own.TURN, anew=True, part=True), "the whole photo is turned, whatever is selected")

    def test_every_way_can_be_opened(self):
        """By its menu's id, as PhotoCraft 0.25 lists them (ui.menu.list)."""
        for way in own.WAYS:
            with self.subTest(way.where):
                self.assertEqual(canvas_actions._MENU.get(way.where), way.menu or None)
                self.assertRegex(way.menu, r"^((image|filter)\.\w+(\.\w+)?)?$")


@unittest.skipIf(tk is None, "Tk not installed")
class TheEditCard(unittest.TestCase):
    """The real toolbars and the real Edit card; PhotoCraft and the service are stand-ins (test_canvas_bar)."""

    def setUp(self):
        import test_canvas_bar as canvas

        fixture = self.fixture = canvas.CanvasTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.bar, self.ws, self.service = fixture.bar, fixture.canvas, fixture.service
        self.pc = self.bar.watcher.snapshot.return_value
        self.pc["selection"], self.pc["selectionKey"] = None, ""
        self.here()
        self.ws.navigate("fill")
        self.bar._fill_models()

    def tearDown(self):
        del self.bar, self.ws, self.service, self.fixture

    def here(self, own=True):
        """The tool runs on Roodini's own engine, or on a strong computer of the person's."""
        self.service.app.settings.remote_fibo = not own
        self.service.engine = "ready"
        self.with_model("dreamshaper-8-inpainting", "DreamShaper 8")

    def with_model(self, model, name):
        """``model`` of the catalog that comes with Roodini is here, and chosen."""
        self.service.app.catalog = CATALOG
        self.bar.refresher.get.return_value.update(comfy_ok=True, models={"fill": [(model, name)]})
        self.bar._fill_models()
        self.bar.model_choice.set(name)

    def select(self, box=(0, 0, 1000, 800)):
        self.pc["document"].update(width=1000, height=800)
        self.pc["selection"], self.pc["selectionKey"] = list(box), f"sel {box}"
        self.ws.selection_key = self.pc["selectionKey"]

    def write(self, words):
        self.ws.drafts["fill"].set(words)
        self.ws.sync()
        self.ws.main.refresh()

    def said(self):
        return [" ".join(x.cget("text").split()) for x in self.fixture._widgets(self.ws.main.body, tk.Label) if x.winfo_manager() and x.master.winfo_manager()]

    def button(self, words):
        return next((b for b in self.fixture._widgets(self.ws.main.body, tk.Button) if b.cget("text").strip() == words and b.winfo_manager()), None)

    def test_brighter_is_said_to_be_photocrafts_and_is_not_sent(self):
        """Somebody wrote it, was sent away to select an area first, and got a picture of a stranger."""
        self.write("make the photo brighter")
        line = own.line(own.LIGHT, anew=True)
        self.assertEqual(self.said().count(line), 1, self.said())
        self.assertFalse([x for x in self.said() if "Select an area" in x], "nothing has to be selected for that")
        self.assertEqual(str(self.button("Run edit")["state"]), "disabled")
        with patch.object(self.ws, "notice") as notice:
            canvas_tools.run_from_prompt(self.ws)  # Enter
            notice.assert_called_once_with(line)
        self.bar.go.disabled = False
        with patch.object(self.ws, "notice") as notice:
            self.ws.submit()
            notice.assert_called_once_with(line)
        self.service.start.assert_not_called()
        with patch.object(self.ws, "_editor") as opened:
            self.button("Open it").invoke()
        opened.assert_called_once_with(own.LIGHT.where, self.ws.document_key)
        self.write("make the coat brighter")
        self.assertFalse([x for x in self.said() if "PhotoCraft does this" in x])

    def test_the_bright_button_is_the_one_that_helps(self):
        """With everything selected the green button was Run edit, and it was pressed."""
        self.select()
        self.write("the photo should be brighter")
        self.assertEqual(self.button("Open it")["bg"], cw.MINT)
        self.assertIsNone(self.button("Run edit"))
        anyway = self.button(canvas_tools.ALL_THE_SAME)
        self.assertEqual((str(anyway["state"]), anyway["bg"]), ("normal", cw.FACE))
        self.write("make it colorful")
        self.assertEqual(self.button("Open it")["bg"], cw.FACE, "it cannot color the great-grandparents")
        self.write("add color to this black and white photo")
        self.assertIn(own.STRONGER.strip(), " ".join(self.said()))
        self.assertEqual(self.button("Open it")["bg"], cw.FACE)
        self.write("make it sharper but not too sharp")
        self.assertEqual(self.button("Open it")["bg"], cw.MINT)
        self.write("restore this old black and white photo")
        self.assertIsNone(self.button("Open it"))
        self.assertEqual(self.button("Run edit")["bg"], cw.MINT)
        self.write("make the coat brighter")
        self.assertIsNone(self.button(canvas_tools.ALL_THE_SAME))
        self.assertEqual((str(self.button("Run edit")["state"]), self.button("Run edit")["bg"]), ("normal", cw.MINT))

    def test_run_it_all_the_same(self):
        """The table can be wrong, and an artist knows what the model does: one press on purpose, never Enter by the way."""
        for model, name in (("dreamshaper-8-inpainting", "DreamShaper 8"), ("flux1-fill-dev", "FLUX.1 Fill")):  # both are shown a hole
            with self.subTest(name):
                self.with_model(model, name)
                self.select((120, 380, 300, 180))
                self.write("make it darker")
                self.assertIn(own.line(own.LIGHT, anew=True, part=True), self.said())
                self.bar.go.disabled = False
                self.service.start.reset_mock()
                with patch.object(self.ws, "notice") as notice:
                    canvas_tools.run_from_prompt(self.ws)  # Enter
                    notice.assert_called_once()
                self.service.start.assert_not_called()
                with patch.object(self.ws, "_mask_ready", return_value=True), patch.object(self.ws, "_apply_advanced", return_value=True):
                    self.button(canvas_tools.ALL_THE_SAME).invoke()
                self.service.start.assert_called_once()
                self.assertEqual(self.service.start.call_args.args[1]["prompt"], "make it darker")

    def test_a_model_on_this_computer_that_does_what_it_is_told_runs(self):
        """Edit refused it with every model of this computer, and said of Qwen Image Edit too that it would paint something new."""
        self.with_model("qwen-image-edit-2511-gguf-q4", "Qwen-Image-Edit-2511")
        self.select((120, 380, 300, 180))
        self.write("make it darker")
        self.assertIn(own.line(own.LIGHT, anew=False, part=True), self.said())
        self.assertEqual(str(self.button("Run edit")["state"]), "normal")
        self.assertIsNone(self.button(canvas_tools.ALL_THE_SAME))

    def test_the_card_fits_from_420_px(self):
        """On a narrow card the button has a line of its own, as "Run without references" has."""
        self.select()
        for wide, beside in ((420, False), (799, False), (800, True), (1536, True)):
            self.fixture.tether.rect.return_value = (0, 0, wide, 880)
            self.ws.last_layout = None
            with self.subTest(wide):
                self.write("make it colorful")
                anyway, settings = self.button(canvas_tools.ALL_THE_SAME), next(b for b in self.fixture._widgets(self.ws.main.body, tk.Button) if getattr(b, "tip_text", "") == hint("card.settings"))
                self.assertEqual((self.ws.width, str(anyway.pack_info()["in"]) == str(settings.master)), (wide, beside))
                self.assertLessEqual(self.ws.main.body.winfo_reqwidth(), wide - 14)
                self.write("make the coat brighter")
                self.assertEqual(str(self.button("Run edit").pack_info()["in"]), str(settings.master), "back in its row")

    def test_nothing_runs_all_the_same_while_the_engine_is_off(self):
        self.select()
        off = canvas_start.Missing("The AI engine on this computer is off.", "Start it", lambda: None, "")
        with patch.object(canvas_start, "lacks", return_value=off):
            self.write("make the photo brighter")
            self.assertIsNone(self.button(canvas_tools.ALL_THE_SAME))
            run = self.button("Run edit")
            self.assertEqual((str(run["state"]), run.why), ("disabled", off.words), "a press on it says why")

    def test_with_the_engine_off_it_is_still_the_only_line(self):
        """Nothing is lacking for a slider: "Start it" beside it would lead the wrong way."""
        off = canvas_start.Missing("The AI engine on this computer is off.", "Start it", lambda: None, "")
        with patch.object(canvas_start, "lacks", return_value=off):
            self.write("make the photo brighter")
            self.assertIn(own.line(own.LIGHT, anew=True), self.said())
            self.assertNotIn(off.words, self.said())
            self.write("make the coat brighter")
            self.assertIn(off.words, self.said())
            self.assertFalse([x for x in self.said() if "PhotoCraft does this" in x])

    def test_a_model_that_could_do_it_is_not_kept_from_it(self):
        self.here(own=False)
        self.write("make the photo brighter")
        self.assertIn(own.line(own.LIGHT, anew=False), self.said())
        self.assertTrue(canvas_start.own_work(self.ws).calm)

    def test_after_a_removal_it_says_that_only_one_layer_changes(self):
        """The patch is a layer of its own and would stay dark. From what the watcher really reports: its count of the layers leaves
        Roodini's patches out, so nothing was said of them."""
        rows = [{"id": 2, "name": "Object Removal", "kind": "pixel", "visible": True}, {"id": 1, "name": "Background", "kind": "pixel", "visible": True}]
        for layers, said in ((rows, True), (rows[1:], False)):
            facts = menu.facts_of({"document": {"layers": layers}})
            looked = menu.DocInfo(connected=True, name="a.png", flat=facts["flat"]).snapshot()
            self.pc["flat"] = looked["flat"]
            self.write("make the photo brighter")
            self.assertEqual(own.CHOSEN.strip() in canvas_start.own_work(self.ws).words, said, layers)

    def test_generate_and_an_empty_box_say_nothing(self):
        self.write("")
        self.assertIsNone(canvas_start.own_work(self.ws))
        self.ws.navigate("generate")
        self.ws.drafts["generate"].set("brighter")
        self.assertIsNone(canvas_start.own_work(self.ws))

    def test_what_is_selected_decides_what_it_means(self):
        self.pc["document"].update(width=1000, height=800)
        for box, smaller in (([0, 0, 1000, 800], True), ([10, 10, 100, 100], False)):
            self.pc["selection"] = box
            self.write("make it smaller")
            self.assertEqual(canvas_start.own_work(self.ws) is not None, smaller, box)
            self.write("make it brighter")
            self.assertEqual(own.PART.strip() in canvas_start.own_work(self.ws).words, not smaller, box)


if __name__ == "__main__":
    unittest.main()
