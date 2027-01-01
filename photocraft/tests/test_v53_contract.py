# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.53, what the parts of the new Select share: the names and signatures each of them builds against, what
``menu.facts_of`` makes of PhotoCraft's own reports, and the hooks in the workspace, for which a pick of the new Select
is no job. The parts fill bodies in; none of this changes with them.

``picks``, ``live`` and ``lent`` are stand-ins with exactly these names, for the tests of the other parts:
``import test_v53_contract as contract``, then ``ws.picks = contract.picks(busy=True)``.

No network and no PhotoCraft: the bars are test_canvas_bar's withdrawn windows over its stand-in editor."""

import contextlib
import copy
import dataclasses
import importlib
import importlib.util
import inspect
import io
import itertools
import json
import re
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import key_ring  # noqa: E402, F401  (no test asks for real keys)
import test_canvas_bar as canvas  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_bar,
    canvas_say,
    canvas_select,
    canvas_tools,
    howto,
    menu,
    outcome,
    pick_queue,
    quick_mask,
    scale,
    tether,
    wevisone,
)
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft import service as service_module  # noqa: E402
from roodini_photocraft.bridge import PhotoCraftBridge  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.selection_cache import Cut  # noqa: E402
from roodini_photocraft.tips import WAIT_JOB  # noqa: E402

# What the parts agreed on ---------------------------------------------------------------------------------------------

# "module.function" or "module.Class.method", as inspect writes them, without quotes.
SIGNATURES = {
    "howto.hint": "(name: str, /, **fill) -> Hint",
    "howto.Hint.but": "(self, text=None, **fill) -> Hint",
    "howto.Hint.off": "(self, reason) -> Hint",
    "quick_mask.on": "(pc) -> bool",
    "quick_mask.reason": "(pc) -> str",
    "quick_mask.leave": "(ws) -> None",
    "selection_cache.Cut.image": "(self) -> Image.Image",
    "selection_cache.Cut.clean": "(self) -> Image.Image",
    "wevisone.choose": "(masks, point) -> int | None",
    "wevisone.steps": "(whole, parts, point, *, every=True) -> list",
    "wevisone.WeVisOne.deeper": "(self, app, source, cancel) -> tuple[list[Cut], bool]",
    "wevisone.WeVisOne.part_at": "(self, app, source, point, cancel, found=None) -> Cut | None",
    "wevisone.WeVisOne.objects": "(self, app, source, cancel) -> list[Cut]",
    "wevisone.WeVisOne.listed": "(self, app, frame, progress, cancel) -> list[Cut]",
    "service.Service.pick": "(self, params: dict, *, wait: float = 10.0) -> Outcome",
    "service.Service.things": "(self, cancel) -> tuple[object, list[Cut]]",
    "service.Service.deepen": "(self, cancel) -> None",
    "service.Service.deepen_at": "(self, point, cancel) -> bool",
    "service.Service.parts": "(self, outcome: Outcome, cancel) -> Parts | None",
    "lent_tool.LentTool.want": "(self, use: str, then=None) -> None",
    "lent_tool.LentTool.take": "(self, use: str) -> None",
    "lent_tool.LentTool.menu": "(self, at, then=None) -> None",
    "lent_tool.LentTool.end": "(self) -> None",
    "lent_tool.LentTool.watch": "(self, ui) -> None",
    "hands.Hands.start": "(self, tether, view) -> None",
    "hands.Hands.stop": "(self) -> None",
    "hands.Hands.take": "(self) -> list[Act]",
    "menu.facts_of": "(ui: dict) -> dict",
    "menu.Watcher.look_soon": "(self) -> None",
    "menu.Watcher.looks_since": "(self, began: float) -> list[tuple[float, dict]]",
    "pick_queue.PickQueue.add": "(self, pick: Pick) -> bool",
    "pick_queue.PickQueue.then": "(self, tool: str, run) -> None",
    "pick_queue.PickQueue.pump": "(self) -> None",
    "pick_queue.PickQueue.cancel": "(self) -> bool",
    "pick_queue.PickQueue.drop_waiting": "(self) -> None",
    "pick_queue.PickQueue.undo_done": "(self) -> None",
    "pick_queue.PickQueue.mine": "(self, state: dict) -> bool",
    "pick_queue.PickQueue.exact_now": "(self, pc) -> bool",
    "pick_queue.is_pick": "(ws, state) -> bool",
    "pick_queue.only_picks": "(ws) -> bool",
    "canvas_live.usable": "(ws, pc) -> bool",
    "canvas_live.possible": "(bar) -> bool",
    "canvas_live.LivePick.begin": "(self) -> None",
    "canvas_live.LivePick.toggle": "(self) -> None",
    "canvas_live.LivePick.turned": "(self) -> None",
    "canvas_live.LivePick.set_mode": "(self, mode: str) -> None",
    "canvas_live.LivePick.escape": "(self) -> bool",
    "canvas_live.LivePick.update": "(self) -> bool",
    "canvas_live.LivePick.hide": "(self) -> None",
    "canvas_live.LivePick.destroy": "(self) -> None",
    "tether.Tether.click_through": "(self, window) -> None",
    "tether.Tether.put_under": "(self, *windows) -> None",
    "tether.Tether.down": "(self, *keys) -> bool",
    "tether.Tether.front": "(self) -> str",
    "tether.Tether.give_back": "(self) -> bool",
    "tether.Tether.want": "(self, name, on) -> bool",
    "tether.Tether.has": "(self, name) -> bool",
    "tether.Tether.pressed": "(self, name) -> bool",
    "exact.find": "(model, app, source, rough, progress, cancel) -> tuple[Image.Image, bool]",
    "canvas_bar.Workspace.slim": "(self) -> bool",
    "bar.Bar.open_guide": "(self, topic: str = top) -> None",
}
# What is read from each: an attribute, a property or a constant.
ATTRIBUTES = {
    "selection_cache.Cut": ("size", "box"),
    "lent_tool.LentTool": ("use", "refused"),
    "hands.Hands": ("point", "over"),
    "pick_queue.PickQueue": ("LIMIT", "running", "waiting", "told", "parts", "since", "busy", "next"),
    "canvas_live.LivePick": ("on", "why", "mode", "looking", "dark", "unlit", "parting", "depth"),
}
NEEDED = object()
# The records that go between the parts: each field and what it is when nobody says.
RECORDS = {
    "selection.Outcome": {"action": NEEDED, "operation": NEEDED, "key": NEEDED, "empty": False, "reaches": False,
                          "large": False, "rough": False, "part": False, "no_part": False, "words": "", "around": "", "named": "", "other": None, "there": None,
                          "matte": None, "layer": None, "cut_off": False},
    "selection.Parts": {"extra": NEEDED, "whole": NEEDED, "name": ""},
    "pick_queue.Pick": {"action": NEEDED, "operation": "replace", "target": None, "words": "", "lit": None,
                        "source": None, "picture": (), "tool": "select", "depth": 0, "no_part": False,
                        "colour": (), "after": None, "joins": False, "wish": "", "named": "", "held": False},
    "pick_queue.Told": {"kind": NEEDED, "pick": None, "outcome": None, "text": "", "at": 0.0},
    "live_rules.Act": {"kind": NEEDED, "what": NEEDED, "at": NEEDED, "place": "", "alt": False, "ctrl": False,
                       "shift": False},
}
# The new modules, and those that got new names: all of them load on every system.
MODULES = ("howto", "quick_mask", "lent_tool", "hands", "live_rules", "pick_queue", "canvas_live", "exact",
           "selection_cache", "selection", "wevisone", "menu", "tether")


