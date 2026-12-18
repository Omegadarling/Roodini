# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 3 #19: let me click on the picture itself.

(1) "Select what is inside my selection": a rough marquee or lasso becomes the exact object, a box pick on the
selection's bounds. (2) While Select's pick arrow is on (the Refine card picks with the dot or the box), OpenFill's own
windows over PhotoCraft's canvas take clicks and boxes at the artist's zoom and hand them to the same finder; they map
the screen to the picture with what PhotoCraft reports of its view, and stay away without it, when the arrow is off,
while a dialog is open or OpenFill is hidden. (3) After a miss the card stays open, and the picture shows where the
click landed. (4) "Brush on the picture": PhotoCraft's Selection Brush, which shows the selection on the picture.

No live PhotoCraft, engine or network: the Refine card over stand-ins, the Canvas bar over test_canvas_bar's mock
editor and service, withdrawn Tk windows on the test desktop. The remote engine is a neutral "studio"."""

import ctypes
import ctypes.wintypes
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk unavailable") from exc

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-openfill"), str(ROOT / "photocraft" / "tests")]

import test_r1_drafts as drafts  # noqa: E402
import test_r2_extras as extras  # noqa: E402  (the Canvas bar over a mock editor and service, "studio")
from openfill_photocraft import canvas_layout, canvas_pick, menu, ui  # noqa: E402
from openfill_photocraft import canvas_select as select  # noqa: E402
from openfill_photocraft import canvas_widgets as cw  # noqa: E402
from openfill_photocraft.tether import Tether  # noqa: E402
from test_r2_spot import inspect_reply  # noqa: E402  (a ui.inspect reply with a view of Lake.pcraft)

# PhotoCraft's client area on a screen at 125%: 2000 x 1100 window points are 2500 x 1375 pixels, from (100, 50).
CLIENT = (100, 50, 2600, 1425)
SIZE = (4000, 3000)
MISSED = extras.MISSED
WINDOWS = sys.platform == "win32"


def lake_view(zoom=0.25, **ui_extra):
    """The watcher's view of Lake.pcraft (4000 x 3000) at ``zoom``: the canvas is window points 80..1680 x 100..1000,
    the view's centre the picture's middle, 1.25 pixels per point."""
    ui_reply = inspect_reply(zoom=zoom)
    ui_reply.update(ui_extra)
    docs = ui_reply["session"]["documents"]
    return menu.view_of(ui_reply, docs[1], docs)


def rig_point(view, x, y):
    """The usability rig's mapping (its on_canvas): window points to picture pixels."""
    rect = view["canvas"]
    cx, cy = view["center"]
    ppp, zoom = view["ppp"], view["zoom"]
    return cx + (x - (rect[0] + rect[2]) / 2) * ppp / zoom, cy + (y - (rect[1] + rect[3]) / 2) * ppp / zoom


