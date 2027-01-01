# SPDX-License-Identifier: Apache-2.0
"""What passes between Roodini and PhotoCraft as files, on an in-memory PhotoCraft (no editor, no engine).

- Recent Files: the helper pictures Roodini opens take a few fixed names, so PhotoCraft's Recent Files list keeps the
  artist's own files; two open tabs never share a name, and a second try of one prompt gets a name of its own.
- 16 bit: a 16-bit document's selection and grey picture arrive scaled to 8 bits, not cut off, so soft edges stay soft
  and greys stay grey.
- Colour modes: a picture that cannot take a new layer (Indexed Color, Bitmap, Multichannel) stops before any work
  with a plain sentence; a CMYK or Lab one carries on with a note that its result is converted.
"""

import io
import itertools
import struct
import sys
import tempfile
import threading
import time
import unittest
import zlib
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import key_ring  # noqa: E402, F401  (no test asks for real keys)
from roodini_photocraft import bridge as bridge_module  # noqa: E402
from roodini_photocraft import canvas_batch  # noqa: E402
from roodini_photocraft.bridge import (  # noqa: E402
    CONVERTED,
    HELPER_NAMES,
    NO_LAYERS,
    PCImage,
    PCLayer,
    PhotoCraftBridge,
    eight_bit,
    helper_tab,
)
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.menu import SCRATCH_NAME, Watcher  # noqa: E402
from roodini_photocraft.selection import Selection, key_for  # noqa: E402
from roodini_photocraft.service import JobState, Service  # noqa: E402

from roodini.app import UnsupportedImage  # noqa: E402
from roodini.backend import describe_error  # noqa: E402
from roodini.geometry import Rect  # noqa: E402

SIZE = (64, 48)
IDS = itertools.count(1000)
INDEXED = NO_LAYERS["indexed"]


def png16(width, height, channels, samples):
    """A real 16-bit PNG (grey, grey and alpha, RGB or RGBA) from 16-bit ``samples``, row by row."""
    color_type = {1: 0, 2: 4, 3: 2, 4: 6}[channels]
    raw = bytearray()
    stride = width * channels
    for y in range(height):
        raw.append(0)
        for value in samples[y * stride:(y + 1) * stride]:
            raw += struct.pack(">H", value)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 16, color_type, 0, 0, 0)
    body = chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b"")
    return b"\x89PNG\r\n\x1a\n" + body


def save(doc, target):
    """What PhotoCraft's PNG save writes for ``doc``: 8 bits, or 16 bits (each value v as v * 257) for a 16-bit
    document, a grey one and a selection as a 16-bit grey PNG."""
    picture = doc.picture
    if doc.depth != 16:
        picture.save(target)
    elif picture.mode == "L":
        picture.convert("I;16").point(lambda v: v * 257).save(target)
    else:
        rgba = picture.convert("RGBA")
        Path(target).write_bytes(png16(*rgba.size, 4, [v * 257 for v in rgba.tobytes()]))


def soft_selection():
    """A feathered ellipse: fully selected inside, a soft edge around it."""
    mask = Image.new("L", SIZE, 0)
    ImageDraw.Draw(mask).ellipse((12, 8, 52, 40), fill=255)
    return mask.filter(ImageFilter.GaussianBlur(4))


