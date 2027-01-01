# SPDX-License-Identifier: Apache-2.0
"""0.57: the line after a Keep, and the card Save a picture (canvas_save), on the whole Canvas bar with a stand-in PhotoCraft."""

import queue
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "tests"), str(ROOT.parent / "gimp-roodini")]

import test_v52_show as show  # noqa: E402
from PIL import Image  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_results,
    canvas_save,
    canvas_say,
    canvas_widgets,
    guide_card,
    outcome,
    save_picture,
    ui,
)
from roodini_photocraft.after_keep import Kept  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.look_back import LookBack  # noqa: E402
from roodini_photocraft.made_with import REMOVED, Step  # noqa: E402
from roodini_photocraft.scale import px  # noqa: E402

KEPT = "Kept. Your photo file is as it was. The new version is not saved yet."


class Rig(show.Rig):
    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.photo = self.folder / "Lake.jpg"
        Image.new("RGB", (32, 24), "green").save(self.photo)
        self.pc["document"]["name"] = "Lake.jpg"
        self.keep = self.service.last_keep = Kept("Lake.jpg")
        self.pc["selection"] = None
        self.calls = queue.Queue()
        self.bar.call_soon = lambda fn, *args: self.calls.put((fn, args))
        self.state = self.service.state.snapshot.return_value
        self.state.update(state="done", kind="fill", variations=[], ended="kept", serial=3)
        self.ready = save_picture.Ready("Lake.jpg", Image.new("RGB", (32, 24), "red"), photo=self.photo, steps=(Step(REMOVED, "RORem"),),
                                        touched=True)
        self.service.read_picture.side_effect = lambda ready=None: self.ready
        self.service.picture_again.side_effect = lambda ready: self.ready
        self.ws.sync()

    def tearDown(self):
        del self.state
        super().tearDown()

    def answer(self, times=1):
        """What the threads have to say, on Tk's thread."""
        for _ in range(times):
            fn, args = self.calls.get(timeout=5)
            fn(*args)

    def later(self):
        """So long after the Keep or the Save that the picture in front is no longer the one it was said in."""
        for told in canvas_save._lines(self.ws):
            told["said_at"] -= canvas_save.SETTLES

    def line(self):
        told = self.ws.told_here()
        return (told["text"], told["actions"]) if told else None

    def card(self, wait=True):
        canvas_save.open_card(self.ws)
        self.assertEqual(self.ws.side_key, "save")
        if wait:
            self.answer()
        return self.ws.side.save

    def files(self):
        return sorted(p.name for p in self.folder.iterdir())


