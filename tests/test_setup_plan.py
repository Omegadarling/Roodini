# SPDX-License-Identifier: Apache-2.0
"""What the setup proposes (roodini.setup_plan), as fixed answers on the shipped catalog and the shipped engine list."""

import random
import sys
import unittest
from dataclasses import replace
from pathlib import Path, PureWindowsPath
from unittest.mock import patch

from roodini import catalog, comfy_setup, setup_plan
from roodini.setup_plan import (
    GB,
    KEEP_LEAST,
    PART_OF,
    PARTS,
    PHOTOCRAFT_ROOM,
    THEIRS,
    Drive,
    Facts,
    after_test,
    card_name,
    decide,
    place_problem,
    room,
    same_archive,
    say,
    seconds,
    tested,
    times,
)

MANIFEST = comfy_setup.load_manifest()
ENTRIES = catalog.load_merged(base=Path("does/not/exist"))
HOME = r"C:\Users\Rosa\AppData\Local\Roodini\ComfyUI"
LETTERS = r"C:\Users\Zoë\AppData\Local\Roodini\ComfyUI"
SMALL, PEOPLE, SELECT, SELECT_SMALL, CHANGE = (
    "lama-big", "rorem-sdxl", "wevisone-vl-2b-bf16", "wevisone-vl-2b-int8", "dreamshaper-8-inpainting")
ALL, MOST = (SMALL, PEOPLE, SELECT, CHANGE), (SMALL, SELECT_SMALL, CHANGE)


class OnWindows(PureWindowsPath):
    """The folders in here are Windows'. Elsewhere Python takes "C:\\..." for a name in the folder it was started in."""

    def absolute(self):
        return self


_paths = patch.object(setup_plan, "Path", Path if sys.platform == "win32" else OnWindows)


def setUpModule():
    _paths.start()


def tearDownModule():
    _paths.stop()


def c(gb):
    return Drive("C:\\", int(gb * GB), True)


def d(gb, **more):
    return Drive("D:\\", int(gb * GB), **more)


BASE = Facts(ram=16.0, home=HOME, drives=(c(200),), photocraft=False)
NVIDIA = replace(BASE, vendor="nvidia", capability=8.9, driver=(591, 44))
RTX_4060 = replace(NVIDIA, card="NVIDIA GeForce RTX 4060 Laptop GPU", vram=8188 / 1024)


def plan(facts):
    return decide(facts, MANIFEST, ENTRIES)


def gb(n):
    return round(n / GB, 1)


