# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 1 review, bridge group, on the in-memory PhotoCraft of test_r1_results and test_r1_bridgeio (no editor, no
engine, no network). A remote engine is used where the engine matters.

- Expand's thumbnails follow the eyes in PhotoCraft's Layers panel, so "Keep only N" keeps the result it names.
- A read that fails right after the results are copied in never makes them go in a second time.
- A helper picture is found by its own name, not by being in front: a click back to the artist's picture while
  PhotoCraft opens it fills, renames or closes nothing of the artist's.
- A picture that cannot take a new layer is refused before the wait for the engine.
- A helper file a Roodini left behind when it ended gives its fixed name back after an hour.
- A 16-bit grey reference picture or cloud result keeps its greys.
"""

import base64
import io
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import key_ring  # noqa: E402, F401  (no test asks for real keys)
import test_r1_bridgeio as bridgeio  # noqa: E402
import test_r1_results as results  # noqa: E402
from roodini_photocraft import cloud_http, generate  # noqa: E402
from roodini_photocraft.bridge import (  # noqa: E402
    CONVERTED,
    HELPER_NAMES,
    LEFT_BEHIND_S,
    BridgeError,
    PCLayer,
    PhotoCraftBridge,
)
from roodini_photocraft.canvas_work import CanvasRequest  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.references import ReferenceImages, decode_reference  # noqa: E402
from roodini_photocraft.service import JobState, Service  # noqa: E402

from roodini.geometry import Rect  # noqa: E402

REMOTE = "studio"  # a remote engine
EXPAND = {"prompt": "", "model": "active", "left": 8, "variations": 3, "seed": 7}


def present(pc):
    return {row["id"] for row, _, _ in pc.rows(pc.artist["layers"])}


def greys(picture):
    """The first channel of every pixel of an 8-bit picture."""
    return list(picture.tobytes()[:: len(picture.getbands())])


class ExpandFollowsTheEyes(results.Rig):
    """Expand switches its results with PhotoCraftBridge.show_variation, which went by Roodini's own idea of the eyes;
    Edit and Remove switch them from the live layer list. Round 1's Keep then refused where 0.44.3 kept the pick."""

    def expanded(self):
        svc, pc = self.service([results.pixel(3, "Background")])
        self.job(svc, "expand", dict(EXPAND))
        return svc, pc, list(svc.layers)

    @staticmethod
    def eyes(pc, layers):
        return [pc.row(layer.id)["visible"] for layer in layers]

    def test_a_thumbnail_shows_only_its_result_after_an_eye_click_in_the_layers_panel(self):
        svc, pc, layers = self.expanded()
        pc.eye(layers[2].id, True)  # the artist turns result 3 on in PhotoCraft's Layers panel
        svc.show_variation(1)  # then picks result 2 on Roodini's card: the button says "Keep only 2"
        self.assertEqual(self.eyes(pc, layers), [False, True, False])
        self.assertEqual([layer.visible for layer in layers], [False, True, False])

    def test_keep_only_2_then_keeps_result_2(self):
        svc, pc, layers = self.expanded()
        pc.eye(layers[2].id, True)
        svc.show_variation(1)
        try:
            note = svc.keep("selected")
        except RuntimeError as err:  # "More than one result is visible..."; 0.44.3 kept result 2 here
            self.fail(f"Keep only 2 refused: {err}")
        self.assertEqual(note, "")
        self.assertIn(layers[1].id, present(pc))
        self.assertFalse({layers[0].id, layers[2].id} & present(pc))

    def test_a_plain_switch_still_changes_two_eyes(self):
        svc, pc, layers = self.expanded()
        pc.log.clear()
        svc.show_variation(2)
        self.assertEqual(pc.commands("layer.setProps"), [{"layer": layers[0].id, "visible": False},
                                                         {"layer": layers[2].id, "visible": True}])
        self.assertEqual(self.eyes(pc, layers), [False, False, True])

    def test_a_layer_list_without_eyes_switches_as_before(self):
        svc, pc, layers = self.expanded()
        pc.visible_in_list = False  # an older PhotoCraft
        pc.eye(layers[2].id, True)
        pc.log.clear()
        svc.show_variation(1)
        self.assertEqual(pc.commands("layer.setProps"), [{"layer": layers[0].id, "visible": False},
                                                         {"layer": layers[1].id, "visible": True}])


