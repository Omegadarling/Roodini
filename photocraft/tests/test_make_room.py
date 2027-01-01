# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The photo makes room for the toolbars (make_room): the sums, with the numbers PhotoCraft 0.25 gave on a small laptop
screen, and when the view is set and when it never is. A stand-in for PhotoCraft holds the view; no window, no network."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_canvas_bar as canvas  # noqa: E402
from roodini_photocraft import canvas_bar, canvas_layout, canvas_select_bar, engine_link, make_room, menu, scale  # noqa: E402
from roodini_photocraft.bridge import PhotoCraftBridge  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.make_room import STRIP, Block, closer_view, lies, room_for, spot_view  # noqa: E402

CANVAS, WINDOW = [72.0, 100.0, 1204.0, 800.0], [1536.0, 824.0]
PHOTO = 1536, 1024
OPENED = {"zoom": 0.5, "center": [784.0, 528.0]}  # as PhotoCraft showed a photo of that size right after opening it
FITTED = {"zoom": 0.646484375, "center": [780.3746337890625, 524.3746337890625]}  # after Fit on Screen
ZOOMED_OUT = {"zoom": 0.5, "center": FITTED["center"]}  # Ctrl and minus after that


def view(lay=OPENED, **changes):
    return {"document": [0, "Lake.jpg"], "canvas": CANVAS, "window": WINDOW, "ppp": 1.0, "rulers": None, **lay, **changes}


def boxes(*parts):
    return tuple(tuple(float(n) for n in part) for part in parts)


# The block at the lower edge, as it lies there: the row with the computer over the work of any tool, and the results.
LOW = Block(boxes((175, 506, 1085, 560), (175, 570, 841, 774)), boxes((320, 564, 940, 774)), 10.0)
# A screen of 1920 x 1080: there is room for the photo, the strip under it and the block.
WIDE = {"canvas": [72.0, 100.0, 1588.0, 1016.0], "window": [1920.0, 1040.0], "zoom": 0.8, "center": [768 + 8 / 0.8, 512 + 8 / 0.8]}
WIDE_LOW = Block(boxes((367, 740, 1277, 794), (367, 804, 1033, 990)), boxes((512, 780, 1132, 990)), 10.0)


def clear(one, other):
    return one[2] <= other[0] or other[2] <= one[0] or one[3] <= other[1] or other[3] <= one[1]


