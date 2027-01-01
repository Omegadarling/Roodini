# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What the third round of beginners met in Edit, Generate and Expand: a stranger's cat for "sunglasses", words that were gone in the
other tool, a box that showed the running words once more, 21 shapes without a word, and the best of four pictures behind an arrow.
No engine, no PhotoCraft."""

import io
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_photocraft_itself as itself  # noqa: E402
import test_r2_change as change  # noqa: E402
import test_r2_prompt as boxes  # noqa: E402
import test_v53_contract as contract  # noqa: E402
from PIL import Image  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_bar,
    canvas_expand,
    canvas_recents,
    canvas_select_bar,
    canvas_start,
    canvas_tools,
    generate_size,
    point_at,
    references,
    ui,
)
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft.selection import Outcome  # noqa: E402
from roodini_photocraft.selection_advice import picture_key  # noqa: E402

CAT = "sunglasses on the cat"


class AnotherCat(unittest.TestCase):
    """"The button that says whole photo wrecks your photo, great." The starter model, and all of the photo is selected."""

    def setUp(self):
        self.rig = itself.TheEditCard()
        self.addCleanup(self.rig.doCleanups)
        self.rig.setUp()
        self.ws, self.bar = self.rig.ws, self.rig.bar
        self.rig.select()
        self.rig.service.bridge.selection_area = (self.rig.pc["documentKey"], "100.0%")
        self.bar.go.disabled = False

    def test_it_asks_and_pointing_is_the_bright_button(self):
        self.rig.write(CAT)
        self.assertIn(canvas_start.ANOTHER, self.rig.said())
        self.assertNotIn(canvas_tools.PAINTS_ANEW, self.rig.said(), "said once, and short")
        self.assertIsNone(self.rig.button("Run edit"))
        point, anyway = self.rig.button(canvas_tools.POINT_AT), self.rig.button(canvas_tools.ALL_THE_SAME)
        self.assertEqual((point["bg"], anyway["bg"]), (cw.MINT, cw.FACE))
        with patch.object(point_at, "begin") as begin:
            point.invoke()
        begin.assert_called_once_with(self.ws)

    def test_enter_does_not_run_it_and_the_quiet_button_does(self):
        self.rig.write(CAT)
        with patch.object(self.ws, "notice") as notice:
            canvas_tools.run_from_prompt(self.ws)
            self.ws.submit()
        self.assertEqual([call.args for call in notice.call_args_list], [(canvas_start.ANOTHER,)] * 2)
        self.rig.service.start.assert_not_called()
        self.rig.button(canvas_tools.ALL_THE_SAME).invoke()
        self.rig.service.start.assert_called_once()

    def test_not_where_the_photo_stays_under_it_or_a_part_is_selected(self):
        self.rig.write(CAT)
        self.ws.settings["fill"]["strength"] = 0.4  # Change amount
        self.assertIsNone(canvas_start.own_work(self.ws))
        self.ws.settings["fill"].clear()
        self.rig.service.bridge.selection_area = (self.rig.pc["documentKey"], "67.0%")
        self.assertIsNone(canvas_start.own_work(self.ws), "the picture around a dog reaches all edges, too")

    def test_not_with_a_model_that_does_what_it_is_told(self):
        self.rig.here(own=False)
        self.rig.write(CAT)
        self.assertNotIn(canvas_start.ANOTHER, self.rig.said())


class WhereAPictureGoes(boxes.PromptBoxCase):
    """"New layer? I want a new sheet of its own.\""""

    def setUp(self):
        super().setUp()
        self.pc = self.bar.watcher.snapshot.return_value
        self.pc["selection"] = None

    def lines(self):
        return [w["text"] for w in self.widgets(self.ws.main.body, tk.Label) if w.winfo_manager() and w.master.winfo_manager()]

    def test_a_new_image_without_a_selection_and_a_layer_with_one(self):
        self.box("generate")
        self.assertIn("New image", self.lines())
        self.pc["selection"] = [10, 10, 200, 200]
        self.assertEqual(self.ws.target, "auto")
        self.service.bridge.selection_area = (self.pc["documentKey"], "100.0%")
        with patch.object(canvas_bar, "all_selected", return_value=True):
            self.assertEqual(self.ws.target, "image", "everything is still selected from Edit")

    def test_what_somebody_has_chosen_holds(self):
        self.box("generate")
        self.ws.choose_target("auto")
        self.assertEqual((self.ws.target, self.bar.prefs[canvas_bar.TARGET]), ("auto", "auto"))
        with patch.object(canvas_bar.Workspace, "open"):
            self.assertEqual(canvas_bar.Workspace(self.bar).target, "auto", "also the next time")
        self.assertIsNone(canvas_start.to_edit(self.ws))
        self.bar.prefs[canvas_bar.TARGET] = 7  # a file somebody has written into
        self.assertEqual(canvas_bar.Workspace(self.bar).target, "image")

    def test_the_way_to_edit_takes_the_words_along(self):
        self.box("fill")
        self.ws.drafts["fill"].set("make it blue")
        self.box("generate")
        self.ws.drafts["generate"].set(CAT)
        self.ws.sync()
        self.assertIn(canvas_start.NEW_PICTURE, self.lines())
        canvas_start.to_edit(self.ws).press()
        self.assertEqual((self.ws.mode, self.ws.drafts["fill"].get()), ("fill", CAT))
        self.assertIn("make it blue", self.bar.prefs["prompts"], "nothing written is lost")

    def test_with_no_photo_open_nothing_is_said(self):
        self.box("generate")
        self.pc["document"] = None
        self.assertIsNone(canvas_start.to_edit(self.ws))


