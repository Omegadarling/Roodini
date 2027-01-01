# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The rules for everything the setup says (setup_words.py): short sentences, everyday words, at most one bright button, few other
things to click, no hint for a button that is not there. The words are the design; whether they have room on the card is measured
in test_setup_draw.py, with Tk's own type."""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

from roodini_photocraft import setup_run, setup_view  # noqa: E402
from roodini_photocraft import setup_words as w  # noqa: E402

from roodini import setup_plan  # noqa: E402

# Words for the people who build it, not for the people who use it. Models have names nobody needs: a part is called by what it does.
NEVER = re.compile(r"\b(GPU|VRAM|nodes?|checksum|hash|archive|unpack\w*|extract\w*|backend|server|port|proxy|cache|models?|LaMa|RORem|WeVisOne|"
                   r"DreamShaper|mask|layer|prompt|error|failed|invalid|please note|simply|just|verify|abort|execute|supervisor|queue|retry|"
                   r"CUDA|logs?)\b", re.I)
# The longest a blank becomes, as good as one can know it.
FILL = dict(
    so_far=" The 9.8 GB you have are kept.", get="15.3 GB", time="an hour and a half", first="2 minutes", drive="C", free="214 GB", n="18.8 GB", files="63,200", count="38,400", done="9.8 GB",
    left="about 20 minutes left", left_for_all="about 20 minutes left for all of it", people=w.FOR_PEOPLE, soon="about 20 minutes", percent="64%", version="0.24.6", host="release-assets.githubusercontent.com", have="566.14",
    need="580.88", size="6.5 GB", old="0.51.3", new="0.53.0", name=w.ABILITY["people"], reason=w.REASON["memory"], others=w.OTHERS, keep=w.KEEP["laptop"],
    path="D:\\AI\\ComfyUI_windows_portable", card="GeForce RTX 4060 Laptop", folder="C:\\Roodini\\ComfyUI", seconds="40", letter="ł", at="14:05",
    device="your GeForce RTX 4060", memory="8.0 GB", names="removing people and large things, selecting things and changes to your photos",
    file="big-lama.pt", brand="AMD", can=max(w.KIND.values(), key=len), pc=w.WITH_PC, amber=w.LINE["driver"], no=w.PLACE_NO["letters"], tool="Generate",
    does=w.TOOLS[1][1], works=w.WORKS["some"], click=w.CLICK_A_LINE, says=w.THEIRS["good"], step=w.STEP["photocraft"], title=w.S["file_held"].title, code="1603",
    way=w.WAY["computer"][0], kept=w.KEPT_HERE, full="C", unread=w.DRIVER_UNREAD, gimp=w.GIMP_TOO,
    load="13.7 GB", besides=w.BESIDES, all=w.REMOVE_SHORT, settings="AppData\\Roaming\\Roodini for PhotoCraft", program="AppData\\Local\\Roodini for PhotoCraft")
TABLES = {name: getattr(w, name) for name in ("KIND", "LINE", "PLACE_NO", "THEIRS", "WAY_THEN", "ONCE", "REASON", "KEEP", "FOOT", "WORKS", "HINT", "NOTE", "STATE", "STEP")}
TABLES.update(TOOLS=dict(w.TOOLS), CONSOLE=w.CONSOLE_FAILS, WAY={k: t for k, (_name, t) in w.WAY.items()})
SINGLE = {name: getattr(w, name) for name in ("PITCH", "WITH_PC", "NEW_PC", "WITHOUT_AI", "WITHOUT_AI_LARGE", "SHADOW", "KEPT_HERE", "THEIRS_UNFOUND", "HERE_BLOCKED", "CONSOLE", "PAGE_BLOCKED",
                                             "DRIVER_UNREAD", "GIMP_TOO", "THEIRS_TOO_OLD", "FOR_PEOPLE", "OWN_FIRST", "SMALL_FIRST", "BETTER_LATER", "BESIDES", "REMOVE_ALL", "REMOVE_SHORT")}
SINGLE.update(LATER=w.LATER[0], BETTER=w.BETTER[0], BETTER_SOON=w.BETTER_SOON[0], BETTER_SOON_HINT=w.BETTER_SOON[1], READY_NOW=w.READY_NOW[0], READY_NOW_HINT=w.READY_NOW[1])