class FlakyRead(results.Editor):
    """The reads (ui.inspect) after the copy into the artist's picture fail at the given places, counted from 1, as a
    dropped connection or a refused request makes them fail."""

    def __init__(self, exchange, layers, failing=(1,), **options):
        super().__init__(exchange, layers, **options)
        self.failing, self.reads = set(failing), None  # None until the copy

    def call(self, method, **params):
        if method == "ui.inspect" and self.reads is not None:
            self.reads += 1
            if self.reads in self.failing:
                raise ControlError("ui.inspect: lost the connection to PhotoCraft: [WinError 10054]")
        return super().call(method, **params)

    def run(self, command, **p):
        result = super().run(command, **p)
        if command == "layer.copyToDocument" and self.reads is None and self.docs[p["document"]] is self.artist:
            self.reads = 0
        return result


class CommitReadsBackOnce(results.Rig):
    """Pre-existing (0.44.3 too): finish() tries commit() again after a ControlError, and commit() read the picture
    after the copy while the results were still pending, so a read that failed there copied them in a second time."""

    def finish(self, failing, count=2, folder_on_top=False):
        layers = results.artist_layers() if folder_on_top else [results.pixel(3, "Background")]
        pc = FlakyRead(self.profile / "exchange", layers, failing)
        bridge = PhotoCraftBridge(pc, self.profile / "exchange", self.profile)
        image = bridge.track(bridge.active_image())
        staged = results.App(bridge)._stage(image, count, "Generative Fill")
        bridge.finish(image)
        copies = [p for command, p in pc.log if command == "layer.copyToDocument" and p["document"] == 0]
        return pc, staged, copies

    def test_a_failed_read_after_the_copy_does_not_copy_the_results_twice(self):
        pc, staged, copies = self.finish({1})
        self.assertEqual(len(copies), 1, pc.root_names())
        self.assertEqual(pc.root_names(), ["Generative Fill", "Background"])
        self.assertNotIn(None, [layer.id for layer in staged])  # and Roodini knows where they are

    def test_any_one_failed_read_after_the_copy_is_read_again(self):
        for folder_on_top in (False, True):
            for count in (1, 2):
                for failing in range(1, 5):
                    with self.subTest(folder_on_top=folder_on_top, results=count, read=failing):
                        pc, staged, copies = self.finish({failing}, count, folder_on_top)
                        self.assertEqual(len(copies), 1, pc.root_names())
                        self.assertEqual(pc.root_names().count("Generative Fill"), 1)
                        self.assertEqual(pc.root_names()[0], "Generative Fill")
                        self.assertNotIn(None, [layer.id for layer in staged])
                        self.assertEqual(pc.artist["active"], staged[0].id)  # the result shown is selected

    def test_reads_that_keep_failing_still_never_copy_the_results_twice(self):
        # Round 2 keep work: the commit says so (the service asks to try again) and a later try only takes the ids.
        pc = FlakyRead(self.profile / "exchange", [results.pixel(3, "Background")], {1, 2, 3, 4, 5, 6})
        bridge = PhotoCraftBridge(pc, self.profile / "exchange", self.profile)
        image = bridge.track(bridge.active_image())
        staged = results.App(bridge)._stage(image, 2, "Generative Fill")
        for _ in range(6):
            try:
                bridge.finish(image)
                break
            except ControlError:
                continue
        copies = [p for command, p in pc.log if command == "layer.copyToDocument" and p["document"] == 0]
        self.assertEqual(len(copies), 1, pc.root_names())
        self.assertEqual(pc.root_names(), ["Generative Fill", "Background"])
        self.assertNotIn(None, [layer.id for layer in staged])

    def test_a_failed_copy_is_still_tried_again(self):
        pc = results.Editor(self.profile / "exchange", [results.pixel(3, "Background")])
        pc.fail_copy = True
        bridge = PhotoCraftBridge(pc, self.profile / "exchange", self.profile)
        image = bridge.track(bridge.active_image())
        results.App(bridge)._stage(image, 2, "Generative Fill")
        with self.assertRaises(ControlError):
            bridge.commit(image)
        self.assertEqual(len(image.pending), 2)  # kept for another try
        pc.fail_copy = False
        bridge.finish(image)
        self.assertEqual(pc.root_names(), ["Generative Fill", "Background"])
        self.assertNotIn(None, [layer.id for layer in image.layers])


