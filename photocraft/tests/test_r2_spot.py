# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 2 #16: the changed spot, large and uncovered. No PhotoCraft, no Tk, no engine."""

import json
import random
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from PIL import Image, ImageChops, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]
from roodini_photocraft import canvas_layout, canvas_recents, menu, spot, uncover  # noqa: E402
from roodini_photocraft.bridge import PCImage, PCLayer, PhotoCraftBridge  # noqa: E402
from roodini_photocraft.canvas_actions import run_editor  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.selection import key_for  # noqa: E402
from roodini_photocraft.service import JobState, Service  # noqa: E402

from roodini.geometry import Rect  # noqa: E402


def noise(size, seed=1):
    rng = random.Random(seed)
    return Image.frombytes("RGB", size, bytes(rng.randrange(256) for _ in range(size[0] * size[1] * 3))).convert("RGBA")


def layer_with_mask(origin, colour=(255, 0, 0, 255), square=None, feather=0.0, kind="pixels", selection=None,
                    grow=0):
    """A result over ``origin`` (x, y, w, h), its mask a white square ``square`` (origin pixels)."""
    x, y, w, h = origin
    mask = Image.new("L", (w, h), 0)
    if square:
        mask.paste(255, square)
    return PCLayer(None, "Result", Rect(x, y, w, h), Image.new("RGBA", (w, h), colour).tobytes(), None, True,
                   kind, grow, feather, mask.tobytes() if kind == "pixels" else None, selection)


def reference(source, layer, canvas):
    """The picture PhotoCraft shows: bridge._mask_image's mask, the layer over the source, over grey."""
    o = layer.origin
    mask = Image.frombytes("L", (o.width, o.height), layer.mask)
    if layer.feather > 0:
        mask = mask.filter(ImageFilter.GaussianBlur(float(layer.feather) / 2))
    full_mask = Image.new("L", canvas, 0)
    full_mask.paste(mask, (o.x, o.y))
    full = Image.new("RGBA", canvas, (0, 0, 0, 0))
    full.paste(Image.frombytes("RGBA", (o.width, o.height), layer.rgba), (o.x, o.y))
    alpha = ImageChops.multiply(full.getchannel("A"), full_mask)
    picture = Image.new("RGB", canvas, spot.GREY)
    picture.paste(source.convert("RGB"), (0, 0), source.getchannel("A"))
    picture.paste(full.convert("RGB"), (0, 0), alpha)
    return picture


class SpotBoxTests(unittest.TestCase):
    def test_changed_box_follows_the_mask_its_feather_and_the_canvas(self):
        layer = layer_with_mask((100, 50, 200, 100), square=(10, 20, 30, 40), feather=4.2)
        self.assertEqual(spot.changed_box(layer, (1000, 800)), (105, 65, 135, 95))
        # Clipped to its origin and the canvas.
        edge = layer_with_mask((0, 0, 50, 50), square=(0, 0, 10, 10), feather=8)
        self.assertEqual(spot.changed_box(edge, (40, 40)), (0, 0, 18, 18))
        # No opaque pixel in the mask: nothing changes.
        self.assertIsNone(spot.changed_box(layer_with_mask((0, 0, 10, 10)), (100, 100)))

    def test_selection_masks_grow_and_fall_back_to_the_origin(self):
        selection = Image.new("L", (400, 300), 0)
        selection.paste(255, (200, 100, 220, 130))
        layer = layer_with_mask((150, 50, 200, 200), kind="selection", selection=selection.tobytes(), grow=5,
                                feather=2)
        self.assertEqual(spot.changed_box(layer, (400, 300)), (193, 93, 227, 137))
        wrong = layer_with_mask((150, 50, 200, 200), kind="selection", selection=b"\xff" * 10)
        self.assertEqual(spot.changed_box(wrong, (400, 300)), (150, 50, 350, 250))

    def test_layers_without_a_mask_use_their_opaque_pixels(self):
        pixels = Image.new("RGBA", (60, 40), (0, 0, 0, 0))
        pixels.paste((9, 9, 9, 255), (20, 10, 30, 15))
        layer = PCLayer(None, "Plain", Rect(5, 5, 60, 40), pixels.tobytes())
        self.assertEqual(spot.changed_box(layer, (100, 100)), (25, 15, 35, 20))
        self.assertEqual(spot.union([None, (1, 2, 3, 4), (0, 5, 2, 9), None]), (0, 2, 3, 9))
        self.assertIsNone(spot.union([None]))

    def test_view_box_matches_the_frame_never_magnifies_and_stays_inside(self):
        limit = (0, 0, 4000, 3000)
        for spot_box, frame in (((1000, 1000, 1050, 1040), (290, 280)), ((10, 10, 900, 60), (156, 108)),
                                ((3900, 2950, 4000, 3000), (290, 280)), ((100, 100, 900, 400), (300, 100))):
            with self.subTest(spot=spot_box, frame=frame):
                box = spot.view_box(spot_box, frame, limit)
                w, h = box[2] - box[0], box[3] - box[1]
                self.assertTrue(all(type(v) is int for v in box))
                self.assertGreaterEqual(w, frame[0])
                self.assertGreaterEqual(h, frame[1])
                self.assertAlmostEqual(w / h, frame[0] / frame[1], delta=0.02 * frame[0] / frame[1] + 0.02)
                self.assertTrue(limit[0] <= box[0] and box[2] <= limit[2] and limit[1] <= box[1] and box[3] <= limit[3])
                self.assertTrue(box[0] <= spot_box[0] and box[2] >= spot_box[2] and box[1] <= spot_box[1]
                                and box[3] >= spot_box[3])
        # A narrow canvas: the box stops at it (the frame then shows bars) and the picture is never enlarged.
        box = spot.view_box((10, 10, 30, 30), (290, 280), (0, 0, 100, 60))
        self.assertEqual(box, (0, 0, 100, 60))
        self.assertEqual(spot.fit(box, (290, 280)), (100, 60))
        self.assertEqual(spot.fit((0, 0, 1000, 500), (290, 280)), (290, 145))