def grey_picture():
    """A grey picture with every step from dark to light, middle grey in the middle."""
    return Image.linear_gradient("L").resize(SIZE).point(lambda v: 40 + v * 3 // 4)


def shares(mask):
    """(partly selected, fully selected) shares of a mask."""
    counts = mask.histogram()
    total = sum(counts)
    return sum(counts[1:255]) / total, counts[255] / total


class Doc:
    """One PhotoCraft tab."""

    def __init__(self, name, picture, mode="Rgb", depth=8, selection=None, path=None):
        self.name, self.picture, self.mode, self.depth = name, picture, mode, depth
        self.selection, self.path = selection, path
        self.layers = [{"id": next(IDS), "name": "Background", "depth": 0}]
        self.channels, self.history, self.revision = {}, ["Open"], 1


class Editor:
    """The control client as the bridge uses it, on tabs held here. ``app.open`` keeps a Recent Files list as PhotoCraft
    does (one entry per file, newest first, 20 at most) and notes every open of a name an open tab already has."""

    def __init__(self, exchange):
        self.exchange = Path(exchange)
        self.docs, self.active = [], None
        self.log, self.opened, self.recent, self.clashes = [], [], [], []
        self.open_delay, self.open_hook = 0.0, None
        self.lock = threading.RLock()

    def add(self, doc):
        with self.lock:
            self.docs.append(doc)
            self.active = len(self.docs) - 1
            return doc

    def front(self):
        return self.docs[self.active]

    def names(self):
        return [doc.name for doc in self.docs]

    def view(self, doc):
        box = doc.selection.getbbox() if doc.selection is not None else None
        return {"name": doc.name, "path": doc.path, "width": doc.picture.width, "height": doc.picture.height,
                "mode": doc.mode, "depth": doc.depth, "revision": doc.revision, "history": list(doc.history),
                "hasSelection": box is not None,
                "selectionBounds": [box[0], box[1], box[2] - box[0], box[3] - box[1]] if box else None,
                "activeLayer": doc.layers[-1]["id"]}

    def call(self, method, **params):
        if method == "app.open":
            return self._open(params["path"])
        with self.lock:
            self.log.append((method, params))
            if method == "ui.inspect":
                documents = [{"index": i, "name": d.name, "path": d.path, "revision": d.revision,
                              "width": d.picture.width, "height": d.picture.height} for i, d in enumerate(self.docs)]
                return {"session": {"active": self.active, "documents": documents},
                        "document": self.view(self.front()) if self.docs else {}}
            if method == "app.save":
                save(self.front(), self.exchange / params["path"])
                return {"path": params["path"], "warnings": []}
        raise AssertionError(f"unexpected call {method}")

    def _open(self, rel):
        path = self.exchange / rel
        with self.lock:
            self.log.append(("app.open", {"path": rel}))
            with Image.open(path) as picture:  # PhotoCraft has read the file when app.open returns
                picture.load()
                pixels = picture.convert("RGBA")
            if self.open_hook is not None:
                self.open_hook()
        time.sleep(self.open_delay)
        with self.lock:
            if path.name.casefold() in {name.casefold() for name in self.names()}:
                self.clashes.append(path.name)
            self.opened.append(path.name)
            entry = str(path.resolve()).casefold()
            if entry in self.recent:
                self.recent.remove(entry)
            self.recent.insert(0, entry)
            del self.recent[20:]
            self.add(Doc(path.name, pixels, path=str(path)))
            return {"name": path.name}

    def run(self, command, **params):
        with self.lock:
            self.log.append((command, params))
            doc = self.front()
            if command == "document.inspect":
                return self.view(self.docs[params["document"]] if "document" in params else doc)
            if command == "document.activate":
                self.active = int(params["document"])
                return {}
            if command == "image.duplicate":
                self.add(Doc(params["name"], doc.picture.copy(), doc.mode, doc.depth))
                return {"document": self.active, "name": params["name"]}
            if command == "select.saveSelection":
                selected = doc.selection if doc.selection is not None else Image.new("L", doc.picture.size)
                self.docs[params["document"]].channels[params["name"]] = selected.copy()
                return {}
            if command == "channel.duplicate":
                self.add(Doc(params["name"], doc.channels[params["channel"]].copy(), "Grayscale", doc.depth))
                return {}
            if command == "file.close":
                closed = int(params["document"])
                del self.docs[closed]
                if closed == self.active:
                    self.active = len(self.docs) - 1 if self.docs else None
                elif closed < self.active:
                    self.active -= 1
                return {}
            if command == "layer.list":
                return {"layers": [dict(row) for row in doc.layers]}
            if command == "layer.copyToDocument":
                target = self.docs[params["document"]]
                rows = [{"id": next(IDS), "name": "Copy", "depth": 0} for _ in params["layers"]]
                target.layers.extend(rows)
                return {"layers": [row["id"] for row in rows]}
            if command == "layer.new.group":
                row = {"id": next(IDS), "name": params["name"], "depth": 0}
                doc.layers.append(row)
                return {"layer": row["id"]}
            if command in ("select.loadSelection", "select.modify.expand", "select.modify.feather",
                           "layer.layerMask.revealSelection", "layer.setProps", "layer.moveTo", "layer.select",
                           "edit.contentAwareFill"):
                return {}
        if command == "history.options":  # an older PhotoCraft
            raise ControlError("engine.execute: unknown command `history.options`")
        raise AssertionError(f"unexpected command {command}")


class BridgeCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "profile").mkdir()

    def rig(self, picture=None, mode="Rgb", depth=8, selection=None):
        pc = Editor(self.root / "exchange")
        bridge = PhotoCraftBridge(pc, self.root / "exchange", self.root / "profile")
        picture = picture if picture is not None else Image.new("RGBA", SIZE, (90, 120, 150, 255))
        pc.add(Doc("photo.png", picture, mode, depth, selection, path="C:/art/photo.png"))
        return pc, bridge

    def image(self, bridge):
        return bridge.track(bridge.active_image())

    def leftovers(self):
        return sorted(path.name for path in (self.root / "exchange").iterdir())