class HelperFoundByName(bridgeio.BridgeCase):
    """Bug from before round 1: _open took the tab in front after app.open as its helper. The artist clicks their own
    picture's tab back while PhotoCraft opens a helper (on a slower computer that takes about 1.5 s)."""

    def click_back_after_each_open(self, pc):
        opened = pc._open

        def open_then_click(rel):
            reply = opened(rel)  # the helper tab comes up in front, as PhotoCraft does
            with pc.lock:
                pc.active = 0  # the artist clicks their picture's tab before Roodini looks again
            return reply

        pc._open = open_then_click

    def picture(self):
        return Image.new("RGBA", bridgeio.SIZE, (200, 40, 40, 255))

    def test_the_helper_is_found_by_its_name_and_brought_to_the_front_again(self):
        pc, bridge = self.rig()
        own = pc.docs[0].layers[0]["id"]
        self.click_back_after_each_open(pc)
        index, layer = bridge._open(self.picture(), "layer")
        self.assertEqual((index, pc.docs[index].name, pc.active), (1, "Roodini layer.png", 1))
        self.assertEqual(layer, pc.docs[1].layers[0]["id"])
        self.assertNotEqual(layer, own)
        self.assertEqual(self.leftovers(), [])

    def test_a_click_back_during_the_result_commit_never_closes_the_picture(self):
        pc, bridge = self.rig(selection=bridgeio.soft_selection())
        image = self.image(bridge)
        bridge.capture_selection(image)
        image.pending = [PCLayer(None, "Generative Fill", Rect(8, 8, 32, 24),
                                 Image.new("RGBA", (32, 24), "blue").tobytes(), None, True, "", 0, 0.0, None,
                                 image.selection)]
        self.click_back_after_each_open(pc)
        pc.log.clear()
        bridge.commit(image)
        self.assertEqual(pc.names(), ["photo.png"])
        self.assertEqual(len(pc.docs[0].layers), 2)  # its own layer and the result
        self.assertNotIn({"document": 0}, [p for m, p in pc.log if m == "file.close"])

    def test_a_click_back_during_a_local_removal_never_fills_or_closes_the_picture(self):
        pc, bridge = self.rig(selection=bridgeio.soft_selection())
        image = self.image(bridge)
        own = pc.docs[0].layers[0]["id"]
        self.click_back_after_each_open(pc)
        pc.log.clear()
        source, support = Image.new("RGBA", bridgeio.SIZE, "grey"), bridgeio.soft_selection()
        bridge._sample_patches(image, source, support, 2, 7, lambda *_: None, lambda: False)
        filled = [p["layer"] for m, p in pc.log if m == "edit.contentAwareFill"]
        self.assertEqual(len(filled), 2)
        self.assertNotIn(own, filled)
        self.assertEqual(pc.names(), ["photo.png"])
        self.assertNotIn({"document": 0}, [p for m, p in pc.log if m == "file.close"])

    def test_a_click_back_while_generate_opens_its_new_picture_leaves_the_artists_layers_alone(self):
        pc, bridge = self.rig()
        own = pc.docs[0].layers[-1]["id"]
        self.click_back_after_each_open(pc)
        data = io.BytesIO()
        Image.new("RGB", bridgeio.SIZE, "red").save(data, "PNG")
        pc.log.clear()
        image = bridge.new_image_from_pngs([data.getvalue()], "Generate: A fox", None)
        self.assertEqual((image.name, image.index), ("Generate A fox.png", 1))
        named = [p for m, p in pc.log if m == "layer.setProps"]
        self.assertEqual(named, [{"layer": pc.docs[1].layers[-1]["id"], "name": "Generate: A fox"}])
        self.assertNotIn(own, [p["layer"] for p in named])

    def test_a_helper_whose_tab_is_gone_is_an_error_and_no_tab_is_closed(self):
        pc, bridge = self.rig()
        opened = pc._open

        def open_then_close(rel):
            reply = opened(rel)
            with pc.lock:
                del pc.docs[-1]  # the helper's tab is closed at once
                pc.active = 0
            return reply

        pc._open = open_then_close
        pc.log.clear()
        with self.assertRaises(BridgeError):
            bridge._open(self.picture(), "layer")
        self.assertEqual(pc.names(), ["photo.png"])
        self.assertEqual([m for m, _ in pc.log if m in ("file.close", "layer.list", "document.activate")], [])
        self.assertEqual(self.leftovers(), [])

    def open_beside_a_namesake(self, ours_in_front):
        pc, bridge = self.rig()
        opened = pc._open

        def open_then_namesake(rel):
            reply = opened(rel)
            with pc.lock:  # meanwhile a file of the same name came up from elsewhere
                pc.docs.insert(1, bridgeio.Doc(Path(rel).name, self.picture()))
                pc.active = 2 if ours_in_front else 0
            return reply

        pc._open = open_then_namesake
        return pc, bridge

    def test_of_two_tabs_of_its_name_the_one_in_front_is_taken(self):
        _pc, bridge = self.open_beside_a_namesake(ours_in_front=True)
        self.assertEqual(bridge._open(self.picture(), "layer")[0], 2)

    def test_of_two_tabs_of_its_name_neither_is_taken_when_another_tab_is_in_front(self):
        pc, bridge = self.open_beside_a_namesake(ours_in_front=False)
        with self.assertRaises(BridgeError):
            bridge._open(self.picture(), "layer")
        self.assertEqual(pc.active, 0)  # left where the artist is

    def test_a_session_that_lists_no_tabs_takes_the_tab_in_front_as_before(self):
        bridge = PhotoCraftBridge(Mock(), self.root / "exchange", self.root / "profile")
        bridge.session = lambda: {"active": 3}
        self.assertEqual(bridge._opened({"name": "Roodini layer.png"}, "Roodini layer.png"), 3)
        bridge.client.run.assert_not_called()