class ReviewTests(unittest.TestCase):
    def test_every_place_of_a_large_photo_can_be_drawn(self):
        """The kept copy is a whole number of pixels large, and the part asked for reached a fraction beyond it: Pillow refused, and
        the card said Preview unavailable, or that there is no copy of the original."""
        for canvas, place in (((12000, 8000), (2126, 3121, 6249, 4045)), ((6000, 4000), (3005, 2511, 4408, 3998)),
                              ((4032, 3024), (1001, 1501, 2120, 3024)), ((3024, 4032), (5, 1, 1204, 1777))):
            source = Image.new("RGB", (1, 1), (90, 90, 90)).resize(canvas)
            around = place[2] - place[0], place[3] - place[1]
            layer = PCLayer(None, "Result", Rect(place[0], place[1], *around), Image.new("RGBA", around, (200, 30, 30, 255)).tobytes())
            review = spot.Review.build(source, (0, 0), [layer])
            self.assertLess(min(copy.scale for copy in review.copies), 1.0)
            left, top, right, bottom = review.area
            for box in (review.area, (left, top, right - 1, bottom), (left + 1, top + 1, right, bottom), (right - 3, bottom - 3, right, bottom)):
                with self.subTest(canvas=canvas, box=box):
                    size = spot.fit(box, (290, 280))
                    before, after = review.picture(None, box, size), review.picture(layer, box, size)
                    self.assertEqual((before.size, after.size), (size, size))
                    self.assertEqual(before.getextrema(), ((90, 90),) * 3)

    def test_a_feathered_removal_at_full_size_is_the_picture_photocraft_shows(self):
        canvas = (320, 240)
        source = noise(canvas)
        layer = layer_with_mask((40, 30, 200, 150), colour=(250, 20, 40, 200), square=(50, 40, 120, 110), feather=6)
        review = spot.Review.build(source, (0, 0), [layer])
        self.assertIsNotNone(review)
        self.assertEqual(review.area, (0, 0, *canvas))
        box = spot.view_box(review.spot, (300, 220), review.area)
        size = spot.fit(box, (300, 220))
        self.assertEqual(size, (box[2] - box[0], box[3] - box[1]))
        self.assertTrue(review.full_size(box, size))
        expected = reference(source, layer, canvas).crop(box)
        got = review.picture(layer, box, size)
        diff = ImageChops.difference(expected, got).getextrema()
        self.assertLessEqual(max(high for _, high in diff), 1)
        self.assertEqual(review.picture(None, box, size).tobytes(), source.convert("RGB").crop(box).tobytes())

    def test_an_expand_puts_the_old_picture_at_its_offset_and_the_band_stays_grey(self):
        source = Image.new("RGBA", (100, 80), (10, 200, 10, 255))
        band = PCLayer(None, "Expand", Rect(0, 0, 140, 80), Image.new("RGBA", (140, 80), (0, 0, 255, 255)).tobytes(),
                       mask_kind="pixels", mask=_band_mask((140, 80), 40))
        review = spot.Review.build(source, (40, 0), [band])
        self.assertEqual(review.canvas, (140, 80))
        before = review.picture(None, (0, 0, 140, 80), (140, 80))
        self.assertEqual(before.getpixel((10, 40)), spot.GREY)
        self.assertEqual(before.getpixel((100, 40)), (10, 200, 10))
        self.assertEqual(review.picture(band, (0, 0, 140, 80), (140, 80)).getpixel((10, 40)), (0, 0, 255))

    def test_large_pictures_keep_a_bounded_before_and_a_full_size_copy_near_the_spot(self):
        source = Image.new("RGBA", (6000, 4000), (90, 90, 90, 255))
        layer = layer_with_mask((2900, 1900, 300, 250), square=(100, 100, 200, 150))
        review = spot.Review.build(source, (0, 0), [layer])
        big = review.copies[-1]
        self.assertLessEqual(max(big.image.size), spot.BEFORE_SIDE)
        self.assertLessEqual(big.image.width * big.image.height, spot.BEFORE_PIXELS)
        self.assertGreaterEqual(review.area[2] - review.area[0], spot.AREA_MIN)
        box = spot.view_box(review.spot, (600, 500), review.area)
        self.assertTrue(review.full_size(box, spot.fit(box, (600, 500))))

    def test_nothing_to_show_gives_none_and_never_raises(self):
        layer = layer_with_mask((0, 0, 10, 10), square=(0, 0, 5, 5))
        self.assertIsNone(spot.Review.build(None, (0, 0), [layer]))
        self.assertIsNone(spot.Review.build(noise((20, 20)), (0, 0), []))
        self.assertIsNone(spot.Review.build(noise((20, 20)), (0, 0), [layer_with_mask((0, 0, 10, 10))]))
        self.assertIsNone(spot.Review.build(noise((20, 20)), (0, 0), [SimpleNamespace(origin=None)]))

    def test_a_thumbnail_of_a_large_layer_never_premultiplies_the_whole_layer(self):
        size = (4000, 3000)
        layer = PCLayer(None, "Whole", Rect(0, 0, *size), Image.new("RGBA", size, (1, 2, 3, 255)).tobytes())
        source = Image.new("RGBA", size, (5, 5, 5, 255))
        seen = []
        original = Image.Image.convert

        def watch(self, mode=None, *args, **kwargs):
            seen.append((mode, self.size))
            return original(self, mode, *args, **kwargs)

        with patch.object(Image.Image, "convert", watch):
            review = spot.Review.build(source, (0, 0), [layer])
            box = spot.view_box(review.spot, (146, 98), review.area)
            picture = review.picture(layer, box, spot.fit(box, (146, 98)))
        self.assertEqual(picture.getpixel((5, 5)), (1, 2, 3))
        self.assertNotIn(("RGBa", size), seen)

    def test_layer_picture_shows_the_result_alone_over_grey(self):
        layer = layer_with_mask((0, 0, 40, 40), colour=(0, 255, 0, 255), square=(10, 10, 30, 30))
        picture = spot.layer_picture(layer, (0, 0, 40, 40), (40, 40))
        self.assertEqual(picture.getpixel((20, 20)), (0, 255, 0))
        self.assertEqual(picture.getpixel((2, 2)), spot.GREY)


