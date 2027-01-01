# SPDX-License-Identifier: Apache-2.0
"""What the artist typed or painted survives harmless clicks (usability review 0.44.3, round 1, item 4).

A prompt that is replaced goes to the top of History first. A plain click on a Recent picture never changes the
prompt. Typed Expand margins and Refine mask strokes stay while the picture and its canvas size stay, whatever layer
is clicked or painted in PhotoCraft. A press on an Expand handle without movement changes no field, and a blank field
never wipes the others. A pick is not thrown away because another layer was clicked while the model looked.
No live editor, engine or network: Selection reads go to the in-memory PhotoCraft of test_quiet_reads."""

import re
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

try:
    import tkinter as tk
    from tkinter import font as tkfont
except ImportError as exc:
    raise unittest.SkipTest("Tk unavailable") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_quiet_reads as quiet  # noqa: E402  (its in-memory PhotoCraft)
from roodini_photocraft import canvas_expand as expand  # noqa: E402
from roodini_photocraft import canvas_select as select  # noqa: E402
from roodini_photocraft import canvas_tools, ui  # noqa: E402
from roodini_photocraft.bar import Bar  # noqa: E402
from roodini_photocraft.bridge import PhotoCraftBridge  # noqa: E402
from roodini_photocraft.menu import DocInfo  # noqa: E402
from roodini_photocraft.selection import (  # noqa: E402
    NEWER,
    OPERATIONS,
    PICK_STALE,
    PICTURE_CHANGED,
    STALE,
    Refused,
    Selection,
    key_for,
    pick_key,
)
from roodini_photocraft.selection_advice import picture_key  # noqa: E402
from roodini_photocraft.service import Service  # noqa: E402


