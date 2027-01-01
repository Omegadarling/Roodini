# SPDX-License-Identifier: Apache-2.0
"""Round 1, results: Keep keeps the result the artist sees, and a result never lands in a folder at the top.

The real Service, PhotoCraftBridge and results card run against an in-memory PhotoCraft. Like PhotoCraft, it puts a
copied layer above the active layer, or first inside it when that is an open folder, where the folder's eye, opacity
and mask apply to it. Opening and closing a folder (layer.setExpanded) is view state: no history step, kept outside
the history (one test keeps it inside), and reported as ``expanded`` on groups by document.inspect, as PhotoCraft's
control protocol says."""

import copy
import gc
import io
import itertools
import json
import queue
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from roodini_photocraft import canvas_work  # noqa: E402
from roodini_photocraft.bridge import PCImage, PhotoCraftBridge  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.service import JobState, Service  # noqa: E402

from roodini.geometry import Rect  # noqa: E402
from roodini.remote_models import ROREM_ID  # noqa: E402

SEVERAL_VISIBLE = Service.SEVERAL_VISIBLE
SIZE = (32, 24)
EDIT = {"prompt": "Make the sofa mustard yellow.", "model": "active", "variations": 2, "seed": 7}
REMOVAL = {"remove": True, "removal": ROREM_ID, "cast": False, "variations": 3, "seed": 7}
GENERATE = {"prompt": "A red kite", "model": "flux3", "width": 32, "height": 24, "variations": 2, "seed": -1}


def pixel(layer_id, name, visible=True):
    return {"id": layer_id, "name": name, "kind": "Pixel", "visible": visible}  # PhotoCraft's own kinds


def folder(layer_id, name, children, visible=True):
    return {"id": layer_id, "name": name, "kind": "Group", "visible": visible, "children": children}


def artist_layers(hidden=True):
    """A folder of the artist's at the top of the stack (switched off unless ``hidden`` is False), a Background."""
    return [folder(1, "Logos", [pixel(2, "Logo")], visible=not hidden), pixel(3, "Background")]


