# SPDX-License-Identifier: Apache-2.0
"""0.52, the repairs around Select.

- Words in Select's box are for Enter and the green Select alone: they search the whole picture and forget a dot or box
  that missed. A click, a box and "Select what is inside my selection" never use them (5, 6).
- Subtract leaves no faint rim, and takes nothing from what stays right beside (7).
- Select says whether its AI engine and its model are there, and offers the model (8).
- A rough selection finds its object's shadow (9).
- "or click on it" on the Remove bar, and Edit's line, open Select (10).
- Every step that changes only the selection counts as one (11).
"""

import contextlib
import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_canvas_select as cards  # noqa: E402
import test_cast as shadows  # noqa: E402
import test_quiet_reads as quiet  # noqa: E402
import test_r1_bridgeio as bridgeio  # noqa: E402
import test_r1_grow as fields  # noqa: E402
import test_r1_review_words as words  # noqa: E402
import test_r2_extras as extras  # noqa: E402
import test_r4_engine as engine  # noqa: E402
import test_r4_start as start  # noqa: E402
from PIL import Image, ImageChops, ImageDraw, ImageFilter  # noqa: E402
from roodini_photocraft import bar as bar_module  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_dropdown,
    canvas_engine,
    canvas_live,
    canvas_select,
    canvas_start,
    canvas_strip,
    canvas_tools,
    cast,
    engine_link,
    guide_card,
    next_step,
    outcome,
    ui,
)
from roodini_photocraft import selection as selection_module  # noqa: E402
from roodini_photocraft import service as service_module  # noqa: E402
from roodini_photocraft.bridge import PCImage, PhotoCraftBridge  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.howto import hint  # noqa: E402
from roodini_photocraft.selection import (  # noqa: E402
    NEWER,
    PICK_STALE,
    PICTURE_CHANGED,
    STALE,
    Selection,
    key_for,
    taken_away,
)
from roodini_photocraft.wevisone import DEFAULT_QUERY  # noqa: E402

from roodini.config import Settings  # noqa: E402
from roodini.setup_state import Wish  # noqa: E402

# (11) The steps -----------------------------------------------------------------------------------------------------

# The History name each selection command of PhotoCraft 0.24.6 leaves, read by running it in the engine (2026-12-22).
# "Select Sky" and the shape's "Selection Change" need a sky and a shape layer; the rest ran on a plain picture.
STEPS = {
    "select.all": "Select All", "select.deselect": "Deselect", "select.reselect": "Reselect",
    "select.inverse": "Select Inverse", "select.rect": "Rectangular Marquee", "select.lasso": "Lasso",
    "select.rect, ellipse": "Elliptical Marquee", "select.rect, row": "Single Row Marquee",
    "select.rect, column": "Single Column Marquee",
    "select.lasso, polygonal": "Polygonal Lasso", "select.magneticLasso": "Magnetic Lasso",
    "select.quick": "Quick Selection", "select.object": "Object Selection", "select.subject": "Select Subject",
    "select.sky": "Select Sky", "select.magicWand": "Magic Wand", "select.colorRange": "Color Range",
    "select.focusArea": "Focus Area", "select.brush": "Selection Brush", "select.modify.border": "Border Selection",
    "select.modify.smooth": "Smooth Selection", "select.modify.expand": "Expand Selection",
    "select.modify.contract": "Contract Selection", "select.modify.feather": "Feather Selection", "select.grow": "Grow",
    "select.similar": "Similar", "select.transformSelection": "Transform Selection",
    "select.transformSelection, move": "Move Selection", "select.saveSelection": "Save Selection",
    "select.loadSelection": "Load Selection", "select.loadSelection, transparency": "Load Transparency",
    "select.loadSelection, a shape layer": "Selection Change", "select.loadSelection, layer mask": "Load Layer Mask",
    "select.loadLuminosity": "Load Selection", "path.toSelection": "Make Selection",
    "select.refineEdge": "Select and Mask", "select.editInQuickMaskMode, on": "Enter Quick Mask",
    "select.editInQuickMaskMode, off": "Exit Quick Mask",
}
# Steps of the same engine that change the picture, or may: never taken for a selection's.
OTHERS = ("Fill", "Move", "Brush Tool", "Add Layer Mask", "New Layer", "Type Mask", "Make Work Path")


class StepTests(quiet.QuietTestCase):
    def setUp(self):
        super().setUp()
        self.pc, bridge = self.photocraft(layers=2)
        self.selection = Selection(bridge)

    def look(self):
        """Select's preview of the picture in front, and how many times the picture was saved for it."""
        before = len(self.pc.saves())
        self.selection.capture(key_for(self.pc.active, self.pc.view(self.pc.front())))
        return len(self.pc.saves()) - before

    def test_every_selection_step_of_photocraft_is_known_to_a_preview_a_pick_and_a_run(self):
        names = set(STEPS.values())
        self.assertLessEqual(names, selection_module.MASK_ONLY_EDITS)
        self.assertLessEqual(names, selection_module.PICK_STEPS)
        self.assertLessEqual(names, service_module.BENIGN_STEPS)  # no "Your picture changed while this ran"
        for name in OTHERS:
            self.assertNotIn(name, selection_module.MASK_ONLY_EDITS)

    def test_none_of_them_makes_select_read_the_picture_again(self):
        self.pc.artist.selection = quiet.chosen()
        self.assertEqual(self.look(), 1)
        for command, name in STEPS.items():
            with self.subTest(command):
                self.pc.step(name)
                self.assertEqual(self.look(), 0)

    def test_select_and_mask_that_made_a_layer_mask_or_a_new_layer_reads_again(self):
        # PhotoCraft names the step alike whatever it puts out. After a layer mask or a new layer nothing is selected.
        self.pc.artist.selection = quiet.chosen()
        self.look()
        self.pc.step("Select and Mask")
        self.pc.artist.selection = None
        self.assertEqual(self.look(), 1)
        # A selection made after it tells nothing about it.
        self.pc.step("Select and Mask")
        self.pc.step("Rectangular Marquee")
        self.pc.artist.selection = quiet.chosen()
        self.assertEqual(self.look(), 1)

    def test_a_running_pick_goes_in_after_them(self):
        anchor = {"index": 0, "name": "photo.png", "size": quiet.SIZE, "history": ["Open"], "revision": 1, "active": 2}

        def doc(steps, selected=True):
            return {"name": "photo.png", "width": quiet.SIZE[0], "height": quiet.SIZE[1], "activeLayer": 2,
                    "history": ["Open", *steps], "revision": 1 + len(steps), "hasSelection": selected}

        for name in STEPS.values():
            with self.subTest(name):
                selection_module.carries_on(None, anchor, 0, doc([name]))
        for steps, selected in ((["Brush Tool"], True), (["Select and Mask"], False),
                                (["Select and Mask", "Lasso"], True)):
            with self.subTest(steps), self.assertRaisesRegex(ValueError, PICTURE_CHANGED):
                selection_module.carries_on(None, anchor, 0, doc(steps, selected))


    def test_a_running_job_adds_its_results_after_them_without_asking(self):
        """Service._what_changed on the real bridge's reads, during an Edit or a Remove."""
        self.pc.artist.selection = quiet.chosen()
        svc = service_module.Service.__new__(service_module.Service)
        svc.bridge, svc.watcher = self.selection.bridge, None
        image = PCImage(svc.bridge, "photo.png", self.pc.active)
        start = svc._picture_now(image, self.pc.front().revision, None)
        for name in STEPS.values():
            with self.subTest(name):
                self.pc.step(name)
                start["history"] = list(self.pc.front().history[:-1])
                self.assertEqual(svc._what_changed(image, start), "")
        # Select and Mask that put out a layer mask or a new layer: the picture changed, and that is asked about.
        self.pc.step("Select and Mask")
        self.pc.artist.selection = None
        start["history"] = list(self.pc.front().history[:-1])
        self.assertEqual(svc._what_changed(image, start), "changed")