def buttons(screen):
    return ((screen.main,) if screen.main else ()) + screen.more + screen.links


def texts():
    """(where it stands, the text) of everything longer than a button."""
    yield from ((key, line) for key, x in w.S.items() for line in (*x.lines, *x.below))
    yield from ((f"{name}.{key}", text) for name, table in TABLES.items() for key, text in table.items())
    yield from SINGLE.items()


class Rules(unittest.TestCase):
    def test_no_long_sentence(self):
        long = {f"{key}: {sentence}" for key, text in texts() for sentence in re.split(r"(?<=[.:?])\s", text) if len(sentence.split()) > 24}
        self.assertEqual(long, set())

    def test_sentences_are_short_on_the_whole(self):
        words = [len(s.split()) for _key, text in texts() for s in re.split(r"(?<=[.?])\s", text) if s.strip() and "{" not in s]
        self.assertLess(sum(words) / len(words), 9)

    def test_no_words_of_the_workshop(self):
        for key, x in w.S.items():
            said = " ".join((x.title, *x.lines, *(b[1] for b in buttons(x))))
            with self.subTest(key):
                self.assertEqual(NEVER.findall(said), [])
                if key not in ("ways", "theirs", "what", "comfy_app"):  # its name belongs where one meets it, and nowhere else
                    self.assertNotIn("ComfyUI", said)
        for key, text in texts():
            # Windows' own names for its menus stand in the lines for the black window; "just that" of Select is no filler.
            if not key.startswith(("PAGE_BLOCKED", "CONSOLE", "TOOLS")):
                with self.subTest(key):
                    self.assertEqual(NEVER.findall(text), [])

    def test_no_shouting_and_no_long_dashes(self):
        said = [(key, " ".join((x.title, *(b[1] for b in buttons(x))))) for key, x in w.S.items()] + list(texts())
        self.assertEqual({key for key, text in said if set("!—–;") & set(text)}, set())

    def test_few_things_to_click(self):
        for key, x in w.S.items():
            with self.subTest(key):
                self.assertLessEqual(len(x.more) + len(x.links), 4)
                for _action, words in buttons(x):
                    self.assertLessEqual(len(setup_view.fill(words, FILL)), 28)

    def test_a_hint_belongs_to_a_button(self):
        there = {b[0] for x in w.S.values() for b in buttons(x)} | {action for action, _words in w.ROW.values()}
        self.assertEqual(set(w.HINT) - there, set())

    def test_the_black_window_can_print_it(self):
        for text in (w.CONSOLE, *w.CONSOLE_FAILS.values()):
            self.assertTrue(text.isascii(), text)

    def test_every_blank_is_known(self):
        said = " ".join([*(t for _k, t in texts()), *(x.title for x in w.S.values()), *(b[1] for x in w.S.values() for b in buttons(x)), *w.BAR.values(),
                         *(t for _a, t in w.ROW.values()), *w.DRIVE])
        self.assertEqual(set(re.findall(r"\{(\w+)\}", said)) - set(FILL), set())

    def test_there_is_a_word_for_every_thing_the_rules_can_say(self):
        self.assertEqual(set(w.ABILITY), {"engine", *setup_plan.PARTS})
        self.assertEqual(set(w.TOOL), set(setup_plan.PARTS))
        self.assertEqual(set(w.TOOL), {k for k in w.ONCE if k in setup_plan.PARTS})
        self.assertLessEqual({"card", "memory", "slow", "room", "old", "nocard"}, set(w.STATE))  # Proposal.not_planned
        self.assertLessEqual(set(setup_view.MARK), set(w.STATE))
        self.assertEqual(set(w.WAY), {"here", "theirs", *setup_view.OTHER_WAYS})
        self.assertLessEqual({row[0] for row in w.WHAT_ROWS if row[0] in w.ABILITY}, set(w.ABILITY))

    def test_everything_one_can_press_has_an_owner(self):
        known = {*setup_run.ACTIONS, *setup_run.WINDOW_ACTIONS, *setup_run.LESSON_ACTIONS}
        pressed = {b[0] for x in w.S.values() for b in buttons(x)} | {action for action, _words in w.ROW.values()}
        self.assertEqual(pressed - known, set())


if __name__ == "__main__":
    unittest.main()