class ModeRefusedBeforeTheWait(bridgeio.BridgeCase):
    """A job waited for the engine's warm-up before it read the picture's colour mode, so a picture in Indexed Color
    sat behind 'Starting the AI engine...' (about a minute the first time) before it was refused. A remote engine is
    used, and the warm-up is still connecting to it."""

    def service(self, mode):
        pc, bridge = self.rig(mode=mode, selection=bridgeio.soft_selection())
        module = "roodini_photocraft.service."
        with patch(module + "App"), patch(module + "EngineRoutes"), patch(module + "process_name"):
            svc = Service(pc, bridge)
        svc.app.settings.remote_fibo, svc.app.settings.fibo_source = True, REMOTE
        waits = []  # what PhotoCraft had been asked and told when the job started to wait
        svc._warm = Mock()
        svc._warm.is_alive.return_value = True
        svc._warm.join.side_effect = lambda *_: waits.append((len(pc.log), list(svc.state.notices)))
        pc.log.clear()
        return pc, svc, waits

    @staticmethod
    def run_job(svc, kind, params):
        svc.state = JobState(kind=kind, state="running")
        svc._job(kind, dict(params))

    def test_a_picture_in_indexed_color_is_refused_before_the_wait(self):
        expand = CanvasRequest(margins=(64, 0, 0, 0))  # the Canvas grows the picture and edits the new border
        jobs = {
            "Edit": ("fill", {"prompt": "a red cup", "variations": 1}),
            "Remove": ("fill", {"remove": True, "removal": "default", "variations": 1, "cast": False}),
            "Expand": ("fill", {"prompt": "", "variations": 1, "_canvas_request": expand}),
            "Generate as a layer": (generate.KIND, {"prompt": "A red kite", "model": "test", "variations": 1}),
        }
        for tool, (kind, params) in jobs.items():
            with self.subTest(tool=tool):
                pc, svc, waits = self.service("Indexed")
                self.run_job(svc, kind, params)
                self.assertEqual((svc.state.state, svc.state.message), ("error", bridgeio.INDEXED))
                self.assertEqual(waits, [])  # no wait for the engine
                for work in (svc.app.generative_fill, svc.app.generative_expand, svc.app.text_to_image):
                    work.assert_not_called()
                self.assertEqual({m for m, _ in pc.log}, {"ui.inspect"})  # a look at the picture and nothing more

    def test_a_cmyk_picture_is_told_once_before_the_wait_and_then_goes_on(self):
        _pc, svc, waits = self.service("Cmyk")
        svc.app.generative_fill.side_effect = RuntimeError("the engine stops here")
        self.run_job(svc, "fill", {"prompt": "a red cup", "variations": 1})
        self.assertEqual([told for _, told in waits], [[CONVERTED["cmyk"]]])
        svc.app.generative_fill.assert_called_once()
        self.assertEqual(svc.state.notices, [CONVERTED["cmyk"]])  # once, not again after the wait
        self.assertIn("the engine stops here", svc.state.detail)  # round 2 #15: the engine's text is in Details

    def test_a_new_picture_from_generate_waits_without_looking_at_the_picture_in_front(self):
        _pc, svc, waits = self.service("Indexed")  # the picture in front has nothing to do with a new picture
        svc.app.text_to_image.side_effect = RuntimeError("the engine stops here")
        self.run_job(svc, generate.KIND, {"prompt": "A red kite", "model": "test", "variations": 1,
                                         "_canvas_request": CanvasRequest(new_image=True)})
        self.assertEqual(waits, [(0, [])])
        svc.app.text_to_image.assert_called_once()
        self.assertIn("the engine stops here", svc.state.detail)  # round 2 #15: the engine's text is in Details


