# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.53: no click is lost. The line of picks (``pick_queue.PickQueue``), what ``Service.pick`` does with each, and when
the picture that was read is still the same (``selection.same_picture``).

PhotoCraft is test_v52_select's stand-in, which has its arithmetic for selections; the model gives the masks it is told
to. No network. The bars are test_canvas_bar's withdrawn windows."""

import random
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import key_ring  # noqa: E402, F401  (no test asks for real keys)
import test_r1_bridgeio as bridgeio  # noqa: E402
import test_v52_select as v52  # noqa: E402
import test_v53_contract as contract  # noqa: E402
from PIL import Image, ImageChops  # noqa: E402
from roodini_photocraft import canvas_bar, pick_queue, quick_mask, service  # noqa: E402
from roodini_photocraft.bridge import PhotoCraftBridge  # noqa: E402
from roodini_photocraft.pick_queue import NOT_STARTED, Pick, PickQueue  # noqa: E402
from roodini_photocraft.selection import (  # noqa: E402
    DRAW_FIRST,
    NEWER,
    NOTHING_TO,
    OTHER_PICTURE,
    PICTURE_CHANGED,
    Outcome,
    Refused,
    key_for,
    same_picture,
)
from roodini_photocraft.selection_advice import picture_key, tab_file  # noqa: E402
from roodini_photocraft.selection_cache import Cut  # noqa: E402
from roodini_photocraft.wevisone import NothingFound, choose  # noqa: E402

from roodini.backend import GenerationCancelled  # noqa: E402

CUP, CANVAS = v52.CUP, v52.CANVAS
SPOON = v52.soft("rectangle", (320, 60, 380, 300))
LONG = 5.0


class PhotoCraft(v52.PhotoCraft):
    """With the overlap as its engine makes it, Quick Mask, layers and an open dialog."""

    quick, dialogs, chosen = False, (), None  # chosen: the layer, where it is not the topmost

    def view(self, doc):
        layers = [{"id": row["id"], "visible": row.get("visible", True)} for row in doc.layers]
        found = {**super().view(doc), "quickMask": self.quick, "layers": layers}
        return found if self.chosen is None else {**found, "activeLayer": self.chosen}

    def call(self, method, **params):
        found = super().call(method, **params)
        if method == "ui.inspect":
            found["dialogs"] = list(self.dialogs)
            found["tool"] = "EditToolbar"
        return found

    def run(self, command, **params):
        doc = self.front()
        if command == "select.loadSelection" and params["operation"] == "intersect" and doc.selection is not None:
            before = doc.selection
            super().run(command, **{**params, "operation": "add"})
            made = ImageChops.multiply(before, self.docs[params["document"]].picture.getchannel("A"))
            doc.selection = made if made.getbbox() else None
            return {"selected": doc.selection is not None}
        return super().run(command, **params)

    def step(self, name, doc=None):
        """What the artist does."""
        doc = doc or self.front()
        doc.history.append(name)
        doc.revision += 1


class Model:
    """Select's model: ``mask`` waits for ``go`` where a test holds it, and gives the masks it is told to."""

    def __init__(self):
        self.asked, self.go, self.answers, self.found = [], None, {}, CUP
        self.ready, self.objects = Mock(), Mock(return_value=[])
        self.whole = Mock(side_effect=lambda _app, _source, matte, _words, _cancel: matte)
        self.name_of = Mock(return_value="")
        self.named_at = Mock(return_value=(None, None))

    def mask(self, _app, _source, query, point, _progress, cancel, *, box=None, lit=None):
        self.asked.append("lit" if lit is not None else query if point is None and box is None else point or box)
        if lit is not None:
            return lit.clean()
        until = time.monotonic() + LONG
        while self.go is not None and not self.go.wait(0.01):
            if cancel():
                raise GenerationCancelled("stopped")
            if time.monotonic() > until:
                raise AssertionError("nobody let it go")
        found = self.answers.get(query, self.found)
        if isinstance(found, Exception):
            raise found
        return found