class TkCase(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.root.withdraw()
        self.addCleanup(self.dispose)

    def dispose(self):
        self.root.update_idletasks()
        ui._cache.clear()
        ui.FONTS = None
        self.root.destroy()


def prompt_bar(prompts=()):
    """A panel with the real History methods of the native bar, and nothing else."""
    bar = SimpleNamespace(prefs={"prompts": list(prompts)}, _recall_at=-1, _save_prefs=Mock())
    for name in ("_remember", "keep_unsent", "_recall"):
        setattr(bar, name, types.MethodType(getattr(Bar, name), bar))
    return bar


class PromptHistoryTests(unittest.TestCase):
    def test_unsent_text_goes_to_the_top_of_history_once(self):
        bar = prompt_bar(["a red kite over the sea", "three boats"])
        self.assertFalse(bar.keep_unsent("   ", "a red kite over the sea"))
        self.assertFalse(bar.keep_unsent("three boats", "three boats"))  # replaced by itself: nothing lost
        self.assertFalse(bar.keep_unsent(" three boats ", "a red kite over the sea"))  # History holds it already
        self.assertEqual(bar.prefs["prompts"], ["a red kite over the sea", "three boats"])  # and it did not move
        bar._save_prefs.assert_not_called()
        self.assertTrue(bar.keep_unsent("my half written, carefully worded edit ", "a red kite over the sea"))
        self.assertEqual(bar.prefs["prompts"],
                         ["my half written, carefully worded edit", "a red kite over the sea", "three boats"])
        bar._save_prefs.assert_called_once()
        self.assertFalse(bar.keep_unsent("my half written, carefully worded edit", "three boats"))
        self.assertEqual(len(bar.prefs["prompts"]), 3)

    def test_up_and_down_in_the_native_prompt_never_lose_the_draft(self):
        bar = prompt_bar(["a blue lake at dawn", "three boats"])
        bar.prompt = Prompt("a castle on a hill, half written")
        self.assertEqual(bar._recall(1), "break")  # Up: the newest earlier prompt
        self.assertEqual(bar.prompt.text, "a blue lake at dawn")
        self.assertEqual(bar.prefs["prompts"][0], "a castle on a hill, half written")
        bar._recall(1)
        self.assertEqual(bar.prompt.text, "three boats")
        bar._recall(-1)
        bar._recall(-1)  # Down twice: back to the draft, now the newest entry
        self.assertEqual(bar.prompt.text, "a castle on a hill, half written")
        bar._recall(1)
        bar._recall(1)
        self.assertEqual(bar.prefs["prompts"],
                         ["a castle on a hill, half written", "a blue lake at dawn", "three boats"])  # no copies
        bar.prompt.set("three boats, at night")  # an earlier prompt changed by hand is kept too
        bar._recall(-1)
        self.assertEqual(bar.prefs["prompts"][0], "three boats, at night")
        self.assertEqual(len(bar.prefs["prompts"]), 4)


class Prompt:
    """The native panel's prompt box as History uses it."""

    def __init__(self, text=""):
        self.text = text

    def get(self):
        return self.text

    def set(self, value):
        self.text = value


class HistoryCardTests(TkCase):
    def card(self, draft, prompts):
        bar = prompt_bar(prompts)
        bar.fonts = ui.fonts(self.root)
        ws = SimpleNamespace(mode="fill", width=1200, notice=Mock(),
                             drafts={"fill": tk.StringVar(self.root, draft), "generate": tk.StringVar(self.root)})
        card = SimpleNamespace(bar=bar, ws=ws, body=tk.Frame(self.root, bg="#000000"), close=Mock(), pinned=False)
        card.body.pack()
        canvas_tools.history(card)
        entries = [w for w in card.body.winfo_children()[-1].winfo_children() if isinstance(w, tk.Button)]
        return card, entries

    def test_a_history_click_keeps_the_prompt_being_written(self):
        card, entries = self.card("my half written, carefully worded edit", ["a red kite over the sea", "older"])
        self.assertEqual(len(entries), 2)
        entries[0].invoke()
        self.assertEqual(card.ws.drafts["fill"].get(), "a red kite over the sea")
        self.assertEqual(card.bar.prefs["prompts"],
                         ["my half written, carefully worded edit", "a red kite over the sea", "older"])
        card.ws.notice.assert_called_once_with(canvas_tools.KEPT_PROMPT)
        card.close.assert_called_once()

    def test_an_empty_or_known_prompt_adds_nothing(self):
        for draft in ("", "older"):
            with self.subTest(draft=draft):
                card, entries = self.card(draft, ["a red kite over the sea", "older"])
                entries[0].invoke()
                self.assertEqual(card.ws.drafts["fill"].get(), "a red kite over the sea")
                self.assertEqual(card.bar.prefs["prompts"], ["a red kite over the sea", "older"])
                card.ws.notice.assert_not_called()


class ExpandCase(TkCase):
    def setUp(self):
        super().setUp()
        self.pc = {"connected": True, "documentKey": "k1", "selection": None,
                   "document": {"name": "Photo.png", "width": 2000, "height": 1500, "mode": "Rgb"}}
        service = Mock()
        service.busy.return_value = False
        service.layers = []
        service.app_for.return_value.settings.remote_fibo = True
        self.bar = SimpleNamespace(service=service, watcher=SimpleNamespace(snapshot=lambda: dict(self.pc)),
                                   call_soon=lambda fn, *args: fn(*args), fonts=ui.fonts(self.root))
        self.ws = SimpleNamespace(width=1440, submit=Mock(), panel=Mock(), navigate=Mock(), notice=Mock(),
                                  drafts={"expand": tk.StringVar(self.root, "")})
        load = patch.object(expand, "_thumbnail")
        self.load = load.start()
        self.addCleanup(load.stop)

    def panel(self, width=None):
        if width:
            self.ws.width = width
        body = tk.Frame(self.root)
        body.pack()
        self.card = SimpleNamespace(ws=self.ws, bar=self.bar, body=body)
        panel = expand._Expand(self.card)
        self.addCleanup(panel.close)
        return panel

    def fields(self, panel):
        return [v.get() for v in panel.values]

    def type(self, panel, values):
        for field, value in zip(panel.values, values, strict=True):
            field.set(value)


class ExpandHandleTests(ExpandCase):
    OUTWARD = {"left": (-12, 0), "right": (12, 0), "top": (0, -12), "bottom": (0, 12)}

    def press_release(self, panel, handle, dx=0, dy=0):
        x, y = expand.geometry.handle_points(panel.view)[handle]
        panel.press(SimpleNamespace(x=x, y=y))
        self.assertEqual(panel.drag[2], handle)
        if dx or dy:
            panel.move(SimpleNamespace(x=x + dx / 2, y=y + dy / 2))
        panel.release(SimpleNamespace(x=x + dx, y=y + dy))

    def test_codex_c1_a_press_on_the_bottom_handle_changes_nothing(self):
        panel = self.panel()
        self.type(panel, ["128", "", "256", "0"])
        self.press_release(panel, "bottom")
        self.assertEqual(self.fields(panel), ["128", "", "256", "0"])
        self.press_release(panel, "bottom", 1, 2)  # the slight slip of a real click
        self.assertEqual(self.fields(panel), ["128", "", "256", "0"])
        self.assertEqual(panel.size_label["text"], "Enter 0–4096 px for Top")
        panel.submit()
        self.ws.notice.assert_called_once_with("Enter whole pixels between 0 and 4096 for Top.")
        self.ws.submit.assert_not_called()

    def test_with_a_blank_field_a_drag_changes_only_the_dragged_edge(self):
        panel = self.panel()
        self.type(panel, ["128", "", "256", "0"])
        self.press_release(panel, "bottom", 0, 12)
        left, top, right, bottom = self.fields(panel)
        self.assertEqual((left, top, right), ("128", "", "256"))
        self.assertGreater(int(bottom), 0)

    def test_every_edge_blank_out_of_range_or_valid_at_both_widths(self):
        handles = expand.geometry.HANDLES
        for width in (660, 1440):
            panel = self.panel(width)
            for edge in range(4):
                for odd in ("", "5000", "64"):
                    typed = ["128", "40", "256", "0"]
                    typed[edge] = odd
                    for handle in handles:
                        with self.subTest(width=width, edge=edge, value=odd, handle=handle):
                            self.type(panel, typed)
                            self.press_release(panel, handle)
                            self.assertEqual(self.fields(panel), typed)
                            dx = sum(self.OUTWARD[s][0] for s in expand.geometry.SIDES if s in handle)
                            dy = sum(self.OUTWARD[s][1] for s in expand.geometry.SIDES if s in handle)
                            self.press_release(panel, handle, dx, dy)
                            now = self.fields(panel)
                            for i, side in enumerate(expand.geometry.SIDES):
                                if side in handle:
                                    self.assertTrue(now[i].isdecimal() and int(now[i]) > 0, now)
                                else:
                                    self.assertEqual(now[i], typed[i])
        self.ws.submit.assert_not_called()

    def test_the_size_line_names_one_or_two_edges_and_fits(self):
        panel = self.panel(660)
        font = tkfont.Font(root=self.root, font=panel.size_label["font"])
        room = panel.area[0]  # the line is as wide as its words since the shape stands at its end; in the small card it has a row of its own
        for blank in ((0,), (1,), (0, 3), (1, 3), (0, 1), (0, 1, 2), (0, 1, 2, 3)):
            with self.subTest(blank=blank):
                self.type(panel, ["" if i in blank else "8" for i in range(4)])
                text = panel.size_label["text"]
                if len(blank) < 3:
                    self.assertIn(" and ".join(expand.EDGES[i] for i in blank), text)
                else:
                    self.assertEqual(text, "Enter 0–4096 px per side")
                self.assertLessEqual(font.measure(text), room, text)


class ExpandDraftTests(ExpandCase):
    def test_typed_margins_survive_layer_clicks_strokes_and_selections(self):
        panel = self.panel()
        deliver = self.load.call_args.args[2]
        deliver(Image.new("RGB", (320, 240), "blue"))
        self.type(panel, ["640", "0", "640", "200"])
        for key in ("k2-layer-clicked", "k3-stroke", "k4-selection"):
            self.pc["documentKey"] = key
            if key == "k4-selection":
                self.pc["selection"] = [10, 10, 50, 50]
            panel.refresh()
            self.assertEqual(self.fields(panel), ["640", "0", "640", "200"], key)
            self.assertIsNotNone(panel.thumbnail)  # the preview stays, marked out of date
            self.assertTrue(panel._stale())
        self.assertIn("2000 × 1500   →   3280 × 1700 px", panel.size_label["text"])
        # A click on the picture (not on a handle) reads it again, for the current document key.
        self.load.reset_mock()
        panel.press(SimpleNamespace(x=panel.area[0] // 2, y=panel.area[1] // 2))
        self.assertEqual(self.load.call_args.args[1], "k4-selection")
        self.load.call_args.args[2](Image.new("RGB", (320, 240), "red"))
        self.assertFalse(panel._stale())
        panel.submit()
        self.ws.submit.assert_called_once_with(margins=(640, 0, 640, 200))

    def test_a_kept_expand_starts_at_zero_and_discard_brings_the_margins_back(self):
        panel = self.panel()
        self.type(panel, ["640", "0", "640", "200"])
        self.pc.update(documentKey="grown", document=dict(self.pc["document"], width=3280, height=1700))
        panel.refresh()
        self.assertEqual(panel.margins(), expand.ZERO)
        self.pc.update(documentKey="discarded", document=dict(self.pc["document"], width=2000, height=1500))
        panel.refresh()
        self.assertEqual(self.fields(panel), ["640", "0", "640", "200"])

    def test_each_picture_keeps_its_own_margins_and_no_document_changes_none(self):
        panel = self.panel()
        self.type(panel, ["128", "", "256", "0"])
        self.pc.update(documentKey="other", document={"name": "Other.png", "width": 800, "height": 600})
        panel.refresh()
        self.assertEqual(panel.margins(), expand.ZERO)
        self.type(panel, ["0", "64", "0", "64"])
        for snapshot in ({"connected": False}, {"connected": True, "document": None}):
            self.pc = dict(snapshot)
            panel.refresh()
            self.assertEqual(self.fields(panel), ["0", "64", "0", "64"])
            self.assertEqual(panel.size_label["text"], "Open a document in PhotoCraft")
            self.assertEqual(str(panel.go["state"]), "disabled")
        self.pc = {"connected": True, "documentKey": "back", "selection": None,
                   "document": {"name": "Photo.png", "width": 2000, "height": 1500}}
        panel.refresh()
        self.assertEqual(self.fields(panel), ["128", "", "256", "0"])
        # The card is rebuilt after another tool: the workspace still has what was typed.
        rebuilt = self.panel()
        self.assertEqual(self.fields(rebuilt), ["128", "", "256", "0"])


class PictureKeyTests(unittest.TestCase):
    def test_the_picture_is_its_name_and_canvas_size(self):
        # Without a file or tab in the snapshot (test_r1_review_identity has those): its name and canvas size.
        pc = {"documentKey": "k", "document": {"name": "Photo.png", "width": 2000, "height": 1500}}
        self.assertEqual(picture_key(pc), (None, "Photo.png", 2000, 1500))
        self.assertEqual(picture_key(dict(pc, documentKey="other")), (None, "Photo.png", 2000, 1500))
        self.assertEqual(picture_key({"documentKey": "k", "document": {"width": 2, "height": 2}}), "k")
        self.assertIsNone(picture_key({"connected": False}))


def doc_snapshot(pc):
    """What the document watcher (menu.Watcher) reports for the tab in front of the in-memory PhotoCraft."""
    view = pc.view(pc.front())
    return DocInfo(connected=True, name=view["name"], index=pc.active, width=view["width"], height=view["height"],
                   mode=view["mode"], selection=view["selectionBounds"] if view["hasSelection"] else None,
                   revision=view["revision"], active_layer=view["activeLayer"]).snapshot()


class _Service:
    """The service as Select uses it, with its real ``selection_preview``."""

    selection_preview = Service.selection_preview

    def __init__(self, selection):
        self.selection, self.client = selection, selection.bridge.client
        self._operation_lock = threading.Lock()
        self.layers = []

    def busy(self):
        return False


def sync_run(card, work, ready):
    """canvas_select._run without its thread: the same error and closed-card handling."""
    try:
        result, error = work(), ""
    except Exception as exc:  # noqa: BLE001 - as the worker does
        result, error = None, str(exc)
    if getattr(card, "closed", False) or not card.body.winfo_exists():
        return
    try:
        ready(result, error)
    except (ValueError, RuntimeError) as exc:
        card.ws.notice(str(exc))


READS = {"app.save", "image.duplicate", "select.saveSelection", "channel.duplicate"}


class RefineMaskTests(TkCase):
    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        (folder / "profile").mkdir()
        self.pc = quiet.FakePhotoCraft(folder / "exchange", layers=2, selection=quiet.chosen())
        bridge = PhotoCraftBridge(self.pc, folder / "exchange", folder / "profile")
        self.selection = Selection(bridge)
        self.service = _Service(self.selection)
        bar = SimpleNamespace(service=self.service, watcher=SimpleNamespace(snapshot=lambda: doc_snapshot(self.pc)),
                              fonts=ui.fonts(self.root), call_soon=lambda fn, *args: fn(*args))
        self.ws = SimpleNamespace(notice=Mock(), panel=Mock(), sync=Mock(), width=1600, _pick_tool="mask",
                                  _selecting=None)
        self.card = SimpleNamespace(ws=self.ws, bar=bar, body=tk.Frame(self.root), close=Mock())
        self.card.body.pack()
        run = patch.object(select, "_run", side_effect=sync_run)
        run.start()
        self.addCleanup(run.stop)
        self.refresh = select.refine(self.card)
        self.panel = self.ws._refiner
        self.assertIsNotNone(self.panel.base)
        self.addCleanup(self.card.cleanup)

    def paint(self, *xs):
        for x in xs:
            point = SimpleNamespace(x=x, y=60)
            self.panel.press(point)
            self.panel.release(point)

    def reads_since(self, mark):
        return [entry[0] for entry in self.pc.log[mark:] if entry[0] in READS]

    def test_a_layer_click_keeps_the_strokes_reads_nothing_and_apply_goes_to_the_new_key(self):
        self.paint(100, 130, 160)
        mark = len(self.pc.log)
        self.pc.artist.active_layer = 1  # the artist clicks the lower layer in PhotoCraft's Layers panel
        self.refresh()
        self.assertEqual(self.reads_since(mark), [])
        self.assertEqual(len(self.panel.strokes), 3)
        self.assertFalse(self.panel.outdated)
        key = doc_snapshot(self.pc)["documentKey"]
        self.assertEqual(self.panel.key, key)
        self.assertEqual((self.panel.apply["text"], str(self.panel.apply["state"])), ("Apply mask", "normal"))
        with patch.object(select, "_apply") as apply:
            self.panel.submit()
        _service, applied, mask = apply.call_args.args
        self.assertEqual(applied, key)
        self.assertGreater(mask.getbbox()[2], quiet.chosen().getbbox()[2])  # the strokes reach past the selection
        self.ws.panel.assert_called_once_with(None)

    def test_a_layer_click_and_back_leaves_the_preview_as_it_was(self):
        self.paint(100)
        first = self.panel.key
        self.pc.artist.active_layer = 1
        self.refresh()
        self.pc.artist.active_layer = 2
        self.refresh()
        self.assertEqual(self.panel.key, first)
        self.assertFalse(self.panel.outdated)
        self.assertEqual(len(self.panel.strokes), 1)

    def test_a_stroke_in_photocraft_makes_the_preview_old_and_refresh_keeps_the_strokes(self):
        self.paint(100, 120)
        self.panel.grow.set(3)
        mark = len(self.pc.log)
        self.pc.step("Brush Tool")
        self.refresh()
        self.assertEqual(self.reads_since(mark), [])  # nothing read while the artist works in PhotoCraft
        self.assertTrue(self.panel.outdated)
        self.assertEqual(self.panel.hint["text"],
                         "The picture changed in PhotoCraft. Press Refresh to update the preview. "
                         "Your mask changes stay.")
        self.assertEqual((self.panel.apply["text"], str(self.panel.apply["state"])), ("Refresh", "normal"))
        self.refresh()  # looked at once: no second look
        self.assertTrue(self.panel.outdated)
        self.panel.submit()  # Refresh
        self.assertNotEqual(self.reads_since(mark), [])
        self.assertFalse(self.panel.outdated)
        self.assertEqual((len(self.panel.strokes), self.panel.grow.get()), (2, 3))
        self.assertEqual(self.panel.key, doc_snapshot(self.pc)["documentKey"])
        self.assertEqual(self.panel.apply["text"], "Apply mask")

    def test_a_new_selection_asks_before_the_strokes_go_on_it(self):
        self.paint(100)
        self.pc.artist.selection = quiet.chosen((30, 20, 50, 40))
        self.pc.step("Rectangular Marquee")
        self.refresh()
        self.assertTrue(self.panel.outdated)
        self.assertIn("The selection changed in PhotoCraft.", self.panel.hint["text"])
        self.assertIn("Reset starts over.", self.panel.hint["text"])
        self.panel.submit()  # Refresh: the strokes go on the new selection
        self.assertEqual(len(self.panel.strokes), 1)
        self.assertEqual(self.panel.base.tobytes(), self.pc.artist.selection.tobytes())

    def test_no_selection_or_no_picture_keeps_the_draft_and_waits(self):
        self.paint(100)
        self.pc.artist.selection = None
        self.pc.step("Deselect")
        self.refresh()
        self.assertTrue(self.panel.outdated)
        self.assertEqual(self.panel.hint["text"], "There is no selection in PhotoCraft now. Make one, then press "
                                                  "Refresh. Your mask changes stay.")
        self.assertEqual(str(self.panel.apply["state"]), "disabled")
        self.panel.submit()
        self.assertIsNotNone(self.panel.source)
        snapshot = self.card.bar.watcher.snapshot
        self.card.bar.watcher.snapshot = lambda: {"connected": False, "error": "PhotoCraft did not answer"}
        self.refresh()
        self.assertEqual(self.panel.hint["text"], "Open this picture in PhotoCraft to go on. Your mask changes stay.")
        self.card.bar.watcher.snapshot = snapshot
        self.assertEqual(len(self.panel.strokes), 1)

    def test_another_picture_in_front_drops_the_draft_it_does_not_fit(self):
        self.paint(100)
        self.pc.docs.append(quiet.Doc("other.png", [{"id": 9, "name": "Layer", "visible": True,
                                                     "color": (9, 9, 9, 255)}], size=(80, 40)))
        self.pc.active = 1
        self.refresh()
        self.assertFalse(self.panel.dirty)
        self.assertIsNone(self.panel.source)
        self.assertEqual(self.panel.apply["text"], "Refresh")

    def test_a_tool_chosen_on_an_old_preview_reads_the_picture_again_and_keeps_the_strokes(self):
        self.paint(100)
        self.pc.step("Brush Tool")
        self.refresh()
        self.assertTrue(self.panel.outdated)
        self.panel.choose("erase")
        self.assertFalse(self.panel.outdated)
        self.assertEqual((self.panel.tool, len(self.panel.strokes)), ("erase", 1))


class QuietLookTests(quiet.QuietTestCase):
    def capture(self, pc, selection, **options):
        return selection.capture(key_for(pc.active, pc.view(pc.front())), **options)

    def test_a_look_without_reading_takes_what_was_read(self):
        pc, bridge = self.photocraft(layers=2, selection=quiet.chosen())
        selection = Selection(bridge)
        with self.assertRaisesRegex(ValueError, "document or selection changed"):
            self.capture(pc, selection, read=False)  # nothing read yet
        self.assertEqual([e for e in pc.log if e[0] in READS], [])
        first = self.capture(pc, selection, show_mask=True)
        mark = len(pc.log)
        pc.artist.active_layer = 1
        second = self.capture(pc, selection, show_mask=True, read=False)
        self.assertTrue(second["maskShown"])
        self.assertNotEqual(second["key"], first["key"])
        self.assertEqual([e[0] for e in pc.log[mark:] if e[0] in READS], [])

    def test_an_overlay_after_a_layer_click_reads_no_mask_again(self):
        pc, bridge = self.photocraft(layers=2, selection=quiet.chosen())
        selection = Selection(bridge)
        self.capture(pc, selection, show_mask=True)
        mark = len(pc.log)
        pc.artist.active_layer = 1
        self.assertTrue(self.capture(pc, selection, show_mask=True)["maskShown"])
        self.assertEqual([e[0] for e in pc.log[mark:] if e[0] in READS], [])

    def test_a_changed_picture_or_selection_needs_a_read(self):
        pc, bridge = self.photocraft(layers=2, selection=quiet.chosen())
        selection = Selection(bridge)
        self.capture(pc, selection, show_mask=True)
        pc.artist.selection = quiet.chosen((2, 2, 20, 20))
        pc.step("Lasso")
        mark = len(pc.log)
        with self.assertRaisesRegex(ValueError, "document or selection changed"):
            self.capture(pc, selection, show_mask=True, read=False)  # the new selection must be read
        self.assertTrue(self.capture(pc, selection, read=False)["image"])  # the picture itself is the same
        pc.step("Brush Tool")
        with self.assertRaisesRegex(ValueError, "document or selection changed"):
            self.capture(pc, selection, read=False)
        self.assertEqual([e[0] for e in pc.log[mark:] if e[0] in READS], [])


class PickTests(unittest.TestCase):
    def selector(self, doc):
        bridge = Mock(profile=Path(tempfile.gettempdir()))
        bridge.client.call.side_effect = lambda _: {"session": {"active": 0}, "document": dict(doc)}
        bridge.client.run.side_effect = lambda command, **_: dict(doc) if command == "document.inspect" else {}
        bridge.session.return_value = {"active": 1}
        bridge._open.return_value = 1, 90
        selector = Selection(bridge)
        selector.key, selector.source = key_for(0, doc), Image.new("RGB", (20, 10))
        return selector, bridge

    def run_pick(self, selector, change):
        def while_the_model_looks(*_args, **_kwargs):
            change()
            return Image.new("L", (20, 10), 255)

        selector.model.mask = while_the_model_looks
        commit = Mock()
        params = {"key": selector.key, "action": "click", "point": [0.3, 0.4], "whole": False}
        return selector.run(Mock(), params, Mock(), lambda: False, commit), commit

    def test_a_layer_click_while_the_model_looks_keeps_the_pick(self):
        doc = {"name": "Photo.png", "revision": 3, "width": 20, "height": 10, "activeLayer": 1, "hasSelection": False}
        selector, bridge = self.selector(doc)
        message, commit = self.run_pick(selector, lambda: doc.update(activeLayer=2))
        self.assertEqual(message, "Object selected.")
        commit.assert_called_once()
        bridge.client.run.assert_any_call("select.loadSelection", channel="transparency", document=1, layer=90,
                                          operation="new")
        bridge._close.assert_called_once_with(1)

    def test_a_stroke_or_another_tab_while_the_model_looks_stops_it_and_says_so(self):
        # Round 2 keep work: a stroke (a step that is not a selection's, or a revision moved with the same active layer)
        # says the picture changed; another tab in front says so as before. Nothing is opened or loaded.
        for change, words in (({"revision": 4, "history": ["Open", "Brush Tool"]}, PICTURE_CHANGED),
                              ({"revision": 4}, PICTURE_CHANGED), ({"name": "B.png"}, PICK_STALE),
                              ({"width": 40}, PICTURE_CHANGED)):
            with self.subTest(change=change):
                doc = {"name": "Photo.png", "revision": 3, "width": 20, "height": 10, "activeLayer": 1,
                       "hasSelection": False, "history": ["Open"]}
                selector, bridge = self.selector(doc)
                with self.assertRaisesRegex(ValueError, "^" + re.escape(words) + "$"):
                    self.run_pick(selector, lambda change=change, doc=doc: doc.update(change))
                bridge._open.assert_not_called()
                bridge.client.run.assert_not_called()

    def test_a_deselect_while_the_model_looks_keeps_the_pick(self):
        doc = {"name": "Photo.png", "revision": 3, "width": 20, "height": 10, "activeLayer": 1,
               "hasSelection": True, "selectionBounds": [2, 2, 5, 5], "history": ["Open"]}
        selector, bridge = self.selector(doc)
        change = {"revision": 4, "history": ["Open", "Deselect"], "hasSelection": False}
        message, commit = self.run_pick(selector, lambda: doc.update(change))
        self.assertEqual(message, "Object selected.")
        commit.assert_called_once()
        bridge.client.run.assert_any_call("select.loadSelection", channel="transparency", document=1, layer=90,
                                          operation=OPERATIONS["replace"])

    def test_a_new_selection_while_the_model_looks_is_never_replaced(self):
        """The click came first, the lasso after it: the lasso stands. It vanished seconds later, without a word."""
        for before in (True, False):
            with self.subTest(selected_before=before):
                doc = {"name": "Photo.png", "revision": 3, "width": 20, "height": 10, "activeLayer": 1,
                       "hasSelection": before, "selectionBounds": [2, 2, 5, 5], "history": ["Open"]}
                selector, bridge = self.selector(doc)
                change = {"revision": 4, "history": ["Open", "Lasso"], "hasSelection": True,
                          "selectionBounds": [1, 1, 4, 4]}
                with self.assertRaisesRegex(Refused, "^" + re.escape(NEWER) + "$"):
                    self.run_pick(selector, lambda change=change, doc=doc: doc.update(change))
                bridge._open.assert_not_called()
                bridge.client.run.assert_not_called()

    def test_the_pick_key_leaves_out_only_the_active_layer(self):
        doc = {"name": "Photo.png", "revision": 3, "width": 20, "height": 10, "activeLayer": 1,
               "hasSelection": True, "selectionBounds": [1, 2, 3, 4]}
        self.assertEqual(pick_key(0, doc), pick_key(0, dict(doc, activeLayer=7)))
        self.assertNotEqual(key_for(0, doc), key_for(0, dict(doc, activeLayer=7)))
        for change in ({"revision": 4}, {"selectionBounds": [1, 2, 3, 5]}, {"width": 21}, {"name": "B"}):
            self.assertNotEqual(pick_key(0, doc), pick_key(0, dict(doc, **change)))
        self.assertNotEqual(pick_key(0, doc), pick_key(1, doc))
        self.assertNotEqual(STALE, PICK_STALE)


if __name__ == "__main__":
    unittest.main()