class SixteenBitTests(BridgeCase):
    VALUES = (0, 255, 256, 257, 32767, 32896, 65280, 65535)
    HIGH_BYTES = (0, 0, 1, 1, 127, 128, 255, 255)

    def test_a_16_bit_grey_png_keeps_its_greys(self):
        _pc, bridge = self.rig()
        (self.root / "exchange" / "grey.png").write_bytes(png16(len(self.VALUES), 1, 1, self.VALUES))
        read = bridge._read("grey.png")
        self.assertEqual(read.mode, "L")
        self.assertEqual(tuple(read.getdata()), self.HIGH_BYTES)
        self.assertEqual(self.leftovers(), [])
        # Pillow's own conversion, the one the bridge used before, cuts them off.
        with Image.open(io.BytesIO(png16(len(self.VALUES), 1, 1, self.VALUES))) as raw:
            self.assertEqual(list(raw.convert("L").getdata()), [0, 255, 255, 255, 255, 255, 255, 255])

    def test_every_kind_of_16_bit_grey_is_scaled_alike(self):
        for mode in ("I", "I;16", "I;16B", "I;16L"):
            picture = Image.new(mode, (len(self.VALUES), 1))
            for x, value in enumerate(self.VALUES):
                picture.putpixel((x, 0), value)
            scaled = eight_bit(picture)
            self.assertEqual((scaled.mode, tuple(scaled.getdata())), ("L", self.HIGH_BYTES), mode)

    def test_8_bit_pictures_and_16_bit_colour_read_as_before(self):
        _pc, bridge = self.rig()
        exchange = self.root / "exchange"
        for name, channels in (("rgb16.png", 3), ("rgba16.png", 4), ("grey-alpha16.png", 2)):
            samples = [v for v in self.VALUES for _ in range(channels)]
            (exchange / name).write_bytes(png16(len(self.VALUES), 1, channels, samples))
        for name, mode in (("rgb16.png", "RGB"), ("rgba16.png", "RGBA"), ("grey-alpha16.png", "RGBA")):
            read = bridge._read(name)
            self.assertEqual(read.mode, mode, name)
            self.assertEqual(tuple(pixel[0] for pixel in read.getdata()), self.HIGH_BYTES, name)
        profile = b"\0" * 16 + b"RGB " + b"\0" * 16 + b"acsp" + b"\0" * 88
        samples = {"L": grey_picture(), "LA": grey_picture().convert("LA"), "P": grey_picture().convert("P"),
                   "RGBA": Image.new("RGBA", SIZE, (10, 200, 30, 128))}
        for mode, picture in samples.items():
            picture.save(exchange / "eight.png", icc_profile=profile if mode == "RGBA" else None)
            read = bridge._read("eight.png")
            self.assertEqual((read.mode, read.tobytes()), (mode, picture.tobytes()), mode)
        self.assertEqual(read.info.get("icc_profile"), profile)  # the profile a result is tagged with stays
        self.assertEqual(self.leftovers(), [])

    def selection_in(self, depth):
        _pc, bridge = self.rig(mode="Rgb", depth=depth, selection=soft_selection())
        image = self.image(bridge)
        self.assertTrue(bridge.capture_selection(image))
        return Image.frombytes("L", SIZE, image.selection)

    def test_a_soft_selection_in_a_16_bit_document_stays_soft(self):
        eight, sixteen = self.selection_in(8), self.selection_in(16)
        self.assertGreater(shares(eight)[0], 0.15)  # the soft edge
        self.assertEqual(sixteen.tobytes(), eight.tobytes())
        self.assertEqual(self.leftovers(), [])

    def test_a_16_bit_grey_picture_and_its_selection_arrive_as_they_are(self):
        picture = grey_picture()
        results = {}
        for depth in (8, 16):
            pc, bridge = self.rig(picture=picture, mode="Grayscale", depth=depth, selection=soft_selection())
            visible, selection = bridge._snapshot(self.image(bridge))
            results[depth] = visible, selection
            self.assertEqual(pc.names(), ["photo.png"])  # every copy closed again
        visible, selection = results[16]
        self.assertEqual(visible.mode, "RGBA")
        self.assertEqual(visible.getpixel((32, 24))[:3], (picture.getpixel((32, 24)),) * 3)  # middle grey, not white
        self.assertEqual(visible.tobytes(), results[8][0].tobytes())
        self.assertEqual(selection.tobytes(), results[8][1].tobytes())
        self.assertGreater(shares(selection)[0], 0.15)

    def test_the_select_preview_of_a_16_bit_grey_picture_shows_its_greys(self):
        picture = grey_picture()
        pc, bridge = self.rig(picture=picture, mode="Grayscale", depth=16)
        selection = Selection(bridge)
        selection.capture(key_for(pc.active, pc.view(pc.front())))
        self.assertEqual(selection.source.getpixel((32, 24)), (picture.getpixel((32, 24)),) * 3)
        self.assertEqual(self.leftovers(), [])