class Case(unittest.TestCase):
    """A whole Service on the stand-in, and a line of picks in a workspace of its own."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "profile").mkdir()
        self.pc = PhotoCraft(root / "exchange")
        self.pc.add(bridgeio.Doc("photo.png", Image.new("RGBA", CANVAS, (90, 120, 150, 255)), path="C:/art/photo.png"))
        self.picture = self.pc.docs[0]
        module = "roodini_photocraft.service."
        with patch(module + "App"), patch(module + "EngineRoutes"), patch(module + "process_name"):
            self.svc = service.Service(self.pc, PhotoCraftBridge(self.pc, root / "exchange", root / "profile"))
        self.svc.app_for = lambda _mode: self.svc.app
        self.svc.app.settings = SimpleNamespace(remote_fibo=False, fibo_source="", ratings=None)
        stack = patch.object(service.engine_link, "for_app", return_value=None)
        stack.start()
        self.addCleanup(stack.stop)
        self.model = self.svc.selection.model = Model()
        self.calls = []
        self.go_button = SimpleNamespace(disabled=False)
        bar = SimpleNamespace(service=self.svc, watcher=Mock(snapshot=self.snapshot), go=self.go_button,
                              call_soon=lambda fn, *args: self.calls.append((fn, args)),
                              select_view_panel=SimpleNamespace(whole=Mock(get=lambda: True)))
        self.ws = SimpleNamespace(bar=bar, mode="select", told=None, last_layout=1, sync=Mock(), tell=Mock())
        self.picks = self.ws.picks = PickQueue(self.ws)
        self.addCleanup(self.finish)

    def finish(self):
        if self.model.go is not None:
            self.model.go.set()
        if self.picks._worker is not None:
            self.picks._worker.join(LONG)

    def snapshot(self):
        """As menu.DocInfo tells it."""
        ui = self.pc.call("ui.inspect")
        doc, index = ui["document"], ui["session"]["active"]
        if not doc:
            return {"connected": True, "document": None}
        return {"connected": True, "documentKey": key_for(index, doc), "selection": doc["selectionBounds"], "history": tuple(doc["history"]),
                "quickMask": doc["quickMask"], "document": {"name": doc["name"], "width": doc["width"],
                                                            "height": doc["height"], "index": index,
                                                            "path": tab_file(ui)}}

    def turn(self):
        """What waits for Tk's thread."""
        while self.calls:
            fn, args = self.calls.pop(0)
            fn(*args)

    def until(self, done, seconds=LONG):
        until = time.monotonic() + seconds
        while not done():
            self.turn()
            if time.monotonic() > until:
                raise AssertionError("it never came")
            time.sleep(0.005)
        self.turn()

    def over(self):
        self.until(lambda: not self.picks.busy)

    def click(self, operation="replace", **more):
        return self.picks.add(Pick("click", operation, (0.4, 0.4), **more))

    def selected(self):
        return None if self.picture.selection is None else self.picture.selection.tobytes()


