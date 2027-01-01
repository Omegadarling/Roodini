# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""A real box for the prompt (usability review 0.44.3, round 3, item 23).

The prompt on the Generate and Edit cards is a box of two lines that grows to eight with the text. Enter runs and
Shift+Enter makes a new line. Ctrl+Z and Ctrl+Y undo and redo, a right-click opens the box's own Cut, Copy, Paste and
Select all, and Up on the first line brings earlier prompts from History. While a Generate or Edit job runs, its card
keeps the box, so the next prompt can be written; Enter there waits for the job. The box's text is the tool's draft,
which History, Recent and the job read and set as before. Withdrawn Tk windows and the Canvas tests' in-memory editor;
the clipboard and the modal menu popup are stubbed."""

import sys
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_r1_words as words  # noqa: E402
from roodini_photocraft import canvas_tools, ui  # noqa: E402
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft.tips import WAIT_JOB  # noqa: E402

KEY = SimpleNamespace(state=0)  # an arrow key without Shift or Ctrl


class PromptBoxCase(words.Fixture):
    def box(self, mode):
        self.ws.navigate(mode)
        field = self.ws.main.field
        self.assertIsInstance(field, cw.PromptText)
        field.update_idletasks()  # the card body in its canvas item gives the box its width
        return field

    def run_job(self, kind):
        self.service.busy.return_value = True
        self.service.state.snapshot.return_value.update(
            state="running", fraction=0.3, elapsed=4, text="Painting", kind=kind, title=kind.title(), previewSeq=1,
            model="", message="")
        self.ws.sync()

    def end_job(self):
        self.service.busy.return_value = False
        self.service.state.snapshot.return_value = {"state": "idle", "variations": []}
        self.ws.sync()


class BoxTests(PromptBoxCase):
    def test_two_lines_that_grow_to_eight(self):
        for mode in ("generate", "fill"):
            with self.subTest(mode=mode):
                field, draft = self.box(mode), self.ws.drafts[mode]
                draft.set("")
                self.assertEqual(int(field["height"]), 2)
                self.assertEqual(field["wrap"], "word")
                draft.set("one\ntwo\nthree\nfour\nfive")
                self.assertEqual(int(field["height"]), 5)
                self.assertEqual(field.get(), "one\ntwo\nthree\nfour\nfive")
                draft.set("\n".join(f"line {n}" for n in range(20)))
                self.assertEqual(int(field["height"]), 8)  # at most eight: the rest scrolls in the box
                draft.set("a lighthouse")
                self.assertEqual(int(field["height"]), 2)
        self.service.start.assert_not_called()

    def test_a_454_character_prompt_shows_whole(self):
        # Seen live: of a 454-character prompt, 127 characters were visible in the one-line field.
        field = self.box("fill")
        text = ("replace the cloudy sky with a clear evening sky and warm light on the hills, keep the lake "
                "reflections and the boat exactly as they are, ") * 3
        text = text[:454]
        self.ws.drafts["fill"].set(text)
        field.update_idletasks()
        field.fit()
        self.assertEqual(tuple(field.yview()), (0.0, 1.0), f"height {field['height']}")
        self.assertGreater(int(field["height"]), 3)

    def test_enter_runs_and_shift_enter_makes_a_new_line(self):
        for mode in ("generate", "fill"):
            with self.subTest(mode=mode), patch.object(self.ws, "submit") as submit:
                field = self.box(mode)
                self.ws.drafts[mode].set("a lighthouse")
                self.assertTrue(field.bind("<Return>") and field.bind("<KP_Enter>"))
                self.assertTrue(field.bind("<Shift-Return>"))
                self.assertEqual(field._newline(), "break")  # Shift+Enter
                submit.assert_not_called()
                self.assertEqual(self.ws.drafts[mode].get(), "a lighthouse\n")
                field.insert("insert", "at dusk")
                ui.enter_is_up(field._root())
                for _held_down in range(2):
                    self.assertEqual(field._enter(), "break")  # Enter: runs, once, and adds no line
                submit.assert_called_once_with()
                self.assertEqual(self.ws.drafts[mode].get(), "a lighthouse\nat dusk")
        self.service.start.assert_not_called()

    def test_a_prompt_of_several_lines_reaches_the_job_as_written(self):
        field = self.box("fill")
        self.bar.go.disabled = False
        field.insert("1.0", "make the coat blue")
        field._newline()
        field.insert("insert", "keep the buttons")
        with patch.object(self.bar.settings_view, "generation_options", return_value={}):
            field._enter()
        kind, body = self.service.start.call_args.args
        self.assertEqual((kind, body["prompt"]), ("fill", "make the coat blue\nkeep the buttons"))
        self.assertEqual(self.bar.prefs["prompts"][0], "make the coat blue\nkeep the buttons")

    def test_ctrl_z_and_ctrl_y_undo_and_redo_typing(self):
        field, draft = self.box("generate"), self.ws.drafts["generate"]
        command = "Command" if field.tk.call("tk", "windowingsystem") == "aqua" else "Control"
        self.assertTrue(field.bind(f"<{command}-Key-z>") and field.bind(f"<{command}-Key-y>"))
        field.insert("insert", "a red ")
        field.edit_separator()
        field.insert("insert", "kite")
        self.assertEqual(draft.get(), "a red kite")
        self.assertEqual(field._undo_key(KEY), "break")  # Ctrl+Z
        self.assertEqual(draft.get(), "a red ")
        self.assertEqual(field.redo(), "break")  # Ctrl+Y
        self.assertEqual(draft.get(), "a red kite")
        field._undo_key(SimpleNamespace(state=0x1))  # Ctrl+Shift+Z redoes too: nothing left to redo
        self.assertEqual(draft.get(), "a red kite")
        # A prompt put in by History or Recent is one step back to what was typed.
        canvas_tools.use_prompt(self.bar, draft, "three boats")
        self.assertEqual((field.get(), field.index("insert")), ("three boats", "1.11"))
        field.undo()
        self.assertEqual(draft.get(), "a red kite")
        field.undo()
        field.undo()
        field.undo()  # more than there is to undo: nothing happens
        self.assertEqual(draft.get(), "")

    def test_a_draft_the_box_opens_with_is_not_undone(self):
        self.ws.drafts["fill"].set("make it night")
        field = self.box("fill")
        self.assertEqual(field.index("insert"), field.index("end-1c"))  # round 1: the cursor at the end
        field.undo()
        self.assertEqual(field.get(), "make it night")

    def test_the_box_keeps_tk_errors_as_errors_and_lets_go_on_destroy(self):
        field, draft = self.box("fill"), self.ws.drafts["fill"]
        with self.assertRaises(tk.TclError):
            field.index("sel.first")  # no selection
        field.update()  # no Python error was left over for the main loop
        before = len(draft.trace_info())
        self.ws.navigate("generate")
        self.ws._settled(everything=True)
        self.assertFalse(field.winfo_exists())
        self.assertEqual(len(draft.trace_info()), before - 2)  # the box's and its grey example's
        draft.set("still a draft")
        self.assertEqual(self.ws.drafts["fill"].get(), "still a draft")


class MenuTests(PromptBoxCase):
    def open_menu(self, field):
        with patch.object(self.ws, "context_menu") as card_menu, \
                patch.object(tk.Menu, "tk_popup", autospec=True) as popup:
            field.event_generate("<<ContextMenu>>", x=6, y=6, rootx=field.winfo_rootx() + 6,
                                 rooty=field.winfo_rooty() + 6)
        card_menu.assert_not_called()  # not the card's Reset position menu
        popup.assert_called_once()
        menu = popup.call_args.args[0]
        items = [(menu.entrycget(i, "label"), str(menu.entrycget(i, "state")))
                 for i in range(menu.index("end") + 1) if menu.type(i) == "command"]
        return menu, items

    def test_right_click_offers_cut_copy_paste_and_select_all(self):
        field = self.box("fill")
        self.ws.drafts["fill"].set("make the coat blue")
        _menu, items = self.open_menu(field)
        self.assertEqual(items, [("Cut", "disabled"), ("Copy", "disabled"), ("Paste", "normal"),
                                 ("Select all", "normal")])
        field.tag_add("sel", "1.14", "1.18")  # "blue"
        menu, items = self.open_menu(field)
        self.assertEqual([state for _label, state in items], ["normal"] * 4)
        with patch.object(field, "clipboard_clear") as clear, patch.object(field, "clipboard_append") as append:
            menu.invoke("Copy")
            clear.assert_called_once_with()
            append.assert_called_once_with("blue")
            self.assertEqual(field.get(), "make the coat blue")
            menu.invoke("Cut")
            self.assertEqual(self.ws.drafts["fill"].get(), "make the coat ")
        with patch.object(field, "clipboard_get", return_value="red") as get:
            menu.invoke("Paste")
            get.assert_called_once_with()
        self.assertEqual(self.ws.drafts["fill"].get(), "make the coat red")
        menu.invoke("Select all")
        self.assertEqual(field.get("sel.first", "sel.last"), "make the coat red")
        with patch.object(field, "clipboard_get", side_effect=tk.TclError("empty")):
            menu.invoke("Paste")  # nothing on the clipboard: nothing changes
        self.assertEqual(self.ws.drafts["fill"].get(), "make the coat red")
        field.undo()
        self.assertEqual(self.ws.drafts["fill"].get(), "make the coat ")
        self.service.start.assert_not_called()

    def test_an_empty_box_cannot_select_all(self):
        field = self.box("generate")
        self.ws.drafts["generate"].set("")
        _menu, items = self.open_menu(field)
        self.assertEqual(dict(items)["Select all"], "disabled")


class RecallTests(PromptBoxCase):
    def test_up_on_the_first_line_brings_earlier_prompts(self):
        self.bar.prefs["prompts"] = ["a blue lake at dawn", "three boats"]
        field, draft = self.box("generate"), self.ws.drafts["generate"]
        draft.set("a castle on a hill, half written")
        field.update_idletasks()
        self.assertEqual(field._arrow(KEY, 1), "break")  # Up
        self.assertEqual(field.get(), "a blue lake at dawn")
        self.assertEqual(self.bar.prefs["prompts"][0], "a castle on a hill, half written")  # never lost
        field._arrow(KEY, 1)
        self.assertEqual(field.get(), "three boats")
        field._arrow(KEY, 1)
        self.assertEqual(field.get(), "three boats")  # the oldest stays
        field._arrow(KEY, -1)
        field._arrow(KEY, -1)  # Down twice: back to the draft
        self.assertEqual(field.get(), "a castle on a hill, half written")
        self.assertEqual(self.bar.prefs["prompts"],
                         ["a castle on a hill, half written", "a blue lake at dawn", "three boats"])
        self.service.start.assert_not_called()

    def test_up_inside_the_text_moves_the_cursor(self):
        self.bar.prefs["prompts"] = ["three boats"]
        field, draft = self.box("fill"), self.ws.drafts["fill"]
        draft.set("make it night\nkeep the moon")
        field.update_idletasks()
        field.mark_set("insert", "2.3")
        self.assertIsNone(field._arrow(KEY, 1))  # not on the first line: Tk moves the cursor up
        self.assertIsNone(field._arrow(SimpleNamespace(state=0x1), 1))  # Shift+Up selects
        field.mark_set("insert", "1.3")
        self.assertIsNone(field._arrow(KEY, -1))  # Down from the first of two lines moves down
        self.assertEqual(draft.get(), "make it night\nkeep the moon")
        self.assertEqual(field._arrow(KEY, 1), "break")
        self.assertEqual(draft.get(), "three boats")

    def test_history_and_recent_still_fill_the_box(self):
        field, draft = self.box("generate"), self.ws.drafts["generate"]
        draft.set("half written")
        self.assertTrue(canvas_tools.use_prompt(self.bar, draft, "a red kite over the sea"))  # Shift-click on Recent
        self.assertEqual(field.get(), "a red kite over the sea")
        self.assertEqual(self.bar.prefs["prompts"][0], "half written")
        self.assertEqual(field.placeholder.winfo_manager(), "")  # the grey example hides
        draft.set("")
        self.assertEqual(field.placeholder.winfo_manager(), "place")


class RunningJobTests(PromptBoxCase):
    def test_the_box_stays_usable_while_a_job_runs(self):
        for mode, kind in (("generate", "generate"), ("fill", "fill")):
            with self.subTest(mode=mode):
                self.box(mode)
                draft = self.ws.drafts[mode]
                draft.set("a lighthouse at dusk")
                self.run_job(kind)
                card = self.ws.main
                self.assertEqual(card.name, "progress")
                field = card.field
                self.assertIsInstance(field, cw.PromptText)
                labels = [w["text"] for w in self.widgets(card.body, tk.Label)]
                self.assertIn(canvas_tools.NEXT_PROMPT[mode], labels)
                self.assertEqual(field.get(), "", "\"is it going to do it twice?\"")
                field.insert("end", "a harbor in fog")
                self.assertEqual(draft.get(), "a lighthouse at dusk", "what runs is still in the tool's box")
                self.assertEqual(field._enter(), "break")  # Running still waits for the job
                self.assertEqual(self.toast(), WAIT_JOB)
                self.service.start.assert_not_called()
                self.service.cancel.assert_not_called()
                self.end_job()
                self.assertEqual(self.ws.main.name, mode)
                self.assertEqual(self.ws.main.field.get(), "a harbor in fog")

    def test_other_jobs_keep_their_card_as_it_was(self):
        self.ws.navigate("remove")
        self.run_job("fill")
        self.assertEqual(self.ws.main.name, "progress")
        self.assertFalse(hasattr(self.ws.main, "field"))
        self.assertFalse(list(self.widgets(self.ws.main.body, tk.Text)))

    def test_a_resize_while_the_job_runs_keeps_the_next_prompt(self):
        self.box("fill")
        self.run_job("fill")
        self.ws.next_words["fill"].set("abcdefghij" * 12)
        card, field = self.ws.main, self.ws.main.field
        field.mark_set("insert", "1.33")
        self.fixture.tether.rect.return_value = (0, 0, 799, 925)
        self.ws.sync()
        self.assertIs(self.ws.main, card)  # rebuilt in place, not replaced
        self.assertEqual(self.ws.main.field.index("insert"), "1.33")
        self.assertEqual(self.ws.main.field.get(), "abcdefghij" * 12)
        self.service.cancel.assert_not_called()


if __name__ == "__main__":
    unittest.main()
