# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57, what was found on Linux and on a Mac: larger letters there (scale), what Edit's The background says on the older Select card
(canvas_select_bar, point_at), a PhotoCraft older than 0.24 (menu.brushless), the place of the settings (setup_run.short_path), and
the setup's percent after a restart (setup_view.done_share)."""

import os
import re
import sys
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

import test_setup_run as setups  # noqa: E402
import test_setup_view as views  # noqa: E402
import test_v53_bar as slim  # noqa: E402
import test_v53_contract as contract  # noqa: E402
import test_v53_lent_tool as lending  # noqa: E402
import test_v57_next as bars  # noqa: E402
import test_v57_select as select  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_select,
    canvas_select_bar,
    control,
    menu,
    next_step,
    outcome,
    photocraft_files,
    point_at,
    scale,
    setup_run,
    setup_view,
    ui,
)
from roodini_photocraft.control import TOO_OLD, ControlError  # noqa: E402
from roodini_photocraft.pick_queue import Pick, PickQueue  # noqa: E402
from roodini_photocraft.recent_files import RecentFiles  # noqa: E402

from roodini import comfy_setup  # noqa: E402
from roodini.config import ENGINE_FOLDER  # noqa: E402
from roodini.setup_state import ENGINE  # noqa: E402

OLD, NEW = contract.report("0.23.1"), contract.report("0.24.6")


class Letters(unittest.TestCase):
    def setUp(self):
        self.addCleanup(scale.set_scale, scale.SCALE)

    def test_a_sentence_grows_with_the_size(self):
        """On a Mac the boxes grew and the letters in them did not: 206 pixels at 100% and at 175%."""
        try:
            root = tk.Tk()
        except tk.TclError as err:
            self.skipTest(str(err))
        self.addCleanup(root.destroy)
        root.withdraw()
        letters = ui.Fonts(root)  # those of the cards

        def wide(size):
            scale.setup(root, {scale.INTERFACE_SIZE: size})
            return letters.body.measure("Paint over something or click on it"), scale.SCALE

        first, before = wide(100)
        for size in (125, 150, 175):
            width, factor = wide(size)
            with self.subTest(size):
                self.assertAlmostEqual(width / first, factor / before, delta=0.2)  # a Mac counts its points whole
        self.assertEqual(wide(100)[0], first, "and back")

    def test_tks_own_number_stays_on_a_mac(self):
        for system, asked in (("aqua", False), ("x11", True), ("win32", True)):
            root = SimpleNamespace(tk=Mock(), winfo_screenwidth=lambda: 1920, winfo_screenheight=lambda: 1080)
            root.tk.call.side_effect = lambda *a, system=system: {("tk", "windowingsystem"): system, ("tk", "scaling"): "1.0"}.get(a)
            with self.subTest(system), patch.object(scale, "screen_scale", return_value=1.0):
                self.assertEqual(scale.setup(root, {scale.INTERFACE_SIZE: 150}), 1.5)
                self.assertEqual(any(call.args[:2] == ("tk", "scaling") and len(call.args) == 3 for call in root.tk.call.call_args_list), asked)