class TheLine(Case):
    def test_a_click_that_is_alone_starts_at_once(self):
        self.assertTrue(self.click())
        self.assertIsNotNone(self.picks.running)
        self.assertEqual((self.picks.waiting, self.picks.busy), ((), True))
        self.assertEqual(self.picks.running.picture, ("C:/art/photo.png", "photo.png", *CANVAS))
        self.over()
        told = self.picks.told
        self.assertEqual((told.kind, told.outcome.operation, told.outcome.empty), ("done", "replace", False))
        self.assertEqual(told.outcome.key, self.snapshot()["documentKey"])
        self.assertEqual(self.selected(), CUP.tobytes())
        self.ws.bar.watcher.look_soon.assert_called()

    def test_three_wait_and_a_fourth_is_told(self):
        self.model.go = threading.Event()
        self.assertEqual([self.click() for _ in range(5)], [True, True, True, True, False])
        self.assertEqual((len(self.picks.waiting), self.picks.told.kind), (3, "full"))
        self.model.go.set()
        self.over()
        self.assertEqual(len(self.model.asked), 4)
        self.assertEqual(self.picture.history, ["Open"] + ["Load Transparency"] * 4)

    def test_each_runs_in_order_with_its_own_mode(self):
        self.model.go = threading.Event()
        lid = v52.soft("rectangle", (268, 100, 330, 240))
        self.model.answers = {"the lid": lid, "the cup": CUP, "the spoon": SPOON}
        for words, mode in (("the cup", "replace"), ("the lid", "add"), ("the spoon", "add"), ("the lid", "subtract")):
            self.assertTrue(self.picks.add(Pick("describe", mode, words=words)))
        self.model.go.set()
        self.over()
        self.assertEqual(self.model.asked, ["the cup", "the lid", "the spoon", "the lid"])
        left = self.picture.selection
        self.assertGreater(left.getpixel((210, 170)), 250)  # the cup
        self.assertGreater(left.getpixel((350, 180)), 250)  # the spoon
        self.assertEqual(left.getpixel((300, 170)), 0)  # the lid went again
        self.assertEqual(self.picks.told.outcome.words, "the lid")

    def test_take_away_right_after_a_first_pick_waits_for_it(self):
        self.model.go = threading.Event()
        self.assertTrue(self.click())
        self.assertTrue(self.click("subtract"))  # nothing is selected yet, but it will be
        self.model.go.set()
        self.over()
        self.assertEqual((self.picks.told.kind, self.picks.told.outcome.empty), ("done", True))
        self.assertIsNone(self.picture.selection)

    def test_take_away_right_after_one_that_went_in_waits_for_the_watcher(self):
        self.click()
        self.over()
        known = self.snapshot()
        self.ws.bar.watcher.snapshot = lambda: {**known, "selection": None}  # it has not looked again yet
        self.assertTrue(self.click("subtract"))
        self.over()
        self.assertEqual(self.picks.told.kind, "done")

    def test_the_overlap(self):
        self.click()
        self.over()
        self.model.found = other = v52.soft("rectangle", (210, 60, 420, 300))
        self.assertTrue(self.click("intersect"))
        self.over()
        self.assertEqual(self.selected(), ImageChops.multiply(CUP, other).tobytes())
        self.assertEqual(self.svc.selection.matte.tobytes(), self.selected())  # known, for the next one
        self.assertEqual(self.picks.told.outcome.operation, "intersect")

    def test_add_to_nothing_is_a_new_selection(self):
        self.click("add")
        self.over()
        self.assertEqual((self.selected(), self.picks.told.outcome.operation), (CUP.tobytes(), "replace"))

    def test_refused_at_the_click_when_nothing_comes_before_it(self):
        for pick, why in ((Pick("click", "subtract", (0.4, 0.4)), NOTHING_TO["subtract"]),
                          (Pick("click", "intersect", (0.4, 0.4)), NOTHING_TO["intersect"]),
                          (Pick("exact"), DRAW_FIRST)):
            with self.subTest(why):
                self.assertFalse(self.picks.add(pick))
                self.assertEqual((self.picks.told.kind, self.picks.told.text), ("refused", why))
        self.pc.quick = True
        self.assertFalse(self.click())
        self.assertEqual(self.picks.told.text, quick_mask.WORDS)
        self.assertEqual((self.model.asked, self.picks.busy), ([], False))

    def test_what_was_just_asked_is_not_asked_again(self):
        """Each question waits for PhotoCraft's next frame, 17 ms, and a lit click should feel like none."""
        with patch.object(self.svc, "_quick_mask", side_effect=self.svc._quick_mask) as quick:
            self.click()
            self.over()
            quick.assert_not_called()  # Service._can_pick has just looked
            self.svc._start("select", {"action": "grow", "pixels": 4, "key": self.snapshot()["documentKey"]})
            quick.assert_called_once()  # nobody looked before a button of the bar
        self.until(lambda: not self.svc.busy())
        asked, real = [], self.pc.call
        self.pc.call = lambda method, **params: (asked.append(method), real(method, **params))[1]
        self.svc.pick({"action": "click", "operation": "replace", "point": [0.4, 0.4], "lit": Cut(SPOON),
                       "source": self.svc.selection.source})
        self.assertEqual(self.selected(), SPOON.tobytes())
        # Two of them are together with a command in the same frame (ControlClient.at_once), which costs nothing.
        self.assertLessEqual(asked.count("ui.inspect"), 11, asked)

    def test_a_pick_after_a_pick_never_says_stale(self):
        """Each finds the revision, the selection and its key changed by the one before it."""
        self.model.go = threading.Event()
        for mode in ("replace", "add", "replace", "add"):
            self.click(mode)
        self.model.go.set()
        kinds = []
        real = self.picks._tell
        self.picks._tell = lambda kind, *args, **more: (kinds.append(kind), real(kind, *args, **more))
        self.over()
        self.assertEqual(kinds, ["done"] * 4)
        self.assertEqual(len([entry for entry in self.pc.log if entry[0] == "app.save"]), 1)  # read once

    def test_the_artist_goes_on_while_the_model_works(self):
        """Another layer does not matter, nor a new selection to a pick that adds."""
        self.model.go = threading.Event()
        self.click(operation="add")
        self.until(lambda: self.model.asked)
        self.picture.layers.append({"id": 77, "name": "Text", "depth": 0})  # and chooses it
        self.picture.revision += 1
        self.picture.selection = SPOON.copy()
        self.pc.step("Lasso")
        self.model.go.set()
        self.over()
        self.assertEqual((self.picks.told.kind, self.selected()),
                         ("done", ImageChops.screen(SPOON, CUP).tobytes()))

    def test_what_they_select_by_hand_meanwhile_is_not_replaced(self):
        self.model.go = threading.Event()
        self.click()
        self.until(lambda: self.model.asked)
        self.picture.selection = SPOON.copy()
        self.pc.step("Lasso")
        self.model.go.set()
        self.over()
        self.assertEqual((self.picks.told.kind, self.picks.told.text), ("refused", NEWER))
        self.assertEqual((self.selected(), self.picture.history[-1]), (SPOON.tobytes(), "Lasso"))

    def test_a_real_change_of_the_picture_drops_it_with_its_own_sentence(self):
        self.model.go = threading.Event()
        self.click()
        self.until(lambda: self.model.asked)
        self.pc.step("Brush Tool")
        self.model.go.set()
        self.over()
        self.assertEqual((self.picks.told.kind, self.picks.told.text), ("failed", PICTURE_CHANGED))
        self.assertIsNone(self.picture.selection)

    def test_the_picture_changed_before_its_turn(self):
        """It runs on the picture as it is now; what was lit before is not used."""
        lit, source = Cut(SPOON), object()
        self.click()
        self.over()
        self.pc.step("Brush Tool")
        self.click(lit=lit, source=self.svc.selection.source)
        self.over()
        self.assertEqual(self.model.asked[-1], [0.4, 0.4])  # asked at that point
        self.click(lit=lit, source=source)
        self.over()
        self.assertEqual(self.model.asked[-1], [0.4, 0.4])
        self.click(lit=lit, source=self.svc.selection.source)
        self.over()
        self.assertEqual((self.model.asked[-1], self.selected()), ("lit", SPOON.tobytes()))

    def test_another_picture_drops_the_waiting_ones(self):
        self.model.go = threading.Event()
        self.click()
        self.click("add")
        self.picks.then("remove", Mock())
        self.until(lambda: self.model.asked)
        self.pc.add(bridgeio.Doc("other.png", Image.new("RGBA", CANVAS), path="C:/art/other.png"))
        self.picks.pump()
        self.assertEqual((self.picks.waiting, self.picks.next), ((), ""))
        self.assertEqual((self.picks.told.kind, self.picks.told.text), ("refused", OTHER_PICTURE))
        self.model.go.set()
        self.over()
        self.assertEqual((self.picks.told.kind, self.picks.told.text), ("refused", OTHER_PICTURE))
        self.assertEqual([doc.selection for doc in self.pc.docs], [None, None])

    def test_a_pick_whose_picture_went_before_its_turn(self):
        self.model.go = threading.Event()
        self.click()
        self.until(lambda: self.model.asked)
        self.click("add")
        self.model.go.set()
        self.until(lambda: self.picks._last is not None)
        self.over()
        self.pc.add(bridgeio.Doc("other.png", Image.new("RGBA", CANVAS), path="C:/art/other.png"))
        self.picks.add(Pick("click", target=(0.4, 0.4), picture=("C:/art/photo.png", "photo.png", *CANVAS)))
        self.over()
        self.assertEqual((self.picks.told.kind, self.picks.told.text), ("refused", OTHER_PICTURE))

    def test_another_tool_keeps_them(self):
        self.model.go = threading.Event()
        self.click()
        self.click("add")
        self.ws.mode = "fill"
        self.picks.pump()
        self.assertEqual(len(self.picks.waiting), 1)
        self.model.go.set()
        self.over()
        self.assertEqual(self.picture.history, ["Open", "Load Transparency", "Load Transparency"])

    def test_a_hidden_roodini_drops_what_waits_and_lets_the_running_one_in(self):
        self.model.go = threading.Event()
        self.click()
        self.click("add")
        self.picks.then("remove", Mock())
        self.picks.drop_waiting()
        self.assertEqual((self.picks.waiting, self.picks.next, self.picks.busy), ((), "", True))
        self.model.go.set()
        self.over()
        self.assertEqual(len(self.model.asked), 1)
        self.assertEqual(self.selected(), CUP.tobytes())

    def test_a_run_from_the_browser_page_drops_them(self):
        self.model.go = threading.Event()
        self.click()
        self.click()
        self.until(lambda: self.model.asked)
        self.svc.state.kind, self.svc.state.serial = "fill", 99
        self.picks.pump()
        self.assertEqual(self.picks.waiting, ())

    def test_what_was_not_found_and_what_went_wrong(self):
        self.model.found = NothingFound("No object found at that point.")
        self.click()
        self.over()
        self.assertEqual((self.picks.told.kind, self.ws.told), ("nothing", None))
        self.model.found = ValueError("Choose a ComfyUI engine to select objects with WeVisOne-VL.")
        self.click()
        self.over()
        self.assertEqual((self.picks.told.kind, self.picks.told.text),
                         ("failed", "Choose a ComfyUI engine to select objects with WeVisOne-VL."))
        self.assertIsNone(self.ws.told)
        self.model.found = RuntimeError("the engine stopped")
        self.click()
        self.over()
        self.assertEqual(self.picks.told.kind, "failed")
        self.assertEqual((self.ws.told["text"], self.ws.told["tool"]), (self.picks.told.text, "select"))

    def test_a_job_that_was_refused_tells_its_own_words_and_not_an_older_ones(self):
        self.model.found = NothingFound("No object found at that point.")
        self.click()
        self.over()
        with patch.object(self.svc, "_start", side_effect=RuntimeError("The computer is not answering.")):
            self.click()
            self.over()
        self.assertEqual((self.picks.told.kind, self.picks.told.text), ("failed", "The computer is not answering."))
        self.assertEqual(self.ws.told["text"], "The computer is not answering.")
        number = self.svc.state.serial + 1
        self.assertFalse(self.picks.mine({"kind": "select", "serial": number}))  # the next job's

    def test_its_job_is_known_before_anybody_can_see_it(self):
        seen, start = [], self.svc._start

        def look(kind, params):
            seen.append(self.picks.mine({"kind": "select", "serial": self.svc.state.serial + 1}))
            start(kind, params)

        with patch.object(self.svc, "_start", side_effect=look):
            self.click()
            self.over()
        self.assertEqual(seen, [True])
        self.assertTrue(self.picks.mine(self.svc.state.snapshot()))
        self.assertFalse(self.picks.mine({"kind": "fill", "serial": self.svc.state.serial}))