class TheSums(unittest.TestCase):
    def test_what_photocraft_shows_in_the_middle(self):
        for lay in (OPENED, FITTED):
            self.assertTrue(lies(view(lay), PHOTO).centred, lay)
        # Without its scroll bars, as in full screen; with its rulers, of which nobody has heard yet, and once they are known.
        self.assertTrue(lies(view({"zoom": 0.5, "center": [768.0, 512.0]}), PHOTO).centred)
        ruled = {"zoom": 0.5, "center": [784.0 - 18, 528.0 - 18]}
        self.assertTrue(lies(view(ruled), PHOTO).centred)
        self.assertTrue(lies(view(OPENED, rulers=True), PHOTO).centred)
        # Zoomed out from Fit on Screen, moved by hand, or larger than the canvas: the person's own.
        for lay in (ZOOMED_OUT, {"zoom": 0.5, "center": [784.0, 560.0]}, {"zoom": 1.0, "center": [776.0, 520.0]}):
            self.assertFalse(lies(view(lay), PHOTO).centred, lay)
        self.assertIsNone(lies(None, PHOTO))
        self.assertIsNone(lies(view(), (0, 0)))
        self.assertIsNone(lies({"zoom": 0.5}, PHOTO))

    def test_the_photo_and_the_strip_under_it_lie_free(self):
        now = lies(view(WIDE), PHOTO)
        self.assertTrue(now.centred)
        found = room_for(now, WIDE_LOW, STRIP, now.scale)
        photo = found.photo
        self.assertTrue(make_room.SMALLEST * 0.8 < found.scale < 0.8, found.scale)
        for part in (*WIDE_LOW.solid, *WIDE_LOW.tall):
            self.assertTrue(clear(photo, part), (photo, part))
        strip = make_room._strip(photo, STRIP)
        for part in WIDE_LOW.solid:
            self.assertTrue(clear(strip, part), (strip, part))
        self.assertTrue(now.canvas[0] < photo[0] and now.canvas[1] < photo[1] and photo[2] < now.canvas[2])
        self.assertAlmostEqual((photo[0] + photo[2]) / 2, now.home[0], places=3)  # in the middle, as it was
        self.assertAlmostEqual((photo[2] - photo[0]) / (photo[3] - photo[1]), 1.5)
        self.assertGreater(photo[2] - photo[0], make_room.LARGE)
        # Without the strip there is more room for it.
        self.assertGreater(room_for(now, WIDE_LOW, None, now.scale).scale, found.scale)

    def test_on_a_laptop_the_photo_comes_first_and_the_strip_lies_out_of_sight(self):
        """1536 x 864, what most laptops show. The strip's room made the photo a fifth smaller, and people have to paint on it."""
        now = lies(view(), PHOTO)
        found = room_for(now, LOW, STRIP, now.scale)
        self.assertTrue(all(clear(found.photo, part) for part in (*LOW.solid, *LOW.tall)))
        strip, row = make_room._strip(found.photo, STRIP), LOW.solid[0]
        self.assertTrue(row[0] <= strip[0] and row[1] <= strip[1] and strip[2] <= row[2] and strip[3] <= row[3], (strip, row))
        with patch.object(make_room, "LARGE", 0):
            self.assertGreater(found.scale / room_for(now, LOW, STRIP, now.scale).scale, 1.1)

    def test_nothing_happens_where_nothing_is_covered(self):
        small = lies(view({"zoom": 0.5, "center": [216.0, 36.0]}), (400, 40))
        found = room_for(small, LOW, STRIP, small.scale)
        self.assertEqual((found.scale, found.center), (small.scale, small.center))
        nowhere = room_for(lies(view(), PHOTO), Block((), (), 10.0), STRIP, 0.5)
        self.assertEqual((nowhere.scale, nowhere.center), (0.5, (784.0, 528.0)))  # back to PhotoCraft's own view

    def test_never_larger_than_photocraft_showed_it_and_not_much_smaller(self):
        high = Block(boxes((175, 300, 1085, 354), (175, 364, 841, 568)), (), 10.0)  # right across the middle
        now = lies(view(), PHOTO)
        self.assertIsNone(room_for(now, high, STRIP, now.scale))
        for block in (LOW, LOW._replace(tall=())):
            self.assertLessEqual(room_for(now, block, STRIP, 0.4).scale, 0.4)

    def test_a_tall_card_of_results_gives_way_before_the_photo_stays_covered(self):
        tall = LOW._replace(tall=boxes((175, 330, 1085, 778)))
        found = room_for(lies(view(), PHOTO), tall, STRIP, 0.5)
        self.assertTrue(all(clear(found.photo, part) for part in tall.solid))

    def test_in_a_small_window_the_photo_comes_before_photocraft_s_strip(self):
        """1366 x 768 with a taskbar, the screen of many a cheap laptop."""
        now = lies(view({"zoom": 0.5, "center": [784.0, 528.0]}, canvas=[72.0, 100.0, 1034.0, 704.0], window=[1366.0, 728.0]), PHOTO)
        self.assertTrue(now.centred)
        block = Block(boxes((90, 410, 1000, 464), (90, 474, 756, 678)), (), 10.0)
        opened, fitted = (room_for(now, block, STRIP, most) for most in (0.5, 0.574))
        self.assertTrue(all(clear(opened.photo, part) for part in block.solid))
        self.assertGreater(opened.scale, 0.55 * 0.5)
        self.assertEqual(fitted, opened)  # after Fit on Screen it lies as it did after it was opened
        results = block._replace(tall=boxes((235, 385, 855, 678)))  # higher than the row stands: reckoned with there too
        self.assertTrue(clear(room_for(now, results, STRIP, 0.5).photo, results.tall[0]))

    def test_where_there_is_no_room_the_photo_is_at_least_seen_whole(self):
        """The window was made smaller, and the view that had made room before showed a part of the photo alone."""
        across = Block(boxes((82, 250, 1180, 300), (82, 310, 1180, 480)), (), 10.0)
        cut = lies(view({"zoom": 0.33, "center": [792.0, 1200.0]}, canvas=[72.0, 100.0, 1204.0, 520.0]), PHOTO)
        self.assertFalse(cut.whole)
        found = room_for(cut, across, STRIP, 0.5)
        self.assertTrue(found.whole and found.centred)
        self.assertIsNone(room_for(found, across, STRIP, 0.5))  # and that is left alone

    def test_closer_goes_to_the_middle_and_no_farther_than_the_edges(self):
        """The view that made room has its middle far down in the photo, and PhotoCraft zooms round it: twice Ctrl and plus
        showed trousers and pavement."""
        def closer(zoom, thing=None):
            now = lies(view({"zoom": zoom, "center": [789.0, 902.0]}), PHOTO)
            found = closer_view(now, thing)
            self.assertEqual(found.scale, zoom)
            return tuple(round(n, 1) for n in found.center)

        self.assertEqual(closer(0.5), (784.0, 528.0))  # as PhotoCraft shows it itself
        self.assertEqual(closer(2 / 3), (780.0, 524.0))
        self.assertEqual(closer(2.0), (772.0, 516.0))
        man = 1130, 170, 1330, 790  # at the right edge: what lies beyond it is not shown
        self.assertEqual(closer(2 / 3, man), (780.0, 524.0))  # all of the photo has room: it stays in the middle
        self.assertEqual(closer(1.0, man), (970.0, 488.0))
        self.assertEqual(closer(2.0, man), (1234.0, 484.0))
        self.assertEqual(closer(2.0, (0, 1000, 40, 1024)), (283.0, 849.0))  # where PhotoCraft itself stops at the lower edge

    def test_a_block_that_was_put_elsewhere(self):
        top = Block(boxes((213, 122, 1123, 176), (213, 186, 879, 342)), boxes((213, 122, 1123, 176), (213, 186, 879, 390)), 10.0)
        now = lies(view(), PHOTO)
        found = room_for(now, top, STRIP, now.scale)
        self.assertGreater(found.photo[1], 390)
        self.assertLess(make_room._strip(found.photo, STRIP)[3], now.canvas[3])
        side = Block(boxes((900, 122, 1200, 776)), (), 10.0)
        beside = room_for(now, side, STRIP, now.scale)
        self.assertEqual(beside.scale, 0.5)  # moved, and as large as before
        self.assertLess(beside.photo[2], 900)

    def test_an_upright_photo_stays_in_the_middle(self):
        """The computer's box begins three points lower than the row: an upright photo went to the right for that."""
        block = Block(boxes((175, 548, 841, 602), (851, 551, 1085, 599), (175, 612, 841, 768)),
                      boxes((175, 510, 841, 564), (851, 513, 1085, 561), (175, 574, 841, 778), (320, 558, 940, 768)), 10.0)
        upright = 1024, 1536
        now = lies(view({"zoom": 0.4, "center": [512 + 8 / 0.4, 768 + 8 / 0.4]}), upright)
        self.assertTrue(now.centred)
        found = room_for(now, block, STRIP, now.scale)
        self.assertAlmostEqual((found.photo[0] + found.photo[2]) / 2, now.home[0], places=3)
        self.assertTrue(all(clear(found.photo, part) for part in (*block.solid, *block.tall)))
        # Where it is much larger beside the block, as with the block at the left, it goes there.
        aside = Block(boxes((82, 250, 700, 700)), (), 10.0)
        found = room_for(now, aside, STRIP, now.scale)
        self.assertGreater(found.photo[0], 700)

    def test_a_picture_that_expand_has_made_larger_is_seen_whole(self):
        now = lies(view({"zoom": 0.374, "center": [1168.0, 839.5]}), (4400, 1024))
        found = room_for(now, LOW, STRIP, 0.5)
        self.assertGreater(found.photo[0], now.canvas[0])
        self.assertLess(found.photo[2], now.canvas[2])

    def test_the_changed_spot_comes_out_from_under_the_results(self):
        now = lies(view({"zoom": 1.0, "center": [566.0, 600.0]}), PHOTO)
        card, spot = (418.0, 558.0, 842.0, 776.0), (77, 672, 400, 931)
        self.assertFalse(clear(now.box(spot), card))
        found = spot_view(now, card, spot, 10.0, 26.0)
        self.assertEqual(found.scale, 1.0)  # moved, and no smaller
        self.assertTrue(clear(found.box(spot), card))
        self.assertTrue(now.canvas[1] < found.box(spot)[1])
        large = spot_view(now, card, (0, 200, 1100, 800), 10.0, 26.0)  # too large for the room beside the card
        self.assertLess(large.scale, 1.0)
        self.assertTrue(clear(large.box((0, 200, 1100, 800)), card))
        self.assertIsNone(spot_view(now, (72.0, 200.0, 1188.0, 776.0), spot, 10.0, 26.0))

    def test_a_photo_that_is_shown_whole_does_not_jump_aside_for_one_percent(self):
        """Yuki's fox, whole and in the middle over the progress card, went small into the right corner when its results came."""
        now, card = lies(view({"zoom": 0.3237, "center": [450.0, 1053.0]}), (832, 1248)), (380.0, 516.0, 872.0, 770.0)
        self.assertTrue(now.whole)
        found = spot_view(now, card, (0, 0, 832, 1248), 10.0, 26.0)
        self.assertTrue(clear(found.photo, card))
        self.assertLess(abs(found.photo[0] + found.photo[2] - now.photo[0] - now.photo[2]) / 2, 30)
        self.assertGreater(found.scale, 0.8 * now.scale)
        aside = spot_view(now, (380.0, 250.0, 872.0, 770.0), (0, 0, 832, 1248), 10.0, 26.0)  # where it would be tiny it does go
        self.assertGreater(aside.photo[0], 872)


class Thread:
    """A thread that has done its work as soon as it is started."""

    def __init__(self, target=None, args=(), **_named):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