class TheLine(Rig):
    def test_it_says_that_the_photo_is_unchanged_and_leads_on(self):
        self.assertTrue(canvas_save.kept(self.ws))
        self.assertEqual(self.line(), (KEPT, ("save",)))
        said = self.ws.said.line  # beside the bar, as Bring back's
        self.assertEqual([said.text["text"], said.buttons["save"]["text"]], [KEPT, "Save a picture…"])
        with patch.object(self.ws, "panel") as panel:
            said.buttons["save"].invoke()
        panel.assert_called_once_with("save")
        said.buttons["close"].invoke()
        self.assertEqual((self.line(), self.ws.said), (None, None))

    def test_what_was_taken_out_can_be_brought_back_there(self):
        for taken, key, words in ((1, "other", "Bring back the other one"), (2, "others", "Bring back the others")):
            canvas_save.kept(self.ws, taken=taken)
            self.assertEqual(self.line()[1], ("save", key))
            with patch.object(canvas_results, "bring_back") as back:
                button = self.ws.said.line.buttons[key]
                button.invoke()
            self.assertEqual(button["text"], words)
            back.assert_called_once_with(self.ws)

    def test_what_the_keep_had_to_say_comes_first(self):
        canvas_save.kept(self.ws, "Kept result 2, the one visible in PhotoCraft.")
        self.assertEqual(self.line()[0], "Kept result 2, the one visible in PhotoCraft. " + KEPT.removeprefix("Kept. "))

    def test_a_picture_that_was_never_a_file(self):
        for name in ("Generate a fox.png", "Untitled-1"):
            self.pc["document"]["name"] = name
            self.service.last_keep = Kept(name)
            canvas_save.kept(self.ws)
            self.assertEqual(self.line()[0], "Kept. This picture is not saved yet.")

    def test_the_lessons_picture_is_nobodys_photo(self):
        with patch.object(canvas_save, "is_sample", return_value=True):
            self.assertFalse(canvas_save.kept(self.ws))
        self.assertIsNone(self.line())

    def test_it_stays_while_the_tools_change_and_goes_with_the_picture_and_is_there_again_after_a_cancel(self):
        """The new version is still not saved then. What the run has let go cannot be brought back any more."""
        canvas_save.kept(self.ws, taken=2)
        self.assertEqual(self.line(), (KEPT, ("save", "others")))
        for mode in ("fill", "expand", "generate", "select", "remove"):
            self.ws.navigate(mode)
            self.assertIsNotNone(self.line(), mode)
        self.later()
        self.pc["document"]["name"] = "Other.jpg"
        self.assertIsNone(self.line())
        self.pc["document"]["name"] = "Lake.jpg"
        self.assertIsNotNone(self.line())
        self.state.update(state="running", serial=4, fraction=0.1, elapsed=1, text="", title="Edit", previewSeq=0, variations=[])
        self.ws.sync()
        self.state.update(state="cancelled", message="Cancelled")
        self.ws.sync()
        self.assertEqual(self.line(), (KEPT, ("save",)))
        self.assertEqual(self.ws.said.line.text["text"], KEPT)

    def test_a_file_that_photocraft_has_written_since_is_not_as_it_was(self):
        canvas_save.kept(self.ws, taken=1)
        self.keep.saved = "Lake.jpg"  # Ctrl+S (after_keep.Kept.look)
        self.assertEqual(self.line(), ("Kept. PhotoCraft has saved it in Lake.jpg.", ("save", "other")))
        self.ws.sync()
        self.assertEqual(self.ws.said.line.text["text"], "Kept. PhotoCraft has saved it in Lake.jpg.")
        self.service.last_keep = Kept("Lake.jpg", untouched=False)  # it was written while the results still waited
        canvas_save.kept(self.ws)
        self.assertEqual(self.line()[0], "Kept. The new version is not saved yet.")

    def test_an_undo_takes_the_line_along(self):
        """It used to go on saying Kept, and its button would have written the photo as it was as "Lake edited"."""
        canvas_save.kept(self.ws)
        self.keep.undone = True
        self.assertIsNone(self.line())
        self.ws.sync()
        self.assertIsNone(self.ws.said)
        self.keep.undone = False  # Redo
        self.assertEqual(self.line(), (KEPT, ("save",)))
        canvas_save.kept(self.ws, taken=2)
        self.keep.undone = True
        self.assertEqual(self.line(), (canvas_save.UNDONE, ("others",)), "what was taken out can still come back")

    def test_a_keep_from_another_picture_is_answered_there(self):
        self.pc["document"]["name"] = "Castle.jpg"
        canvas_save.kept(self.ws, taken=1)
        self.assertEqual(self.line(), (KEPT, ("other",)), "Save a picture would take the castle")
        self.assertEqual(self.ws.said.line.text["text"], "In Lake.jpg: " + KEPT)
        self.later()
        self.assertEqual(self.line(), (KEPT, ("other",)))
        self.pc["document"]["name"] = "Third.jpg"
        self.assertIsNone(self.line())
        self.pc["document"]["name"] = "Lake.jpg"
        self.assertEqual(self.line(), (KEPT, ("save", "other")))

    def test_the_picture_of_the_results_that_was_in_front_for_a_moment_does_not_count(self):
        """Live: the Keep had brought it to the front, the watcher still said so, and the castle never got its answer."""
        canvas_save.kept(self.ws)
        self.pc["document"]["name"] = "Castle.jpg"
        self.ws.sync()
        self.later()
        self.ws.sync()
        self.assertEqual(self.ws.said.line.text["text"], "In Lake.jpg: " + KEPT)

    def test_a_line_about_another_picture_is_not_lost(self):
        canvas_save.kept(self.ws, taken=1)
        self.later()
        self.pc["document"]["name"] = "Castle.jpg"
        self.service.last_keep = Kept("Castle.jpg")
        canvas_save.kept(self.ws)
        self.assertEqual(self.line()[1], ("save",))
        self.later()
        self.pc["document"]["name"] = "Lake.jpg"
        self.assertEqual(self.line(), (KEPT, ("save", "other")))
        self.pc["document"]["name"] = "Castle.jpg"
        self.ws.dismiss()  # its cross takes this one alone
        self.assertIsNone(self.line())
        self.pc["document"]["name"] = "Lake.jpg"
        self.assertEqual(self.line(), (KEPT, ("save", "other")))
        self.ws.dismiss()
        self.assertEqual((self.line(), self.ws.told), (None, None))

    def test_once_the_picture_is_closed_only_the_new_file_is_left_to_tell(self):
        canvas_save.kept(self.ws, taken=1)
        with patch.dict(self.pc, document=None):
            self.assertIsNone(self.line())
        self.card().go.invoke()
        self.answer()
        self.assertEqual(self.line()[1], ("folder", "next", "other"))
        with patch.dict(self.pc, document=None):
            self.assertEqual(self.line(), ("Saved: Lake edited.jpg.", ("folder", "next")))

    def test_the_other_tools_are_offered_once(self):
        with patch.object(guide_card, "tour_is_due", return_value=True):
            canvas_save.kept(self.ws)
        self.assertEqual(self.line()[1], ("save", "tour"))
        with patch.object(guide_card, "tour") as tour:
            self.ws.said.line.buttons["tour"].invoke()
        tour.assert_called_once_with(self.ws)
        self.assertIsNone(self.line())

    def test_the_results_card_has_no_way_there_while_results_wait(self):
        frame = tk.Frame(self.bar.root)
        line = canvas_say.Line(frame, self.ws, panels=False)
        line.show(canvas_say.told("Kept.", actions=("save",)))
        self.assertNotIn("save", line.buttons)
        self.service.layers = [Mock()]
        with patch.object(self.ws, "notice") as told, patch.object(self.ws, "panel") as panel:
            canvas_save.open_card(self.ws)
        self.assertEqual((told.call_count, panel.call_count), (1, 0))

    def test_the_cursor_is_in_the_name_also_where_the_card_stands_a_moment_later(self):
        """After a press on the line the card had no place yet, the cursor was nowhere, and Enter went to PhotoCraft."""
        def pump(seconds, done=lambda: False):
            end = time.monotonic() + seconds
            while time.monotonic() < end and not done():
                self.bar.root.update()
                time.sleep(0.01)

        with patch.object(self.ws, "sync"):
            canvas_save.open_card(self.ws)
        made = self.ws.side.save
        self.assertIsNone(self.ws.side.point)
        with patch.object(made, "_mark_name") as marked:
            with patch.object(self.ws, "sync"):
                pump(0.1)
            marked.assert_not_called()
            self.ws.last_layout = None
            self.ws.sync()
            pump(5, lambda: marked.called)
            marked.assert_called_once_with()

    def test_every_action_has_words(self):
        self.assertLessEqual({"save", "folder", "next", "other", "others", "tour"}, set(outcome.ACTIONS))