class Esc(Case):
    def test_it_stops_the_running_one_and_drops_the_rest(self):
        self.model.go = threading.Event()
        self.click()
        self.click("add")
        self.until(lambda: self.model.asked)
        self.assertTrue(self.picks.cancel())
        self.assertEqual((self.picks.running, self.picks.waiting, self.picks.busy), (None, (), False))
        self.assertEqual(self.picks.told.kind, "stopped")
        self.assertFalse(self.picks.cancel())
        self.until(lambda: not self.svc.busy())
        self.assertIsNone(self.picture.selection)
        self.assertEqual(self.picks.told.kind, "stopped")

    def test_one_that_is_found_already_goes_in(self):
        """While a dialog of PhotoCraft's holds it up it is as good as in: "Stopped." would not be true."""
        self.model.go, close = threading.Event(), threading.Event()
        self.addCleanup(close.set)
        self.click()
        self.click("add")
        self.until(lambda: self.model.asked)
        with patch.object(self.svc, "_wait_while_dialog", side_effect=lambda *_a: close.wait(LONG)):
            self.model.go.set()
            self.until(lambda: self.svc.state.ready)
            self.assertTrue(self.picks.cancel())
            self.assertEqual((self.picks.told, self.picks.waiting, self.picks.busy), (None, (), True))
            close.set()
            self.over()
        self.assertEqual((self.picks.told.kind, self.selected()), ("done", CUP.tobytes()))

    def test_esc_drops_both(self):
        """The pick and the run behind it."""
        self.model.go, run = threading.Event(), Mock()
        self.click()
        self.picks.then("remove", run)
        self.picks.cancel()
        self.model.go.set()
        self.until(lambda: not self.svc.busy())
        self.picks.pump()
        run.assert_not_called()
        self.ws.tell.assert_not_called()

    def test_a_click_right_after_it_waits_for_the_stopped_one_to_end(self):
        self.model.go = threading.Event()
        self.click()
        self.until(lambda: self.model.asked)
        self.picks.cancel()
        self.assertTrue(self.click())
        self.model.go.set()
        self.over()
        self.assertEqual((self.picks.told.kind, self.selected()), ("done", CUP.tobytes()))

    def test_before_its_job_began(self):
        with self.svc._operation_lock:  # something reads PhotoCraft
            self.click()
            time.sleep(0.05)
            self.assertTrue(self.picks.cancel())
            self.picks._worker.join(LONG)
        self.turn()
        self.assertEqual((self.model.asked, self.picks.told.kind), ([], "stopped"))
        self.assertEqual(self.svc.state.serial, 0)