def _band_mask(size, width):
    mask = Image.new("L", size, 0)
    mask.paste(255, (0, 0, width, size[1]))
    return mask.tobytes()


class FakeEditor:
    """ui.inspect and the two commands Uncover uses."""

    def __init__(self):
        self.edges, self.tool, self.active, self.name = True, "RectMarquee", 1, "Lake.pcraft"
        self.bounds, self.extras, self.ran, self.fail = [10, 20, 30, 40], True, [], False

    def reply(self):
        return {"session": {"active": self.active},
                "document": {"name": self.name, "hasSelection": self.bounds is not None,
                             "selectionBounds": self.bounds},
                "view": {"extras": self.extras, "show": {"selection_edges": self.edges}}, "tool": self.tool}

    def call(self, method, **_):
        if self.fail:
            raise ControlError("refused")
        return self.reply()

    def run(self, command, **_):
        if self.fail:
            raise ControlError("refused")
        self.ran.append(command)
        if command == uncover.EDGES:
            self.edges = not self.edges
        elif command == uncover.NEUTRAL:
            self.tool = uncover.NEUTRAL_NAME
        elif command in uncover.COVERING.values():
            self.tool = next(k for k, v in uncover.COVERING.items() if v == command)


class UncoverTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.profile = Path(tmp.name)
        self.editor = FakeEditor()
        self.image = SimpleNamespace(index=1, name="Lake.pcraft")
        self.cover = uncover.Uncover(self.editor, self.profile)

    def test_hides_the_outline_of_the_results_picture_and_puts_it_back(self):
        self.assertTrue(self.cover.hide(self.image))
        self.assertFalse(self.editor.edges)
        self.assertTrue(uncover.outline_hidden(SimpleNamespace(uncover=self.cover)))
        saved = json.loads((self.profile / uncover.FILE).read_text(encoding="utf-8"))
        self.assertEqual(saved["edges"]["document"], [1, "Lake.pcraft"])
        self.cover.restore()
        self.assertTrue(self.editor.edges)
        self.assertFalse((self.profile / uncover.FILE).exists())
        self.assertFalse(uncover.outline_hidden(SimpleNamespace(uncover=self.cover)))
        self.assertFalse(uncover.outline_hidden(Mock()))

    def test_touches_nothing_unless_it_is_shown_selected_with_extras_and_in_front(self):
        for change in ({"edges": False}, {"bounds": None}, {"extras": False}, {"active": 2}, {"name": "Other"}):
            with self.subTest(change=change):
                editor = FakeEditor()
                vars(editor).update(change)
                cover = uncover.Uncover(editor, self.profile)
                self.assertFalse(cover.hide(self.image))
                self.assertEqual(editor.ran, [])
                cover.restore()
                self.assertEqual(editor.ran, [])

    def test_a_flag_that_did_not_turn_is_not_recorded(self):
        self.editor.run = lambda command, **_: self.editor.ran.append(command)  # replies but changes nothing
        self.assertFalse(self.cover.hide(self.image))
        self.cover.restore()
        self.assertEqual(self.editor.ran, [uncover.EDGES])

    def test_the_artist_showing_it_again_means_no_toggle_back(self):
        self.cover.hide(self.image)
        self.editor.edges = True  # from PhotoCraft's View menu
        self.cover.watch(self.editor.reply())
        self.cover.restore()
        self.assertEqual(self.editor.ran, [uncover.EDGES])
        self.cover.hide(self.image)
        self.cover.user_toggled()  # Roodini's eye
        self.assertFalse(self.cover.hidden())

    def test_without_a_selection_it_waits_for_one(self):
        """PhotoCraft refuses the command then: it is not asked again and again, and the next selection has its outline."""
        for keep in (True, False):
            with self.subTest(keep=keep):
                self.setUp()
                self.cover.watch(self.editor.reply())
                self.cover.hide(self.image)
                self.editor.bounds, self.editor.fail = None, True  # deselected while the results wait
                if keep:
                    self.cover.restore()
                refused = self.editor.run = Mock(side_effect=ControlError("not available in the current state"))
                for _ in range(5):
                    self.cover.watch(self.editor.reply())
                refused.assert_not_called()
                self.assertTrue(self.cover.hidden())
                del self.editor.run
                self.editor.bounds, self.editor.fail = [7, 7, 7, 7], False
                self.cover.watch(self.editor.reply())
                self.assertEqual((self.editor.edges, self.cover.hidden()), (True, False))

    def test_a_new_selection_or_another_picture_shows_it_at_once(self):
        for change in ({"bounds": [1, 2, 3, 4]}, {"active": 0, "name": "Boat.pcraft"}):
            with self.subTest(change=change):
                editor = FakeEditor()
                cover = uncover.Uncover(editor, None)
                cover._started = True
                cover.hide(self.image)
                vars(editor).update(change)
                cover.watch(editor.reply())
                self.assertTrue(editor.edges)
                self.assertFalse(cover.hidden())
                cover.restore()
                self.assertEqual(editor.ran, [uncover.EDGES, uncover.EDGES])

    def test_each_picture_has_an_outline_of_its_own(self):
        """PhotoCraft 0.25: somebody looked at another picture while the results waited, and the outline of the first one
        stayed off for good, because the one of the other picture was taken for the artist's own doing."""
        for back_first in (False, True):
            with self.subTest(back_first=back_first):
                editor, own = FakeEditor(), {"Lake.pcraft": True, "Boat.pcraft": True}
                tabs = [{"index": 0, "name": "Boat.pcraft"}, {"index": 1, "name": "Lake.pcraft"}]
                reply = editor.reply

                def front(index, editor=editor, own=own, tabs=tabs):
                    own[editor.name] = editor.edges
                    editor.active, editor.name = index, tabs[index]["name"]
                    editor.edges = own[editor.name]

                editor.reply = lambda reply=reply, tabs=tabs: {**reply(), "session": {**reply()["session"], "documents": tabs}}
                cover = uncover.Uncover(editor, None)
                cover.watch(editor.reply())
                cover.hide(self.image)
                front(0)
                for _look in range(3):
                    cover.watch(editor.reply())
                self.assertTrue(cover.hidden())
                if back_first:  # as Mark them, Keep and Discard do
                    front(1)
                    cover.restore()
                else:  # the card ended while the other one was in front
                    cover.restore()
                    cover.watch(editor.reply())
                    self.assertTrue(editor.edges)
                    front(1)
                    cover.watch(editor.reply())
                self.assertEqual((editor.name, editor.edges, cover.hidden()), ("Lake.pcraft", True, False))
                # Closed behind the other one: nothing is left to put back.
                cover.hide(self.image)
                front(0)
                tabs.pop()
                cover.watch(editor.reply())
                self.assertFalse(cover.hidden())

    def test_no_change_while_busy_and_failures_record_nothing(self):
        busy = uncover.Uncover(self.editor, None, busy=lambda: True)
        busy._started = True
        busy.hide(self.image)
        self.editor.bounds = [5, 5, 5, 5]
        busy.watch(self.editor.reply())
        self.assertFalse(self.editor.edges)
        broken = FakeEditor()
        broken.fail = True
        cover = uncover.Uncover(broken, self.profile)
        self.assertFalse(cover.hide(self.image))
        cover.restore()  # never raises
        self.assertFalse((self.profile / uncover.FILE).exists())

    def test_a_file_left_by_a_crash_is_mended_at_the_first_look(self):
        self.cover.hide(self.image)
        self.assertFalse(self.editor.edges)
        later = uncover.Uncover(self.editor, self.profile)  # a new session
        later.watch(self.editor.reply())
        self.assertTrue(self.editor.edges)
        self.assertFalse((self.profile / uncover.FILE).exists())
        # Already shown again: the file just goes.
        self.cover.record = {"edges": {"bounds": [1], "document": [1, "Lake.pcraft"]}}
        self.cover._save()
        third = uncover.Uncover(self.editor, self.profile)
        third.watch(self.editor.reply())
        self.assertEqual(self.editor.ran, [uncover.EDGES, uncover.EDGES])
        self.assertFalse((self.profile / uncover.FILE).exists())

    def test_the_tool_switch_is_off_by_default_and_follows_the_artist(self):
        self.editor.tool = "SelectionBrush"
        self.cover.hide(self.image)
        self.assertNotIn(uncover.NEUTRAL, self.editor.ran)
        self.cover.restore()
        editor = FakeEditor()
        editor.tool = "SelectionBrush"
        cover = uncover.Uncover(editor, None, switch_tool=True)
        cover._started = True
        cover.hide(self.image)
        self.assertEqual(editor.tool, uncover.NEUTRAL_NAME)
        cover.restore()
        self.assertEqual(editor.tool, "SelectionBrush")
        # The artist picks another tool: Roodini does not switch back.
        cover.hide(self.image)
        editor.tool = "Lasso"
        cover.watch(editor.reply())
        cover.restore()
        self.assertEqual(editor.tool, "Lasso")
        # Only the listed tools.
        other = FakeEditor()
        other.tool = "Brush"
        uncover.Uncover(other, None, switch_tool=True).hide(self.image)
        self.assertNotIn(uncover.NEUTRAL, other.ran)