class TheWordsGoAlong(boxes.PromptBoxCase):
    """"My words are gone, gotta type again. Annoying.\""""

    def words(self, mode):
        self.ws.navigate(mode)
        return self.ws.drafts[mode].get()

    def write(self, mode, words):
        self.ws.navigate(mode)
        self.ws.drafts[mode].set(words)

    def test_from_generate_to_edit_and_back(self):
        self.write("generate", CAT)
        self.assertEqual(self.words("fill"), CAT)
        self.ws.drafts["fill"].set(CAT + ", blue ones")
        self.assertEqual(self.words("generate"), CAT + ", blue ones")
        self.assertEqual(self.words("fill"), CAT + ", blue ones")

    def test_also_by_way_of_select(self):
        self.write("generate", CAT)
        self.ws.navigate("select")
        self.assertEqual(self.words("fill"), CAT)

    def test_words_that_were_written_there_stay(self):
        self.ws.drafts["fill"].set("make it blue")
        self.ws.drafts["generate"].set(CAT)
        self.assertEqual([self.words(mode) for mode in ("generate", "fill", "generate")], [CAT, "make it blue", CAT])

    def test_an_earlier_version_gives_way_and_is_in_history(self):
        self.write("fill", CAT)
        self.assertEqual(self.words("generate"), CAT)
        self.ws.drafts["generate"].set("cool " + CAT)
        self.assertEqual(self.words("fill"), "cool " + CAT)
        self.assertIn(CAT, self.bar.prefs["prompts"], "nothing written is lost")

    def test_another_wish_does_not_take_its_place(self):
        self.write("generate", "a pine tree on a hill")
        self.write("fill", "make the coat blue")
        self.assertEqual(self.words("generate"), "a pine tree on a hill")

    def test_who_empties_the_box_does_not_get_them_again(self):
        self.write("generate", CAT)
        self.write("fill", "")
        self.ws.wrote_in = "generate"
        self.assertEqual(self.words("fill"), "")

    def test_once_a_result_is_kept_they_leave_both_boxes(self):
        self.write("generate", CAT)
        self.words("fill")
        canvas_start.used_up(self.ws, "fill", CAT)
        self.assertEqual([self.ws.drafts[mode].get() for mode in ("fill", "generate")], ["", ""])