def _stand_in(name, values, **changes):
    found = SimpleNamespace(**values)
    for full in SIGNATURES:
        owner, _, method = full.rpartition(".")
        if owner == name and not hasattr(found, method):
            setattr(found, method, Mock(name=method, return_value=None))
    vars(found).update(changes)
    return found


def picks(**changes):
    """A stand-in for ``Workspace.picks``: nothing runs, nothing waits. Its methods are Mocks."""
    values = {"LIMIT": 3, "running": None, "waiting": (), "told": None, "parts": None, "since": 0.0, "busy": False,
              "next": "", "add": Mock(return_value=True), "cancel": Mock(return_value=False),
              "mine": Mock(return_value=False), "exact_now": Mock(return_value=False)}
    return _stand_in("pick_queue.PickQueue", values, **changes)


def live(**changes):
    """A stand-in for ``Workspace.live``: Pick was not on yet. Its methods are Mocks."""
    values = {"on": False, "why": "never", "mode": "replace", "looking": False, "dark": False, "unlit": False,
              "parting": False, "depth": 0,
              "escape": Mock(return_value=False), "update": Mock(return_value=False), "begin": Mock()}
    return _stand_in("canvas_live.LivePick", values, **changes)


def lent(**changes):
    """A stand-in for ``Service.lent``: PhotoCraft's tool is the artist's. Its methods are Mocks."""
    return _stand_in("lent_tool.LentTool", {"use": "", "refused": False}, **changes)


def resolve(name):
    module, *path = name.split(".")
    found = importlib.import_module("roodini_photocraft." + module)
    for part in path:
        found = getattr(found, part)
    return found


def fields_of(kind):
    if dataclasses.is_dataclass(kind):
        return {f.name: NEEDED if f.default is dataclasses.MISSING else f.default for f in dataclasses.fields(kind)}
    return {name: kind._field_defaults.get(name, NEEDED) for name in kind._fields}


class TheNames(unittest.TestCase):
    def test_signatures(self):
        for name, expected in SIGNATURES.items():
            with self.subTest(name):
                self.assertEqual(str(inspect.signature(resolve(name))).replace("'", ""), expected)

    def test_attributes(self):
        for name, attributes in ATTRIBUTES.items():
            kind = resolve(name)
            for attribute in attributes:
                with self.subTest(f"{name}.{attribute}"):
                    self.assertTrue(hasattr(kind, attribute) or attribute in kind.__annotations__)

    def test_records(self):
        for name, expected in RECORDS.items():
            with self.subTest(name):
                self.assertEqual(fields_of(resolve(name)), expected)
        one, other = pick_queue.Pick("click"), pick_queue.Pick("click")
        self.assertNotEqual(one, other)  # two clicks on one place are two picks
        self.assertEqual(pick_queue.PickQueue.LIMIT, 3)

    def test_the_stand_ins_have_the_names_of_the_real_ones(self):
        for name, found in (("pick_queue.PickQueue", picks()), ("canvas_live.LivePick", live()),
                            ("lent_tool.LentTool", lent())):
            with self.subTest(name):
                methods = {full.rpartition(".")[2] for full in SIGNATURES if full.rpartition(".")[0] == name}
                self.assertEqual(set(vars(found)), methods | set(ATTRIBUTES[name]))
        self.assertTrue(picks(busy=True).busy)

    def test_a_new_line_of_picks_and_an_unlent_tool(self):
        line = pick_queue.PickQueue(SimpleNamespace())
        self.assertEqual((line.running, line.waiting, line.told, line.parts, line.busy, line.next),
                         (None, (), None, None, False, ""))
        self.assertFalse(line.cancel())
        with tempfile.TemporaryDirectory() as folder:
            tool = resolve("lent_tool.LentTool")(Mock(), folder, log=Mock())
        self.assertEqual((tool.use, tool.refused), ("", False))

    def test_words_and_buttons(self):
        self.assertEqual(quick_mask.WORDS, "Quick Mask is on. Press Q in PhotoCraft to go back.")
        self.assertEqual({key: outcome.ACTIONS[key] for key in ("undo", "parts", "unmask")},
                         {"undo": "Undo", "parts": "Add it", "unmask": "Leave Quick Mask"})
        self.assertRegex(resolve("exact.NOTHING_INSIDE"), r"^[A-Z].*\.$")