def inspect_reply(zoom=0.5, rects=True, **view):
    return {
        "session": {"active": 1, "documents": [
            {"index": 0, "name": "A.png", "width": 800, "height": 600, "revision": 1},
            {"index": 1, "name": "Lake.pcraft", "width": 4000, "height": 3000, "revision": 7}]},
        "document": {"name": "Lake.pcraft", "width": 4000, "height": 3000, "revision": 7, "hasSelection": False,
                     "activeLayer": 3, "layers": [], "history": ["Open"]},
        "views": [{"center": [400, 300], "doc_size": [800, 600], "zoom": 1.0, "rotation": 0.0},
                  {"center": [2000, 1500], "doc_size": [4000, 3000], "zoom": zoom, "rotation": 0.0,
                   "fit_pending": False, "fill_pending": False}],
        "rects": {"canvas.1": [80, 100, 1680, 1000]} if rects else {},
        "window": {"width": 2000, "height": 1100, "pixelsPerPoint": 1.25},
        "view": {"arrange": "tabs", "flip_horizontal": False, **view},
    }


class ViewTests(unittest.TestCase):
    def test_view_of_reads_the_pictures_own_view(self):
        ui = inspect_reply()
        active = ui["session"]["documents"][1]
        view = menu.view_of(ui, active, ui["session"]["documents"])
        self.assertEqual(view["document"], [1, "Lake.pcraft"])
        self.assertEqual((view["zoom"], view["center"], view["ppp"]), (0.5, [2000.0, 1500.0], 1.25))
        for broken in (inspect_reply(rects=False), inspect_reply(arrange="tile"), inspect_reply(flip_horizontal=True)):
            self.assertIsNone(menu.view_of(broken, active, broken["session"]["documents"]))
        rotated = inspect_reply()
        rotated["views"][1]["rotation"] = 90.0
        pending = inspect_reply()
        pending["views"][1]["fit_pending"] = True
        missing = inspect_reply()
        del missing["window"]
        for broken in (rotated, pending, missing):
            self.assertIsNone(menu.view_of(broken, active, broken["session"]["documents"]))
        # The current PhotoCraft (live, round 3) sends no "arrange": its view is read. Floating in a window it sends no
        # canvas (refused above as rects=False).
        current = inspect_reply()
        del current["view"]["arrange"]
        self.assertEqual(menu.view_of(current, active, current["session"]["documents"])["zoom"], 0.5)
        # Two pictures of one size: the view at the tab's place.
        twins = inspect_reply()
        twins["session"]["documents"][0].update(width=4000, height=3000)
        twins["views"][0].update(doc_size=[4000, 3000], zoom=2.0)
        self.assertEqual(menu.view_of(twins, twins["session"]["documents"][1], twins["session"]["documents"])["zoom"],
                         0.5)

    def test_the_watcher_follows_a_zoom_without_changing_the_keys_and_tells_on_ui(self):
        client = Mock()
        replies = [inspect_reply(), inspect_reply(zoom=1.0)]
        client.call.side_effect = lambda method, **_: replies[0]
        seen = []
        watcher = menu.Watcher(client, Mock(), on_ui=seen.append)
        watcher.poll()
        first = watcher.snapshot()
        self.assertEqual(first["view"]["zoom"], 0.5)
        replies[0] = replies[1]
        watcher.poll()
        second = watcher.snapshot()
        self.assertEqual(second["view"]["zoom"], 1.0)
        self.assertEqual((first["documentKey"], first["selectionKey"]), (second["documentKey"], second["selectionKey"]))
        self.assertEqual(len(seen), 2)
        scratch = inspect_reply()
        scratch["session"]["documents"][1]["name"] = "OpenFill export"
        replies[0] = scratch
        watcher.poll()
        self.assertEqual(len(seen), 2)  # Roodini's own tab: not told

    def test_spot_fractions_invert_the_review_rigs_mapping(self):
        view = {"zoom": 0.5, "center": [2000, 1500], "canvas": [80, 100, 1680, 1000], "window": [2000, 1100],
                "ppp": 1.25}
        fractions = canvas_layout.spot_fractions(view, (2000, 1500, 2400, 1700))
        mx, my = 880, 550

        def on_canvas(x, y):  # receipts/usability-0443/rig/try.py
            return 2000 + (x - mx) * 1.25 / 0.5, 1500 + (y - my) * 1.25 / 0.5

        left, top = on_canvas(fractions[0] * 2000, fractions[1] * 1100)
        right, bottom = on_canvas(fractions[2] * 2000, fractions[3] * 1100)
        for got, want in zip((left, top, right, bottom), (2000, 1500, 2400, 1700), strict=True):
            self.assertAlmostEqual(got, want, places=6)
        self.assertIsNone(canvas_layout.spot_fractions(view, (9000, 9000, 9100, 9100)))  # off screen
        self.assertIsNone(canvas_layout.spot_fractions(None, (0, 0, 1, 1)))
        self.assertEqual(canvas_layout.spot_on_screen((0.25, 0.5, 0.5, 1.0), (100, 0, 500, 200)),
                         (200, 100, 300, 200))