class Editor:
    """The control client as the bridge, the service and the picker use it, on documents held here."""

    def __init__(self, exchange, layers, *, active=3):
        self.exchange = Path(exchange)
        self.ids = itertools.count(100)
        self.docs, self.active, self.log = [], None, []
        self.refuse_expand = False  # an older PhotoCraft without layer.setExpanded
        self.refuse_reopen = False  # layer.setExpanded refused only when it opens a folder
        self.fail_copy = False  # layer.copyToDocument into the artist's picture refused
        self.copy_fronts_source = False  # layer.copyToDocument leaves the document copied from in front
        self.expand_moves_revision = False
        self.visible_in_list = True  # an older reply without "visible" in layer.list
        # PhotoCraft's control protocol: document.inspect reports "expanded" on groups, layer.list does not.
        self.expanded_in_list = False  # a newer layer.list that does
        self.expanded_in_inspect = True  # an older document.inspect that does not
        # Open and closed kept in the history state the picture is in, so taking steps back brings it back too.
        self.views_in_history = False
        self.cap = None  # PhotoCraft's limit of History states (performance.historyStates): the oldest goes
        self.multi_select = True  # layer.select {"layers": [...]} and layer.delete of every selected layer
        self.confirm_folders = True  # deleting a folder without its layers waits for the Delete Group dialog
        doc = self._new_doc("photo.pcraft", SIZE, layers, path="C:/art/photo.pcraft")
        doc["active"] = active
        self._step(doc, "Open")

    # documents ---------------------------------------------------------------------------------
    def _new_doc(self, name, size, layers, path=None):
        doc = {"name": name, "path": path, "width": size[0], "height": size[1], "layers": layers, "active": None,
               "history": [], "states": [], "revision": 0, "snaps": {},
               "open": {row["id"]: True for row, _, _ in self.rows(layers) if "children" in row}}
        self.docs.append(doc)
        self.active = len(self.docs) - 1
        return doc

    @property
    def artist(self):
        return self.docs[0]

    @staticmethod
    def rows(tree, depth=0, parent=None):
        for row in tree:
            yield row, depth, parent
            if "children" in row:
                yield from Editor.rows(row["children"], depth + 1, row["id"])

    def find(self, doc, layer_id):
        def look(siblings, parent):
            for k, row in enumerate(siblings):
                if row["id"] == layer_id:
                    return siblings, k, parent
                if "children" in row and (hit := look(row["children"], row["id"])):
                    return hit
            return None

        hit = look(doc["layers"], None)
        if hit is None:
            raise ControlError(f"no layer {layer_id}")
        return hit

    def row(self, layer_id, doc=None):
        siblings, k, _ = self.find(doc or self.artist, layer_id)
        return siblings[k]

    def parent(self, layer_id, doc=None):
        return self.find(doc or self.artist, layer_id)[2]

    def _step(self, doc, label):
        doc["history"].append(label)
        doc["states"].append((copy.deepcopy(doc["layers"]), doc["active"], doc["width"], doc["height"],
                              dict(doc["open"])))
        doc["revision"] += 1
        doc["redo"] = []  # a new step ends what Redo could bring back
        if self.cap is not None and len(doc["history"]) > self.cap:
            del doc["history"][0], doc["states"][0]

    def _restore(self, doc, state):
        layers, doc["active"], doc["width"], doc["height"], *views = copy.deepcopy(state)
        doc["layers"] = layers
        if views and self.views_in_history:
            doc["open"] = views[0]

    def _view(self, doc, tree):
        """The layer tree of ``document.inspect`` and ``ui.inspect``: a folder says whether it is open."""
        out = []
        for row in tree:
            item = {key: row[key] for key in ("id", "name", "kind", "visible")}
            if "children" in row:
                item["children"] = self._view(doc, row["children"])
                if self.expanded_in_inspect:
                    item["expanded"] = doc["open"][row["id"]]
            out.append(item)
        return out

    def _inspect(self, doc):
        return {"name": doc["name"], "path": doc["path"], "width": doc["width"], "height": doc["height"], "mode": "RGB",
                "revision": doc["revision"], "hasSelection": False, "selectionBounds": None,
                "activeLayer": doc["active"], "history": list(doc["history"]), "layers": self._view(doc, doc["layers"])}

    def _flat(self, doc, row, depth, parent):
        """One row of ``layer.list`` with ``flat``: ``depth`` and ``parent``, and on a newer host ``expanded``."""
        keys = ("id", "name", "kind", "artboard") + (("visible",) if self.visible_in_list else ())
        out = {key: row[key] for key in keys if key in row} | {"depth": depth, "parent": parent}
        if "children" in row and self.expanded_in_list:
            out["expanded"] = doc["open"][row["id"]]
        return out

    def _clone(self, row, doc):
        new = {**row, "id": next(self.ids)}
        if "children" in row:
            new["children"] = [self._clone(child, doc) for child in row["children"]]
            doc["open"][new["id"]] = True  # a new folder comes in open
        return new

    def asks_for_folder(self, doc, chosen):
        """PhotoCraft (live, round 3): layer.delete of a folder that still holds a layer not deleted with it opens its
        Delete Group dialog and deletes nothing; the reply says {"confirmationPending": true, "dialog": id}. A folder
        selected together with every layer in it goes at once. ``confirm_folders`` False: the artist answered."""
        if not self.confirm_folders:
            return False
        for layer_id in chosen:
            row = self.row(layer_id, doc)
            if any(child["id"] not in chosen for child, _, _ in self.rows(row.get("children") or [])):
                return True
        return False

    def _remove(self, doc, layer_id):
        siblings, k, _ = self.find(doc, layer_id)
        return siblings.pop(k)

    # the control channel -----------------------------------------------------------------------
    @contextmanager
    def sequence(self):
        yield

    def call(self, method, **params):
        self.log.append((method, params))
        if method == "ui.inspect":
            tabs = [{"index": i, "name": d["name"], "path": d["path"], "revision": d["revision"], "width": d["width"],
                     "height": d["height"]} for i, d in enumerate(self.docs)]
            doc = self.docs[self.active] if self.active is not None else None
            return {"session": {"active": self.active, "documents": tabs},
                    "document": self._inspect(doc) if doc else None}
        if method == "app.open":
            name = Path(params["path"]).name
            assert (self.exchange / params["path"]).is_file(), params["path"]
            doc = self._new_doc(name, SIZE, [pixel(next(self.ids), "Layer 0")])
            doc["active"] = doc["layers"][0]["id"]
            self._step(doc, "Open")
            return {"name": name}
        raise ControlError(f"unexpected call {method}")

    def run(self, command, **p):
        self.log.append((command, p))
        doc = self.docs[self.active]
        if command == "document.inspect":
            return self._inspect(self.docs[p["document"]] if "document" in p else doc)
        if command == "document.activate":
            self.active = int(p["document"])
            return {}
        if command == "layer.list":
            if p.get("flat"):
                rows = [self._flat(doc, *item) for item in self.rows(doc["layers"])]
            else:
                rows = self._view(doc, doc["layers"])
            return {"layers": rows, "activeLayer": doc["active"]}
        if command == "layer.select":
            if "layers" in p:
                if not self.multi_select:
                    raise ControlError("engine.execute: layer.select: unknown parameter `layers`")
                for layer_id in p["layers"]:
                    self.find(doc, layer_id)
                doc["selected"], doc["active"] = list(p["layers"]), p["layers"][-1]
            else:
                self.find(doc, p["layer"])
                doc["selected"], doc["active"] = [p["layer"]], p["layer"]
            doc["revision"] += 1
            return {}
        if command == "layer.setExpanded":
            if self.refuse_expand or (self.refuse_reopen and p["expanded"]):
                raise ControlError("engine.execute: unknown command `layer.setExpanded`")
            if "children" not in self.row(p["layer"], doc):
                raise ControlError(f"layer {p['layer']} is not a group")
            doc["open"][p["layer"]] = bool(p["expanded"])
            if self.views_in_history and doc["states"]:
                doc["states"][-1][4][p["layer"]] = bool(p["expanded"])  # no step: the state it is in changes
            doc["revision"] += 1 if self.expand_moves_revision else 0
            return {}
        if command == "layer.copyToDocument":
            source, target = self.docs[p.get("source", self.active)], self.docs[p["document"]]
            if self.fail_copy and target is self.artist:
                raise ControlError("engine.execute: layer.copyToDocument: the document is busy")
            new = self._clone(self.row(p["layers"][0], source), target)
            siblings, k, _ = self.find(target, target["active"])
            if "children" in siblings[k] and target["open"].get(siblings[k]["id"], True):
                siblings[k]["children"].insert(0, new)  # first inside the open folder that is the active layer
            else:
                siblings.insert(k, new)  # above the active layer
            target["active"] = new["id"]
            self._step(target, "Duplicate Layer")
            if self.copy_fronts_source and target is self.artist:
                self.active = self.docs.index(source)
            return {"layers": [new["id"]]}
        if command == "layer.setProps":
            row = self.row(p["layer"], doc)
            seen = "visible" in p and p["visible"] != row["visible"]
            row.update({key: p[key] for key in ("name", "visible") if key in p})
            self._step(doc, "Layer Visibility" if seen else "Layer Properties")
            return {}
        if command == "layer.new.group":
            new = folder(next(self.ids), p["name"], [])
            siblings, k, _ = self.find(doc, doc["active"])
            siblings.insert(k, new)
            doc["open"][new["id"]] = True
            doc["active"] = new["id"]
            self._step(doc, "New Group")
            return {"layer": new["id"]}
        if command == "layer.moveTo":
            moved = self._remove(doc, p["layer"])
            if p["position"] == "into":
                self.row(p["target"], doc)["children"].insert(0, moved)
            else:
                assert p["position"] == "above", p
                siblings, k, _ = self.find(doc, p["target"])
                siblings.insert(k, moved)
            self._step(doc, "Layer Order")
            return {}
        if command == "layer.delete" and "layer" not in p:  # every selected layer, one step
            assert self.multi_select
            chosen = list(doc.get("selected") or [doc["active"]])
            if self.asks_for_folder(doc, chosen):
                return {"confirmationPending": True, "dialog": 1}
            inside = {child["id"] for layer_id in chosen
                      for child, _, _ in self.rows(self.row(layer_id, doc).get("children") or [])}
            for layer_id in chosen:
                if layer_id not in inside:  # a layer in a chosen folder goes with it
                    self._remove(doc, layer_id)
            doc["selected"] = []
            if doc["active"] not in {row["id"] for row, _, _ in self.rows(doc["layers"])}:
                doc["active"] = doc["layers"][0]["id"]
            self._step(doc, "Delete Layers")
            return {}
        if command == "layer.delete":
            if self.asks_for_folder(doc, [p["layer"]]):
                return {"confirmationPending": True, "dialog": 1}
            self._remove(doc, p["layer"])
            if doc["active"] not in {row["id"] for row, _, _ in self.rows(doc["layers"])}:
                doc["active"] = doc["layers"][0]["id"]
            self._step(doc, "Delete Layer")
            return {}
        if command == "file.close":
            closed = int(p["document"])
            del self.docs[closed]
            if closed == self.active:
                self.active = len(self.docs) - 1
            elif closed < self.active:
                self.active -= 1
            return {}
        if command == "image.crop":
            doc["width"], doc["height"] = int(p["width"]), int(p["height"])
            self._step(doc, "Crop")
            return {}
        if command == "history.deleteState":
            state = int(p["state"])
            del doc["history"][state:], doc["states"][state:]
            self._restore(doc, doc["states"][-1])
            doc["revision"] += 1
            return {}
        if command == "history.newSnapshot":
            key = next(self.ids)
            doc["snaps"][key] = (p["name"], (copy.deepcopy(doc["layers"]), doc["active"], doc["width"], doc["height"]))
            return {"snapshot": key}
        if command == "history.selectSnapshot":
            name, state = doc["snaps"][p["snapshot"]]
            self._restore(doc, state)
            self._step(doc, name)
            return {}
        if command == "history.deleteSnapshot":
            doc["snaps"].pop(p["snapshot"])
            return {}
        raise ControlError(f"unknown command {command}")

    # what the artist does in PhotoCraft ---------------------------------------------------------
    def eye(self, layer_id, on):
        """A click on a layer's eye in the Layers panel: one history step."""
        self.row(layer_id)["visible"] = on
        self._step(self.artist, "Layer Visibility")

    def undo(self, doc=None):
        doc = doc or self.artist
        label, state = doc["history"].pop(), doc["states"].pop()
        redo = doc.setdefault("redo", [])
        redo.append((label, state))
        self._restore(doc, doc["states"][-1])
        doc["revision"] += 1

    def redo(self, doc=None):
        doc = doc or self.artist
        label, state = doc["redo"].pop()
        doc["history"].append(label)
        doc["states"].append(state)
        self._restore(doc, state)
        doc["revision"] += 1

    def save_as(self, name, path, doc=None):
        """File > Save As: the tab stays where it is, with another name and file."""
        doc = doc or self.artist
        doc["name"], doc["path"] = name, path

    def close(self, doc):
        """The artist closes a picture: the tabs after it move one place up."""
        self.run("file.close", document=self.docs.index(doc))

    def commands(self, name):
        return [params for command, params in self.log if command == name]

    def root_names(self):
        return [row["name"] for row in self.artist["layers"]]