class ColourModeTests(BridgeCase):
    def check(self, mode, name="photo.png"):
        pc, bridge = self.rig(mode=mode)
        pc.front().name = name
        notes = []
        bridge.notify = notes.append
        image = self.image(bridge)
        pc.log.clear()
        bridge.check_mode(image)
        return pc, bridge, image, notes

    def test_a_picture_that_cannot_take_a_layer_is_named_before_any_work(self):
        for mode, words in (("Indexed", "indexed colors"), ("Bitmap", "Bitmap"), ("Multichannel", "Multichannel")):
            pc, bridge = self.rig(mode=mode)
            image = self.image(bridge)
            pc.log.clear()
            with self.assertRaises(UnsupportedImage) as caught:
                bridge.check_mode(image)
            self.assertIn(words, str(caught.exception))
            self.assertIn("Image > Mode", str(caught.exception))
            # Shown as it is: no settings menu of another program is added to it.
            self.assertEqual(describe_error(caught.exception), str(caught.exception))
            # One look at the tab in front, the job's picture: nothing brought forward, copied or saved.
            self.assertEqual(pc.log, [("ui.inspect", {})])
        self.assertEqual(INDEXED, "This picture uses indexed colors. Choose Image > Mode > RGB Color, then try again.")

    def test_a_picture_no_longer_in_front_is_asked_for_by_its_tab(self):
        pc, bridge = self.rig(mode="Indexed")
        image = self.image(bridge)
        pc.add(Doc("other.png", Image.new("RGBA", SIZE), "Rgb"))  # the artist went to another tab meanwhile
        pc.log.clear()
        with self.assertRaises(UnsupportedImage):
            bridge.check_mode(image)
        self.assertEqual(pc.log, [("ui.inspect", {}), ("document.inspect", {"document": 0})])
        self.assertEqual(pc.front().name, "other.png")  # left where the artist is

    def test_is_indexed_asks_the_document(self):
        for mode, indexed in (("Indexed", True), ("Indexed Color", True), ("Rgb", False), ("Grayscale", False),
                              ("Cmyk", False), (None, False)):
            _pc, bridge = self.rig(mode=mode)
            self.assertIs(bridge.is_indexed(self.image(bridge)), indexed, mode)

    def test_cmyk_and_lab_say_once_per_picture_that_the_result_is_converted(self):
        pc, bridge, image, notes = self.check("Cmyk")
        bridge.check_mode(image)
        self.assertEqual(notes, [CONVERTED["cmyk"]])
        other = PCImage(bridge, "poster.png", 0)
        pc.front().name = "poster.png"
        bridge.check_mode(other)
        self.assertEqual(notes, [CONVERTED["cmyk"]] * 2)
        pc.front().mode = "Lab"
        bridge.check_mode(other)
        bridge.check_mode(other)
        self.assertEqual(notes[-1], CONVERTED["lab"])
        self.assertEqual(len(notes), 3)

    def test_rgb_grey_and_other_pictures_carry_on_without_a_word(self):
        for mode in ("Rgb", "RGB Color", "Grayscale", "Duotone", None):
            notes = self.check(mode)[3]
            self.assertEqual(notes, [], mode)

    def service(self, mode):
        pc, bridge = self.rig(mode=mode, selection=soft_selection())
        module = "roodini_photocraft.service."
        with patch(module + "App"), patch(module + "EngineRoutes"), patch(module + "process_name"):
            svc = Service(pc, bridge)
        return pc, bridge, svc

    def test_a_removal_on_an_indexed_picture_stops_before_any_work(self):
        from roodini_photocraft.removal_advice import TEXTURE_REMOVAL

        pc, _bridge, svc = self.service("Indexed")
        svc.state = JobState(kind="fill", state="running")
        svc._job("fill", {"remove": True, "removal": TEXTURE_REMOVAL, "variations": 1, "cast": False})
        self.assertEqual((svc.state.state, svc.state.message), ("error", INDEXED))
        commands = {entry[0] for entry in pc.log}
        self.assertFalse(commands & {"app.save", "app.open", "image.duplicate", "edit.contentAwareFill"}, commands)
        self.assertEqual(pc.names(), ["photo.png"])
        self.assertEqual(self.leftovers(), [])

    def test_an_expand_on_a_cmyk_picture_carries_on_with_a_note(self):
        svc = self.service("Cmyk")[2]
        svc.app.generative_expand.side_effect = RuntimeError("the engine stops here")
        svc.state = JobState(kind="expand", state="running")
        svc._job("expand", {"right": 64, "variations": 1})
        svc.app.generative_expand.assert_called_once()  # the job went on
        self.assertEqual(svc.state.notices, [CONVERTED["cmyk"]])
        self.assertIn("the engine stops here", svc.state.detail)  # round 2 #15: the engine's text is in Details