class LayoutTests(unittest.TestCase):
    bounds = (0, 0, 1920, 1080)
    # The results stand alone, in the place of the whole bar (0.57).
    sizes, row = {"results": (760, 150)}, (760, 54)

    def test_a_spot_over_the_usual_place_puts_the_card_at_the_top(self):
        usual = canvas_layout.positions(self.bounds, self.sizes)["results"]
        spot_box = (usual[0] + 100, usual[1] + 20, usual[0] + 300, usual[1] + 120)
        points = canvas_layout.positions(self.bounds, self.sizes, spot=spot_box)
        self.assertLess(points["results"][1], usual[1])
        self.assertTrue(canvas_layout.fits(self.bounds, self.sizes, points))
        # A spot at the top: the usual place.
        high = (900, 200, 1000, 260)
        self.assertEqual(canvas_layout.positions(self.bounds, self.sizes, spot=high)["results"], usual)

    def test_a_spot_over_both_places_takes_the_smaller_cover(self):
        usual = canvas_layout.positions(self.bounds, self.sizes)["results"]
        top = canvas_layout.positions(self.bounds, self.sizes, spot=(0, usual[1], 1920, 1080))["results"]
        self.assertLess(top[1], usual[1])

        def cover(point, spot_box):
            return canvas_layout._cover((*point, point[0] + 760, point[1] + 150), spot_box)

        for spot_box in ((usual[0], top[1] + 100, usual[0] + 760, usual[1] + 150),  # more of the usual place
                         (usual[0], top[1], usual[0] + 760, usual[1] + 40)):  # more of the top
            with self.subTest(spot=spot_box):
                chosen = canvas_layout.positions(self.bounds, self.sizes, spot=spot_box)["results"]
                self.assertEqual(cover(chosen, spot_box), min(cover(usual, spot_box), cover(top, spot_box)))

    def test_a_covering_pin_yields_for_the_batch_only_and_stays_saved(self):
        pins = {canvas_layout.PLACE: [0.5, 0.5]}
        pinned = canvas_layout.positions(self.bounds, self.sizes, pins, row=self.row)["results"]
        spot_box = (pinned[0] + 50, pinned[1] + 10, pinned[0] + 150, pinned[1] + 60)
        moved = canvas_layout.positions(self.bounds, self.sizes, pins, spot=spot_box, row=self.row)["results"]
        self.assertNotEqual(moved, pinned)
        self.assertEqual(pins, {canvas_layout.PLACE: [0.5, 0.5]})
        away = (10, 900, 40, 950)
        self.assertEqual(canvas_layout.positions(self.bounds, self.sizes, pins, spot=away, row=self.row)["results"],
                         pinned)

    def test_compare_sits_beside_its_results_card(self):
        for spot_box in (None, (100, 900, 200, 1000)):
            points = canvas_layout.positions(self.bounds, self.sizes, spot=spot_box)
            x, y = canvas_layout.floating(self.bounds, (700, 400), "panel:compare", {}, self.sizes, points,
                                          spot=spot_box)
            rx, ry = points["results"]
            card = (x, y, x + 700, y + 400)
            if ry > 540:
                self.assertLessEqual(y + 400, ry)
            else:
                self.assertGreaterEqual(y, ry + 150)
            self.assertEqual(canvas_layout._cover(card, (rx + 24, ry + 24, rx + 736, ry + 126)), 0)