class App:
    """roodini.app.App as the service's jobs use it: each stages plain results through the real bridge."""

    def __init__(self, bridge):
        self.bridge = bridge
        self.settings = SimpleNamespace(remote_fibo=False, hidden_models=[], fibo_source="")
        self.log = Mock()
        self._active_backend = None

    def installed_models(self, _mode):
        return [SimpleNamespace(id=ROREM_ID, name="RORem")]

    def _stage(self, image, count, name, rect=Rect(4, 4, 8, 8)):  # noqa: B008 (Rect is immutable)
        pictures = []
        for index in range(count):
            data = io.BytesIO()
            Image.new("RGBA", (rect.width, rect.height), (200, 40 * index, 40, 255)).save(data, "PNG")
            pictures.append(data.getvalue())
        return self.bridge.insert_results(image, pictures, rect, name, 0.0, None, use_selection_mask=False)

    def generative_fill(self, image, prompt, negative, variations, strength, seed, model, remove=False, **_):
        return self._stage(image, variations, "Object Removal" if remove else "Generative Fill")

    def text_to_image(self, image, prompt, negative, width, height, variations, seed, model, target, **_):
        if image is not None:
            self._stage(image, variations, "Generate")

    def generative_expand(self, image, prompt, negative, left, top, right, bottom, variations, seed, model):
        size = image._inspect()
        width, height = int(size["width"]), int(size["height"])
        self.bridge.resize_canvas(image, width + left + right, height + top + bottom, left, top)
        return self._stage(image, variations, "Generative Expand", Rect(0, 0, left, height))