class PhotoCraft:
    """PhotoCraft's window with one photo open, as far as it matters here."""

    def __init__(self):
        self.lay, self.size, self.canvas, self.window = dict(OPENED), PHOTO, list(CANVAS), list(WINDOW)
        self.set, self.asked, self.dialogs, self.transforms, self.selection, self.rulers = [], [], [], False, None, False
        self.strip, self.hangs = True, False
        self.name, self.path, self.tabs, self.also = "Lake.jpg", "C:/Lake.jpg", False, ()

    def call(self, method, **params):
        self.asked.append(method)
        if method == "ui.set":
            self.set.append(params)
            self.lay = {**self.lay, **params}
            return None
        if method == "ui.menu.list":
            return [{"id": "file.export.shareJpg", "enabled": not self.transforms}]
        wide, high = self.size
        return {"session": {"active": 0, "documents": [{"index": 0, "name": self.name, "width": wide, "height": high, "revision": 1}]},
                "document": {"name": self.name, "width": wide, "height": high, "revision": 1, "history": ["Open"], "layers": []},
                "views": [{**self.lay, "doc_size": [wide, high], "rotation": 0.0}], "rects": {"canvas.0": self.canvas},
                "window": {"width": self.window[0], "height": self.window[1], "pixelsPerPoint": 1.0},
                "view": {"flip_horizontal": False, "screen_mode": "standard"}, "dialogs": self.dialogs,
                "taskBar": {"enabled": self.strip, "visible": self.hangs, "rect": self._strip() if self.hangs else None}, "tool": "Move"}

    def _strip(self):
        """Its own strip hangs under the photo, wherever that lies."""
        photo = lies(view(self.lay, canvas=self.canvas, window=self.window), self.size).photo
        return list(make_room._strip(photo, STRIP))

    def run(self, command, **_params):
        self.asked.append(command)
        if command == "prefs.get":
            return {"value": self.rulers}
        raise ControlError(f"unknown command {command}")

    def look(self, pc):
        """What the watcher has seen last, into the bar's snapshot."""
        ui = self.call("ui.inspect")
        docs = ui["session"]["documents"]
        pc.update(view=menu.view_of(ui, docs[0], docs), chrome=menu.chrome_of(ui), selection=self.selection,
                  document={"index": 0, "name": self.name, "width": self.size[0], "height": self.size[1], "path": self.path})
        if self.tabs:
            pc["tabs"] = ({"index": 0, "name": self.name, "path": self.path}, *self.also)
        self.asked.clear()