class ActionTests(unittest.TestCase):
    def setUp(self):
        self.doc = {"name": "Lake.pcraft", "width": 1600, "height": 900, "revision": 9, "hasSelection": True,
                    "selectionBounds": [100, 210, 75, 51], "activeLayer": 3}
        self.key = key_for(0, self.doc)
        self.client = Mock()
        self.client.call.return_value = {"session": {"active": 0}, "document": self.doc}
        self.service = SimpleNamespace(client=self.client, _operation_lock=threading.Lock(),
                                       busy=Mock(return_value=False), layers=[object()], quiet_view=Mock(),
                                       uncover=Mock())

    def test_view_commands_work_while_results_wait_and_edits_do_not(self):
        for action, command in (("fit", "view.fitOnScreen"), ("actual", "view.actualPixels"),
                                ("zoom_in", "view.zoomIn"), ("zoom_out", "view.zoomOut"),
                                ("edges", "view.show.selectionEdges"), ("screen", "view.screenMode.cycle")):
            self.service.quiet_view.reset_mock()
            run_editor(self.service, action, self.key)
            self.service.quiet_view.assert_called_once_with(command)
        self.service.uncover.user_toggled.assert_called_once_with()
        for action in ("undo", "redo", "add", "subtract"):
            with self.assertRaises(RuntimeError):
                run_editor(self.service, action, self.key)
        self.service.busy.return_value = True
        with self.assertRaises(RuntimeError):
            run_editor(self.service, "fit", self.key)
        self.client.run.assert_not_called()