class Computers(unittest.TestCase):
    TABLE = (  # what it is, its facts, build, sentence, GB to load, models, amber lines
        ("no graphics card", BASE, "cpu", "small", 2.3, (SMALL,), ()),
        ("Intel Iris Xe", replace(BASE, vendor="intel", card="Intel(R) Iris(R) Xe Graphics", vram=0.125), "cpu", "small", 2.3, (SMALL,), ()),
        ("Core Ultra, built-in Arc", replace(BASE, vendor="intel", card="Intel(R) Arc(TM) Graphics", vram=0.125), "cpu", "small", 2.3, (SMALL,), ()),
        ("Ryzen laptop", replace(BASE, vendor="amd", card="AMD Radeon(TM) Graphics", vram=0.5), "cpu", "small", 2.3, (SMALL,), ()),
        ("Ryzen AI 9 laptop", replace(BASE, vendor="amd", card="AMD Radeon(TM) 890M Graphics", vram=0.5, ram=31), "amd", "shared", 1.9, (SMALL,), ("new-card",)),
        ("Snapdragon", replace(BASE, vendor="", card="Qualcomm(R) Adreno(TM)"), "cpu", "small", 2.3, (SMALL,), ()),
        ("RX 6700 XT", replace(BASE, vendor="amd", card="AMD Radeon RX 6700 XT", vram=12), "cpu", "small", 2.3, (SMALL,), ()),
        ("GTX 1050, 2 GB", replace(NVIDIA, card="NVIDIA GeForce GTX 1050", vram=2, ram=8, capability=6.1, driver=(560, 94)), "cu126", "small-card", 2.2, (SMALL,), ()),
        ("GTX 1060, 6 GB", replace(NVIDIA, card="NVIDIA GeForce GTX 1060", vram=6, capability=6.1, driver=(560, 94)), "cu126", "most", 6.9, MOST, ()),
        ("GTX 1650, 4 GB", replace(NVIDIA, card="NVIDIA GeForce GTX 1650", vram=4, capability=7.5), "nvidia", "most", 7.0, MOST, ()),
        ("RTX 4050 laptop, 6 GB", replace(NVIDIA, card="NVIDIA GeForce RTX 4050 Laptop GPU", vram=6), "nvidia", "most", 7.0, MOST, ()),
        ("RTX 4060 laptop, 8 GB", RTX_4060, "nvidia", "all", 15.3, ALL, ()),
        ("the same with 8 GB of memory", replace(RTX_4060, ram=7.8), "nvidia", "memory", 7.0, MOST, ()),
        ("the same with an old driver", replace(RTX_4060, driver=(566, 14)), "nvidia", "all", 15.3, ALL, ("driver",)),
        ("NVIDIA, memory not read", replace(BASE, vendor="nvidia", card="NVIDIA GeForce RTX 4060"), "nvidia", "unread", 7.0, MOST, ()),
        ("RX 7800 XT", replace(BASE, vendor="amd", card="AMD Radeon RX 7800 XT", vram=16), "amd", "all", 15.0, ALL, ("new-card",)),
        ("Arc B580", replace(BASE, vendor="intel", card="Intel(R) Arc(TM) B580 Graphics", vram=12), "intel", "all", 14.8, ALL, ("new-card",)),
    )

    def test_each_gets_what_it_can_do(self):
        for name, facts, build, kind, load, models, lines in self.TABLE:
            with self.subTest(name):
                p = plan(facts)
                self.assertEqual((p.build, p.kind, gb(p.load), p.models, p.lines, p.stop), (build, kind, load, models, lines, ""))
                self.assertEqual(p.engine_dir, HOME)
                self.assertEqual({PART_OF[m] for m in p.models} | set(p.not_planned), set(PARTS))

    def test_why_a_part_is_left_out(self):
        self.assertEqual(plan(BASE).not_planned, {"people": "card", "select": "card", "change": "card"})
        self.assertEqual(plan(replace(RTX_4060, vram=6)).not_planned, {"people": "slow"})
        self.assertEqual(plan(replace(RTX_4060, ram=7.8)).not_planned, {"people": "memory"})

    def test_smart_app_control_stops_before_anything_is_loaded(self):
        self.assertEqual([plan(replace(RTX_4060, sac=s)).stop for s in (0, 1, 2, None)], ["", "sac", "", ""])

    def test_what_is_there_already_is_not_loaded_again(self):
        whole = plan(replace(RTX_4060, photocraft=True))
        half = plan(replace(RTX_4060, photocraft=True, here={"engine": 10**9, SMALL: 205_669_692}))
        self.assertEqual(whole.load - half.load, 10**9 + 205_669_692)
        there = plan(replace(RTX_4060, photocraft=True, here={"engine": -1}))
        self.assertEqual(whole.load - there.load, MANIFEST.archive_size)

    def test_a_connection_that_costs_and_no_plug(self):
        self.assertEqual(plan(replace(RTX_4060, metered=True, plugged=False)).lines, ("costs", "plug"))


