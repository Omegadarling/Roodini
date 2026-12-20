# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Roodini rename (0.49.0), words: everything an artist reads says Roodini.

Sentences, window titles, tips, the browser page, the Help card and the What's new card name Roodini; the core's
messages point at Filters > Roodini and roodini.log, and the companion still hides them (outcome.GIMP_WORDS).
Names that other parts own and still read the old way (helper tabs, History steps, headers, node ids, paths of
older versions) are not sentences and are left to their own tests. Reads files and constants only.
"""

import ast
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

from roodini_photocraft import (  # noqa: E402
    bridge,
    canvas_help,
    canvas_recents,
    canvas_results,
    canvas_start,
    canvas_tools,
    engine_link,
    engine_pictures,
    layer_scope,
    outcome,
    selection,
    service,
    starting,
    tips,
    versions,
)

from roodini import backend, ui_text  # noqa: E402

SRC = ROOT
PACKAGES = (ROOT / "photocraft" / "roodini_photocraft", ROOT / "gimp-roodini" / "roodini")
ENTRY = ROOT / "gimp-roodini" / "gimp-roodini.py"  # the GIMP plug-in's own messages and menu
# "OpenFill" followed by a word of a sentence: what an artist would read. Helper tab and History names
# ("OpenFill export", "OpenFill mask 2.png", "OpenFill result") are names, not sentences, and are allowed.
SENTENCE = re.compile(r"\bOpenFill(?:'s)? (?!(?:export|mask|selection|texture samples|results?|layer|removal|"
                      r"correction|picture|for PhotoCraft\b|LaMa \(native)\b)[a-z]")
# The upstream project, named on purpose (credit, the GIMP plug-in of older versions).
UPSTREAM = ("OpenFill by Beckett Harriman", "beckettharriman/openfill")
# Sentences about what 0.48 and earlier left under the old name (profile copy, installer): they must say OpenFill.
OLD_VERSION = ("OpenFill's old name", "installed as OpenFill", "OpenFill's folder", "not one OpenFill made")


def _docstrings(tree: ast.AST) -> set[int]:
    """Strings that stand alone as a statement: docstrings, also one placed after a function's first line."""
    return {id(node.value) for node in ast.walk(tree)
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)}