class TheRunBehindThem(Case):
    def test_a_run_waits_and_starts_once(self):
        self.model.go, run = threading.Event(), Mock()
        self.click()
        self.picks.then("fill", Mock(side_effect=AssertionError("an older one")))
        self.picks.then("remove", run)
        self.assertEqual(self.picks.next, "remove")
        self.picks.pump()
        run.assert_not_called()
        self.go_button.disabled = True  # the tool has not taken in the new selection
        self.model.go.set()
        self.over()
        self.picks.pump()
        run.assert_not_called()
        self.go_button.disabled = False
        for _ in range(3):
            self.picks.pump()
        run.assert_called_once_with()
        self.assertEqual((self.picks.next, self.picks.told.kind), ("", "done"))

    def test_it_does_not_wait_forever_for_its_tool(self):
        run = Mock()
        self.click()
        self.picks.then("remove", run)
        self.go_button.disabled = True
        self.over()
        with patch.object(pick_queue, "READY", 0.05):
            self.picks.pump()
            time.sleep(0.1)
            self.picks.pump()
        run.assert_called_once_with()

    def test_a_failed_pick_stops_the_run(self):
        run = Mock()
        self.model.found = NothingFound("No object found at that point.")
        self.click()
        self.picks.then("remove", run)
        self.over()
        self.picks.pump()
        run.assert_not_called()
        self.ws.tell.assert_called_once_with(NOT_STARTED, level="warn", tool="remove")


# The service ----------------------------------------------------------------------------------------------------------