class OnEverySystem(unittest.TestCase):
    """The new Select is for Windows; its names are safe everywhere."""

    def test_every_module_loads(self):
        for platform in ("linux", "darwin", "win32"):
            for name in MODULES:
                with self.subTest(platform=platform, module=name), patch.object(sys, "platform", platform):
                    path = Path(resolve(name).__file__)
                    spec = importlib.util.spec_from_file_location("roodini_photocraft." + name, path)
                    spec.loader.exec_module(importlib.util.module_from_spec(spec))

    def test_the_tether_answers_without_windows(self):
        with patch.object(sys, "platform", "linux"):
            found = tether.Tether()
            self.assertFalse(found.available)
            self.assertFalse(found.down(0x01, 0x20))
            self.assertEqual(found.front(), "")
            self.assertFalse(found.give_back())
            for key in ("help", "escape"):
                found.want(key, True)
                self.assertIsInstance(found.has(key), bool)
                self.assertFalse(found.pressed(key))
                found.want(key, False)
            found.click_through(Mock())
            found.put_under(Mock(), Mock())
            self.assertIs(resolve("canvas_live.possible")(SimpleNamespace(tether=found, tied=False)), False)


# The hints ------------------------------------------------------------------------------------------------------------


class TheHints(unittest.TestCase):
    def test_the_whole_table(self):
        self.assertEqual(len(howto.HINTS), 304)
        for name, row in howto.HINTS.items():
            with self.subTest(name):
                self.assertEqual([type(part) for part in row], [str] * 4)
                title, text, picture, topic = row
                self.assertTrue(title and text and topic)
                self.assertRegex(text, r"[.}]$")
                self.assertNotRegex(title + text, "[!\u2013\u2014]")
                self.assertRegex(picture + topic, r"^[a-z-]+$")

    def test_every_gap_can_be_filled(self):
        for name, (_title, text, _picture, _topic) in howto.HINTS.items():
            gaps = re.findall(r"\{(\w+)\}", text)
            with self.subTest(name):
                self.assertNotIn("text", gaps)  # Hint.but has another use for that word
                self.assertNotRegex(howto.hint(name, **dict.fromkeys(gaps, "4")), r"[{}]")

    def test_a_hint_is_a_text_with_more(self):
        grow = howto.hint("remove.grow", pixels=4)
        self.assertIsInstance(grow, str)
        self.assertEqual(grow, "Each click makes it 4 px wider all round. Good when a rim of the object is left over.")
        self.assertEqual((grow.title, grow.picture, grow.topic, grow.reason),
                         ("Make the selection larger", "grow", "remove", ""))
        off = grow.off("Select something first.")
        self.assertEqual((off, off.title, off.reason), (grow, grow.title, "Select something first."))
        self.assertEqual(off.but(pixels=9).reason, off.reason)
        self.assertEqual(grow.reason, "")

    def test_another_text_or_its_gaps_filled(self):
        layers = howto.hint("layers")
        self.assertIn("{name}", layers)
        self.assertIn("\u201cPhoto {1}\u201d", howto.hint("layers", name="Photo {1}"))
        self.assertIn("\u201cPhoto\u201d", layers.but(name="Photo", other="nothing"))
        said = layers.but("Roodini looks at everything.")
        self.assertEqual((said, said.title, said.picture),
                         ("Roodini looks at everything.", layers.title, "layer-below"))
        with self.assertRaises(KeyError):
            howto.hint("no such hint")


# What a look at PhotoCraft tells --------------------------------------------------------------------------------------

# PhotoCraft's own ``ui.inspect`` at rest, recorded, without what Roodini does not read, the pictures' names changed.
REPORTS = json.loads(Path(__file__).with_name("photocraft_reports.json").read_text(encoding="utf-8"))
NOW = "0.24.6"
PICKER = {"open": False, "currentToolOnly": False, "presets": [{"name": "Square", "tool": "Crop"}]}


def report(version=NOW, **changes):
    """A recorded report with some of it changed: ``document__quickMask=True``."""
    found = copy.deepcopy(REPORTS[version])
    for path, value in changes.items():
        *way, last = path.split("__")
        at = found
        for name in way:
            at = at[name]
        at[last] = value
    return found


