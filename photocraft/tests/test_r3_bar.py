# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 3, bar: #22 "Sharp text" (one interface size for every measure, Settings > Interface size) and #20 "One bar
that stays out of the way" (placed by PhotoCraft's canvas, out of the way of its dialogs and Tab, then one bar).

The scale is faked (1.25 and 1.5): no test needs a scaled screen. Withdrawn windows, a stand-in editor, no network."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_canvas_bar as canvas  # noqa: E402
import test_r2_spot as spot_rig  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_bar,
    canvas_layout,
    canvas_pick,
    canvas_strip,
    canvas_tools,
    menu,
    scale,
    ui,
)
from roodini_photocraft import canvas_widgets as cw  # noqa: E402

event = canvas.event


def texts(strip):
    return [strip.cv.itemcget(i, "text") for i in strip.cv.find_all() if strip.cv.type(i) == "text"]


class ScaleHelper(unittest.TestCase):
    """scale.px is the one place the interface's size enters; at 100% it changes nothing."""

    def tearDown(self):
        scale.set_scale(1.0)

    def test_px_at_100_125_and_150(self):
        self.assertEqual(scale.px(13), 13)
        self.assertIs(scale.px(7.5), 7.5)            # unchanged at 100%, even a float
        self.assertEqual(scale.px((622, 116)), (622, 116))
        scale.set_scale(1.25)
        self.assertEqual(scale.px(13), 16)
        self.assertEqual(scale.px(622), 778)
        self.assertEqual(scale.px((401, 126)), (501, 158))
        self.assertEqual(scale.px([10, -10]), [12, -12])   # signs keep their size
        self.assertAlmostEqual(scale.unpx(778), 622.4)
        scale.set_scale(1.5)
        self.assertEqual(scale.px((80, 124, 350, 56)), (120, 186, 525, 84))
        self.assertEqual(scale.unpx(933), 622)
        self.assertEqual(scale.set_scale(9), 1.5)          # out of range: back to 1.0
        self.assertEqual(scale.SCALE, 1.0)

    def test_the_setting_and_the_screen(self):
        self.assertEqual(scale.chosen({}), "auto")
        self.assertEqual(scale.chosen({scale.INTERFACE_SIZE: 150}), 150)
        for broken in (120, "150", 150.0, None, True):
            self.assertEqual(scale.chosen({scale.INTERFACE_SIZE: broken}), "auto", broken)
        self.assertEqual(scale.factor("auto", 1.25), 1.25)
        self.assertEqual(scale.factor(150, 1.25), 1.5)
        self.assertEqual([scale.label(v) for v in ("auto", *scale.SIZES)],
                         ["Automatic", "100%", "125%", "150%", "175%"])

    def test_setup_follows_the_screen_or_the_setting_and_tells_tk(self):
        root = SimpleNamespace(tk=Mock())
        root.tk.call.side_effect = lambda *a: "1.6666" if a == ("tk", "scaling") else None
        with patch.object(scale, "screen_scale", return_value=1.25):
            self.assertEqual(scale.setup(root, {}), 1.25)
            self.assertEqual(scale.SCALE, 1.25)
            root.tk.call.assert_not_called()               # Automatic: Tk's own scaling already matches the screen
            self.assertEqual(scale.setup(root, {scale.INTERFACE_SIZE: 150}), 1.5)
        root.tk.call.assert_called_with("tk", "scaling", 1.6666 * 1.5 / 1.25)
        self.assertEqual(scale.SCALE, 1.5)

    def test_off_windows_and_unaware_the_screen_counts_as_100(self):
        with patch.object(scale, "_aware", False):
            self.assertEqual(scale.screen_scale(), 1.0)
        with patch.object(scale.sys, "platform", "linux"), patch.object(scale, "_aware", None):
            self.assertFalse(scale.screen_aware())
            self.assertEqual(scale.screen_scale(), 1.0)

    def test_listeners_follow_and_go_with_their_owner(self):
        seen = []

        class Owner:
            def changed(self):
                seen.append(scale.SCALE)

        owner = Owner()
        scale.on_change(owner.changed)
        scale.on_change(owner.changed)    # once only
        scale.set_scale(1.25)
        self.assertEqual(seen, [1.25])
        del owner
        scale.set_scale(1.5)               # a listener whose owner went is dropped, not called
        self.assertEqual(seen, [1.25])