def bare_service():
    service = Service.__new__(Service)
    service.state = JobState()
    service.client = Mock()
    service.bridge = Mock()
    service.app = SimpleNamespace(log=Mock())
    service.watcher = None
    service._operation_lock = threading.Lock()
    service.layers, service.image, service.review = [], None, None
    service._expected_history, service._expected_revision = [], None
    service._job_base, service._collapsed, service._suspect = [], False, 0
    service.uncover = Mock()
    return service


class ServiceTests(unittest.TestCase):
    def test_the_review_comes_from_the_first_read_and_ends_with_the_batch(self):
        service = bare_service()
        source = noise((200, 150))
        image = SimpleNamespace(source=(source, (0, 0)), shift=(0, 0), place=None)
        service.layers = [layer_with_mask((20, 20, 100, 80), square=(10, 10, 40, 40))]
        service._make_review(image, image, [])
        self.assertIsInstance(service.review, spot.Review)
        self.assertEqual(service.review.spot, (30, 30, 60, 60))
        first = service.review
        # + More: rebuilt with every result; a failed build keeps the batch's review.
        service.layers.append(layer_with_mask((0, 0, 200, 150), square=(150, 100, 190, 140)))
        service._make_review(image, image, service.layers[:1])
        self.assertEqual(service.review.spot, (30, 30, 190, 140))
        service._make_review(SimpleNamespace(source=None, shift=(0, 0)), SimpleNamespace(source=None), [first])
        self.assertIsNotNone(service.review)
        # "This layer and what is below it" with layers above it: the read lacks them, so before and after are shown
        # without them, and the review names the layer for the cards to say so (0.52.0; before, neither was shown).
        hidden = SimpleNamespace(source=(source, (0, 0)), shift=(0, 0),
                                 place=SimpleNamespace(hide=(7,), name="Photo"))
        service._make_review(hidden, hidden, [])
        self.assertEqual((service.review.above, first.above), ("Photo", ""))
        self.assertEqual(service.review.spot, (30, 30, 190, 140))
        # An Expand: the old picture is placed at the shift.
        grown = SimpleNamespace(source=(source, (0, 0)), shift=(40, 0), place=None)
        service.layers = [layer_with_mask((0, 0, 240, 150), square=(0, 0, 40, 150))]
        service._make_review(grown, grown, [])
        self.assertEqual(service.review.picture(None, (0, 0, 240, 150), (240, 150)).getpixel((10, 10)), spot.GREY)

    def test_keep_discard_and_an_ended_card_restore_the_view_and_drop_the_review(self):
        service = bare_service()
        service.review = Mock(spot=(1, 2, 3, 4))
        service.state.spot = (1, 2, 3, 4)
        service._clear_choices("kept")
        self.assertIsNone(service.review)
        self.assertIsNone(service.state.spot)
        self.assertIsNone(service.state.snapshot()["spot"])
        service.uncover.restore.assert_called_once_with()
        service.uncover.restore.side_effect = ControlError("gone")
        service._clear_choices("discarded")  # never raises

    def test_an_undone_batch_brings_its_review_back_with_redo(self):
        service = bare_service()
        review = spot.Review.build(noise((50, 50)), (0, 0), [layer_with_mask((0, 0, 50, 50), square=(5, 5, 9, 9))])
        image = SimpleNamespace(index=1, name="Lake.pcraft")
        layer = SimpleNamespace(id=11, name="Result", label="", drawn=None)
        service.image, service.layers, service.review, service._choice_kind = image, [layer], review, "fill"
        service._clear_choices("undone")
        self.assertIsNone(service.review)
        service._redo_looks = 1
        service.busy = lambda: False
        service._look_for_redo({"session": {"active": 1},
                                "document": {"name": "Lake.pcraft", "layers": [{"id": 11, "children": []}]}})
        self.assertIs(service.review, review)
        self.assertEqual(service.state.spot, review.spot)

    def test_quiet_view_moves_the_expected_revision_only_when_the_history_is_unchanged(self):
        service = bare_service()
        service.image, service.layers = SimpleNamespace(index=0, name="Lake.pcraft"), [object()]
        service._expected_history, service._expected_revision = ["Open", "Edit"], 9
        revisions = iter([9, 10])
        service.bridge._revision.side_effect = lambda _image: next(revisions)
        service.bridge.history.return_value = ["Open", "Edit"]
        service.quiet_view("view.fitOnScreen")
        service.client.run.assert_called_once_with("view.fitOnScreen")
        self.assertEqual(service._expected_revision, 10)
        revisions = iter([10, 11])
        service.bridge.history.return_value = ["Open", "Edit", "Brush"]
        service.quiet_view("view.zoomIn")
        self.assertEqual(service._expected_revision, 10)
        # Already out of step with the picture: nothing is moved along.
        revisions = iter([12, 13])
        service.bridge.history.return_value = ["Open", "Edit"]
        service.quiet_view("view.zoomOut")
        self.assertEqual(service._expected_revision, 10)

    def test_hiding_never_fails_a_job(self):
        service = bare_service()
        service.uncover.hide.side_effect = RuntimeError("odd reply")
        service._hide_outline(SimpleNamespace())
        service.app.log.warning.assert_called_once()