class TheFacts(unittest.TestCase):
    def test_photocraft_at_rest(self):
        expected = {
            "0.23.1": {"tool": "RectMarquee", "pickMode": None, "quickMask": False, "menuOpen": False, "brush": None, "flat": False},
            "0.24.6": {"tool": "Lasso", "pickMode": "replace", "quickMask": False, "menuOpen": False, "brush": 200.0, "flat": True},
        }
        self.assertEqual(set(expected), set(REPORTS))
        for version, facts in expected.items():
            with self.subTest(version):
                found = menu.facts_of(report(version))
                self.assertIsInstance(found.pop("stamp"), int)
                self.assertEqual(found, facts)

    def test_something_is_open(self):
        opened = {"canvasToolMenu": {"pos": [1, 2]}, "layerMenu": {"pos": [1, 2], "layers": []},
                  "brushPicker": {"pos": [1, 2]}, "textEdit": {"layer": 3}, "camTransform": {"id": 1},
                  "typeTransform": {"id": 1}, "perspectiveCrop": [[0, 0]], "strokeOptionsOpen": True,
                  "toolPresetPicker": dict(PICKER, open=True), "magnetic__path": [[1, 2]],
                  "magnetic__anchors": [[1, 2]], "distort__puppet": {"pins": []}, "distort__selectAndMask": {"view": 1}}
        for change, value in opened.items():
            with self.subTest(change):
                self.assertIs(menu.facts_of(report(**{change: value}))["menuOpen"], True)
        # Always filled, also at rest: the list of presets it would show, and a lasso that has not begun.
        self.assertIs(menu.facts_of(report(toolPresetPicker=PICKER))["menuOpen"], False)
        self.assertIs(menu.facts_of(report(magnetic__mode="lasso"))["menuOpen"], False)

    def test_the_mode_of_the_tool(self):
        for number, mode in enumerate(("replace", "add", "subtract", "intersect")):
            self.assertEqual(menu.facts_of(report(selectionMode=number))["pickMode"], mode)
        self.assertIsNone(menu.facts_of(report(selectionMode=4))["pickMode"])
        self.assertIsNone(menu.facts_of(report(tool="Brush"))["pickMode"])  # it has none and reports 0
        self.assertIsNone(menu.facts_of(report(tool="SelectionBrush"))["pickMode"])

    def test_the_stamp(self):
        rest = menu.facts_of(report())["stamp"]
        for name, change in {"another layer": {"document__activeLayer": 1}, "a step": {"document__revision": 11},
                             "another tool": {"tool": "Brush"}, "an option": {"toolOptions__tolerance": 8.0},
                             "the mode": {"selectionMode": 1}, "a panel": {"panels__character": True},
                             "its front tab": {"dockTabs__color": 1}, "a dialog": {"dialogs": [{"id": 1}]},
                             "another picture": {"session__active": 1}, "Extras": {"view__extras": False}}.items():
            with self.subTest(name):
                self.assertNotEqual(menu.facts_of(report(**change))["stamp"], rest)
        for name, change in {"nothing": {}, "a zoom": {"views": [{"zoom": 2.0}]}, "a notice": {"notices": [1]},
                             "speed": {"frame": 9, "perf": {}, "jobs": {}},
                             "its task bar": {"taskBar__rect": None}}.items():
            with self.subTest(name):
                self.assertEqual(menu.facts_of(report(**change))["stamp"], rest)

    def test_layers_and_quick_mask(self):
        self.assertIs(menu.facts_of(report(document__quickMask=True))["quickMask"], True)
        folder = [{"id": 1, "kind": "Group", "children": [{"id": 2}]}]
        self.assertIs(menu.facts_of(report(document__layers=folder))["flat"], False)
        self.assertIsNone(menu.facts_of(report(document__layers=[]))["flat"])

    def test_a_photocraft_that_reports_nothing(self):
        found = menu.facts_of({})
        self.assertIsInstance(found.pop("stamp"), int)
        self.assertEqual(found, {"tool": None, "pickMode": None, "quickMask": False, "menuOpen": False, "brush": None, "flat": None})
        self.assertIsNone(menu.facts_of({"tool": 3, "document": None, "distort": None})["tool"])

    def test_the_reports_tell_where_the_picture_is(self):
        ui = report()
        view = menu.view_of(ui, ui["session"]["documents"][0], ui["session"]["documents"])
        self.assertEqual((view["canvas"], view["document"]), ([42, 94, 1108, 876], [0, "kitchen.png"]))
        self.assertEqual(len(view["holes"]), 1)


class TheWatch(unittest.TestCase):
    FACTS = ("tool", "pickMode", "quickMask", "menuOpen", "stamp", "flat", "rulers", "revision")

    def setUp(self):
        self.ui, self.client = report(), Mock()
        self.client.call.side_effect = lambda _method, **_: self.ui
        self.watcher = menu.Watcher(self.client, Mock())

    def look(self, **changes):
        if changes:
            self.ui = report(**changes)
        self.watcher.poll()
        return self.watcher.snapshot()

    def test_every_look_brings_them(self):
        first = self.look()
        self.assertEqual({key: first[key] for key in self.FACTS if key != "stamp"},
                         {"tool": "Lasso", "pickMode": "replace", "quickMask": False, "menuOpen": False, "flat": True,
                          "rulers": None, "revision": 10})
        # Only the tool, a menu or a panel: nothing else is read again, and no key changes.
        second = self.look(tool="Brush", brushPicker={"pos": [3, 4]})
        self.assertEqual((second["tool"], second["pickMode"], second["menuOpen"]), ("Brush", None, True))
        self.assertNotEqual(first["stamp"], second["stamp"])
        self.assertEqual(first["documentKey"], second["documentKey"])
        self.assertEqual(self.look()["menuOpen"], True)
        self.assertEqual(self.look(document__quickMask=True)["quickMask"], True)
        self.client.run.assert_not_called()

    def test_without_a_picture(self):
        found = self.look(session={"active": None, "documents": []}, document=None)
        self.assertIsNone(found["document"])
        self.assertEqual((found["tool"], found["flat"], found["revision"]), ("Lasso", None, 0))
        self.assertEqual(set(self.FACTS) - set(found), set())

    def test_an_odd_reply_never_stops_it(self):
        with patch.object(menu, "facts_of", side_effect=AttributeError("odd")):
            found = self.look()
        self.assertEqual(found["document"]["name"], "kitchen.png")
        self.assertEqual((found["tool"], found["menuOpen"], found["flat"]), (None, False, None))

    def test_what_is_known_of_the_rulers_stays(self):
        self.look()
        self.watcher.info.rulers = True
        self.assertIs(self.look(tool="Brush")["rulers"], True)
        changed = report(document__revision=11)
        changed["session"]["documents"][0]["revision"] = 11
        self.ui = changed
        self.assertEqual((self.look()["rulers"], self.look()["revision"]), (True, 11))

    def test_looks_can_be_asked_for(self):
        self.watcher.look_soon()
        self.assertIsInstance(self.watcher.looks_since(0.0), list)


# Quick Mask -----------------------------------------------------------------------------------------------------------