class TheBackground(slim.SlimRig):
    """Edit's The background on the older card: no line, no time, no Cancel, and when nothing was found not a word."""

    def setUp(self):
        super().setUp()
        older = patch.object(self.ws, "slim", return_value=False)
        older.start()
        self.addCleanup(older.stop)
        self.usable.return_value = False
        clock = patch.object(canvas_select_bar.time, "monotonic", return_value=slim.NOW)
        clock.start()
        self.addCleanup(clock.stop)

    def line(self, **state):
        self.arrange(pc={"selection": None}, **state)
        self.ws.mode = "select"
        return self.ws.told_here()

    def test_it_says_that_it_looks_and_for_how_long_with_cancel(self):
        runs = lambda ago: dict(slim.running("describe", since=slim.NOW - ago, words=point_at.AROUND), worked=True)  # noqa: E731
        found = self.line(picks=runs(0.5), job=slim.JOB)
        self.assertEqual((found["text"], found["actions"], found["level"]), ("Looking for “the background”…", (canvas_select_bar.CANCEL,), "info"))
        found = self.line(picks=runs(20), job=slim.JOB)
        self.assertEqual((found["text"], found["actions"]), ("Looking for “the background”… 20 s", (canvas_select_bar.CANCEL,)))

    def test_while_the_ai_is_loaded_it_says_how_long_that_takes(self):
        picks = dict(slim.running("describe", since=slim.NOW - 20, words=point_at.AROUND), worked=False)
        found = self.line(picks=picks, job=slim.JOB)
        self.assertEqual(found["text"], f"Looking for “the background”… 20 s. {canvas_select_bar.FIRST}")

    def test_when_it_finds_nothing_it_says_what_to_do_here(self):
        found = self.line(picks=dict(told=slim.ended("nothing", "describe", words=point_at.AROUND)))
        self.assertEqual((found["text"], found["level"]), (canvas_select_bar.MISSED_THERE["around"], "warn"))
        found = self.line(picks=dict(told=slim.ended("nothing", "describe", words=slim.CUP)))  # words that waited for their part
        self.assertEqual(found["text"], "“the red cup” was not found. Try other words.")
        found["close"]()
        self.assertIsNone(self.ws.told_here())

    def test_what_was_found_and_what_was_stopped(self):
        self.assertIsNone(self.line(picks=dict(told=slim.done("describe", words=point_at.AROUND))), "Edit's line says it")
        found = self.line(picks=dict(told=slim.ended("stopped", "describe", words=point_at.AROUND)))
        self.assertEqual(found["text"], canvas_select_bar.STOPPED)

    def test_the_slim_bar_has_its_own_line(self):
        self.ws.slim.return_value = True
        self.assertIsNone(self.line(picks=slim.running("describe", words=point_at.AROUND), job=slim.JOB))

    def test_the_preview_opens_for_the_click_that_helps(self):
        calls = []
        self.arrange(pc={"selection": None})
        with patch.object(self.bar, "call_soon", lambda fn, *args: calls.append((fn, args))), patch.object(self.ws, "panel") as panel:
            self.ws.navigate("fill")
            point_at.background(self.ws)
            self.assertEqual(self.ws.mode, "select")
            panel.reset_mock()
            for kind, opened in (("stopped", 0), ("nothing", 1)):
                canvas_select_bar.seen(self.ws).pointing = (point_at.picture(self.ws), None, None)
                self.picks.told = slim.ended(kind, "describe", words=point_at.AROUND)
                canvas_select_bar.look(self.ws, self.pc, slim.NOW)
                while calls:
                    fn, args = calls.pop(0)
                    fn(*args)
                self.assertEqual(panel.call_count, opened, kind)
        panel.assert_called_with("refine")
        self.assertEqual(self.ws._pick_tool, "click")


    def missed(self, words=point_at.AROUND):
        """The background was pressed, and it is not clear what stands in front: the sentence stands on the card."""
        self.arrange(pc={"selection": None})
        self.ws.navigate("fill")
        self.assertTrue(self.ws.open_tool("select"))
        self.picks.told = slim.ended("nothing", "describe", words=words)
        self.assertEqual(self.ws.told_here()["level"], "warn")

    def test_what_a_later_search_has_to_say_is_not_hidden_by_it(self):
        self.missed()
        for state in ("running", "error"):  # words typed on the card: a job of its own, and no pick
            self.job(state, serial=8, message="“the mug” was not found.")
            self.sync()
        self.assertEqual(self.ws.told_here()["text"], "“the mug” was not found.")

    def test_it_is_gone_when_they_come_back_later(self):
        self.missed()
        self.ws.navigate("remove")
        self.ws.navigate("select")
        self.assertIsNone(self.ws.told_here(), "no preview is open, and nobody looks for a background now")

    def test_point_at_it_afterwards_is_not_told_the_old_thing(self):
        self.missed()
        self.ws.navigate("fill")
        with patch.object(self.ws, "panel"):
            point_at.begin(self.ws)
        self.assertEqual(self.ws.mode, "select")
        self.assertIsNone(self.ws.told_here())

    def test_an_old_photocraft_has_no_brush_that_is_on(self):
        self.arrange(pc={"selection": None, "brushless": True})
        with patch.object(self.ws, "notice") as notice, patch.object(self.ws, "_good_news") as good, patch.object(self.ws, "invoke") as invoke:
            canvas_select._brush(self.card)
        good.assert_not_called()
        invoke.assert_not_called()
        notice.assert_called_once_with(TOO_OLD)

    def test_words_that_waited_and_missed_are_still_answered_when_they_come(self):
        self.arrange(pc={"selection": None})
        self.ws.navigate("fill")
        self.picks.told = slim.ended("nothing", "describe", words=slim.CUP)
        self.sync()
        self.ws.navigate("select")
        self.assertIn(slim.CUP, self.ws.told_here()["text"])