class WithAPhoto(unittest.TestCase):
    """The whole Canvas bar over PhotoCraft's window: 1536 x 824 points of the screen."""

    def setUp(self):
        self.addCleanup(setattr, scale, "SCALE", scale.SCALE)
        fixture = self.fixture = canvas.CanvasTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.ws, self.service, self.pc = fixture.canvas, fixture.service, fixture.pc
        self.editor = self.service.client = PhotoCraft()
        self.service._operation_lock.locked.return_value = False
        self.hands = False
        fixture.tether.down.side_effect = lambda *_keys: self.hands
        self.window((0, 0, 1536, 824))
        fixture.bar.call_soon = lambda fn, *args: fn(*args)
        for name in ("make_room", "measure"):  # these two alone: the program has threads that never end
            thread = patch(f"roodini_photocraft.{name}.threading", SimpleNamespace(Thread=Thread))
            thread.start()
            self.addCleanup(thread.stop)

    def tearDown(self):
        del self.ws, self.service, self.pc, self.fixture

    def window(self, rect):
        self.fixture.tether.rect.return_value = self.fixture.tether.client_rect.return_value = rect

    def look(self, times=1):
        for _ in range(times):
            self.editor.look(self.pc)
            self.ws.sync()
        self.editor.look(self.pc)
        return self.editor.set

    def lies(self):
        return lies(self.pc["view"], self.editor.size)

    def assert_free(self):
        photo = self.lies().photo
        for part in self.ws._block():
            box = canvas_layout._box(part.point, self.ws._size_of(part))
            self.assertTrue(clear(photo, box), (part.name, photo, box))

    def test_a_photo_that_was_opened_makes_room_once(self):
        self.assertEqual(len(self.look()), 1)
        self.assert_free()
        self.assertEqual(self.editor.set[0], {"zoom": self.editor.lay["zoom"], "center": self.editor.lay["center"]})
        self.assertEqual(len(self.look(5)), 1)
        for mode in ("fill", "select", "generate", "expand", "remove"):  # another tool does not move it again
            self.assertTrue(self.ws.navigate(mode))
            self.assertEqual(len(self.look(2)), 1, mode)
        self.assertTrue(self.ws.navigate("fill"))
        self.look()
        self.assert_free()

    def test_a_small_laptop_at_150_percent_keeps_the_names_of_the_tools(self):
        """1920 x 1080 at 150%, what Windows proposes on 13 and 14 inches: 672 points are left above the task bar. The tools had no names."""
        scale.SCALE = 1.5
        self.editor.window, self.editor.canvas = [1280.0, 672.0], [42.0, 100.0, 948.0, 632.0]
        self.window((0, 0, 1920, 1008))
        for tool in ("remove", "fill", "expand", "generate", "select"):
            with self.subTest(tool):
                self.assertTrue(self.ws.navigate(tool))
                self.look(3)
                row = self.ws.strips["operations"]
                shown = {row.cv.itemcget(item, "text") for item in row.cv.find_all() if row.cv.type(item) == "text"}
                self.assertLessEqual({"Generate", "Select", "Edit", "Expand", "Remove"}, shown)
                for part in self.ws._block():  # and nothing lies on PhotoCraft's panels
                    left, _top, right, _bottom = canvas_layout._box(part.point, self.ws._size_of(part))
                    self.assertTrue(left >= 42 * 1.5 and right <= 948 * 1.5, (part.name, left, right))
        self.ws.navigate("remove")
        self.look(3)
        self.assert_free()

    def test_a_hidden_roodini_gives_the_photo_its_room_back(self):
        """Whoever closed the toolbars had a small photo at the top of an empty window."""
        bar, first = self.fixture.bar, dict(self.editor.lay)
        self.look(2)
        self.assertEqual(len(self.editor.set), 1)
        self.hands = True  # the button that presses the cross
        bar.hide()
        self.assertEqual(len(self.look(3)), 1)
        self.hands = False
        self.assertEqual(self.look(4)[1:], [first])
        bar.toggle_gui()  # and makes room again when Roodini is back
        self.assertEqual(len(self.look(3)), 3)
        self.assertEqual(self.editor.set[2], self.editor.set[0])
        self.assert_free()
        self.editor.lay = {"zoom": 0.7, "center": [500.0, 700.0]}  # a view of their own stays as it is
        self.look()
        bar.hide()
        self.assertEqual(len(self.look(2)), 3)

    def test_the_view_that_shows_new_results_is_roodini_s_own_too(self):
        """A date at the foot of the photo is taken out: the photo goes up from under the card, its top is cut off, and it stayed so
        for good, hidden or not."""
        first, spot = dict(self.editor.lay), [1180, 940, 1500, 1000]
        self.look(2)
        room = dict(self.editor.lay)
        card = canvas_layout._box((175, 330), (910, 448))
        for batch, hidden in ((1, True), (2, False)):
            with self.subTest(hidden=hidden):
                self.results(spot, batch=batch)
                self.look()
                self.ws.main.measure = lambda: (card[2] - card[0], card[3] - card[1])  # a high card, with a few lines under its pictures
                self.ws.main.size, self.ws.last_layout = self.ws.main.measure(), None
                self.look(2)
                self.assertFalse(self.lies().whole, self.editor.lay)
                if hidden:
                    self.fixture.bar.hide()
                    self.look(2)
                    self.assertEqual(self.editor.lay, first)
                    self.fixture.bar.toggle_gui()
                self.kept()
                self.look(3)
                self.assertEqual(self.editor.lay, room)

    def test_photocrafts_wider_scroll_bars(self):
        """Two people with bad eyes had set PhotoCraft's size to Comfortable, and no photo made room any more."""
        self.editor.lay["center"] = [n / 2 + 9 / self.editor.lay["zoom"] for n in self.editor.size]
        self.assertEqual(len(self.look()), 1)
        self.assertAlmostEqual(self.ws.room.bar, 18)
        self.assert_free()
        self.assertEqual(len(self.look(3)), 1)
        # Compact again, and then Fit on Screen.
        left, top, right, bottom = self.editor.canvas
        zoom = min((right - left - 16) / self.editor.size[0], (bottom - top - 16) / self.editor.size[1])
        self.editor.lay.update(zoom=zoom, center=[n / 2 + 8 / zoom for n in self.editor.size])
        self.assertEqual(len(self.look()), 2)
        self.assertEqual(self.ws.room.bar, 16)

    def test_as_it_was_measured_in_photocraft(self):
        """6000 x 4000 in a window of 1920 x 1040, with its size at Comfortable."""
        seen = {"canvas": [88.0, 118.0, 1577.0, 1010.0], "window": [1920.0, 1040.0], "zoom": 0.1666666716337204, "center": [3054.0, 2054.0], "ppp": 1.0}
        room, size = self.ws.room, (6000, 4000)
        self.assertFalse(lies(seen, size).centred)
        room._measure_bars(seen, size, False)  # a view of the person's own can lie like that
        self.assertEqual(room.bar, 16)
        room._measure_bars(seen, size, True)
        self.assertTrue(lies(seen, size, room.bar).centred)
        for center in ([3090.0, 2090.0], [3054.0, 2020.0], [3000.0, 2000.0]):
            room.bar = 16
            room._measure_bars({**seen, "center": center}, size, True)
            self.assertEqual(room.bar, 16)

    def test_a_view_of_the_person_s_own_stays_theirs_under_new_results(self):
        self.look(2)
        self.editor.lay = {"zoom": 1.0, "center": [566.0, 600.0]}
        self.look()
        self.results([300, 700, 560, 931])
        self.assertEqual(len(self.look(3)), 2)  # it comes out from under the card
        self.fixture.bar.hide()
        self.assertEqual(len(self.look(3)), 2)

    def test_hidden_during_a_job_it_gets_its_room_back_once_that_is_over(self):
        first = dict(self.editor.lay)
        self.look(2)
        self.service.busy.return_value = True
        self.fixture.bar.hide()
        self.editor.asked.clear()
        for _ in range(3):
            self.ws.sync()
        self.assertEqual((self.editor.asked, len(self.editor.set)), ([], 1))  # and PhotoCraft is not asked meanwhile
        self.service.busy.return_value = False
        self.assertEqual(self.look(4)[1:], [first])

    def test_results_that_came_while_it_was_hidden_get_the_same_room(self):
        """The photo had its size back by then, and was only pushed aside: their card lay on its lower part."""
        self.look(2)
        room = dict(self.editor.lay)
        self.fixture.bar.hide()
        self.look(2)
        self.results([1180, 940, 1500, 1000])
        self.look()
        self.fixture.bar.toggle_gui()
        self.look(3)
        card = self.ws.main
        self.assertTrue(clear(self.lies().photo, canvas_layout._box(card.point, card.size)))
        self.assertTrue(self.lies().whole)
        self.kept()
        self.look(3)
        self.assertEqual(self.editor.lay, room)

    def test_each_photo_gets_its_room_back_when_it_comes_to_the_front(self):
        first = dict(self.editor.lay)
        self.look(2)
        small = dict(self.editor.lay)
        self.editor.name, self.editor.path, self.editor.lay = "Dog.jpg", "C:/Dog.jpg", dict(OPENED)
        self.look(2)
        now = [100.0]
        with patch.object(make_room.time, "monotonic", lambda: now[0]):
            self.fixture.bar.hide()
            self.look()
            self.assertEqual(self.editor.lay, first)
            now[0] += 2
            self.editor.name, self.editor.path, self.editor.lay = "Lake.jpg", "C:/Lake.jpg", small
            self.look()
            self.assertEqual(self.editor.lay, first)

    def test_what_stands_in_the_way_while_it_is_hidden_is_not_asked_about_all_the_time(self):
        first = dict(self.editor.lay)
        self.look(2)
        now = [100.0]
        with patch.object(make_room.time, "monotonic", lambda: now[0]):
            self.fixture.bar.hide()
            self.editor.dialogs = [{"title": "Levels"}]
            self.editor.look(self.pc)
            self.ws.sync()
            self.assertEqual(self.editor.asked, [])  # the watcher has seen it already
            self.editor.dialogs, self.editor.transforms, asked = [], True, 0  # this only PhotoCraft's menus tell
            for _ in range(240):  # a minute
                now[0] += 0.25
                self.editor.look(self.pc)
                self.ws.sync()
                asked += "ui.menu.list" in self.editor.asked
            self.assertTrue(8 <= asked <= 12, asked)
            self.editor.transforms = False
            now[0] += make_room.PATIENT
            self.look()
            self.assertEqual(self.editor.lay, first)

    def test_the_computer_is_not_ready_while_the_first_pick_waits_for_the_ai(self):
        """"This computer, ready" stood beside "Finding it… 1 min 32 s"."""
        ready = engine_link.Computer(engine_link.READY, "ready", "The AI engine on this computer is ready.", "This computer", "own")
        self.fixture.bar.computer = lambda *_a: ready
        with patch.object(canvas_select_bar, "not_ready") as not_ready:
            for waits, mode, words in ((canvas_select_bar.GETTING_READY, "select", canvas_select_bar.GETTING_READY[0]), (None, "select", "ready"),
                                       (canvas_select_bar.GETTING_READY, "remove", "ready")):
                not_ready.return_value = waits
                for selection in ([10, 10, 50, 50], None):  # mostly nothing is selected yet
                    pc = {**self.pc, "selection": selection}
                    self.assertEqual(canvas_bar.describe(self.fixture.bar, pc, 4, False, mode).status, words)

    def test_a_line_beside_the_bar_finds_its_place_anew(self):
        """It comes with the photo, before that has made room, and lay on it for good."""
        self.editor.hangs = True  # and where the strip was, under the photo, is no place for the line either
        self.editor.look(self.pc)
        with patch.object(canvas_layout, "floating", return_value=(400, 300)):  # where there was least of the photo then
            self.ws.notice("Paint over what should go, shadow included. Then press Remove.")
            self.ws.sync()
        self.assertEqual((self.ws.toast.point, len(self.editor.set)), ((400, 300), 1))
        self.look(4)
        note, photo = self.ws.toast, self.ws.room.photo_on_screen(self.pc)
        self.assertTrue(clear(canvas_layout._box(note.point, note.size), photo), (note.point, note.size, photo))
        place = note.point
        self.editor.lay = {"zoom": 0.7, "center": [500.0, 700.0]}  # from then on it stays, whatever the person does with the photo
        self.look(3)
        self.assertEqual(self.ws.toast.point, place)

    def test_the_buttons_after_keep_lie_under_the_bar_on_a_laptop(self):
        """They are taller than what the canvas has left there, by a few points, and lay on the photo instead."""
        sizes = {"operations": (666, 54), "engine": (234, 48), "remove": (666, 116)}
        points = {"operations": (175, 526), "engine": (851, 529), "remove": (175, 590)}
        photo, area, size = (327, 111, 933, 515), (72, 101, 1188, 785), (596, 84)
        for name in ("said", "notice"):
            _x, y = canvas_layout.floating((0, 0, 1536, 824), size, name, {}, sizes, points, avoid=[(479, 527, 781, 563)], photo=photo, area=area)
            self.assertEqual(y, 716)
            self.assertLessEqual(y + size[1], 824)

    def test_a_view_the_person_has_chosen_is_never_touched(self):
        for lay in (ZOOMED_OUT, {"zoom": 1.0, "center": [300.0, 400.0]}, {"zoom": 0.3, "center": [768.0, 700.0]}):
            with self.subTest(lay=lay):
                self.editor.lay = dict(lay)
                self.assertEqual(self.look(3), [])
        # Nor is one that they have chosen after the photo had made room, whatever becomes of the window then.
        self.editor.lay = dict(OPENED)
        self.look()
        self.editor.lay = {"zoom": 0.7, "center": [500.0, 700.0]}  # with the wheel: round the pointer
        self.assertEqual(len(self.look(3)), 1)
        self.window((0, 0, 1400, 824))
        self.editor.window[0], self.editor.canvas[2] = 1400.0, 1068.0
        self.assertEqual(len(self.look(3)), 1)

    def closer(self, zoom):
        """Ctrl and plus, or 100% in the View menu: PhotoCraft keeps the middle of its canvas."""
        self.editor.lay = dict(self.editor.lay, zoom=zoom)

    def test_whoever_zooms_in_from_there_sees_the_middle_of_the_photo(self):
        self.look()
        first = dict(self.editor.lay)
        self.assertGreater(first["center"][1], 800)  # far down in the photo
        self.closer(1 / 3)
        self.assertEqual(len(self.look(3)), 1)  # all of it is still to be seen
        self.closer(0.5)
        self.assertEqual(self.look(3)[1:], [{"center": [784.0, 528.0]}])
        self.closer(2 / 3)  # it stays in the middle from now on
        self.assertEqual(len(self.look(3)), 2)
        # The view is theirs now, also farther away again, where the whole photo lies in the middle as PhotoCraft would show it itself.
        self.closer(0.5)
        self.assertEqual(len(self.look(3)), 2)
        self.assertTrue(self.lies().centred)
        self.window((0, 0, 1536, 700))
        self.editor.window[1], self.editor.canvas[3] = 700.0, 676.0
        self.assertEqual(len(self.look(3)), 2)
        self.window((0, 0, 1536, 824))
        self.editor.window[1], self.editor.canvas[3] = 824.0, 800.0
        self.look()
        self.editor.lay = dict(FITTED)  # until they ask for the whole of it
        self.assertEqual(len(self.look(3)), 3)
        self.assert_free()

    def test_a_photo_that_is_opened_again_makes_room_again(self):
        tab = {"index": 0, "name": "Lake.jpg", "path": "C:/Lake.jpg"}
        self.pc["tabs"] = (tab,)
        self.look()
        self.closer(0.5)
        self.assertEqual(len(self.look(2)), 2)
        document = self.pc["document"]
        self.pc.update(tabs=(), document=None)
        self.ws.sync()
        self.pc.update(tabs=(tab,), document=document)
        self.assertEqual(self.editor.lay, OPENED)
        self.assertEqual(len(self.look(2)), 3)
        self.assert_free()
        # Where the list of the tabs knows less of the file than the picture itself does, its view is not forgotten.
        self.pc["tabs"] = (dict(tab, path=""),)
        self.closer(0.5)
        self.assertEqual(self.look(3)[3:], [{"center": [784.0, 528.0]}])

    def test_and_what_they_have_selected_comes_to_the_middle(self):
        self.look()
        self.editor.selection = [1130, 170, 200, 620]
        self.closer(2 / 3)
        self.assertEqual(self.look(3)[1:], [{"center": [780.0, 524.0]}])
        self.closer(1.0)
        self.assertEqual(self.look(3)[2:], [{"center": [970.0, 488.0]}])
        self.editor.lay["center"] = [600.0, 488.0]  # they go elsewhere, and come closer there
        self.look(2)
        self.closer(2.0)
        self.assertEqual(len(self.look(3)), 3)

    def test_the_next_step_closer_comes_before_the_answer(self):
        self.look()
        self.closer(0.5)
        self.editor.look(self.pc)
        self.closer(1.0)  # pressed again since the last look
        self.ws.sync()
        self.assertEqual(self.editor.lay, {"zoom": 1.0, "center": [776.0, 520.0]})  # the zoom is not taken back
        self.assertEqual(len(self.look(3)), 2)

    def test_a_step_closer_while_photocraft_is_busy_is_given_up_after_a_while(self):
        self.look()
        self.closer(1.0)
        self.editor.transforms = True
        now = [100.0]
        with patch.object(make_room.time, "monotonic", lambda: now[0]), patch.object(self.ws.room, "_ask", wraps=self.ws.room._ask) as ask:
            for _ in range(30):
                now[0] += 1.1
                self.look()
            self.assertEqual(ask.call_count, make_room.TRIES)
            self.editor.transforms = False
            self.assertEqual(len(self.look(3)), 1)  # long after it the photo does not jump any more

    def test_fit_on_screen_and_another_window_ask_for_room_again(self):
        self.look()
        first = dict(self.editor.lay)
        self.editor.lay = dict(FITTED)
        self.assertEqual(len(self.look(2)), 2)
        self.assert_free()
        self.assertAlmostEqual(self.editor.lay["zoom"], first["zoom"], places=3)
        self.window((0, 0, 1536, 760))
        self.editor.window[1], self.editor.canvas[3] = 760.0, 736.0
        self.assertEqual(len(self.look(2)), 3)
        self.assertLess(self.editor.lay["zoom"], first["zoom"])
        self.assert_free()

    def test_after_a_very_small_window_the_photo_is_as_large_as_before(self):
        """There it lies whole in the middle, and that was taken for PhotoCraft's own view of it."""
        self.look()
        first = dict(self.editor.lay)
        self.window((0, 0, 1000, 560))
        self.editor.window, self.editor.canvas = [1000.0, 560.0], [72.0, 100.0, 668.0, 536.0]
        self.look(3)
        self.assertTrue(self.lies().centred)
        self.window((0, 0, 1536, 824))
        self.editor.window, self.editor.canvas = list(WINDOW), list(CANVAS)
        self.look(3)
        self.assertAlmostEqual(self.editor.lay["zoom"], first["zoom"], places=3)
        self.assert_free()

    def test_a_picture_that_is_saved_under_another_name_is_the_same(self):
        """Keep, save as a PhotoCraft file, zoom in to check: that showed the foot of the photo."""
        names = ("C:/Lake.jpg", "Lake.jpg"), ("C:/new/Lake.jpg", "Lake.jpg"), ("C:/new/Lake edited.pcraft", "Lake edited.pcraft")
        for path, name in names[1:]:
            with self.subTest(path):
                self.editor.path, self.editor.name = names[0]
                self.editor.lay, self.editor.tabs = dict(OPENED), True
                self.look(2)
                self.editor.path, self.editor.name = path, name
                count = len(self.look(2))
                self.window((0, 0, 1536, 760))
                self.editor.window[1], self.editor.canvas[3] = 760.0, 736.0
                self.assertEqual(len(self.look(2)), count + 1)
                self.assert_free()
                self.closer(1.0)
                self.assertEqual(self.look(3)[count + 1:], [{"center": [776.0, 520.0]}])
                self.window((0, 0, 1536, 824))
                self.editor.window[1], self.editor.canvas[3] = 824.0, 800.0

    def test_an_unsaved_picture_keeps_its_view_when_the_tab_before_it_is_closed(self):
        """It has another number then. Most people go to that tab first and close it there."""
        room, document = self.ws.room, {"index": 1, "name": "Untitled-1", "path": ""}
        for front in (True, False):
            with self.subTest(closed_in_front=front):
                self.editor.lay, self.editor.tabs = dict(OPENED), True
                self.editor.name, self.editor.path, self.editor.also = "Untitled-1", "", ()
                self.look(2)
                mine, kept = dict(self.editor.lay), room.kept.pop((0, "Untitled-1"))
                room.kept[1, "Untitled-1"] = kept  # as if it had been the second tab all along
                room._seen = room._seen._replace(key=(1, "Untitled-1"))
                if front:
                    self.editor.name, self.editor.path, self.editor.also = "Lake.jpg", "C:/Lake.jpg", (document,)
                    self.editor.lay = {"zoom": 0.8, "center": [500.0, 700.0]}
                    self.look(2)
                self.editor.name, self.editor.path, self.editor.also, self.editor.lay = "Untitled-1", "", (), mine
                count = len(self.look(2))
                self.window((0, 0, 1536, 700))
                self.editor.window[1], self.editor.canvas[3] = 700.0, 676.0
                self.assertEqual(len(self.look(2)), count + 1)
                self.assert_free()
                self.closer(1.0)
                self.assertEqual(self.look(3)[count + 1:], [{"center": [776.0, 520.0]}])
                self.window((0, 0, 1536, 824))
                self.editor.window[1], self.editor.canvas[3] = 824.0, 800.0

    def test_two_unsaved_pictures_of_one_name_are_not_mixed_up(self):
        room = self.ws.room
        self.look(2)
        kept = room.kept.popitem()[1]
        room.kept = {(2, "Untitled"): kept}
        room._moved_up({(0, "Untitled"), (1, "Untitled")})
        self.assertEqual(room.kept, {(2, "Untitled"): kept})

    def test_another_picture_is_not_taken_for_one_with_a_new_name(self):
        self.editor.tabs = True
        self.look(2)
        first, room = self.pc["document"], self.ws.room
        self.editor.path, self.editor.name = "C:/Other.jpg", "Other.jpg"
        self.editor.also = ({"index": 1, "name": "Lake.jpg", "path": "C:/Lake.jpg"},)  # the first is open as before
        self.look()
        self.assertIn(room._key(first), room.kept)
        self.assertNotIn(room._key(self.pc["document"]), room.kept)

    def test_the_block_is_put_elsewhere(self):
        self.look()
        self.ws.dock(0.5, 0)
        self.assertEqual(len(self.look(2)), 2)
        self.assert_free()
        self.assertGreater(self.lies().photo[1], 300)
        # Out of the way of the photo as PhotoCraft had shown it: it gets that view back.
        self.editor.size = (500, 400)
        self.editor.lay = {"zoom": 1.0, "center": [258.0, 208.0]}
        count = len(self.look(2))
        self.assertEqual(count, 3)
        self.ws.row_parts, self.ws.pins = {}, {canvas_layout.PLACE: [0.0, 0.0]}
        self.window((0, 0, 1536, 824))
        self.ws.last_layout = None
        self.look(2)
        self.assertLessEqual(self.editor.lay["zoom"], 1.0)
        self.assert_free()

    def test_never_while_something_else_goes_on(self):
        def job(on):
            self.service.busy.return_value = on

        def dialog(on):
            self.editor.dialogs = [{"id": 1}] if on else []

        for name, step in {"a mouse button": lambda on: setattr(self, "hands", on), "a job": job, "a dialog": dialog,
                           "a command": lambda on: self.service._operation_lock.locked.configure_mock(return_value=on),
                           "the lesson": lambda on: self.leads.configure_mock(return_value=on)}.items():
            with self.subTest(name), patch("roodini_photocraft.guide_card.leads", return_value=False) as self.leads:
                self.editor.lay, count = dict(OPENED), len(self.editor.set)
                self.ws.room.kept.clear()
                step(True)
                self.assertEqual(len(self.look(3)), count, name)
                self.assertEqual([asked for asked in self.editor.asked if asked != "ui.inspect"], [], "it does not even ask")
                step(False)
                self.assertEqual(len(self.look(2)), count + 1, name)

    def test_what_only_photocraft_knows_is_asked_before_the_view_is_set(self):
        self.editor.transforms = True  # it tells of a transform in its menus alone
        now = [100.0]
        with patch.object(make_room.time, "monotonic", lambda: now[0]):
            for _ in range(8):
                self.assertEqual(self.look(3), [])
                now[0] += 0.4
            log = [call.args for call in self.service.app.log.info.call_args_list if "make room" in call.args[0]]
            self.assertEqual(len(log), 1)  # said once, however often it is tried
            self.editor.transforms = False
            now[0] += 2
            self.assertEqual(len(self.look()), 1)
        # Without an end it gives up, until something changes.
        self.editor.lay, self.editor.transforms = dict(OPENED), True
        self.ws.room.kept.clear()
        with patch.object(make_room.time, "monotonic", lambda: now[0]), patch.object(self.ws.room, "_ask", wraps=self.ws.room._ask) as ask:
            for _ in range(30):
                now[0] += 1.1
                self.look()
            self.assertEqual(ask.call_count, make_room.TRIES)

    def test_with_rulers_the_photo_is_as_free(self):
        self.editor.rulers = True
        self.editor.lay = {"zoom": 0.5, "center": [784.0 - 18, 528.0 - 18]}
        self.assertEqual(len(self.look(3)), 1)
        self.assertEqual(self.editor.asked, [])

    def test_the_tick_in_toolbar_placement(self):
        self.ws.panel("layout")
        tick = next(w for w in self.widgets(self.ws.side.body) if w.winfo_class() == "Checkbutton" and "photo" in w["text"])
        self.assertTrue(self.ws.room.on)
        self.assertEqual(len(self.look()), 1)
        tick.invoke()
        self.assertIs(self.fixture.bar.prefs[make_room.PREF], False)
        self.editor.lay = dict(OPENED)
        self.assertEqual(len(self.look(3)), 1)
        self.ws.panel("layout")
        self.assertEqual(len(self.look(3)), 1)

    def test_where_photocraft_s_window_is_not_known_nothing_is_promised(self):
        """macOS and Linux."""
        self.fixture.bar.tied = False
        self.ws.last_layout = None
        self.assertEqual(self.look(3), [])
        self.ws.panel("layout")
        ticks = [w["text"] for w in self.widgets(self.ws.side.body) if w.winfo_class() == "Checkbutton"]
        self.assertEqual([text.strip() for text in ticks], ["Compact toolbar", "Remember positions"])
        self.results([300, 700, 560, 931])
        self.assertEqual(self.look(3), [])

    @staticmethod
    def widgets(body):
        found = list(body.winfo_children())
        for widget in found:
            found += widget.winfo_children()
        return found

    # after Expand, and when results come

    def results(self, spot, batch=1):
        service = self.service
        service.layers = [SimpleNamespace(label="Edit", origin=SimpleNamespace(width=24, height=24), rgba=bytes(24 * 24 * 4))]
        service.image = SimpleNamespace(index=0, name="Lake.jpg")
        service.state.snapshot.return_value = {"state": "done", "kind": "fill", "variations": ["Edit"], "variationSet": batch, "shown": 0,
                                               "spot": spot}

    def kept(self):
        self.service.layers = []
        self.service.state.snapshot.return_value = {"state": "idle", "variations": []}

    def test_expand_s_result_is_seen_whole_and_gets_its_place_once_it_is_kept(self):
        self.look()
        self.editor.size, self.editor.lay = (2336, 1024), dict(self.editor.lay)  # PhotoCraft keeps the view, and the new part is hidden
        self.results([1488, 0, 2336, 1024])
        self.look(2)
        photo, card = self.lies().photo, self.ws.main
        self.assertTrue(clear(photo, canvas_layout._box(card.point, card.size)))
        self.kept()
        self.look(2)
        self.assert_free()
        self.assertTrue(self.lies().whole)

    def test_the_photo_moves_out_from_under_new_results_and_their_card_stays(self):
        self.editor.lay = {"zoom": 1.0, "center": [566.0, 600.0]}  # the person has zoomed in
        self.results([1400, 0, 1500, 60])
        self.look()
        usual = self.ws.main.point
        self.assertEqual(self.editor.set, [])  # nothing of it lies under the card
        self.results([300, 700, 560, 931], batch=2)
        self.assertEqual(len(self.look(3)), 1)
        self.assertEqual(self.ws.main.point, usual)
        self.assertEqual(self.editor.lay["zoom"], 1.0)
        self.assertTrue(clear(self.lies().box((300, 700, 560, 931)), canvas_layout._box(usual, self.ws.main.size)))
        self.assertEqual(len(self.look(3)), 1)  # once: whoever moves it back wants it so
        self.editor.lay = {"zoom": 1.0, "center": [566.0, 600.0]}
        self.assertEqual(len(self.look(3)), 1)
        self.assertEqual(self.ws.main.point, usual)

    def taller(self, by=47):
        """The results' card has got more lines, as after "2 more"."""
        card = self.ws.main
        size = card.size[0], card.size[1] + by
        card.measure = lambda: size
        card.size, self.ws.last_layout = size, None

    def theirs_stays(self, change):
        """Results came at 100%, the person has zoomed in on them, and then ``change`` happens."""
        self.editor.lay = {"zoom": 1.0, "center": [566.0, 600.0]}
        self.results([300, 700, 560, 931])
        self.assertEqual(len(self.look(3)), 1)
        self.closer(2.0)
        self.look(3)
        theirs = dict(self.editor.lay)
        change()
        self.assertEqual(len(self.look(3)), 1)
        self.assertEqual(self.editor.lay, theirs)

    def test_a_view_that_was_chosen_since_stays_when_their_card_grows(self):
        """It was moved, and made smaller."""
        self.theirs_stays(self.taller)

    def test_a_view_that_was_chosen_since_stays_in_a_smaller_window(self):
        def smaller():
            self.window((0, 0, 1536, 700))
            self.editor.window[1], self.editor.canvas[3] = 700.0, 676.0

        self.theirs_stays(smaller)

    def test_a_view_nobody_has_touched_goes_along_with_their_card(self):
        self.editor.lay = {"zoom": 1.0, "center": [566.0, 600.0]}
        spot = [300, 700, 560, 931]
        self.results(spot)
        self.assertEqual(len(self.look(3)), 1)
        self.taller()
        self.assertEqual(len(self.look(3)), 2)
        self.assertTrue(clear(self.lies().box(spot), canvas_layout._box(self.ws.main.point, self.ws.main.size)))

    def test_the_photo_was_being_moved_when_the_results_came(self):
        """The view when the hand lets go is another one than when they came: they come out from under their card all the same."""
        self.editor.lay = {"zoom": 1.0, "center": [566.0, 600.0]}
        self.hands = True
        spot = [300, 700, 560, 931]
        self.results(spot)
        self.look()
        self.editor.lay = {"zoom": 1.0, "center": [560.0, 620.0]}
        self.assertEqual(self.look(2), [])
        self.hands = False
        self.assertEqual(len(self.look(3)), 1)
        self.assertTrue(clear(self.lies().box(spot), canvas_layout._box(self.ws.main.point, self.ws.main.size)))

    def test_a_hand_that_holds_on_for_long_is_waited_for_all_the_same(self):
        """The card went to the other edge for good, and could lie on the changed spot once the photo had been moved."""
        now, spot = [100.0], [300, 700, 560, 931]
        with patch.object(make_room.time, "monotonic", lambda: now[0]):
            for batch, (held, pan, last) in enumerate(((2.5, 0, 0), (2.5, 330, 0), (5.0, 60, 0), (2.5, 60, 20)), 1):
                with self.subTest(held=held, pan=pan, last=last):
                    self.kept()
                    self.ws.room.kept.clear()
                    self.editor.lay = {"zoom": 1.0, "center": [566.0, 600.0]}
                    self.look(2)
                    count = len(self.editor.set)
                    self.hands = True
                    self.results(spot, batch=batch)
                    self.look()
                    usual, steps = self.ws.main.point, round(held / 0.25)
                    for step in range(1, steps + 1):
                        now[0] += 0.25
                        self.editor.lay = {"zoom": 1.0, "center": [566.0, 600.0 + pan * step / steps]}
                        self.look()
                    self.assertLess(self.ws.main.point[1], usual[1] - 200)  # the card makes room meanwhile
                    self.assertEqual(len(self.editor.set), count)
                    self.hands = False
                    self.editor.lay = {"zoom": 1.0, "center": [566.0, 600.0 + pan + last]}  # moved on since the last look
                    self.ws.sync()
                    for _ in range(4):
                        now[0] += 0.4
                        self.look()
                    self.assertEqual(self.ws.main.point, usual)
                    self.assertTrue(clear(self.lies().box(spot), canvas_layout._box(usual, self.ws.main.size)))

    def test_the_card_keeps_off_the_spot_as_it_lies_once_it_is_clear_that_the_photo_stays(self):
        """They came while the person was zooming in, and the spot is too large by now to lie beside the card."""
        self.editor.lay = {"zoom": 1.0, "center": [566.0, 600.0]}
        self.hands = True
        self.results([300, 700, 560, 931])
        self.look()
        usual = self.ws.main.point
        self.editor.lay = {"zoom": 8.0, "center": [430.0, 924.75]}  # its lower end is above the card
        self.hands = False
        self.assertEqual(self.look(3), [])
        self.assertEqual(self.ws.main.point, usual)

    def test_another_picture_in_front_is_left_alone(self):
        """Its view was moved for what the results have changed in the first one."""
        lay = {"zoom": 1.0, "center": [566.0, 600.0]}
        self.editor.lay = dict(lay)
        self.results([300, 700, 560, 931])
        self.assertEqual(len(self.look(3)), 1)
        self.editor.name = "Other.jpg"  # as large, and it lies as the first one does now
        self.look()
        self.taller()
        self.assertEqual(len(self.look(3)), 1)
        # Zoomed in from the view that made room, its own middle comes to the middle.
        self.editor.lay = dict(OPENED)
        count = len(self.look(3))
        self.closer(2.0)
        self.assertEqual(self.look(3)[count:], [{"center": [772.0, 516.0]}])

    def test_while_results_wait_only_fit_on_screen_makes_room(self):
        """It is pressed to judge the whole picture, and the card lay on its lower third."""
        self.look()
        room = dict(self.editor.lay)
        self.results([1400, 0, 1500, 60])
        self.window((0, 0, 1536, 760))
        self.editor.window[1], self.editor.canvas[3] = 760.0, 736.0
        self.assertEqual(len(self.look(3)), 1)  # the view that was there before them stays
        self.window((0, 0, 1536, 824))
        self.editor.window[1], self.editor.canvas[3] = 824.0, 800.0
        self.editor.lay = {"zoom": 1.0, "center": [566.0, 600.0]}
        self.assertEqual(len(self.look(3)), 1)
        self.editor.lay = dict(FITTED)
        self.assertEqual(len(self.look(3)), 2)
        self.assert_free()
        self.assertEqual(self.editor.lay, room)
        self.kept()
        self.assertEqual(len(self.look(3)), 2)  # and it lies as well for what comes after them
        self.assert_free()

    def test_a_tall_card_of_results_is_reckoned_with_too(self):
        self.look()
        self.results([1400, 0, 1500, 60])
        self.look()
        self.ws.main.measure = lambda: (620, 360)
        self.ws.main.size, self.ws.last_layout = (620, 360), None
        self.editor.lay = dict(OPENED)
        self.look(3)
        self.assertLess(self.ws.main.point[1], 430)  # higher than the row stands
        self.assert_free()

    def test_closer_while_results_wait_goes_to_what_they_have_changed(self):
        """And beside their card: at 100% that lay on the very place that was to be judged."""
        self.look()
        self.editor.selection = [0, 0, 300, 300]
        self.results([1130, 170, 1330, 790])
        self.closer(1.0)
        (moved,) = self.look(3)[1:]
        self.assertEqual((list(moved), moved["center"][1]), (["center"], 488.0))
        self.assertLess(moved["center"][0], 970.0)  # how far depends on the card, which a Mac's letters make wider
        card = canvas_layout._box(self.ws.main.point, self.ws.main.size)
        self.assertEqual(make_room.in_sight(self.lies(), [card], (1130, 170, 1330, 790)), 1.0)
        middle = self.lies().at(1.0, (970.0, 488.0))
        self.assertLess(make_room.in_sight(middle, [card], (1130, 170, 1330, 790)), 1.0)

    def test_where_the_photo_cannot_move_the_card_does(self):
        self.editor.lay = {"zoom": 1.0, "center": [566.0, 600.0]}
        now = [100.0]
        with patch.object(make_room.time, "monotonic", lambda: now[0]):
            self.results([1400, 0, 1500, 60])
            self.look()
            usual = self.ws.main.point
            self.editor.transforms = True
            self.results([300, 700, 560, 931], batch=2)
            self.look(2)
            self.assertEqual(self.ws.main.point, usual)  # it is tried for a moment
            now[0] += make_room.WAITS + 0.1
            self.look(2)
            self.assertLess(self.ws.main.point[1], usual[1] - 200)
            self.assertEqual(self.editor.set, [])
        self.editor.transforms = False
        self.results([300, 700, 560, 931], batch=3)
        self.fixture.bar.prefs[make_room.PREF] = False  # switched off: as it was up to 0.56
        self.look(2)
        self.assertLess(self.ws.main.point[1], usual[1] - 200)
        self.assertEqual(self.editor.set, [])

    def test_it_waits_for_the_hand_that_is_at_work_when_they_come(self):
        self.editor.lay = {"zoom": 1.0, "center": [566.0, 600.0]}
        self.hands = True
        self.results([300, 700, 560, 931])
        self.assertEqual(self.look(2), [])
        point = self.ws.main.point
        self.hands = False
        self.assertEqual(len(self.look()), 1)
        self.assertEqual(self.ws.main.point, point)