class TheService(Case):
    def params(self, **more):
        return {"action": "click", "operation": "replace", "point": [0.4, 0.4], "picture": picture_key(self.snapshot()),
                **more}

    def test_it_returns_when_the_pick_is_in(self):
        found = self.svc.pick(self.params())
        self.assertIsInstance(found, Outcome)
        self.assertEqual((found.key, found.matte.tobytes()), (self.snapshot()["documentKey"], CUP.tobytes()))
        self.assertFalse(self.svc.busy())
        self.assertFalse(self.svc._operation_lock.locked())

    def test_a_selection_waits_for_the_end_of_a_transform(self):
        """The artist clicked, and went on with Ctrl+T while the model was looking. Loading a selection drops it."""
        for changed in (False, True):
            with self.subTest(changed=changed):
                self.picture.selection, said = None, []

                def pick(said=said):
                    try:
                        said.append(self.svc.pick(self.params()))
                    except ValueError as err:
                        said.append(str(err))

                self.svc.lent.transforming = "EditToolbar"
                thread = threading.Thread(target=pick, daemon=True)
                thread.start()
                self.until(lambda: self.svc.state.ready)
                time.sleep(0.25)
                self.assertEqual((said, self.picture.selection), ([], None))
                if changed:  # it was applied
                    self.picture.history.append("Free Transform")
                    self.picture.revision += 1
                self.svc.lent.transforming = ""
                thread.join(LONG)
                if changed:
                    self.assertEqual((said, self.picture.selection), ([PICTURE_CHANGED], None))
                else:
                    self.assertIsInstance(said[0], Outcome)
                    self.assertIsNotNone(self.picture.selection)

    def test_it_raises_what_the_job_raised(self):
        for error in (NothingFound("nothing"), RuntimeError("gone")):
            self.model.found = error
            with self.assertRaises(type(error)) as caught:
                self.svc.pick(self.params())
            self.assertIs(caught.exception, error)
            self.assertFalse(self.svc._operation_lock.locked())

    def test_it_tells_while_the_picture_is_read_for_the_light(self):
        """A copy of it can be in front then, and PhotoCraft's menus go (canvas_live)."""
        said, real = [], self.svc.selection.look
        self.svc.selection.look = lambda *a, **k: (said.append(self.svc.reading), real(*a, **k))[1]
        self.assertFalse(self.svc.reading)
        self.svc.glance(lambda: False)
        self.svc.things(lambda: False)
        self.assertEqual((said, self.svc.reading), ([False, False, True], False))

    def test_what_a_click_has_found_lights_up_from_then_on(self):
        """The model's list of the picture's objects had left it out."""
        spoon = Cut(SPOON)
        self.model.objects.return_value = [spoon]
        _source, cuts = self.svc.things(lambda: False)
        self.svc.pick(self.params())
        self.assertEqual(len(cuts), 2)
        self.assertIs(cuts[choose(cuts, (0.4, 0.4))], cuts[1])
        self.assertEqual((cuts[0], cuts[1].size, cuts[1].box), (spoon, CANVAS, Cut(CUP).box))
        self.assertIs(self.svc.glance(lambda: False)[0][1], cuts)  # the same picture still, though a selection came
        self.svc.pick(self.params())
        self.assertEqual(len(cuts), 2)  # once
        self.model.found = SPOON
        self.svc.pick(self.params(action="box", box=[0.7, 0.1, 0.99, 0.9], point=None))
        self.assertEqual(len(cuts), 2)  # it was there

    def test_what_it_was_asked_for_in_words_or_taken_away_does_not(self):
        """"The left half of the cup" is no object."""
        self.model.objects.return_value = []
        _source, cuts = self.svc.things(lambda: False)
        self.svc.pick(self.params(action="describe", query="the red cup", point=None))
        self.svc.pick(self.params(operation="subtract"))
        self.assertEqual(cuts, [])

    def test_a_list_that_was_empty_is_begun(self):
        self.model.objects.return_value = []
        _source, cuts = self.svc.things(lambda: False)
        self.svc.pick(self.params())
        self.assertEqual(len(cuts), 1)

    def test_it_waits_for_the_first_look_as_long_as_that_takes(self):
        self.svc._operation_lock.acquire()
        self.svc._reading = True
        done = []
        thread = threading.Thread(target=lambda: done.append(self.svc.pick(self.params(), wait=0.05)), daemon=True)
        thread.start()
        time.sleep(0.4)
        self.assertEqual(done, [])
        self.svc._reading = False
        self.svc._operation_lock.release()
        thread.join(LONG)
        self.assertEqual(len(done), 1)

    def test_anything_else_that_reads_has_its_time(self):
        with self.svc._operation_lock, self.assertRaises(service.Busy):
            self.svc.pick(self.params(), wait=0.1)

    def test_refused_before_anything_is_read(self):
        self.pc.add(bridgeio.Doc("other.png", Image.new("RGBA", CANVAS), path="C:/art/other.png"))
        with self.assertRaisesRegex(Refused, OTHER_PICTURE):
            self.svc.pick(self.params(picture=("C:/art/photo.png", "photo.png", *CANVAS)))
        for change, params, why in (({"quick": True}, {}, quick_mask.WORDS),
                                    ({"dialogs": [{"id": 1}]}, {}, service.DIALOG_FIRST),
                                    ({"quick": False}, {"operation": "subtract"}, NOTHING_TO["subtract"]),
                                    ({"quick": False}, {"action": "exact"}, DRAW_FIRST)):
            with self.subTest(why), patch.multiple(self.pc, **change):
                with self.assertRaises(Refused) as caught:
                    self.svc.pick(self.params(**params))
                self.assertEqual(str(caught.exception), why)
        self.svc.layers = [Mock()]
        with self.assertRaises(Refused):
            self.svc.pick(self.params())
        self.svc.layers = []
        self.assertNotIn("app.save", [entry[0] for entry in self.pc.log])
        self.assertEqual(self.svc.state.serial, 0)

    def test_the_service_refuses_select_and_edits_in_quick_mask(self):
        self.pc.quick = True
        whole = {"prompt": "x", "wholePicture": True}
        grown = {"prompt": "x", "_canvas_request": Mock(margins=(8, 0, 0, 0))}
        for kind, params, refused in (("select", {"action": "grow", "pixels": 4}, True),
                                      ("fill", {"prompt": "x"}, True),
                                      ("fill", {"remove": True, "removal": "x"}, True), ("fill", whole, False),
                                      ("fill", grown, False), ("expand", {}, False)):
            with self.subTest(kind=kind, params=params), patch.object(service.threading, "Thread"):
                self.svc._thread = None
                try:
                    self.svc.start(kind, params)
                    said = ""
                except (ValueError, RuntimeError) as err:
                    said = str(err)
                self.assertIs(said == quick_mask.WORDS, refused)

    def test_a_lit_object_and_parts_need_no_engine(self):
        link = Mock(**{"state.return_value": service.engine_link.NOT_ANSWERING, "failed_lately.return_value": True,
                       "sentence.return_value": "It is not answering."})
        self.svc.pick(self.params())
        source = self.svc.selection.source
        with patch.object(service.engine_link, "for_app", return_value=link):
            self.svc.pick(self.params(lit=Cut(SPOON), source=source))
            self.assertEqual(self.selected(), SPOON.tobytes())
            self.svc.pick({"action": "parts", "operation": "add", "lit": Cut(CUP),
                           "picture": picture_key(self.snapshot())})
            self.assertGreater(self.picture.selection.getpixel((210, 170)), 250)
            for params in (self.params(), self.params(lit=Cut(SPOON), source=object())):
                with self.assertRaisesRegex(RuntimeError, "not answering"):
                    self.svc.pick(params)

    def test_bring_back_survives_a_pick(self):
        aside, made = {"layers": [], "how": "discard"}, Mock()
        self.svc._aside, self.svc._made_left = aside, made
        self.svc.state.made_stays = True
        self.svc.pick(self.params())
        self.assertIs(self.svc._aside, aside)
        self.assertIs(self.svc._made_left, made)
        self.assertTrue(self.svc.state.made_stays)

    def test_no_new_read_after_an_undo_or_with_a_full_history(self):
        self.svc.pick(self.params())
        reads = self.pc.commands().count("app.save")
        self.picture.history.pop()  # Undo
        self.picture.revision += 1
        self.picture.selection = None
        self.svc.pick(self.params())
        for _ in range(60):
            self.picture.history.append("Lasso")
            self.picture.revision += 1
            del self.picture.history[:-51]
            self.svc.selection.look(self.snapshot()["documentKey"])
        self.svc.pick(self.params())
        self.assertEqual(self.pc.commands().count("app.save"), reads)
        self.pc.step("Brush Tool")
        self.svc.pick(self.params())
        self.assertEqual(self.pc.commands().count("app.save"), reads + 1)

    def test_an_eye_that_leaves_no_step_is_a_new_read(self):
        """PhotoCraft can be set so. With a click on another layer it looks like two of those."""
        self.picture.layers.append({"id": 77, "name": "Text", "depth": 0})
        self.svc.pick(self.params())
        reads = self.pc.commands().count("app.save")
        self.pc.chosen, other = self.picture.layers[0]["id"], self.picture.layers[-1]
        self.picture.revision += 1
        self.svc.pick(self.params())
        self.assertEqual(self.pc.commands().count("app.save"), reads)
        self.pc.chosen, other["visible"] = other["id"], False
        self.picture.revision += 2
        self.svc.pick(self.params())
        self.assertEqual(self.pc.commands().count("app.save"), reads + 1)

    def test_what_an_exact_one_and_the_empty_and_the_large_ones_say(self):
        self.svc.pick(self.params())
        with patch("roodini_photocraft.exact.find", return_value=(SPOON, True)) as find:
            found = self.svc.pick({"action": "exact", "operation": "add", "picture": picture_key(self.snapshot())})
        self.assertEqual(find.call_args.args[3].tobytes(), CUP.tobytes())  # its real mask, from its shape
        self.assertEqual((found.action, found.operation, found.reaches, found.matte), ("exact", "replace", True, None))
        self.assertEqual(self.selected(), SPOON.tobytes())  # in place of the rough one, in every mode
        self.model.found = SPOON
        self.assertTrue(self.svc.pick(self.params(operation="subtract")).empty)
        large = v52.soft("rectangle", (20, 20, 400, 300))
        self.svc.pick(self.params())
        found = self.svc.pick(self.params(lit=Cut(large), source=self.svc.selection.source))
        self.assertTrue(found.large)
        small = v52.soft("rectangle", (150, 110, 190, 150))  # too small to have parts worth a click
        self.assertFalse(self.svc.pick(self.params(lit=Cut(small), source=self.svc.selection.source)).large)

    def test_a_drawn_selection_is_read_for_make_exact(self):
        self.picture.selection = CUP.copy()
        with patch("roodini_photocraft.exact.find", return_value=(SPOON, False)) as find:
            self.svc.pick({"action": "exact", "picture": picture_key(self.snapshot())})
        self.assertEqual(find.call_args.args[3].tobytes(), CUP.tobytes())
        self.assertEqual([doc.name for doc in self.pc.docs], ["photo.png"])

    def test_the_mask_goes_in_as_gray_with_transparency(self):
        with patch.object(self.svc.bridge, "_open", wraps=self.svc.bridge._open) as opened:
            self.svc.pick(self.params())
        self.assertEqual(opened.call_args.args[0].mode, "LA")

    def test_an_undo_right_after_it_never_takes_back_something_else(self):
        """A stroke in the very moment after it: the outcome's key is nobody's."""
        run = self.pc.run

        def stroke(command, **params):
            found = run(command, **params)
            if command == "select.loadSelection":
                self.pc.step("Brush Tool")
            return found

        self.pc.run = stroke
        self.assertEqual(self.svc.pick(self.params()).key, "")