class Room(unittest.TestCase):
    TABLE = (
        ("C: 29", dict(drives=(c(29),)), HOME, ALL, ()),
        ("C: 27", dict(drives=(c(27),)), HOME, (SMALL, PEOPLE, SELECT), ("room",)),
        ("C: 26", dict(drives=(c(26),)), HOME, (SMALL, PEOPLE, SELECT_SMALL), ("room",)),
        ("C: 23", dict(drives=(c(23),)), HOME, (SMALL, PEOPLE), ("room",)),
        ("C: 18", dict(drives=(c(18),)), HOME, (SMALL, CHANGE), ("room",)),
        ("C: 13", dict(drives=(c(13),)), HOME, (SMALL,), ("room", "tight")),
        ("C: 26, D: 400", dict(drives=(c(26), d(400))), r"D:\Roodini\ComfyUI", ALL, ("moved",)),
        ("C: 26, D: 400 by USB", dict(drives=(c(26), d(400, usable=False))), HOME, (SMALL, PEOPLE, SELECT_SMALL), ("room",)),
        ("C: 10, D: 400", dict(drives=(c(10), d(400))), r"D:\Roodini\ComfyUI", ALL, ("moved",)),
        ("a letter LaMa cannot read", dict(home=LETTERS), r"C:\Roodini\ComfyUI", ALL, ("letters",)),
    )

    def test_where_it_goes_and_what_fits(self):
        for name, facts, where, models, lines in self.TABLE:
            with self.subTest(name):
                p = plan(replace(RTX_4060, **facts))
                self.assertEqual((p.engine_dir, p.models, p.lines, p.stop), (where, models, lines, ""))

    def test_a_full_computer_is_told_how_much_it_needs(self):
        p = plan(replace(RTX_4060, drives=(c(10),)))
        self.assertEqual((p.stop, p.models), ("room", ()))
        self.assertAlmostEqual((p.need + KEEP_LEAST + PHOTOCRAFT_ROOM) / GB, 10.5, delta=0.1)

    def test_folders_the_engine_cannot_live_in(self):
        self.assertEqual([place_problem(p) for p in (HOME, LETTERS, "C:\\" + "x" * 120)], ["", "letters", "long"])


    def test_a_letter_and_a_full_drive_are_one_reason_not_two(self):
        """What goes to another drive because Windows' own is full does not go there for a letter in the user's name."""
        p = plan(replace(RTX_4060, home=LETTERS, drives=(c(10), d(400))))
        self.assertEqual((p.engine_dir, p.lines), (r"D:\Roodini\ComfyUI", ("moved",)))


class ChosenPlace(unittest.TestCase):
    """The folder the person picked is the only one that counts, whatever else would suit better."""

    def at(self, place, **facts):
        return decide(replace(RTX_4060, photocraft=True, **facts), MANIFEST, ENTRIES, place=place)

    def test_it_is_taken_although_another_has_more_room(self):
        p = self.at(r"D:\AI", drives=(c(400), d(18)))
        self.assertEqual((p.engine_dir, p.drive, p.models, p.lines, p.stop), (r"D:\AI", "D", (SMALL, PEOPLE, SELECT), ("room",), ""))

    def test_nothing_is_said_about_the_folder_it_did_not_take(self):
        self.assertEqual(self.at(r"D:\AI", drives=(c(10), d(400)), home=LETTERS).lines, ())

    def test_the_least_there_is_still_goes_onto_a_small_drive(self):
        self.assertEqual(self.at(r"D:\AI", drives=(c(400), d(8.6))).models, (SMALL,))
        self.assertEqual(self.at(r"D:\AI", drives=(c(400), d(5))).stop, "room")

    def test_a_drive_nobody_asked_about_has_no_room(self):
        self.assertEqual((self.at(r"Q:\AI").stop, self.at(r"Q:\AI").drive), ("room", "Q"))

    def test_by_name_where_drives_have_no_letter(self):
        disk = Drive("/", 400 * GB, True, name="Macintosh HD")
        p = decide(replace(BASE, vendor="apple", card="Apple M3", vram=16.8, ram=7.2, drives=(disk,)), MANIFEST, ENTRIES, place="/Users/rosa/ComfyUI", build=THEIRS)
        self.assertEqual(p.drive, "Macintosh HD")