class AHelperCopy(unittest.TestCase):
    """A copy that Roodini opens for a moment to read the picture is shown where the picture lies: PhotoCraft puts a new one in the
    middle of its canvas, and the photo seemed to jump there and back with every run."""

    def test_it_lies_as_the_picture_does(self):
        bridge = PhotoCraftBridge.__new__(PhotoCraftBridge)
        bridge.client = Mock()
        bridge.lie_alike()  # nobody knows where it lies
        bridge.client.call.assert_not_called()
        bridge.lies = lambda: view({"zoom": 0.4, "center": (700.0, 800.0)})
        name = "Roodini export"
        bridge.client.call.side_effect = lambda method, **_: {
            "session": {"active": 1, "documents": [{"index": 0, "name": "a.jpg"}, {"index": 1, "name": name}]}} if method == "ui.inspect" else {}
        bridge.lie_alike()
        bridge.client.call.assert_called_with("ui.set", zoom=0.4, center=[700.0, 800.0])
        name = "b.jpg"  # somebody has gone to another photo in that moment: it stays as it lies
        bridge.client.call.reset_mock()
        bridge.lie_alike()
        bridge.client.call.assert_called_once_with("ui.inspect")
        bridge.client.call.side_effect = ControlError("a dialog is open")
        bridge.lie_alike()  # it is only a moment

    def test_every_copy_that_comes_to_the_front(self):
        package = ROOT / "photocraft" / "roodini_photocraft"
        for name in ("bridge.py", "selection.py"):
            text = (package / name).read_text(encoding="utf-8")
            for part in text.split('run("image.duplicate"')[1:]:
                self.assertIn("lie_alike()", "\n".join(part.splitlines()[:3]), name)


if __name__ == "__main__":
    unittest.main()