class InOneRow(Rig):
    """Two rows more pushed Edit's card up, and the bar lay over the photo's lower edge on a small laptop."""

    def setUp(self):
        super().setUp()
        self.service.look_back = LookBack(self.service)
        self.service.look_back.there = "Lake.jpg"

    def height(self, line):
        self.bar.root.update_idletasks()
        return line.frame.winfo_reqheight()

    def test_the_words_the_buttons_and_the_cross(self):
        for taken, tour, short in ((0, False, []), (2, False, []), (1, False, []), (2, True, ["others", "tour"])):
            with self.subTest(taken=taken, tour=tour), patch.object(guide_card, "tour_is_due", return_value=tour):
                canvas_save.kept(self.ws, taken=taken)
                for mode in ("remove", "fill", "generate"):
                    self.ws.navigate(mode)
                    line = self.ws.said.line if mode == "remove" else self.ws.main.line
                    self.assertEqual(line.text["text"], KEPT)
                    parents = {str(b.master) for key, b in line.buttons.items() if key != "close"}
                    self.assertEqual((len(parents), "hold" in line.buttons), (1, True))
                    if tour and sys.platform != "win32":
                        continue  # wide letters or buttons: the four go below the sentence
                    self.assertEqual(line.buttons["save"].master.master, line.text.master, "in the row of the sentence")
                    self.assertLessEqual(self.height(line), max(px(40), 3 * line.text.tk.call("font", "metrics", line.text["font"], "-linespace") + px(4)))
                    self.assertLessEqual(line.frame.winfo_reqwidth(), self.ws.work_wide)
                    for key in ("others", "tour"):
                        if key in line.buttons:
                            self.assertEqual(line.buttons[key]["text"],
                                             canvas_say.SHORT[key] if key in short else outcome.ACTIONS[key], (mode, key))

    def test_long_words_never_take_more_room_than_they_must(self):
        with patch.object(guide_card, "tour_is_due", return_value=True):
            canvas_save.kept(self.ws, "Kept result 2, the one visible in PhotoCraft.", taken=2)
        self.ws.navigate("fill")
        line = self.ws.main.line
        lines = 2 * line.text.tk.call("font", "metrics", line.text["font"], "-linespace")
        self.assertLessEqual(self.height(line), line.buttons["save"].winfo_reqheight() + lines + px(8), "two lines and the buttons below")

    def test_beside_the_preview_of_expand(self):
        """There it is no row more: the card stays as tall as it was."""
        self.ws.navigate("expand")
        before, wide = self.ws.main.measure(), next(
            child for child in self.ws.main.line.frame.master.winfo_children() if child.winfo_class() == "Canvas")
        canvas = int(wide["width"])
        with patch.object(guide_card, "tour_is_due", return_value=True):
            canvas_save.kept(self.ws, taken=2)
        line = self.ws.main.line
        self.assertEqual(sorted(line.buttons), ["close", "hold", "others", "save", "tour"])
        self.bar.root.update_idletasks()
        after = self.ws.main.measure()
        self.assertLessEqual(after[1] - before[1], px(6), (before, after))
        self.assertEqual(after[0], before[0])
        self.assertLess(int(wide["width"]), canvas - px(400))
        line.buttons["close"].invoke()
        self.assertEqual((self.ws.main.measure(), int(wide["width"])), (before, canvas))
        self.ws.tell("It did not work.", level="fail")  # what a run has to say stands over it, as before
        self.assertFalse(line.frame.winfo_manager())
        self.assertGreater(self.ws.main.measure()[1], before[1])

    def test_a_small_bar_has_them_below_and_none_reaches_out_of_it(self):
        self.bar.prefs["canvasCompact"] = True
        with patch.object(guide_card, "tour_is_due", return_value=True):
            canvas_save.kept(self.ws, taken=2)
        line = self.ws.said.line
        self.bar.root.update_idletasks()
        self.assertLessEqual(line.frame.winfo_reqwidth(), self.ws.work_wide)
        self.assertEqual([line.buttons[key]["text"] for key in ("save", "hold", "others", "tour")],
                         ["Save a picture…", "Hold for original", "Bring back the others", "Show me the other tools"])

    def test_the_original_is_offered_only_where_there_is_one(self):
        canvas_save.kept(self.ws)
        self.assertEqual(self.line()[1], ("save", "hold"))
        self.service.look_back.there = None
        self.assertEqual(self.line()[1], ("save",))


