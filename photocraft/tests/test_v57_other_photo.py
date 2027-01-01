# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Another photo is never touched: the worst fault of the version before this one was finished.

Two photos are open, and somebody clicks on the other tab while Roodini reads the first one or puts something into it. An auditor
did that on a test PC: Roodini took the other photo for its own copy, saved it in place of the one it was to read, and closed it, with
all that was not saved yet.

Here every path of Roodini's that sends PhotoCraft a command runs against a PhotoCraft in memory, and at every single step of it in
turn somebody does something: goes to the other photo, closes a tab before it (which gives all others new numbers), opens one more photo
and closes a tab, or clicks another layer. Whatever comes of the path itself, the other photos have all they had: their layers, their
History, their selection, and they are still open."""

import contextlib
import copy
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

from PIL import Image, ImageChops, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import key_ring  # noqa: E402, F401  (no test asks for real keys)
from roodini_photocraft import brand, canvas_actions, control, cut_out, first_lesson, menu, right_tab  # noqa: E402
from roodini_photocraft.bridge import BridgeError, PCLayer, PhotoCraftBridge, helper_name  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.right_tab import Tab  # noqa: E402
from roodini_photocraft.selection import Selection, key_for  # noqa: E402
from roodini_photocraft.service import Service  # noqa: E402
from test_companion import FakeServer  # noqa: E402

from roodini.geometry import Rect  # noqa: E402

SIZE = (48, 32)
BLUE, RED, GREEN = (20, 40, 200, 255), (200, 30, 30, 255), (30, 160, 40, 255)


def rows(tree, depth=0, parent=None):
    for row in tree:
        yield row, depth, parent
        yield from rows(row.get("children") or [], depth + 1, row["id"])


class Doc:
    def __init__(self, name, picture, layers, path=None):
        self.name, self.picture, self.layers, self.path = name, picture, layers, path
        self.active = self.chosen = None
        self.choose([layers[0]["id"]])
        self.selection, self.channels, self.snaps = None, {}, {}
        self.history, self.states, self.revision = [], [], 0
        self.step("Open")

    def choose(self, ids):
        self.chosen, self.active = list(ids), ids[-1]

    def step(self, label):
        self.history.append(label)
        self.states.append(self.now())
        self.revision += 1

    def now(self):
        return copy.deepcopy(self.layers), self.picture, self.selection, self.active

    def back_to(self, state):
        self.layers, self.picture, self.selection, active = copy.deepcopy(state[0]), *state[1:]
        self.choose([active])

    def find(self, layer):
        def look(level):
            for place, row in enumerate(level):
                if row["id"] == layer:
                    return level, place
                if (hit := look(row.get("children") or [])) is not None:
                    return hit
            return None

        hit = look(self.layers)
        if hit is None:
            raise ControlError(f"engine.execute: no such layer {layer}")
        return hit

    def row(self, layer):
        level, place = self.find(layer)
        return level[place]

    def has(self):
        """All a person has in it: what must not change."""
        marked = self.selection.tobytes() if self.selection is not None else None
        return (self.name, json.dumps(self.layers), tuple(self.history), marked, self.picture.tobytes(), self.picture.size, self.revision)


class Editor:
    """PhotoCraft's control port. Before each request somebody may do something (``meanwhile``, at the request ``when``); a look and the
    command after it in one ``at_once`` are one moment, as ``ControlClient.at_once`` has them."""

    def __init__(self, exchange):
        self.exchange, self.docs, self.active = Path(exchange), [], 0
        self.ids, self.asked, self.when, self.meanwhile, self.closed = itertools.count(1), 0, None, None, []
        self.single, self.lock = False, threading.RLock()

    def layer(self, name, **more):
        return {"id": next(self.ids), "name": name, "kind": "Pixel", "visible": True, **more}

    def add(self, doc):
        self.docs.append(doc)
        self.active = len(self.docs) - 1
        return doc

    def sequence(self):
        return self.lock

    def _moment(self):
        self.asked += 1
        if self.when == self.asked:
            self.meanwhile(self)

    def call(self, method, **params):
        self._moment()
        return self._do(method, params)

    def run(self, command, **params):
        return self.call("engine.execute", command=command, params=params)

    def at_once(self, decide):
        self._moment()
        wanted = decide(json.loads(json.dumps(self._do("ui.inspect", {}))))
        return None if wanted is None else self._do(*wanted)

    def _tabs(self):
        return [{"index": i, "name": d.name, "path": d.path, "revision": d.revision, "width": d.picture.width, "height": d.picture.height}
                for i, d in enumerate(self.docs)]

    def _inspect(self, doc):
        box = doc.selection.getbbox() if doc.selection is not None else None
        return {"name": doc.name, "path": doc.path, "width": doc.picture.width, "height": doc.picture.height, "mode": "RGB", "depth": 8,
                "revision": doc.revision, "history": list(doc.history), "activeLayer": doc.active, "selectedLayers": list(doc.chosen),
                "hasSelection": box is not None, "layers": copy.deepcopy(doc.layers),
                "selectionBounds": [box[0], box[1], box[2] - box[0], box[3] - box[1]] if box else None}

    def _do(self, method, params):
        front = self.docs[self.active] if self.docs else None
        if method == "ui.inspect":
            return {"session": {"active": self.active if self.docs else None, "documents": self._tabs()},
                    "document": self._inspect(front) if front else None, "tool": "Move"}
        if method == "ui.set":
            return {}
        if method == "app.save":
            front.picture.save(self.exchange / params["path"])
            return {"path": params["path"], "warnings": []}
        if method == "app.open":
            with Image.open(self.exchange / params["path"]) as picture:
                self.add(Doc(Path(params["path"]).name, picture.convert("RGBA"), [self.layer("Background")]))
            return {"name": front and self.docs[-1].name}
        if method == "engine.execute":
            return self._command(front, params["command"], **json.loads(json.dumps(params["params"])))
        raise AssertionError(method)

    def _command(self, doc, command, **p):
        answer = getattr(self, "_" + command.replace(".", "_"), None)
        if answer is None:
            raise AssertionError(f"unexpected {command}")
        return answer(doc, **p) or {}

    def _document_inspect(self, doc, document=None):
        return self._inspect(doc if document is None else self._at(document))

    def _document_activate(self, _doc, document):
        self._at(document)
        self.active = document

    def _at(self, document):
        if not 0 <= document < len(self.docs):
            raise ControlError("engine.execute: no active document")
        return self.docs[document]

    def _document_pixel(self, doc, x, y):
        return [value / 255 for value in doc.picture.convert("RGBA").getpixel((x, y))]

    def _file_close(self, _doc, document):
        self._at(document)
        gone = self.docs.pop(document)
        self.closed.append(gone)
        if document < self.active or self.active == len(self.docs):
            self.active -= 1

    def _image_duplicate(self, doc, name, mergedOnly=False):  # noqa: N803 - PhotoCraft's word
        layers = [self.layer("Background")] if mergedOnly else copy.deepcopy(doc.layers)
        for row, _, _ in rows(layers):
            row["id"] = next(self.ids)
        self.add(Doc(name, doc.picture.copy(), layers))
        return {"document": self.active, "name": name}

    def _channel_duplicate(self, doc, channel, document, name):
        if channel not in doc.channels:
            raise ControlError(f"engine.execute: no channel {channel}")
        self.add(Doc(name, doc.channels[channel].copy(), [self.layer("Background")]))
        return {"document": self.active, "name": name}

    def _layer_list(self, doc, document=None, flat=False):
        doc = doc if document is None else self.docs[document]
        listed = [{**{k: v for k, v in row.items() if k != "children"}, "depth": depth, "parent": parent, "active": row["id"] == doc.active}
                  for row, depth, parent in rows(doc.layers)]
        return {"layers": listed if flat else copy.deepcopy(doc.layers), "activeLayer": doc.active}

    def _layer_select(self, doc, layer=None, layers=None):
        for one in layers or [layer]:
            doc.find(one)
        doc.choose(layers or [layer])
        doc.revision += 1

    def _layer_setExpanded(self, doc, layer, expanded):  # noqa: N802
        doc.row(layer)["expanded"] = expanded

    def _layer_setProps(self, doc, layer=None, layers=None, **props):  # noqa: N802
        for one in layers or [layer]:
            doc.row(one).update(props)
        doc.step("Layer Properties")

    def _layer_delete(self, doc, layer=None):
        for one in [layer] if layer is not None else list(doc.chosen):
            with contextlib.suppress(ControlError) if layer is None else contextlib.nullcontext():  # gone with its folder
                level, place = doc.find(one)
                del level[place]
        doc.choose([doc.layers[0]["id"]])
        doc.step("Delete Layer")

    def _put_above(self, doc, row):
        level, place = doc.find(doc.active)
        here = level[place]
        if here.get("children") is not None and here.get("expanded", True):
            here["children"].insert(0, row)
        else:
            level.insert(place, row)
        doc.choose([row["id"]])

    def _layer_copyToDocument(self, doc, document, layers, source=None):  # noqa: N802
        origin, goal = self.docs[self.active if source is None else source], self.docs[document]
        row = copy.deepcopy(origin.row(layers[0]))
        for one, _, _ in rows([row]):
            one["id"] = next(self.ids)
        self._put_above(goal, row)
        goal.step("Duplicate Layer")
        return {"layers": [row["id"]]}

    def _layer_new_group(self, doc, name):
        row = self.layer(name, kind="Group", children=[], expanded=True)
        self._put_above(doc, row)
        doc.step("New Group")
        return {"layer": row["id"]}

    def _layer_new_layer(self, doc, name):
        row = self.layer(name)
        self._put_above(doc, row)
        doc.step("New Layer")
        return {"layer": row["id"]}

    def _layer_stampVisible(self, doc):  # noqa: N802
        doc.step("Stamp Visible")
        return {"layer": doc.active}

    def _layer_fillBehind(self, doc, layer, color):  # noqa: N802
        level, place = doc.find(layer)
        row = self.layer("Background 1")
        level.insert(place + 1, row)
        doc.step("Background Solid Fill")
        return {"layer": row["id"]}

    def _layer_moveTo(self, doc, layer, target, position):  # noqa: N802
        doc.find(target)
        level, place = doc.find(layer)
        row = level.pop(place)
        if position == "into":
            doc.row(target)["children"].insert(0, row)
        else:
            level, place = doc.find(target)
            level.insert(place, row)
        doc.step("Layer Order")

    def _layer_layerMask_revealSelection(self, doc, layer):  # noqa: N802
        if doc.selection is None:
            raise ControlError("engine.execute: no selection")
        doc.row(layer)["masked"], doc.selection = True, None
        doc.step("Add Layer Mask")

    def _layer_createClippingMask(self, doc, layer):  # noqa: N802
        doc.row(layer)["clipped"] = True
        doc.step("Create Clipping Mask")

    def _select_saveSelection(self, doc, name, document):  # noqa: N802
        if doc.selection is None:
            raise ControlError("engine.execute: no selection")
        self.docs[document].channels[name] = doc.selection.copy()

    def _select_loadSelection(self, doc, channel, layer=None, document=None, operation="new"):  # noqa: N802
        origin = doc if document is None else self.docs[document]
        if layer is not None:
            origin.find(layer)
        new = origin.picture.getchannel("A") if channel == "transparency" else Image.new("L", doc.picture.size, 255)
        doc.selection = new if operation == "new" or doc.selection is None else ImageChops.lighter(doc.selection, new)
        doc.step("Load Selection")

    def _mark(self, doc, mask, label):
        doc.selection = mask
        doc.step(label)

    def _select_all(self, doc):
        self._mark(doc, Image.new("L", doc.picture.size, 255), "Select All")

    def _select_deselect(self, doc):
        self._mark(doc, None, "Deselect")

    def _select_inverse(self, doc):
        self._mark(doc, ImageChops.invert(doc.selection or Image.new("L", doc.picture.size)), "Inverse")

    def _select_rect(self, doc, x, y, width, height, mode):
        mask = Image.new("L", doc.picture.size)
        mask.paste(255, (x, y, x + width, y + height))
        self._mark(doc, mask, "Rectangular Marquee")

    def _select_brush(self, doc, **_):
        self._mark(doc, Image.new("L", doc.picture.size, 255), "Selection Brush")

    def _select_modify_expand(self, doc, **_):
        self._mark(doc, doc.selection, "Expand Selection")

    def _select_modify_feather(self, doc, **_):
        self._mark(doc, doc.selection, "Feather Selection")

    def _edit_contentAwareFill(self, doc, **_):  # noqa: N802
        doc.picture = Image.new("RGBA", doc.picture.size, GREEN)
        doc.step("Content-Aware Fill")

    def _image_crop(self, doc, x, y, width, height):
        grown = Image.new("RGBA", (width, height))
        grown.paste(doc.picture, (-x, -y))
        doc.picture = grown
        doc.step("Crop")

    def _history_options(self, _doc, **wanted):
        self.single = wanted.get("allowNonLinearHistory", self.single)
        return {"allowNonLinearHistory": self.single, "makeLayerVisibilityChangesUndoable": False}

    def _history_undo(self, doc):
        if len(doc.history) > 1:
            self._history_deleteState(doc, len(doc.history) - 1)

    def _history_deleteState(self, doc, state):  # noqa: N802
        if self.single:
            del doc.history[state], doc.states[state]
        else:
            del doc.history[state:], doc.states[state:]
            doc.back_to(doc.states[-1])
        doc.revision += 1

    def _history_newSnapshot(self, doc, name, **_):  # noqa: N802
        doc.snaps[len(doc.snaps) + 1] = name, doc.now()  # each picture counts its own from 1
        return {"snapshot": len(doc.snaps)}

    def _history_selectSnapshot(self, doc, snapshot):  # noqa: N802
        name, state = doc.snaps[snapshot]
        doc.back_to(state)
        doc.step(name)

    def _history_deleteSnapshot(self, doc, snapshot):  # noqa: N802
        del doc.snaps[snapshot]


# What somebody does meanwhile ------------------------------------------------------------------------------------------------------------


def goes(pc):
    pc.active = pc.docs.index(pc.other)


def closes(pc):
    """The first tab: every other one has another number from now on."""
    pc._file_close(None, 0)


def opens_and_closes(pc):
    pc.add(pc.third)
    pc._file_close(None, 0)


def picks_a_layer(pc):
    pc.photo.choose([pc.mine])


MEANWHILE = (goes, closes, opens_and_closes, picks_a_layer)


class Scene(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "profile").mkdir()

    def scene(self, name="photo.jpg", size=SIZE):
        """Three tabs: one before, the photo Roodini works in, and another one of the same size with work that is not saved."""
        for old in (self.root / "exchange").glob("*"):
            old.unlink()
        pc = Editor(self.root / "exchange")
        bridge = PhotoCraftBridge(pc, self.root / "exchange", self.root / "profile")
        pc.first = pc.add(Doc("first.png", Image.new("RGBA", (30, 30), GREEN), [pc.layer("Background")]))
        pc.photo = pc.add(Doc(name, Image.new("RGBA", size, BLUE), [pc.layer("Mine"), pc.layer("Background")], "C:/a/photo.jpg"))
        pc.mine = pc.photo.layers[0]["id"]
        mask = Image.new("L", size)
        ImageDraw.Draw(mask).ellipse((10, 6, 30, 24), fill=255)
        pc.photo.selection = mask
        pc.other = pc.add(Doc("other.jpg", Image.new("RGBA", SIZE, RED), [pc.layer("My retouching"), pc.layer("Background")], "C:/a/other.jpg"))
        pc.other.step("Brush")
        pc.other.step("Brush")
        pc.other.selection = Image.new("L", SIZE, 255)
        pc.third = Doc("third.jpg", Image.new("RGBA", SIZE, RED), [pc.layer("Background")])
        pc.active = 1
        image = bridge.track(bridge.active_image())
        bridge.lies = lambda: {"zoom": 1.0, "center": (0.5, 0.5)}
        pc.asked = 0
        return pc, bridge, image


class AnotherPhoto(Scene):
    def at_every_step(self, path, before=None, result=None, meanwhile=MEANWHILE, scene=None):
        """``path(bridge, image, ready)`` with each of ``meanwhile`` at each of its steps in turn. ``before(bridge, image)`` makes ``ready``
        first, undisturbed; ``result(pc, answer)`` looks at what came of it where no error did."""
        def run(when, what):
            pc, bridge, image = (scene or self.scene)()
            ready = before(bridge, image) if before is not None else None
            had = {doc: doc.has() for doc in (pc.first, pc.other, pc.third)}
            pc.asked, pc.when, pc.meanwhile = 0, when, what
            answer = error = None
            try:
                answer = path(bridge, image, ready)
            except (BridgeError, ControlError, RuntimeError, ValueError) as err:
                error = err
            pc.when = None
            for doc, was in had.items():
                self.assertEqual(doc.has(), was, f"{doc.name} was changed")
            self.assertIn(pc.other, pc.docs, "the other photo was closed")
            self.assertNotIn(pc.third, pc.closed)
            self.assertTrue(pc.photo in pc.docs or pc.photo.name.startswith("Generate") or first_lesson.is_sample({"name": pc.photo.name}))
            for doc in pc.closed:
                self.assertTrue(helper_name(doc.name) or doc in (pc.first, pc.photo), f"{doc.name} was closed")
            self.assertEqual([d.name for d in pc.docs if helper_name(d.name)], [], "a helper tab is left")
            if result is not None and error is None:
                result(pc, answer)
            return pc, error

        pc, error = run(None, None)
        self.assertIsNone(error)
        steps = pc.asked
        self.assertGreater(steps, 0)
        refused = 0
        for what in meanwhile:
            for when in range(1, steps + 1):
                with self.subTest(meanwhile=what.__name__, step=when, of=steps):
                    pc, error = run(when, what)
                    refused += error is not None
                    if what is goes and error is None and when > 1:
                        self.assertIsNone(pc.when)
        return steps, refused

    # reading -----------------------------------------------------------------------------------------------------------------------

    def blue(self, _pc, answer):
        self.assertEqual(answer.convert("RGBA").getpixel((2, 2)), BLUE, "it has read another photo")

    def test_save_a_picture_reads_the_photo_it_is_asked_for(self):
        _steps, refused = self.at_every_step(lambda bridge, image, _: bridge.read_whole(image), result=self.blue)
        self.assertEqual(refused, 0)  # a click on another tab does not even stop it

    def test_a_file_that_is_right_is_not_written_again(self):
        """Tried on the test PC: each of 16 files that were written again after a click was right the first time. And whoever clicked their
        tab three times while a large photo was written had no run."""
        for known in (True, False):
            pc, bridge, image = self.scene()
            pc.together, saves, do = known, [], pc._do

            def clicks_after_each(method, params, pc=pc, saves=saves, do=do):
                answer = do(method, params)
                if method == "app.save":
                    saves.append(params["path"])
                    goes(pc)
                return answer

            pc._do = clicks_after_each
            with self.subTest(known=known):
                if known:
                    self.blue(pc, bridge.read_whole(image))
                    self.assertEqual(len(saves), 1)
                else:
                    self.assertRaises(BridgeError, bridge.read_whole, image)
                self.assertEqual(pc.docs[pc.active].name, "other.jpg")

    def test_who_has_gone_to_another_tab_is_there_afterwards(self):
        pc, bridge, image = self.scene()
        bridge.read_whole(image)
        for when in range(1, pc.asked):
            with self.subTest(step=when):
                pc, bridge, image = self.scene()
                pc.when, pc.meanwhile = when, goes
                bridge.read_whole(image)
                self.assertEqual(pc.docs[pc.active].name, "other.jpg")

    def test_a_run_reads_the_photo_and_its_selection(self):
        def result(pc, answer):
            picture, mask = answer
            self.blue(pc, picture)
            self.assertEqual(mask.getbbox(), (10, 6, 31, 25))

        self.at_every_step(lambda bridge, image, _: bridge._read_snapshot(image), result=result)

    def test_a_look_at_the_photo_brings_it_not_to_the_front(self):
        """He pressed Remove it, went on in his other photo, and was thrown back a few seconds later, while it was still drawing."""
        pc, bridge, image = self.scene(size=(64, 40))
        image.pinned, pc.active = True, 2
        self.assertFalse(bridge.is_indexed(image))
        self.assertEqual(bridge.image_rect(image), Rect(0, 0, 64, 40))
        self.assertEqual(pc.active, 2)

    def test_a_run_that_leaves_layers_out(self):
        def leave_out(_bridge, image):
            image.excluded_layers = (image.bridge.client.mine,)

        self.at_every_step(lambda bridge, image, _: bridge._read_snapshot(image)[0], leave_out, self.blue)

    def test_the_selection_alone(self):
        def result(_pc, answer):
            self.assertTrue(answer)

        self.at_every_step(lambda bridge, image, _: bridge.capture_selection(image), result=result)

    def test_the_light_of_select(self):
        def path(bridge, _image, _ready):
            selection = Selection(bridge)
            selection.look(key_for(1, bridge.client._inspect(bridge.client.photo)))
            return selection.source

        self.at_every_step(path, result=self.blue)

    # into the photo ----------------------------------------------------------------------------------------------------------------

    @staticmethod
    def pending(count, kind="pixels"):
        def before(bridge, image):
            bridge.capture_selection(image)
            layers = [PCLayer(None, f"Object Removal ({i + 1})" if count > 1 else "Object Removal", Rect(8, 4, 24, 20),
                              Image.new("RGBA", (24, 20), GREEN).tobytes(), None, i == 0, kind, 2, 1.0,
                              Image.new("L", (24, 20), 255).tobytes(), image.selection) for i in range(count)]
            image.pending, image.pending_group = list(layers), "Object Removal" if count > 1 else ""
            image.layers.extend(layers)
            return layers

        return before

    def in_it(self, count):
        def result(pc, _answer):
            made = [row for row, _, _ in rows(pc.photo.layers) if row["name"].startswith("Object Removal") and row["kind"] == "Pixel"]
            self.assertEqual(len(made), count)
            self.assertTrue(all(row.get("masked") for row in made))

        return result

    def test_results_go_into_the_photo(self):
        for count, kind in ((1, "pixels"), (3, "selection")):
            with self.subTest(count=count):
                self.at_every_step(lambda bridge, image, _: bridge.finish(image), self.pending(count, kind), self.in_it(count))

    def test_where_somebody_has_gone_is_known_afterwards(self):
        """The photo they have clicked comes to the front again once the results are in. And nobody has gone anywhere where PhotoCraft
        itself shows another tab, because one in front was closed."""
        pc, bridge, image = self.scene()
        self.pending(2)(bridge, image)
        pc.asked = 0
        bridge.finish(image)
        self.assertEqual((bridge.gone_to(image), pc.docs[pc.active].name), ({}, "photo.jpg"))
        for when in range(1, pc.asked + 1):
            with self.subTest(step=when):
                pc, bridge, image = self.scene()
                self.pending(2)(bridge, image)
                pc.asked, pc.when, pc.meanwhile = 0, when, goes
                bridge.finish(image)
                gone = bridge.gone_to(image) or pc._tabs()[pc.active]
                self.assertEqual(gone["name"], "other.jpg")

    def asked_twice(self):
        """A PhotoCraft that has gone on with its next frame before the command was sent: it is looked at once more."""
        def at_once(pc, decide):
            for _look in range(2):
                pc._moment()
                wanted = decide(json.loads(json.dumps(pc._do("ui.inspect", {}))))
                if wanted is None:
                    return None
            return pc._do(*wanted)

        return patch.object(Editor, "at_once", at_once)

    def test_where_somebody_has_gone_is_known_also_when_photocraft_is_looked_at_twice(self):
        with self.asked_twice():
            self.test_who_has_gone_to_another_tab_is_there_afterwards()
            self.test_where_somebody_has_gone_is_known_afterwards()
            self.test_who_has_come_back_meanwhile_stays()

    def test_who_goes_to_the_photo_of_the_results_while_they_come_stays_there(self):
        """They work in another photo, see a helper tab come and go, and click the photo it is about."""
        def added(there):
            pc, bridge, image = self.scene()
            self.pending(2)(bridge, image)
            goes(pc)
            service, moment, clicked = Service.__new__(Service), Editor._moment, []
            service.bridge, service._wait_while_dialog, service._sweep = bridge, lambda _seconds: None, lambda: None
            pc.asked = 0

            def click():
                moment(pc)
                if pc.asked >= there and not clicked and helper_name(pc.docs[pc.active].name):
                    pc.active = pc.docs.index(pc.photo)
                    clicked.append(pc.asked)

            pc._moment = click
            service._commit_when_free(image, None, None, 2)
            service._front_again(image)
            return pc, clicked

        pc, _clicked = added(10_000)
        self.assertEqual(pc.docs[pc.active].name, "other.jpg")
        for there in range(1, pc.asked):
            pc, clicked = added(there)
            if clicked:
                with self.subTest(step=clicked):
                    self.assertEqual(pc.docs[pc.active].name, "photo.jpg")

    def test_a_run_looks_its_photo_up_without_taking_anybody_there(self):
        """Seen on the test PC: they had clicked the other photo while the first was read, and 20 seconds later that one came to the front."""
        pc, bridge, image = self.scene()
        image.pinned, pc.when, pc.meanwhile = True, 3, goes
        bridge._snapshot(image)
        self.assertFalse(bridge.is_indexed(image))
        self.assertEqual(bridge.image_rect(image).size, SIZE)
        self.assertEqual(bridge.selection_rect(image), Rect(10, 6, 21, 19))
        self.assertEqual(pc.docs[pc.active].name, "other.jpg")

    def test_who_has_come_back_meanwhile_stays(self):
        """Seen on the test PC: they had gone to the small photo and back again while the results went in, and the small one came once more."""
        pc, bridge, image = self.scene()
        self.pending(2)(bridge, image)
        pc.asked = 0
        bridge.finish(image)
        steps, moment = pc.asked, Editor._moment
        for there in range(1, steps - 2):
            pc, bridge, image = self.scene()
            self.pending(2)(bridge, image)
            pc.asked, clicked = 0, []

            def both(pc=pc, there=there, clicked=clicked):
                moment(pc)
                if pc.asked == there:
                    goes(pc)
                elif pc.asked > there and not clicked and pc.docs[pc.active] is not pc.photo:
                    pc.active = pc.docs.index(pc.photo)
                    clicked.append(pc.asked)

            pc._moment = both
            bridge.finish(image)
            with self.subTest(there=there, back=clicked):
                if clicked:  # else Roodini had brought the photo itself to the front before they could
                    self.assertFalse(bridge.gone_to(image))
                    self.assertEqual(pc.docs[pc.active].name, "photo.jpg")

    def results(self, bridge, image):
        layers = self.pending(3)(bridge, image)
        bridge.finish(image)
        return layers, len(bridge.history(image)) - 1

    def test_keep_takes_out_only_the_other_results(self):
        def result(pc, _answer):
            left = [row["name"] for row, _, _ in rows(pc.photo.layers)]
            self.assertEqual(sorted(left), ["Background", "Mine", "Object Removal"])

        for single in (True, False):
            with self.subTest(single=single):
                def path(bridge, image, ready, single=single):
                    layers, since = ready
                    if not single:  # a PhotoCraft that cannot take one state out alone
                        bridge.client._history_options = lambda _doc, **_: {}
                    bridge.keep_one(image, since, layers, layers[0], "Object Removal")

                self.at_every_step(path, self.results, result)

    def test_discard_takes_out_only_the_results(self):
        def result(pc, _answer):
            self.assertEqual([row["name"] for row, _, _ in rows(pc.photo.layers)], ["Mine", "Background"])

        self.at_every_step(lambda bridge, image, ready: bridge.tidy(image, ready[0]), self.results, result)

    def test_steps_are_taken_back_in_the_photo_alone(self):
        def steps(bridge, image):
            self.results(bridge, image)
            return len(bridge.history(image)) - 1

        self.at_every_step(lambda bridge, image, since: bridge.rewind(image, since), steps)
        self.at_every_step(lambda bridge, image, since: bridge.collapse(image, since - 1, "Roodini result"), steps)

    def test_what_is_selected(self):
        self.at_every_step(lambda bridge, image, _: bridge.unmark(image, False))
        self.at_every_step(lambda bridge, image, _: bridge.select_all(image))
        self.at_every_step(lambda bridge, image, ready: bridge.select_mask(image, ready[0][0]), self.results)

    def test_a_layer_is_chosen_shown_or_painted_anew(self):
        self.at_every_step(lambda bridge, image, ready: bridge.show_variation(image, ready[0], 1), self.results)
        self.at_every_step(lambda bridge, image, ready: bridge.choose_again(image, ready[0][:1]), self.results)
        self.at_every_step(lambda bridge, image, ready: bridge.set_layer_rgba(ready[0][0], ready[0][0].rgba), self.results)
        self.at_every_step(lambda bridge, image, ready: bridge.reorder_variations(image, ready[0], [2, 0, 1], "Object Removal"), self.results)

    def test_the_canvas_grows(self):
        self.at_every_step(lambda bridge, image, _: bridge.resize_canvas(image, 64, 48, 8, 8),
                           result=lambda pc, _: self.assertEqual(pc.photo.picture.size, (64, 48)))

    def test_a_cut_out(self):
        for action in ("rest", "rect", "cut", "white", "bare", "blank"):
            with self.subTest(action=action):
                def path(bridge, _image, _ready, action=action):
                    view = bridge.client.call("ui.inspect")
                    index, doc = view["session"]["active"], view["document"]
                    if doc["name"] != "photo.jpg":
                        raise ValueError("they had gone before it began")
                    return cut_out.do(bridge, action, "replace", index, doc, box=(0.1, 0.1, 0.5, 0.5))

                self.at_every_step(path)

    def test_one_of_the_same_name(self):
        """Two photos of one name, whose files PhotoCraft does not know, as from a stick: the other one comes to the place of the first."""
        def scene():
            pc, bridge, image = self.scene()
            pc.other.name, pc.photo.path, pc.other.path, image.path = pc.photo.name, None, None, None
            return pc, bridge, image

        def cut(bridge, _image, _ready):
            return cut_out.do(bridge, "white", "replace", 1, bridge.client._inspect(bridge.client.photo))

        self.at_every_step(cut, meanwhile=(closes, opens_and_closes), scene=scene)
        self.at_every_step(lambda bridge, image, _: bridge.finish(image), self.pending(2), self.in_it(2), (closes, opens_and_closes), scene)
        self.at_every_step(lambda bridge, image, ready: bridge.tidy(image, ready[0]), self.results, None, (closes, opens_and_closes), scene)

    def test_the_patch_without_ai(self):
        def path(bridge, image, _ready):
            noise = Image.effect_noise(SIZE, 90).convert("RGBA")
            return bridge._sample_patches(image, noise, image.bridge.client.photo.selection, 2, 7, lambda *_: None, lambda: False)

        self.at_every_step(path, result=lambda _pc, answer: self.assertEqual(len(answer), 2))

    # new pictures ------------------------------------------------------------------------------------------------------------------

    def test_discard_closes_the_picture_that_was_made_and_no_other(self):
        """Also one of the same name that lies on its place by then."""
        def scene():
            pc, bridge, image = self.scene("Generate A fox.png")
            pc.photo.path = pc.other.path = None
            pc.other.name = "Generate A fox.png"
            image.path = None
            return pc, bridge, image

        self.at_every_step(lambda bridge, image, _: bridge.close_picture(image), scene=scene,
                           result=lambda pc, _: self.assertNotIn(pc.photo, pc.docs))

    def test_a_new_picture_with_further_layers(self):
        def path(bridge, _image, _ready):
            bridge.new_image_from_pngs([PNG, PNG], "Generate a fox", None)

        self.at_every_step(path)

    # elsewhere ---------------------------------------------------------------------------------------------------------------------

    def test_a_pick_goes_into_no_other_photo(self):
        def path(bridge, _image, _ready):
            selection = Selection(bridge)
            view = bridge.client.call("ui.inspect")
            index, doc = view["session"]["active"], view["document"]
            if doc["name"] != "photo.jpg":
                raise ValueError("they had gone before it began")
            mask = Image.new("L", SIZE)
            mask.paste(255, (4, 4, 20, 20))
            selection.key, selection.source = key_for(index, doc), Image.new("RGB", SIZE)
            selection.model = Mock(part=False, parts_missed=False, unasked=False, around="")
            selection.model.mask.return_value = mask
            params = {"key": selection.key, "action": "click", "point": (0.2, 0.3), "whole": False, "operation": "replace"}
            return selection.run(None, params, lambda *_: None, lambda: False, lambda: None)

        self.at_every_step(path)

    def test_grow_goes_into_no_other_photo(self):
        def path(bridge, _image, _ready):
            selection = Selection(bridge)
            view = bridge.client.call("ui.inspect")
            selection.key = key_for(1, bridge.client._inspect(bridge.client.photo))
            if view["document"]["name"] != "photo.jpg":
                raise ValueError("they had gone before it began")
            return selection.run(None, {"key": selection.key, "action": "grow", "pixels": 4}, None, None, lambda: None)

        self.at_every_step(path)

    def test_a_button_of_the_bar_means_the_photo_it_was_pressed_over(self):
        for action in ("undo", "all", "deselect"):
            with self.subTest(action=action):
                def path(bridge, _image, _ready, action=action):
                    pc = bridge.client
                    service = SimpleNamespace(client=pc, bridge=bridge, busy=lambda: False, layers=[], _operation_lock=threading.Lock())
                    canvas_actions.run_editor(service, action, key_for(1, pc._inspect(pc.photo)), name="photo.jpg")

                self.at_every_step(path)

    def test_the_step_of_the_menu_entry_goes_out_of_the_right_history(self):
        def scene():
            pc, bridge, image = self.scene()
            pc.photo.step(brand.MENU_LABEL)
            return pc, bridge, image

        def path(bridge, _image, _ready):
            menu.Watcher(bridge.client, Mock()).poll()

        self.at_every_step(path, scene=scene)

    def test_the_sample_of_the_lesson_is_closed_and_nothing_else(self):
        there = first_lesson.sample()
        if there is None:
            self.skipTest("the sample is not here")

        def scene():
            pc, bridge, image = self.scene(f"{there.name}.png", there.size)
            pc.photo.path = None
            return pc, bridge, image

        def path(bridge, _image, _ready):
            lesson = first_lesson.Lesson.__new__(first_lesson.Lesson)
            service = SimpleNamespace(client=bridge.client, bridge=bridge, busy=lambda: False, layers=[], _operation_lock=threading.RLock())
            lesson.ws = SimpleNamespace(bar=SimpleNamespace(service=service))
            lesson._left, lesson._spent, lesson._gone = [first_lesson.OPENED], set(), set()
            lesson._nothing_selected()
            lesson._put_sample_away()

        self.at_every_step(path, scene=scene)


def _png():
    data = io.BytesIO()
    Image.new("RGB", SIZE, "green").save(data, "PNG")
    return data.getvalue()


PNG = _png()


class HelperTabs(Scene):
    """Closing: PhotoCraft closes whatever has the number it is told."""

    def setUp(self):
        super().setUp()
        self.pc, self.bridge, self.image = self.scene()

    def test_a_tab_without_a_helper_name_stays_open(self):
        for index in (0, 1, 2, Tab(2, "Roodini export"), Tab(2, "other.jpg"), 9):
            self.bridge._close(index)
        self.assertEqual(self.pc.closed, [])

    def test_a_helper_that_has_moved_is_found_by_its_name(self):
        made = self.bridge._copy(self.image)
        self.assertEqual((int(made), made.name), (3, "Roodini export"))
        closes(self.pc)
        self.bridge._close(made)
        self.assertEqual([doc.name for doc in self.pc.docs], ["photo.jpg", "other.jpg"])

    def test_two_copies_never_share_a_name(self):
        one, two = self.bridge._copy(self.image), self.bridge._copy(self.image)
        self.assertEqual((one.name, two.name), ("Roodini export", "Roodini export 2"))
        self.assertTrue(helper_name(two.name) and menu.SCRATCH_NAME.fullmatch(two.name))

    def test_who_clicks_all_the_time_is_told_so(self):
        pc, moment = self.pc, self.pc._moment

        def always():
            moment()
            goes(pc)

        pc._moment = always
        with self.assertRaises(BridgeError) as told:
            self.bridge.read_whole(self.image)
        self.assertIn("came to the front again and again", str(told.exception))
        self.assertEqual([doc.name for doc in pc.docs], ["first.png", "photo.jpg", "other.jpg"])
        self.assertEqual(pc.docs[pc.active].name, "other.jpg")


class PastTheLook(unittest.TestCase):
    """What changes a picture goes through ``right_tab`` or the bridge's ``run_in``. Else it runs in whatever tab is in front."""

    # Each with why: it names a layer, and no two open pictures have a layer of the same number; or it changes nothing in a picture.
    KNOWN = {
        ("bridge.py", "layer.list"), ("canvas_batch.py", "layer.list"),  # only read
        ("canvas_actions.py", "layer.select"), ("service.py", "layer.select"),  # by number
        ("layer_steps.py", "history.options"),  # a setting of PhotoCraft's
    }

    def test_no_command_is_sent_past_it(self):
        sent = re.compile(r"client\.run\(\s*\"((?:layer|history|select|image|edit|file|channel|paint)\.[\w.]+)\"")
        found = {(path.name, name) for path in (ROOT / "photocraft" / "roodini_photocraft").glob("*.py")
                 for name in sent.findall(path.read_text("utf-8"))}
        self.assertEqual(found - self.KNOWN, set())


