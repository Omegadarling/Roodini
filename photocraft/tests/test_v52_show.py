# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.52 repairs, what the artist sees: PhotoCraft's outline around selections comes back also when PhotoCraft was closed
while results waited, and an artist without one is told once; the picture in front is found whichever tab it is; and
tooltips go away when they should and lie on nothing they explain.

Stand-in editors, no network. The tooltip tests use withdrawn windows on a made-up screen, with a pointer of their own:
nothing shows on a desktop, and the mouse is never read or moved."""

import gc
import json
import random
import re
import sys
import tempfile
import threading
import time
import unittest
import weakref
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_canvas_bar as canvas  # noqa: E402
import test_r2_spot as spot_rig  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_actions,
    canvas_bar,
    canvas_layout,
    canvas_live,
    canvas_pick,
    canvas_strip,
    menu,
    outcome,
    scale,
    tips,
    ui,
    uncover,
)
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.howto import hint  # noqa: E402

event = canvas.event


class Editor(spot_rig.FakeEditor):
    """PhotoCraft with one open picture and a selection. ``closed``: it was closed, its setting stays as it was.
    ``dialog``: one of its dialogs is open, so it refuses every command."""

    def __init__(self, edges=True):
        super().__init__()
        self.edges, self.closed, self.dialog = edges, False, False

    def reply(self):
        return dict(super().reply(), dialogs=[{"id": 1}] if self.dialog else [])

    def call(self, method, **params):
        if self.closed:
            raise ControlError("PhotoCraft is not answering")
        return super().call(method, **params)

    def run(self, command, **params):
        if self.closed:
            raise ControlError("PhotoCraft is not answering")
        if self.dialog:
            raise ControlError("command is unavailable while a modal dialog is open")
        return super().run(command, **params)


class TheOutlineComesBack(unittest.TestCase):
    """Repair 1: what Roodini hid stays on record until it is shown again."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.profile = Path(tmp.name)
        self.file = self.profile / uncover.FILE
        self.editor = Editor()
        self.image = SimpleNamespace(index=1, name="Lake.pcraft")

    def session(self):
        return uncover.Uncover(self.editor, self.profile, log=Mock())

    def look(self, cover, times=1):
        for _ in range(times):
            cover.watch(self.editor.reply())

    def test_photocraft_closed_while_results_wait_shows_it_again_next_time(self):
        cover = self.session()
        self.look(cover)
        self.assertTrue(cover.hide(self.image))
        self.assertFalse(self.editor.edges)
        self.editor.closed = True
        cover.restore()  # Roodini ends after PhotoCraft
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8"))["edges"]["document"], [1, "Lake.pcraft"])
        self.editor.closed = False  # PhotoCraft opened again, with the setting it was closed with
        later = self.session()
        self.look(later)
        self.assertTrue(self.editor.edges)
        self.assertFalse(self.file.exists())
        self.assertFalse(later.hidden())
        self.look(later, 5)
        later.restore()
        self.assertEqual(self.editor.ran, [uncover.EDGES, uncover.EDGES])  # hidden once, shown once

    def test_an_outline_the_artist_switched_on_meanwhile_is_left_alone(self):
        cover = self.session()
        self.look(cover)
        cover.hide(self.image)
        self.editor.closed = True
        cover.restore()
        self.editor.closed, self.editor.edges = False, True  # View > Show > Selection Edges, without Roodini
        self.look(self.session(), 5)
        self.assertTrue(self.editor.edges)
        self.assertEqual(self.editor.ran, [uncover.EDGES])
        self.assertFalse(self.file.exists())

    def test_the_next_session_waits_for_an_open_dialog(self):
        cover = self.session()
        self.look(cover)
        cover.hide(self.image)
        self.editor.closed = True
        cover.restore()
        self.editor.closed, self.editor.dialog = False, True  # PhotoCraft starts with a question of its own
        later = self.session()
        self.look(later, 4)
        self.assertTrue(self.file.exists())
        later.log.info.assert_called_once()  # said once, not at every look
        self.editor.dialog = False
        self.look(later, 4)
        self.assertTrue(self.editor.edges)
        self.assertEqual(self.editor.ran, [uncover.EDGES, uncover.EDGES])
        self.assertFalse(self.file.exists())

    def test_within_a_session_a_later_look_puts_it_back(self):
        busy = []
        cover = uncover.Uncover(self.editor, self.profile, busy=lambda: bool(busy))
        self.look(cover)
        cover.hide(self.image)
        self.editor.dialog = True
        cover.restore()
        self.assertTrue(cover.hidden())
        self.look(cover, 3)
        self.editor.dialog, busy[:] = False, ["a job"]  # a view command must not change the picture a job reads
        self.look(cover)
        self.assertFalse(self.editor.edges)
        busy.clear()
        self.look(cover)
        self.assertTrue(self.editor.edges)
        self.assertFalse(cover.hidden() or self.file.exists())

    def test_new_results_do_not_inherit_the_old_try(self):
        cover = self.session()
        self.look(cover)
        cover.hide(self.image)
        self.editor.dialog = True
        cover.restore()
        self.editor.dialog, self.editor.edges = False, True  # shown by the artist
        self.look(cover)
        self.assertFalse(cover.hidden())
        cover.hide(self.image)
        self.look(cover, 3)
        self.assertFalse(self.editor.edges)  # hidden for as long as the new results wait

    def test_photocraft_lost_right_after_hiding_it(self):
        run = self.editor.run
        for answered in (True, False):
            with self.subTest(answered=answered):
                cover = self.session()
                self.look(cover)

                def hide_and_go(command, answered=answered, **params):
                    run(command, **params)
                    self.editor.closed = True
                    if not answered:  # it did what it was asked, and was gone before it could say so
                        raise ControlError("lost the connection to PhotoCraft")

                self.editor.run = hide_and_go
                cover.hide(self.image)
                self.assertFalse(self.editor.edges)
                self.assertTrue(self.file.exists())
                self.editor.run, self.editor.closed = run, False
                self.look(self.session())
                self.assertTrue(self.editor.edges)

    def test_a_look_from_just_before_it_was_hidden(self):
        # Bring back hides the outline while no job runs. The watcher has just read "on", and comes with it meanwhile.
        cover = self.session()
        self.look(cover)
        before, run, watcher = self.editor.reply(), self.editor.run, []

        def switch(command, **params):
            run(command, **params)
            watcher.append(threading.Thread(target=cover.watch, args=(before,)))
            watcher[0].start()
            watcher[0].join(0.2)

        self.editor.run = switch
        self.assertTrue(cover.hide(self.image))
        watcher[0].join(5)
        self.assertFalse(watcher[0].is_alive())
        self.editor.run = run
        self.assertTrue(cover.hidden())  # that look was not the artist showing it again
        self.assertTrue(self.file.exists())
        self.look(cover, 3)
        self.assertFalse(self.editor.edges)
        cover.restore()
        self.assertTrue(self.editor.edges)

    def test_results_that_follow_a_refusal_at_once_are_not_covered(self):
        cover = self.session()
        self.look(cover)
        cover.hide(self.image)
        self.editor.fail = True
        cover.restore()  # Discard, and PhotoCraft refuses
        self.editor.fail = False
        cover.hide(self.image)  # Bring back, before the next look
        self.look(cover, 3)
        self.assertFalse(self.editor.edges)
        cover.restore()
        self.assertTrue(self.editor.edges)
        self.assertEqual(self.editor.ran, [uncover.EDGES, uncover.EDGES])
        self.assertFalse(self.file.exists())

    def test_a_refusal_is_said_once(self):
        cover = self.session()
        self.look(cover)
        cover.hide(self.image)
        self.editor.fail = True  # for a reason it does not give in a look
        cover.restore()
        self.look(cover, 4)  # tried again at each
        cover.log.info.assert_called_once()
        self.editor.fail = False
        self.look(cover)
        self.assertTrue(self.editor.edges)

    def test_a_refusal_to_hide_leaves_nothing_behind(self):
        cover = self.session()
        self.look(cover)
        self.editor.dialog = True
        cover.hide(self.image)
        self.assertTrue(self.editor.edges)
        self.editor.dialog = False
        self.look(cover, 3)
        self.assertTrue(self.editor.edges)
        self.assertEqual(self.editor.ran, [])
        self.assertFalse(cover.hidden() or self.file.exists())


class Rig(unittest.TestCase):
    """The whole Canvas bar with test_canvas_bar's stand-in editor."""

    def setUp(self):
        self.addCleanup(scale.set_scale, 1.0)
        fixture = self.fixture = canvas.CanvasTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.bar, self.ws, self.service, self.pc = fixture.bar, fixture.canvas, fixture.service, fixture.pc

    def tearDown(self):
        del self.bar, self.ws, self.service, self.pc, self.fixture