class AnOldPhotoCraft(unittest.TestCase):
    """0.23.1, as the Linux computer has it: no Selection Brush, no color under a cut-out, no list of when a file was opened. Each was
    asked for, and PhotoCraft wrote "unknown command" in orange; Roodini's notice said the same."""

    def test_it_shows_in_every_look(self):
        self.assertEqual([menu.brushless(look) for look in (OLD, NEW, {}, Mock())], [True, False, False, False])
        watcher = menu.Watcher(Mock(), Mock())
        for look, expected in ((OLD, True), (NEW, False)):
            watcher.client.call.side_effect = lambda _method, look=look, **_: look
            watcher.poll()
            self.assertIs(watcher.snapshot()["brushless"], expected)

    def test_the_sentence(self):
        self.assertIn(f"version {photocraft_files.words(photocraft_files.OLDEST[:2])} or newer", TOO_OLD)
        raw = ControlError("engine.execute: unknown command `layer.fillBehind`")
        self.assertTrue(control.unknown(raw))
        for err in (raw, ControlError(TOO_OLD)):
            self.assertEqual((outcome.explain(err).text, outcome.refusal(err)), (TOO_OLD, TOO_OLD))
        self.assertNotEqual(outcome.explain(ControlError("lost the connection to PhotoCraft")).text, TOO_OLD)

    def test_the_list_on_its_start_page_is_left_alone(self):
        client = Mock()
        client.sequence.return_value = Mock(__enter__=Mock(), __exit__=Mock(return_value=False))
        recent = RecentFiles(client, SimpleNamespace(listed=True, exchange=Path("x")))
        recent.look(OLD)
        client.run.assert_not_called()
        client.run.side_effect = ControlError("invalid parameters for `prefs.get`: unknown preference `fileHandling.recentOpened`")
        recent.look({"dialogs": []})
        asked = client.run.call_count
        recent.saved(Path("y.jpg"))
        recent.look({"dialogs": []})
        self.assertEqual(client.run.call_count, asked, "it has said that it does not know them")


class WithoutABrush(bars.RemoveRig):
    def setUp(self):
        super().setUp()
        self.pc["brushless"], self.pc["brush"] = True, None
        self.commands.clear()

    def test_remove_does_not_take_it_and_says_what_works(self):
        self.ws.open_tool("select")
        self.ws.open_tool("remove")
        self.sync()
        self.assertEqual(self.commands, [])
        words = bars.drawn(self.strip)
        self.assertIn(next_step.CIRCLE, words)
        self.assertNotIn(next_step.PAINT, words)
        self.assertEqual([hit[4] for hit in self.strip.hits].count("add"), 1, "the button alone, not the sentence")
        self.assertIn(next_step.CLICK, words)

    def test_the_button_that_is_off_lights_the_sentence(self):
        self.assertTrue(next_step.light_up(self.ws, bars.NO_SELECTION))

    def test_a_color_is_refused_before_the_ai_looks_for_anything(self):
        line = PickQueue(self.ws)
        with patch.object(self.ws, "notice") as notice:
            for pick in (Pick("white"), Pick("describe", words="the mug", after=Pick("blank"))):
                self.assertFalse(line.add(pick))
        self.assertEqual([call.args for call in notice.call_args_list], [(TOO_OLD,)] * 2)
        self.assertFalse(line.busy)


class TheBrushIsNotAskedFor(lending.Case):
    def test_nothing_orange(self):
        editor = lending.Editor()
        editor.open = {"brush": {"size": 26.0}}
        with self.assertRaisesRegex(ControlError, re.escape(TOO_OLD)):
            self.lent(editor).take("add")
        self.assertEqual([name for name, _ in editor.log if name != "ui.inspect"], [])
        self.assertEqual(editor.tool, "Move")