# The same picture -----------------------------------------------------------------------------------------------------

PICKED, STROKE, SHORT = "Load Transparency", "Brush Tool", ["Open", "Crop"]
FULL = ["Open"] + [STROKE] * 50
FULL_PICKED = [*FULL[1:], PICKED]
# name: (History, revision and chosen layer when it was read; the same now; whether it is the same picture). PhotoCraft
# moves the revision by one for each step, Undo, Redo and click on a layer, and a full History (51) loses its oldest.
SAME = {
    "a pick": ((SHORT, 5, 1), ([*SHORT, PICKED], 6, 1), True),
    "a pick, with a full History": ((FULL, 90, 1), (FULL_PICKED, 91, 1), True),
    "three picks, with a full History": ((FULL, 90, 1), (FULL[3:] + [PICKED] * 3, 93, 1), True),
    "a pick taken back": (([*SHORT, PICKED], 6, 1), (SHORT, 7, 1), True),
    "a pick taken back, with a full History": ((FULL_PICKED, 91, 1), (FULL[1:], 92, 1), True),
    "a pick taken back and made again": (([*SHORT, PICKED], 6, 1), ([*SHORT, PICKED], 8, 1), True),
    "another layer chosen": ((SHORT, 5, 1), (SHORT, 6, 2), True),
    "a pick, then another layer": ((SHORT, 5, 1), ([*SHORT, PICKED], 7, 2), True),
    "a lasso, an Undo, a marquee": ((SHORT, 5, 1), ([*SHORT, "Rectangular Marquee"], 8, 1), False),
    "a stroke": ((SHORT, 5, 1), ([*SHORT, STROKE], 6, 1), False),
    "a stroke, with a full History of strokes": ((FULL, 90, 1), ([*FULL[1:], STROKE], 91, 1), False),
    "a stroke undone and another painted": (([*SHORT, STROKE], 6, 1), ([*SHORT, STROKE], 8, 1), False),
    "a pick, then a stroke": ((SHORT, 5, 1), ([*SHORT, PICKED, STROKE], 7, 1), False),
    "the crop undone": ((SHORT, 5, 1), (["Open"], 6, 1), False),
    "an eye, where that leaves no step": ((SHORT, 5, 1), (SHORT, 6, 1), False),
    "another History": ((SHORT, 5, 1), (["New"], 6, 1), False),
    # What the names alone would hide.
    "a stroke, with a full History of strokes, and another layer": ((FULL, 90, 1), ([*FULL[1:], STROKE], 92, 2), False),
    "a stroke undone, another painted, and another layer": (
        ([*SHORT, STROKE], 6, 1), ([*SHORT, STROKE], 9, 2), False),
    "back over two picks in the History, and another stroke in place of the last one": (
        ([*SHORT, STROKE, PICKED, PICKED], 9, 1), ([*SHORT, STROKE], 11, 1), False),
    "back over three picks in the History": (([*SHORT, PICKED, PICKED, PICKED], 9, 1), (SHORT, 10, 1), True),
    "two layers in a row": ((SHORT, 5, 1), (SHORT, 7, 3), True),
    "more than anybody can tell": ((["Open"], 5, 1), (["Open", *[PICKED] * 40], 5 + 200, 1), False),
}