class NoOutline(Rig):
    """Repair 2: an outline that is off, and that Roodini did not hide, is said once, with a button that shows it."""

    def setUp(self):
        super().setUp()
        self.editor = Editor(edges=False)  # lost with an earlier PhotoCraft: no record is left
        self.cover = self.service.uncover = uncover.Uncover(self.editor, None)

    def tearDown(self):
        del self.editor, self.cover
        super().tearDown()

    def look(self, times=None):
        for _ in range(uncover.LOOKS if times is None else times):
            self.cover.watch(self.editor.reply())
        self.ws.sync()

    def line(self):
        """The words of the line on the tool in use, or None."""
        told = self.ws.told_here()
        return told["text"] if told else None

    def new_session(self):
        """Another start of Roodini with what bar.json keeps."""
        self.ws._outline_said, self.ws.told = False, None
        self.cover = self.service.uncover = uncover.Uncover(self.editor, None)

    def press_show_it(self):
        """The button, run as the Tk thread and the worker would."""
        shown = self.ws.said.line.buttons["outline"]
        self.assertEqual(shown["text"], "Show it")
        service = SimpleNamespace(_operation_lock=threading.Lock(), busy=lambda: False, layers=[], uncover=self.cover,
                                  client=self.editor)
        with patch.object(self.ws, "_editor") as editor:
            shown.invoke()
        ((action, key), _), = editor.call_args_list
        self.assertEqual(key, "doc")
        canvas_actions.run_editor(service, action, key, name="Lake.pcraft", wait=1.0)

    def test_it_is_said_on_the_line_under_the_tool_with_a_button(self):
        self.look(1)
        self.assertIsNone(self.line())  # one look may be older than Roodini's own switch
        self.look()
        self.assertEqual(self.line(), "PhotoCraft shows no outline around selections.")
        self.assertEqual(self.ws.said.line.text["text"], "PhotoCraft shows no outline around selections.")
        self.assertEqual(outcome.ACTIONS["outline"], "Show it")
        self.press_show_it()
        self.assertTrue(self.editor.edges)
        self.look(1)
        self.assertIsNone(self.line())
        self.assertIsNone(self.ws.said)
        self.assertEqual(self.editor.ran, [uncover.EDGES])

    def test_show_it_never_switches_it_off(self):
        self.look()
        self.editor.edges = True  # in PhotoCraft's menu, a moment before the click
        self.press_show_it()
        self.assertTrue(self.editor.edges)
        self.assertEqual(self.editor.ran, [])

    def test_show_it_says_when_photocraft_does_not(self):
        self.look()
        self.editor.run = lambda command, **_: self.editor.ran.append(command)  # replies, but changes nothing
        with self.assertRaisesRegex(ControlError, "Tick View > Show > Selection Edges"):
            self.press_show_it()

    def test_show_it_waits_for_results_to_be_kept_or_discarded(self):
        self.look()
        service = SimpleNamespace(_operation_lock=threading.Lock(), busy=lambda: False, layers=["result"],
                                  uncover=self.cover, client=self.editor)
        with self.assertRaisesRegex(RuntimeError, "Keep or discard"):
            canvas_actions.run_editor(service, "outline", "doc")
        self.assertEqual(self.editor.ran, [])

    def test_once_a_session(self):
        self.look()
        self.assertIsNotNone(self.line())
        self.ws.told = None  # a run took the line away
        self.look(6)
        self.assertIsNone(self.line())
        self.new_session()  # not closed by the artist: said again the next time
        self.look()
        self.assertIsNotNone(self.line())

    def test_closed_it_stays_away_until_the_outline_was_seen(self):
        self.look()
        self.ws.said.line.buttons["close"].invoke()
        self.assertIsNone(self.line())
        self.assertTrue(json.loads(self.bar.settings_file.read_text(encoding="utf-8"))[canvas_bar.OUTLINE_CLOSED])
        for _ in range(2):
            self.new_session()
            self.look(6)
            self.assertIsNone(self.line())
        self.editor.edges = True
        self.look(1)
        self.editor.edges = False  # on, and lost again
        self.look(6)
        self.assertIsNotNone(self.line())

    def test_not_after_roodinis_own_menu_switched_it_off(self):
        self.editor.edges = True
        self.look()
        self.editor.edges = False  # "Show or hide the selection outline"
        self.cover.user_toggled()
        self.look(6)
        self.assertIsNone(self.line())
        self.new_session()
        self.look(6)
        self.assertIsNone(self.line())

    def test_nothing_without_a_reason(self):
        for name, change in (("no selection", {"bounds": None}), ("the outline is on", {"edges": True}),
                             ("the field is missing", {"edges": None}),
                             ("all extras are off", {"extras": False})):
            with self.subTest(name):
                self.new_session()
                self.editor = Editor(edges=False)
                vars(self.editor).update(change)
                self.look(6)
                self.assertIsNone(self.line())
                self.assertIsNone(self.ws.told)
        self.new_session()
        self.cover.watch({"session": {"active": 1}, "document": {"hasSelection": True, "selectionBounds": [1, 2, 3, 4]},
                          "view": {}})
        self.look(0)
        self.assertFalse(self.cover.no_outline())

    def test_not_while_roodini_hides_it_for_results(self):
        self.editor.edges = True
        self.look(1)
        self.cover.hide(SimpleNamespace(index=1, name="Lake.pcraft"))
        self.assertFalse(self.editor.edges)
        self.look(6)
        self.assertIsNone(self.line())
        self.assertFalse(self.ws._outline_said)

    def test_not_while_results_wait_or_a_job_runs(self):
        canvas.CanvasTests._waiting_results(self)
        self.look(6)
        self.assertFalse(self.ws._outline_said)
        self.service.layers = []
        self.service.state.snapshot.return_value.update(state="idle", variations=[], spot=None)
        self.service.busy.return_value = True
        self.look(6)
        self.assertFalse(self.ws._outline_said)
        self.service.busy.return_value = False
        self.look(1)
        self.assertIsNotNone(self.line())

    def test_it_goes_when_a_redo_brings_results_back(self):
        # Show it is refused while results wait, and the x of the line on their card must not count for this one.
        canvas.CanvasTests._waiting_results(self)
        self.ws.sync()
        layers, state = self.service.layers, self.service.state.snapshot.return_value
        self.service.layers = []  # Undo in PhotoCraft
        state.update(variations=[])
        self.look()
        self.assertIsNotNone(self.line())
        self.service.layers = layers  # Redo
        state.update(variations=["Edit"])
        self.ws.sync()
        self.assertIsNone(self.ws.told)
        self.ws.main.refresh.__self__.close_line()
        self.assertFalse(self.bar.prefs.get(canvas_bar.OUTLINE_CLOSED))

    def test_show_it_without_a_picture_says_so(self):
        self.ws.navigate("generate")
        self.look()
        self.assertEqual(self.line(), canvas_bar.NO_OUTLINE)
        self.pc.update(document=None, documentKey="", selection=None)  # closed: the card and its line stay
        self.ws.sync()
        shown = next(b for b in inside(self.ws.main.body, tk.Button) if b["text"] == "Show it")
        with patch.object(self.ws, "notice") as notice, patch.object(canvas_actions, "run_editor") as run:
            shown.invoke()
        notice.assert_called_once_with(tips.NO_PICTURE)
        run.assert_not_called()

    def test_it_never_takes_the_place_of_another_line(self):
        self.ws.tell("Studio is not answering.", level="fail")
        self.look(6)
        self.assertEqual(self.line(), "Studio is not answering.")
        self.ws.dismiss()
        self.assertFalse(self.bar.prefs.get(canvas_bar.OUTLINE_CLOSED))  # another line was closed
        self.look(1)
        self.assertEqual(self.line(), canvas_bar.NO_OUTLINE)

    def test_a_card_says_it_too(self):
        self.ws.navigate("fill")
        self.look()
        self.assertEqual(self.line(), canvas_bar.NO_OUTLINE)
        words = [w["text"] for w in inside(self.ws.main.body, tk.Button)]
        self.assertIn("Show it", words)


def inside(root, kind):
    """Every widget of ``kind`` inside ``root``."""
    found = [w for w in root.winfo_children() if isinstance(w, kind)]
    for child in root.winfo_children():
        found += inside(child, kind)
    return found


def reply(active=1, rects=None, count=2, **changes):
    """A ui.inspect reply of PhotoCraft 0.24.6 with ``count`` open pictures (control/inspect.rs): ``rects`` names each
    canvas in the main window by its picture's place."""
    docs = [{"index": i, "name": f"{i}.png", "path": "", "width": 1000 + i, "height": 800, "revision": 1}
            for i in range(count)]
    found = {
        "session": {"active": active, "documents": docs},
        "document": {"name": f"{active}.png", "width": 1000 + active, "height": 800, "revision": 1,
                     "hasSelection": False, "activeLayer": 3, "layers": [], "history": ["Open"]},
        "views": [{"center": [500, 400], "doc_size": [1000 + i, 800], "zoom": 0.5 + i / 10, "rotation": 0.0}
                  for i in range(count)],
        "rects": {f"canvas.{active}": [42, 94, 1108, 876]} if rects is None else rects,
        "window": {"width": 1440, "height": 900, "pixelsPerPoint": 1.0},
        "view": {"flip_horizontal": False, "extras": True, "show": {"selection_edges": True}},
        "dialogs": [], "taskBar": {"visible": False, "rect": None},
    }
    found.update(changes)
    return found