# (7) Subtract -------------------------------------------------------------------------------------------------------

CANVAS = (480, 360)


def soft(shape, box, blur=2.5, size=CANVAS):
    """A matte with the soft edge Select's model gives: a filled ``shape`` ("ellipse" or "rectangle"), blurred."""
    mask = Image.new("L", size)
    getattr(ImageDraw.Draw(mask), shape)(box, fill=255)
    return mask.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: 0 if v < 6 else 255 if v >= 250 else v)


def multiplied(selected, found):
    """PhotoCraft's own Subtract: what is selected, times what the found mask leaves (its engine, 2026-12-22)."""
    return ImageChops.multiply(selected, ImageChops.invert(found))


def weight(mask):
    return sum(value * count for value, count in enumerate(mask.histogram())) / 255


CUP = soft("ellipse", (150, 100, 270, 240))


class SubtractTests(unittest.TestCase):
    def test_the_same_object_leaves_nothing_at_all(self):
        hard = CUP.point(lambda v: 255 if v >= 128 else 0)
        for name, selected in (("the same mask", CUP), ("a hard edge", hard),
                               ("a hard edge, a pixel wider", hard.filter(ImageFilter.MaxFilter(3))),
                               ("another look at it", ImageChops.offset(CUP, 1, 0))):
            with self.subTest(name):
                self.assertGreater(multiplied(selected, CUP).getextrema()[1], 60)  # the rim it used to leave
                self.assertIsNone(taken_away(selected, CUP).getbbox())

    def test_what_stays_right_beside_it_keeps_its_soft_edge(self):
        behind = soft("rectangle", (210, 60, 420, 300))
        beside = ImageChops.darker(behind, ImageChops.invert(CUP))  # what of it shows next to the cup
        both = ImageChops.add(CUP, beside)
        left = taken_away(both, CUP)
        edge = 210  # the length of the edge they share, in pixels: about half the cup's outline
        self.assertLess(weight(ImageChops.subtract(beside, left)) / edge, 0.6)
        # Clearing every pixel the found mask touches would eat a strip of it.
        simple = ImageChops.multiply(both, CUP.point(lambda v: 0 if v else 255))
        self.assertGreater(weight(ImageChops.subtract(beside, simple)) / edge, 1.5)
        # And where nothing stays beside the cup, no rim is left.
        self.assertIsNone(left.crop((0, 0, 190, 360)).getbbox())

    def test_the_rim_ends_where_the_neighbour_does(self):
        cup, behind = soft("ellipse", (150, 100, 270, 240), 1.2), soft("rectangle", (210, 60, 420, 300), 1.2)
        both = ImageChops.add(cup, ImageChops.darker(behind, ImageChops.invert(cup)))

        def rim(left):
            """Pixels over a twentieth along the cup's free outline, 8 pixels from the neighbour's end (x 210) on."""
            return sum(left.crop((0, 0, 202, 360)).histogram()[13:])

        self.assertGreater(rim(multiplied(both, cup)), 700)
        self.assertEqual(rim(taken_away(both, cup)), 0)

    def test_an_object_near_it_but_apart_is_untouched_and_the_rim_goes(self):
        near = soft("rectangle", (292, 100, 400, 240))
        self.assertIsNone(ImageChops.darker(near, CUP).getbbox())
        left = taken_away(ImageChops.lighter(CUP, near), CUP)
        self.assertEqual(left.tobytes(), near.tobytes())

    def test_a_feathered_selection_leaves_no_faint_ring(self):
        for radius in (3, 8, 20):
            with self.subTest(feather=radius):
                wide = CUP.filter(ImageFilter.GaussianBlur(radius))
                self.assertIsNone(taken_away(wide, CUP).getbbox())

    def test_beside_a_feathered_neighbour_only_the_ring_goes(self):
        near = soft("rectangle", (292, 100, 400, 240)).filter(ImageFilter.GaussianBlur(4))
        both = ImageChops.lighter(CUP.filter(ImageFilter.GaussianBlur(4)), near)
        left = taken_away(both, CUP)
        self.assertIsNone(left.crop((0, 0, 190, 360)).getbbox())  # the cup's far side
        self.assertEqual(left.crop((310, 0, 480, 360)).tobytes(), near.crop((310, 0, 480, 360)).tobytes())

    def test_a_hole_cut_into_a_marquee_has_the_found_edge(self):
        everything = Image.new("L", CANVAS, 255)
        self.assertEqual(taken_away(everything, CUP).tobytes(), multiplied(everything, CUP).tobytes())

    def test_a_faint_thing_such_as_glass_goes_altogether(self):
        glass = CUP.point(lambda v: v * 100 // 255)  # nowhere more than two fifths, as the model gives a window
        left = taken_away(Image.new("L", CANVAS, 255), glass)
        inside = glass.point(lambda v: 255 if v else 0)
        self.assertEqual(ImageChops.darker(left, inside).getextrema(), (0, 0))
        self.assertEqual(left.crop((0, 0, 480, 90)).getextrema(), (255, 255))

    def test_faint_parts_away_from_it_stay_as_they_are(self):
        faint = Image.new("L", CANVAS, 90)  # a selection by brightness: nothing in it is solid
        left = taken_away(faint, CUP)
        self.assertEqual(left.crop((0, 0, 480, 90)).getextrema(), (90, 90))
        self.assertEqual(left.crop((200, 150, 220, 170)).getextrema(), (0, 0))
        self.assertEqual(taken_away(faint, Image.new("L", CANVAS)).tobytes(), faint.tobytes())


class PhotoCraft(bridgeio.Editor):
    """The stand-in for PhotoCraft with its arithmetic for a loaded selection, as its engine gave it (2026-12-22): Add
    screens the two masks, Subtract multiplies by what the second leaves, and an empty result selects nothing."""

    def run(self, command, **params):
        if command != "select.loadSelection":
            return super().run(command, **params)
        with self.lock:
            self.log.append((command, params))
            doc = self.front()
            old, new = doc.selection, self.docs[params["document"]].picture.getchannel("A")
            how = "new" if old is None else params["operation"]
            made = (ImageChops.screen(old, new) if how == "add" else multiplied(old, new) if how == "subtract" else new)
            doc.selection = made if made.getbbox() else None
            doc.history.append("Load Transparency")
            doc.revision += 1
            return {"selected": doc.selection is not None}

    def commands(self):
        return [entry[0] for entry in self.log]


class PickCase(unittest.TestCase):
    """``Selection.run`` on the stand-in, with a model that gives the masks it is told to."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "profile").mkdir()
        self.exchange = root / "exchange"
        self.pc = PhotoCraft(self.exchange)
        self.pc.add(bridgeio.Doc("photo.png", Image.new("RGBA", CANVAS, (90, 120, 150, 255)), path="C:/art/photo.png"))
        self.picture = self.pc.docs[0]
        self.selection = Selection(PhotoCraftBridge(self.pc, self.exchange, root / "profile"))
        self.asked, self.while_looking = [], None

    def pick(self, mask, operation="replace", action="click", **params):
        def look(app, source, query, point, progress, cancel, *, box=None):
            self.asked.append((query, point, box))
            if self.while_looking is not None:
                self.while_looking()
            return mask

        def whole(app, source, chosen, described, cancel):
            return chosen

        self.selection.model = SimpleNamespace(mask=look, whole=whole)
        key = key_for(self.pc.active, self.pc.view(self.pc.front()))
        self.selection.capture(key)
        self.pc.log.clear()
        target = {"click": {"point": [0.4, 0.4]}, "box": {"box": [0.2, 0.2, 0.7, 0.8]}}.get(action, {})
        return self.selection.run(None, {"key": key, "action": action, "operation": operation, **target, **params},
                                  lambda *a: None, lambda: False, lambda: None)

    def assert_left_as_found(self):
        self.assertEqual([doc.name for doc in self.pc.docs], ["photo.png"])  # every helper tab closed
        self.assertEqual(self.pc.active, 0)
        self.assertEqual(list(self.exchange.iterdir()), [])


class NewerSelectionTests(PickCase):
    """The artist clicks something that takes seconds to find, and goes on with the lasso meanwhile."""

    def lasso(self):
        self.drawn = soft("rectangle", (300, 250, 420, 330))
        self.picture.selection = self.drawn
        self.picture.history.append("Lasso")
        self.picture.revision += 1

    def test_what_was_selected_by_hand_after_the_click_stays(self):
        for before in (None, CUP.copy()):
            for moment in ("while the model looks", "while the mask is opened"):
                with self.subTest(moment, selected_before=before is not None):
                    self.setUp()
                    self.picture.selection = before
                    if moment == "while the model looks":
                        self.while_looking = self.lasso
                    else:
                        self.pc.open_hook = self.lasso
                    with self.assertRaisesRegex(selection_module.Refused, NEWER):
                        self.pick(CUP)
                    self.assertIs(self.picture.selection, self.drawn)
                    self.assertEqual(self.picture.history, ["Open", "Lasso"])
                    self.assertEqual("app.open" in self.pc.commands(), moment == "while the mask is opened")
                    self.assert_left_as_found()

    def test_a_pick_that_adds_still_goes_in(self):
        self.while_looking = self.lasso
        self.pick(CUP, "add")
        self.assertEqual(self.picture.selection.tobytes(), ImageChops.screen(self.drawn, CUP).tobytes())
        self.assert_left_as_found()

    def test_the_artists_picture_is_in_front_again_right_after_the_mask_is_opened(self):
        """Each question in between is one more frame in which their picture is away."""
        self.pick(CUP)
        after = self.pc.log[self.pc.commands().index("app.open") + 1:]
        self.assertEqual(after[0], ("document.activate", {"document": 0}))
        self.assertNotIn("document.activate", [entry[0] for entry in after[1:]])
        self.assertEqual(self.picture.selection.tobytes(), CUP.tobytes())
        self.assert_left_as_found()


class SubtractRunTests(PickCase):
    def test_taking_the_same_object_away_again_selects_nothing(self):
        self.assertEqual(self.pick(CUP), "Object selected.")
        self.assertEqual(self.pick(CUP, "subtract"), "Subtracted from the selection.")
        self.assertIsNone(self.picture.selection)
        self.assertNotIn("image.duplicate", self.pc.commands())  # its own mask is known: nothing is read
        self.assertEqual(self.picture.history, ["Open", "Load Transparency", "Load Transparency"])  # one step each
        self.assert_left_as_found()

    def test_a_selection_made_in_photocraft_is_read_first(self):
        hard = CUP.point(lambda v: 255 if v >= 128 else 0)
        saucer = soft("rectangle", (300, 250, 420, 330), blur=0)
        self.picture.selection = ImageChops.lighter(hard, saucer)
        self.pick(CUP, "subtract")
        self.assertEqual(self.picture.selection.tobytes(), saucer.tobytes())
        self.assertEqual(self.pc.commands().count("image.duplicate"), 1)
        self.assertEqual(self.picture.history, ["Open", "Load Transparency"])
        self.assertEqual(self.selection.matte.tobytes(), saucer.tobytes())  # known now, for the next one
        self.assert_left_as_found()

    def test_after_an_add_the_seam_between_the_two_stays_as_photocraft_made_it(self):
        lid, spoon = soft("rectangle", (268, 100, 330, 240)), soft("ellipse", (380, 60, 440, 200))
        self.pick(CUP)
        self.pick(lid, "add")
        together = self.picture.selection
        self.assertEqual(together.tobytes(), ImageChops.screen(CUP, lid).tobytes())
        self.pick(spoon, "add")
        self.pick(spoon, "subtract")
        self.assertEqual(self.picture.selection.crop((0, 0, 360, 360)).tobytes(),
                         together.crop((0, 0, 360, 360)).tobytes())
        self.assertNotIn("image.duplicate", self.pc.commands())

    def test_another_selection_made_meanwhile_is_the_one_it_is_taken_from(self):
        saucer = soft("rectangle", (300, 250, 420, 330), blur=0)
        self.pick(CUP)

        def draw():
            self.picture.selection = ImageChops.lighter(CUP, saucer)
            self.picture.history.append("Lasso")
            self.picture.revision += 1

        self.while_looking = draw
        self.pick(CUP, "subtract")
        self.assertEqual(self.picture.selection.tobytes(), saucer.tobytes())

    def test_a_selection_made_while_it_is_read_is_never_written_over(self):
        self.picture.selection = CUP.copy()
        drawn = soft("rectangle", (300, 250, 420, 330))

        def draw():
            self.picture.selection = drawn
            self.picture.history.append("Lasso")
            self.picture.revision += 1

        self.pc.open_hook = draw  # in the moment the mask to load is opened
        with self.assertRaisesRegex(ValueError, PICK_STALE):
            self.pick(CUP, "subtract")
        self.assertIs(self.picture.selection, drawn)
        self.assert_left_as_found()

    def test_a_click_on_another_layer_while_it_is_read_is_no_other_selection(self):
        self.picture.layers.append({"id": 77, "name": "Text", "depth": 0})
        self.picture.selection = CUP.copy()

        def click():
            self.picture.layers.reverse()  # the other layer is the active one now
            self.picture.revision += 1  # which moves the revision, as PhotoCraft does, and leaves no step

        self.pc.open_hook = click
        self.pick(CUP, "subtract")
        self.assertIsNone(self.picture.selection)
        self.assertEqual(self.picture.history, ["Open", "Load Transparency"])
        self.assert_left_as_found()

    def test_a_mask_file_that_cannot_be_read_does_not_lose_the_pick(self):
        self.picture.selection = Image.new("L", CANVAS, 255)
        call = self.pc.call

        def spoil(method, **params):
            reply = call(method, **params)
            if method == "app.save" and "mask" in params["path"]:
                (self.exchange / params["path"]).write_bytes(b"half a file")
            return reply

        self.pc.call = spoil
        self.pick(CUP, "subtract")
        self.assertEqual(self.picture.selection.tobytes(), ImageChops.invert(CUP).tobytes())
        self.assertEqual([doc.name for doc in self.pc.docs], ["photo.png"])

    def test_a_selection_that_cannot_be_read_is_left_to_photocrafts_subtract(self):
        self.picture.selection = Image.new("L", CANVAS, 255)
        run = self.pc.run

        def refuse(command, **params):
            if command == "image.duplicate":
                raise ControlError("a modal dialog is open")
            return run(command, **params)

        self.pc.run = refuse
        self.pick(CUP, "subtract")
        self.assertEqual(self.picture.selection.tobytes(), ImageChops.invert(CUP).tobytes())


# (5, 6) The words ---------------------------------------------------------------------------------------------------

MISSED = "No object found at that point. Click inside it or describe what to select."


class WordsRunTests(PickCase):
    """Every view sends the words in its field along (the browser page and the older panel too)."""

    def test_a_click_and_a_box_never_use_them(self):
        self.pick(CUP, query="the red bicycle")
        self.assertEqual(self.asked.pop(), (DEFAULT_QUERY, [0.4, 0.4], None))
        self.pick(CUP, action="box", query="the red bicycle")
        self.assertEqual(self.asked.pop(), (DEFAULT_QUERY, None, [0.2, 0.2, 0.7, 0.8]))
        self.pick(CUP, query="x" * 900)  # not even looked at: too long for a search
        self.assertEqual(self.asked.pop()[0], DEFAULT_QUERY)

    def test_a_search_uses_them_on_the_whole_picture(self):
        self.pick(CUP, action="describe", query=" the red bicycle ")
        self.assertEqual(self.asked, [("the red bicycle", None, None)])


class CardCase(unittest.TestCase):
    """The Select card with the Refine card beside it, on the fixture of test_canvas_select."""

    def setUp(self):
        cards.SelectCards.setUp(self)
        self.state = {"state": "idle", "kind": "", "serial": 4}
        self.service.state.snapshot.side_effect = lambda: dict(self.state)

        def start(_kind, _params):
            self.state.update(state="running", kind="select", serial=self.state["serial"] + 1, message="", actions=[])

        self.service.start.side_effect = start
        self.words = self.card.bar.select_view_panel.query
        self.words.set("")
        self.build_cards()
        with patch.object(tk.Misc, "bind", autospec=True, side_effect=tk.Misc.bind) as bind:
            self.refresh = canvas_select.build(self.card)
        self.enter = next(c.args[2] for c in bind.call_args_list if c.args[:2] == (self.card.field, "<Return>"))
        self.side = SimpleNamespace(ws=self.ws, bar=self.card.bar, body=tk.Frame(self.root), close=Mock())
        self.side.body.pack()
        self.ws._pick_tool = "click"
        self.look = canvas_select.refine(self.side)
        self.panel = self.ws._refiner

    dispose = cards.SelectCards.dispose

    def build_cards(self):
        """What a test's bar needs besides, before the two cards are made."""

    def button(self, text, parent=None):
        return next(b for b in fields.widgets(parent or self.card.body, tk.Button) if b.cget("text").strip() == text)

    def asked(self):
        return self.service.start.call_args.args[1]

    def miss(self, message=MISSED, **more):
        """A click in the preview that ends with ``message``."""
        self.panel.press(SimpleNamespace(x=141, y=86))
        self.panel.submit()
        self.assertEqual(self.asked()["action"], "click")
        self.state.update(state="error", message=message, **more)
        self.look()


class WordsCardTests(CardCase):
    def test_after_a_miss_words_search_the_whole_picture(self):
        for name, search in (("Select", self.button("Select").invoke), ("Enter", lambda: self.enter(None))):
            with self.subTest(name):
                self.words.set("")
                self.miss()
                self.assertTrue(self.panel.target)
                self.words.set("the bicycle")
                search()
                asked = self.asked()
                self.assertEqual((asked["action"], asked["query"]), ("describe", "the bicycle"))
                self.assertNotIn("point", asked)
                self.assertIsNone(self.panel.target)  # the dot that missed is forgotten, on the picture too
                self.assertEqual(self.panel.note, "")
                self.state.update(state="done")

    def test_words_win_over_a_dot_that_was_never_sent(self):
        self.panel.press(SimpleNamespace(x=141, y=86))
        self.words.set("the bicycle")
        self.button("Select").invoke()
        self.assertEqual(self.asked()["action"], "describe")

    def test_without_words_select_takes_the_dot_and_after_a_miss_the_arrow_again(self):
        self.panel.press(SimpleNamespace(x=141, y=86))
        self.button("Select").invoke()
        self.assertEqual(self.asked()["action"], "click")
        self.state.update(state="error", message=MISSED)
        self.look()
        self.button("Select").invoke()
        self.assertEqual(self.service.start.call_count, 1)  # the same miss is not run again
        self.assertEqual((self.panel.tool, self.panel.target, self.panel.note), ("click", None, ""))

    def test_after_a_miss_the_small_cards_button_is_not_lit_until_the_next_click(self):
        self.miss()
        self.assertEqual((self.panel.apply["text"], str(self.panel.apply["state"])), ("Select object", "disabled"))
        self.assertEqual(self.panel.apply.why, MISSED)
        self.panel.press(SimpleNamespace(x=100, y=60))
        self.assertEqual(str(self.panel.apply["state"]), "normal")
        self.miss()
        self.state.update(state="cancelled")  # a pick that was stopped is not a miss: its dot can go again
        self.panel.press(SimpleNamespace(x=100, y=60))
        self.panel.submit()
        self.state.update(state="cancelled")
        self.look()
        self.assertEqual(str(self.panel.apply["state"]), "normal")

    def test_a_pick_that_only_the_picture_stopped_can_go_again_as_it_is(self):
        """Its words say "Try again" or "Pick again": the button that does it stays lit, on both cards."""
        for text in (PICK_STALE, PICTURE_CHANGED, STALE):
            with self.subTest(text):
                self.miss(text)
                point = self.panel.target
                self.assertEqual((self.panel.hint["text"], self.panel.hint["fg"]), (text, ui.WARN))
                for again in (self.panel.apply, self.button("Select")):
                    self.assertEqual(str(again["state"]), "normal")
                    again.invoke()
                    self.assertEqual((self.asked()["action"], self.asked()["point"]), ("click", point))
                    self.state.update(state="error", message=text)
                    self.look()
                self.state.update(state="done")

    def test_a_click_and_a_box_send_no_words(self):
        """Nor does Select what is inside my selection: a pick of its own takes none (test_v53_exact.py)."""
        self.words.set("the bicycle")
        for action, drawn in (("click", [(141, 86)]), ("box", [(60, 40), (180, 120)])):
            self.panel.choose(action)
            at = [SimpleNamespace(x=x, y=y) for x, y in drawn]
            self.panel.press(at[0])
            if len(at) > 1:
                self.panel.drag(at[1])
                self.panel.release(at[1])
            self.panel.submit()
            self.assertEqual((self.asked()["action"], self.asked()["query"]), (action, ""))
            self.state.update(state="done")
            self.look()

    def test_words_typed_while_a_click_is_prepared_do_not_stop_it(self):
        self.panel.press(SimpleNamespace(x=141, y=86))
        with patch.object(canvas_select, "_run") as request:
            self.panel.submit()
            self.words.set("the bi")
            request.call_args.args[-1](None, "")
        self.assertEqual(self.asked()["action"], "click")

    def test_the_hints_say_so(self):
        from roodini_photocraft.howto import hint
        from roodini_photocraft.tips import CONTROLS

        self.assertEqual(ui.tip_of(self.card.field), hint("select.words"))
        self.assertIn("press Enter", hint("select.words"))
        self.assertIn("A click or a box does not use the", CONTROLS["select.query"])  # the browser page's

    def search(self, words, ended):
        self.words.set(words)
        self.button("Select").invoke()
        self.assertEqual(self.asked()["query"], words)
        self.state.update(state=ended, message="")
        self.refresh()

    def test_words_that_found_something_are_replaced_by_typing(self):
        self.search("the bicycle", "done")
        self.assertEqual(self.words.get(), "the bicycle")  # they stay
        field = self.card.field
        fields.click(field, focused=False)
        self.assertEqual(fields.selected(field), (0, len("the bicycle")))
        fields.type_in(field, "the dog")
        self.assertEqual(self.words.get(), "the dog")
        fields.click(field, focused=False)  # these were not searched for: a click places the cursor
        self.assertIsNone(fields.selected(field))

    def test_so_they_are_when_the_keyboard_comes_by_itself_and_after_another_job(self):
        self.search("the bicycle", "done")
        self.state.update(kind="remove", state="done", serial=self.state["serial"] + 1)  # a Remove ran meanwhile
        self.card.field.winfo_id()
        self.card.field.event_generate("<FocusIn>")  # the toolbar's Select gives it the keyboard
        self.assertEqual(fields.selected(self.card.field), (0, len("the bicycle")))

    def test_words_that_missed_or_were_stopped_are_left_to_edit(self):
        for ended in ("error", "cancelled"):
            with self.subTest(ended):
                self.search("the bicycle", ended)
                self.state.update(kind="remove", state="done", serial=self.state["serial"] + 1)
                fields.click(self.card.field, focused=False)
                self.assertIsNone(fields.selected(self.card.field))


# (10) Make a selection ----------------------------------------------------------------------------------------------


class MakeASelectionTests(extras.CanvasFixture):
    def remove(self, box=None):
        self.pc["selection"] = box
        self.ws.navigate("remove")
        self.bar._update()
        self.sync()
        return self.ws.strips["remove"]

    def test_the_words_on_the_remove_bar_open_select(self):
        strip = self.remove()
        hit = next(h for h in strip.hits if h[4] == "click_it")
        self.assertGreater(hit[1], 60)  # the button in the bar's second row
        self.assertEqual(hit[5], hint("remove.click"))
        self.assertEqual([h[1] for h in strip.hits if h[4] == "method"], [13])  # the menu has its own button
        with patch.object(canvas_dropdown, "show") as menu:
            self.ws.invoke("click_it", strip, SimpleNamespace(x=hit[0] + 2, y=hit[1] + 2))
        menu.assert_not_called()
        self.assertEqual((self.ws.mode, self.ws.main.name), ("select", "select"))

    def test_with_a_selection_the_count_still_opens_the_methods(self):
        strip = self.remove([120, 380, 300, 180])
        self.assertIsNone(strip.state.step)
        self.assertNotIn("click_it", [h[4] for h in strip.hits])
        self.assertEqual(len([h for h in strip.hits if h[4] == "method"]), 2)

    def button(self):
        found = [b for b in extras.widgets(self.ws.main.body, tk.Button) if b.cget("text") == canvas_tools.POINT_AT and b.winfo_manager() and b.master.winfo_manager()]
        self.assertLessEqual(len(found), 1)
        return found[0] if found else None

    def edit(self, box=None):
        self.pc["selection"] = box
        self.bar.refresher.get()["models"]["fill"] = [("qwen", "Qwen Edit")]
        self.ws.navigate("fill")
        self.bar._fill_models()
        self.bar._model_picked("Qwen Edit")
        self.sync()

    def test_edits_line_has_the_same_way_beside_it(self):
        self.edit()
        lines = [" ".join(w.cget("text").split()) for w in extras.widgets(self.ws.main.body, tk.Label)]
        self.assertIn(canvas_tools.SELECT_FIRST, lines)
        self.assertEqual(ui.tip_of(self.button()), hint("card.make" if canvas_live.possible(self.ws.bar) else "card.make.card"))
        self.button().invoke()
        self.assertEqual(self.ws.mode, "select")

    def test_it_shows_only_while_something_must_be_selected(self):
        self.edit([120, 380, 300, 180])
        self.assertEqual(self.button()["fg"], canvas_tools.cw.DIM)  # a quiet one beside what is selected, for something else
        self.pc["selection"] = None
        self.sync()
        self.assertIsNotNone(self.button())
        self.ws.navigate("generate")
        self.sync()
        self.assertIsNone(self.button())

    def test_the_line_is_whole_and_fits_a_small_window(self):
        for width in (1920, 760, 520):
            with self.subTest(width):
                self.fixture.tether.rect.return_value = (0, 0, width, 900)
                self.edit()
                line = next(w for w in extras.widgets(self.ws.main.body, tk.Label)
                            if " ".join(w.cget("text").split()) == canvas_tools.SELECT_FIRST)
                self.ws.main.window.update_idletasks()
                self.assertLessEqual(self.ws.main.body.winfo_reqwidth(), width)
                room = max(280, min(670, self.ws.width - 74))
                self.assertLessEqual(line.winfo_reqwidth() + self.button().winfo_reqwidth(), room)


class MakeASelectionOnTheSmallBar(words.PaidRig):
    def test_its_third_row_opens_select_too(self):
        self.bar.prefs["canvasCompact"] = True
        strip = self.automatic_removal(box=None)
        self.assertIn((next_step.CLICK, canvas_strip.TEXT), words.drawn(strip))
        self.assertEqual(strip._hit(words.event(380, 110))[0], "click_it")


# (9) The shadow of a rough selection --------------------------------------------------------------------------------

ROUGH = (120, 50, 240, 190)  # a lasso round the object of test_cast, 3.5 times its size
SEEN = shadows.middle((245, 150, 300, 175))  # in the object's shadow, outside the lasso


class RoughSelectionTests(unittest.TestCase):
    def find(self, chosen, names=("red box", "red box"), picture=None, **answers):
        ask, segment, asked, described = shadows.model(names=names, **answers)
        found = cast.find(picture or shadows.picture(), chosen, ask, segment)
        return found, (asked, described)

    def test_its_shadow_goes_too(self):
        found, (_asked, described) = self.find(shadows.matte(ROUGH), casts={"shadow": [shadows.matte(shadows.SHADOW)]})
        self.assertEqual((found.words, found.looked), ("shadow", "found"))
        self.assertEqual((found.mask.getpixel(SEEN), found.mask.getpixel((50, 260))), (255, 0))
        self.assertEqual(described, ["the red box", "the shadow of the red box", "the reflection of the red box"])

    def test_an_exact_selection_is_asked_the_same_and_gets_the_same(self):
        exact = shadows.matte(shadows.OBJECT)
        cases = {
            "a shadow": dict(casts={"shadow": [shadows.matte(shadows.SHADOW)]}),
            "nothing": dict(casts={}),
            "the first name is something else": dict(
                names=("ball", "red box"), grounds={"the ball": [shadows.matte(shadows.ELSEWHERE)]},
                casts={"shadow": [shadows.matte(shadows.SHADOW)]}),
            # The first name is a part of the object: the second, which leads back, still wins.
            "a part of it first": dict(
                names=("lid", "red box"), grounds={"the lid": [shadows.matte((160, 85, 200, 100))]},
                casts={"shadow": [shadows.matte(shadows.SHADOW)]}),
        }
        for name, answers in cases.items():
            with self.subTest(name):
                results = []
                for switch in (True, False):
                    with patch.object(cast, "LOOSE", switch):
                        found, questions = self.find(exact, **answers)
                    results.append((found.mask.tobytes() if found.mask else None, found.words, found.name, found.looked,
                                    found.outline, questions))
                self.assertEqual(*results)

    def test_another_of_its_kind_beside_it_keeps_its_own_shadow(self):
        picture = Image.new("RGB", shadows.SIZE, (150, 140, 130))
        for box in shadows.GLASSES:
            ImageDraw.Draw(picture).rectangle(box, fill=(220, 230, 240))
        for box in shadows.BANDS:
            ImageDraw.Draw(picture).rectangle(box, fill=(80, 75, 70))
        found, _ = self.find(shadows.matte((140, 60, 220, 215)), names=("glass", "glass"), picture=picture,
                             grounds={"the glass": [shadows.matte(box) for box in shadows.GLASSES]},
                             casts={"shadow": [shadows.matte(*shadows.BANDS)]})
        self.assertEqual(found.words, "shadow")
        self.assertEqual([found.mask.getpixel(shadows.middle(band)) for band in shadows.BANDS], [0, 255, 0])

    def removal(self, chosen, casts, late=False):
        """The service's step of a removal with ``chosen``: (what it works on, what the artist is told)."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        svc, _described = shadows.service(folder.name, chosen=chosen)
        ask, segment, _asked, _described = shadows.model(names=("red box", "red box"), casts=casts)

        def answer(shown, description):
            if late and description.startswith("the reflection"):
                raise shadows.ComfyApiError("timed out waiting for the backend")
            return segment(shown, description)

        svc.selection.model.questions.side_effect = lambda app, cancel, seconds: (ask, answer)
        image = PCImage(svc.bridge, "doc", 0)
        self.assertEqual(svc._remove(image, {"removal": "rorem"}, 7, 1), ["layer"])
        return image.widened, svc.state.notices

    def test_the_artist_is_told_as_for_an_exact_selection(self):
        shadow = {"shadow": [shadows.matte(shadows.SHADOW)]}
        for late in (False, True):  # also when the time ran out after the shadow was found
            widened, told = self.removal(shadows.matte(ROUGH), shadow, late)
            self.assertEqual((widened.getpixel(SEEN), widened.getpixel((130, 60))), (255, 255))  # and the selection
            self.assertEqual(told, [cast.notice("shadow")])
        self.assertEqual(self.removal(shadows.matte(ROUGH), {}), (None, [cast.NOT_FOUND]))

    def test_a_shadow_that_was_selected_with_it_needs_no_word(self):
        both = shadows.matte((120, 50, 330, 200))
        widened, told = self.removal(both, {"shadow": [shadows.matte(shadows.SHADOW)]})
        self.assertEqual(told, [])
        self.assertEqual(widened.getpixel((130, 60)), 255)


# (8) Is Select ready? -----------------------------------------------------------------------------------------------

BOTH = [engine.select_row(engine.INT8), engine.select_row(engine.BF16)]
NOT_THERE = engine_link.OWN_SENTENCES[engine_link.NOT_INSTALLED]


class SelectFactsTests(unittest.TestCase):
    """What the toolbars find out for Select on Roodini's own engine (bar.Refresher)."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.comfy = Path(folder.name)
        (self.comfy / "main.py").write_text("", encoding="utf-8")
        settings = Settings(remote_fibo=False)
        settings.comfy_dir, settings.autostart, settings.extra_server_args = str(self.comfy), True, ""
        server = SimpleNamespace(is_healthy=lambda: False, url=lambda: "http://127.0.0.1:1")
        self.app = SimpleNamespace(settings=settings, models_root=self.comfy / "models", server=server)
        self.rows = [dict(row) for row in BOTH]
        self.other = self.app  # what Select runs on
        r = self.refresher = bar_module.Refresher.__new__(bar_module.Refresher)
        r.service = SimpleNamespace(app=self.app, app_for=lambda _mode: self.other, engine="")
        r.mode, r.lock, r.facts, r.inventories = "select", contextlib.nullcontext(), {}, {}
        r.look = Mock(side_effect=lambda app: {"comfy_ok": True, "rows": start.rows() + self.rows, "models": {}})

    def said(self, facts=None):
        """The Computer bar's second line in Select."""
        facts = self.refresher.select_look(self.other) if facts is None else facts
        return engine_link.tool_state(self.refresher.service, "select", facts).words

    def put(self, path):
        path = self.comfy / "models" / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")

    def test_without_an_engine_it_says_so_and_leads_to_it(self):
        found = {"comfy_ok": False, "comfy_problem": "none", "gpu_vendor": ""}
        self.refresher.look = Mock(return_value=found)
        facts = self.refresher.select_look(self.app)
        self.assertEqual({key: facts[key] for key in found}, found)
        self.assertEqual(self.said(facts), "not installed")

    def test_without_its_model_it_says_so_whatever_the_other_tools_have(self):
        self.assertEqual(self.said(), "no model yet")
        self.refresher.look = Mock(return_value={"comfy_ok": True, "rows": start.rows(lama_big=True) + self.rows})
        facts = self.refresher.select_look(self.app)
        now = engine_link.tool_state(self.refresher.service, "select", facts)
        self.assertEqual((now.words, now.sentence, now.live), ("no model yet", outcome.SELECT_NO_MODEL, True))
        self.assertEqual([row["id"] for row in facts["rows"]], [engine.INT8, engine.BF16])  # Manage models: its own

    def test_any_file_select_can_use_counts(self):
        self.rows[0]["installed"] = True
        self.assertEqual(self.said(), "ready")
        self.rows[0]["installed"] = False
        self.put("text_encoders/other_encoder.safetensors")
        self.assertEqual(self.said(), "no model yet")
        self.put("clip/mine/WeVisOne_VL_4B_bf16.safetensors")  # not in the list, and in a folder of its own
        self.assertEqual(self.said(), "ready")

    def test_what_is_not_certain_stays_ready(self):
        changes = {
            "folders of another place": lambda: (self.comfy / "extra_model_paths.yaml").write_text("a: b", "utf-8"),
            "an option for them": lambda: setattr(self.app.settings, "extra_server_args",
                                                  "--extra-model-paths-config D:/mine.yaml"),
            "an engine started by hand": lambda: setattr(self.app.settings, "autostart", False),
            "an engine too old for any model of it": lambda: (self.comfy / "comfyui_version.py").write_text(
                '__version__ = "0.44.9"\n', "utf-8"),
            "the look failed": lambda: setattr(self.refresher, "look", Mock(side_effect=RuntimeError("no"))),
        }
        for name, change in changes.items():
            with self.subTest(name):
                self.setUp()
                self.assertEqual(self.said(), "no model yet")
                change()
                self.assertEqual(self.said(), "ready")

    def test_an_engine_new_enough_needs_only_the_model(self):
        for version in ("0.45.0", "0.46", "1.0.0", "of my own"):
            (self.comfy / "comfyui_version.py").write_text(f"# made by the build\n__version__ = '{version}'\n", "utf-8")
            self.assertEqual(self.said(), "no model yet", version)

    def test_a_running_engine_is_asked(self):
        self.app.server.is_healthy = lambda: True
        answers = {"ready": engine.FakeClient(encoders=["elsewhere/wevisone_vl_2b_bf16.safetensors"]),
                   "no model yet": engine.FakeClient()}
        for words_, client in answers.items():
            with patch("roodini.comfy_api.ComfyClient", return_value=client):
                self.assertEqual(self.said(), words_)
        # An engine too old for Select needs an update, not a download: a pick says so.
        with patch("roodini.comfy_api.ComfyClient", return_value=engine.FakeClient(nodes=())):
            self.assertEqual(self.said(), "ready")
        with patch("roodini.comfy_api.ComfyClient", side_effect=OSError("busy")):
            self.assertEqual(self.said(), "ready")

    def test_select_elsewhere_never_shows_a_false_alarm(self):
        others = {
            "routed to another computer": SimpleNamespace(settings=Settings(remote_fibo=True)),
            "the helper engine": SimpleNamespace(settings=Settings(remote_fibo=False), selection_helper=True),
            "an engine of its own": SimpleNamespace(settings=Settings(remote_fibo=False)),
        }
        for name, app in others.items():
            with self.subTest(name):
                self.other = app
                facts = self.refresher.select_look(app)
                self.assertNotIn("select_model", facts)
                self.assertTrue(facts["comfy_ok"])
                if app.settings.remote_fibo is False:
                    self.assertEqual(self.said(facts), "ready")
                self.assertEqual(self.refresher.get()["comfy_ok"], True)  # before its first look too

    def test_an_engine_that_answers_is_enough_also_without_its_folder(self):
        # The artist starts a ComfyUI of their own, and Roodini knows its address but no folder of it.
        self.refresher.look = Mock(return_value={"comfy_ok": False})
        self.assertEqual(self.said(), "not installed")
        self.app.server.is_healthy = lambda: True
        self.assertEqual(self.said(), "ready")

    def test_before_the_first_look_it_says_what_the_other_tools_know(self):
        self.assertEqual(self.said(self.refresher.get()), "AI is starting")  # nobody looked yet
        self.refresher.facts = {"comfy_ok": False, "source": ""}
        self.assertEqual(self.said(self.refresher.get()), "not installed")
        self.refresher.facts = {"comfy_ok": True, "source": "", "running": False, "rows": [], "models": {}}
        self.assertEqual(self.said(self.refresher.get()), "not running")
        self.refresher.facts = {"comfy_ok": True, "source": "", "rows": [], "models": {}}
        self.assertEqual(self.said(self.refresher.get()), "ready")  # its model was not looked for: no alarm

    def test_the_browser_page_says_the_same_about_the_engine(self):
        from roodini_photocraft.web import Api

        folder = self.comfy / "profile"
        folder.mkdir()
        svc = SimpleNamespace(app=self.app, app_for=lambda mode: self.app, state=service_module.JobState(), engine="",
                              busy=lambda: False, photocraft=lambda: {"connected": True}, setup_progress=lambda: None,
                              bridge=SimpleNamespace(profile=folder))
        for answers in (True, False):  # App.comfy_ready: a folder of an engine, or one that answers
            self.app.comfy_ready = lambda answers=answers: answers
            state = Api(svc).state("select")
            self.assertEqual(state["computer"]["words"], "ready" if answers else "not installed")
            self.assertTrue(state["comfyReady"])  # the page keeps its Select view
        self.app.settings.remote_fibo = True  # another computer: nothing is asked
        self.app.comfy_ready = Mock(side_effect=AssertionError)
        self.app.source_label = lambda: "Studio"
        self.assertNotEqual(Api(svc).state("select")["computer"]["words"], "not installed")


class SelectNeedsTests(unittest.TestCase):
    """canvas_start in Select: when the setup card is due, and what it offers."""

    def bar(self, **facts):
        return engine.select_bar({"comfy_ok": True, "rows": [], "models": {}, **facts}, tab="select")

    def test_the_setup_card_is_due_as_in_the_other_tools(self):
        self.assertEqual(canvas_start.needs_setup(self.bar(comfy_ok=False)), canvas_start.ENGINE)
        nothing = dict(rows=BOTH, engine_rows=start.rows() + BOTH, select_model=False)
        self.assertEqual(canvas_start.needs_setup(self.bar(**nothing)), canvas_start.MODELS)
        for name, facts in {
            "only Select's is missing, as its card says": dict(nothing, engine_rows=start.rows(lama_big=True) + BOTH),
            "Select has its model": dict(nothing, select_model=True),
            "not known": dict(nothing, select_model=None),
        }.items():
            with self.subTest(name):
                self.assertEqual(canvas_start.needs_setup(self.bar(**facts)), "")


class SelectOfferCase(CardCase):
    """The Select card and the Refine card on Roodini's own engine; ``facts`` is what the toolbars found."""

    def setUp(self):
        self.facts = {"comfy_ok": True, "rows": list(BOTH), "engine_rows": start.rows(lama_big=True) + BOTH,
                      "models": {}, "select_model": False}
        super().setUp()

    def build_cards(self):
        """The fixture's bar gets what these cards ask it for."""
        bar, service = self.card.bar, self.service
        self.ws.bar, service.setup = bar, start.newcomer()
        service.app.settings = Settings(remote_fibo=False)
        service.app.catalog = start.ENTRIES + engine.SELECT_ENTRIES
        service.app_for.return_value = service.app
        bar.tab = SimpleNamespace(get=lambda: "select")
        bar.refresher = SimpleNamespace(get=lambda: self.facts, hw=None, wake=Mock())
        bar.call_soon = lambda fn, *args: fn(*args)

    def shown(self, card=None):
        """Every word on a card that is packed, and its buttons by their words."""
        parent = (card or self.card).body

        def packed(widget):
            return widget is parent or (bool(widget.winfo_manager()) and packed(widget.master))

        found = [w for w in fields.widgets(parent, (tk.Label, tk.Button)) if packed(w)]
        return ([w.cget("text").strip() for w in found if isinstance(w, tk.Label)],
                {w.cget("text").strip(): w for w in found if isinstance(w, tk.Button)})

    def tick(self):
        self.refresh()
        self.look()


GET = "Get Select's model (2.7 GB)"


class SelectOfferTests(SelectOfferCase):
    def test_both_cards_offer_the_model_with_its_size(self):
        self.tick()
        for card in (self.card, self.side):
            labels, buttons = self.shown(card)
            self.assertIn(canvas_start.SELECT_NEEDS, labels)
            self.assertIn(GET, buttons)
        self.card.bar.refresher.hw = engine.card_hw(12)  # a roomier graphics card: the larger one
        self.facts = dict(self.facts)
        self.tick()
        self.assertIn("Get Select's model (4.6 GB)", self.shown()[1])

    def test_a_press_gets_it_and_the_card_shows_how_far_it_is(self):
        self.tick()
        self.shown()[1][GET].invoke()
        self.service.setup.act.assert_called_once_with("get", engine.INT8)
        self.assertIn(canvas_start.SELECT_GETTING.format(status="Waiting"), self.shown()[0])
        self.assertNotIn(GET, self.shown()[1])
        coming = [engine.select_row(engine.INT8, status="Downloading 12%"), BOTH[1]]
        self.facts = dict(self.facts, rows=coming, engine_rows=coming)
        self.tick()
        self.assertIn("Select's model: Downloading 12%. You can keep working.", self.shown()[0])
        self.assertIn("Select's model: Downloading 12%. You can keep working.", self.shown(self.side)[0])
        half = [engine.select_row(engine.INT8, status="Partly downloaded", partial=True), BOTH[1]]
        self.facts = dict(self.facts, rows=half, engine_rows=half)
        self.tick()  # stopped in Manage models, or it failed
        labels, buttons = self.shown()
        self.assertIn(canvas_start.SELECT_STOPPED, labels)
        self.assertIn(GET, buttons)
        there = [engine.select_row(engine.INT8, installed=True), BOTH[1]]
        self.facts = dict(self.facts, rows=there, engine_rows=there, select_model=True)
        self.tick()
        for card in (self.card, self.side):
            labels, buttons = self.shown(card)
            self.assertFalse([text for text in (*labels, *buttons) if "model" in text], card)
        self.facts = dict(self.facts, rows=list(BOTH), engine_rows=list(BOTH), select_model=False)
        self.tick()  # deleted in Manage models: missing again, not a download that stopped
        self.assertIn(canvas_start.SELECT_NEEDS, self.shown()[0])

    def test_why_it_does_not_come_is_said(self):
        """The setup loads it. What holds that up stands on its card, and this line leads there."""
        self.tick()
        self.shown()[1][GET].invoke()
        setup = self.service.setup
        setup.wish = Wish(made=1.0, way="theirs", models=[engine.INT8], got={})
        setup.size.return_value, setup.until.return_value = "2.7 GB", "a while"
        setup.bar_line.return_value = "needs you"
        self.tick()
        for card in (self.card, self.side):
            labels, buttons = self.shown(card)
            self.assertIn("This needs one more part, 2.7 GB. The setup of the AI on this computer needs you.", labels)
            self.assertNotIn(GET, buttons)
            with patch.object(guide_card, "open_card") as opened:
                buttons[canvas_start.MENU].invoke()
            opened.assert_called_once_with(self.ws)

    def test_nothing_is_shown_while_it_is_there_or_not_known(self):
        for known in (True, None):
            self.facts = dict(self.facts, select_model=known)
            self.tick()
            for card in (self.card, self.side):
                self.assertFalse([text for text in self.shown(card)[0] if "Select" in text])
        self.facts.pop("select_model")  # Select runs on another computer
        self.tick()
        self.assertNotIn(GET, self.shown()[1])

    def test_without_an_engine_it_leads_to_the_setup_card(self):
        self.facts = {"comfy_ok": False, "rows": [], "models": {}}
        self.tick()
        for card in (self.card, self.side):
            labels, buttons = self.shown(card)
            self.assertIn(NOT_THERE, labels)
            with patch.object(guide_card, "open_card") as opened:
                buttons[canvas_start.MENU].invoke()
            opened.assert_called_once_with(self.ws)

    def test_the_mask_tools_need_no_model(self):
        self.tick()
        self.panel.choose("paint")
        self.look()
        self.assertNotIn(GET, self.shown(self.side)[1])

    def test_the_cards_keep_their_size(self):
        self.tick()
        self.root.update_idletasks()
        self.assertLessEqual(self.card.body.winfo_reqwidth(), 725)
        self.assertLessEqual(self.card.body.winfo_reqheight(), 225)
        self.miss(outcome.SELECT_NO_MODEL, actions=["models"], detail="SelectModelMissing: no file")
        self.root.update_idletasks()
        self.assertLessEqual(self.side.body.winfo_reqwidth(), 340)
        self.assertLessEqual(self.side.body.winfo_reqheight(), 500)


class PickFailedTests(SelectOfferCase):
    """A pick made in the Refine card says what went wrong with the buttons that help, not only words."""

    def test_for_want_of_the_model_the_button_that_gets_it(self):
        for known in (False, None):  # also where the toolbars could not tell
            with self.subTest(known=known):
                self.facts = dict(self.facts, select_model=known)
                self.miss(outcome.SELECT_NO_MODEL, actions=["models"], detail="SelectModelMissing: no file")
                labels, buttons = self.shown(self.side)
                self.assertIn(GET, buttons)
                self.assertIn(canvas_start.SELECT_NEEDS, labels)
                self.assertNotIn(outcome.SELECT_NO_MODEL, labels)  # said once
                self.assertEqual(str(self.panel.apply["state"]), "disabled")
        self.facts = dict(self.facts, select_model=True)  # it came: the same dot can go again
        self.look()
        self.assertNotIn(GET, self.shown(self.side)[1])
        self.assertNotIn(outcome.SELECT_NO_MODEL, self.shown(self.side)[0])
        self.assertEqual(str(self.panel.apply["state"]), "normal")

    def test_the_same_after_a_search_by_words(self):
        self.ws.told = {"text": outcome.SELECT_NO_MODEL, "level": "fail", "detail": "", "actions": ("models",),
                        "more": ()}
        self.ws.told_here = lambda: self.ws.told
        self.facts = dict(self.facts, select_model=None)
        self.refresh()
        labels, buttons = self.shown()
        self.assertIn(GET, buttons)
        self.assertNotIn(outcome.SELECT_NO_MODEL, labels)
        for known in (True, None):  # it came; and nothing old is said once the toolbars cannot tell again
            self.facts = dict(self.facts, select_model=known)
            self.refresh()
            self.assertFalse([text for text in self.shown()[0] if "model" in text], known)

    def test_once_the_engine_is_there_the_old_failure_is_not_said_again(self):
        text = "Roodini needs an AI engine on this computer. Set it up, or choose its folder, in Computer settings."
        said = {"text": text, "level": "fail", "detail": "", "actions": ("setup",), "more": ()}
        self.ws.told_here = lambda: said
        engine_there, self.facts = dict(self.facts, select_model=True), {"comfy_ok": False, "rows": [], "models": {}}
        self.miss(text, actions=["setup"], detail="BackendUnavailable: ComfyUI was not found at ''")
        self.refresh()
        for card in (self.card, self.side):
            self.assertIn(NOT_THERE, self.shown(card)[0])  # said once, with the button that leads to the setup
            self.assertNotIn(text, self.shown(card)[0])
        self.facts = engine_there
        self.tick()
        for card in (self.card, self.side):
            self.assertFalse([words_ for words_ in self.shown(card)[0] if "engine" in words_], card)
        self.assertEqual(str(self.panel.apply["state"]), "normal")

    def test_on_another_computer_nothing_is_said_about_the_model_of_this_one(self):
        said = {"text": outcome.SELECT_NO_MODEL, "level": "fail", "detail": "", "actions": ("models",), "more": ()}
        self.ws.told_here = lambda: said
        self.miss(outcome.SELECT_NO_MODEL, actions=["models"], detail="SelectModelMissing: no file")
        self.refresh()
        self.assertIn(GET, self.shown()[1])
        self.service.app_for.return_value = SimpleNamespace(settings=Settings(remote_fibo=True))  # Computer > Studio
        self.facts = {"comfy_ok": True, "rows": [], "models": {}, "source": "studio"}
        self.tick()
        for card in (self.card, self.side):
            labels, buttons = self.shown(card)
            self.assertFalse([text for text in (*labels, *buttons) if "model" in text], card)
        self.assertEqual(str(self.panel.apply["state"]), "normal")  # the same dot can go there

    def test_other_failures_bring_their_buttons_too(self):
        self.facts = dict(self.facts, select_model=True)
        off = engine_link.OWN_SENTENCES[engine_link.NOT_ANSWERING]
        self.miss(off, actions=["setup", "again"], detail="BackendUnavailable: refused")
        labels, buttons = self.shown(self.side)
        self.assertIn(off, labels)
        self.assertLessEqual({outcome.ACTIONS["setup"], outcome.ACTIONS["again"], "Details"}, set(buttons))
        buttons[outcome.ACTIONS["setup"]].invoke()
        self.ws.panel.assert_called_with("local_engine")
        target = self.panel.target
        self.shown(self.side)[1][outcome.ACTIONS["again"]].invoke()  # the same dot once more
        self.assertEqual((self.asked()["action"], tuple(self.asked()["point"])), ("click", target))
        self.assertEqual(self.service.start.call_count, 2)

    def test_a_click_beside_the_picture_says_its_own_words_not_the_last_failures(self):
        self.facts = dict(self.facts, select_model=True)
        self.miss(engine_link.OWN_SENTENCES[engine_link.NOT_ANSWERING], actions=["setup", "again"])
        self.panel.missed_on_picture("Click inside the picture.")
        labels, buttons = self.shown(self.side)
        self.assertIn("Click inside the picture.", labels)
        self.assertNotIn(outcome.ACTIONS["again"], buttons)

    def test_a_plain_miss_offers_the_box_and_its_cross_takes_the_dot_away(self):
        self.facts = dict(self.facts, select_model=True)
        self.miss(actions=["box"], detail="NothingFound: " + MISSED)
        labels, buttons = self.shown(self.side)
        self.assertIn(MISSED, labels)
        self.assertNotIn("Details", buttons)  # it would only say the same again
        buttons[outcome.ACTIONS["box"]].invoke()
        self.assertEqual((self.panel.tool, self.panel.target, self.panel.note), ("box", None, ""))
        self.panel.choose("click")
        self.miss(actions=["box"])
        self.panel.said.close()
        self.assertEqual((self.panel.target, self.panel.note), (None, ""))


class SelectOnTheToolbarsTests(unittest.TestCase):
    """The real toolbars in Select, on Roodini's own engine (the fixture of test_r4_start)."""

    tearDown = start.WorkspaceTests.tearDown

    def setUp(self):
        start.WorkspaceTests.setUp(self)
        self.service.setup = start.newcomer()
        self.ws.navigate("select")

    def entries(self, n):
        """The first ``n`` entries of the Computer bar's menu, each with what it opens."""
        menu = tk.Menu(self.bar.root, tearoff=False)
        self.addCleanup(menu.destroy)
        canvas_engine.engine_menu(self.ws, menu, lambda fn: fn)
        out = []
        for i in range(n):
            with patch.object(self.ws, "panel") as panel, patch.object(guide_card, "open_card", side_effect=lambda _ws: panel("the setup")):
                menu.invoke(i)
            out.append((menu.entrycget(i, "label"), panel.call_args.args[0]))
        return out

    def test_without_an_engine(self):
        self.ws.sync()
        self.assertIsNone(self.ws.side)  # what opens by itself is the setup's own card (guide_card.offer)
        buttons = [b.cget("text").strip() for b in self.fixture._widgets(self.ws.main.body, tk.Button)]
        self.assertIn(canvas_start.MENU, buttons)
        state = self.ws.strips["engine"].state
        self.assertEqual(state.status, "not installed")
        self.assertTrue(state.engine_tip.endswith(canvas_start.CLICK))
        self.assertEqual(self.entries(1), [(canvas_start.MENU, "the setup")])

    def test_without_its_model(self):
        self.facts.update(comfy_ok=True, rows=list(BOTH), engine_rows=start.rows(lama_big=True) + BOTH, models={},
                          select_model=False)
        self.ws.sync()
        self.assertIsNone(self.ws.side)  # Select's own card offers it: no other card comes up
        state = self.ws.strips["engine"].state
        self.assertEqual((state.source, state.status), ("This computer", "no model yet"))
        self.assertTrue(state.engine_tip.endswith(canvas_start.CLICK_MODEL))
        self.assertEqual(self.entries(2), [(canvas_start.MENU, "the setup"), (canvas_start.GET_MODEL, "models")])
        self.assertIn(GET, [b.cget("text").strip() for b in self.fixture._widgets(self.ws.main.body, tk.Button)])

    def test_manage_models_without_an_engine_does_not_wait_for_ever(self):
        self.ws.panel("models")
        labels = [w.cget("text") for w in self.fixture._widgets(self.ws.side.body, tk.Label)]
        self.assertEqual(labels.count(NOT_THERE), 1)
        self.assertNotIn("Looking for Select's model…", labels)


if __name__ == "__main__":
    unittest.main()