class HelperNameTests(BridgeCase):
    def picture(self):
        return Image.new("RGBA", SIZE, (200, 40, 40, 255))

    def test_a_helper_opened_again_takes_the_same_name(self):
        pc, bridge = self.rig()
        for _ in range(3):
            index, _layer = bridge._open(self.picture(), "layer")
            self.assertEqual(pc.docs[index].name, "Roodini layer.png")
            bridge._close(index)
        self.assertEqual(pc.opened, ["Roodini layer.png"] * 3)
        self.assertEqual(len(pc.recent), 1)
        self.assertEqual(self.leftovers(), [])

    def test_two_helpers_open_at_once_never_share_a_name(self):
        pc, bridge = self.rig()
        first, _ = bridge._open(self.picture(), "layer")
        second, _ = bridge._open(self.picture(), "layer")
        mask, _ = bridge._open(self.picture(), "mask")
        self.assertEqual(pc.names(), ["photo.png", "Roodini layer.png", "Roodini layer 2.png", "Roodini mask.png"])
        for index in sorted((first, second, mask), reverse=True):
            bridge._close(index)
        bridge._open(self.picture(), "layer")
        self.assertEqual(pc.opened[-1], "Roodini layer.png")  # the lowest free one again
        self.assertEqual(pc.clashes, [])

    def test_a_name_another_tab_has_is_left_to_it(self):
        pc, bridge = self.rig()
        pc.add(Doc("Roodini layer.png", self.picture()))   # the artist opened a file of that name
        pc.add(Doc("roodini LAYER 2.png", self.picture()))  # and one that differs only in case
        index, _ = bridge._open(self.picture(), "layer")
        self.assertEqual(pc.docs[index].name, "Roodini layer 3.png")
        self.assertEqual(pc.clashes, [])

    def test_a_file_left_behind_is_skipped_and_kept(self):
        pc, bridge = self.rig()
        left = self.root / "exchange" / "Roodini mask.png"
        left.write_bytes(b"left behind")
        index, _ = bridge._open(self.picture(), "mask")
        self.assertEqual(pc.docs[index].name, "Roodini mask 2.png")
        self.assertEqual(left.read_bytes(), b"left behind")

    def test_when_every_fixed_name_is_taken_a_one_off_name_is_used(self):
        pc, bridge = self.rig()
        for number in range(1, HELPER_NAMES + 1):
            pc.add(Doc("Roodini layer.png" if number == 1 else f"Roodini layer {number}.png", self.picture()))
        index, _ = bridge._open(self.picture(), "layer")
        name = pc.docs[index].name
        self.assertRegex(name, r"^Roodini layer \d+-\d+\.png$")
        self.assertTrue(helper_tab(name, "layer") and SCRATCH_NAME.fullmatch(name))
        self.assertEqual(pc.clashes, [])

    def test_a_failed_write_leaves_no_file(self):
        _pc, bridge = self.rig()
        with patch.object(Image.Image, "save", side_effect=OSError("disk full")), self.assertRaises(OSError):
            bridge._open(self.picture(), "layer")
        self.assertEqual(self.leftovers(), [])

    def test_two_opens_at_once_never_take_one_name(self):
        pc, bridge = self.rig()
        started = threading.Event()
        pc.open_hook, pc.open_delay = started.set, 0.2
        documents = bridge.documents

        def slow_documents():
            rows = documents()
            if threading.current_thread().name == "second":
                time.sleep(0.4)  # long enough for the first open to finish and its file to go
            return rows

        bridge.documents = slow_documents
        errors = []

        def open_one():
            try:
                bridge._open(self.picture(), "layer")
            except Exception as error:
                errors.append(error)

        first = threading.Thread(target=open_one, name="first")
        second = threading.Thread(target=open_one, name="second")
        first.start()
        self.assertTrue(started.wait(5))
        second.start()
        first.join(10)
        second.join(10)
        self.assertEqual(errors, [])
        self.assertEqual(pc.opened, ["Roodini layer.png", "Roodini layer 2.png"])
        self.assertEqual(pc.clashes, [])

    def layers(self, count, image):
        return [PCLayer(None, f"Fill ({n + 1})", Rect(8, 8, 32, 24), Image.new("RGBA", (32, 24), "blue").tobytes(),
                        None, n == 0, "selection", 4, 2.0, None, image.selection) for n in range(count)]

    def test_edits_removals_and_selections_keep_to_four_entries_in_recent_files(self):
        pc, bridge = self.rig(selection=soft_selection())
        own = [f"c:/art/client {n}.psd" for n in range(6)]
        pc.recent = list(own)
        image = self.image(bridge)
        bridge.capture_selection(image)
        for _ in range(5):
            scratch, _ids, _top = bridge._build(image, self.layers(3, image), "Fill")  # three results
            bridge._close(scratch)
            scratch, _ids, _top = bridge._build(image, self.layers(1, image), "")  # Keep
            bridge._close(scratch)
            source, support = Image.new("RGBA", SIZE, "grey"), soft_selection()
            with patch.object(bridge_module, "texture_donors", lambda *_: soft_selection()):
                bridge._sample_patches(image, source, support, 2, 7, lambda *_: None, lambda: False)  # Local removal
            guide = Image.new("RGBA", SIZE, "white")
            index, _layer = bridge._open(guide, "mask")  # Select's import of a refined mask
            bridge._close(index)
        helpers = sorted(Path(entry).name for entry in pc.recent if entry not in own)
        self.assertEqual(helpers, ["roodini layer 2.png", "roodini layer.png", "roodini mask 2.png",
                                   "roodini mask.png"])
        self.assertEqual([entry for entry in pc.recent if entry in own], own)  # the artist's files are all still there
        self.assertGreater(len(pc.opened), 40)
        self.assertEqual(pc.clashes, [])
        self.assertEqual(pc.names(), ["photo.png"])
        self.assertEqual(self.leftovers(), [])

    def test_helper_tabs_are_told_from_the_artists(self):
        for name in ("OpenFill mask.png", "OpenFill mask 2.png", "OpenFill mask 4108-7.png"):
            self.assertTrue(helper_tab(name, "mask"), name)
            self.assertTrue(helper_tab(name), name)
        for name, stem in (("OpenFill layer.png", "mask"), ("OpenFill removal mask.png", "mask"),
                           ("OpenFill mask", None), ("photo.png", None), ("Generate A fox.png", None), (None, None),
                           ("OpenFill mask.psd", None)):
            self.assertFalse(helper_tab(name, stem), name)
        for name in ("OpenFill layer.png", "OpenFill layer 2.png", "OpenFill mask 8.png", "OpenFill layer 4108-7.png",
                     "OpenFill export", "OpenFill mask"):
            self.assertTrue(SCRATCH_NAME.fullmatch(name), name)
        for name in ("photo.png", "Generate A fox.png", "OpenFill layer.psd", "My OpenFill layer.png",
                     "OpenFill layer 2.png.png", "OpenFill picture.png"):
            self.assertFalse(SCRATCH_NAME.fullmatch(name), name)

    def test_the_watcher_keeps_showing_the_artists_picture_while_a_helper_is_in_front(self):
        pc, bridge = self.rig()
        watcher = Watcher(pc, on_pick=lambda _action: None)
        watcher.poll()
        self.assertEqual(watcher.info.name, "photo.png")
        for kind in ("layer", "layer", "mask"):
            bridge._open(self.picture(), kind)
            self.assertIsNone(watcher.poll())
            self.assertEqual(watcher.info.name, "photo.png")