class QuickMask(unittest.TestCase):
    def test_its_words(self):
        self.assertEqual(quick_mask.reason({"quickMask": True}), quick_mask.WORDS)
        for pc in ({"quickMask": False}, {}, {"quickMask": Mock()}, None):
            self.assertFalse(quick_mask.on(pc))
            self.assertEqual(quick_mask.reason(pc), "")

    def leave(self, refusal=None, lock=None):
        """Press the button and wait for its worker: (what PhotoCraft was asked, with the lock held, by which thread;
        the notices)."""
        lock, asked = lock or threading.Lock(), []

        def run(command, **params):
            asked.append((command, params, lock.locked(), threading.current_thread()))
            if refusal:
                raise refusal

        calls = []
        ws = SimpleNamespace(notice=Mock())
        ws.bar = SimpleNamespace(service=SimpleNamespace(_operation_lock=lock, client=SimpleNamespace(run=run)),
                                 call_soon=lambda fn, *args: calls.append((fn, args)),
                                 watcher=SimpleNamespace(look_soon=Mock()))
        with patch.object(quick_mask, "PATIENCE", 0.05):
            quick_mask.leave(ws)
            for thread in threading.enumerate():
                if thread.name == "Roodini Quick Mask":
                    thread.join(5)
        self.assertEqual(ws.bar.watcher.look_soon.call_count, len(asked))  # what it did shows at once
        ws.notice.assert_not_called()  # only on Tk's thread
        for fn, args in calls:
            fn(*args)
        return asked, [call.args[0] for call in ws.notice.call_args_list]

    def test_photocrafts_command_off_the_tk_thread(self):
        lock = threading.Lock()
        ((command, params, held, thread),), said = self.leave(lock=lock)
        self.assertEqual((command, params, held), ("select.editInQuickMaskMode", {"on": False}, True))
        self.assertIsNot(thread, threading.current_thread())
        self.assertEqual(said, [])
        self.assertFalse(lock.locked())

    def test_a_refusal_is_a_notice(self):
        lock = threading.Lock()
        _asked, said = self.leave(ControlError("unavailable while a modal dialog is open"), lock)
        self.assertEqual(said, [quick_mask.NOT_LEFT])
        self.assertFalse(lock.locked())

    def test_never_while_a_copy_of_the_picture_is_in_front(self):
        lock = threading.Lock()
        with lock:
            asked, said = self.leave(lock=lock)
        self.assertEqual((asked, said), ([], [quick_mask.BUSY]))


# An object as a cut-out -----------------------------------------------------------------------------------------------


class ACutOut(unittest.TestCase):
    def mattes(self):
        size = 300, 200
        for box, ink, blur, haze in (((40, 30, 160, 120), 255, 2, 3), ((0, 0, 299, 199), 200, 0, 0),
                                     ((280, 180, 340, 260), 90, 1, 0), ((150, 100, 151, 101), 255, 0, 5),
                                     (None, 0, 0, 4)):
            matte = Image.new("L", size, haze)
            if box:
                ImageDraw.Draw(matte).ellipse(box, fill=ink)
            yield matte.filter(ImageFilter.GaussianBlur(blur)) if blur else matte

    def test_it_answers_as_the_full_mask_does(self):
        for number, matte in enumerate(self.mattes()):
            full, cut = matte.point(lambda alpha: 0 if alpha < 6 else alpha), Cut(matte)
            with self.subTest(number):
                self.assertEqual((cut.size, cut.width, cut.height), (full.size, 300, 200))
                self.assertEqual((cut.getextrema(), cut.histogram()), (full.getextrema(), full.histogram()))
                for xy in ((0, 0), (45, 60), (150, 100), (299, 199)):
                    self.assertEqual(cut.getpixel(xy), full.getpixel(xy))
                for box in ((30, 20, 60, 50), (0, 0, 300, 200), (140, 90, 160, 110)):
                    self.assertEqual(cut.crop(box).tobytes(), full.crop(box).tobytes())
                table = [0] * 128 + [255] * 128
                self.assertEqual(cut.point(table).tobytes(), full.point(table).tobytes())
                self.assertEqual(cut.image().tobytes(), full.tobytes())
                self.assertIsNot(cut.image(), cut.image())

    def test_cleaned_as_a_pick_loads_it_and_only_once(self):
        for matte in self.mattes():
            cut = Cut(matte)
            with patch.object(wevisone, "clean_matte", wraps=wevisone.clean_matte) as clean:
                self.assertEqual(cut.clean().tobytes(), wevisone.clean_matte(matte).tobytes())
                calls = clean.call_count
                self.assertIs(cut.clean(), cut.clean())
                self.assertEqual(clean.call_count, calls)


# The service, the start and the end -----------------------------------------------------------------------------------


class TheService(unittest.TestCase):
    def setUp(self):
        self.svc = object.__new__(service_module.Service)
        self.svc.uncover, self.svc.lent, self.svc.app = Mock(), lent(), Mock()

    def test_a_service_has_both(self):
        with tempfile.TemporaryDirectory() as folder, patch("roodini_photocraft.service.App"), \
                patch("roodini_photocraft.service.EngineRoutes"), patch("roodini_photocraft.service.process_name"):
            client = Mock()
            svc = service_module.Service(client, PhotoCraftBridge(client, Path(folder), Path(folder)))
            self.assertIsInstance(svc.lent, resolve("lent_tool.LentTool"))
            self.assertEqual(svc.lent.use, "")
            svc.follow_view({"tool": "Lasso", "session": {}, "document": {}})
            svc.leave_view()  # right away, as when PhotoCraft closes during the start

    def test_a_look_goes_to_the_outline_and_to_the_lent_tool(self):
        self.svc.follow_view({"tool": "Lasso"})
        self.svc.uncover.watch.assert_called_once_with({"tool": "Lasso"})
        self.svc.lent.watch.assert_called_once_with({"tool": "Lasso"})
        self.svc.uncover.watch.side_effect = KeyError("odd")  # one that fails never keeps it from the other
        self.svc.follow_view({"tool": "Brush"})
        self.svc.lent.watch.assert_called_with({"tool": "Brush"})

    def test_closing_gives_both_back(self):
        self.svc.leave_view()
        self.svc.uncover.restore.assert_called_once_with()
        self.svc.lent.end.assert_called_once_with()
        self.svc.uncover.restore.side_effect = self.svc.lent.end.side_effect = RuntimeError("odd")
        self.svc.leave_view()
        self.assertEqual(self.svc.lent.end.call_count, 2)

    def test_after_keep_and_discard_only_the_outline_comes_back(self):
        self.svc.restore_view()
        self.svc.lent.end.assert_not_called()

    def test_the_program_wires_them_at_its_start_and_its_end(self):
        from roodini_photocraft import __main__ as start

        class Terminal(io.StringIO):
            def isatty(self):  # else the program keeps what it says in its profile
                return True

        with tempfile.TemporaryDirectory() as folder, contextlib.ExitStack() as stack:
            (Path(folder) / "control.token").write_text("token", encoding="utf-8")
            process = Mock(pid=7)

            def put(*args, **kwargs):
                return stack.enter_context(patch(*args, **kwargs))

            here = "roodini_photocraft."
            put(here + "__main__.default_profile", return_value=Path(folder))
            put(here + "__main__.find_photocraft", return_value=["photocraft"])
            put(here + "__main__.running_companion", return_value=None)
            put(here + "__main__.tell", side_effect=AssertionError)  # never a message box
            put(here + "__main__.port_open", return_value=False)
            put(here + "__main__.plain_photocraft_running", return_value=False)
            put(here + "__main__.start_photocraft", return_value=SimpleNamespace(
                process=process, port=7878, ended=Mock(side_effect=itertools.chain([False], itertools.repeat(True)))))
            put(here + "__main__.ControlClient")
            put(here + "__main__.PhotoCraftBridge")
            put(here + "starting.show", return_value=False)
            put("roodini.config.Settings.load", return_value=SimpleNamespace(remote_fibo=False))  # no other computer
            put(here + "web.Api")
            put(here + "web.serve", return_value=(Mock(), "http://127.0.0.1:1/?key=k"))
            put("sys.stdout", new=Terminal())
            put("sys.stderr", new=Terminal())
            stack.enter_context(patch.dict("os.environ", {"ROODINI_NO_BROWSER": "1"}))
            svc = put(here + "service.Service").return_value
            watcher = put(here + "menu.Watcher").return_value
            self.assertEqual(start.main(["--no-bar"]), 0)
            self.assertIs(watcher.on_ui, svc.follow_view)
            svc.leave_view.assert_called_once_with()
            end = time.monotonic() + 5
            while not svc.setup.start.called and time.monotonic() < end:
                time.sleep(0.01)
            svc.setup.start.assert_called_once_with()  # the companion shows the setup from now on