class LeftBehindNames(bridgeio.BridgeCase):
    """A helper file a Roodini left when it ended during an open (a crash, Task Manager, a shutdown) kept its fixed
    name for good. After eight such ends per kind every open took a one-off name, and Recent Files filled up again."""

    def left(self, name, age):
        path = self.root / "exchange" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"left behind")
        when = time.time() - age
        os.utime(path, (when, when))
        return path

    def picture(self):
        return Image.new("RGBA", bridgeio.SIZE, (200, 40, 40, 255))

    def test_a_file_left_over_an_hour_ago_gives_its_name_back(self):
        pc, bridge = self.rig()
        self.left("Roodini layer.png", LEFT_BEHIND_S + 60)
        index, _layer = bridge._open(self.picture(), "layer")
        self.assertEqual(pc.docs[index].name, "Roodini layer.png")
        self.assertEqual(self.leftovers(), [])  # gone with the open, as every helper's file is

    def test_a_file_written_within_the_hour_is_left_alone(self):
        pc, bridge = self.rig()
        left = self.left("Roodini mask.png", LEFT_BEHIND_S - 60)
        index, _layer = bridge._open(self.picture(), "mask")
        self.assertEqual(pc.docs[index].name, "Roodini mask 2.png")
        self.assertEqual(left.read_bytes(), b"left behind")

    def test_after_eight_ends_like_that_the_fixed_names_come_back(self):
        pc, bridge = self.rig()
        pc.recent = ["c:/art/client.psd"]
        for number in range(1, HELPER_NAMES + 1):
            self.left("Roodini layer.png" if number == 1 else f"Roodini layer {number}.png", LEFT_BEHIND_S + 60)
        for _ in range(3):
            index, _layer = bridge._open(self.picture(), "layer")
            bridge._close(index)
        self.assertEqual(pc.opened, ["Roodini layer.png"] * 3)
        self.assertEqual(len(pc.recent), 2)  # the artist's file and one helper entry
        self.assertEqual(len(self.leftovers()), HELPER_NAMES - 1)  # the others are taken back only when needed

    def test_a_name_an_open_tab_has_is_never_taken_back(self):
        pc, bridge = self.rig()
        pc.add(bridgeio.Doc("Roodini layer.png", self.picture()))  # its tab outlived the Roodini that opened it
        left = self.left("Roodini layer.png", LEFT_BEHIND_S + 60)
        index, _layer = bridge._open(self.picture(), "layer")
        self.assertEqual(pc.docs[index].name, "Roodini layer 2.png")
        self.assertTrue(left.exists())
        self.assertEqual(pc.clashes, [])

    def test_generates_new_picture_takes_its_name_back_too(self):
        _pc, bridge = self.rig()
        self.left("Generate A fox.png", LEFT_BEHIND_S + 60)
        data = io.BytesIO()
        Image.new("RGB", bridgeio.SIZE, "red").save(data, "PNG")
        image = bridge.new_image_from_pngs([data.getvalue()], "Generate: A fox", None)
        self.assertEqual(image.name, "Generate A fox.png")
        self.assertEqual(self.leftovers(), [])