class SelectImportTests(unittest.TestCase):
    def apply(self, open_tabs, opened):
        from roodini_photocraft import canvas_select

        service = Mock()
        service._operation_lock = threading.Lock()
        service.layers = []
        service.busy.return_value = False
        doc = {"name": "A.png", "revision": 2, "width": 12, "height": 6,
               "hasSelection": True, "selectionBounds": [0, 0, 5, 5]}
        service.client.call.return_value = {"document": doc, "session": {"active": 0}}
        service.client.run.return_value = doc
        bridge = service.selection.bridge
        tabs = [{"index": i, "name": name} for i, name in enumerate(["A.png", *open_tabs])]
        bridge.documents.return_value = list(tabs)
        scratch = len(tabs)

        def open_scratch(_guide, kind):
            self.assertEqual(kind, "mask")
            bridge.documents.return_value = [*tabs, {"index": scratch, "name": opened}]
            return scratch, 4

        bridge._open.side_effect = open_scratch
        bridge.session.return_value = {"active": scratch}
        self.bridge = bridge
        try:
            canvas_select._apply(service, key_for(0, doc), Image.new("L", (12, 6), 255))
        finally:
            self.assertFalse(service._operation_lock.locked())
        return service, bridge, scratch

    def test_the_imported_mask_tab_is_found_by_its_fixed_name(self):
        service, bridge, scratch = self.apply([], "OpenFill mask.png")
        service.selection.remember_import.assert_called_once()
        bridge._close.assert_called_once_with(scratch)

    def test_a_mask_tab_left_open_earlier_is_never_closed(self):
        _service, bridge, scratch = self.apply(["OpenFill mask.png"], "OpenFill mask 2.png")
        bridge._close.assert_called_once_with(scratch)  # the new one, not the tab at index 1

    def test_a_tab_that_is_no_helper_mask_is_left_alone(self):
        with self.assertRaises(ValueError):
            self.apply([], "B.png")
        self.bridge._close.assert_not_called()