class WhatComesNext(boxes.PromptBoxCase):
    """"Next prompt? I have not even got the first." """

    def test_the_words_are_back_when_the_run_has_ended(self):
        for mode, kind in (("generate", "generate"), ("fill", "fill")):
            with self.subTest(mode):
                self.box(mode)
                self.ws.drafts[mode].set(CAT)
                self.run_job(kind)
                self.assertEqual(self.ws.main.field.get(), "")
                self.end_job()
                self.assertEqual(self.ws.main.field.get(), CAT)

    def test_what_was_written_meanwhile_is_what_comes_next(self):
        self.box("fill")
        self.ws.drafts["fill"].set(CAT)
        self.ws.ran = "fill", CAT
        self.run_job("fill")
        self.ws.main.field.insert("end", "make the sky red")
        self.end_job()
        self.assertEqual(self.ws.main.field.get(), "make the sky red")
        self.assertEqual(self.ws.next_words["fill"].get(), "")
        canvas_start.used_up(self.ws, "fill", CAT)
        self.assertEqual(self.ws.drafts["fill"].get(), "make the sky red", "a Keep takes only what ran")


class TheShapes(unittest.TestCase):
    """"21 rows of only numbers. No postcard, no upright.\""""

    def test_few_and_each_with_a_word(self):
        rows = generate_size.menu("1:1")
        self.assertLessEqual(len(rows), 9)
        self.assertIn(("2:3", "Upright 2:3, a postcard"), rows)
        for ratio, words in rows:
            wide, high = map(float, ratio.split(":"))
            self.assertTrue(words.startswith(("Square" if wide == high else "Wide" if wide > high else "Upright") + f" {ratio}"), words)

    def test_none_is_lost(self):
        for now in ("1:1", "2.39:1"):
            named = [ratio for ratio, _words in generate_size.menu(now)]
            self.assertIn(now, named)
            self.assertEqual(sorted([*named, *generate_size.others(now)]), sorted(generate_size.RATIOS))
        self.assertEqual(generate_size.short("1:2.39"), "Upright 1:2.39")


class TheShapeMenu(boxes.PromptBoxCase):
    def test_a_choice_is_taken(self):
        self.box("generate")
        self.ws.target = "image"
        self.ws.sync()
        button = next(b for b in self.widgets(self.ws.main.body, tk.Button) if b["text"].startswith("Square 1:1"))
        with patch.object(cw, "popup", side_effect=lambda _button, menu, **_: menu.invoke("Upright 2:3, a postcard")):
            button.invoke()
        self.assertEqual(self.bar.size_name.get(), "2:3")
        self.ws.main.refresh()
        self.assertTrue(button["text"].startswith("Upright 2:3"))
        with patch.object(cw, "popup") as popup:
            button.invoke()
        self.assertEqual(popup.call_args.kwargs["at"], 3, "the keyboard begins at the one in use")