class BridgeTests(unittest.TestCase):
    def test_the_first_read_is_kept_as_the_source_and_let_go_at_the_end(self):
        bridge = MagicMock()
        bridge.run_in.return_value = {}
        first, second = Image.new("RGBA", (8, 8), "red"), Image.new("RGBA", (8, 8), "blue")
        reads = iter([first, second])
        bridge._read.side_effect = lambda _rel: next(reads)
        image = PCImage(bridge, "Lake.pcraft", 0)
        bridge._revision.side_effect = [1, 2]
        PhotoCraftBridge._read_snapshot(bridge, image)
        kept = image.source[0]
        self.assertIs(kept, image._snapshot[1])  # the very picture the read made, not a copy
        image.shift = (5, 0)
        PhotoCraftBridge._read_snapshot(bridge, image)  # a later read at a new revision
        self.assertIs(image.source[0], kept)
        self.assertEqual(kept.getpixel((0, 0)), (255, 0, 0, 255))
        self.assertEqual(image.source[1], (0, 0))
        PhotoCraftBridge.discard(bridge, image)
        self.assertIsNone(image.source)


class RecentTileTests(unittest.TestCase):
    def test_tiles_keep_their_own_shape(self):
        service = SimpleNamespace()
        wide = Image.new("RGB", (300, 100), "green")
        canvas_recents.record(service, [wide], "Wide")
        tile = service._canvas_recents[0]
        self.assertEqual(tile.tile, (80, 27))
        self.assertEqual(len(tile.rgb), 3 * 80 * 27)
        self.assertEqual(canvas_recents._picture(tile, True).size, (80, 27))
        self.assertEqual(canvas_recents._picture(tile, False).size, (32, 32))
        tall = Image.new("RGB", (100, 400), "green")
        canvas_recents.record(service, [tall, tall], "Tall")
        self.assertEqual(service._canvas_recents[0].tile, (12, 48))
        self.assertEqual(service._canvas_recent_new, 2)


class WebThumbTests(unittest.TestCase):
    def test_the_browser_thumbnail_shows_the_changed_area(self):
        import io

        from roodini_photocraft.web import Api

        source = Image.new("RGBA", (2000, 1500), (0, 0, 255, 255))
        layer = layer_with_mask((0, 0, 2000, 1500), colour=(255, 0, 0, 255), square=(1800, 1300, 1900, 1400))
        review = spot.Review.build(source, (0, 0), [layer])
        api = Api.__new__(Api)
        api.service = SimpleNamespace(layers=[layer], review=review)
        with Image.open(io.BytesIO(api.thumbnail(0))) as jpeg:
            picture = jpeg.convert("RGB")
            red, _, blue = picture.getpixel((picture.width // 2, picture.height // 2))
        self.assertGreater(red, 200)
        self.assertLess(blue, 60)
        api.service.review = None  # no original kept: the result alone, as before
        self.assertTrue(api.thumbnail(0))


if __name__ == "__main__":
    unittest.main()