# The workspace --------------------------------------------------------------------------------------------------------


def widgets(parent, kind=None):
    for child in parent.winfo_children():
        if kind is None or isinstance(child, kind):
            yield child
        yield from widgets(child, kind)


class Rig(unittest.TestCase):
    """The whole Canvas bar with test_canvas_bar's stand-in editor, and a stand-in for the line of picks."""

    PICK = 7  # the job that is a pick's own

    def setUp(self):
        self.addCleanup(scale.set_scale, 1.0)
        fixture = self.fixture = canvas.CanvasTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.bar, self.ws, self.service, self.pc = fixture.bar, fixture.canvas, fixture.service, fixture.pc
        self.service.state.cancel_requested = False
        self.picks = self.ws.picks = picks(mine=Mock(side_effect=lambda state: state.get("serial") == self.PICK))

    def tearDown(self):
        del self.bar, self.ws, self.service, self.pc, self.picks, self.fixture

    def job(self, state, serial=PICK, **more):
        """The service's job, a pick's own unless ``serial`` is another's."""
        busy = state == "running"
        self.service.busy.return_value = busy
        self.service.state.snapshot.return_value = {"state": state, "kind": "select", "serial": serial, "text": "",
                                                    "message": "", "fraction": 0.2, "elapsed": 1.0, "model": "",
                                                    "title": "Object selection", "variations": [], "tool": "select",
                                                    "finished": 0 if busy else 5.0, "notices": [], **more}
        self.picks.busy = busy and serial == self.PICK
        self.bar._fill_models()  # as the Bar's own tick: the shared run button is off for any job

    def sync(self):
        self.ws.last_layout = None
        self.ws.sync()
        self.assertTrue(self.ws.active)

    def toast(self):
        return [w.cget("text") for w in widgets(self.ws.toast.body, tk.Label)] if self.ws.toast else []

    def words(self):
        """What the work card says, on one line each."""
        return [" ".join(str(w.cget("text")).split()) for w in widgets(self.ws.main.body, tk.Label)]