class TheButtonOnTheToolbar(Rig):
    """Six of seven looked for a way to save again, in the settings, the menus and PhotoCraft's own dialogs."""

    def spot(self):
        return next(hit for hit in self.ws.strips["engine"].hits if hit[4] in ("save", "explain") and hit[0] == 160)

    def test_it_opens_the_card_at_any_time(self):
        for mode in ("remove", "fill", "select", "expand", "generate"):
            self.ws.navigate(mode)
            self.assertEqual(self.spot()[4], "save", mode)
        with patch.object(self.ws, "panel") as panel:
            self.ws.invoke("save", None, None)
        panel.assert_called_once_with("save")

    def test_grey_with_the_reason_where_there_is_nothing_to_save(self):
        self.pc["document"], self.pc["documentKey"] = None, ""
        self.ws.sync()
        hit = self.spot()
        self.assertEqual((hit[4], hit[5]), ("explain", canvas_widgets.NO_PICTURE))

    def test_a_pick_does_not_stand_in_the_way(self):
        """Its answer comes in a moment, and the picture is read after it."""
        self.ws.navigate("select")
        busy = [True, True, False]
        self.service.busy.side_effect = lambda: busy.pop(0) if len(busy) > 1 else busy[0]
        with patch.object(canvas_save, "only_picks", return_value=True):
            card = self.card()
        self.assertEqual(card.ready.name, "Lake.jpg")
        self.assertEqual(busy, [False])


class AfterAKeep(Rig):
    """The results card calls it (canvas_results._Results.act)."""

    def kept(self, action="selected", ended="kept", note="", aside="", taken=0):
        self.service.layers = [SimpleNamespace(label="RORem", origin=SimpleNamespace(width=24, height=24), rgba=bytes(24 * 24 * 4))
                               for _ in range(2)]
        self.state.update(variations=["1", "2"], variationSet=1, shown=0, ended="", spot=None)
        self.ws.sync()

        def keep(_which):
            self.service.layers = []
            self.state.update(variations=[], ended=ended)
            return note

        self.service.keep.side_effect = keep
        self.service.aside_words.return_value, self.service.aside_count.return_value = aside, taken
        self.ws.main.results.act(action)
        self.answer()
        return self.line()

    def test_keep_keep_all_and_discard(self):
        self.assertEqual(self.kept(aside="The other result was taken out. You can bring it back until you run again.", taken=1),
                         (KEPT, ("save", "other")))
        self.assertEqual(self.kept("all", "kept_all"), (KEPT, ("save",)))
        self.assertEqual(self.kept("none", "discarded", aside="Results discarded.", taken=2), ("Results discarded.", ("bring",)))

    def test_results_that_were_undone_were_not_kept(self):
        self.ws.told = None
        self.assertEqual(self.kept(ended="undone", note="The results were undone."), ("The results were undone.", ()))