class SixteenBitPictures(unittest.TestCase):
    """Bug from before round 1: Pillow's own conversion cuts every value of a 16-bit grey PNG above 255 off, so a scan,
    a depth map or a normal map added as a reference reached the model, maybe a paid one, as a white picture."""

    RAMP = tuple(v * 257 for v in range(256))  # every grey from black to white, in 16 bits

    def test_a_16_bit_grey_reference_keeps_its_greys(self):
        reference = decode_reference("scan.png", bridgeio.png16(256, 1, 1, self.RAMP))
        with Image.open(io.BytesIO(reference.png)) as stored:
            self.assertEqual(stored.mode, "RGB")
            self.assertEqual(greys(stored), list(range(256)))

    def test_a_16_bit_grey_reference_added_from_a_file_keeps_its_greys(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "depth.png"
            path.write_bytes(bridgeio.png16(256, 2, 1, self.RAMP * 2))
            references = ReferenceImages()
            (row,) = references.add_files([path])
            (data,) = references.snapshot()
        self.assertEqual((row["width"], row["height"]), (256, 2))
        with Image.open(io.BytesIO(data)) as stored:
            self.assertEqual(greys(stored), list(range(256)) * 2)

    def test_a_large_16_bit_grey_reference_is_made_smaller_with_its_greys(self):
        width = 4096
        row = [x * 65535 // (width - 1) for x in range(width)]
        reference = decode_reference("scan.png", bridgeio.png16(width, 4, 1, row * 4))
        with Image.open(io.BytesIO(reference.png)) as stored:
            self.assertEqual(stored.size, (2048, 2))
            values = greys(stored)
        self.assertLess(values[0], 5)
        self.assertGreater(values[2047], 250)
        self.assertLess(values.count(255) / len(values), 0.02)

    def test_8_bit_references_are_stored_as_before(self):
        for mode, colour in (("L", 90), ("RGB", (10, 200, 30)), ("RGBA", (10, 200, 30, 128))):
            picture = Image.new(mode, (40, 30), colour)
            data = io.BytesIO()
            picture.save(data, "PNG")
            reference = decode_reference("plain.png", data.getvalue())
            expected = picture.convert("RGBA" if mode == "RGBA" else "RGB")
            with Image.open(io.BytesIO(reference.png)) as stored:
                self.assertEqual((stored.mode, stored.tobytes()), (expected.mode, expected.tobytes()), mode)

    @staticmethod
    def client():
        return cloud_http.Client("fal", lambda: None)

    def test_a_16_bit_grey_cloud_result_keeps_its_greys(self):
        image = self.client().image(base64.b64encode(bridgeio.png16(256, 1, 1, self.RAMP)).decode("ascii"))
        self.assertEqual(image.mode, "RGBA")
        self.assertEqual(greys(image), list(range(256)))
        self.assertEqual(set(image.tobytes()[3::4]), {255})

    def test_an_8_bit_cloud_result_is_read_as_before(self):
        picture = Image.new("RGB", (16, 8), (10, 200, 30))
        data = io.BytesIO()
        picture.save(data, "PNG")
        image = self.client().image("data:image/png;base64," + base64.b64encode(data.getvalue()).decode("ascii"))
        self.assertEqual((image.mode, image.tobytes()), ("RGBA", picture.convert("RGBA").tobytes()))


if __name__ == "__main__":
    unittest.main()