class Mapping(unittest.TestCase):
    """Screen pixels to the picture and back, by what PhotoCraft reports of its view."""

    def test_it_agrees_with_the_rig_that_picked_live(self):
        view = lake_view(zoom=0.5)
        window = (0, 0, 2000, 1100)  # a client area of the window's own points
        for x, y in ((880, 550), (480, 250), (1679, 999), (81, 101)):
            fraction = canvas_pick.to_picture(view, window, SIZE, (x, y))
            px, py = rig_point(view, x, y)
            self.assertAlmostEqual(fraction[0] * SIZE[0], px, places=6)
            self.assertAlmostEqual(fraction[1] * SIZE[1], py, places=6)

    def test_a_scaled_screen_and_the_way_back(self):
        view = lake_view()
        self.assertEqual(canvas_pick.canvas_on_screen(view, CLIENT), (200, 175, 2200, 1300))
        middle = canvas_pick.to_picture(view, CLIENT, SIZE, (1200, 737.5))
        self.assertAlmostEqual(middle[0], 0.5)
        self.assertAlmostEqual(middle[1], 0.5)
        quarter = canvas_pick.to_picture(view, CLIENT, SIZE, (950, 550))
        self.assertAlmostEqual(quarter[0], 0.25)
        self.assertAlmostEqual(quarter[1], 0.25)
        back = canvas_pick.to_screen(view, CLIENT, SIZE, (0.25, 0.25))
        self.assertAlmostEqual(back[0], 950)
        self.assertAlmostEqual(back[1], 550)
        # The results card's spot (round 2) maps the picture onto the screen the same way.
        fractions = canvas_layout.spot_fractions(view, (1000, 750, 2000, 1500))
        self.assertEqual(canvas_layout.spot_on_screen(fractions, CLIENT), (950, 550, 1200, 738))

    def test_a_click_a_box_and_misses(self):
        view = lake_view()
        self.assertEqual(canvas_pick.target(view, CLIENT, SIZE, (950, 550), (952, 551))[0], "click")
        kind, point = canvas_pick.target(view, CLIENT, SIZE, (950, 550), (950, 550))
        self.assertEqual(kind, "click")
        self.assertAlmostEqual(point[0], 0.25)
        kind, box = canvas_pick.target(view, CLIENT, SIZE, (1200, 738), (950, 550))
        self.assertEqual(kind, "box")
        for got, want in zip(box, (0.25, 0.25, 0.5, 0.5), strict=True):
            self.assertAlmostEqual(got, want, places=2)
        # The picture spans screen x 700..1700 at this zoom: the canvas around it is no part of it.
        self.assertIsNone(canvas_pick.target(view, CLIENT, SIZE, (300, 700), (300, 700)))
        self.assertIsNone(canvas_pick.target(view, CLIENT, SIZE, (250, 700), (600, 900)))  # a box beside it
        kind, cut = canvas_pick.target(view, CLIENT, SIZE, (600, 600), (950, 900))  # half on it: cut to it
        self.assertEqual((kind, cut[0]), ("box", 0.0))

    def test_nothing_without_a_usable_view(self):
        for view in (None, {}, dict(lake_view(), zoom=0), dict(lake_view(), canvas=[5, 5, 5, 9])):
            self.assertIsNone(canvas_pick.to_picture(view, CLIENT, SIZE, (950, 550)))
            self.assertIsNone(canvas_pick.canvas_on_screen(view, CLIENT))
        self.assertIsNone(canvas_pick.to_picture(lake_view(), None, SIZE, (950, 550)))
        self.assertIsNone(canvas_pick.to_picture(lake_view(), CLIENT, (0, 0), (950, 550)))


class ViewFields(unittest.TestCase):
    """menu.view_of also says whether a dialog is open and where PhotoCraft's own task bar floats on the canvas."""

    def test_missing_fields_change_nothing(self):
        view = lake_view()
        self.assertEqual((view["dialog"], view["holes"]), (False, []))

    def test_a_dialog_and_the_task_bar(self):
        view = lake_view(dialogs=[{"title": "Canvas Size"}], taskBar={"visible": True, "rect": [700, 900, 1100, 950]})
        self.assertEqual((view["dialog"], view["holes"]), (True, [[700.0, 900.0, 1100.0, 950.0]]))
        self.assertEqual(canvas_pick.holes(view, CLIENT), [(975, 1175, 1475, 1238)])
        hidden = lake_view(taskBar={"visible": False, "rect": [700, 900, 1100, 950]})
        self.assertEqual(hidden["holes"], [])


class ClientArea(unittest.TestCase):
    def test_the_client_area_on_screen(self):
        tether = Tether()
        tether.available, tether.ctypes, tether.wintypes = True, ctypes, ctypes.wintypes
        tether.find = lambda: 9

        class User32:
            IsIconic = staticmethod(lambda hwnd: 0)

            @staticmethod
            def GetClientRect(hwnd, ref):
                ref._obj.left, ref._obj.top, ref._obj.right, ref._obj.bottom = 0, 0, 1600, 900
                return 1

            @staticmethod
            def ClientToScreen(hwnd, ref):
                ref._obj.x += 108
                ref._obj.y += 31
                return 1

        tether.user32 = User32
        self.assertEqual(tether.client_rect(), (108, 31, 1708, 931))
        User32.IsIconic = staticmethod(lambda hwnd: 1)
        self.assertIsNone(tether.client_rect())

    def test_where_photocraft_is(self):
        tether = Mock(rect=Mock(return_value=(0, 0, 1920, 1080)))
        bar = SimpleNamespace(tied=True, tether=tether)
        self.assertEqual(canvas_pick.photocraft_on_screen(bar), (0, 0, 1920, 1080))  # no client area: the window
        tether.client_rect = Mock(return_value=CLIENT)
        self.assertEqual(canvas_pick.photocraft_on_screen(bar), CLIENT)
        bar.tied = False
        self.assertIsNone(canvas_pick.photocraft_on_screen(bar))


def event(x, y, widget=None):
    return SimpleNamespace(x_root=x, y_root=y, widget=widget)