class TheCard(Rig):
    def test_one_press_makes_the_file(self):
        canvas_save.kept(self.ws, taken=1)
        card = self.card()
        self.assertEqual((card.name.get(), card.kind, card.where["text"], card.about["text"]),
                         ("Lake edited", "jpg", self.folder.name, "Lake.jpg · 32 × 24 pixels, full size"))
        before = self.photo.read_bytes()
        card.go.invoke()
        self.answer()
        self.assertEqual((self.files(), self.photo.read_bytes()), (["Lake edited.jpg", "Lake.jpg"], before))
        self.assertIsNone(self.ws.side)
        text, actions = self.line()
        self.assertEqual(text, "Saved: Lake edited.jpg. When you close it, PhotoCraft asks once more: you can press Don't Save.")
        self.assertEqual(actions, ("folder", "next", "other"))
        with patch.object(save_picture, "show") as shown:
            self.ws.said.line.buttons["folder"].invoke()
        shown.assert_called_once_with(self.folder / "Lake edited.jpg")
        self.assertEqual(self.card().name.get(), "Lake edited 2", "and the next one has a name of its own")

    def test_the_card_keeps_its_size_while_the_picture_is_read(self):
        """So that nothing moves away from the pointer, with a name as long as the words of a Generate."""
        self.ready = save_picture.Ready("Generate a fox as a postman in a small village in the hills.png",
                                        Image.new("RGB", (1024, 1024)), made=True)
        card = self.card(wait=False)
        before = self.ws.side.measure()
        self.answer()
        self.assertEqual(self.ws.side.measure(), before)
        self.assertRegex(card.about["text"], r"^Generate a fox .*\.\.\. · 1024 × 1024 pixels, full size$")

    def said(self, called="x", **more):
        """What the line says once the picture was saved."""
        self.ready = replace(self.ready, **more)
        self.pc["document"]["name"] = self.ready.name
        card = self.card()
        card.name.set(called)
        card.go.invoke()
        self.answer()
        return self.line()[0].partition(". ")[2]

    def test_what_photocraft_may_ask_when_the_picture_is_closed(self):
        """Jonas stood before "Do you want to save the changes you made to market_square.jpg?" and feared for the photo. Ruth was told
        that it stays as it is, whatever she answers, but not which button to press."""
        asks = "When you close it, PhotoCraft asks once more: you can press Don't Save."
        self.assertEqual(self.said(), asks)
        with patch.object(save_picture, "usual_folder", return_value=self.folder):
            self.assertEqual(self.said("a", photo=None), asks, "one that was dropped has a name and no path")
        self.assertEqual(self.said("b", name="Lake.png", photo=self.folder / "Lake.png"), asks)
        layers = canvas_save.AT_THE_END
        self.assertEqual(self.said("c", photo=self.folder / "Lake.psd"), layers, "PhotoCraft writes its layers into that file")
        self.keep.saved = "Lake.jpg"
        self.assertEqual(self.said("d", name="Lake.jpg", photo=self.photo), layers, "it has done so already")
        self.keep.saved, self.keep.untouched = "", True
        self.assertEqual(self.said("e", steps=(), touched=False), "", "nothing of Roodini's is in it")
        self.assertEqual(self.said("f", steps=(), cut=True), asks)
        self.assertEqual(self.said("g", steps=(), cut=False, touched=True), asks,
                         "after Flatten Image PhotoCraft's Save would write into the photo itself")

    def test_a_see_through_png_is_not_ruined(self):
        """Hannah saw a black dog's picture in the folder and saved it twice."""
        clear = Image.new("RGBA", (32, 24))
        self.assertIn(canvas_save.DARK, self.said("a", image=clear, see_through=True))
        self.assertNotIn(canvas_save.DARK, self.said("b.jpg"))

    def test_the_line_goes_once_the_picture_has_changed(self):
        self.said()
        file = self.service.last_save
        self.assertEqual((file.name, file.changed), ("Lake.jpg", False))
        file.changed = True
        self.assertIsNone(self.line())
        file.changed = False
        self.assertIsNotNone(self.line())

    def test_enter_in_the_name_and_an_ending_that_was_typed(self):
        card = self.card()
        card.name.set("for Zoë.png")
        card.save()
        self.answer()
        self.assertEqual(self.files(), ["Lake.jpg", "for Zoë.png"])

    def test_two_quick_enters_do_not_save_a_card_nobody_has_seen(self):
        """The first one opened it, with the cursor in the name; the second wrote the file."""
        card = self.card()
        card.name.set("for Zoë.png")
        with patch.object(canvas_save, "time", SimpleNamespace(monotonic=lambda: card.came + 0.2)), patch.object(card, "save") as save:
            self.assertEqual(card._enter(), "break")
            save.assert_not_called()
        ui.enter_is_up(self.bar.root)
        card.came -= 1.0
        with patch.object(card, "save") as save:
            card._enter()
            save.assert_called_once_with()
            card._enter()  # still held down
            save.assert_called_once_with()

    def test_png_where_something_is_see_through(self):
        self.ready = save_picture.Ready("Lake.jpg", Image.new("RGBA", (32, 24)), photo=self.photo, see_through=True)
        card = self.card()
        self.assertEqual((card.kind, card.white["text"]), ("png", " "))
        card.kinds["jpg"].invoke()
        self.assertEqual((card.kind, card.white["text"]), ("jpg", canvas_save.WHITE))
        card.tick.invoke()  # what the file says about AI takes nothing away from that
        self.assertEqual((card.white["text"], card.words["text"]), (canvas_save.WHITE, canvas_save.NO_AI))
        self.assertTrue(card.white.row.winfo_manager())

    def test_a_name_that_is_taken_is_a_question(self):
        card = self.card()
        card.name.set("Lake")
        card.go.invoke()
        self.answer()
        self.assertIn("Lake.jpg is your photo itself", card.problem["text"])
        self.assertTrue(card.ask.winfo_manager())
        before = self.photo.read_bytes()
        other = next(b for b in card.ask.winfo_children() if b["text"] == canvas_save.OTHER_NAME)
        other.invoke()
        self.assertEqual((card.name.get(), card.ask.winfo_manager(), card.problem["text"]), ("Lake edited", "", ""))
        card.name.set("Lake")
        card.go.invoke()
        self.answer()
        next(b for b in card.ask.winfo_children() if b["text"] == canvas_save.REPLACE).invoke()
        self.answer()
        self.assertEqual(self.files(), ["Lake.jpg"])
        self.assertNotEqual(self.photo.read_bytes(), before)

    def test_the_tick_shows_what_the_file_will_say_and_is_remembered(self):
        card = self.card()
        height = card.words.row.winfo_manager()
        self.assertEqual((card.say.get(), card.words["text"]), (False, " "))
        card.tick.invoke()
        self.assertEqual(card.words["text"], "Edited with AI: Roodini (RORem) painted over parts of this photo")
        self.assertEqual((height, card.words.row.winfo_manager()), ("pack", "pack"), "the card does not grow under the pointer")
        self.assertIs(self.bar.prefs[canvas_save.NOTE], True)
        card.go.invoke()
        self.answer()
        with Image.open(self.folder / "Lake edited.jpg") as im:
            self.assertIn(save_picture.EDITED_WITH_AI.encode(), im.info["xmp"])
        self.ready = save_picture.Ready("Lake.jpg", Image.new("RGB", (8, 8)), photo=self.photo)
        card = self.card()
        self.assertEqual((card.say.get(), card.words["text"]), (True, canvas_save.NO_AI))

    def test_what_the_photos_own_file_says_about_ai(self):
        """The card said "Roodini used no AI in this picture" to a file that carries the mark, and the new file lost it."""
        said = "Edited with AI: Roodini (RORem) painted over parts of this photo"
        self.ready = save_picture.Ready("Lake.jpg", Image.new("RGB", (8, 8)), photo=self.photo,
                                        marked=(save_picture.EDITED_WITH_AI, said))
        card = self.card()
        self.assertEqual(card.words["text"], canvas_save.SAYS_ALREADY)  # the tick is off: it is said all the same
        card.tick.invoke()
        self.assertEqual(card.words["text"], said)
        card.tick.invoke()
        card.go.invoke()
        self.answer()
        self.assertEqual(save_picture.marked(self.folder / "Lake edited.jpg"), (save_picture.EDITED_WITH_AI, said))

    def test_before_and_after(self):
        card = self.card()
        self.assertEqual(str(card.whats[True]["state"]), "disabled", "there is no before")
        self.ws.panel(None)
        self.ready = save_picture.Ready("Lake.jpg", Image.new("RGB", (32, 24), "red"), photo=self.photo, before=(32, 24))
        card = self.card()
        card.whats[True].invoke()
        self.assertEqual((card.name.get(), card.about["text"]),
                         ("Lake before and after", "Lake.jpg · 66 × 24 pixels, side by side"))
        self.assertEqual((card.worded.get(), bool(card.wording.master.winfo_manager())), (True, True))
        card.wording.invoke()  # Before and After are left out, and the next time as well
        self.assertIs(self.bar.prefs[canvas_save.WORDS_ON], False)
        card.whats[False].invoke()
        self.assertEqual((card.name.get(), card.about["text"]), ("Lake edited", "Lake.jpg · 32 × 24 pixels, full size"))
        self.assertFalse(card.wording.master.winfo_manager())
        card.name.set("For the customer")
        card.whats[True].invoke()
        self.assertEqual(card.name.get(), "For the customer", "a name that was typed stays")
        card.go.invoke()
        self.answer()
        with Image.open(self.folder / "For the customer.jpg") as im:
            self.assertEqual((im.size, im.getpixel((8, 12))[1] > 100, im.getpixel((58, 12))[0] > 200), ((66, 24), True, True))

    def test_the_card_goes_along_with_the_picture_in_front(self):
        """It stayed, with the other picture's name in small letters, and Save wrote that one."""
        card = self.card()
        card.name.set("Our summer")
        castle = self.folder / "Castle.jpg"
        Image.new("RGB", (16, 8)).save(castle)
        self.ready = save_picture.Ready("Castle.jpg", Image.new("RGB", (16, 8)), photo=castle)
        self.pc["document"]["name"] = "Castle.jpg"
        self.ws.sync()
        self.assertEqual((card.picture, card.ready, card.name.get()), ("Castle.jpg", None, ""))
        self.answer()
        self.assertEqual((self.ws.side.save, card.name.get(), card.about["text"]),
                         (card, "Castle edited", "Castle.jpg · 16 × 8 pixels, full size"))
        self.ws.panel(None)
        self.pc["document"]["name"] = "Lake.jpg"
        self.assertEqual(self.card(wait=False).name.get(), "Our summer", "what was typed for the first one is there again")
        self.answer()

    def test_an_answer_about_the_picture_before_counts_for_nothing(self):
        card = self.card(wait=False)
        late = self.calls.get(timeout=5)
        self.ready = save_picture.Ready("Castle.jpg", Image.new("RGB", (16, 8)))
        self.pc["document"]["name"] = "Castle.jpg"
        self.ws.sync()
        late[0](*late[1])
        self.assertIsNone(card.ready)
        self.answer()
        self.assertEqual(card.ready.name, "Castle.jpg")

    def test_what_was_saved_is_said_wherever_the_person_is(self):
        """Saved while the castle was in front, the line about it waited in the other picture."""
        canvas_save.kept(self.ws, taken=1)
        card = self.card()
        card.go.invoke()
        self.pc["document"]["name"] = "Castle.jpg"
        self.ws.sync()
        self.assertEqual(card.picture, "Lake.jpg", "a Save that was pressed is finished first")
        self.answer()
        self.assertEqual((self.line(), self.ws.side), (("Saved: Lake edited.jpg.", ("folder", "next", "other")), None))
        self.assertEqual(self.ws.said.line.text["text"], "Saved: Lake edited.jpg.")
        self.pc["document"]["name"] = "Lake.jpg"
        self.assertIn(canvas_save.ASKS, self.line()[0])

    def test_a_file_that_may_lack_the_last_changes_says_so(self):
        """PhotoCraft did not answer any more. "Your new file is safe either way" would have the person close it unsaved."""
        card = self.card()
        self.ready = replace(self.ready, unsure=True)
        card.go.invoke()
        self.answer()
        said = f"Saved: Lake edited.jpg. {canvas_save.MAYBE_OLDER}"
        self.assertEqual((self.files(), self.line()), (["Lake edited.jpg", "Lake.jpg"], (said, ("folder", "next"))))
        self.later()
        self.pc["document"] = None
        self.assertEqual(self.line(), (said, ("folder", "next")), "also once the picture is closed")

    def test_save_pressed_while_the_picture_is_read_counts(self):
        card = self.card(wait=False)
        self.assertEqual(card.about["text"], canvas_save.READING)
        card.go.invoke()
        self.assertEqual((card.go["text"], str(card.go["state"])), ("Saving…", "disabled"))
        self.answer(2)
        self.assertEqual(self.files(), ["Lake edited.jpg", "Lake.jpg"])

    def test_a_name_that_was_typed_is_never_lost(self):
        card = self.card(wait=False)
        card.name.set("Our summer")  # before the picture is read
        self.answer()
        self.assertEqual(card.name.get(), "Our summer")
        self.service.picture_again.side_effect = ControlError("lost the connection")
        card.go.invoke()
        self.answer()
        self.assertEqual((card.name.get(), card.problem["text"], card.go["text"]), ("Our summer", canvas_save.BUSY, "Save"))
        self.ws.panel(None)
        self.assertEqual(self.card().name.get(), "Our summer")
        self.pc["document"]["name"] = "Other.jpg"  # another picture has a name of its own
        self.ws.panel(None)
        self.ready = save_picture.Ready("Other.jpg", Image.new("RGB", (8, 8)))
        self.assertEqual(self.card().name.get(), "Other edited")

    def test_what_roodini_cannot_write_without_loss(self):
        said = save_picture.cannot("rgb", 16)
        self.service.read_picture.side_effect = RuntimeError(said)
        card = self.card()
        self.assertEqual(card.problem["text"], said)
        self.service.read_picture.side_effect = lambda ready=None: self.ready
        card.go.invoke()  # reads it again: the person may have changed the picture's mode
        self.answer(2)
        self.assertIn("Lake edited.jpg", self.files())

    def test_a_folder_of_ones_choice_and_one_that_is_gone(self):
        card, other = self.card(), self.folder / "Prints"
        other.mkdir()
        with patch("tkinter.filedialog.askdirectory", return_value=str(other)) as ask:
            card.other.invoke()
        self.assertEqual((ask.call_args.kwargs["initialdir"], card.where["text"]), (str(self.folder), "Prints"))
        other.rmdir()
        card.go.invoke()
        self.answer()
        self.assertIn("not there any more", card.problem["text"])
        with patch("tkinter.filedialog.askdirectory", return_value=""):
            card.other.invoke()
        self.assertEqual(card.folder, other, "Cancel changes nothing")

    def test_a_photo_whose_folder_is_not_known(self):
        self.ready = save_picture.Ready("Lake.jpg", Image.new("RGB", (8, 8)))
        with patch.object(save_picture, "usual_folder", return_value=self.folder):
            self.assertEqual(self.card().folder, self.folder)

    def test_no_name(self):
        card = self.card()
        card.name.set("  ... ")
        card.go.invoke()
        self.assertEqual((card.problem["text"], self.files()), (canvas_save.NEEDS_NAME, ["Lake.jpg"]))

    def test_a_save_that_was_pressed_is_finished_without_the_card(self):
        for what, leave in (("the cross", lambda: self.ws.panel(None)), ("another tool", lambda: self.ws.navigate("fill"))):
            with self.subTest(what):
                card = self.card(wait=False)
                card.go.invoke()
                leave()
                self.assertTrue(card.closed)
                self.answer(2)
                self.assertTrue(self.line()[0].startswith("Saved: "))
                self.ws.navigate("remove")
        self.assertEqual(self.files(), ["Lake edited 2.jpg", "Lake edited.jpg", "Lake.jpg"])

    def test_or_why_not_is_told(self):
        """Closed while it said "Saving…", the card took the reason along: no file, and not a word."""
        card = self.card()
        card.name.set("Lake")
        card.go.invoke()
        self.ws.panel(None)
        with patch.object(self.ws, "notice") as told:
            self.answer()
        told.assert_called_once_with("Lake.jpg was not saved. There is a file called Lake.jpg already.")
        self.assertEqual((self.line(), self.files()), (None, ["Lake.jpg"]))
        self.assertEqual(self.card().name.get(), "Lake")  # the name waits
        self.ws.panel(None)
        self.service.read_picture.side_effect = ControlError("lost the connection")
        card = self.card(wait=False)
        card.go.invoke()
        self.ws.panel(None)
        with patch.object(self.ws, "notice") as told:
            self.answer()
        told.assert_called_once_with("Lake.jpg was not saved. " + canvas_save.BUSY)

    def test_nor_is_it_lost_with_another_picture_in_front(self):
        card = self.card()
        card.name.set("Lake")
        card.go.invoke()
        self.ready = save_picture.Ready("Castle.jpg", Image.new("RGB", (16, 8)))
        self.pc["document"]["name"] = "Castle.jpg"
        with patch.object(self.ws, "notice") as told:
            self.answer()
        self.assertIn("Lake.jpg was not saved.", told.call_args.args[0])
        self.assertEqual((card.picture, card.problem["text"]), ("Castle.jpg", ""))
        self.answer()

    def test_a_card_that_was_closed_meanwhile(self):
        card = self.card(wait=False)
        self.ws.panel(None)
        self.answer()
        self.assertTrue(card.closed)
        card = self.card()
        card.go.invoke()
        self.ws.panel(None)
        self.answer()
        self.assertTrue(self.line()[0].startswith("Saved: "), "the file is there, so it is said")

    def test_nothing_is_open_or_something_runs(self):
        for change in ({"document": None, "documentKey": None}, {"connected": False}):
            with self.subTest(change), patch.dict(self.pc, change), patch.object(self.ws, "notice") as told:
                canvas_save.open_card(self.ws)
                self.assertEqual(told.call_count, 1)
        self.service.busy.return_value = True
        with patch.object(self.ws, "notice") as told, patch.object(self.ws, "panel") as panel:
            canvas_save.open_card(self.ws)
        self.assertEqual((told.call_count, panel.call_count), (1, 0))


if __name__ == "__main__":
    unittest.main()