class Rig(unittest.TestCase):
    """The whole Canvas bar with test_canvas_bar's stand-in editor, at the screen scale SCALE (faked)."""

    SCALE = 1.0

    def setUp(self):
        self.addCleanup(scale.set_scale, 1.0)
        screen = patch.object(scale, "screen_scale", return_value=self.SCALE)
        screen.start()
        self.addCleanup(screen.stop)
        fixture = self.fixture = canvas.CanvasTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.bar, self.ws, self.service, self.pc = fixture.bar, fixture.canvas, fixture.service, fixture.pc
        self.service.state.cancel_requested = False

    def tearDown(self):
        del self.bar, self.ws, self.service, self.pc, self.fixture


class Scaled(Rig):
    SCALE = 1.25


class SharpText(Scaled):
    def test_fonts_grow_in_pixels_with_the_interface(self):
        fonts = self.bar.fonts
        self.assertEqual(scale.SCALE, self.SCALE)
        self.assertEqual(int(fonts.body.cget("size")), -scale.px(13))
        self.assertEqual(int(fonts.small.cget("size")), -scale.px(12))
        self.assertEqual(int(fonts.tiny.cget("size")), -scale.px(11))
        scale.set_scale(1.0)                           # a change follows at once
        self.assertEqual(int(fonts.body.cget("size")), -13)

    def test_every_toolbar_is_scaled_and_its_words_fit(self):
        self.ws.sync()
        self.assertEqual(set(self.ws.strips), set(canvas_strip.SIZES))
        for name, strip in self.ws.strips.items():
            with self.subTest(name=name):
                self.assertEqual((strip.width, strip.height), scale.px(canvas_strip.SIZES[name]))
                self.assertEqual((strip.dw, strip.dh), canvas_strip.SIZES[name])
                self.assertEqual((int(strip.cv["width"]), int(strip.cv["height"])), (strip.width, strip.height))
                for item in strip.cv.find_all():
                    if strip.cv.type(item) == "text":
                        x, y, right, bottom = strip.cv.bbox(item)
                        self.assertTrue(x >= 0 and y >= 0 and right <= strip.width and bottom <= strip.height,
                                        strip.cv.itemcget(item, "text"))
        points = {n: s.point for n, s in self.ws.strips.items()}
        sizes = {n: (s.width, s.height) for n, s in self.ws.strips.items()}
        self.assertTrue(canvas_layout.fits(self.ws.bounds, sizes, points))

    def test_hit_areas_stay_in_design_pixels_and_a_click_lands(self):
        self.ws.sync()
        bar = self.ws.strips["remove"]
        x, y, w, h, _action, _tip = next(hit for hit in bar.hits if hit[4] == "refine")
        self.assertGreater(y, 60)                        # design pixels: the second row, as at 100%
        cx, cy = scale.px(x + w // 2), scale.px(y + h // 2)   # where the pointer is on screen
        with patch.object(self.ws, "panel") as panel:
            bar._down(event(cx, cy))
            bar._up(event(cx, cy, 3, 2))
            panel.assert_called_once_with("refine")
        # A menu opens under its button in screen pixels.
        mx, my, _mw, mh, *_ = next(hit for hit in bar.hits if hit[4] == "method")
        with patch("roodini_photocraft.canvas_dropdown.show") as show:
            bar._down(event(scale.px(mx + 5), scale.px(my + 5)))
            bar._up(event(scale.px(mx + 5), scale.px(my + 5)))
        show.assert_called_once()
        self.assertEqual(show.call_args.args[3], (scale.px(mx), scale.px(my + mh)))

    def test_the_compact_bars_are_scaled_too(self):
        self.bar.prefs["canvasCompact"] = True
        self.ws.last_layout = None
        self.ws.sync()
        self.assertEqual((self.ws.strips["operations"].width, self.ws.strips["operations"].height),
                         scale.px(canvas_strip.COMPACT_TOOLS))
        remove = self.ws.strips["remove"]
        self.assertEqual((remove.width, remove.height), scale.px(canvas_strip.COMPACT_PAID))
        self.assertEqual((remove.dw, remove.dh), canvas_strip.COMPACT_PAID)
        self.assertTrue(any(t.startswith("Selected") for t in texts(remove)))

    def test_card_spacing_and_a_toast_follow(self):
        self.ws.panel("settings")
        card = self.ws.side
        rows = [w for w in card.body.winfo_children() if isinstance(w, cw.tk.Frame)]
        self.assertEqual(int(rows[0].pack_info()["padx"]), scale.px(9))   # the header, cw.header's padx=9
        self.ws.notice("A sentence.")
        row = self.ws.toast.body.winfo_children()[0]
        label = next(w for w in row.winfo_children() if isinstance(w, cw.tk.Label))
        self.assertEqual(int(label.cget("wraplength")), scale.px(460))


class Wide(SharpText):
    SCALE = 1.5


class InterfaceSizeSetting(Scaled):
    def menu(self, button):
        shown = []
        with patch.object(cw, "popup", side_effect=lambda _w, menu, **_k: shown.append(menu)):
            button.invoke()
        menu = shown[0]
        self.addCleanup(lambda: menu.winfo_exists() and menu.destroy())
        return menu, [menu.entrycget(i, "label") for i in range(menu.index("end") + 1)]

    def test_settings_offers_the_sizes_and_keeps_the_choice_for_the_next_start(self):
        self.ws.panel("settings")
        button = self.ws.side.interface_size
        self.assertTrue(button.cget("text").startswith("Automatic"))
        self.assertIn("from the next start", ui.tip_of(button))
        menu, labels = self.menu(button)
        self.assertEqual(labels, ["Automatic", "100%", "125%", "150%", "175%"])
        with patch.object(self.ws, "notice") as notice, patch.object(self.bar, "_save_prefs") as save:
            menu.invoke(labels.index("150%"))
        self.assertEqual(self.bar.prefs[scale.INTERFACE_SIZE], 150)
        save.assert_called_once()
        notice.assert_called_once_with(canvas_tools.INTERFACE_NEXT)
        self.assertTrue(button.cget("text").startswith("150%"))
        self.assertEqual(scale.SCALE, self.SCALE)          # nothing changes until the next start
        menu, labels = self.menu(button)
        menu.invoke(labels.index("Automatic"))
        self.assertNotIn(scale.INTERFACE_SIZE, self.bar.prefs)

    def test_a_saved_size_is_used_at_start(self):
        self.assertEqual(scale.setup(self.bar.root, {scale.INTERFACE_SIZE: 175}), 1.75)
        self.assertEqual(int(self.bar.fonts.body.cget("size")), -scale.px(13))


class Coordinates(unittest.TestCase):
    """PhotoCraft's window points and Windows' pixels meet without a factor of their own: the screen's scale never
    enters, so nothing lands 25% off once Roodini sees real pixels."""

    VIEW = {"canvas": [100, 50, 1436, 814], "window": [1536, 864], "zoom": 0.5, "center": [1000, 500], "ppp": 1.25,
            "holes": [[416, 766, 718.75, 802]]}

    def tearDown(self):
        scale.set_scale(1.0)

    def test_canvas_and_task_bar_on_a_125_percent_screen(self):
        client = (0, 0, 1920, 1080)        # real pixels: 1536 x 864 points at 1.25
        self.assertEqual(canvas_pick.canvas_on_screen(self.VIEW, client), (125, 62, 1795, 1018))
        self.assertEqual(canvas_pick.holes(self.VIEW, client), [(520, 958, 898, 1002)])
        scale.set_scale(1.5)               # Roodini's own interface size has no part in it
        self.assertEqual(canvas_pick.canvas_on_screen(self.VIEW, client), (125, 62, 1795, 1018))
        middle = canvas_pick.to_screen(self.VIEW, client, (2000, 1000), (0.5, 0.5))
        self.assertEqual(tuple(round(n) for n in middle), (960, 540))

    def test_the_spot_without_a_tied_window_reads_points_as_pixels_once_aware(self):
        ws = SimpleNamespace(bar=SimpleNamespace(root=Mock()), _spot=("batch", (0.25, 0.25, 0.5, 0.5)))
        ws.bar.root.winfo_screenwidth.return_value, ws.bar.root.winfo_screenheight.return_value = 1920, 1080
        st = {"spot": [1, 2, 3, 4], "variationSet": "batch", "variations": [1]}
        ws.bar.service = SimpleNamespace(layers=[1], state=SimpleNamespace(snapshot=lambda: st))
        pc = {"view": dict(self.VIEW)}
        with patch.object(canvas_bar.sys, "platform", "win32"), patch.object(scale, "_aware", True):
            self.assertEqual(canvas_bar.Workspace._spot_box(ws, pc, None), (480, 270, 960, 540))
        with patch.object(canvas_bar.sys, "platform", "win32"), patch.object(scale, "_aware", False):
            self.assertIsNone(canvas_bar.Workspace._spot_box(ws, pc, None))   # 1536 points are not this screen


# ---- #20, first step: by PhotoCraft's canvas, out of the way of its dialogs and of Tab ----------------------------

def chrome(**changes):
    """A ui.inspect reply as the current PhotoCraft gives it (facts r3): canvas.1, window, taskBar, dialogs."""
    reply = spot_rig.inspect_reply()
    reply.update(rects={"canvas.1": [64, 100, 1270, 820]},
                 window={"width": 1536, "height": 864, "pixelsPerPoint": 1.25},
                 taskBar={"at": None, "enabled": True, "offset": 0, "pinned": False, "rect": [416, 766, 718.75, 802],
                          "visible": True},
                 dialogs=[], panels={"dock": True, "toolbar": True, "options_bar": True, "layers": True})
    reply.update(changes)
    return reply


class ChromeTests(unittest.TestCase):
    def test_what_the_watcher_reads_of_photocraft_s_window(self):
        found = menu.chrome_of(chrome())
        self.assertEqual(found, {"canvas": [64, 100, 1270, 820], "window": [1536, 864],
                                 "holes": [[416, 766, 718.75, 802]], "dialog": False, "tab": False})
        self.assertTrue(menu.chrome_of(chrome(dialogs=[{"fields": {}, "id": 4}]))["dialog"])   # Canvas Size, New...
        self.assertTrue(menu.chrome_of(chrome(kysOffer={"from": "Photoshop"}))["dialog"])
        self.assertTrue(menu.chrome_of(chrome(updatesOpen=True))["dialog"])
        hidden = chrome(panels={"dock": False, "toolbar": False, "options_bar": False, "layers": True})
        self.assertTrue(menu.chrome_of(hidden)["tab"])
        self.assertFalse(menu.chrome_of(chrome(panels={"dock": False, "toolbar": True, "options_bar": False}))["tab"])
        self.assertTrue(menu.chrome_of(chrome(panelsHidden=True))["tab"])
        self.assertEqual(menu.chrome_of(chrome(taskBar={"visible": False, "rect": [1, 2, 3, 4]}))["holes"], [])

    def test_missing_fields_are_unknown_not_no(self):
        bare = {"session": {}}
        self.assertEqual(menu.chrome_of(bare), {"canvas": None, "window": None, "holes": [], "dialog": None,
                                                "tab": None})
        self.assertIsNone(menu.chrome_of(None))
        self.assertIsNone(canvas_bar.Workspace.stand_aside({"chrome": menu.chrome_of(bare)}))
        self.assertIsNone(canvas_bar.Workspace.stand_aside({}))

    def test_the_watcher_keeps_it_with_and_without_a_picture(self):
        client = Mock()
        reply = [chrome()]
        client.call.side_effect = lambda method, **_: reply[0]
        watcher = menu.Watcher(client, Mock())
        watcher.poll()
        self.assertFalse(watcher.snapshot()["chrome"]["dialog"])
        reply[0] = chrome(dialogs=[{"id": 1}])   # nothing else changed: only the chrome follows
        watcher.poll()
        self.assertTrue(watcher.snapshot()["chrome"]["dialog"])
        self.assertEqual(watcher.snapshot()["document"]["name"], "Lake.pcraft")
        empty = chrome(dialogs=[{"id": 2}])       # File > New with no picture open
        empty["session"] = {"active": None, "documents": []}
        reply[0] = empty
        watcher.poll()
        self.assertEqual(watcher.snapshot()["document"], None)
        self.assertTrue(watcher.snapshot()["chrome"]["dialog"])


class CanvasArea(unittest.TestCase):
    CLIENT = (0, 0, 1920, 1080)

    def tearDown(self):
        scale.set_scale(1.0)

    def test_canvas_and_task_bar_in_screen_pixels(self):
        found = menu.chrome_of(chrome())
        self.assertEqual(canvas_layout.area_on_screen(found, self.CLIENT), (80, 125, 1588, 1025))
        self.assertEqual(canvas_layout.holes_on_screen(found, self.CLIENT), [(520, 958, 898, 1002)])
        self.assertIsNone(canvas_layout.area_on_screen(found, None))
        self.assertIsNone(canvas_layout.area_on_screen({"canvas": None, "window": [1, 1]}, self.CLIENT))
        self.assertEqual(canvas_layout.insets_for((0, 0, 1920, 1080), (80, 125, 1588, 1025)), (90, 135, 342, 65))

    def test_bars_keep_off_the_task_bar(self):
        sizes = {"operations": (560, 54), "engine": (234, 48), "remove": (622, 116)}
        bounds = (0, 0, 1920, 1080)
        hole = (500, 900, 900, 1010)      # right where Remove would go
        plain = canvas_layout.positions(bounds, sizes, insets=(90, 135, 342, 65))
        self.assertFalse(canvas_layout._clear(canvas_layout._box(plain["remove"], sizes["remove"]), [hole], 0))
        moved = canvas_layout.positions(bounds, sizes, insets=(90, 135, 342, 65), avoid=[hole])
        self.assertTrue(canvas_layout._clear(canvas_layout._box(moved["remove"], sizes["remove"]), [hole], 0))
        self.assertTrue(canvas_layout.fits(bounds, sizes, moved))

    def test_a_wide_window_keeps_the_bars_together(self):
        sizes = {"operations": (560, 54), "engine": (234, 48), "remove": (622, 116)}
        points = canvas_layout.positions((0, 0, 5120, 1400), sizes, insets=(80, 124, 350, 56))
        right = points["engine"][0] + sizes["engine"][0]
        self.assertLessEqual(right - points["operations"][0], 1600)
        self.assertEqual(points["remove"][0], points["operations"][0])   # the work under the tools
        narrow = canvas_layout.positions((0, 0, 1920, 1080), sizes, insets=(80, 124, 350, 56))
        self.assertEqual(narrow["operations"][0], 80 + (1490 - 804) // 2)   # a usual window: centred in its canvas


class StandAside(Rig):
    """The toolbars and cards make way while a PhotoCraft dialog is open or Tab has hidden its panels."""

    def setUp(self):
        super().setUp()
        self.canvas = self.ws
        self.pc["chrome"] = menu.chrome_of(chrome())

    def tearDown(self):
        del self.canvas
        super().tearDown()

    def shown(self):
        return {name for name, strip in self.canvas.strips.items() if strip.point is not None}

    def test_a_dialog_hides_everything_and_closing_it_brings_it_back(self):
        ws = self.canvas
        ws.navigate("fill")
        ws.sync()
        before = self.shown()
        self.assertIn("operations", before)
        card = ws.main
        self.assertIsNotNone(card.point)
        self.pc["chrome"] = dict(self.pc["chrome"], dialog=True)
        with patch.object(self.bar, "_show_joey") as joey:
            ws.sync()
        joey.assert_not_called()                  # not hidden by the artist: no Joey
        self.assertEqual((ws.aside, self.shown(), card.point), ("dialog", set(), None))
        self.assertIs(ws.main, card)              # the card and its draft stay
        self.pc["chrome"] = dict(self.pc["chrome"], dialog=False)
        ws.sync()
        self.assertIsNone(ws.aside)
        self.assertEqual(self.shown(), before)
        self.assertIsNotNone(card.point)

    def test_tab_hides_them_too(self):
        ws = self.canvas
        ws.sync()
        self.assertIn("remove", self.shown())
        self.pc["chrome"] = dict(self.pc["chrome"], tab=True)
        ws.sync()
        self.assertEqual((ws.aside, self.shown()), ("tab", set()))
        self.pc["chrome"] = dict(self.pc["chrome"], tab=False)
        ws.sync()
        self.assertIn("remove", self.shown())

    def test_bars_sit_inside_photocraft_s_canvas_and_off_its_task_bar(self):
        ws = self.canvas
        ws.sync()
        left, top, right, bottom = 80, 125, 1588, 1025      # the canvas on a 1920 x 1080 client: points x 1.25
        hole = (520, 958, 898, 1002)
        for name, strip in ws.strips.items():
            if strip.point is None:
                continue
            with self.subTest(name=name):
                box = canvas_layout._box(strip.point, (strip.width, strip.height))
                self.assertTrue(left <= box[0] and top <= box[1] and box[2] <= right and box[3] <= bottom, box)
                self.assertTrue(canvas_layout._clear(box, [hole], 0), box)

    def test_the_bars_stay_while_the_picture_is_moved(self):
        """PhotoCraft's task bar hangs under the picture. Pushed up with the space bar it passes behind the bars, which
        jumped over it again and again, up and down the picture (seen at 792, 649, 599 and 792 px within a second)."""
        ws, now = self.canvas, [100.0]

        def look(lower, at, centre):
            """The task bar this far down its window, the picture moved so far; where the tools stand then."""
            now[0] = at
            self.pc["chrome"] = dict(self.pc["chrome"], holes=[(416.0, float(lower), 719.0, float(lower + 36))])
            self.pc["view"] = {"zoom": 0.5, "center": [500.0, float(centre)]}
            with patch.object(canvas_bar.time, "monotonic", lambda: now[0]):
                ws.sync()
            return ws.strips["operations"].point

        home = look(20, 100, 0)  # far from the bars
        path = 790, 770, 740, 700, 650, 690
        self.assertEqual([look(lower, 101 + n / 20, 10 * n + 10) for n, lower in enumerate(path)], [home] * 6)
        self.assertEqual(look(690, 101.5, 60), home)
        up = look(690, 102.0, 60)  # it has come to rest there: now they make room for it
        self.assertLess(up[1], home[1])
        self.assertEqual(look(20, 103, 70), up)
        self.assertEqual(look(20, 103.7, 70), home)
        self.assertEqual(look(690, 104, 70), up)  # taken there by a new selection, not by a hand that moves the picture

    def test_without_the_canvas_the_usual_margins(self):
        self.pc.pop("chrome")
        self.canvas.sync()
        remove = self.canvas.strips["remove"]
        self.assertEqual(remove.point[1] + remove.height, 1080 - canvas_layout.INSETS[3])   # above the status bar


# ---- #20, then one bar: five tools on top, the tool's work below, the computer at the right -------------------------

class OneBar(Rig):
    def setUp(self):
        super().setUp()
        self.pc["chrome"] = menu.chrome_of(chrome())

    def box(self, name):
        strip = self.ws.strips.get(name)
        if strip is not None:
            return canvas_layout._box(strip.point, (strip.width, strip.height))
        card = self.ws.main
        return canvas_layout._box(card.point, card.size)

    def test_no_file_name_or_undo_bar(self):
        self.ws.sync()
        self.assertEqual(set(self.ws.strips), {"operations", "engine", "remove"})
        self.assertEqual(set(canvas_strip.SIZES), {"operations", "engine", "remove"})

    def test_the_tools_sit_on_the_remove_bar_with_the_computer_at_their_right(self):
        self.ws.sync()
        ops, engine, remove = self.box("operations"), self.box("engine"), self.box("remove")
        gap = canvas_layout.GAP
        self.assertEqual((ops[0], ops[3] + gap), (remove[0], remove[1]))     # the work right under the tools
        self.assertGreater(engine[0], ops[2])                                 # the computer at their right
        self.assertLess(abs((engine[1] + engine[3]) - (ops[1] + ops[3])), 8)  # in the same row
        self.assertEqual(remove[3], 958 - gap)            # at the canvas's lower edge, just above PhotoCraft's task bar
        self.pc["chrome"] = dict(self.pc["chrome"], holes=[])                 # the task bar hidden
        self.ws.sync()
        self.assertEqual(self.box("remove")[3], 1025 - gap)                   # the canvas's lower edge itself

    def test_edit_s_card_takes_the_remove_bar_s_place(self):
        self.assertTrue(self.ws.navigate("fill"))
        self.ws.sync()
        ops, card = self.box("operations"), self.box("fill")
        self.assertEqual((ops[0], ops[3] + canvas_layout.GAP), (card[0], card[1]))
        self.assertIsNone(self.ws.strips["remove"].point)

    def test_results_that_need_the_space_send_the_bar_to_the_top(self):
        ws = self.ws
        waiting = canvas.CanvasTests._waiting_results    # results of an Edit, with or without their changed spot
        waiting(self)
        ws.sync()
        usual = self.box("results")
        self.assertGreater(usual[1], 540)                # at first the bar is at the lower edge
        x, y = usual[0] + 100, usual[1] + 30             # the spot right under it, in a 1:1 view filling the window
        self.pc["view"] = {"document": [0, "Lake.pcraft"], "zoom": 1.0, "center": [960, 540],
                           "canvas": [0, 0, 1920, 1080], "window": [1920, 1080], "ppp": 1.0}
        waiting(self, spot=[x, y, x + 200, y + 80], batch=2)
        ws.sync()
        ops, card = self.box("operations"), self.box("results")
        self.assertLess(ops[1], 300)                     # the whole bar at the top
        self.assertEqual(ops[3] + canvas_layout.GAP, card[1])

    def test_five_tools_and_expand_opens_from_the_bar(self):
        self.ws.sync()
        strip = self.ws.strips["operations"]
        actions = [hit[4] for hit in strip.hits if hit[4] in canvas_bar.TOOL_MODES]
        self.assertEqual(actions, ["generate", "select", "fill", "expand", "remove"])  # Expand after Edit (round 4 #28)
        x, y, w, h, *_ = next(hit for hit in strip.hits if hit[4] == "expand")
        strip._down(event(x + w // 2, y + h // 2))
        strip._up(event(x + w // 2, y + h // 2))
        self.assertEqual(self.ws.mode, "expand")
        self.assertEqual(strip.state.mode, "expand")

    def test_edit_and_expand_say_how_much_is_selected_and_a_click_refines(self):
        self.service.bridge.selection_area = ("doc", "4.6%")
        for mode in ("fill", "expand"):
            with self.subTest(mode=mode):
                self.assertTrue(self.ws.navigate(mode))
                self.ws.sync()
                strip = self.ws.strips["operations"]
                self.assertEqual(strip.dw, canvas_strip.SIZES["operations"][0] + canvas_strip.WORDS)
                self.assertIn("Selected: 4.6% of the picture", texts(strip))
                x, y, w, h, _action, tip = next(hit for hit in strip.hits if hit[4] == "refine")
                self.assertIn("Click to correct the edge", tip)
                with patch.object(self.ws, "panel") as panel:
                    strip._down(event(x + w // 2, y + h // 2))
                    strip._up(event(x + w // 2, y + h // 2))
                    panel.assert_called_once_with("refine")
                self.assertEqual(self.ws._pick_tool, "mask")
        self.assertTrue(self.ws.navigate("generate"))
        self.ws.sync()
        self.assertEqual(self.ws.strips["operations"].dw, canvas_strip.SIZES["operations"][0])

    def test_the_compact_row_puts_the_words_on_a_second_line(self):
        self.service.bridge.selection_area = ("doc", "4.6%")
        self.fixture.tether.rect.return_value = (0, 0, 1000, 700)
        self.pc.pop("chrome")
        self.assertTrue(self.ws.navigate("fill"))
        self.ws.sync()
        strip = self.ws.strips["operations"]
        self.assertEqual((strip.dw, strip.dh), canvas_strip.COMPACT_WORDS)
        _x, y, *_ = next(hit for hit in strip.hits if hit[4] == "refine")
        self.assertGreater(y, 50)
        self.assertTrue(any(t.startswith("Selected") for t in texts(strip)))
        points = {n: s.point for n, s in self.ws.strips.items() if s.point is not None}
        sizes = {n: (s.width, s.height) for n, s in self.ws.strips.items() if s.point is not None}
        points[self.ws.main.name], sizes[self.ws.main.name] = self.ws.main.point, self.ws.main.size
        self.assertTrue(canvas_layout.fits(self.ws.bounds, sizes, points))

    def test_the_selection_outline_moved_to_the_right_click_menu(self):
        shown = []
        strip = self.ws.strips["remove"]
        with patch.object(cw, "popup", side_effect=lambda _w, m, **_k: shown.append(m)):
            self.ws.context_menu("remove", strip.cv, SimpleNamespace(x_root=strip.cv.winfo_rootx(),
                                                                     y_root=strip.cv.winfo_rooty()))
        menu_ = shown[0]
        self.addCleanup(lambda: menu_.winfo_exists() and menu_.destroy())
        labels = [menu_.entrycget(i, "label") for i in range(menu_.index("end") + 1) if menu_.type(i) != "separator"]
        self.assertEqual(labels[0], canvas_bar.EDGES_MENU)
        with patch.object(self.ws, "_editor") as editor:
            menu_.invoke(0)
        editor.assert_called_once_with("edges", self.pc["documentKey"])
        with patch.object(canvas_bar.uncover, "outline_hidden", return_value=True), \
                patch.object(cw, "popup", side_effect=lambda _w, m, **_k: shown.append(m)):
            self.ws.context_menu("remove", strip.cv, SimpleNamespace(x_root=0, y_root=0))
        self.addCleanup(lambda: shown[1].winfo_exists() and shown[1].destroy())
        self.assertEqual(shown[1].entrycget(0, "label"), canvas_bar.EDGES_BACK)

    def test_a_pinned_bar_brings_the_tools_along(self):
        self.ws.pins["remove"] = [0.3, 0.4]
        self.ws.last_layout = None
        self.ws.sync()
        ops, remove = self.box("operations"), self.box("remove")
        self.assertEqual((ops[0], ops[3] + canvas_layout.GAP), (remove[0], remove[1]))


class PanelsBeside(unittest.TestCase):
    """Live (wave 2): Advanced opened at the window's right edge, 190 px from the bar on a 1920 px window."""

    def test_advanced_opens_beside_the_work_card_on_the_bar_s_open_side(self):
        bounds = (0, 0, 1920, 1040)
        sizes = {"operations": (666, 54), "engine": (234, 48), "fill": (600, 195)}
        points = {"operations": (243, 568), "engine": (919, 571), "fill": (243, 632)}
        x, y = canvas_layout.floating(bounds, (317, 349), "panel:advanced", {}, sizes, points)
        self.assertEqual(x, 243 + 600 - 317)                       # its right end on the card's, where its button is
        self.assertEqual(y + 349 + canvas_layout.GAP, 568)          # just above the tools' row
        # Without a work card it keeps its old place at the right.
        x, _y = canvas_layout.floating(bounds, (317, 349), "panel:advanced", {}, {"operations": (666, 54)},
                                       {"operations": (243, 568)})
        self.assertEqual(x, 1920 - 317 - 28)


if __name__ == "__main__":
    unittest.main()