class NewImageNameTests(BridgeCase):
    def png(self, colour="red"):
        data = io.BytesIO()
        Image.new("RGB", SIZE, colour).save(data, "PNG")
        return data.getvalue()

    def test_a_second_try_of_one_prompt_gets_a_name_of_its_own(self):
        pc, bridge = self.rig()
        first = bridge.new_image_from_pngs([self.png()], "Generate: A fox", None)
        second = bridge.new_image_from_pngs([self.png("blue")], "Generate: A fox", None)
        self.assertEqual((first.name, second.name), ("Generate A fox.png", "Generate A fox 2.png"))
        canvas_batch._active(pc)  # the Recent pictures find the new image: one tab has its name
        pc.run("file.close", document=first.index)
        third = bridge.new_image_from_pngs([self.png("green")], "Generate: A fox", None)
        self.assertEqual(third.name, "Generate A fox.png")
        self.assertEqual(pc.clashes, [])
        self.assertEqual(self.leftovers(), [])

    def test_prompts_without_latin_letters_still_get_names_of_their_own(self):
        pc, bridge = self.rig()
        names = [bridge.new_image_from_pngs([self.png()], "Generate: 日本の村", None).name for _ in range(2)]
        self.assertEqual(names, ["Generate.png", "Generate 2.png"])
        self.assertEqual(pc.clashes, [])

    def test_a_file_of_that_name_left_behind_is_skipped(self):
        _pc, bridge = self.rig()
        (self.root / "exchange" / "Generate A fox.png").write_bytes(b"left behind")
        image = bridge.new_image_from_pngs([self.png()], "Generate: A fox", None)
        self.assertEqual(image.name, "Generate A fox 2.png")
        self.assertEqual((self.root / "exchange" / "Generate A fox.png").read_bytes(), b"left behind")


if __name__ == "__main__":
    unittest.main()