class AllOfThem(change.ResultsCardTests):
    """"I nearly missed it because it was hidden behind the small arrow. This is the best.\""""

    def many(self, count, width=1200):
        layers = self.svc.layers
        self.svc.layers = [*layers, *(change.PCLayer(20 + i, f"Generate ({i + 3})", layers[0].origin, layers[0].rgba, visible=False) for i in range(count - 2))]
        self.svc.state.variations = [layer.name for layer in self.svc.layers]
        self.ws.width = width
        return self.build()

    def numbers(self, review):
        return [w.itemcget(w.find_all()[2], "text") for w in review.strip.winfo_children() if isinstance(w, tk.Canvas)]

    def test_up_to_five_are_seen_at_once(self):
        for count in (3, 4, 5):
            with self.subTest(count):
                self.doCleanups()
                self.setUp()
                review = self.many(count)
                self.assertEqual(self.numbers(review), [str(n + 1) for n in range(count)])
                self.assertFalse([b for b in change.widgets(review.strip, tk.Button)], "no arrows")

    def test_a_small_window_has_as_many_as_fit(self):
        review = self.many(5, 620)
        self.root.update_idletasks()
        self.assertGreaterEqual(len(self.numbers(review)), 3)
        self.assertLessEqual(review.strip.winfo_reqwidth(), 620)

    def pressed(self):
        self.build()
        next(b for b in change.widgets(self.card.body, tk.Button) if b.cget("text").strip() == "Change this one").invoke()
        for thread in [t for t in threading.enumerate() if t.name == "Roodini change this one"]:
            thread.join(5)
        for function, args in self.calls:
            function(*args)

    def test_change_this_one_offers_the_others(self):
        for count, action in ((1, "other"), (3, "others")):
            self.doCleanups()
            self.setUp()
            self.svc.aside_count, self.svc.aside_words = lambda n=count: n, lambda: "They were taken out."
            self.pressed()
            self.ws.tell.assert_called_once_with("They were taken out.", actions=(action,))

    def test_and_they_do_come_back(self):
        svc = change.new_picture(change.service())
        self.assertEqual(svc.change_this_one(), ("", True))
        self.assertEqual(svc.aside_count(), 1)


for _name in [name for name in dir(change.ResultsCardTests) if name.startswith("test_")]:
    setattr(AllOfThem, _name, None)  # they run where they are


def png(colour="green"):
    out = io.BytesIO()
    Image.new("RGB", (80, 120), colour).save(out, format="PNG")
    return out.getvalue()


class ARecentPicture(unittest.TestCase):
    """"I expect it opens big." It said that it could not show the picture."""

    MADE = canvas_recents.Made("2:3", "2", ("the cat",), "Generate A fox.png", (7, 8))

    def setUp(self):
        self.tabs, self.layers, self.ran = [{"name": "Generate A fox.png", "index": 3}], [{"id": 7}], []

        def run(command, **params):
            self.ran.append((command, params))
            return {"layers": self.layers} if command == "document.inspect" else {}

        client = SimpleNamespace(call=lambda _what: {"session": {"documents": self.tabs}}, run=run)
        opened = SimpleNamespace(name="Generate A fox 2.png", layers=[SimpleNamespace(id=41)])
        self.service = SimpleNamespace(client=client, busy=lambda: False, layers=[], _operation_lock=threading.Lock(), open_picture=Mock(return_value=opened))
        canvas_recents.record(self.service, [png(), png("red")], "A fox", made=self.MADE)
        self.first, self.second = self.service._canvas_recents

    def test_the_one_that_is_there_comes_to_the_front(self):
        canvas_recents.open_picture(self.service, self.first)
        self.assertEqual(self.ran[-1], ("document.activate", {"document": 3}))
        self.service.open_picture.assert_not_called()

    def test_one_that_was_taken_out_or_closed_is_opened_anew_and_only_once(self):
        canvas_recents.open_picture(self.service, self.second)
        pictures, name = self.service.open_picture.call_args.args
        self.assertEqual((Image.open(io.BytesIO(pictures[0])).getpixel((5, 5))[:3], name), ((255, 0, 0), "Generate: A fox"))
        there = self.service._canvas_recents[1]
        self.tabs, self.layers = [{"name": "Generate A fox 2.png", "index": 4}], [{"id": 41}]
        canvas_recents.open_picture(self.service, there)
        self.service.open_picture.assert_called_once()
        self.assertEqual(self.ran[-1], ("document.activate", {"document": 4}))
        self.assertFalse(self.service._operation_lock.locked())

    def test_not_while_something_else_goes_on(self):
        self.service.layers = [1]
        with self.assertRaises(ValueError):
            canvas_recents.open_picture(self.service, self.second)
        self.assertEqual(self.ran, [])
        self.assertFalse(self.service._operation_lock.locked())

    def test_they_do_not_fill_the_memory(self):
        with patch.object(canvas_recents, "KEPT", len(self.first.whole)):
            kept = canvas_recents._light((self.first, self.second))
        self.assertEqual([bool(one.whole) for one in kept], [True, False])

    def test_shift_click_brings_the_shape_and_the_references_too(self):
        """"The words are back, but the format is still wide and my cat and castle are still in Reference 2." """
        try:
            root = tk.Tk()
        except tk.TclError as err:
            self.skipTest(str(err))
        self.addCleanup(root.destroy)
        self.addCleanup(setattr, ui, "FONTS", None)
        self.addCleanup(ui._cache.clear)
        root.withdraw()
        self.service.generate_references = references.ReferenceImages()
        self.service.generate_references.put(["the castle"])
        bar = SimpleNamespace(service=self.service, keep_unsent=lambda *_: False, pick_size=Mock(), megapixels=tk.StringVar(root, "1"), _fill_models=Mock())
        card, words, row = SimpleNamespace(bar=bar, ws=SimpleNamespace(notice=Mock(), sync=Mock())), tk.StringVar(root), tk.Frame(root)
        with patch.object(tk.Misc, "bind", autospec=True, side_effect=tk.Misc.bind) as bind:
            canvas_recents.populate(card, row, words)
        next(call.args[2] for call in bind.call_args_list if call.args[1:2] == ("<Shift-Button-1>",))(None)
        bar.pick_size.assert_called_once_with("2:3")
        self.assertEqual((words.get(), bar.megapixels.get(), self.service.generate_references.items()), ("A fox", "2", ("the cat",)))