@unittest.skipUnless(WINDOWS, "the pick on the picture is for PhotoCraft's window on Windows")
class PickOnThePicture(drafts.TkCase):
    """The real Refine card and the picker over stand-ins for the workspace and PhotoCraft."""

    def setUp(self):
        super().setUp()
        self.pc = {"documentKey": "k", "connected": True, "selection": None, "view": lake_view(),
                   "document": {"index": 1, "name": "Lake.pcraft", "width": 4000, "height": 3000}}
        view = SimpleNamespace(query=tk.StringVar(self.root, ""), operation="replace",
                               whole=SimpleNamespace(var=tk.BooleanVar(self.root, True), get=lambda: True))
        service = self.service = Mock()
        service.busy.return_value = False
        service.layers = []
        service.selection.key = service.selection.matte_key = "k"
        service.selection.source = Image.new("RGB", (400, 300), "maroon")
        service.selection.matte = None
        self.state = {"state": "idle", "kind": "", "message": ""}
        service.state.snapshot.side_effect = lambda: dict(self.state)
        service.start.side_effect = lambda kind, params: self.state.update(state="running", kind=kind, message="")
        self.tether = Mock(hwnd=7)
        self.tether.attach.return_value = True
        self.tether.client_rect.return_value = CLIENT
        self.bar = SimpleNamespace(service=service, watcher=SimpleNamespace(snapshot=lambda: dict(self.pc)),
                                   select_view_panel=view, fonts=ui.fonts(self.root), root=self.root, tied=True,
                                   gui_hidden=False, canvas_waiting=False, tether=self.tether)
        self.ws = SimpleNamespace(bar=self.bar, width=1600, mode="select", panel=Mock(), notice=Mock(), sync=Mock(),
                                  _pick_tool="click", _selecting=None, active=True, strips={}, main=None, side=None,
                                  toast=None, said=None, picker=None)
        self.card = SimpleNamespace(ws=self.ws, bar=self.bar, body=tk.Frame(self.root), close=Mock())
        self.card.body.pack()
        run = patch.object(select, "_run", side_effect=lambda card, work, ready: ready(work(), ""))
        run.start()
        self.addCleanup(run.stop)
        shown = patch.object(tk.Wm, "deiconify")  # the windows stay off the test desktop
        shown.start()
        self.addCleanup(shown.stop)
        self.refresh = select.refine(self.card)
        self.panel = self.ws._refiner
        self.addCleanup(self.card.cleanup)
        self.picker = self.ws.picker = canvas_pick.PicturePicker(self.ws)
        self.addCleanup(self.picker.destroy)

    def click(self, x, y, to=None):
        cv = self.picker.catch_cv
        self.picker._down(event(x, y, cv))
        if to is not None:
            self.picker._move(event(*to, cv))
        self.picker._up(event(*(to or (x, y)), cv))

    def marks(self):
        cv = self.picker.mark_cv
        return [(cv.type(i), cv.itemcget(i, "fill") if cv.type(i) == "oval" else cv.itemcget(i, "outline"))
                for i in cv.find_all()]

    def test_the_arrow_on_puts_the_windows_over_the_canvas(self):
        self.assertTrue(self.picker.update())
        self.assertTrue(self.picker.shown)
        self.assertEqual(self.picker.box, (200, 175, 2200, 1300))
        self.tether.attach.assert_any_call(self.picker.catcher)
        self.tether.attach.assert_any_call(self.picker.marker)
        self.assertEqual(float(self.picker.catcher.attributes("-alpha")), canvas_pick.ALPHA)
        self.assertTrue(self.panel.on_canvas)
        self.assertEqual(self.panel.hint["text"], select.ON_PICTURE["click"])

    def test_a_click_on_the_picture_picks_at_once(self):
        self.picker.update()
        self.click(950, 550)
        self.service.start.assert_called_once()
        params = self.service.start.call_args.args[1]
        self.assertEqual(params["action"], "click")
        self.assertAlmostEqual(params["point"][0], 0.25)
        self.assertAlmostEqual(params["point"][1], 0.25)
        self.assertTrue(self.panel.picking)
        self.assertEqual(self.marks(), [("oval", cw.MINT)])
        self.click(1200, 738)  # while the finder looks, the picture waits too
        self.service.start.assert_called_once()
        self.ws.notice.assert_called_with(select.FINDING_WAIT)

    def test_a_click_puts_openfills_bars_and_cards_back_above_the_catching_window(self):
        # Live (round 3): Windows raised the catching window it activated on a click, above the Select card
        # and the toolbars that lie over the canvas, so their next click became a pick.
        strip = SimpleNamespace(point=(10, 10), window=Mock())
        card = SimpleNamespace(point=(20, 20), closed=False, window=Mock())
        self.ws.strips, self.ws.main = {"tools": strip}, card
        self.picker.update()
        strip.window.lift.reset_mock()
        card.window.lift.reset_mock()
        self.click(950, 550)
        strip.window.lift.assert_called()
        card.window.lift.assert_called()

    def test_a_box_on_the_picture(self):
        self.picker.update()
        self.click(950, 550, to=(1200, 738))
        params = self.service.start.call_args.args[1]
        self.assertEqual(params["action"], "box")
        for got, want in zip(params["box"], (0.25, 0.25, 0.5, 0.5), strict=True):
            self.assertAlmostEqual(got, want, places=2)
        self.assertEqual([kind for kind, _ in self.marks()], ["rectangle", "rectangle"])

    def test_a_miss_keeps_the_picker_and_shows_where_the_click_landed(self):
        self.picker.update()
        self.click(950, 550)
        self.state.update(state="error", kind="select", message=MISSED)
        self.refresh()
        self.picker.update()
        self.assertTrue(self.picker.shown)  # still picking on the picture
        self.card.close.assert_not_called()
        self.assertEqual((self.panel.hint["text"], self.panel.hint["fg"]), (MISSED, ui.WARN))
        self.assertEqual(self.marks(), [("oval", ui.WARN)])  # the dot stays where it landed, in orange
        self.click(1200, 738)  # and the next click picks again
        self.assertEqual(self.service.start.call_count, 2)

    def test_a_click_beside_the_picture_says_so_and_looks_for_nothing(self):
        self.picker.update()
        self.click(300, 700)
        self.service.start.assert_not_called()
        self.assertEqual((self.panel.hint["text"], self.panel.hint["fg"]), (canvas_pick.OUTSIDE, ui.WARN))
        self.assertEqual(self.marks(), [("oval", ui.WARN)])
        self.assertIsNone(self.panel.target)

    def test_a_dot_made_in_the_preview_shows_on_the_picture_too(self):
        self.picker.update()
        self.panel.press(SimpleNamespace(x=141, y=86))
        self.picker.update()
        self.assertEqual(self.marks(), [("oval", cw.MINT)])

    def test_no_windows_when_the_arrow_is_off_or_photocraft_cannot_say(self):
        cases = {
            "no view (an older PhotoCraft)": lambda: self.pc.update(view=None),
            "a dialog is open": lambda: self.pc.update(view=dict(lake_view(), dialog=True)),
            "another picture in front": lambda: self.pc.update(view=dict(lake_view(), document=[0, "A.png"])),
            "OpenFill is hidden": lambda: setattr(self.bar, "gui_hidden", True),
            "not tied to PhotoCraft's window": lambda: setattr(self.bar, "tied", False),
            "the arrow is off": lambda: setattr(self.panel, "tool", "paint"),
            "results wait": lambda: setattr(self.service, "layers", [1]),
            "the preview is outdated": lambda: setattr(self.panel, "outdated", True),
        }
        for name, change in cases.items():
            with self.subTest(name):
                pc, bar = dict(self.pc), dict(vars(self.bar))
                tool, outdated, layers = self.panel.tool, self.panel.outdated, self.service.layers
                self.assertTrue(self.picker.update())
                change()
                self.assertFalse(self.picker.update())
                self.assertFalse(self.picker.shown)
                self.assertFalse(self.panel.on_canvas)
                self.assertNotIn("on the picture", self.panel.hint["text"])
                self.pc.clear()
                self.pc.update(pc)
                vars(self.bar).update(bar)
                self.panel.tool, self.panel.outdated, self.service.layers = tool, outdated, layers

    def test_closing_the_card_gives_the_picture_back_at_once(self):
        self.picker.update()
        self.assertTrue(self.picker.shown)
        self.card.cleanup()  # the card closes (Esc, ×, a found object)
        self.assertFalse(self.picker.shown)

    def test_esc_on_the_picture_takes_the_dot_back(self):
        self.picker.update()
        self.panel.press(SimpleNamespace(x=141, y=86))
        self.picker._escape(event(0, 0))
        self.assertIsNone(self.panel.target)
        self.card.close.assert_not_called()