class APickIsNoJob(Rig):
    def test_no_progress_card_and_the_tools_stay_free(self):
        self.ws.navigate("select")
        self.job("running")
        self.sync()
        self.assertEqual(self.ws.main.name, "select")
        for mode in ("fill", "generate", "expand"):
            self.assertTrue(self.ws.open_tool(mode))
            self.assertEqual(self.ws.main.name, mode)
        self.ws.panel("settings")
        self.assertEqual(self.ws.side_key, "settings")
        self.ws.panel(None)
        self.assertTrue(self.ws.open_tool("remove"))
        self.assertIsNone(self.ws.main)
        self.assertEqual(self.toast(), [])

    def test_another_job_is_one(self):
        self.ws.navigate("select")
        self.job("running", serial=8)
        self.assertEqual(self.ws._job_view(self.service.state.snapshot()), "progress")
        self.assertFalse(self.ws.navigate("fill"))
        self.assertEqual(self.toast(), [WAIT_JOB])

    def test_a_quick_command_still_ends_first(self):
        self.job("running")
        self.ws.pending = True  # PhotoCraft is working on a command of Roodini's
        self.assertFalse(self.ws.navigate("fill"))

    def test_the_line_under_a_tool_outlives_it(self):
        self.ws.tell("Results discarded. You can bring them back until you run again.", actions=("bring",))
        for state in ("error", "done", "cancelled"):
            with self.subTest(state):
                for now in ("running", state):
                    self.job(now, message="Something went wrong. Try again.")
                    self.sync()
                    self.assertEqual(self.ws.told["actions"], ("bring",))
                    self.assertIsNone(self.ws.last_error)
                self.assertEqual(self.toast(), [])  # not "Cancelled. Nothing was changed."
        self.job("running", serial=8)  # Grow: a selection is no run either (Service)
        self.ws._follow_job(self.service.state.snapshot())
        self.assertEqual(self.ws.told["actions"], ("bring",))
        self.job("running")
        self.job("running", serial=9, kind="fill")
        self.ws._was_running = False
        self.ws._follow_job(self.service.state.snapshot())
        self.assertIsNone(self.ws.told)  # a real run clears it, also right after a pick

    def test_another_stopped_job_says_so(self):
        self.job("running", serial=8)
        self.ws._cancelled(self.service.state.snapshot(), self.pc)
        self.job("cancelled", serial=8, message=outcome.CANCELLED)
        self.sync()
        self.assertEqual(self.toast(), [outcome.CANCELLED])

    def test_the_buttons_of_the_remove_bar_stay_on(self):
        self.sync()
        strip = self.ws.strips["remove"]
        self.assertTrue(strip.state.editable)
        self.job("running")
        self.sync()
        self.assertTrue(strip.state.editable)  # the brush and Grow: a click waits its turn

    def test_stand_ins_without_a_line_of_picks(self):
        state = {"state": "running", "serial": self.PICK}
        for ws in (SimpleNamespace(bar=self.bar), SimpleNamespace(picks=None, bar=self.bar), Mock()):
            self.assertFalse(pick_queue.is_pick(ws, state))
            self.assertFalse(pick_queue.only_picks(ws))
        ws = canvas_bar.Workspace.__new__(canvas_bar.Workspace)
        ws.growing, ws.bar = False, SimpleNamespace(service=SimpleNamespace(layers=[]))
        self.assertEqual(ws._job_view(state), "progress")

    def test_only_picks(self):
        for name, line, service, state, serial, expected in (
                ("nothing", False, False, "idle", 0, False),
                ("one waits", True, False, "done", 8, True),
                ("one runs", True, True, "running", self.PICK, True),
                ("between two", True, True, "done", self.PICK, True),
                ("one was stopped", False, True, "running", self.PICK, True),
                ("another job", False, True, "running", 8, False),
                ("one waits for another job", True, True, "running", 8, False),
                ("a connection check after a pick", False, True, "done", self.PICK, False)):
            with self.subTest(name):
                self.job(state, serial=serial)
                self.picks.busy, self.service.busy.return_value = line, service
                self.assertIs(pick_queue.only_picks(self.ws), expected)


class QuickCommands(Rig):
    def test_they_wait_for_the_picks(self):
        self.picks.busy = True
        with patch.object(self.ws, "_command") as command:
            self.assertTrue(self.ws._own_work())  # a Grow clicked now is taken, not refused
            self.ws._editor("undo", "doc")
            self.ws._editor("add", "doc")
            command.assert_not_called()
            self.assertFalse(self.ws.pending)  # and the tools stay free meanwhile
            self.assertEqual(len(self.ws._queue), 2)
            self.picks.busy = False
            self.ws.sync()
            self.assertEqual([call.args[0] for call in command.call_args_list], ["undo", "add"])

    def test_one_that_runs_ends_first(self):
        with patch.object(self.ws, "_command", side_effect=lambda action, *_: setattr(self.ws, "_running", action)):
            self.ws._editor("undo", "doc")
            self.assertTrue(self.ws.pending)
            self.picks.busy = True  # a pick is made while it runs
            self.ws._editor("undo", "doc")
            self.assertEqual((self.ws._running, len(self.ws._queue)), ("undo", 1))
            self.ws._running = None  # it has ended
            self.ws._pump()
            self.assertEqual((self.ws._running, len(self.ws._queue), self.ws.pending), (None, 1, False))

    def test_a_pick_right_after_a_grow(self):
        self.ws.growing, self.ws._running, self.ws.pending, self.ws._quick = True, "grow", True, True
        self.ws._queue.append(("undo", "doc", "Lake.pcraft", None))
        self.job("running")  # its state is the pick's: nobody knows any more how the Grow ended
        with patch.object(self.ws, "_command"):
            self.sync()
        self.assertFalse(self.ws.growing or self.ws.pending)
        self.assertEqual(len(self.ws._queue), 1)  # the Undo still comes, after the pick


class TheBarsStay(Rig):
    def test_an_error_in_one_of_the_new_steps_never_closes_them(self):
        self.picks.pump.side_effect = RuntimeError("odd")
        with (patch.object(self.ws, "_hand_back") as hand_back, patch.object(self.ws, "_follow_brush") as brush,
              patch("traceback.print_exc") as said):
            brush.side_effect = ValueError("odd too")
            for _ in range(3):
                self.sync()
            self.assertEqual((self.picks.pump.call_count, hand_back.call_count), (3, 3))
            self.assertEqual(said.call_count, 2)  # each once, not four times a second
        self.assertFalse(self.bar.gui_hidden)

    def test_out_of_sight_pick_goes_off_and_what_waits_goes(self):
        for leave in (self.ws.conceal, self.ws.close):
            with self.subTest(leave.__name__):
                self.ws.live = live()
                self.ws.live.hide.side_effect = RuntimeError("odd")
                self.picks.drop_waiting.reset_mock()
                with patch("traceback.print_exc"):
                    leave()
                self.ws.live.hide.assert_called_once_with()
                self.picks.drop_waiting.assert_called_once_with()
                self.assertTrue(all(strip.point is None for strip in self.ws.strips.values()))
        self.assertFalse(self.ws.active)

    def test_a_dialog_of_photocrafts_only_lets_pick_rest(self):
        self.ws.live = live()
        self.pc["chrome"] = {"dialog": True, "tab": None, "canvas": None, "holes": [], "window": None}
        self.sync()
        self.assertTrue(all(strip.point is None for strip in self.ws.strips.values()))  # the bars make way for it
        self.ws.live.hide.assert_not_called()
        self.picks.drop_waiting.assert_not_called()
        self.bar.hide()  # Roodini is hidden while it is open
        self.ws.live.hide.assert_called_once_with()
        self.picks.drop_waiting.assert_called_once_with()

    def test_the_unseen_old_panel_reads_nothing(self):
        view, root = self.bar.select_view_panel, self.bar.root
        with (patch("roodini_photocraft.select_view.pointer_is_followed", return_value=True),
              patch.object(root, "winfo_pointerxy", return_value=(5, 5)),
              patch.object(root, "winfo_containing", return_value=root)):  # the pointer crosses a bar
            self.assertIs(view._artist_here(), False)
            self.ws.active = False
            self.assertIs(view._artist_here(), True)
        self.ws.active = True