class OneMoment(unittest.TestCase):
    """``ControlClient.at_once`` over real connections. PhotoCraft goes on with its next frame, and with a click, once nothing more is asked:
    here it stays at the questions beside the look until the command has come, or gives up."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.token = Path(folder.name) / "token"
        self.token.write_text("a" * 64)
        self.asked, self.ran, self.in_time, self.come = [], [], [], threading.Event()

    def server(self, patience=2.0, refuse=False):
        def handler(method, params):
            self.asked.append(method)
            if method == control.HOLDS:
                if refuse:
                    raise RuntimeError(f"unknown method `{method}`")
                self.in_time.append(self.come.wait(patience))
            elif method == "engine.execute":
                self.ran.append(params["command"])
                self.come.set()
            return {"session": {"active": 0}}

        server = FakeServer("a" * 64, handler)
        self.addCleanup(server.close)
        client = control.ControlClient(server.port, self.token)
        self.addCleanup(client.close)
        return client

    def test_the_command_comes_while_photocraft_is_still_at_it(self):
        client = self.server()
        client.at_once(lambda _view: right_tab.command("history.undo"))
        self.assertEqual((self.ran, set(self.in_time)), (["history.undo"], {True}))
        self.assertTrue(client.together)

    def test_it_is_looked_again_where_photocraft_may_have_gone_on(self):
        """It has answered everything before the command was decided on."""
        client, looks = self.server(patience=0.0), []

        def decide(_view):
            looks.append(1)
            if len(looks) < 3:
                time.sleep(0.1)
            else:
                self.come.clear()
            return right_tab.command("history.undo")

        client.at_once(decide)
        self.assertGreaterEqual(len(looks), 3)
        self.assertEqual(self.ran, ["history.undo"])  # once

    def test_nothing_is_sent_where_the_answer_is_no(self):
        client = self.server(patience=0.0)
        self.assertIsNone(client.at_once(lambda _view: None))
        self.assertEqual(self.ran, [])
        self.assertTrue(client.call("ui.inspect"))  # and the connection is in order

    def test_what_the_look_finds_wrong_is_raised(self):
        client = self.server(patience=0.0)

        def decide(_view):
            raise ValueError("another picture is in front")

        with self.assertRaises(ValueError):
            client.at_once(decide)
        self.assertEqual(self.ran, [])
        self.assertTrue(client.call("ui.inspect"))

    def test_a_photocraft_that_does_not_know_its_menus(self):
        client = self.server(refuse=True)
        for _ in range(3):
            client.at_once(lambda _view: right_tab.command("select.all"))
        self.assertEqual(len(self.ran), 3)
        self.assertLessEqual(self.asked.count("ui.inspect"), control.ATTEMPTS + 3)

    def test_one_that_gives_no_further_connection(self):
        client = self.server()
        with patch.object(control.ControlClient, "_further", return_value=[]):
            client.at_once(lambda _view: right_tab.command("select.all"))
        self.assertEqual((self.asked, self.ran), (["ui.inspect", "engine.execute"], ["select.all"]))
        self.assertFalse(client.together)

    def test_a_computer_at_its_limit_does_not_look_five_times(self):
        client, looks = self.server(patience=0.0), []

        def decide(_view):
            looks.append(1)
            time.sleep(0.3)
            return right_tab.command("history.undo")

        client.at_once(decide)
        self.assertEqual((len(looks), self.ran, client.together), (2, ["history.undo"], False))

    def test_a_lost_answer_is_not_asked_for_again(self):
        """The command may have run: once more it might meet another tab."""
        client = self.server()
        client.at_once(lambda _view: right_tab.command("select.all"))
        with patch.object(client._beside[0], "_receive", side_effect=ConnectionError("gone")), self.assertRaises(ControlError):
            client.at_once(lambda _view: right_tab.command("history.deleteState", state=3))
        self.assertLessEqual(self.ran.count("history.deleteState"), 1)


if __name__ == "__main__":
    unittest.main()