def sentences_with_old_name(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skip = _docstrings(tree)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
            text = node.value
            if any(credit in text for credit in UPSTREAM + OLD_VERSION):
                continue
            if SENTENCE.search(text):
                found.append(f"{path.relative_to(SRC)}:{node.lineno}: {text[:90]!r}")
    return found


class NoOldNameInSentencesTests(unittest.TestCase):
    def test_every_companion_and_core_string(self):
        found = sentences_with_old_name(ENTRY)
        for package in PACKAGES:
            for path in sorted(package.rglob("*.py")):
                found += sentences_with_old_name(path)
        self.assertEqual(found, [])

    def test_the_guard_sees_a_sentence_and_lets_a_name_through(self):
        self.assertTrue(SENTENCE.search("OpenFill is busy. Try again."))
        self.assertTrue(SENTENCE.search("Check that OpenFill's own engine runs."))
        for name in ("OpenFill export", "OpenFill mask 2.png", "OpenFill result", "OpenFill results",
                     "OpenFill texture samples", "X-OpenFill-Key", "OpenFill for PhotoCraft.pyw"):
            self.assertIsNone(SENTENCE.search(name), name)

    def test_the_browser_page(self):
        page = (PACKAGES[0] / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("<title>Roodini for PhotoCraft</title>", page)
        self.assertIn('aria-label="Hide Roodini controls"', page)
        self.assertIn('<span class="name">Roodini</span>', page)
        self.assertIn("Roodini runs on ComfyUI.", page)
        self.assertIn('"Hide Roodini controls" : "Show Roodini controls"', page)
        # Outside comments and the request header old clients send, the old name is gone from the page.
        code = re.sub(r"<!--.*?-->|//[^\n]*", "", page, flags=re.S)
        left = [line.strip() for line in code.splitlines() if "OpenFill" in line and "X-OpenFill-Key" not in line]
        self.assertEqual(left, [])


class WordsTests(unittest.TestCase):
    def test_cards_and_windows(self):
        self.assertEqual(canvas_help.VERSION_LINE.format(version="0.49.0"), "Roodini for PhotoCraft 0.49.0")
        self.assertEqual(canvas_help.STAYED.format(running="0.49.0"), "Roodini stays on 0.49.0.")
        self.assertTrue(canvas_help.CONFIRM.startswith("Roodini starts {previous} the next time it starts."))
        self.assertIn(("Remove", "Select something and click Remove. Roodini paints in the background where it was."),
                      canvas_help.TOOLS)
        self.assertIn((tips.TOGGLE_KEYS, "Hide Roodini or show it again."), canvas_help.SHORTCUTS)
        self.assertEqual(canvas_start.TITLE, "Set up Roodini")
        self.assertEqual(canvas_start.HEADLINE, "Roodini needs an AI engine. It is free and runs on this computer.")
        self.assertEqual((starting.TITLE, starting.TEXT, starting.DETAIL),
                         ("Roodini", "Starting PhotoCraft with Roodini…",
                          "The Roodini toolbars appear in PhotoCraft in a few seconds."))
        self.assertEqual(canvas_tools.INTERFACE_NEXT, "Roodini uses the new size the next time it starts.")
        self.assertTrue(canvas_recents.NOT_HERE.startswith("Roodini can't show this picture from here."))
        self.assertEqual(canvas_results.NO_ORIGINAL, "Roodini has no copy of the original for these results.")

    def test_messages(self):
        self.assertEqual(engine_pictures.KEEPS.format(size="3 KB", computer="Desk"),
                         "Roodini keeps 3 KB of old pictures on Desk.")
        self.assertEqual(engine_link.OWN_LOOKING, "Roodini is starting. It is looking for the AI engine on this "
                                                  "computer.")
        self.assertEqual(layer_scope.PICTURE_TIP,
                         "Roodini works on everything you see. The result goes on top of all layers.")
        self.assertEqual(bridge.LEFT_OPEN.format(name="x.png"),
                         "A tab Roodini opened is still open: x.png. Close it without saving.")
        self.assertIn("Roodini changed neither", service.TWO_ALIKE)
        self.assertIn("while Roodini was looking", selection.PICK_STALE)
        self.assertEqual(tips.CONTROLS["engine.logs"], "Open the folder with roodini.log and comfyui.log.")

    def test_core_messages_point_at_the_renamed_gimp_menu_and_log(self):
        self.assertEqual(backend.SETTINGS_MENU, "Filters > Roodini > Generative Fill Settings")
        self.assertEqual(ui_text.PROGRESS_TITLE.format(title="Fill"), "Roodini - Fill")
        self.assertIn("roodini.log", ui_text.OPEN_LOG_FOLDER_TIP)
        self.assertIn("Filters > Roodini", outcome.GIMP_WORDS)
        self.assertIn("roodini.log", outcome.GIMP_WORDS)
        self.assertIn("Filters > OpenFill", outcome.GIMP_WORDS)  # a message of an older core is hidden as well

    def test_whats_new_says_the_new_name_first(self):
        text = (ROOT / "photocraft" / "CHANGELOG.md").read_text(encoding="utf-8")
        # The rename's own section starts with the new name, wherever later versions put it under [Unreleased].
        self.assertIn("\n### 0.49.0\n\n- OpenFill's Baby (OpenFill for PhotoCraft) is now called Roodini for PhotoCraft",
                      text)
        self.assertLess(text.index("## [Unreleased]"), text.index("\n### 0.49.0\n"))
        news = versions.news(text, "0.49.0", seen="0.48.0")
        self.assertEqual(len(news), 3)
        self.assertTrue(news[0].startswith("OpenFill's Baby (OpenFill for PhotoCraft) is now called Roodini"))
        self.assertIn("carry over", news[0])
        self.assertIn("PhotoCraft with Roodini", news[1])
        self.assertGreater(versions.version_key("0.49.0"), versions.version_key("0.48.0"))

    def test_the_gimp_plug_in_says_roodini(self):
        # Filters > Roodini, its procedures' help and the core's GIMP-only dialogs; the upstream credit stays.
        text = ENTRY.read_text(encoding="utf-8")
        for said in ('Roodini " + __version__', "Asks the Roodini supervisor"):
            self.assertIn(said, text)
        self.assertNotIn('OpenFill " + __version__', text)
        self.assertIn("Stable Boy by Torben", text)
        self.assertIn("OpenFill by Beckett Harriman", text)
        setup = (PACKAGES[1] / "ui_setup.py").read_text(encoding="utf-8")
        self.assertIn("Roodini runs its AI models in ComfyUI", setup)


if __name__ == "__main__":
    unittest.main()