class InsideMySelection(unittest.TestCase):
    def test_the_box_is_the_selection_bounds(self):
        pc = {"selection": [120, 380, 300, 180], "document": {"width": 2000, "height": 1500}}
        box = select.inside_box(pc)
        for got, want in zip(box, (0.06, 380 / 1500, 0.21, 560 / 1500), strict=True):
            self.assertAlmostEqual(got, want)
        pc["selection"] = [-50, -50, 100, 100]  # partly beyond the canvas: cut to it
        self.assertEqual(select.inside_box(pc)[:2], (0.0, 0.0))
        for broken in ({}, {"selection": None}, {"selection": [10, 10, 0, 5], "document": {"width": 9, "height": 9}},
                       {"selection": [1, 1, 2, 2], "document": {}}):
            self.assertIsNone(select.inside_box(broken))


class SelectBarButtons(extras.CanvasFixture):
    """The Select card of the real Canvas bar: Select what is inside my selection, and Brush on the picture."""

    def setUp(self):
        super().setUp()
        self.ws.navigate("select")
        self.assertEqual(self.ws.main.name, "select")

    def button(self, text):
        return next(b for b in extras.widgets(self.ws.main.body, tk.Button) if b.cget("text").strip() == text)

    def test_inside_replaces_a_rough_selection_with_the_object(self):
        service = self.service
        service.selection_preview.side_effect = None
        self.bar.select_view_panel._operation("add")  # the bar's Add does not apply: the rough one is replaced
        run = patch.object(select, "_run", side_effect=lambda card, work, ready: ready(work(), ""))
        run.start()
        self.addCleanup(run.stop)
        inside = self.button(select.INSIDE)
        self.assertEqual(str(inside.cget("state")), "normal")
        inside.invoke()
        kind, params = service.start.call_args.args
        self.assertEqual((kind, params["action"], params["operation"], params["key"]), ("select", "box", "replace",
                                                                                         "doc"))
        for got, want in zip(params["box"], (0.06, 380 / 1500, 0.21, 560 / 1500), strict=True):
            self.assertAlmostEqual(got, want)

    def test_without_a_selection_both_say_what_to_do(self):
        self.pc["selection"] = None
        self.sync()
        inside, brush = self.button(select.INSIDE), self.button(select.BRUSH)
        self.assertEqual((str(inside.cget("state")), inside.why), ("disabled", select.NO_ROUGH))
        self.assertEqual((str(brush.cget("state")), brush.why), ("disabled", select.BRUSH_FIRST))

    def test_brush_switches_on_photocrafts_selection_brush(self):
        with patch.object(self.ws, "_editor") as editor:
            self.button(select.BRUSH).invoke()
        editor.assert_called_once_with("add", "doc")
        self.assertIn(select.BRUSH_ON, self.toast())