class Rig(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.profile = Path(temp.name)
        (self.profile / "exchange").mkdir()

    def editor(self, layers=None, **options):
        pc = Editor(self.profile / "exchange", artist_layers() if layers is None else layers, **options)
        return pc, PhotoCraftBridge(pc, self.profile / "exchange", self.profile)

    def service(self, layers=None, **options):
        pc, bridge = self.editor(layers, **options)
        svc = Service.__new__(Service)
        svc.bridge, svc.client = bridge, pc
        svc.app = svc._job_app = App(bridge)
        svc.state = JobState()
        svc._warm, svc._thread, svc._switching = None, None, False
        svc._operation_lock = threading.Lock()
        svc.layers, svc.image, svc._choice_kind = [], None, ""
        svc._job_base, svc._expected_history, svc._expected_revision, svc._collapsed = [], [], None, False
        return svc, pc

    def job(self, svc, kind, params):
        svc._job(kind, dict(params))
        self.assertEqual(svc.state.state, "done", svc.state.message)

    def assert_on_top(self, pc, layer_id, name=None):
        """``layer_id`` is the topmost item, outside every folder, with its eye on: a result the picture shows."""
        top = pc.artist["layers"][0]
        self.assertEqual((top["id"], pc.parent(layer_id)), (layer_id, None), pc.root_names())
        self.assertTrue(top["visible"])
        if name is not None:
            self.assertEqual(top["name"], name)

    def assert_artist_untouched(self, pc, hidden=True):
        self.assertEqual(pc.row(1)["visible"], not hidden)  # the folder's eye is the artist's
        self.assertTrue(pc.row(2)["visible"] and pc.row(3)["visible"])
        self.assertEqual(pc.parent(2), 1)


class FolderOnTopTests(Rig):
    """Item 3: a result is added above a folder at the top of the stack, never into it."""

    def commit(self, bridge, count=1, name="Generative Fill"):
        image = bridge.track(bridge.active_image())
        layers = App(bridge)._stage(image, count, name)
        bridge.finish(image)
        return image, layers

    def test_one_result_goes_above_a_hidden_open_folder_in_one_step(self):
        for listed in (False, True):  # open or closed read from document.inspect, or from a newer layer.list
            with self.subTest(expanded_in_list=listed):
                pc, bridge = self.editor()
                pc.expanded_in_list = listed
                pc.expanded_in_inspect = not listed
                base = list(pc.artist["history"])
                _, (layer,) = self.commit(bridge)
                self.assert_on_top(pc, layer.id, "Generative Fill")
                self.assertEqual(pc.root_names(), ["Generative Fill", "Logos", "Background"])
                self.assertEqual(pc.artist["history"], [*base, "Duplicate Layer"])
                # Closed for the copy, then open again as the artist had it; neither is a step.
                self.assertEqual(pc.commands("layer.setExpanded"), [{"layer": 1, "expanded": False},
                                                                    {"layer": 1, "expanded": True}])
                self.assertTrue(pc.artist["open"][1])
                self.assertEqual(pc.artist["active"], layer.id)
                self.assert_artist_untouched(pc)

    def test_a_host_that_never_says_whether_it_is_open_closes_it_and_leaves_it_closed(self):
        pc, bridge = self.editor()
        pc.expanded_in_inspect = False
        base = list(pc.artist["history"])
        _, (layer,) = self.commit(bridge)
        self.assert_on_top(pc, layer.id)
        self.assertEqual(pc.commands("layer.setExpanded"), [{"layer": 1, "expanded": False}])
        self.assertFalse(pc.artist["open"][1])  # it may have been closed before: not opened on a guess
        self.assertEqual(pc.artist["history"], [*base, "Duplicate Layer"])

    def test_a_refused_reopening_still_leaves_the_result_above_the_folder(self):
        pc, bridge = self.editor()
        pc.refuse_reopen = True
        base = list(pc.artist["history"])
        _, (layer,) = self.commit(bridge)
        self.assert_on_top(pc, layer.id)
        self.assertFalse(pc.artist["open"][1])
        self.assertEqual(pc.artist["history"], [*base, "Duplicate Layer"])
        self.assertEqual(len(pc.commands("layer.copyToDocument")), 1)

    def test_the_folder_is_opened_in_the_artists_picture_even_if_the_copy_fronts_another(self):
        pc, bridge = self.editor()
        pc.copy_fronts_source = True
        _, (layer,) = self.commit(bridge)
        self.assert_on_top(pc, layer.id)
        self.assertTrue(pc.artist["open"][1])
        self.assertEqual(len(pc.docs), 1)  # the helper picture is closed again

    def test_a_failed_copy_opens_the_folder_again_and_keeps_the_result_for_another_try(self):
        pc, bridge = self.editor()
        pc.fail_copy = True
        base = list(pc.artist["history"])
        image = bridge.track(bridge.active_image())
        App(bridge)._stage(image, 1, "Generative Fill")
        with self.assertRaises(ControlError):
            bridge.commit(image)
        self.assertTrue(pc.artist["open"][1])
        self.assertEqual((pc.artist["history"], pc.root_names()), (base, ["Logos", "Background"]))
        self.assertEqual(len(image.pending), 1)
        self.assertEqual(len(pc.docs), 1)
        pc.fail_copy = False
        bridge.finish(image)
        self.assert_on_top(pc, image.layers[0].id)
        self.assertEqual(pc.artist["history"], [*base, "Duplicate Layer"])

    def test_several_results_go_above_it_in_their_own_folder(self):
        pc, bridge = self.editor()
        _, layers = self.commit(bridge, 3)
        group = layers[0].group
        self.assert_on_top(pc, group, "Generative Fill")
        self.assertEqual([pc.parent(layer.id) for layer in layers], [group] * 3)
        self.assertEqual([pc.row(layer.id)["visible"] for layer in layers], [True, False, False])
        self.assertEqual(pc.artist["active"], layers[0].id)
        self.assert_artist_untouched(pc)

    def test_a_highlighted_layer_inside_the_folder_changes_nothing(self):
        pc, bridge = self.editor(active=2)
        _, (layer,) = self.commit(bridge)
        self.assert_on_top(pc, layer.id)
        self.assertEqual(pc.parent(2), 1)

    def test_an_open_visible_folder_is_left_open_and_unchanged(self):
        pc, bridge = self.editor(artist_layers(hidden=False))
        _, (layer,) = self.commit(bridge)
        self.assert_on_top(pc, layer.id)
        self.assertTrue(pc.artist["open"][1])
        self.assert_artist_untouched(pc, hidden=False)

    def test_a_plain_layer_on_top_is_left_as_it_was(self):
        pc, bridge = self.editor([pixel(5, "Sketch"), *artist_layers()])
        _, (layer,) = self.commit(bridge)
        self.assertEqual(pc.root_names(), ["Generative Fill", "Sketch", "Logos", "Background"])
        self.assert_on_top(pc, layer.id)
        self.assertEqual(pc.commands("layer.setExpanded"), [])
        self.assertTrue(pc.artist["open"][1])

    def test_a_closed_folder_stays_closed_and_untouched(self):
        for listed, inspected, calls in ((True, False, 0), (False, True, 0), (False, False, 1)):
            with self.subTest(expanded_in_list=listed, expanded_in_inspect=inspected):
                pc, bridge = self.editor()
                pc.expanded_in_list, pc.expanded_in_inspect = listed, inspected
                pc.artist["open"][1] = False
                _, (layer,) = self.commit(bridge)
                self.assert_on_top(pc, layer.id)
                self.assertFalse(pc.artist["open"][1])
                # Said to be closed: nothing to do. Not said: closed again, which changes nothing.
                self.assertEqual(len(pc.commands("layer.setExpanded")), calls)

    def test_a_host_without_the_command_still_gets_the_result_as_before(self):
        pc, bridge = self.editor()
        pc.refuse_expand = True
        _, (layer,) = self.commit(bridge)
        self.assertEqual(pc.parent(layer.id), 1)  # inside the open folder, as 0.44.3 did
        self.assertEqual(len(pc.commands("layer.copyToDocument")), 1)
        self.assertEqual(len(pc.commands("layer.setExpanded")), 1)  # no second try to open it

    def test_an_artboard_on_top_is_left_as_it_was(self):
        board = folder(1, "Artboard 1", [pixel(2, "Logo")])
        board["artboard"] = {"bounds": [0, 0, *SIZE]}
        pc, bridge = self.editor([board, pixel(3, "Background")])
        _, (layer,) = self.commit(bridge)
        self.assertEqual(pc.commands("layer.setExpanded"), [])
        self.assertEqual(pc.parent(layer.id), 1)  # in the artboard, as before

    def test_the_expand_path_resizes_then_adds_above_the_folder(self):
        class Draft(PCImage):  # canvas_work.render's larger canvas in memory
            def _inspect(self):
                return {"width": SIZE[0] + 8, "height": SIZE[1], "hasSelection": True}

        pc, bridge = self.editor()
        image = bridge.track(bridge.active_image())
        draft = Draft(bridge, image.name, image.index)
        App(bridge)._stage(draft, 2, "Generative Fill: outpaint")
        pending = list(draft.pending)
        canvas_work.commit_frame(bridge, image, draft, (8, 0, 0, 0))
        self.assertEqual((pc.artist["width"], pc.artist["height"]), (SIZE[0] + 8, SIZE[1]))
        self.assert_on_top(pc, pending[0].group, "Generative Fill: outpaint")
        self.assert_artist_untouched(pc)

    def test_a_folder_is_known_by_its_kind_or_the_rows_inside(self):
        rows = [{"id": 1, "kind": "group", "depth": 0}, {"id": 2, "kind": "Group"}, {"id": 3, "kind": "layerGroup"},
                {"id": 4, "kind": "Pixel"}, {"id": 5, "kind": "Artboard"}, {"id": 6, "parent": 5},
                {"id": 7}, {"id": 8, "parent": 7}, {"id": 9}, {"id": 10, "kind": "Group", "artboard": {"x": 0}},
                {"id": 11, "kind": "Group", "artboard": None}]
        found = [PhotoCraftBridge._folder(rows, i) for i in range(1, 12)]
        self.assertEqual([row is not None for row in found],
                         [True, True, True, False, False, False, True, False, False, False, True])
        self.assertIs(found[0], rows[0])
        self.assertIsNone(PhotoCraftBridge._folder(rows, 99))

    def test_the_open_state_comes_from_the_top_level_of_document_inspect(self):
        bridge = PhotoCraftBridge(Mock(), self.profile / "exchange", self.profile)
        bridge.client.run.return_value = {"layers": [
            {"id": 1, "expanded": True}, {"id": 2, "expanded": "yes"}, {"id": 3},
            {"id": 5, "expanded": False, "children": [{"id": 6, "expanded": True}]}]}
        bridge.session = lambda: {"active": 0, "documents": [{"index": 0, "name": "a.jpg"}]}
        image = PCImage(bridge, "a.jpg", 0)
        self.assertEqual([bridge._expanded(image, i) for i in (1, 2, 3, 4, 5, 6)], [True, None, None, None, False, None])
        bridge.client.run.assert_called_with("document.inspect")
        bridge.client.run.side_effect = ControlError("command is unavailable while a modal dialog is open")
        self.assertIsNone(bridge._expanded(image, 1))


class ToolsOnAFolderTests(Rig):
    """Item 3 through the real service, for every tool that adds results, with Keep and Discard after."""

    def test_edit_then_keep_lands_above_the_folder_and_stays_one_step(self):
        svc, pc = self.service()
        base = list(pc.artist["history"])
        self.job(svc, "fill", EDIT)
        self.assert_on_top(pc, svc.layers[0].group)
        svc.show_variation(1)
        chosen = svc.layers[1]
        self.assertEqual(svc.keep("selected"), "")
        self.assertEqual(pc.artist["history"], [*base, "Duplicate Layer"])  # still one undo step
        self.assert_on_top(pc, chosen.id, "Generative Fill")
        self.assertEqual(pc.root_names(), ["Generative Fill", "Logos", "Background"])
        self.assertTrue(pc.artist["open"][1])  # the artist's folder is open again, as it was
        self.assert_artist_untouched(pc)

    def test_a_folder_that_moves_the_revision_when_closed_keeps_keep_one_step(self):
        svc, pc = self.service()
        pc.expand_moves_revision = True
        base = list(pc.artist["history"])
        self.job(svc, "fill", EDIT)
        self.assertTrue(svc._unchanged_since_job())
        svc.keep("selected")
        self.assertEqual(pc.artist["history"], [*base, "Duplicate Layer"])

    def test_remove_lands_above_the_folder(self):
        svc, pc = self.service()
        self.job(svc, "fill", REMOVAL)
        self.assert_on_top(pc, svc.layers[0].group, "Object Removal")
        self.assert_artist_untouched(pc)

    def test_generate_as_a_layer_lands_above_the_folder(self):
        svc, pc = self.service()
        base = list(pc.artist["history"])
        self.job(svc, "generate", GENERATE)
        self.assertEqual(pc.root_names(), ["Generate", "Logos", "Background"])
        self.assertTrue(pc.artist["layers"][0]["visible"])
        self.assertEqual(pc.artist["history"], [*base, "Duplicate Layer"])
        self.assert_artist_untouched(pc)

    def test_expand_lands_above_the_folder_as_one_step(self):
        svc, pc = self.service()
        base = list(pc.artist["history"])
        self.job(svc, "expand", {"prompt": "", "model": "active", "left": 8, "variations": 2, "seed": 7})
        self.assert_on_top(pc, svc.layers[0].group, "Generative Expand")
        self.assertEqual(pc.artist["history"], [*base, "Roodini result"])  # the crop and the layers made one step
        svc.keep("selected")
        self.assertEqual(pc.root_names()[1:], ["Logos", "Background"])
        self.assert_artist_untouched(pc)

    def test_more_results_go_above_the_first_ones_and_keep_is_one_step(self):
        svc, pc = self.service()
        base = list(pc.artist["history"])
        self.job(svc, "fill", EDIT)
        first = list(svc.layers)
        self.job(svc, "fill", EDIT)  # + More
        added = svc.layers[2:]
        self.assertEqual(pc.root_names(), ["Generative Fill", "Generative Fill", "Logos", "Background"])
        self.assert_on_top(pc, added[0].group)
        self.assertEqual(pc.parent(first[0].id), first[0].group)
        self.assertNotEqual(added[0].group, first[0].group)
        self.assertEqual([pc.row(layer.id)["visible"] for layer in svc.layers], [True, False, False, False])
        svc.show_variation(3)
        kept = svc.layers[3]
        svc.keep("selected")
        self.assertEqual(pc.artist["history"], [*base, "Duplicate Layer"])
        self.assert_on_top(pc, kept.id)
        self.assertEqual(pc.root_names(), ["Generative Fill", "Logos", "Background"])

    def test_after_keep_all_the_next_result_is_not_put_into_the_old_folder(self):
        svc, pc = self.service([pixel(3, "Background")])
        self.job(svc, "fill", dict(EDIT, variations=3))
        old = svc.layers[0].group
        svc.keep("all")
        pc.eye(old, False)  # the artist switches the kept batch off
        self.job(svc, "fill", REMOVAL)
        self.assert_on_top(pc, svc.layers[0].group, "Object Removal")
        self.assertNotEqual(pc.parent(svc.layers[0].group), old)
        self.assertFalse(pc.row(old)["visible"])

    def test_discard_takes_back_only_the_job(self):
        # Round 2: Discard is one History step that one Undo takes back, all results at once.
        svc, pc = self.service()
        base = list(pc.artist["history"])
        self.job(svc, "fill", EDIT)
        svc.keep("none")
        self.assertEqual(pc.artist["history"], [*base, "Duplicate Layer", "Delete Layers"])
        self.assertEqual(pc.root_names(), ["Logos", "Background"])
        self.assertTrue(pc.artist["open"][1])
        self.assert_artist_untouched(pc)
        pc.undo()
        self.assertEqual(pc.root_names(), ["Generative Fill", "Logos", "Background"])

    def test_keep_and_discard_where_taking_steps_back_also_closes_the_folder_again(self):
        # Should PhotoCraft keep open and closed in the history state itself, Keep's step back finds the folder closed
        # as it was for the copy. The kept result still lands above it, as one step.
        for which in ("selected", "none"):
            with self.subTest(which=which):
                svc, pc = self.service()
                pc.views_in_history = True
                base = list(pc.artist["history"])
                self.job(svc, "fill", EDIT)
                self.assert_on_top(pc, svc.layers[0].group)
                self.assertTrue(pc.artist["open"][1])
                chosen = svc.layers[0]
                svc.keep(which)
                self.assertEqual(pc.artist["history"], [*base, "Duplicate Layer"] + ([] if which == "selected"
                                                                                     else ["Delete Layers"]))
                self.assertEqual(pc.root_names(), ["Generative Fill", "Logos", "Background"][which == "none":])
                if which == "selected":
                    self.assert_on_top(pc, chosen.id)
                self.assert_artist_untouched(pc)


class KeepTheVisibleResultTests(Rig):
    """Item 2: Keep keeps the result that is visible, also when the artist switched it in the Layers panel."""

    def removed(self, count=3, layers=None):
        svc, pc = self.service([pixel(3, "Background")] if layers is None else layers)
        self.job(svc, "fill", dict(REMOVAL, variations=count))
        return svc, pc

    def test_the_result_switched_on_in_the_layers_panel_is_kept_and_logged(self):
        svc, pc = self.removed()
        first, second, third = svc.layers
        pc.eye(first.id, False)
        pc.eye(third.id, True)
        note = svc.keep("selected")
        self.assertEqual(note, "Kept result 3, the one visible in PhotoCraft.")
        ids = {row["id"] for row, _, _ in pc.rows(pc.artist["layers"])}
        self.assertIn(third.id, ids)
        self.assertFalse({first.id, second.id} & ids)
        self.assertTrue(pc.row(third.id)["visible"])
        log = json.loads((self.profile / "removal-choices.jsonl").read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(log["kept_index"], 2)  # the choice log names the result that was kept
        self.assertEqual((svc.layers, svc.state.variations), ([], []))

    def test_several_visible_results_delete_nothing_and_say_why(self):
        svc, pc = self.removed()
        layers = list(svc.layers)
        pc.eye(layers[2].id, True)
        history, revision = list(pc.artist["history"]), pc.artist["revision"]
        with self.assertRaisesRegex(RuntimeError, SEVERAL_VISIBLE):
            svc.keep("selected")
        self.assertEqual((pc.artist["history"], pc.artist["revision"]), (history, revision))
        self.assertEqual(pc.commands("layer.delete"), [])
        self.assertEqual((svc.layers, svc.state.shown), (layers, 0))
        pc.eye(layers[0].id, False)  # as the message says
        self.assertEqual(svc.keep("selected"), "Kept result 3, the one visible in PhotoCraft.")

    def test_keep_all_is_still_possible_with_several_visible(self):
        svc, pc = self.removed()
        pc.eye(svc.layers[1].id, True)
        layers = list(svc.layers)
        self.assertEqual(svc.keep("all"), "")
        self.assertTrue(all(pc.row(layer.id) for layer in layers))

    def test_with_none_visible_the_selected_one_is_kept_and_the_artist_is_told(self):
        svc, pc = self.removed()
        first = svc.layers[0]
        pc.eye(first.id, False)
        self.assertEqual(svc.keep("selected"), "Kept result 1. It is hidden in PhotoCraft's Layers panel.")
        self.assertEqual([row["id"] for row, _, _ in pc.rows(pc.artist["layers"]) if row["kind"] == "Pixel"],
                         [first.id, 3])
        self.assertFalse(pc.row(first.id)["visible"])  # the artist's eye is left as it is

    def test_a_single_hidden_result(self):
        svc, pc = self.removed(1)
        pc.eye(svc.layers[0].id, False)
        self.assertEqual(svc.keep("selected"), "Kept the result. It is hidden in PhotoCraft's Layers panel.")

    def test_an_undo_of_roodinis_own_switch_keeps_the_result_on_screen(self):
        svc, pc = self.removed()
        svc.show_variation(1)
        pc.undo()
        pc.undo()  # PhotoCraft's Undo shows result 1 again; Roodini's picker still says 2
        self.assertTrue(pc.row(svc.layers[0].id)["visible"])
        first = svc.layers[0]
        self.assertEqual(svc.keep("selected"), "Kept result 1, the one visible in PhotoCraft.")
        self.assertTrue(pc.row(first.id)["visible"])

    def test_the_selected_result_deleted_by_the_artist_keeps_the_visible_one(self):
        svc, pc = self.removed()
        first, second, _ = svc.layers
        pc.run("document.activate", document=0)
        pc.run("layer.delete", layer=first.id)
        pc.eye(second.id, True)
        self.assertEqual(svc.keep("selected"), "Kept result 2, the one visible in PhotoCraft.")
        self.assertEqual([row["id"] for row, _, _ in pc.rows(pc.artist["layers"]) if row["kind"] == "Pixel"],
                         [second.id, 3])

    def test_unchanged_since_the_job_keeps_the_selected_one_as_one_step(self):
        svc, pc = self.removed()
        base = pc.artist["history"][:-1]
        svc.show_variation(2)
        self.assertEqual(svc.keep("selected"), "")
        self.assertEqual(pc.artist["history"], [*base, "Duplicate Layer"])
        self.assertTrue(pc.artist["layers"][0]["visible"])
        self.assertEqual(pc.commands("layer.delete"), [])

    def test_an_older_reply_without_eyes_keeps_the_selected_one_as_before(self):
        svc, pc = self.removed()
        pc.visible_in_list = False
        first, second, third = svc.layers
        pc.eye(third.id, True)
        self.assertEqual(svc.keep("selected"), "")
        ids = {row["id"] for row, _, _ in pc.rows(pc.artist["layers"])}
        self.assertIn(first.id, ids)
        self.assertFalse({second.id, third.id} & ids)

    def test_discard_after_a_change_still_deletes_every_result(self):
        svc, pc = self.removed()
        layers = list(svc.layers)
        pc.eye(layers[1].id, True)
        self.assertEqual(svc.keep("none"), "")
        ids = {row["id"] for row, _, _ in pc.rows(pc.artist["layers"])}
        self.assertFalse({layer.id for layer in layers} & ids)

    def test_a_result_in_a_hidden_folder_is_kept_and_said_to_be_hidden(self):
        svc, pc = self.removed()
        first, second, third = svc.layers
        pc.eye(first.group, False)  # the artist switches off the folder the results are in
        self.assertEqual(svc.keep("selected"), "Kept result 1. It is hidden in PhotoCraft's Layers panel.")
        self.assertFalse(pc.row(first.group)["visible"])  # the artist's eye is left as it is
        self.assertTrue(pc.row(first.id)["visible"])
        ids = {row["id"] for row, _, _ in pc.rows(pc.artist["layers"])}
        self.assertFalse({second.id, third.id} & ids)

    def test_a_result_switched_on_in_a_hidden_folder_is_said_to_be_hidden(self):
        svc, pc = self.removed()
        first, _, third = svc.layers
        pc.eye(first.id, False)
        pc.eye(third.id, True)
        pc.eye(first.group, False)
        self.assertEqual(svc.keep("selected"), "Kept result 3. It is hidden in PhotoCraft's Layers panel.")
        self.assertEqual(pc.parent(third.id), first.group)

    def test_seen_follows_the_folders_a_layer_is_in(self):
        rows = {1: {"id": 1, "visible": True, "parent": None}, 2: {"id": 2, "visible": False, "parent": 1},
                3: {"id": 3, "visible": True, "parent": 2}, 4: {"id": 4, "visible": True, "parent": 1},
                5: {"id": 5, "visible": True, "parent": 6}, 6: {"id": 6, "visible": True, "parent": 5},
                7: {"id": 7, "parent": None}}
        self.assertEqual([Service._seen(rows, i) for i in range(1, 8)], [True, False, False, True, True, True, True])


try:
    import tkinter as tk
except ImportError:  # pragma: no cover - the review card needs Tk
    tk = None


@unittest.skipIf(tk is None, "Tk not installed")
class KeepButtonTests(unittest.TestCase):
    """Item 2: the review card's Keep names the result it keeps, and says which one was kept when it was another."""

    def setUp(self):
        from roodini_photocraft import canvas_results, ui

        self.canvas_results, self.ui = canvas_results, ui
        gc.collect()  # as in the program (bar.Bar._tidy), nothing is collected on the results' own thread: a card of before,
        gc.disable()  # with its Tk variables, held it up there for a second each
        self.addCleanup(gc.enable)
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.root.withdraw()
        self.addCleanup(self.dispose)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.callbacks = queue.Queue()
        service = self.service = Mock()
        service.busy.return_value = False
        service._choice_kind = "fill"
        service._operation_lock = threading.Lock()
        service.state = JobState(state="done", kind="fill", model="Method 1", variation_set=12)
        service.layers = []
        service.show_variation.side_effect = self.pick
        self.bar = SimpleNamespace(service=service, profile=Path(temp.name), fonts=ui.fonts(self.root),
                                   go=SimpleNamespace(disabled=False), generate=Mock(),
                                   tab=SimpleNamespace(get=lambda: "remove"),
                                   call_soon=lambda fn, *args: self.callbacks.put((fn, args)))
        self.ws = SimpleNamespace(width=1440, height=900, mode="remove", panel=Mock(), sync=Mock(), notice=Mock(),
                                  submit=Mock())

    def dispose(self):
        self.root.update_idletasks()
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)
        self.ui._cache.clear()
        self.ui.FONTS = None
        self.root.destroy()

    def append(self, count):
        for _ in range(count):
            i = len(self.service.layers)
            self.service.layers.append(SimpleNamespace(id=i + 1, origin=SimpleNamespace(width=24, height=24),
                                                       rgba=bytes(24 * 24 * 4), label=f"Method {i + 1}"))
            self.service.state.variations.append(f"Result {i + 1}")

    def pick(self, i):
        with self.service.state.lock:
            self.service.state.shown = i

    def review(self):
        body = tk.Frame(self.root, bg="#152127")
        body.pack()
        card = SimpleNamespace(body=body, ws=self.ws, bar=self.bar, close=Mock())
        review = self.canvas_results.results(card).__self__
        self.addCleanup(lambda: review.closed or card.cleanup())
        return card, review

    def run_callback(self):
        fn, args = self.callbacks.get(timeout=3)
        fn(*args)

    def test_one_result_says_keep_and_several_name_the_one_kept(self):
        for mode, single in (("remove", "Keep result"), ("fill", "Keep edit")):
            for width in (420, 559, 560, 899, 900, 1440):
                with self.subTest(mode=mode, width=width):
                    self.service.layers, self.service.state.variations = [], []
                    self.service.state.shown = 0
                    self.ws.mode, self.ws.width = mode, width
                    self.append(1)
                    card, review = self.review()
                    self.assertEqual(review.keep_button["text"], "Keep" if width < 560 else single)
                    row = review.keep_button.master
                    self.assertEqual(row.pack_slaves(), [review.more, review.keep_button], "Keep all would be a second Keep")
                    self.append(4)
                    review.refresh()
                    self.root.update_idletasks()
                    self.assertEqual(row.pack_slaves(), [review.more, review.all, review.keep_button])
                    self.assertEqual(review.keep_button["text"], "Keep only 1")
                    self.assertLessEqual(card.body.winfo_reqwidth(), width - 14)
                    review.act(3)
                    self.run_callback()
                    review.refresh()
                    self.assertEqual(review.keep_button["text"], "Keep only 4")
                    self.assertEqual(str(review.keep_button["state"]), "normal")
                    card.cleanup()
                    card.body.destroy()

    def test_ten_and_more_results_still_fit(self):
        self.append(12)
        for width in (420, 560, 900):
            with self.subTest(width=width):
                self.ws.width = width
                self.pick(11)
                card, review = self.review()
                self.root.update_idletasks()
                self.assertEqual(review.keep_button["text"], "Keep only 12")
                self.assertLessEqual(card.body.winfo_reqwidth(), width - 14)
                card.cleanup()
                card.body.destroy()

    def test_keep_tells_which_result_it_kept_even_after_the_card_closed(self):
        self.append(3)
        note = "Kept result 3, the one visible in PhotoCraft."
        self.service.keep.return_value = note
        for closed in (False, True):
            with self.subTest(closed=closed):
                self.ws.notice.reset_mock()
                self.ws.sync.reset_mock()
                card, review = self.review()
                review.act("selected")
                if closed:
                    card.cleanup()  # the results went away before the reply came back
                self.run_callback()
                self.ws.notice.assert_called_once_with(note)
                self.assertEqual(self.ws.sync.called, not closed)
                self.assertFalse(review.pending)

    def test_several_visible_results_are_reported_and_the_card_stays(self):
        self.append(3)
        self.service.keep.side_effect = RuntimeError(SEVERAL_VISIBLE)
        card, review = self.review()
        review.act("selected")
        self.run_callback()
        # Round 2 (#15): on the card's own line, which stays while the card does.
        self.assertEqual(review.line.text["text"], SEVERAL_VISIBLE)
        self.ws.notice.assert_not_called()
        self.assertFalse(review.closed)
        card.close.assert_not_called()

    def test_a_plain_keep_says_nothing_more(self):
        self.append(2)
        self.service.keep.return_value = ""
        _card, review = self.review()
        review.act("selected")
        self.run_callback()
        self.ws.notice.assert_not_called()
        self.service.keep.assert_called_once_with("selected")


if __name__ == "__main__":
    unittest.main()