class NoColorUnderIt(select.PlainPicks):
    def old(self, command, **params):
        if command == "layer.fillBehind":
            raise ControlError(f"engine.execute: unknown command `{command}`")
        return self.real(command, **params)

    def test_it_says_so_and_changes_nothing(self):
        self.real, inspect = self.pc.run, self.pc.call
        for name, seen in (("one that tells", {"brush": {"size": 20.0}}), ("one that does not", {})):
            log = []

            def call(method, seen=seen, **params):
                found = inspect(method, **params)
                return {**found, **seen} if method == "ui.inspect" else found

            def run(command, log=log, **params):
                log.append(command)
                return self.old(command, **params)

            with self.subTest(name), patch.object(self.pc, "run", run), patch.object(self.pc, "call", call):
                told = self.do("white")
                self.assertEqual((told.kind, told.text), ("failed", TOO_OLD))
                self.assertEqual("layer.fillBehind" in log, not seen)
                self.assertEqual(self.rows(), [("Background", True)])
                self.assertEqual(self.picture.history, ["Open", "Load Transparency"])


for _name in [name for name in dir(select.PlainPicks) if name.startswith("test_")]:  # they run in their own module
    setattr(NoColorUnderIt, _name, None)


class TheSettingsPlace(unittest.TestCase):
    def test_outside_windows_it_begins_at_home(self):
        """"The settings are in Library/Application Support/Roodini for PhotoCraft.": a Mac has such a folder for all of the computer too."""
        home, away = Path.home(), Path.home().parent / "x" / "settings"
        place = home / "Library" / "Roodini"
        inside = os.path.join("Library", "Roodini")
        for system, expected in (("win32", inside), ("darwin", f"~/{inside}"), ("linux", f"~/{inside}")):
            with self.subTest(system), patch.object(setup_run.sys, "platform", system):
                self.assertEqual(setup_run.short_path(place), expected)
                self.assertEqual(setup_run.short_path(away), str(away))


class ThePercent(unittest.TestCase):
    def test_an_archive_is_no_engine_in_place(self):
        """The computer was switched off while the engine was unpacked: 20%, then 23%, and then 17% and up again."""
        def share(engine, here=None):
            items = views.items(engine=engine)
            if here is not None:
                items[0].here = here
            return setup_view.done_share(views.look(items=items, rate=views.RATE))

        whole = views.SIZE["engine"]
        begins = share("running:unpacking@0")
        for state in ("queued", "waiting:other@1.0", "failed:scanner@1.0"):
            self.assertAlmostEqual(share(state, whole), begins, msg=state)
        self.assertLess(share("queued", whole // 2), begins)


class AfterARestart(setups.Windows):
    """The engine's own note says at which step it goes on (comfy_setup._first_step)."""

    def percent(self, setup):
        self.key(setup)
        return int(re.search(r"(\d+)%", setup.bar_line())[1])

    def test_it_goes_on_where_it_was(self):
        size = patch.object(setup_run.Setup, "_engine_bytes", return_value=1000)
        size.start()
        self.addCleanup(size.stop)
        rest = patch.object(setup_run.Setup, "_bytes_of", return_value=10)
        rest.start()
        self.addCleanup(rest.stop)
        setup = self.begin()
        (self.place / ".download").mkdir(parents=True, exist_ok=True)
        (self.place / ".download" / "engine.7z").write_bytes(b"x" * 1000)
        found = {}
        for step, said in (("unpacking", "unpacking"), ("parts", "packages"), ("trying", "trying")):
            comfy_setup.set_engine(self.place, folder=ENGINE_FOLDER, step=step, fresh="")
            waits = self.percent(setup)
            lock = self.at_work(ENGINE, said, 0, 100)
            runs = self.percent(setup)
            lock.close()
            found[step] = waits
            with self.subTest(step):
                self.assertEqual(waits, runs)
        self.assertLess(found["unpacking"], found["parts"])
        self.assertLess(found["parts"], found["trying"])


if __name__ == "__main__":
    unittest.main()