class TheTwoSelectCards(Rig):
    def test_they_take_each_others_place_and_keep_the_words(self):
        query, build = self.bar.select_view_panel.query, canvas_select.build

        def slim_or_card(card):
            if not self.ws.slim():
                return build(card)
            entry = cw.entry(cw.frame(card.body), query, width=20)
            card.field, card.numeric_fields = None, [entry]  # it never takes the cursor by itself
            return lambda: None

        with patch.object(canvas_select, "build", side_effect=slim_or_card), \
                patch.object(self.ws, "slim", return_value=False) as slim:
            self.ws.open_tool("select")
            query.set("the red cup")
            self.ws.main.field.icursor(4)
            for now in (True, False):
                slim.return_value = now
                self.sync()
                self.assertEqual(self.ws.main.name, "select")
                entry = self.ws.main.numeric_fields[0] if now else self.ws.main.field
                self.assertEqual((entry.get(), entry.index("insert")), ("the red cup", 4))
            slim.return_value = True
            self.fixture.tether.rect.return_value = (0, 0, 760, 900)  # and a resize
            self.sync()
            self.assertIsNone(self.ws.main.field)
            self.assertTrue(self.ws.open_tool("select"))


class TheLine(Rig):
    def test_leave_quick_mask_is_one_of_its_buttons(self):
        frame = tk.Frame(self.bar.root)
        line = canvas_say.Line(frame, self.ws)
        line.show(canvas_say.told(quick_mask.WORDS, actions=("unmask", "undo", "parts")))
        self.assertEqual(set(line.buttons), {"close", "unmask"})  # the others belong to the new Select's own bar
        self.assertEqual(line.buttons["unmask"].cget("text"), "Leave Quick Mask")
        with patch.object(quick_mask, "leave") as leave:
            line.buttons["unmask"].invoke()
        leave.assert_called_once_with(self.ws)


class EditAndExpand(Rig):
    def edit(self, box=None, **facts):
        self.pc.update(selection=box, **facts)
        self.bar.refresher.get()["models"]["fill"] = [("qwen", "Qwen Edit")]
        self.ws.navigate("fill")
        self.bar._fill_models()
        self.bar._model_picked("Qwen Edit")
        self.sync()

    def run_button(self):
        return next(b for b in widgets(self.ws.main.body, tk.Button) if b.cget("text").strip() == "Run edit")

    def test_in_quick_mask_edit_says_so(self):
        self.edit(quickMask=True)
        self.assertIn(quick_mask.WORDS, self.words())
        self.assertNotIn(canvas_tools.SELECT_FIRST, self.words())
        self.assertEqual(str(self.run_button()["state"]), "disabled")
        self.pc["quickMask"] = False
        self.sync()
        self.assertIn(canvas_tools.SELECT_FIRST, self.words())
        self.edit([120, 380, 300, 180], quickMask=False)
        self.assertNotIn(quick_mask.WORDS, self.words())

    def test_generate_and_expand_say_nothing_of_it(self):
        self.pc.update(selection=None, quickMask=True)
        for mode in ("generate", "expand"):
            self.ws.navigate(mode)
            self.sync()
            self.assertNotIn(quick_mask.WORDS, self.words())

    def test_run_stays_on_while_only_picks_run(self):
        self.edit()
        self.assertEqual(str(self.run_button()["state"]), "disabled")
        self.job("running")  # the selection is on its way
        self.sync()
        self.assertTrue(self.bar.go.disabled)
        self.assertEqual(str(self.run_button()["state"]), "normal")
        self.assertNotIn(canvas_tools.SELECT_FIRST, self.words())
        with patch.object(self.ws, "submit") as submit:
            canvas_tools.run_from_prompt(self.ws)  # Enter
            submit.assert_called_once_with()
        self.bar._model_ids, model = {}, self.bar._model_ids
        self.ws.sync()
        self.assertEqual(str(self.run_button()["state"]), "disabled")  # no model: as without a pick
        self.bar._model_ids = model
        self.job("done")
        self.sync()
        self.assertEqual(str(self.run_button()["state"]), "disabled")  # nothing was found
        self.assertIn(canvas_tools.SELECT_FIRST, self.words())

    def test_enter_waits_for_any_other_job(self):
        self.edit([120, 380, 300, 180])
        self.job("running", serial=8)
        with patch.object(self.ws, "submit") as submit:
            canvas_tools.run_from_prompt(self.ws)
            submit.assert_not_called()
        self.assertEqual(self.toast(), [WAIT_JOB])

    def expand_button(self):
        return next(b for b in widgets(self.ws.main.body, tk.Button) if b.cget("text").strip() == "Expand")

    def test_expand_with_a_paid_model_in_its_list_stays_on_too(self):
        self.ws.navigate("expand")
        self.job("running")
        name = "A paid model"
        self.bar._model_ids = {name: "cloud:openai:gpt-image-2.5-flare"}
        for chosen, state in ((name, "normal"), ("", "disabled")):
            with self.subTest(chosen):
                self.bar.model_choice.set(chosen)
                self.sync()
                self.assertEqual(str(self.expand_button()["state"]), state)

    def test_expand_can_be_pressed_too(self):
        self.ws.navigate("expand")
        self.sync()
        for field in self.ws.main.numeric_fields:
            field.delete(0, "end")
            field.insert(0, "64")
        press = self.expand_button()
        with patch.object(self.ws, "submit") as submit:
            self.job("running")
            self.sync()
            press.invoke()
            submit.assert_called_once_with(margins=(64, 64, 64, 64))
            self.job("running", serial=8)
            press.invoke()
            submit.assert_called_once()
        self.assertEqual(self.toast(), ["Finish the current job or review its results first."])


if __name__ == "__main__":
    unittest.main()