class TheirComfyUI(unittest.TestCase):
    """An engine that is there: only the parts are to load, and Smart App Control has let it run."""

    def with_theirs(self, facts):
        return decide(replace(facts, photocraft=True, here={**facts.here, "engine": -1}), MANIFEST, ENTRIES, place=r"D:\AI\ComfyUI", build=THEIRS)

    def test_only_the_parts_are_loaded(self):
        p = self.with_theirs(replace(RTX_4060, sac=1, drives=(c(200), d(100))))
        self.assertEqual((p.build, p.models, p.stop, gb(p.load), p.engine), (THEIRS, ALL, "", 13.2, False))
        self.assertEqual(times(p)[0], "40 minutes")

    def test_a_part_it_cannot_run_is_left_out(self):
        """An older one has no nodes for Select. That is not the card's fault, so nothing is said about the card."""
        p = decide(replace(RTX_4060, photocraft=True, here={"engine": -1}, drives=(c(200), d(100))), MANIFEST, ENTRIES, place=r"D:\AI\ComfyUI", build=THEIRS, skip=("select",))
        self.assertEqual((p.models, dict(p.not_planned), p.lines, p.kind), ((SMALL, PEOPLE, CHANGE), {"select": "old"}, (), "all"))

    def test_builds_that_come_out_of_the_same_file(self):
        self.assertEqual([same_archive(*pair) for pair in (("cpu", "nvidia"), ("nvidia", "cpu"), ("cu126", "cu126"), ("nvidia", "cu126"), ("cpu", "amd"))],
                         [True, True, True, False, False])

    def test_a_card_our_own_engine_could_not_use_may_well_work_in_theirs(self):
        radeon = replace(BASE, vendor="amd", card="AMD Radeon RX 6700 XT", vram=12, drives=(c(200), d(100)))
        self.assertEqual((plan(radeon).models, self.with_theirs(radeon).models), ((SMALL,), ALL))

    def test_without_a_card(self):
        p = self.with_theirs(replace(BASE, drives=(c(200), d(100))))
        self.assertEqual((p.models, p.kind), ((SMALL,), "small"))

    def test_parts_that_are_there_are_not_loaded_again(self):
        here = {e.id: e.total_size for e in ENTRIES if e.id in ALL}
        self.assertEqual(self.with_theirs(replace(RTX_4060, here=here, drives=(c(200), d(100)))).load, 0)


class AfterTheTest(unittest.TestCase):
    """What the engine says about the card is the truth: fewer parts than planned, or more."""

    def test_the_card_by_its_name(self):
        for device, name in (("cuda:0 NVIDIA GeForce RTX 5090 : cudaMallocAsync", "NVIDIA GeForce RTX 5090"), ("cuda:0 AMD Radeon RX 7800 XT : native", "AMD Radeon RX 7800 XT"),
                             ("xpu:0 Intel(R) Arc(TM) B580 Graphics", "Intel(R) Arc(TM) B580 Graphics"), ("cpu", ""), ("mps", ""), ("", ""),
                             ("NVIDIA GeForce RTX 4060", "NVIDIA GeForce RTX 4060")):
            with self.subTest(device):
                self.assertEqual(card_name(device), name)

    def test_a_card_that_could_not_be_read_can_do_all(self):
        unread = replace(BASE, vendor="nvidia", card="NVIDIA GeForce RTX 4060")
        p = plan(unread)
        f = tested(unread, "cuda:0 NVIDIA GeForce RTX 4060 : cudaMallocAsync", 8188)
        self.assertEqual(after_test(f, p.build, p.models, ENTRIES), ({}, [PEOPLE]))

    def test_one_with_less_memory_than_planned(self):
        f = tested(RTX_4060, "cuda:0 NVIDIA GeForce RTX 4060 : cudaMallocAsync", 4096)
        self.assertEqual(after_test(f, "nvidia", ALL, ENTRIES), ({"people": "slow"}, []))

    def test_a_chip_that_shares_the_computers_memory(self):
        shared = replace(BASE, vendor="amd", card="AMD Radeon(TM) 890M Graphics", vram=0.5, ram=31)
        f = tested(shared, "cuda:0 AMD Radeon(TM) 890M Graphics : native", 18000)
        self.assertEqual(after_test(f, "amd", (SMALL,), ENTRIES), ({}, [PEOPLE, SELECT, CHANGE]))

    def test_nothing_new(self):
        self.assertEqual(after_test(tested(RTX_4060, "", 0), "nvidia", ALL, ENTRIES), ({}, []))