class OnAMac(contract.Rig):
    """A click in the card's small preview is a job of its own, and no pick of the line: Edit has to hear of it all the same."""

    def test_edit_says_what_was_taken(self):
        self.ws.navigate("fill")
        self.ws.drafts["fill"].set("make the red leather jacket green")
        with patch.object(self.ws, "panel"):
            point_at.begin(self.ws)
        person = ("person", Mock())
        self.bar.call_soon = lambda job, *args: job(*args)
        self.pc["selection"], self.ws.live = (10, 10, 40, 40), None  # nothing lights up on the picture there
        for key, said in ((self.pc["documentKey"], ("The red leather jacket is selected.", person)), ("an earlier pick", None)):
            with self.subTest(key):
                memory = canvas_select_bar.seen(self.ws)
                memory.taken = memory.pointing = None
                self.ws.navigate("select")
                memory.pointing = picture_key(self.pc), None, None
                self.service.selection.outcome = Outcome("click", "replace", key, named="the red leather jacket", other=person)
                with patch.object(self.ws, "slim", return_value=False):
                    point_at.follow(self.ws, memory, self.pc)
                self.assertEqual(self.ws.mode, "fill")
                taken = canvas_select_bar.seen(self.ws).taken
                self.assertEqual(taken and (taken.text, taken.other), said)


class TheSizeInExpand(boxes.PromptBoxCase):
    def test_about_16_9_is_whole(self):
        """"Beside the numbers stands abou, cut off.\""""
        self.bar.watcher.snapshot.return_value["document"].update(width=1536, height=1024)
        self.ws.navigate("expand")
        panel = self.ws.main.refresh.__self__
        font = self.bar.fonts.body
        for size, margins, said in (((1536, 1024), (0, 176, 608, 0), "1536 × 1024   →   2144 × 1200 px · about 16:9"),
                                    ((12000, 8000), (0, 1000, 4000, 0), "16000 × 9000 px · 16:9"), ((12000, 8000), (4000, 0, 4000, 0), "20000 × 8000 px")):
            with self.subTest(size=size):
                panel.size = size
                panel.set_values(margins)
                text = panel.size_label["text"]
                self.assertTrue(text.endswith(said) or (sys.platform == "darwin" and said.endswith(text)), text)
                self.assertTrue(text.endswith(said.partition("→")[2].strip() or said), text)
                self.assertLessEqual(font.measure(text), canvas_expand.SIZE_CHARS * font.measure("0"))


if __name__ == "__main__":
    unittest.main()
