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
    canvas_save,
    canvas_strip,
    make_room,
    menu,
    scale,
    ui,
)
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft.howto import hint  # noqa: E402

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
                wide, high = canvas_strip.SIZES[name]
                if name == "operations" and self.SCALE == 1.5:  # names under the icons: else the computer's box had none (0.57)
                    wide, high = canvas_strip.NAMED_TOOLS
                self.assertEqual((strip.width, strip.height), scale.px((wide, high)))
                self.assertEqual((strip.dw, strip.dh), (wide, high))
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

    def test_settings_offers_the_sizes_and_uses_the_choice_at_once(self):
        self.ws.panel("settings")
        self.addCleanup(scale.set_scale, scale.SCALE)
        button = self.ws.side.interface_size
        self.assertTrue(button.cget("text").startswith("Automatic"))
        self.assertIn("at once", ui.tip_of(button))
        menu, labels = self.menu(button)
        self.assertEqual(labels, ["Automatic", "100%", "125%", "150%", "175%"])
        with patch.object(self.bar, "_save_prefs") as save, patch.object(self.bar.root, "after") as later:
            menu.invoke(labels.index("150%"))
        self.assertEqual(self.bar.prefs[scale.INTERFACE_SIZE], 150)
        save.assert_called_once()
        self.assertTrue(button.cget("text").startswith("150%"))
        _ms, guarded, resized = later.call_args.args  # once the menu is over
        self.assertEqual(guarded, self.ws._alone)
        guarded(resized)
        self.assertEqual(scale.SCALE, 1.5)
        self.assertEqual(self.ws.side_key, "settings")  # open again, at the new size
        self.assertFalse(button.winfo_exists())
        button = self.ws.side.interface_size
        self.assertTrue(button.cget("text").startswith("150%"))
        self.assertEqual(self.bar.fonts.body.cget("size"), -20)
        self.assertEqual({name: strip.width for name, strip in self.ws.strips.items() if name == "engine"}, {"engine": scale.px(268)})
        menu, labels = self.menu(button)
        with patch.object(self.bar.root, "after") as later:
            menu.invoke(labels.index("Automatic"))
        self.assertNotIn(scale.INTERFACE_SIZE, self.bar.prefs)
        later.call_args.args[1](later.call_args.args[2])
        self.assertEqual(scale.SCALE, scale.screen_scale())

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
                                 "holes": [[416, 766, 718.75, 802]], "strip": True, "dialog": False, "tab": False})
        self.assertTrue(menu.chrome_of(chrome(dialogs=[{"fields": {}, "id": 4}]))["dialog"])   # Canvas Size, New...
        self.assertTrue(menu.chrome_of(chrome(kysOffer={"from": "Photoshop"}))["dialog"])
        self.assertTrue(menu.chrome_of(chrome(updatesOpen=True))["dialog"])
        hidden = chrome(panels={"dock": False, "toolbar": False, "options_bar": False, "layers": True})
        self.assertTrue(menu.chrome_of(hidden)["tab"])
        self.assertFalse(menu.chrome_of(chrome(panels={"dock": False, "toolbar": True, "options_bar": False}))["tab"])
        self.assertTrue(menu.chrome_of(chrome(panelsHidden=True))["tab"])
        self.assertEqual(menu.chrome_of(chrome(taskBar={"visible": False, "rect": [1, 2, 3, 4]}))["holes"], [])

    def test_tab_as_photocraft_0_25_shows_it(self):
        """It names no flag, and its panels stay in its list of them (``docking``); but the canvas reaches the window's sides (seen live:
        72 and 1204 of 1536 points before, 10 and 1526 after)."""
        def dock(side, *panels):
            return {"Dock": {"side": side, "columns": [{"groups": [{"active": 0, "panels": list(panels)}]}]}}

        def seen(canvas, *docks, mode="standard", window=1536):
            root = {"Tabs": {"active": 0, "panels": ["canvas"]}}
            for one in docks:
                root = {"Split": {"axis": "X", "first": one, "second": root}}
            return menu.chrome_of(chrome(rects={"canvas.1": canvas}, docking={"layout": {"root": root, "floating": []}},
                                         panels={"layers": True, "color": True}, view={"screen_mode": mode},
                                         window={"width": window, "height": 824, "pixelsPerPoint": 1.0}))["tab"]

        tools, layers = dock("Start", "toolbar"), dock("End", "layers", "channels")
        self.assertFalse(seen([72, 100, 1204, 800], tools, layers))
        self.assertTrue(seen([10, 64, 1526, 800], tools, layers))
        self.assertFalse(seen([72, 100, 1526, 800], tools, layers))  # Shift+Tab: the tools stay
        # An artist who has closed all panels for good keeps Roodini; so does one who has them at one side alone.
        self.assertFalse(seen([10, 64, 1526, 800]))
        self.assertFalse(seen([10, 64, 1526, 800], dock("Start"), dock("End")))
        self.assertFalse(seen([10, 100, 1204, 800], layers))
        self.assertTrue(seen([10, 64, 1526, 800], layers))
        # Full Screen Mode shows no panels, and Roodini stays there as before; with the menu bar Tab counts.
        self.assertFalse(seen([0, 0, 1920, 1080], tools, layers, mode="fullScreen", window=1920))
        self.assertTrue(seen([0, 0, 1920, 1080], tools, layers, mode="fullScreenWithMenuBar", window=1920))
        self.assertFalse(menu.chrome_of(chrome(docking={"layout": None}))["tab"])

    def test_whether_photocraft_s_strip_hangs_under_the_picture(self):
        def strip(**changes):
            bar = {"at": None, "enabled": True, "offset": None, "pinned": False, "rect": None, "visible": False}
            return menu.chrome_of(chrome(taskBar={**bar, **changes}))["strip"]

        self.assertTrue(strip())  # out of sight for a moment, as while something is painted
        for changes in ({"enabled": False}, {"pinned": True}, {"at": [20, 30]}, {"offset": [0, 40]}):
            self.assertFalse(strip(**changes), changes)
        self.assertFalse(menu.chrome_of({"session": {}})["strip"])

    def test_missing_fields_are_unknown_not_no(self):
        bare = {"session": {}}
        self.assertEqual(menu.chrome_of(bare), {"canvas": None, "window": None, "holes": [], "strip": False,
                                                "dialog": None, "tab": None})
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

    def test_lines_and_notices_keep_off_the_task_bar_and_spare_the_photo(self):
        """The block has its place, whatever PhotoCraft's strip does (0.57). What stands beside it makes room."""
        sizes, bounds = {"operations": (666, 54), "engine": (234, 48), "remove": (666, 116)}, (0, 0, 1536, 824)
        points = {"operations": (183, 554), "engine": (859, 557), "remove": (183, 618)}
        area, strip, photo = (72, 100, 1188, 784), (479, 508, 782, 544), (340, 110, 920, 496)

        def box(size, name="panel:notice", **more):
            at = canvas_layout.floating(bounds, size, name, {}, sizes, points, **more)
            return canvas_layout._box(at, size)

        plain = box((380, 34))
        self.assertEqual(plain[3], 554 - canvas_layout.GAP)  # right above the tools
        self.assertFalse(canvas_layout._clear(plain, [strip], 0))
        off = box((380, 34), avoid=[strip], photo=photo, area=area)
        self.assertTrue(canvas_layout._clear(off, [strip], 0))
        self.assertEqual(canvas_layout._shared(off, photo), 0)  # beside the strip, under the photo
        self.assertTrue(area[0] <= off[0] and off[2] <= area[2])
        # A taller one takes some of the photo sooner than the strip, and never goes far away.
        tall = box((445, 84), "panel:said", avoid=[strip], photo=photo, area=area)
        self.assertTrue(canvas_layout._clear(tall, [strip], 0))
        self.assertLess(canvas_layout._shared(tall, photo), canvas_layout._shared((183, 414, 628, 498), photo))
        self.assertGreater(tall[1], 554 - 84 - 10 - canvas_layout.NEAR - 1)
        # Below the block there is room for it where the work under the tools is low: nothing of the photo is covered then.
        points = {"operations": (175, 506), "engine": (851, 509), "remove": (175, 570)}
        strip, photo = (658, 421, 926, 457), (376, 110, 884, 448)  # as after a Keep on a small laptop's screen
        under = box((475, 83), "panel:said", avoid=[strip], photo=photo, area=area)
        self.assertEqual(under[1], 686 + canvas_layout.GAP)
        self.assertEqual(under[2], 841)
        self.assertLessEqual(under[3], area[3])
        sizes = dict(sizes, remove=(666, 204))  # a taller card leaves none there
        self.assertLess(box((475, 83), "panel:said", avoid=[strip], photo=photo, area=area)[3], 506)
        # Where there is no room beside the strip it may lie over it.
        self.assertIsNotNone(box((1100, 60), avoid=[(72, 400, 1188, 540)], photo=photo, area=area))

    def test_a_wide_window_keeps_the_bars_together(self):
        sizes = {"operations": (560, 54), "engine": (234, 48), "remove": (622, 116)}
        points = canvas_layout.positions((0, 0, 5120, 1400), sizes, insets=(80, 124, 350, 56))
        right = points["engine"][0] + sizes["engine"][0]
        self.assertEqual(right - points["operations"][0], 560 + canvas_layout.GAP + 234)  # right beside the row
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

    def test_bars_sit_inside_photocraft_s_canvas_and_off_its_scroll_bars(self):
        ws = self.canvas
        ws.sync()
        left, top, right, bottom = 80, 125, 1588 - 20, 1025 - 20      # the canvas on a 1920 x 1080 client: points x 1.25
        for name, strip in ws.strips.items():
            if strip.point is None:
                continue
            with self.subTest(name=name):
                box = canvas_layout._box(strip.point, (strip.width, strip.height))
                self.assertTrue(left <= box[0] and top <= box[1] and box[2] <= right and box[3] <= bottom, box)

    def test_the_bars_stay_whatever_photocraft_s_strip_does(self):
        """PhotoCraft's task bar hangs under the picture, or under what is selected. The bars made room for it, and so went up and down with
        every stroke ("they hop about like the kangaroo"). They have one place now, and the photo makes room (0.57)."""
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
        self.assertEqual(look(690, 102.0, 60), home)  # it has come to rest there
        self.assertEqual(look(690, 104, 70), home)  # taken there by a new selection

    def test_a_notice_makes_room_for_the_strip_once_that_lies_still(self):
        ws, now = self.canvas, [100.0]

        def look(lower, at, centre):
            now[0] = at
            self.pc["chrome"] = dict(self.pc["chrome"], holes=[(416.0, float(lower), 1100.0, float(lower + 36))])
            self.pc["view"] = {"zoom": 0.5, "center": [500.0, float(centre)]}
            with patch.object(canvas_bar.time, "monotonic", lambda: now[0]):
                ws.sync()
            return ws.toast.point

        with patch.object(canvas_bar.time, "monotonic", lambda: now[0]):
            ws.notice("A sentence that says something. " * 6)
        home = look(20, 100, 0)
        under = round((home[1] + 10) * 864 / 1080)  # in window points: where the notice stands
        self.assertEqual(look(under, 101, 10), home)  # the picture is being moved
        self.assertNotEqual(look(under, 102, 10), home)

    def test_without_the_canvas_the_usual_margins(self):
        self.pc.pop("chrome")
        self.canvas.sync()
        remove = self.canvas.strips["remove"]
        self.assertEqual(remove.point[1] + canvas_layout.STAND, 1080 - canvas_layout.INSETS[3])   # above the status bar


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
        self.assertEqual(engine[0], ops[2] + gap)
        # At the canvas's lower edge, above its scroll bar (20 px here), with room for the layer row.
        self.assertEqual(remove[1] + canvas_layout.STAND, 1025 - 20 - gap)
        self.pc["chrome"] = dict(self.pc["chrome"], holes=[])                 # the task bar hidden: no reason to move
        self.ws.sync()
        self.assertEqual(self.box("remove"), remove)

    def test_edit_s_card_takes_the_remove_bar_s_place(self):
        self.assertTrue(self.ws.navigate("fill"))
        self.ws.sync()
        ops, card = self.box("operations"), self.box("fill")
        self.assertEqual((ops[0], ops[3] + canvas_layout.GAP), (card[0], card[1]))
        self.assertIsNone(self.ws.strips["remove"].point)

    def test_results_whose_spot_cannot_be_moved_send_their_card_to_the_top(self):
        ws = self.ws
        self.bar.prefs[make_room.PREF] = False  # else the picture moves out from under the card (test_make_room)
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
        self.assertLess(self.box("results")[1], 300)
        self.assertIsNone(ws.strips["operations"].point)  # it stands alone, in the place of the whole bar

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

    def selected(self):
        """The buttons for the selection on the Edit card, by what a click does: (words, the small cross)."""
        shown, rest = [], [self.ws.main.body]
        while rest:
            for widget in rest.pop().winfo_children():
                if widget.winfo_manager():
                    rest.append(widget)
                    shown += [widget] if isinstance(widget, cw.tk.Button) else []
        words = next((w for w in shown if str(w["text"]).startswith("Selected")), None)
        cross = next((w for w in shown if ui.tip_of(w) == hint("bar.deselect")), None)
        return words, cross

    def test_the_row_is_as_wide_in_every_tool_and_edit_s_card_says_how_much_is_selected(self):
        self.service.bridge.selection_area = ("doc", "4.6%")
        places = set()
        for mode in ("remove", "fill", "expand", "generate", "select"):
            with self.subTest(mode=mode):
                self.assertTrue(self.ws.navigate(mode))
                self.ws.sync()
                strip, engine = self.ws.strips["operations"], self.ws.strips["engine"]
                self.assertEqual((strip.dw, strip.dh), canvas_strip.SIZES["operations"])
                self.assertFalse([t for t in texts(strip) if t.startswith("Selected")])
                self.assertEqual(engine.point[0], strip.point[0] + strip.width + canvas_layout.GAP)
                places.add(strip.point[0])
        self.assertEqual(len(places), 1)  # it does not go to and fro between the tools either
        self.assertTrue(self.ws.navigate("fill"))
        self.ws.sync()
        words, cross = self.selected()
        self.assertEqual(words["text"], "Selected: 4.6%")
        self.assertIn("Click to correct the edge", ui.tip_of(words))
        with patch.object(self.ws, "panel") as panel:
            words.invoke()
            panel.assert_called_once_with("refine")
        self.assertEqual(self.ws._pick_tool, "mask")
        with patch.object(self.ws, "_editor") as editor:
            cross.invoke()
            editor.assert_called_once_with("deselect", self.pc["documentKey"])
        self.pc["selection"] = None
        self.ws.sync()
        self.assertEqual(self.selected(), (None, None))

    def test_the_small_cross_on_the_remove_bar_takes_the_selection_away(self):
        self.ws.sync()
        for compact in (False, True):
            with self.subTest(compact=compact):
                self.bar.prefs["canvasCompact"] = compact
                self.ws.sync()
                strip = self.ws.strips["remove"]
                x, y, w, h, *_ = next(hit for hit in strip.hits if hit[4] == "deselect")
                with patch.object(self.ws, "_editor") as editor:
                    strip._down(event(x + w // 2, y + h // 2))
                    strip._up(event(x + w // 2, y + h // 2))
                    editor.assert_called_once_with("deselect", self.pc["documentKey"])
        self.pc["selection"] = None
        self.ws.sync()
        self.assertNotIn("deselect", [hit[4] for hit in strip.hits])

    def test_the_cross_stays_where_it_is_when_the_figure_comes(self):
        """It ran away from under the pointer, and the click hit the words: a mask to refine, for somebody who wanted nothing selected."""
        places = {}
        for area in ("", "4.6%", "55.6%"):
            self.service.bridge.selection_area = ("doc", area) if area else None
            for mode in ("remove", "fill"):
                self.assertTrue(self.ws.navigate(mode))
                for compact in (False, True):
                    self.bar.prefs["canvasCompact"] = compact
                    self.ws.sync()
                    if mode == "remove":
                        x = next(hit for hit in self.ws.strips["remove"].hits if hit[4] == "deselect")[0]
                    else:
                        self.ws.main.window.update_idletasks()
                        x = self.selected()[1].winfo_x()
                    places.setdefault((mode, compact), set()).add(x)
        self.assertEqual({key: len(found) for key, found in places.items()}, dict.fromkeys(places, 1), places)

    def test_in_a_narrow_window_edit_s_words_have_a_row_of_their_own(self):
        self.service.bridge.selection_area = ("doc", "4.6%")
        self.fixture.tether.rect.return_value = (0, 0, 780, 700)
        self.pc.pop("chrome")
        self.assertTrue(self.ws.navigate("fill"))
        self.ws.sync()
        strip = self.ws.strips["operations"]
        self.assertEqual((strip.dw, strip.dh), canvas_strip.COMPACT_TOOLS)
        self.assertEqual(self.selected()[0]["text"], "Selected: 4.6%")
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
        self.assertEqual(labels[:2], [canvas_save.MENU, canvas_bar.EDGES_MENU])  # 0.57: the way to save comes first
        with patch.object(self.ws, "_editor") as editor:
            menu_.invoke(2)
        editor.assert_called_once_with("edges", self.pc["documentKey"])
        with patch.object(self.ws, "panel") as panel:
            menu_.invoke(0)
        panel.assert_called_once_with("save")
        with patch.object(canvas_bar.uncover, "outline_hidden", return_value=True), \
                patch.object(cw, "popup", side_effect=lambda _w, m, **_k: shown.append(m)):
            self.ws.context_menu("remove", strip.cv, SimpleNamespace(x_root=0, y_root=0))
        self.addCleanup(lambda: shown[1].winfo_exists() and shown[1].destroy())
        self.assertEqual(shown[1].entrycget(2, "label"), canvas_bar.EDGES_BACK)

    def test_a_pinned_bar_brings_the_tools_along(self):
        self.ws.pins["remove"] = [0.3, 0.4]  # as a version up to 0.56 saved it
        self.ws.last_layout = None
        self.ws.sync()
        ops, remove = self.box("operations"), self.box("remove")
        self.assertEqual((ops[0], ops[3] + canvas_layout.GAP), (remove[0], remove[1]))
        self.assertEqual(remove[:2], (round(0.3 * (1920 - 666)), round(0.4 * (1080 - 116))))
        self.assertEqual(set(self.ws.pins), {canvas_layout.PLACE})
        self.assertEqual(set(self.bar.prefs["canvasPins"]), {canvas_layout.PLACE})  # and is saved as one from now on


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