class OnTheCanvasBar(extras.CanvasFixture):
    """The real Canvas bar makes the picker for the Refine card's arrow, and only then."""

    def open_pick(self):
        ws, service = self.ws, self.service
        ws.navigate("select")
        service.selection_preview.side_effect = None
        service.selection.key = service.selection.matte_key = self.pc["documentKey"]
        service.selection.source = Image.new("RGB", (200, 150), "blue")
        service.selection.matte = None
        run = patch.object(select, "_run", side_effect=lambda card, work, ready: ready(work(), ""))
        run.start()
        self.addCleanup(run.stop)
        ws._pick_tool = "click"
        ws.panel("refine")
        return ws._refiner

    def test_without_the_view_no_window_is_made(self):
        panel = self.open_pick()
        self.sync()
        self.assertIsNone(self.ws.picker)
        self.assertEqual(panel.hint["text"], "Click the object in this preview.")

    @unittest.skipUnless(WINDOWS, "the pick on the picture is for PhotoCraft's window on Windows")
    def test_with_the_view_the_picture_takes_picks_until_openfill_hides(self):
        self.pc["document"]["index"] = 1
        self.pc["view"] = dict(lake_view(), document=[1, "Lake.pcraft"])
        self.fixture.tether.client_rect.return_value = (0, 0, 1920, 1080)
        panel = self.open_pick()
        self.sync()
        picker = self.ws.picker
        self.assertIsNotNone(picker)
        self.assertTrue(picker.shown)
        self.assertTrue(panel.on_canvas)
        self.ws.conceal()
        self.assertFalse(picker.shown)
        self.ws.panel(None)  # the card closes: the arrow is off
        self.sync()
        self.assertFalse(picker.shown)


if __name__ == "__main__":
    unittest.main()
