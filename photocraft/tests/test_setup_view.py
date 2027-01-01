# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Which screen is shown and what it says (setup_view.py): whole evenings as fixed answers, and random states that must each have
a sound one. Pure functions, so there is nothing to stand in for."""

import itertools
import os
import random
import re
import sys
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

from roodini_photocraft import setup_view as v  # noqa: E402
from roodini_photocraft import setup_words as w  # noqa: E402
from roodini_photocraft.setup_view import ENGINE, HARD, ORDER, OTHER_WAYS, PAGES, SOFT, Item, Look, Wish  # noqa: E402

from roodini.setup_plan import PARTS  # noqa: E402

RANDOM_STATES = int(os.environ.get("ROODINI_RANDOM_STATES") or 40_000)  # 200,000 before a release
FILES = 63232
SIZE = {"engine": 2_071_479_423, "small": 205_669_692, "people": 6_942_953_771, "select": 4_921_649_608, "change": 2_137_617_261}
BLANKS = {
    "can": w.KIND["all"], "pc": w.WITH_PC, "amber": "", "drive": "C", "free": "214 GB", "time": "50 minutes", "first": "2 minutes", "n": "11 GB",
    "no": "", "says": w.THEIRS["good"], "version": "0.45.0", "card": "GeForce RTX 4060", "path": "D:\\AI", "folder": "AppData\\Local\\Roodini",
    "have": "566.14", "need": "580.88", "at": "14:05", "keep": w.KEEP["laptop"], "memory": "8.0 GB", "names": "removing people and large things", "tool": "Edit",
    "does": dict(w.TOOLS)["Edit"], "works": w.WORKS["some"], "click": w.CLICK_A_LINE, "way": w.WAY["paid"][0], "kept": "",
    "load": "13.7 GB", "besides": w.BESIDES, "all": w.REMOVE_SHORT, "settings": "AppData\\Roaming", "program": "AppData\\Local"}
A = "going"
EVERYTHING = dict.fromkeys(ORDER, "done")
RATE = 5.6e6


def items(**state):
    """engine="done", small="running:0.4", people="waiting:disk@0.4", engine="running:unpacking@0.6"; the rest is queued."""
    out = []
    for p in ORDER:
        kind, _, more = state.get(p, "queued").partition(":")
        step, _, part = more.partition("@") if "@" in more else ("loading", "", more)
        size, share = SIZE[p], float(part or 0)
        if kind == "none":
            continue
        counted = step == "unpacking"
        out.append(Item(p, kind, here=int(size * share) if step == "loading" else 0, done=int((FILES if counted else size) * share),
                        total=FILES if counted else size, step=step if kind == "running" else "", why=step if kind in ("waiting", "failed") else "",
                        detail="torch_python.dll" if kind == "failed" else ""))
    return out


def ok(*parts):
    return {p: {"ok": True, "seconds": 3} for p in parts}


def cpu(why):
    return {"cpu": True, "why": why}


def look(**k):
    k.setdefault("sizes", SIZE)
    return Look(**{**k, "blanks": {**BLANKS, **k.get("blanks", {})}})


def said(view):
    """Every word on the screen."""
    more = [r[2] for r in view.rows] + ([view.foot[0]] if view.foot else []) + [x for c in view.choices for x in c[1:3]]
    return " ".join([view.title, *view.lines, *(b[1] for b in ((view.main,) if view.main else ()) + view.more + view.links), *more])


class Stories(unittest.TestCase):
    """(what happens, the wish, the look, the screen, the Computer bar's second line)"""

    SKY, BOTH, ALL = {"sky": "done"}, {"sky": "done", "person": "done"}, {"sky": "done", "person": "done", "own": "done"}

    def play(self, story):
        for label, wish, seen, key, line in story:
            with self.subTest(label):
                got = v.view(wish, seen)
                self.assertEqual((got.key if got else "", v.bar_line(wish, seen)), (key, line))
                if got:
                    self.assertIsNone(re.search(r"\{\w+\}", said(got)))

    def test_never_100_percent_while_something_is_still_to_come(self):
        """The last part is being checked, or the engine is only tested once more: every byte is here."""
        every = dict.fromkeys(ORDER, "done")
        checked = [replace(i, state="running", step="checking", here=SIZE["change"]) if i.part == "change" else i for i in items(**every)]
        for now in (items(**{**every, "change": "running:0.999"}), checked, items(**{**every, "engine": "running:trying@1.0"})):
            seen = look(items=now, rate=RATE, opened=True)
            self.assertRegex(v.bar_line(Wish(lesson=self.ALL), seen), "^(setting up|testing) · 99%$")
            self.assertNotIn("100%", said(v.view(Wish(lesson=self.ALL), seen)))

    def test_an_evening_with_an_8_gb_card(self):
        first = dict(engine="done", small="done")
        self.play((
            ("PhotoCraft opens with the sample", Wish(), look(items=items(engine="running:0.07"), rate=RATE), "sky.paint", "setting up · 1%"),
            ("she paints", Wish(lesson={"sky": A}), look(items=items(engine="running:0.2"), rate=RATE, step="sky.press"), "sky.press", "setting up · 2%"),
            ("the line drops meanwhile", Wish(lesson={"sky": A}), look(items=items(engine="waiting:network@0.2"), step="sky.press"), "sky.press", "waiting · 2%"),
            ("the driver turns out too old meanwhile", Wish(lesson={"sky": A}), look(items=items(engine="failed:driver@0.2"), step="sky.keep", busy=True),
             "sky.keep", "needs you"),
            ("the balloon is gone", Wish(lesson=self.SKY), look(items=items(engine="running:0.4"), rate=RATE), "waiting", "setting up · 5%"),
            ("the engine is put in place", Wish(lesson=self.SKY), look(items=items(engine="running:unpacking@0"), rate=RATE), "waiting", "setting up · 12%"),
            ("  its files are counted", Wish(lesson=self.SKY), look(items=items(engine="running:unpacking@0.6"), rate=RATE), "waiting", "setting up · 15%"),
            ("  and it is tried out", Wish(lesson=self.SKY), look(items=items(engine="running:trying@1.0"), rate=RATE), "waiting", "testing · 17%"),
            ("she opens the card", Wish(lesson=self.SKY), look(items=items(engine="running:unpacking@0.6"), rate=RATE, opened=True), "run", "setting up · 15%"),
            ("the first part is being tried", Wish(lesson=self.SKY), look(items=items(**first, people="running:0.01"), rate=RATE), "waiting", "setting up · 20%"),
            ("it works", Wish(lesson=self.SKY, proven=ok("small")), look(items=items(**first, people="running:0.02"), rate=RATE), "person.paint", "setting up · 20%"),
            ("she is in a photo of her own by then", Wish(lesson=self.SKY, proven=ok("small")), look(items=items(**first, people="running:0.02"), own_photo=True),
             "", "setting up · 20%"),
            ("  and has kept a result in it: the lesson with the person does not wait for the next evening",
             Wish(lesson={**self.SKY, "own": "done"}, proven=ok("small")), look(items=items(**first, people="running:0.02"), rate=RATE), "", "setting up · 20%"),
            ("  or she had skipped the balloon in a version that left out one task alone",
             Wish(lesson={"sky": "skipped"}, proven=ok("small")), look(items=items(**first, people="running:0.02"), rate=RATE), "own", "setting up · 20%"),
            ("the person is gone too", Wish(lesson=self.BOTH, proven=ok("small")), look(items=items(**first, people="running:0.1")), "own", "setting up · 23%"),
            ("she kept a result in her own photo", Wish(lesson={**self.BOTH, "own": "kept"}, proven=ok("small")),
             look(items=items(**first, people="running:0.2"), own_photo=True), "", "setting up · 27%"),
            ("then the card is gone", Wish(lesson=self.ALL, proven=ok("small")), look(items=items(**first, people="running:0.4"), own_photo=True), "", "setting up · 35%"),
            ("the drive is full", Wish(lesson=self.ALL, proven=ok("small")), look(items=items(**first, people="waiting:disk@0.4"), own_photo=True), "room", "needs you"),
            ("the line is gone for two minutes", Wish(lesson=self.ALL), look(items=items(**first, people="waiting:network@0.4"), quiet=120), "", "waiting · 35%"),
            ("  and she opens the card", Wish(lesson=self.ALL), look(items=items(**first, people="waiting:network@0.4"), quiet=120, opened=True), "offline", "waiting · 35%"),
            ("  for a quarter of an hour", Wish(lesson=self.SKY), look(items=items(**first, people="waiting:network@0.4"), quiet=900, opened=True), "blocked", "waiting · 35%"),
            ("paused, and she opens the card", Wish(paused=True, proven=ok("small"), lesson=self.ALL), look(items=items(**first, people="queued:0.4"), opened=True),
             "paused", "paused · 35%"),
            ("everything is there, the tools are tried", Wish(proven=ok("small", "people"), lesson=self.ALL), look(items=items(**EVERYTHING), opened=True), "testing", ""),
            ("one of them failed", Wish(proven={**ok("small", "people", "select"), "change": {"ok": False, "why": "memory"}}, lesson=self.ALL),
             look(items=items(**EVERYTHING), opened=True), "part", ""),
            ("ready", Wish(proven=ok(*PARTS), lesson=self.ALL), look(items=items(**EVERYTHING), opened=True), "ready", ""),
            ("  and nothing comes by itself any more", Wish(proven=ok(*PARTS), lesson=self.ALL), look(items=items(**EVERYTHING)), "", ""),
        ))

    def test_a_laptop_without_a_card(self):
        none = dict(people="none", select="none", change="none")
        left = dict.fromkeys(("people", "select", "change"), "card")
        self.play((
            ("the question", None, look(blanks={"can": w.KIND["small"], "get": "2.3 GB", "time": "10 minutes"}), "plan", ""),
            ("ready", Wish(proven={"small": {"ok": True, "seconds": 38}}, lesson=self.ALL),
             look(items=items(engine="done", small="done", **none), not_planned=left, engine=cpu(""), opened=True, sizes={p: SIZE[p] for p in ("engine", "small")}),
             "ready_slow", ""),
        ))

    def test_the_card_is_the_trouble(self):
        first = items(engine="done", small="done", people="running:0.1")
        self.play((
            ("an old driver, after the balloon", Wish(lesson=self.SKY, proven=ok("small")), look(items=first, engine=cpu("driver")), "driver", "needs you"),
            ("  Later: the lesson goes on, the bar says it", Wish(lesson=self.SKY, proven=ok("small")), look(items=first, engine=cpu("driver"), told=("driver",)),
             "person.paint", "needs you"),
            ("  all files are there, the driver is still old", Wish(lesson=self.SKY, proven=ok("small")),
             look(items=items(**EVERYTHING), engine=cpu("driver"), opened=True), "driver", "needs you"),
            ("the card is not seen", Wish(lesson=self.SKY, proven=ok("small")), look(items=items(engine="done", small="done"), engine=cpu("nocard")), "nocard", "needs you"),
            ("a reason of a later version", Wish(lesson=self.SKY), look(items=first, engine=cpu("heat")), "nocard", "needs you"),
            ("  Try again: it is being tested, so nothing is wrong right now", Wish(lesson=self.ALL, proven=ok("small")),
             look(items=items(engine="running:trying@1.0", small="done"), engine=cpu("driver"), opened=True), "run", "testing · 18%"),
            ("  it stays as it was", Wish(lesson=self.ALL, proven=ok("small")),
             look(items=items(engine="done", small="done"), engine=cpu("driver"), opened=True), "driver", "needs you"),
        ))

    def test_other_beginnings(self):
        some = items(engine="done", small="done", people="missing", select="done", change="done")
        self.play((
            ("Smart App Control", None, look(stop="sac"), "sac_first", ""),
            ("no room on any drive", None, look(stop="room"), "no_room", ""),
            ("a Mac without ComfyUI", None, look(system="comfy"), "comfy_app", ""),
            ("an old Mac", None, look(system="intel_mac"), "intel_mac", ""),
            ("the first window looks at the computer", None, look(window=True, looking=True), "look", ""),
            ("nothing opens inside PhotoCraft only to say so", None, look(looking=True), "", ""),
            ("  unless she asked", None, look(looking=True, opened=True), "look", ""),
            ("an artist who has everything", None, look(due=False), "", ""),
            ("  and opens Set up Roodini", None, look(due=False, opened=True, items=some), "adopt", ""),
            ("somebody who closed the question", None, look(hidden=True), "", ""),
            ("  and comes back to it", None, look(hidden=True, opened=True), "plan", ""),
            ("another computer, chosen in the first window", None, look(window=True, way="computer"), "plan_way", ""),
            ("  and opened from Settings later", Wish(way="computer", lesson=self.ALL), look(opened=True), "ways", ""),
            ("  and nothing comes by itself", Wish(way="computer", lesson=self.ALL), look(), "", ""),
            ("another window shows it", Wish(lesson=self.SKY), look(elsewhere=True, items=items()), "", "setting up · 0%"),
            ("  and she opens the card here", Wish(lesson=self.SKY), look(elsewhere=True, opened=True, items=items()), "elsewhere", "setting up · 0%"),
            ("PhotoCraft asks something", Wish(), look(items=items(), dialog=True), "", "setting up · 0%"),
            ("the small window after PhotoCraft closed", Wish(lesson=self.SKY), look(window=True, items=items(engine="done", small="done", people="running:0.5"), rate=RATE),
             "still", "setting up · 39%"),
            ("  with everything there", Wish(lesson=self.SKY), look(window=True, items=items(**EVERYTHING)), "here", ""),
            ("  and nothing to load at all", Wish(way="none"), look(window=True), "here", ""),
        ))

    def test_a_part_that_cannot_be_loaded(self):
        """Its reasons are its own: "The AI engine did not start" is said about the engine only."""
        first = dict(engine="done", small="done")
        wish = Wish(lesson=self.ALL, proven=ok("small"))
        for code, key in (("notfound", "moved"), ("hash", "changed"), ("exists", "exists"), ("sac", "sac"), ("auth", "part"), ("virus", "part"), ("unknown", "part"), ("", "part")):
            with self.subTest(code):
                got = v.view(wish, look(items=items(**first, people=f"failed:{code}@0")))
                self.assertEqual((got.key, got.part), (key, "people"))
        self.assertEqual(got.title, "“Remove people and large things” does not work here")
        self.assertEqual(got.lines, [w.REASON["load"]])
        self.assertEqual(v.view(wish, look(items=items(engine="failed:new@0"))).key, "unknown")


    def test_the_first_part_does_not_work(self):
        """She waits for it. The card must not say for ever that it is here in a minute."""
        bad, there = {"small": {"ok": False, "why": "wrong"}}, items(engine="done", small="done", people="running:0.1")
        self.play((
            ("it comes by itself, once", Wish(lesson=self.SKY, proven=bad), look(items=there), "part", "setting up · 23%"),
            ("  then a photo of her own", Wish(lesson=self.SKY, proven=bad), look(items=there, told=("part",)), "own", "setting up · 23%"),
            ("never into the balloon", Wish(lesson={"sky": A}, proven=bad), look(items=there, step="sky.paint"), "sky.paint", "setting up · 23%"),
            ("it was taken off", Wish(lesson=self.SKY), look(items=items(engine="done", small="removed")), "own", "setting up · 18%"),
        ))
        got = v.view(Wish(lesson=self.SKY, proven=bad), look(items=there))
        self.assertEqual((got.part, got.lines[0]), ("small", "The test picture did not come out right. "[:-1]))

    def test_the_card_goes_before_a_tool(self):
        """An engine without its card has no item. What a press on its screen is about must still be the engine."""
        wish = Wish(lesson=self.ALL, proven={"small": {"ok": False, "why": "wrong"}})
        got = v.view(wish, look(items=items(engine="done", small="done"), engine=cpu("nocard")))
        self.assertEqual((got.key, got.part), ("nocard", ENGINE))


class WholeScreens(unittest.TestCase):
    """A few screens word for word, with their rows, their bar and what is lit."""

    maxDiff = None

    def screen(self, wish, seen):
        got = v.view(wish, seen)
        return [got.title, *(f"{r[1]}: {r[2]}" + (f" > {r[3][1]}" if r[3] else "") for r in got.rows), *got.lines,
                " | ".join(([f"[{got.main[1]}]"] if got.main else []) + [b[1] for b in got.more + got.links])]

    def test_the_question(self):
        seen = look(blanks={"get": "15.3 GB", "amber": w.LINE["plug"] + "\n" + w.LINE["costs"]})
        self.assertEqual(self.screen(None, seen), [
            "Set up Roodini", w.PITCH, "This computer can do all of it.",
            "15.3 GB to download, about 50 minutes on a normal home line. You can try your first removal after 2 minutes.",
            "PhotoCraft, the free photo editor Roodini works in, comes along.", "Please plug the computer in.",
            "This connection may cost money for every gigabyte.", "It goes on drive C, which has 214 GB free.",
            "[Set it up] | Change the place | Other ways | What gets installed"])
        self.assertEqual(v.view(None, seen).tones, ("", "strong", "", "", "amber", "amber", ""))

    def test_a_line_without_its_facts_is_left_out(self):
        got = v.view(None, look(blanks={"drive": None, "get": None, "pc": ""}))
        self.assertEqual(got.lines, [w.PITCH, "This computer can do all of it."])

    def test_how_far_it_is(self):
        wish = Wish(lesson={"sky": "done"})
        seen = look(items=items(engine="running:unpacking@0.6"), rate=RATE, opened=True)
        self.assertEqual(self.screen(wish, seen), [
            "Set up Roodini", "The AI engine: 37,939 of 63,232 files", "Remove small things: next, 196 MB > Get it first",
            "Remove people and large things: later, 6.5 GB > Get it first", "Select with a click or a word: later, 4.6 GB > Get it first",
            "Change things, make new pictures: later, 2.0 GB > Get it first", "1.9 GB of 15.2 GB, about 45 minutes left for all of it.",
            "Pause | Show me a removal | What gets installed | Other ways"])
        got = v.view(wish, seen)
        self.assertEqual(got.marks, ("now", "", "", "", ""))
        self.assertAlmostEqual(got.fraction, 0.148, delta=0.001)

    def test_it_moves_on_while_no_byte_comes(self):
        """The engine is put in place for two minutes. Somebody looked at the same 17% all the time and asked whether it was stuck."""
        steps = ("0.9", "1.0", "unpacking@0", "unpacking@0.25", "unpacking@0.5", "unpacking@0.75", "unpacking@1.0", "trying@1.0")
        shares = [v.done_share(look(items=items(engine=f"running:{s}"), rate=RATE)) for s in steps]
        shares.append(v.done_share(look(items=items(engine="done"), rate=RATE)))
        self.assertEqual(shares, sorted(shares))
        self.assertTrue(all(b - a > 0.01 for a, b in itertools.pairwise(shares[2:7])), shares)

    def test_when_people_can_be_removed_well(self):
        """The card promised three minutes, and the list then said six: the first part is not the one for people."""
        wish = Wish(lesson={"sky": "done"})
        for parts, last in ((dict(engine="running:0.4"), "The part for people comes in about 30 minutes."), (dict(engine="running:0.4", people="none"), None)):
            got = v.view(wish, look(items=items(**parts), rate=RATE))
            self.assertEqual((got.key, got.lines[1:]), ("waiting", [last] if last else []))

    def test_a_repair_keeps_the_parts(self):
        """While the new engine is put in place they lie beside it. The card said that all of them would be loaded again."""
        parts = items(engine="running:unpacking@0.5")
        for item in parts[1:]:
            item.state, item.step = "held", v.ASIDE
        seen = look(items=parts, rate=RATE, opened=True)
        got = v.view(Wish(proven=ok(*(i.part for i in parts[1:]))), seen)
        self.assertEqual((got.key, got.marks), ("run", ("now", "done", "done", "done", "done")))
        self.assertEqual([r[2:4] for r in got.rows[1:]], [(w.STATE["here"], None)] * 4)
        self.assertEqual(*v.done_bytes(seen), "nothing is loaded for them")
        self.assertLess(v.done_share(seen), 1.0, "but it is not over yet")
        self.assertLessEqual(v.until("", seen), v.IN_PLACE)

    def test_nothing_that_is_kept_before_the_first_byte(self):
        wish = Wish(lesson={"sky": "done"})
        for share, kept in (("0.4", " The 790 MB you have are kept."), ("0", "")):
            got = v.view(wish, look(items=items(engine=f"waiting:network@{share}"), opened=True))
            self.assertEqual((got.title, got.lines[0]), ("No internet right now", "Roodini tries again by itself and goes on where it stopped." + kept))

    def test_the_waiting_card_and_its_foot(self):
        got = v.view(Wish(lesson={"sky": "done"}), look(items=items(engine="running:0.4"), rate=RATE))
        self.assertEqual(got.lines, ["The sky was easy. For people and busy places Roodini uses AI. Its first part will be here in about 7 minutes.",
                                     "The part for people comes in about 30 minutes."])
        self.assertEqual((got.foot[0], got.foot[2]), ("The AI: first part in about 7 minutes", False))
        got = v.view(Wish(lesson={"sky": A}), look(items=items(engine="waiting:network@0.2"), step="sky.paint"))
        self.assertEqual((got.foot[0], got.foot[2]), ("Waiting: no internet right now", True))

    def test_ready_and_what_worked(self):
        got = self.screen(Wish(proven=ok(*PARTS)), look(items=items(**EVERYTHING), opened=True, engine={"device_words": "your GeForce RTX 4060"}))
        self.assertEqual(got[1:3], ["The AI engine: ready", "Remove small things: ready > Take it off, 196 MB"])
        self.assertEqual(got[6], "Roodini tried it: the AI runs on your GeForce RTX 4060, and every part worked on a small test picture.")

    def test_what_took_no_time_took_two_seconds(self):
        got = v.view(Wish(proven={"small": {"ok": True, "seconds": 0.3}}), look(items=items(engine="done", small="done", people="none", select="none", change="none"), opened=True,
                                                                               engine={"cpu": True, "why": ""}))
        self.assertEqual((got.key, " 2 seconds" in got.lines[0]), ("ready_slow", True))

    def test_everything_else_works_only_when_it_was_tried(self):
        bad = {"people": {"ok": False, "why": "memory"}}
        for good, said_so in (((), False), (("small",), False), (("small", "select", "change"), True)):
            got = v.view(Wish(lesson={"sky": "done"}, proven={**ok(*good), **bad}), look(items=items(**EVERYTHING), opened=True))
            self.assertEqual(w.OTHERS in " ".join(got.lines), said_so, good)

    def test_the_lines_that_only_some_computers_get(self):
        """A card that does not tell its driver, and GIMP's Roodini on the same engine."""
        broken = look(items=items(engine="done", small="done"), engine=cpu("driver"), blanks={"have": None, "unread": w.DRIVER_UNREAD})
        self.assertEqual(v.view(Wish(lesson={"sky": "done"}), broken).lines[0], "The driver is the program that runs the card. The AI needs 580.88 or newer.")
        off = Wish(lesson={"sky": "done"}), dict(items=items(**EVERYTHING), page="off")
        self.assertEqual([w.GIMP_TOO in v.view(off[0], look(**off[1], blanks=b)).lines for b in ({}, {"gimp": w.GIMP_TOO})], [False, True])

    def test_an_artist_who_came_before_can_take_a_part_off_too(self):
        got = v.view(None, look(due=False, opened=True, not_planned={"people": "card"}, items=items(engine="done", small="done", people="none", select="missing", change="done")))
        self.assertEqual([(r[0], r[2], r[3]) for r in got.rows], [
            ("engine", "ready", None), ("small", "here", ("remove", "Take it off, 196 MB")), ("people", "needs a stronger graphics card", None),
            ("select", "not installed", ("get", "Get it, 4.6 GB")), ("change", "here", ("remove", "Take it off, 2.0 GB"))])

    def test_a_bar_of_its_own_only_where_something_takes_a_while(self):
        wish, seen = Wish(lesson={"sky": "done"}), dict(items=items(engine="done", small="done", people="running:0.5"), opened=True, progress=0.25)
        self.assertEqual([v.view(wish, look(**seen, page=page)).fraction for page in ("check", "taking", "ways")], [0.25, 0.25, None])
        self.assertAlmostEqual(v.view(wish, look(**seen)).fraction, 0.39, delta=0.01)

    def test_the_small_window_takes_nothing_off(self):
        got = v.view(Wish(), look(window=True, items=items(engine="done", small="done", people="running:0.5")))
        self.assertEqual([r[3] for r in got.rows if r[2] == "here"], [None])

    def test_it_is_not_ready_while_the_engine_is_off(self):
        """"Roodini is ready", "The AI engine: ready", and beside it in the Computer bar "AI is off"."""
        wish, seen = Wish(proven=ok(*PARTS)), dict(items=items(**EVERYTHING), opened=True)
        got = {power: v.view(wish, look(**seen, power=power)) for power in ("", "off", "starting")}
        self.assertEqual([(g.key, g.title, g.rows[0][2], g.marks[0]) for g in got.values()],
                         [("ready", "Roodini is ready", "ready", "done"), ("ready_off", "Roodini is set up", "off", "amber"), ("ready_soon", "Roodini is set up", "starting", "now")])
        self.assertEqual([g.main for g in got.values()], [("close", "Close"), ("start_engine", "Start it"), ("close", "Close")])
        self.assertEqual([{r[2] for r in g.rows[1:]} for g in got.values()], [{"ready"}, {"here"}, {"here"}], "no tool is ready without the engine")
        self.assertEqual([r[3][0] for r in got["off"].rows[1:]], ["remove"] * len(PARTS), "and each can be taken off as before")
        before = dict(due=False, opened=True, items=seen["items"])  # an artist who came before the setup, with parts of hers
        for power, main, said in (("", None, False), ("off", w.START_IT, True), ("starting", None, False)):
            made = v.view(None, look(**before, power=power))
            self.assertEqual((made.key, made.main, w.NOTE["idle"] in made.lines), ("adopt", main, said), power)

    def test_a_button_without_use_is_not_offered(self):
        wish, seen = Wish(proven=ok(*PARTS)), dict(items=items(**EVERYTHING), opened=True)
        self.assertEqual([b[0] for b in v.view(wish, look(**seen, sample=False, drop=("service",))).more + v.view(wish, look(**seen, drop=("service",))).links],
                         ["check", "what"])

    def test_the_time_until_a_part_is_here(self):
        seen = look(items=items(engine="running:0.5"), rate=1e6)
        half = SIZE["engine"] / 2e6
        self.assertAlmostEqual(v.until(ENGINE, seen), half + 180, delta=1)
        self.assertAlmostEqual(v.until("small", seen), half + 180 + SIZE["small"] / 1e6, delta=1)
        self.assertGreater(v.until("", seen), v.until("select", seen))
        self.assertIsNone(v.until("small", look(items=items(), rate=0)))
        self.assertIsNone(v.until("small", look(items=items(engine="done", small="running:0.4"), rate=0)))
        self.assertLess(v.until("", look(items=items(**{**EVERYTHING, "engine": "running:trying@1.0"}), rate=0)), 60, "nothing is to come but its test")
        # Once its last byte is there only the minutes for putting it in place count, and they get fewer.
        steps = [round(v.until(ENGINE, look(items=items(engine=f"running:{s}"), rate=1e6))) for s in ("unpacking@0", "unpacking@0.5", "unpacking@1", "parts@0", "trying@0")]
        self.assertEqual(steps, sorted(steps, reverse=True))
        self.assertLessEqual(steps[0], 180)


class RandomStates(unittest.TestCase):
    """Whatever comes together: a sound screen or none, and never one where it must not be."""

    STEPS = tuple(k for k in w.S if k.startswith(("sky.", "person.")))
    OVER = ("done", "done", "done", "removed")
    WORK = ("done", "done", "queued", "held", "missing", "removed", "running:0.3", "running:checking@0.9", "running:unpacking@0.5", "running:trying@0")
    STOP = (*(f"waiting:{c}@0.2" for c in SOFT), *(f"failed:{c}@0" for c in (*HARD, "new")))
    ONLY_BEFORE = {"getting", "close_pc", "update", "updated", "sac_self", "copy", *(k for k in w.S if k.startswith("pc_"))}  # first_window draws them itself

    def state(self, rnd):
        kind = rnd.random()  # everything is over, all goes well, one thing stops it, or anything
        how = {p: rnd.choice(self.OVER if kind < .2 else self.WORK if kind < .85 else self.WORK + self.STOP) for p in ORDER}
        if .4 < kind < .85:
            how[rnd.choice(ORDER)] = rnd.choice(self.STOP)
        it = items(**how)
        wish = rnd.choice([None, Wish(
            asked=rnd.random() < .97, way=rnd.choice(["here", "here", "here", "theirs", *OTHER_WAYS]), paused=rnd.random() < .15,
            lesson={k: rnd.choice(["", A, "done", "skipped", *(["kept"] if k == "own" else [])]) for k in ("sky", "person", "own")},
            proven={p: {"ok": rnd.random() < .8, "why": rnd.choice(list(w.REASON)), "seconds": 9} for p in PARTS if rnd.random() < .9})])
        task = next((k for k in ("sky", "person") if wish and wish.lesson.get(k) == A), "")
        return wish, look(
            window=rnd.random() < .1, items=it, engine=rnd.choice([{}, {}, cpu("driver"), cpu("nocard"), cpu("oldcard"), cpu("")]), rate=rnd.choice([0, 3e6]),
            quiet=rnd.choice([0, 900]), connected=rnd.random() > .03, dialog=rnd.random() < .05, busy=rnd.random() < .2,
            step=rnd.choice([s for s in self.STEPS if s.startswith(task)]) if task else "", own_photo=rnd.random() < .3, sample=rnd.random() < .8,
            page=rnd.choice(PAGES) if rnd.random() < .3 else "", opened=rnd.random() < .5, hidden=rnd.random() < .3, told=tuple(rnd.sample(sorted(HARD.values()), rnd.randint(0, 3))),
            due=rnd.random() < .7, stop=rnd.choice(["", "", "sac", "room"]), system=rnd.choice(["win32", "win32", "comfy", "intel_mac"]),
            elsewhere=rnd.random() < .03, looking=rnd.random() < .1, way=rnd.choice(["here", "here", "theirs", *OTHER_WAYS]),
            not_planned=dict(rnd.sample([("people", "card"), ("select", "memory"), ("change", "room")], rnd.randint(0, 2))),
            power=rnd.choice(["", "", "off", "starting"]), note=rnd.choice(["", "", w.NOTE["restart"]]), drop=rnd.choice([(), ("service", "demo")]))

    def test_each_has_a_sound_answer(self):
        rnd, seen, wrong = random.Random(3), set(), set()
        for _ in range(RANDOM_STATES):
            wish, at = self.state(rnd)
            got = v.view(wish, at)
            v.bar_line(wish, at)
            key = got.key if got else ""
            seen.add(key)
            if got:
                if re.search(r"\{\w+\}", said(got)):
                    wrong.add(("a blank is left", key))
                if at.dialog:
                    wrong.add(("over PhotoCraft's question", key))
                if len(got.tones) != len(got.lines) or len(got.marks) != len(got.rows):
                    wrong.add(("a line or a row without its colour", key))
                if at.power and not at.window and key in ("ready", "ready_slow"):
                    wrong.add(("ready, with an engine that is off", key))
                if (got.main or ("",))[0] == "start_engine" and at.power != "off":
                    wrong.add(("Start, where nothing is to be started", key))
                if at.busy and not key.startswith(("sky.", "person.", "elsewhere")):
                    wrong.add(("over a run or results", key))
                if key in ("driver", "nocard", "oldcard") and wish.way != "here" and not any(i.state == "failed" for i in at.items):
                    wrong.add(("about a card nobody uses", key))
            lesson = wish and wish.asked and wish.lesson["sky"] == A and at.connected and not (at.dialog or at.elsewhere or at.window)
            if lesson and not key.startswith("sky.") and key not in PAGES:
                wrong.add(("the first lesson was interrupted", key))
        self.assertEqual(wrong, set())
        self.assertEqual(set(w.S) - seen, self.ONLY_BEFORE, "a screen nothing leads to")


if __name__ == "__main__":
    unittest.main()