class TheSamePicture(unittest.TestCase):
    def test_the_same_picture(self):
        self.assertEqual(len(SAME), 22)
        for name, (old, now, same) in SAME.items():
            with self.subTest(name):
                self.assertIs(same_picture(old, now, {"hasSelection": True}), same)

    def test_never_said_of_another_picture(self):
        """Strokes, selections, Undo, Redo, jumps in the History and clicks on layers, in any order, against a model of
        PhotoCraft's History: it may ask for a read too many, never for one too few."""
        rng, said = random.Random(3), 0
        for _ in range(4000):
            limit, states, at, revision, layer = rng.choice((5, 8, 51)), [("Open", 0)], 0, 1, 1
            old = pixels = None
            for turn in range(rng.randrange(2, 15)):
                if turn == 7 or (old is None and rng.random() < 0.3):
                    old, pixels = ([name for name, _made in states[:at + 1]], revision, layer), states[at][1]
                what = rng.choice(("paint", "paint", "select", "select", "undo", "redo", "jump", "layer"))
                goal = {"undo": max(0, at - 1), "redo": min(len(states) - 1, at + 1),
                        "jump": rng.randrange(len(states))}.get(what, at)
                if what in ("paint", "select"):
                    made = (STROKE, rng.random()) if what == "paint" else (PICKED, states[at][1])
                    states = [*states[:at + 1], made][-limit:]
                    at = len(states) - 1
                elif what == "layer":
                    layer = rng.choice([number for number in (1, 2, 3) if number != layer])
                elif goal == at:
                    continue
                else:
                    at = goal
                revision += 1
            if old is not None:
                now = [name for name, _made in states[:at + 1]], revision, layer
                if same_picture(old, now, {"hasSelection": True}):
                    said += 1
                    self.assertEqual(states[at][1], pixels, (old, now))
        self.assertGreater(said, 300)  # and it is said where it is so

    def test_a_host_that_reports_no_history(self):
        self.assertTrue(same_picture(([], 5, 1), ([], 5, 1), {}))
        self.assertFalse(same_picture(([], 5, 1), ([], 6, 1), {}))
        self.assertFalse(same_picture(([], None, 1), ([], None, 1), {}))


# The bars -------------------------------------------------------------------------------------------------------------


class TheBars(contract.Rig):
    def setUp(self):
        super().setUp()
        self.picks = self.ws.picks = PickQueue(self.ws)
        self.let_go = threading.Event()
        self.addCleanup(self.let_go.set)
        self.service.pick = Mock(side_effect=self.a_pick)

    def a_pick(self, params):
        self.let_go.wait(LONG)
        return Outcome("click", "replace", "key", matte=None)

    def test_the_tools_stay_free_and_no_progress_card_shows(self):
        self.ws.navigate("select")
        self.assertTrue(self.picks.add(Pick("click", target=(0.4, 0.4))))
        self.picks._numbers.add(self.PICK)
        self.service.busy.return_value = True
        self.service.state.snapshot.return_value = {**self.service.state.snapshot(), "state": "running",
                                                    "kind": "select", "serial": self.PICK}
        self.sync()
        self.assertEqual(self.ws.main.name, "select")
        self.assertTrue(self.ws.open_tool("fill"))
        self.assertEqual(self.toast(), [])

    def test_grow_waits_behind_a_pick(self):
        self.pc["selection"] = [10, 10, 40, 40]
        self.ws.navigate("remove")
        self.assertTrue(self.picks.add(Pick("click", target=(0.4, 0.4))))
        with patch.object(canvas_bar.canvas_actions, "grow_selection") as grow, \
                patch.object(canvas_bar.canvas_actions, "front", return_value="k"):
            self.ws._editor("grow", self.pc.get("documentKey") or "k")
            grow.assert_not_called()
            self.assertEqual(len(self.ws._queue), 1)
            self.let_go.set()
            until = time.monotonic() + LONG
            while self.picks.busy and time.monotonic() < until:
                self.bar._drain()
                time.sleep(0.01)
            self.ws._pump()
            grow.assert_called_once()


if __name__ == "__main__":
    unittest.main()
