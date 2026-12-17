"""Round 1 follow-ups made after the review fixes were merged: the cursor in a long draft, paste into a selected
number, the method a rating is filed under, and the word "picture" in every check."""

import re
import sys
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_r1_words as words  # noqa: E402
from openfill_photocraft import canvas_results, canvas_widgets, ui  # noqa: E402

# The package beside the tests: src/openfill_photocraft in the private tree, openfill_photocraft in the public one.
SRC = next(p for p in (Path(__file__).resolve().parents[1] / d / "openfill_photocraft" for d in ("src", "."))
           if p.is_dir())
LONG = ("replace the cloudy sky with a clear evening sky and warm light on the hills, "
        "keep the lake reflections and the boat exactly as they are")


class LongDraftTests(words.Fixture):
    def test_toolbar_click_shows_the_cursor_at_the_end_of_a_long_draft(self):
        ws = self.ws
        ws.drafts["fill"].set(LONG)
        strip = ws.strips["operations"]
        with patch.object(tk.Entry, "focus_force", autospec=True):
            strip._down(words.event(words.TOOLS["fill"], 27))
            strip._up(words.event(words.TOOLS["fill"], 27))
        field = ws.main.field
        self.assertEqual(field.index("insert"), len(LONG))
        # The test windows are never mapped, but the card body sits in a canvas window item, which gives the box
        # its real laid-out width.
        field.update_idletasks()
        self.assertGreater(field.winfo_width(), 100)
        inset = int(field["bd"]) + int(field["highlightthickness"])
        last_in_view = field.index(f"@{field.winfo_width() - inset - 1}")
        self.assertGreaterEqual(last_in_view + 1, field.index("insert"),
                                f"cursor at {field.index('insert')}, box shows up to {last_in_view}, "
                                f"xview {field.xview()}")

    def test_a_short_draft_still_starts_at_the_left_edge(self):
        ws = self.ws
        ws.drafts["fill"].set("a red coat")
        strip = ws.strips["operations"]
        with patch.object(tk.Entry, "focus_force", autospec=True):
            strip._down(words.event(words.TOOLS["fill"], 27))
            strip._up(words.event(words.TOOLS["fill"], 27))
        field = ws.main.field
        field.update_idletasks()
        self.assertEqual(field.xview()[0], 0.0)
        self.assertEqual(field.index("insert"), len("a red coat"))


class NumberPasteTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.dispose)
        self.value = tk.StringVar(self.root, "8")
        self.field = canvas_widgets.number(self.root, self.value)

    def dispose(self):
        # Fonts are cached per Tk; the next test's window must not find this one's (as in test_r1_grow).
        ui._cache.clear()
        ui.FONTS = None
        self.root.destroy()

    def test_a_paste_replaces_the_selected_value(self):
        self.field.selection_range(0, "end")
        canvas_widgets._number_paste(SimpleNamespace(widget=self.field))
        self.assertEqual(self.value.get(), "")
        # Tk's own paste then puts the clipboard text at the cursor, which is now the whole value.
        self.field.insert("insert", "200")
        self.assertEqual(self.value.get(), "200")

    def test_without_a_selection_a_paste_goes_in_at_the_cursor(self):
        self.field.selection_clear()
        self.field.icursor("end")
        canvas_widgets._number_paste(SimpleNamespace(widget=self.field))
        self.assertEqual(self.value.get(), "8")

    def test_the_paste_rule_runs_before_the_entry_class_binding(self):
        tags = self.field.bindtags()
        self.assertLess(tags.index(canvas_widgets.NUMBER_TAGS[0]), tags.index("Entry"))
        self.assertTrue(self.root.bind_class(canvas_widgets.NUMBER_TAGS[0], "<<Paste>>"))


class FiledAsTests(unittest.TestCase):
    def test_ratings_keep_the_method_names_from_before_round_1(self):
        self.assertEqual(canvas_results._filed_as("Made by fal.ai · paid"), "fal.ai cloud")
        picked = "OpenAI · gpt-image-2.5-flare"
        self.assertEqual(canvas_results._filed_as(picked + " · paid"), picked)
        for name in ("Ideogram", "Local background repair", "fal.ai cloud", ""):
            self.assertEqual(canvas_results._filed_as(name), name)

    def test_the_review_book_gets_the_filed_name_while_the_card_shows_the_paid_title(self):
        book = SimpleNamespace(calls=[], set=lambda *a: book.calls.append(a))
        body = SimpleNamespace(after_cancel=lambda t: None, after=lambda ms, f: "timer")
        results = SimpleNamespace(loading=False, current=("set", 0), book=book, method="Made by fal.ai · paid",
                                  rating=4, note=SimpleNamespace(get=lambda: ""), timer=None,
                                  card=SimpleNamespace(body=body), save=lambda: None)
        canvas_results._Results.changed(results)
        self.assertEqual(book.calls, [(1, "fal.ai cloud", 4, "")])
        self.assertEqual(results.method, "Made by fal.ai · paid")


class PictureWordTests(unittest.TestCase):
    def test_no_check_in_the_companion_says_image(self):
        found = []
        for path in [*SRC.glob("*.py"), SRC / "static" / "index.html"]:
            for n, line in enumerate(path.read_text("utf-8").splitlines(), 1):
                if re.search(r"Open an image in PhotoCraft", line):
                    found.append(f"{path.name}:{n}")
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