def read(found):
    docs = found["session"]["documents"]
    return menu.view_of(found, docs[found["session"]["active"]], docs), menu.chrome_of(found)["canvas"]


class TheSecondPicture(unittest.TestCase):
    """Repair 3: PhotoCraft names each canvas by its picture's place, and leaves out those not in its window."""

    LEFT, RIGHT = [42, 94, 570, 876], [580, 94, 1108, 876]

    def test_whichever_tab_is_in_front_is_found(self):
        for active in range(3):
            with self.subTest(active=active):
                view, area = read(reply(active, count=3))
                self.assertEqual(view["document"], [active, f"{active}.png"])
                self.assertEqual((view["canvas"], view["zoom"]), ([42, 94, 1108, 876], 0.5 + active / 10))
                self.assertEqual(area, [42, 94, 1108, 876])

    def test_two_pictures_side_by_side(self):
        tiles = {"canvas.0": self.LEFT, "canvas.1": self.RIGHT}
        for active, box in ((0, self.LEFT), (1, self.RIGHT)):
            view, area = read(reply(active, tiles))
            self.assertEqual((view["canvas"], area), (box, box))

    def test_a_picture_in_a_window_of_its_own_is_never_taken_for_another(self):
        # Its canvas is not in the main window: clicks on the picture that is there would land on the wrong one. The
        # toolbars stay on the main window's canvas, as with the first picture docked in 0.51.
        for active, docked in ((1, 0), (0, 1)):
            with self.subTest(active=active):
                view, area = read(reply(active, {f"canvas.{docked}": self.LEFT}))
                self.assertIsNone(view)
                self.assertEqual(area, self.LEFT)
        view, area = read(reply(2, {"canvas.10": self.RIGHT, "canvas.9": self.LEFT}, count=11))
        self.assertIsNone(view)
        self.assertEqual(area, self.LEFT)  # the first of several
        self.assertEqual(read(reply(1, {})), (None, None))

    def test_nothing_behind_a_dialog_or_from_other_names(self):
        for rects in ({}, {"2841": self.LEFT, "taskBar": [1, 2, 3, 4]}, {"canvas.x": self.LEFT, "canvas.": self.LEFT},
                      {"canvas.1": None}, {"canvas.1": [5, 5, 5, 5]}, None):
            with self.subTest(rects=rects):
                found = reply(1)
                found["rects"] = rects
                self.assertIsNone(menu.chrome_of(found)["canvas"])
        self.assertIsNone(menu.chrome_of({"rects": {"canvas.x": self.LEFT}})["canvas"])

    def test_rotated_mirrored_or_not_fitted_is_refused_as_before(self):
        turned, waiting = reply(1), reply(1)
        turned["views"][1]["rotation"] = 15.0
        waiting["views"][1]["fit_pending"] = True
        mirrored = reply(1, view={"flip_horizontal": True})
        for found in (turned, waiting, mirrored):
            view, area = read(found)
            self.assertIsNone(view)
            self.assertEqual(area, [42, 94, 1108, 876])  # the toolbars need only the canvas

    def test_the_watcher_follows_a_change_of_tabs_and_clicks_land_on_the_picture(self):
        client, shown = Mock(), [reply(0)]
        client.call.side_effect = lambda method, **_: shown[0]
        watcher = menu.Watcher(client, Mock())
        watcher.poll()
        shown[0] = reply(1)
        watcher.poll()
        pc = watcher.snapshot()
        self.assertEqual((pc["document"]["index"], pc["view"]["document"]), (1, [1, "1.png"]))
        panel = SimpleNamespace(card=SimpleNamespace(closed=False), tool="click", source=object(), saving=False,
                                leaving=False, outdated=False, loading=False, following=False, picking=False,
                                key=pc["documentKey"])
        ws = SimpleNamespace(active=True, _refiner=panel,
                             bar=SimpleNamespace(tied=True, service=SimpleNamespace(layers=[])))
        with patch.object(canvas_pick.sys, "platform", "win32"):
            found = canvas_pick.ready(ws, pc)
        self.assertIsNotNone(found)  # Select's arrow works on the second picture
        client_area = (0, 0, 1440, 900)
        hit = canvas_pick.target(found[1], client_area, (1001, 800), (575, 485), (575, 485))
        self.assertEqual(hit[0], "click")
        self.assertAlmostEqual(hit[1][0], 500 / 1001)
        self.assertAlmostEqual(hit[1][1], 0.5)


class TheSecondPicturesToolbars(Rig):
    def test_the_toolbars_sit_on_its_canvas(self):
        self.pc["chrome"] = menu.chrome_of(reply(1, window={"width": 1920, "height": 1080, "pixelsPerPoint": 1.0},
                                                 rects={"canvas.1": [100, 120, 1500, 1000]}))
        self.ws.sync()
        for name, strip in self.ws.strips.items():
            with self.subTest(name=name):
                box = canvas_layout._box(strip.point, (strip.width, strip.height))
                self.assertTrue(box[0] >= 100 and box[1] >= 120 and box[2] <= 1500 and box[3] <= 1000, box)
        # At the lower edge, above the scroll bar, with room for the layer row that the first Keep brings (0.57).
        self.assertEqual(self.ws.strips["remove"].point[1] + canvas_layout.STAND, 1000 - 16 - canvas_layout.GAP)