class Times(unittest.TestCase):
    def test_room_as_a_person_says_it(self):
        self.assertEqual([room(int(x * GB)) for x in (0.05, 0.5, 9.9, 9.97, 18.8, 214.3, 999.4, 999.9, 2429)],
                         ["52 MB", "0.5 GB", "9.9 GB", "10 GB", "19 GB", "214 GB", "999 GB", "1.0 TB", "2.4 TB"])
        self.assertEqual([room(int(x * GB), needed=True) for x in (0.51, 9.91, 10.2, 18.8)], ["0.6 GB", "10.0 GB", "11 GB", "19 GB"], "making that much room is enough")

    def test_as_a_person_says_them(self):
        self.assertEqual([say(60 * m) for m in (0.5, 2.4, 9.6, 12.4, 51, 59, 95, 130, 160, 250)],
                         ["a minute", "2 minutes", "10 minutes", "10 minutes", "50 minutes", "an hour", "an hour and a half",
                          "2 hours", "2 and a half hours", "4 hours"])

    def test_all_of_it_and_the_first_removal(self):
        self.assertEqual([times(plan(RTX_4060), m) for m in (10, 25, 50, 100)],
                         [("4 hours", "4 minutes"), ("an hour and a half", "3 minutes"), ("50 minutes", "2 minutes"),
                          ("25 minutes", "2 minutes")])
        self.assertAlmostEqual(seconds(45_000_000, 10), 40, delta=0.1)


class RandomComputers(unittest.TestCase):
    def test_every_one_gets_a_sound_answer(self):
        rnd, order = random.Random(7), list(PARTS)
        cards = ["AMD Radeon RX 7600", "AMD Radeon(TM) Graphics", "Intel(R) Arc(TM) A770 Graphics", "NVIDIA GeForce RTX 3060", ""]
        for _ in range(3000):
            f = Facts(
                rnd.choice(["nvidia", "amd", "intel", "none", ""]), rnd.choice(cards),
                rnd.choice([None, 0.1, 0.5, 2, 3.7, 4, 6, 7.9, 8, 12, 24]), rnd.choice([None, 4, 8, 16, 64]),
                rnd.choice([None, 3.5, 5.2, 6.1, 7.5, 8.9, 12.0]), rnd.choice([None, (400, 1), (566, 14), (591, 44)]),
                rnd.choice([None, 0, 1, 2]), rnd.choice([LETTERS, HOME, "", "C:\\" + "x" * 120]),
                (c(rnd.uniform(0, 60)), *(Drive(f"{x}:\\", int(rnd.uniform(0, 60) * GB), usable=rnd.random() < 0.7) for x in "DE" if rnd.random() < 0.5)),
                rnd.random() < 0.5, plugged=rnd.choice([None, True, False]), metered=rnd.choice([None, True, False]))
            p = plan(f)
            parts = [PART_OF[m] for m in p.models]
            with self.subTest(facts=f):
                self.assertTrue(p.stop == "sac" or (p.stop == "room") == (not p.models))
                self.assertEqual(parts, sorted(parts, key=order.index))
                self.assertIn(p.build, comfy_setup.BUILDS)
                if parts:
                    self.assertEqual(parts[0], "small")
                    self.assertEqual(place_problem(p.engine_dir), "")
                    self.assertTrue(p.drive == "C" or next(x for x in f.drives if x.root[:1] == p.drive).usable)
                    self.assertEqual(set(parts) | set(p.not_planned), set(order))

    def test_no_drive_was_told(self):
        self.assertEqual(plan(Facts()).stop, "room")


if __name__ == "__main__":
    unittest.main()
