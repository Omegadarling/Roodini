# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What the live check of the rename changed: two sentences that promised more than Roodini does.

- What's new said results an earlier version left in a picture are "still recognised as Roodini's". Live, a picture
  saved with 0.48's results still waiting opened in Roodini as plain layers, untouched, with no Keep or Discard (0.48
  itself keeps that only in memory, so it never came back after a restart either). The line now says what is true.
- Going back across the rename starts 0.48 on OpenFill's folder, as it was before the update: what was changed in
  Roodini since is not there. The question before going back says so in that case.

No PhotoCraft, no real profile, temporary folders only."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

from roodini_photocraft import canvas_help, versions  # noqa: E402


class WhatsNewTests(unittest.TestCase):
    def test_the_third_line_names_the_menu_entry_and_promises_no_results_back(self):
        text = (ROOT / "photocraft" / "CHANGELOG.md").read_text(encoding="utf-8")
        news = versions.news(text, "0.49.0", seen="0.48.0")
        self.assertEqual(len(news), 3)
        self.assertTrue(news[2].startswith("PhotoCraft's Filter > Plug-ins entry is now called Roodini"), news[2])
        self.assertIn("stay as they were", news[2])
        for line in news:
            self.assertNotIn("recognised", line)


class GoingBackQuestionTests(unittest.TestCase):
    def layout(self, before_rename):
        app = Path("C:/Users/artist/AppData/Local/Roodini for PhotoCraft/app")
        return versions.Layout(app, "0.49.0", "0.49.0", "0.48.0", None, before_rename=before_rename)

    def test_across_the_rename_it_says_the_old_version_has_its_own_settings(self):
        old = Path("C:/Users/artist/AppData/Local/OpenFill for PhotoCraft/app/OpenFill for PhotoCraft.pyw")
        text = canvas_help.confirm_text(self.layout(old))
        self.assertEqual(text, "Roodini starts 0.48.0 the next time it starts, with the settings it had before "
                               "this update. Your settings and models here stay as they are.")
        self.assertNotIn("OpenFill", text)

    def test_within_one_name_the_question_is_as_before(self):
        self.assertEqual(canvas_help.confirm_text(self.layout(None)),
                         canvas_help.CONFIRM.format(previous="0.48.0"))


if __name__ == "__main__":
    unittest.main()