class SwitchedOff(Rig):
    """Repair 4, last part: a switched-off control says what it is for, then why it is off now."""

    def test_the_first_view_without_a_selection(self):
        self.pc["selection"] = None
        for compact in (False, True):
            self.bar.prefs["canvasCompact"] = compact
            self.ws.sync()
            strip = self.ws.strips["remove"]
            x, y = (295, 30) if not compact else (225, 30)
            grow, remove = (event(*at) for at in (((405, 30), (590, 30)) if not compact else ((270, 30), (340, 70))))
            for at, about in ((event(x, y), hint("remove.less")), (grow, hint("remove.grow", pixels=self.ws.pixels)),
                              (remove, hint("remove.go"))):
                self.assertEqual(strip._tip(at), ui.tip_off(about, tips.NO_SELECTION))
                self.assertEqual(strip._hit(at)[1], tips.NO_SELECTION)
            self.assertEqual(strip._hit(remove), ("explain", tips.NO_SELECTION))  # a click still says only why

    def test_the_tools_while_they_are_off(self):
        """While a job runs or results wait the row is not there at all (0.57). Drawn off, as for a moment before that, each tool says what
        it is for and why it is off."""
        self.ws.sync()
        strip = self.ws.strips["operations"]
        strip.draw(replace(strip.state, locked=True, reason=tips.KEEP_FIRST))
        for action, _words, _icon, x, width in canvas_strip.TOOLBAR:
            at = event(x + width // 2, 27)
            card = action == "select" and not canvas_live.possible(self.bar)
            self.assertEqual((strip._tip(at), strip._tip(at).reason),
                             (hint("mode.select.card" if card else "mode." + action), tips.KEEP_FIRST))
            self.assertEqual(strip._hit(at), ("explain", tips.KEEP_FIRST))

    def test_on_again_the_reason_is_gone(self):
        self.pc["selection"] = None
        self.ws.sync()
        self.pc["selection"] = [120, 380, 300, 180]
        self.ws.sync()
        strip = self.ws.strips["remove"]
        self.assertEqual(strip._tip(event(295, 30)), hint("remove.less"))
        self.assertEqual(strip._tip(event(590, 30)), hint("remove.go"))  # nor what it said while it was off

    def test_the_count_with_a_method_that_makes_one_result(self):
        self.ws.navigate("generate")
        three = next(b for b in inside(self.ws.main.body, tk.Button) if b["text"] == "3")
        self.assertEqual((ui.tip_of(three), ui.tip_of(three).reason), (hint("card.count"), ""))
        with patch.object(self.bar, "single_result_edit", return_value=True):
            self.assertEqual((ui.tip_of(three), ui.tip_of(three).reason),
                             (hint("card.count"), "This model makes one result. Your number stays for other models."))

    def test_a_reason_that_says_the_same_is_said_once(self):
        self.assertEqual(ui.tip_off("Works on the layer.", "Works on the layer."), "Works on the layer.")
        self.assertEqual(ui.tip_off("", "Wait."), "Wait.")
        self.assertEqual(ui.tip_off("What it does.", ""), "What it does.")

    def test_the_controls_of_a_card(self):
        body = tk.Frame(self.bar.root)
        explain = Mock()
        off = cw.button(body, "Go", Mock())
        ui.tip(off, lambda _event: "Runs it.")
        cw.enable(off, False, tips.WAIT_JOB, explain)
        self.assertEqual(ui.tip_of(off, None), "Runs it.\n" + tips.WAIT_JOB)
        cw.enable(off, True)
        self.assertEqual(ui.tip_of(off, None), "Runs it.")
        plain = cw.button(body, "Overlay", Mock())  # its own words say what it is for
        cw.enable(plain, False, tips.NO_PICTURE)
        self.assertEqual(ui.tip_of(plain, None), tips.NO_PICTURE)


SCREEN = (-20000, -20000, -18000, -18800)  # a screen of 2000 x 1200, far from every real one


def overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


class HintRig(unittest.TestCase):
    """Withdrawn windows, with places on SCREEN, and a pointer that only the test moves. Tk maps no window here, so the
    rig answers for it which windows are on the screen (``windows``) and tells the controls where the pointer goes."""

    DELAY = 40

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.addCleanup(self.close)
        self.root.withdraw()
        self.start()

    def start(self):
        self.on = None  # the widget the pointer is on
        self.pointer = (0, 0)
        self.windows = set()  # the path names of the windows on the screen
        self.root.winfo_pointerxy = lambda: self.pointer

        def measured(name, wanted):
            real = getattr(tk.Misc, name)  # 1 for a packed widget that was never on a screen
            return lambda widget: real(widget) if real(widget) > 1 else getattr(widget, wanted)()

        for target, name, value in (
                (ui, "TIP_DELAY", self.DELAY), (ui, "TIP_LOOK", 20), (ui, "TIP_CAME", 0), (ui, "TIP_AWAY", 0.05),
                (ui, "screen_area", Mock(return_value=SCREEN)),
                (tk.Misc, "winfo_viewable", lambda widget: self.viewable(widget)),
                (tk.Misc, "winfo_width", measured("winfo_width", "winfo_reqwidth")),
                (tk.Misc, "winfo_height", measured("winfo_height", "winfo_reqheight"))):
            changed = patch.object(target, name, value, create=True)
            changed.start()
            self.addCleanup(changed.stop)
        self.tips = ui._tips(self.root)
        probe = self.card(10, 20, 300, 40)  # Windows, Linux and a Mac do: another Tk may wait until a window is shown
        placed = self.box(probe) == (SCREEN[0] + 10, SCREEN[1] + 20, SCREEN[0] + 310, SCREEN[1] + 60)
        probe.destroy()
        self.windows.clear()
        if not placed:
            self.skipTest("this Tk gives a window that was never shown no place")

    def no_timers(self):
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.tk.call("after", "cancel", job)  # its command goes with the widget that set it

    def close(self):
        self.no_timers()
        ui._cache.clear()
        ui.FONTS = None
        self.root.destroy()
        self.let_go()
        gc.collect()  # on Tk's own thread, as test_canvas_bar does

    def let_go(self):
        for name in ("root", "tips", "on", "window", "frame", "control"):
            vars(self).pop(name, None)

    def viewable(self, widget):
        window = widget.winfo_toplevel()  # raises for one that is destroyed, as Tk does
        while widget is not window:
            if not widget.winfo_manager():
                return 0
            widget = widget.master
        return int(str(window) in self.windows)

    # what is on the screen

    def card(self, x, y, width, height):
        """A window of Roodini's at ``x``, ``y`` of the made-up screen."""
        window = tk.Toplevel(self.root)
        window.withdraw()
        window.tk.call("wm", "overrideredirect", window._w, True)
        place = f"{width}x{height}+{SCREEN[0] + x}+{SCREEN[1] + y}"
        window.geometry(place)
        window.winfo_id()
        window.update_idletasks()
        window.geometry(place)  # once more: on Linux and on a Mac a window that is not shown takes it only once it exists
        self.put_on(window)
        return window

    def put_on(self, window):
        """``window`` and all in it exist for Tk, and are on the screen."""
        self.windows.add(str(window))
        waiting = [window]
        while waiting:
            widget = waiting.pop()
            widget.winfo_id()
            waiting += widget.winfo_children()
        self.root.update()

    def button(self, parent, x=0, y=0, width=80, height=30, text="What it does."):
        button = tk.Button(parent, text="Go")
        button.place(x=x, y=y, width=width, height=height)
        button.winfo_id()
        self.root.update()
        ui.tip(button, text)
        return button

    def field(self, words, placeholder="", hint="Describe the object to select."):
        field = cw.entry(self.window, words, width=30, placeholder=placeholder)
        field.pack_forget()
        field.place(x=10, y=10, width=300, height=34)
        cw.prompt_tip(field, hint)
        self.put_on(self.window)
        return field

    @staticmethod
    def box(widget):
        left, top = widget.winfo_rootx(), widget.winfo_rooty()
        return left, top, left + widget.winfo_width(), top + widget.winfo_height()

    def hint(self):
        """Where the tooltip lies on screen."""
        window = self.tips.window
        # Linux says 0, 0 until the window has been put there, which is a moment later.
        self.until(lambda: not window.geometry().endswith("+0+0"))
        x, y = map(int, re.fullmatch(r"\d+x\d+\+(-?\d+)\+(-?\d+)", window.geometry()).groups())
        return x, y, x + window.winfo_reqwidth(), y + window.winfo_reqheight()

    # the artist

    def move(self, widget, x=5, y=5, state=0):
        """The pointer moves to ``x``, ``y`` of ``widget``: Tk tells the one it leaves and the one it comes to."""
        self.pointer = widget.winfo_rootx() + x, widget.winfo_rooty() + y
        if self.on is not None and self.on is not widget:
            self.left()
        self.send(widget, "<Motion>" if self.on is widget else "<Enter>", x, y, state=state)
        self.on = widget

    def away(self):
        """The pointer leaves for a place without a tooltip."""
        self.pointer = SCREEN[2] - 2, SCREEN[3] - 2
        self.left()
        self.run_for(0.1)

    def left(self):
        old, self.on = self.on, None
        if old is not None and old.winfo_exists():
            self.send(old, "<Leave>", 0, 0)

    def send(self, widget, sequence, x=5, y=5, **more):
        widget.event_generate(sequence, x=x, y=y, rootx=self.pointer[0], rooty=self.pointer[1], **more)

    def press(self, widget, x=5, y=5, button=1):
        self.send(widget, f"<ButtonPress-{button}>", x, y)
        self.root.update()

    def release(self, widget, x=5, y=5, button=1):
        self.send(widget, f"<ButtonRelease-{button}>", x, y, state=0x80 << button)
        self.root.update()

    # what comes of it

    def run_for(self, seconds, always=lambda: None):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.root.update()
            always()
            time.sleep(0.005)

    def until(self, found, seconds=5):
        end = time.monotonic() + seconds
        while not found() and time.monotonic() < end:
            self.root.update()
            time.sleep(0.005)

    def shown(self):
        """The words of the tooltip that comes once the pointer has rested."""
        self.until(lambda: self.tips.window is not None)
        self.assertIsNotNone(self.tips.window, "no tooltip came")
        self.root.update()
        return "\n".join(label["text"] for label in inside(self.tips.window, tk.Label) if label["text"])

    def none_comes(self):
        """No tooltip at any moment, not even one that goes again at once."""
        self.run_for(self.DELAY / 1000 * 5, lambda: self.assertIsNone(self.tips.window))

    def soon_gone(self):
        self.until(lambda: self.tips.window is None)
        self.assertIsNone(self.tips.window)


class AHintGoesWhenItsControlIsUsed(HintRig):
    """Repair 4 (TOOLTIPS-1): a press or a key answers the question the tooltip was for."""

    def setUp(self):
        super().setUp()
        self.window = self.card(400, 600, 600, 100)

    def check_a_press(self, widget, button=1):
        self.move(widget)
        self.assertTrue(self.shown())
        self.press(widget, button=button)
        self.assertIsNone(self.tips.window)
        self.release(widget, button=button)
        self.none_comes()
        self.move(widget, 12, 9)  # still on the control
        self.none_comes()
        self.away()
        self.move(widget)  # back again, and rested
        self.assertTrue(self.shown())
        self.away()

    def test_controls_with_a_press_binding_of_their_own(self):
        # Tk runs only the most specific binding of a widget: the drawn toolbars, thumbnails, Joey and Hold for original
        # bind the left button themselves, before or after the tooltip.
        for order in ("before", "after"):
            for answer in (None, "break"):
                with self.subTest(order=order, answer=answer):
                    drawn = tk.Canvas(self.window)
                    drawn.place(x=0, y=0, width=90, height=40)
                    if order == "before":
                        drawn.bind("<ButtonPress-1>", lambda _event, answer=answer: answer)
                    ui.tip(drawn, "Edit")
                    if order == "after":
                        drawn.bind("<ButtonPress-1>", lambda _event, answer=answer: answer)
                    self.put_on(self.window)
                    self.check_a_press(drawn)
                    drawn.destroy()

    def test_any_mouse_button(self):
        self.check_a_press(self.button(self.window), button=3)

    def test_a_press_before_it_shows(self):
        button = tk.Canvas(self.window)
        button.place(x=0, y=0, width=90, height=40)
        button.bind("<ButtonPress-1>", lambda _event: None)
        ui.tip(button, "Edit")
        self.put_on(self.window)
        self.move(button)
        self.press(button)
        self.release(button)
        self.none_comes()

    def test_an_empty_field_with_grey_example_text(self):
        words = tk.StringVar(self.root)
        field = self.field(words, "For example: the red cup")
        example = field.placeholder
        self.assertEqual(example.winfo_manager(), "place")
        self.move(example, 20, 8)
        self.assertEqual(self.shown(), "Describe the object to select.")
        self.press(example, 20, 8)
        self.release(example, 20, 8)
        self.assertIsNone(self.tips.window)
        words.set("a")  # the example goes, and the pointer is on the field itself
        self.assertEqual(example.winfo_manager(), "")
        self.left()
        self.move(field, 40, 12)
        self.none_comes()
        self.move(field, 90, 12)
        self.none_comes()
        self.away()
        self.move(field, 40, 12)
        self.shown()

    def test_using_it_by_key(self):
        # Tk gives the keys only to a window on the screen, so the key is handed on here. That it comes first, before a
        # "break" of the field's own, is up to the bind tags.
        words = tk.StringVar(self.root, "a cup")
        field, other = self.field(words), self.button(self.window, x=400)
        self.assertEqual(field.bindtags()[0], ui.TIP_TAG)
        self.assertIn("<Key>", self.root.bind_class(ui.TIP_TAG))
        key = SimpleNamespace(widget=field)
        self.move(field, 20, 10)
        self.shown()
        self.tips._key(key)
        self.assertIsNone(self.tips.window)
        self.move(field, 60, 10)
        self.none_comes()
        self.away()
        self.move(field, 20, 10)
        self.shown()
        self.move(other)
        self.shown()
        self.tips._key(key)  # typed in the field while the pointer rests on another control
        self.run_for(0.1)
        self.assertIsNotNone(self.tips.window)

    def test_a_control_built_anew_under_the_pointer(self):
        # A click on a thumbnail destroys all of them and draws them again, with other words.
        made = []

        def build(words):
            for old in made:
                old.destroy()
            thumb = tk.Canvas(self.window)
            thumb.place(x=20 + len(made), y=10, width=100, height=80)
            thumb.bind("<Button-1>", lambda _event: build("Result 2, shown"))
            ui.tip(thumb, words)
            made[:] = [thumb]
            self.put_on(self.window)

        build("Result 2")
        first = made[0]
        self.move(first, 50, 40)
        self.assertEqual(self.shown(), "Result 2")
        self.send(first, "<ButtonPress-1>", 50, 40)
        self.assertIsNot(made[0], first)
        self.on = None  # Tk says nothing of a widget that is gone
        self.move(made[0], 50, 40)
        self.none_comes()
        self.move(made[0], 70, 50)
        self.none_comes()
        self.away()
        self.move(made[0], 50, 40)
        self.assertEqual(self.shown(), "Result 2, shown")

    def test_a_pointer_on_no_screen_has_not_moved_away(self):
        """Windows showed another desktop for a moment, and told of a pointer at (-3, 0). Then it was where he had pressed, and the hint came."""
        find = self.button(self.window)
        self.move(find)
        self.press(find)
        self.release(find)
        at, self.pointer = self.pointer, (-3, 0)
        self.left()
        self.run_for(0.1)
        self.pointer = at
        self.move(find)
        self.none_comes()
        with patch.object(ui, "TIP_AWAY", 5):  # nor one that has slipped off it for a moment
            other = self.button(self.window, x=300, text="Something else.")
            self.move(other)
            self.root.update()
            self.move(find)
            self.none_comes()
        self.away()
        self.move(find)
        self.assertEqual(self.shown(), "What it does.")

    def test_another_control_that_comes_under_the_pointer_after_a_press(self):
        """After Find the whole bar was another one, and the hint of Remove it lay over the mast that he wanted to look at."""
        find = self.button(self.window, x=60, width=40, text="Searches.")
        self.move(find, 20, 10)
        self.press(find, 20, 10)
        self.release(find, 20, 10)
        find.destroy()
        self.on = None  # Tk says nothing of a widget that is gone
        remove = self.button(self.window, x=0, width=130, text="Takes it out.")
        self.move(remove, 80, 10)
        self.none_comes()
        self.move(remove, 110, 12)  # beside the place where Find was, and still on this one
        self.none_comes()
        self.away()
        self.move(remove, 80, 10)
        self.assertEqual(self.shown(), "Takes it out.")

    def test_a_control_that_is_gone_is_let_go_at_once(self):
        # A reference cycle would keep a thumbnail's picture until the garbage collector runs, on whatever thread.
        thumb = tk.Canvas(self.window)
        thumb.place(x=0, y=0, width=100, height=80)
        ui.tip(thumb, "Result 2")
        self.put_on(self.window)
        self.move(thumb)
        self.shown()
        self.press(thumb)
        self.release(thumb)
        self.away()
        seen = weakref.ref(thumb)
        gc.disable()
        try:
            thumb.destroy()
            del thumb
            self.assertIsNone(seen())
        finally:
            gc.enable()

    def test_a_release_that_never_comes(self):
        # The control went with the press, or another program took the mouse: nothing goes on ticking for it.
        button, other = self.button(self.window), self.button(self.window, x=400)
        self.move(button)
        self.press(button)
        button.destroy()
        self.on, self.pointer = None, (0, 0)
        self.until(lambda: self.tips._looks is None, 1)
        self.assertIsNone(self.tips._looks)
        self.move(other)
        self.shown()

    def test_a_long_press_on_a_control_that_then_goes(self):
        # Tk says nothing of a pointer that leaves the place of a control that is gone.
        button = self.button(self.window)
        self.move(button)
        self.press(button)
        self.run_for(0.1)
        self.release(button)
        button.destroy()
        self.on, self.pointer = None, (SCREEN[2] - 2, SCREEN[3] - 2)
        self.run_for(0.1)
        self.move(self.button(self.window))  # another one there, and the pointer comes back
        self.shown()

    def test_a_new_card_under_a_resting_pointer(self):
        # Run edit, the mouse left where it is: the running job's card brings its prompt box to that very place.
        run = self.button(self.window, x=100, y=40)
        self.move(run)
        self.shown()
        self.press(run)
        self.release(run)
        self.window.destroy()
        self.on = None
        progress = self.card(380, 560, 640, 160)
        prompt = self.button(progress, x=100, y=60, width=300, height=60, text="Write your next prompt.")
        inside_it = self.pointer[0] - prompt.winfo_rootx(), self.pointer[1] - prompt.winfo_rooty()
        self.assertTrue(0 < inside_it[0] < 300 and 0 < inside_it[1] < 60)
        self.send(prompt, "<Enter>", *inside_it)
        self.none_comes()
        progress.destroy()
        self.none_comes()

    def test_the_next_control_of_a_drawn_bar_has_its_own(self):
        strip = tk.Canvas(self.window)
        strip.place(x=0, y=0, width=400, height=50)
        strip.bind("<ButtonPress-1>", lambda _event: None)
        parts = {"Edit": (0, 0, 100, 50), "Expand": (100, 0, 100, 50)}

        def part(x, y):
            return next((box for box in parts.values() if box[0] <= x < box[0] + box[2] and 0 <= y < 50), None)

        def words(event):
            return next((name for name, box in parts.items() if box == part(event.x, event.y)), "Drag to position.")

        ui.tip(strip, words)
        strip.tip_area = part
        self.put_on(self.window)
        self.move(strip, 20, 20)
        self.assertEqual(self.shown(), "Edit")
        self.press(strip, 20, 20)
        self.release(strip, 20, 20)
        self.move(strip, 60, 20)
        self.none_comes()
        self.move(strip, 130, 20)  # pressed Edit, and now on Expand
        self.assertEqual(self.shown(), "Expand")
        self.move(strip, 300, 20)
        self.assertEqual(self.shown(), "Drag to position.")
        self.press(strip, 300, 20)
        self.release(strip, 300, 20)
        self.move(strip, 250, 20)
        self.none_comes()  # all of the background is one
        self.move(strip, 60, 20)
        self.assertEqual(self.shown(), "Edit")


class AWindowThatComesToThePointer(HintRig):
    """Found live on 0.52's draft: Bring back has no hint of its own, so its press was not remembered; the tools' row
    then moved under the resting pointer and said "Hide Roodini controls"."""

    def setUp(self):
        super().setUp()
        here = patch.object(ui, "TIP_CAME", 60)
        here.start()
        self.addCleanup(here.stop)
        self.window = self.card(400, 600, 600, 100)
        self.control = self.button(self.window, 10, 10)

    def comes(self, how="<Configure>"):
        """The window came onto the screen, or moved, just now."""
        self.tips._came.clear()
        self.window.event_generate(how)
        self.root.update()
        self.assertIn(str(self.window), self.tips._came)

    def test_a_pointer_that_rests_gets_no_hint(self):
        for how in ("<Configure>", "<Map>"):
            with self.subTest(how):
                self.comes(how)
                self.move(self.control)  # Tk tells the control so: the pointer itself did not move
                self.none_comes()
                self.move(self.control, 7, 6)  # a hand that rests is never quite still
                self.none_comes()
                self.away()

    def test_it_comes_once_the_pointer_has_moved(self):
        self.comes()
        self.move(self.control)
        self.none_comes()
        self.move(self.control, 30, 12)
        self.assertEqual(self.shown(), "What it does.")
        self.away()

    def test_going_to_a_new_window_shows_its_hint(self):
        self.comes()
        self.move(self.control, 1, 14)  # over its edge
        for x in (12, 26, 40):
            self.move(self.control, x, 14)
        self.assertEqual(self.shown(), "What it does.")
        self.away()

    def test_a_window_that_stood_there_shows_it_at_once(self):
        self.comes()
        self.tips._came = {name: at - 61 for name, at in self.tips._came.items()}
        self.move(self.control)
        self.assertEqual(self.shown(), "What it does.")
        self.away()

    def test_nor_does_one_that_came_while_somebody_else_had_the_screen(self):
        """Five of eight novices saw a large hint lie on their result, with the mouse untouched."""
        spot = 20, 14
        for seen in (True, False):  # Windows does not tell where the pointer lies while another desktop is in front
            with self.subTest(seen=seen):
                self.pointer = self.control.winfo_rootx() + spot[0], self.control.winfo_rooty() + spot[1]
                self.tips.seen()
                with patch.object(self.tips, "_nowhere", return_value=not seen):
                    if not seen:
                        self.pointer = 1184438080, 619
                    self.comes("<Map>")
                self.tips._came = {name: at - 61 for name, at in self.tips._came.items()}  # a minute ago
                self.move(self.control, *spot)
                self.none_comes()
                self.move(self.control, 40, 14)
                self.assertEqual(self.shown(), "What it does.")
                self.away()

    def test_nothing_is_kept_of_a_window_that_is_gone(self):
        self.comes()
        name = str(self.window)
        self.window.destroy()
        self.root.update()
        self.assertNotIn(name, self.tips._came)
        self.assertNotIn(name, self.tips._lay)


class AHintGoesWithItsControl(HintRig):
    """Repair 4 (TOOLTIPS-7): not without its control, not while a mouse button is held."""

    WAYS = (("destroyed", lambda self: self.control.destroy()),
            ("taken off its card", lambda self: self.control.place_forget()),
            ("its row taken off", lambda self: self.frame.place_forget()),
            ("its card closed", lambda self: self.window.destroy()),
            ("Roodini hidden", lambda self: self.windows.clear()))

    def setUp(self):
        super().setUp()
        self.build()

    def build(self):
        """A card with a row, and a control in it."""
        self.window = self.card(400, 600, 600, 100)
        self.frame = tk.Frame(self.window)
        self.frame.place(x=0, y=0, width=300, height=100)
        self.control = self.button(self.frame)

    def again(self):
        """The same card anew, with the pointer somewhere else."""
        self.on, self.pointer = None, (0, 0)
        self.window.destroy()
        self.run_for(0.05)
        self.tips.hide()
        self.build()

    def test_one_that_shows(self):
        for name, go in self.WAYS:
            with self.subTest(name):
                self.move(self.control)
                self.shown()
                go(self)
                self.soon_gone()
                self.none_comes()
            self.again()

    def test_one_that_is_waited_for(self):
        for name, go in self.WAYS:
            with self.subTest(name):
                self.move(self.control)
                go(self)
                self.none_comes()
            self.again()

    def test_what_tk_tells_takes_it_away_at_once(self):
        for name, widget in (("the control", lambda: self.control), ("its window", lambda: self.window)):
            with self.subTest(name):
                self.move(self.control)
                self.shown()
                widget().event_generate("<Unmap>")
                self.assertIsNone(self.tips.window)
            self.again()
        self.move(self.control)
        self.shown()
        self.window.destroy()
        self.assertIsNone(self.tips.window)

    def test_another_control_that_goes_leaves_it(self):
        other = self.button(self.window, x=400)
        self.move(self.control)
        self.shown()
        other.destroy()
        self.run_for(0.1)
        self.assertIsNotNone(self.tips.window)

    def test_a_card_that_closes_but_stays_for_a_moment(self):
        self.move(self.control)
        self.shown()
        ui.hide_tip(self.window)
        self.assertIsNone(self.tips.window)

    def test_while_a_button_is_held(self):
        self.move(self.control)
        self.shown()
        for step in range(6):  # a drag that began elsewhere
            self.move(self.control, 8 + 5 * step, 8, state=0x100)
            self.assertIsNone(self.tips.window)
            self.run_for(0.03)
        self.none_comes()
        self.move(self.control, 20, 20)  # let go
        self.shown()

    def test_a_bar_that_is_dragged_stays_quiet(self):
        bar = self.button(self.window, x=0, y=0, width=600, height=100, text="Drag to position.")
        self.move(bar, 10, 40)
        self.shown()
        self.press(bar, 10, 40)
        for step in range(1, 6):
            # The pointer is ahead of the bar until the bar has followed.
            self.pointer = self.pointer[0] + 700, self.pointer[1]
            self.send(bar, "<Motion>", 10, 40, state=0x100)
            self.send(bar, "<Leave>", 710, 40, state=0x100)
            self.run_for(0.05)
            self.window.geometry(f"+{SCREEN[0] + 400 + 700 * step}+{SCREEN[1] + 600}")
            self.root.update()
        self.release(bar, 10, 40)
        self.none_comes()
        self.move(bar, 14, 42)
        self.none_comes()
        self.away()
        self.move(bar, 10, 40)
        self.shown()


class TheDelayCountsFromRest(HintRig):
    """Repair 4 (the first of the missed ones): a tooltip never comes up while the pointer still moves."""

    DELAY = 400

    def test_moving_starts_it_again(self):
        window = self.card(300, 600, 900, 60)
        wide = self.button(window, width=900, height=60)
        for _try in range(4):  # a busy computer may stop the test between two moves for longer than the delay
            self.move(wide, 5, 20)
            began = last = time.monotonic()
            longest, seen, x = 0.0, False, 5
            while last - began < 3 * self.DELAY / 1000:
                self.run_for(0.02)
                x = min(x + 9, 890)
                self.move(wide, x, 20 + x % 2 * 9)
                seen = seen or self.tips.window is not None
                now = time.monotonic()
                longest, last = max(longest, now - last), now
            if longest < 0.7 * self.DELAY / 1000:
                self.assertFalse(seen)
                break
            self.away()
        else:
            self.skipTest("this computer is too busy to tell")
        self.shown()  # rested at last

    def test_a_few_pixels_are_rest(self):
        button = self.button(self.card(300, 600, 300, 60), width=300, height=60)
        self.move(button, 50, 20)
        waiting = self.tips._timer
        for x, y in ((51, 20), (53, 22), (50, 17), (54, 24)):
            self.move(button, x, y)
            self.assertEqual(self.tips._timer, waiting)
        self.move(button, 56, 20)
        self.assertNotEqual(self.tips._timer, waiting)
        waiting = self.tips._timer
        for x in (58, 60):  # slow, but going on
            self.move(button, x, 20)
            self.assertEqual(self.tips._timer, waiting)
        self.move(button, 62, 20)
        self.assertNotEqual(self.tips._timer, waiting)

    def test_one_that_shows_stays_while_the_pointer_moves_on_its_control(self):
        button = self.button(self.card(300, 600, 300, 60), width=300, height=60)
        self.move(button, 50, 20)
        self.shown()
        shown = self.tips.window
        self.move(button, 250, 40)
        self.assertIs(self.tips.window, shown)


class TheRowsOfAnOpenList(HintRig):
    """The single panel's dropdowns place the tooltip of a row themselves, beside the list."""

    def setUp(self):
        super().setUp()
        grab = patch.object(ui.Popdown, "_grab")  # it takes the keyboard
        grab.start()
        self.addCleanup(grab.stop)
        self.open_at(400)

    def open_at(self, x):
        self.window = self.card(x, 300, 300, 60)
        select = ui.Select(self.window, 200)
        select.set_values(["RORem", "LaMa"])
        select.set_tips("The method.", {"RORem": "best rated", "LaMa": "fast"}.get)
        select.place(x=10, y=10)
        self.put_on(self.window)
        self.rows = select.popdown = ui.Popdown(select)
        self.put_on(self.rows)

    def let_go(self):
        vars(self).pop("rows", None)
        super().let_go()

    def test_a_row_reached_by_key(self):
        self.pointer = (0, 0)  # wherever the mouse is
        for row, words in ((0, "best rated"), (1, "fast")):
            self.rows._set_hover(row)  # Down
            self.assertIsNone(self.tips.window)
            self.assertEqual(self.shown(), words)
            self.run_for(0.15)  # looked at a few times
            self.assertIsNotNone(self.tips.window)
            self.assertFalse(overlap(self.hint(), self.box(self.rows)))
        self.rows.select.close()
        self.soon_gone()

    def test_a_row_under_the_pointer(self):
        rows = self.rows.canvas
        self.on = rows
        self.move(rows, 20, 15)
        self.assertEqual(self.shown(), "best rated")
        self.press(rows, 20, 15)
        self.assertIsNone(self.tips.window)
        self.move(rows, 20, 17, state=0x100)
        self.none_comes()
        self.move(rows, 20, 45)
        self.assertEqual(self.shown(), "fast")
        self.windows.discard(str(self.rows))
        self.soon_gone()

    def test_a_list_at_the_edge_of_its_screen(self):
        edge = SCREEN[0] + 1000  # where the next screen begins
        ui.screen_area.return_value = (*SCREEN[:2], edge, SCREEN[3])
        self.open_at(780)
        self.on = self.rows.canvas
        self.move(self.rows.canvas, 20, 15)
        self.assertEqual(self.shown(), "best rated")
        hint, rows = self.hint(), self.box(self.rows)
        self.assertLess(edge - rows[2], hint[2] - hint[0])  # no room for it at the right on this screen
        self.assertEqual(hint[2], rows[0] - 6)

    def test_moving_on_a_row_starts_the_wait_again(self):
        rows = self.rows.canvas
        self.on = rows
        self.move(rows, 20, 15)
        waiting = self.tips._timer
        self.move(rows, 22, 15)
        self.assertEqual(self.tips._timer, waiting)
        self.move(rows, 40, 15)
        self.assertNotEqual(self.tips._timer, waiting)


class WhereAHintGoes(HintRig):
    """Repair 4 (TOOLTIPS-6, 13): off the bar or card of its control, on the control's screen."""

    LONG = "Also remove the object's own shadow and reflection, and the shaded edge the selection stops short of. " * 2

    def place(self, x, y, width, height, at=(20, 20), size=(80, 30), text=LONG):
        """(the card, the control, the tooltip) as boxes on screen, for a control at ``at`` of a card."""
        window = self.card(x, y, width, height)
        control = self.button(window, *at, *size, text=text)
        self.move(control)
        self.shown()
        card, there, hint = self.box(window), self.box(control), self.hint()
        self.away()
        window.destroy()
        self.root.update()
        self.assertTrue(SCREEN[0] <= hint[0] and SCREEN[1] <= hint[1] and hint[2] <= SCREEN[2]
                        and hint[3] <= SCREEN[3], hint)
        return card, there, hint

    def test_above_the_whole_bar(self):
        card, control, hint = self.place(500, 1000, 600, 116, at=(20, 72))
        self.assertEqual(hint[3], card[1] - ui.TIP_GAP)
        self.assertEqual(hint[0], control[0])

    def test_below_a_bar_at_the_top_of_the_screen(self):
        card, _control, hint = self.place(500, 10, 600, 116)
        self.assertEqual(hint[1], card[3] + ui.TIP_GAP)

    def test_beside_a_card_as_tall_as_the_screen(self):
        for x, across, side in ((1500, 20, "left"), (20, 320, "right")):
            with self.subTest(side):
                card, control, hint = self.place(x, 5, 420, 1190, at=(across, 700))
                self.assertFalse(overlap(card, hint))
                self.assertEqual(hint[2] if side == "left" else hint[0],
                                 card[0] - ui.TIP_GAP if side == "left" else card[2] + ui.TIP_GAP)
                self.assertEqual(hint[1], control[1])

    def test_deep_in_a_tall_card_it_stays_near(self):
        # Manage models: above and below it there is room, but too far from the middle row to be seen.
        card, control, hint = self.place(1400, 100, 520, 1000, at=(20, 500), text="Download it.")
        self.assertFalse(overlap(card, hint))
        self.assertEqual((hint[1], hint[2]), (control[1], card[0] - ui.TIP_GAP))
        card, _control, hint = self.place(1400, 100, 520, 1000, at=(20, 60), text="Download it.")
        self.assertEqual(hint[3], card[1] - ui.TIP_GAP)
        card, _control, hint = self.place(1400, 100, 520, 1000, at=(20, 900), text="Download it.")
        self.assertEqual(hint[1], card[3] + ui.TIP_GAP)

    def test_deep_in_a_large_card_at_the_edge_of_the_screen(self):
        # Manage models again, a button at the right end of a row: beside the card there is room only at its far side.
        for across, on_the_card in ((20, False), (280, False), (440, True)):
            with self.subTest(across=across):
                card, control, hint = self.place(1470, 100, 520, 1000, at=(across, 500), text="Download it.")
                self.assertEqual(overlap(card, hint), on_the_card)
                self.assertEqual(hint[1], control[3] + ui.TIP_GAP if on_the_card else control[1])
        # And one on the last row of a card that ends where the screen does.
        card, control, hint = self.place(1470, 5, 520, 1190, at=(440, 1150), text="Download it.")
        self.assertEqual(hint[3], control[1] - ui.TIP_GAP)

    def test_the_one_bar_stays_free_however_far(self):
        # The tools' rows and Expand's card make one bar: its lowest row is a little too far from the bar's edge.
        top = SCREEN[1] + 800
        self.root._roodini_tip_zone = lambda _window: (SCREEN[0] + 100, top, SCREEN[0] + 1500, SCREEN[1] + 1190)
        _card, control, hint = self.place(100, 890, 1400, 300, at=(700, 250), text="Expand it.")
        self.assertEqual(hint[3], top - ui.TIP_GAP)
        self.assertGreater(control[1] - hint[3], ui.TIP_REACH)

    def test_with_no_room_around_the_card_the_controls_own_row_stays_free(self):
        for y in (600, 5):
            _card, control, hint = self.place(5, 5, 1990, 1190, at=(900, y))
            self.assertFalse(overlap(control, hint))
            self.assertEqual(min(abs(control[1] - hint[3]), abs(hint[1] - control[3])), ui.TIP_GAP)

    def test_a_wide_control_has_it_near_the_pointer(self):
        window = self.card(200, 900, 900, 80)
        wide = self.button(window, 0, 0, 900, 80, text=self.LONG)
        self.move(wide, 700, 40)
        self.shown()
        hint = self.hint()
        self.assertTrue(hint[0] <= self.pointer[0] <= hint[2], hint)
        self.assertLessEqual(hint[2], self.box(window)[2])

    def test_the_right_edge_of_the_screen(self):
        card, _control, hint = self.place(1880, 700, 100, 60, at=(10, 10))
        self.assertEqual(hint[2], SCREEN[2])
        self.assertFalse(overlap(card, hint))

    def test_two_screens_of_different_height(self):
        # The shorter one at the left: its lower edge is 300 px above the other's.
        left = (SCREEN[0], SCREEN[1], SCREEN[0] + 1000, SCREEN[1] + 900)
        right = (SCREEN[0] + 1000, SCREEN[1], SCREEN[2], SCREEN[3])
        ui.screen_area.side_effect = lambda box: left if box[0] < left[2] else right
        for x, y, screen in ((880, 10, left), (900, 820, left), (1010, 10, right)):
            with self.subTest(x=x, y=y):
                card, _control, hint = self.place(x, y, 95, 70, at=(10, 10))
                self.assertTrue(screen[0] <= hint[0] and hint[2] <= screen[2] and screen[1] <= hint[1]
                                and hint[3] <= screen[3], (hint, screen))
                self.assertFalse(overlap(card, hint))

    def test_a_bar_that_is_not_where_roodini_put_it(self):
        # Some window managers of Linux place windows themselves. The tooltip goes by the window, not by the plan.
        window = self.card(400, 600, 600, 100)
        self.move(self.button(window))
        card = self.box(window)
        self.root._roodini_tip_zone = lambda _window: (card[0] + 900, card[1] - 500, card[2] + 900, card[3] - 500)
        self.shown()
        self.assertEqual(self.hint()[3], card[1] - ui.TIP_GAP)

    def test_a_card_with_a_title_bar(self):
        # macOS puts one on every card: the card then reaches further down than its own measures say.
        window = self.card(400, 30, 600, 100)
        self.move(self.button(window))
        card = self.box(window)
        self.root._roodini_tip_zone = lambda _window: (card[0], card[1] - 28, card[2], card[3] - 28)
        self.shown()
        self.assertEqual(self.hint()[1], card[3] + ui.TIP_GAP)

    def test_where_tk_cannot_tell_screens_apart(self):
        ui.screen_area.return_value = None
        window = self.card(300, 600, 300, 60)  # beyond the edge of all that Tk knows of
        self.move(self.button(window, width=300, height=60), 10, 10)
        self.shown()
        hint, card = self.hint(), self.box(window)
        self.assertFalse(overlap(card, hint))
        self.assertLess(abs(hint[0] - card[0]), 400)  # next to its control, not at the edge of another screen

    def test_every_place_on_every_card(self):
        """No tooltip leaves the screen or lies on its control, and none lies on its card while there is room near the
        pointer. On a card that stands by itself none lies far away either."""
        rnd = random.Random(52)
        width, height = 318, 74
        for turn in range(3000):
            screen = (0, 0, rnd.randint(700, 3000), rnd.randint(500, 1600))
            w, h = rnd.randint(40, screen[2]), rnd.randint(40, screen[3])
            left, top = rnd.randint(0, screen[2] - w), rnd.randint(0, screen[3] - h)
            part = rnd.randint(16, w), rnd.randint(16, min(h, 200))
            at = left + rnd.randint(0, w - part[0]), top + rnd.randint(0, h - part[1])
            card, control = (left, top, left + w, top + h), (*at, at[0] + part[0], at[1] + part[1])
            bar = turn % 3 == 0  # the card is one of several that make a bar: its own window is only a part of that
            stub = SimpleNamespace(root=SimpleNamespace(), owner=fake(control, fake(control if bar else card)), _kept=card, _keyed=False,
                                   _at=(at[0] + rnd.randrange(part[0]), at[1] + rnd.randrange(part[1])),
                                   _screen=lambda _box, screen=screen: screen)
            x, y = ui.Tips._clear_of(stub, width, height)
            hint = x, y, x + width, y + height
            self.assertTrue(x >= 0 and y >= 0 and hint[2] <= screen[2] and hint[3] <= screen[3], (turn, hint, screen))
            gap = ui.TIP_GAP
            if card[1] >= height + gap and stub._at[1] - card[1] + gap <= ui.TIP_REACH:
                self.assertEqual(hint[3], card[1] - gap, turn)  # above comes first
            # The room off the card on each side, and how far a tooltip there would be from the pointer.
            off = [way + gap for room, way in (
                (card[1] - height, stub._at[1] - card[1]), (screen[3] - card[3] - height, card[3] - stub._at[1]),
                (card[0] - width, stub._at[0] - card[0]), (screen[2] - card[2] - width, card[2] - stub._at[0]))
                if room >= gap]
            if off and (min(off) <= ui.TIP_REACH or (bar and card != control)):
                self.assertFalse(overlap(hint, card), (turn, hint, card))
            elif max(control[1], screen[3] - control[3]) >= height + gap:
                self.assertFalse(overlap(hint, control), (turn, hint, control))
                self.assertLessEqual(ui._away(stub._at, (x, y), width, height), part[1] + gap, turn)
            else:  # the control fills the height of the screen
                self.assertTrue(not off or not overlap(hint, card), (turn, hint, card))


def fake(box, window=None):
    """A widget that fills ``box`` (left, top, right, bottom) of the screen, in ``window``."""
    made = SimpleNamespace(winfo_rootx=lambda: box[0], winfo_rooty=lambda: box[1],
                           winfo_width=lambda: box[2] - box[0], winfo_height=lambda: box[3] - box[1])
    made.winfo_toplevel = lambda: window or made
    return made


@unittest.skipUnless(sys.platform == "win32", "only Windows tells its screens apart")
class TheRealScreens(unittest.TestCase):
    def test_the_working_area_of_this_computer(self):
        area = ui.screen_area((10, 10, 50, 50))
        self.assertTrue(area[2] - area[0] > 200 and area[3] - area[1] > 200, area)
        self.assertEqual(canvas_bar.work_area((area[0] - 50, area[1] + 5, area[2] - 5, area[3] + 90)),
                         (area[0], area[1] + 5, area[2] - 5, area[3]))

    def test_without_an_answer_nothing_is_cut(self):
        with patch.object(ui, "screen_area", return_value=None):
            self.assertEqual(canvas_bar.work_area((-50, 5, 100, 90)), (-50, 5, 100, 90))


class HintsOnTheBar(HintRig):
    """The real toolbars and cards, laid out over a PhotoCraft window on the made-up screen."""

    def setUp(self):
        self.addCleanup(scale.set_scale, 1.0)
        fixture = self.fixture = canvas.CanvasTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.bar, self.ws, self.service, self.pc = fixture.bar, fixture.canvas, fixture.service, fixture.pc
        self.root = self.bar.root
        self.no_timers()  # no tick of the bar in between
        fixture.tether.rect.return_value = (SCREEN[0] + 40, SCREEN[1] + 40, SCREEN[0] + 1960, SCREEN[1] + 1120)
        self.start()
        self.show()

    def tearDown(self):
        self.let_go()
        del self.bar, self.ws, self.service, self.pc, self.fixture

    def show(self):
        """Lay the bars out. Theirs are the windows on the screen."""
        self.ws.sync()
        self.windows.clear()
        for part in (*self.ws.strips.values(), self.ws.main, self.ws.side, self.ws.said):
            if part is not None and part.point is not None:
                self.put_on(part.window)

    def bars(self):
        found = {name: canvas_layout._box(strip.point, (strip.width, strip.height))
                 for name, strip in self.ws.strips.items() if strip.point is not None}
        if self.ws.main is not None:
            found["card"] = canvas_layout._box(self.ws.main.point, self.ws.main.size)
        return found

    def check_clear(self, words):
        """The tooltip that shows says ``words`` and lies on none of the bar's parts."""
        self.assertIn(words, self.shown())
        hint = self.hint()
        for name, box in self.bars().items():
            self.assertFalse(overlap(hint, box), (name, hint, box))
        return hint

    def test_a_tool_and_a_second_row(self):
        strips = self.ws.strips
        top = min(box[1] for box in self.bars().values())
        for strip, x, y, words in (("operations", 394, 27, "Edit"), ("engine", 60, 24, "Studio"),
                                   ("remove", 250, 30, "Selection Brush"), ("remove", 344, 30, "exact"),
                                   ("remove", 100, 76, "shadow")):  # a Mac's bar says it lies 28 px lower until it shows
            with self.subTest(words):
                self.move(strips[strip].cv, x, y)
                hint = self.check_clear(words)
                self.assertEqual(hint[3], top - ui.TIP_GAP)  # above the whole bar, whichever row
                self.away()

    def test_a_click_on_a_tool_with_the_mouse_left_there(self):
        cv = self.ws.strips["operations"].cv
        self.move(cv, 300, 27)
        self.assertIn("Select", self.shown())
        with patch.object(self.ws, "invoke") as clicked:
            self.press(cv, 300, 27)
            self.assertIsNone(self.tips.window)
            self.release(cv, 300, 27)
        clicked.assert_called_once()
        self.move(cv, 304, 25)
        self.none_comes()
        self.move(cv, 394, 27)
        self.assertIn("Edit", self.shown())

    def test_a_bar_dragged_by_its_dots(self):
        strip = self.ws.strips["remove"]
        self.move(strip.cv, 15, 32)
        self.assertIn("Drag to move it", self.shown())
        self.press(strip.cv, 15, 32)
        for step in range(1, 5):
            self.pointer = self.pointer[0] + 25, self.pointer[1] - 60
            self.send(strip.cv, "<B1-Motion>", 15, 32)
            self.root.update()
            self.assertIsNone(self.tips.window, step)
        self.release(strip.cv, 15, 32)
        self.assertIn(canvas_layout.PLACE, self.ws.pins)
        self.none_comes()

    def test_parts_that_lie_apart_are_no_part_of_the_bar(self):
        self.show()
        row, remove, engine = (self.ws.strips[name] for name in ("operations", "remove", "engine"))
        engine.place((engine.point[0] + 200, engine.point[1] - 300))
        row_box, remove_box, engine_box = (canvas_layout._box(strip.point, (strip.width, strip.height))
                                           for strip in (row, remove, engine))
        self.assertEqual(self.ws.tip_zone(row.window), canvas_layout.together(row_box, [remove_box]))
        self.assertNotEqual(self.ws.tip_zone(row.window), row_box)
        self.assertEqual(self.ws.tip_zone(engine.window), engine_box)

    def test_a_panel_beside_the_bar_keeps_clear_of_itself(self):
        self.ws.panel("layout")
        self.show()
        self.assertIsNone(self.ws.tip_zone(self.ws.side.window))
        self.assertIsNotNone(self.ws.tip_zone(self.ws.strips["operations"].window))

    def test_a_line_that_comes_where_it_lies(self):
        # The line on the Remove bar opens just above the bar, where the tooltip of the Remove button is.
        self.move(self.ws.strips["remove"].cv, 590, 30)
        self.shown()
        lies = self.hint()
        self.ws.tell("Studio is not answering.", level="fail")
        self.show()
        self.assertTrue(overlap(lies, canvas_layout._box(self.ws.said.point, self.ws.said.size)))
        self.soon_gone()

    def test_the_card_of_a_tool_belongs_to_the_bar(self):
        self.ws.navigate("select")
        self.show()
        rough = next(b for b in inside(self.ws.main.body, tk.Button)
                     if b["text"].strip() == "Select what is inside my selection")
        self.move(rough)
        self.check_clear(hint("select.exact"))

    def test_roodini_hides(self):
        self.move(self.ws.strips["operations"].cv, 394, 27)
        self.shown()
        self.ws.conceal()
        self.windows.clear()
        self.soon_gone()

    def test_a_card_that_retires(self):
        self.ws.navigate("select")
        self.show()
        card = self.ws.main
        self.move(card.field, 60, 10)
        self.shown()
        card.retire()
        self.assertIsNone(self.tips.window)
        card.destroy()


class Together(unittest.TestCase):
    def test_what_lies_a_gap_apart_is_one(self):
        gap = canvas_layout.GAP
        row, computer = (0, 100, 666, 154), (666 + gap, 103, 910, 151)
        remove, far = (0, 154 + gap, 622, 280), (1200, 100, 1400, 150)
        self.assertEqual(canvas_layout.together(row, [far, remove, computer]), (0, 100, 910, 280))
        self.assertEqual(canvas_layout.together(remove, [computer, far, row]), (0, 100, 910, 280))  # through the row
        self.assertEqual(canvas_layout.together(far, [row, computer, remove]), far)
        self.assertEqual(canvas_layout.together(row, []), row)


if __name__ == "__main__":
    unittest.main()
