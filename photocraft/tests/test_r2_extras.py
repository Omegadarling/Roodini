# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 2, extras: eight small fixes.

(a) Edit references the model cannot use: Run says "Run without references", only a press of it runs without them, and
Enter in the prompt says what to do; the browser page does the same. (b) Enter in the page's megapixel field never
starts a job. (c) Refine mask after a Deselect offers a pick instead of a Refresh that could never read a mask, and no
mask tool reads the picture without a selection. (d) A pick made in the Refine card keeps the card open and says under
its preview what went wrong. (e) + More after an Automatic removal offers a short list of methods, one repair each, and
the choice log keeps those repairs apart. (f) Expand follows a change of the Edit computer. (g) New pictures of one
prompt get names of their own (round 1 made them; a guard). (h) Filter > Plug-ins > Roodini is added once a PhotoCraft
dialog that was open at the start closes.

No live PhotoCraft, engine or network: the in-memory PhotoCraft stand-ins of earlier test modules, withdrawn Tk windows
on the test desktop, and Node for the page's script. The remote engine is a neutral "studio"."""

import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk unavailable") from exc

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_canvas_bar as canvas  # noqa: E402  (the Canvas bar over a mock editor and service)
import test_generate_browser as browser  # noqa: E402  (the page's script under Node)
import test_r1_bridgeio as bridgeio  # noqa: E402  (an in-memory PhotoCraft with tabs and Recent Files)
import test_r1_drafts as drafts  # noqa: E402
import test_r1_results as results  # noqa: E402  (the real Service on an in-memory PhotoCraft)
import test_r1_review_identity as identity  # noqa: E402  (the Refine card with the real document watcher)
from roodini_photocraft import (  # noqa: E402
    canvas_batch,
    canvas_dropdown,
    canvas_results,
    canvas_submit,
    canvas_widgets,
    edit_plan,
    menu,
    repair_fit,
    ui,
)
from roodini_photocraft import canvas_select as select  # noqa: E402
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.edit_plan import AUTO_EDIT  # noqa: E402
from roodini_photocraft.howto import hint  # noqa: E402
from roodini_photocraft.removal_advice import AUTO, TEXTURE_REMOVAL  # noqa: E402
from roodini_photocraft.selection import STALE  # noqa: E402
from roodini_photocraft.service import TEXTURE_LABEL, JobState  # noqa: E402

from roodini.remote_models import FLUX3_KLEIN_ID, IDEOGRAM46_INT8_ID, LAMA_ID, QWEN21_LIGHTNING_ID, ROREM_ID  # noqa: E402

CLOUD = "cloud:openai:gpt-image-2.5-flare"
MISSED = "No object found at that point. Click inside it or describe what to select."


def widgets(parent, kind=None):
    for child in parent.winfo_children():
        if kind is None or isinstance(child, kind):
            yield child
        yield from widgets(child, kind)


def entries(menu_widget):
    """(type, label, state) of every entry of a Tk menu; a line that only says something counts as disabled."""
    rows = []
    for index in range(menu_widget.index("end") + 1):
        kind = menu_widget.type(index)
        if kind == "separator":
            rows.append((kind, "", ""))
        else:
            heads = str(menu_widget.entrycget(index, "activeforeground")) == canvas_widgets.DIM  # canvas_widgets.menu_heading, on Windows
            rows.append((kind, menu_widget.entrycget(index, "label"), "disabled" if heads else str(menu_widget.entrycget(index, "state"))))
    return rows


class CanvasFixture(unittest.TestCase):
    """The real Canvas bar over test_canvas_bar's mock editor and service (a remote computer, "studio")."""

    width, height = 1920, 1080

    def setUp(self):
        self.fixture = canvas.CanvasTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.bar, self.ws, self.service, self.pc = (self.fixture.bar, self.fixture.canvas, self.fixture.service,
                                                    self.fixture.pc)
        self.service.state.cancel_requested = False
        self.fixture.tether.rect.return_value = (0, 0, self.width, self.height)
        self.errors = []
        self.bar.root.report_callback_exception = lambda kind, value, tb: self.errors.append(value)

    def tearDown(self):
        self.assertEqual(self.errors, [])
        del self.bar, self.ws, self.service

    def sync(self):
        self.ws.last_layout = None
        self.ws.sync()

    def toast(self):
        return [w.cget("text") for w in widgets(self.ws.toast.body, tk.Label)] if self.ws.toast else []


# (a) Edit references a model cannot use ---------------------------------------------------------------------------


class EditReferences(CanvasFixture):
    """Two references, an Edit model that cannot use them (Painter) and one that can (Qwen Edit)."""

    def setUp(self):
        super().setUp()
        for target in (patch.object(edit_plan, "offered", return_value=True),  # Automatic leads Edit's menu
                       patch.object(self.bar.settings_view, "generation_options", return_value={})):
            target.start()
            self.addCleanup(target.stop)
        facts = self.bar.refresher.get()
        facts["models"]["fill"] = [("plain", "Painter"), ("qwen", "Qwen Edit")]
        facts["rows"] = [{"id": "plain", "name": "Painter", "max_references": 0},
                         {"id": "qwen", "name": "Qwen Edit", "max_references": 2, "reference_syntax": "Picture N"}]
        picture = self.service.app.paths.config.parent.parent / "reference.png"
        Image.new("RGB", (12, 12), "red").save(picture)
        self.service.references.add_files([picture, picture])
        self.ws.navigate("fill")
        self.ws.drafts["fill"].set("Make the coat blue.")

    def use(self, label):
        self.bar._model_picked(label)
        self.bar._fill_models()
        self.sync()

    def run_button(self):
        return next(b for b in widgets(self.ws.main.body, tk.Button)
                    if b.cget("text").strip() in ("Run edit", "Run without references"))

    def pick_button(self):
        return next(b for b in widgets(self.ws.main.body, tk.Button) if b.cget("text") == "Choose a model that can")

    def skip_line(self):
        """The line beside "Choose a model that can", or None while it is not shown."""
        row = self.pick_button().master
        if not row.winfo_manager():
            return None
        return next(w.cget("text") for w in row.winfo_children() if isinstance(w, tk.Label))

    def menu(self):
        menus = []
        with patch.object(canvas_widgets, "popup", side_effect=lambda _button, built, **_: menus.append(built)):
            self.pick_button().invoke()
        self.assertEqual(len(menus), 1)
        self.addCleanup(menus[0].destroy)
        return menus[0]

    def test_run_says_it_goes_without_them_and_enter_does_not_run(self):
        self.use("Painter")
        run = self.run_button()
        self.assertEqual(run.cget("text").strip(), "Run without references")
        self.assertEqual(str(run["state"]), "normal")
        self.assertEqual(self.skip_line(), "This model can't use your references.")
        self.ws.submit()  # Enter in the prompt
        self.service.start.assert_not_called()
        self.assertEqual(self.toast(), ["This model can't use your references. Press Run without references, "
                                        "or choose a model that can."])
        run.invoke()
        kind, params = self.service.start.call_args.args
        self.assertEqual(kind, "fill")
        self.assertNotIn("useReferences", params)
        self.assertTrue(self.ws.skipped_references)

    def test_automatic_says_automatic(self):
        self.use(AUTO)
        self.assertEqual(self.bar._model(), AUTO_EDIT)
        self.assertEqual(self.run_button().cget("text").strip(), "Run without references")
        self.assertEqual(self.skip_line(), "Automatic can't use your references.")
        self.ws.submit()
        self.service.start.assert_not_called()
        self.assertEqual(self.toast(), ["Automatic can't use your references. Press Run without references, "
                                        "or choose a model that can."])

    def test_a_model_that_can_use_them_runs_with_them(self):
        self.use("Qwen Edit")
        self.assertEqual(self.run_button().cget("text").strip(), "Run edit")
        self.assertIsNone(self.skip_line())
        self.ws.submit()
        self.assertTrue(self.service.start.call_args.args[1]["useReferences"])
        self.assertFalse(self.ws.skipped_references)

    def test_choose_a_model_that_can(self):
        self.use("Painter")
        menu_widget = self.menu()
        self.assertEqual(entries(menu_widget), [("command", "Qwen Edit", "normal"), ("separator", "", ""),
                                                ("command", "Manage models…", "normal")])
        menu_widget.invoke(0)
        self.assertEqual(self.bar.model_choice.get(), "Qwen Edit")
        self.sync()
        self.assertEqual(self.run_button().cget("text").strip(), "Run edit")
        self.assertIsNone(self.skip_line())
        self.service.start.assert_not_called()  # a model choice never runs anything

    def test_a_changed_list_or_no_model_that_can(self):
        self.use("Painter")
        menu_widget = self.menu()
        self.bar._model_ids = {**self.bar._model_ids, "Qwen Edit": "another"}  # a refresh reused the name
        menu_widget.invoke(0)
        self.assertEqual(self.toast(), ["The model list changed. Choose the model again."])
        self.assertEqual(self.bar.model_choice.get(), "Painter")
        self.bar._fill_models()
        self.bar.refresher.get()["rows"][1]["max_references"] = 1  # two attached, and it takes one
        self.assertEqual(entries(self.menu())[0], ("command", "No model here can use references", "disabled"))

    def where_run_is(self):
        """Run's text, and whether it shares the row of the counts and Advanced settings."""
        run = self.run_button()
        settings = next(b for b in widgets(self.ws.main.body, tk.Button)
                        if getattr(b, "tip_text", "") == hint("card.settings"))
        return run.cget("text").strip(), str(run.pack_info()["in"]) == str(settings.master)

    def test_on_a_narrow_card_run_has_a_line_of_its_own_while_it_says_so(self):
        self.fixture.tether.rect.return_value = (0, 0, 420, 880)  # under 800 px: the counts share Run's row
        self.use("Qwen Edit")
        self.assertEqual(self.where_run_is(), ("Run edit", True))
        self.use("Painter")
        self.assertEqual(self.where_run_is(), ("Run without references", False))
        self.use("Qwen Edit")  # back in its row
        self.assertEqual(self.where_run_is(), ("Run edit", True))
        self.fixture.tether.rect.return_value = (0, 0, 1600, 880)
        self.use("Painter")  # a wide card has room for it beside the counts
        self.assertEqual(self.where_run_is(), ("Run without references", True))

    def test_the_card_fits_from_420_px(self):
        self.use("Painter")
        for width in (420, 799, 800):
            self.fixture.tether.rect.return_value = (0, 0, width, 880)
            self.sync()
            with self.subTest(width=width):
                self.assertEqual(self.ws.width, width)
                self.assertEqual(self.skip_line(), "This model can't use your references.")
                self.assertLessEqual(self.ws.main.body.winfo_reqwidth(), width - 14)


class EditMoreAndSubmit(unittest.TestCase):
    """canvas_submit.submit with a mock Canvas, as test_canvas_submit sets it up: + More goes on as its batch went."""

    def setUp(self):
        ws = self.ws = Mock(active=True, pending=False, document_key="doc", selection_key="mask", mode="fill",
                            skipped_references=False)
        bar = ws.bar
        bar.tab.get.return_value = ws._tab.return_value = "fill"
        bar.watcher.snapshot.return_value = {"connected": True, "documentKey": "doc", "selectionKey": "mask",
                                             "selection": [0, 0, 160, 120]}
        bar.go.disabled = False
        bar.refresher.get.return_value = {}
        bar._model.return_value = "plain"
        bar._reference_options.return_value = (0, "")  # the model takes no references
        bar.variation_count.return_value = 1
        bar.settings_view.generation_options.return_value = {}
        self.service = bar.service
        self.service.busy.return_value = False
        self.service.reference_rows.return_value = [{"id": "a"}]
        self.service.layers = [object()]  # + More: a result waits
        self.service._choice_kind = "fill"
        ws.drafts = {"fill": Mock()}
        ws.drafts["fill"].get.return_value = "Add blue trim"
        ws.settings = {"fill": {}}

    def test_more_of_a_batch_that_used_them_is_refused_when_they_can_no_longer_be_used(self):
        canvas_submit.submit(self.ws, skip_references=self.ws.skipped_references)
        self.service.start.assert_not_called()
        self.ws.notice.assert_called_once_with("This model can't use your references. Press Run without "
                                               "references, or choose a model that can.")

    def test_more_of_a_batch_run_without_them_goes_on_without_them(self):
        canvas_submit.submit(self.ws, skip_references=True)
        params = self.service.start.call_args.args[1]
        self.assertNotIn("useReferences", params)
        self.assertTrue(self.ws.skipped_references)

    def test_without_references_nothing_changes(self):
        self.service.reference_rows.return_value = []
        canvas_submit.submit(self.ws)
        self.service.start.assert_called_once()
        self.assertFalse(self.ws.skipped_references)


# (a, b) The browser page -----------------------------------------------------------------------------------------


class BrowserPage(unittest.TestCase):
    """Slices of the page's script under Node, with test_generate_browser's stand-ins for the page."""

    def setUp(self):
        self.html = browser.PAGE.read_text(encoding="utf-8")
        self.script = re.search(r"<script>(.*?)</script>", self.html, re.DOTALL).group(1)

    def part(self, start, end):
        return self.script[self.script.index(start):self.script.index(end)]

    def run_node(self, code):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node is required for JavaScript behavior checks")
        run = subprocess.run([node, "-e", browser.PRELUDE + code + "\n"], check=False, text=True, encoding="utf-8",
                             capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_edit_references_the_model_cannot_use(self):
        code = r"""
let mode="fill", busy=false;
const models=[{id:"plain",max_references:0},{id:"qwen",max_references:2,reference_syntax:"Picture N"},
              {id:"roodini-auto-edit"}];
const TIPS={controls:{}}, said=[];
const AUTO_EDIT="roodini-auto-edit";  // defined near the top of the page, outside the parts taken here
function updateSize(){} function say(t,k){said.push([t,k])}
const get=()=>Promise.resolve([]), post=()=>Promise.resolve([]);
El.prototype.append=El.prototype.appendChild;
El.prototype.replaceChildren=function(...children){this.children=children};
let clicks=0; $("go").click=()=>{clicks++};
""" + self.part("const GO=", "const NO_SEL") + self.part("const referenceLists =", "const referenceDropzone") \
            + self.part('$("prompt").onkeydown', '$("strength").oninput') + r"""
const enter=()=>{let prevented=false;
  $("prompt").onkeydown({key:"Enter",shiftKey:false,preventDefault(){prevented=true}});return prevented};
referenceLists.fill.rows=[{id:"a",name:"a.png"},{id:"b",name:"b.png"}]; referenceLists.fill.ready=true;
$("model").value="plain"; $("go").textContent=GO.fill; drawReferences();
assert.equal($("go").textContent,"Run without references"); assert.equal($("go").disabled,false);
assert.equal($("reference-note").textContent,
  "This model can't use your references. Choose one that can under Model, or press Run without references.");
const what=" Press Run without references, or choose a model that can.";
assert.ok(enter()); assert.equal(clicks,0);
assert.deepEqual(said,[["This model can't use your references."+what,"bad"]]);
$("model").value="roodini-auto-edit"; drawReferences(); said.length=0; enter();
assert.equal(said[0][0],"Automatic can't use your references."+what);
assert.equal(clicks,0);
$("model").value="qwen"; drawReferences();
assert.equal($("go").textContent,GO.fill); assert.equal($("reference-note").textContent,"");
said.length=0; assert.ok(enter()); assert.equal(clicks,1); assert.deepEqual(said,[]);
referenceLists.fill.rows=[]; $("model").value="plain"; drawReferences();   // nothing attached: Enter runs
assert.equal($("go").textContent,GO.fill); enter(); assert.equal(clicks,2);
mode="generate"; $("go").textContent=GO.generate; drawReferences(); assert.equal($("go").textContent,GO.generate);
"""
        self.run_node(code)

    def test_enter_in_the_megapixel_field_never_starts_a_job(self):
        code = browser.GenerateBrowserTests.creation_script(self) + r"""
(async()=>{
let clicks=0, focusCalls=0, prevented=false;
$("go").click=()=>{clicks++}; $("prompt").focus=()=>{focusCalls++};
const enter=()=>$("size-mp").onkeydown({key:"Enter",preventDefault(){prevented=true}});
$("size-mp").value="abc"; enter();
assert.ok(prevented); assert.equal(clicks,0); assert.equal(focusCalls,0); assert.equal(sizes.length,0);
assert.equal($("size-mp").attrs["aria-invalid"],"true");           // the line under it says why
$("size-mp").value="2"; enter();
assert.equal(clicks,0); assert.equal(focusCalls,1);               // on to the prompt, as on the Canvas card
assert.equal(sizes.length,1); assert.equal(sizes[0].megapixels,"2");  // looked up at once
enter(); assert.equal(sizes.length,1);                             // the same size: one look-up
$("size-mp").onkeydown({key:"a",preventDefault(){throw new Error("only Enter is handled")}});
await Promise.resolve(); await Promise.resolve();
assert.deepEqual(posted,[]); assert.equal(clicks,0);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        self.run_node(code)


# (c) Refine mask after a Deselect --------------------------------------------------------------------------------


class DeselectRefineTests(identity.RefineCase):
    """The Refine card with a mask, on the in-memory PhotoCraft behind the real document watcher."""

    def deselect(self):
        self.pc.artist.selection = None
        self.pc.step("Deselect")
        self.refresh()

    def test_with_nothing_changed_it_offers_a_pick_and_reads_nothing(self):
        mark = len(self.pc.log)
        with patch.object(select, "_preview", wraps=select._preview) as preview:
            self.deselect()
            self.refresh()
            preview.assert_not_called()  # not even a quiet look while the artist works in PhotoCraft
        self.assertEqual(self.panel.hint["text"], select.GONE)
        self.assertEqual((self.panel.apply["text"], str(self.panel.apply["state"])), ("Pick an object", "normal"))
        self.panel.submit()  # Pick an object
        self.assertEqual(self.panel.tool, "click")
        self.assertIsNotNone(self.panel.source)
        self.assertIsNone(self.panel.alpha)
        self.assertEqual(self.panel.hint["text"], "Click the object in this preview.")
        self.assertEqual(self.reads_since(mark), [])  # after a Deselect alone the picture read before serves
        self.ws.notice.assert_not_called()

    def test_kept_strokes_wait_and_no_mask_tool_reads_without_a_selection(self):
        self.paint(100, 130)
        self.deselect()
        self.assertEqual(self.panel.hint["text"], identity.WAITING)
        self.assertEqual((self.panel.apply["text"], str(self.panel.apply["state"])), ("Refresh", "disabled"))
        mark = len(self.pc.log)
        with patch.object(select, "_preview", wraps=select._preview) as preview:
            for tool in ("paint", "erase", "add"):  # the card's own brush, eraser and + Point
                with self.subTest(tool=tool):
                    self.ws.notice.reset_mock()
                    self.panel.choose(tool)
                    self.ws.notice.assert_called_once_with(identity.WAITING)
            preview.assert_not_called()
        self.assertEqual(self.reads_since(mark), [])
        self.assertIsNotNone(self.panel.source)  # the preview, the mask and the strokes stay on show
        self.assertIsNotNone(self.panel.alpha)
        self.assertEqual(len(self.panel.strokes), 2)
        self.panel.reset()  # nothing kept any more: the pick is offered
        self.assertEqual(self.panel.hint["text"], select.GONE)
        self.assertEqual(self.panel.apply["text"], "Pick an object")

    def test_a_mask_tool_chosen_without_a_selection_never_ends_in_a_refresh_loop(self):
        self.deselect()
        for _ in range(3):
            self.panel.choose("erase")
            self.panel.submit()
        self.assertEqual(self.panel.tool, "click")
        self.assertIsNotNone(self.panel.source)
        self.assertNotIn(STALE, identity.preview_text(self.panel))
        self.ws.notice.assert_called_with(select.NO_SELECTION_YET)


# (d) A pick made in the Refine card ------------------------------------------------------------------------------


class PickInTheCard(drafts.TkCase):
    """A dot or a box in the Refine card's preview starts Select's job; the card waits for it, open."""

    def setUp(self):
        super().setUp()
        self.pc = {"documentKey": "k", "connected": True, "selection": None}
        view = SimpleNamespace(query=tk.StringVar(self.root, ""), operation="replace",
                               whole=SimpleNamespace(var=tk.BooleanVar(self.root, True), get=lambda: True),
                               depth=tk.IntVar(self.root, 0))
        service = self.service = Mock()
        service.busy.return_value = False
        service.layers = []
        service.selection.key = service.selection.matte_key = "k"
        service.selection.source = Image.new("RGB", (200, 100), "maroon")
        service.selection.matte = None
        self.state = {"state": "idle", "kind": "", "message": ""}
        service.state.snapshot.side_effect = lambda: dict(self.state)
        service.start.side_effect = lambda kind, params: self.state.update(state="running", kind=kind, message="")
        self.bar = SimpleNamespace(service=service, watcher=SimpleNamespace(snapshot=lambda: dict(self.pc)),
                                   select_view_panel=view, fonts=ui.fonts(self.root))
        self.ws = SimpleNamespace(bar=self.bar, width=1600, mode="select", panel=Mock(), notice=Mock(), sync=Mock(),
                                  _pick_tool="click", _selecting=None)
        self.card = SimpleNamespace(ws=self.ws, bar=self.bar, body=tk.Frame(self.root), close=Mock())
        self.card.body.pack()
        run = patch.object(select, "_run", side_effect=lambda card, work, ready: ready(work(), ""))
        run.start()
        self.addCleanup(run.stop)
        self.refresh = select.refine(self.card)
        self.panel = self.ws._refiner
        self.addCleanup(self.card.cleanup)
        self.assertEqual(self.panel.tool, "click")

    def pick(self, x=100, y=40):
        point = SimpleNamespace(x=x, y=y)
        self.panel.press(point)
        self.panel.release(point)
        self.panel.submit()

    def dot(self):
        preview = self.panel.preview
        return next(preview.itemcget(i, "fill") for i in preview.find_all() if preview.type(i) == "oval")

    def test_the_card_stays_while_the_model_looks(self):
        self.pick()
        self.service.start.assert_called_once()
        self.assertEqual(self.service.start.call_args.args[1]["action"], "click")
        self.ws.panel.assert_not_called()
        self.assertTrue(self.panel.picking)
        self.assertEqual(self.panel.hint["text"], select.FINDING)
        self.assertEqual((self.panel.apply["text"], str(self.panel.apply["state"])), ("Select object", "disabled"))
        self.assertEqual(self.panel.apply.why, select.FINDING_WAIT)
        target = self.panel.target
        self.panel.press(SimpleNamespace(x=30, y=30))  # clicks in the preview wait for the outcome
        self.assertEqual(self.panel.target, target)
        self.refresh()  # still looking
        self.assertTrue(self.panel.picking)
        self.card.close.assert_not_called()

    def test_a_miss_stays_under_the_preview_until_the_next_click(self):
        self.pick()
        target = self.panel.target
        self.state.update(state="error", message=MISSED)
        self.refresh()
        self.assertFalse(self.panel.picking)
        self.assertEqual((self.panel.hint["text"], self.panel.hint["fg"]), (MISSED, ui.WARN))
        self.assertEqual(self.panel.target, target)  # the dot stays where it was, in orange
        self.assertEqual(self.dot(), ui.WARN)
        # The same dot would only miss again (0.52): the button waits for the next click, and says why.
        self.assertEqual((self.panel.apply["text"], str(self.panel.apply["state"])), ("Select object", "disabled"))
        self.assertEqual(self.panel.apply.why, MISSED)
        self.ws.panel.assert_not_called()
        self.card.close.assert_not_called()
        self.panel.press(SimpleNamespace(x=120, y=60))
        self.assertEqual((self.panel.hint["text"], self.panel.hint["fg"]), ("Click the object in this preview.",
                                                                            cw.DIM))
        self.assertEqual(self.dot(), cw.MINT)

    def test_a_found_object_closes_the_card_as_before(self):
        self.pick()
        self.state.update(state="done", kind="select", message="Object selected.")
        self.refresh()
        self.card.close.assert_called_once()
        self.refresh()
        self.card.close.assert_called_once()  # on its way out: once

    def test_esc_stops_the_pick_and_keeps_the_dot(self):
        self.pick()
        target = self.panel.target
        self.assertEqual(self.panel.escape(None), "break")
        self.service.cancel.assert_called_once()
        self.card.close.assert_not_called()
        self.state.update(state="cancelled", message="Cancelled - the image was left unchanged.")
        self.refresh()
        self.assertFalse(self.panel.picking)
        self.assertEqual(self.panel.target, target)
        self.assertEqual(self.panel.hint["text"], "Click the object in this preview.")  # the toolbars say Cancelled
        self.assertEqual(self.dot(), cw.MINT)

    def test_describe_from_the_select_bar_still_closes_the_card(self):
        self.bar.select_view_panel.query.set("the red cup")
        bar_card = SimpleNamespace(ws=self.ws, bar=self.bar, body=tk.Frame(self.root), close=Mock())
        select._submit(bar_card, "describe", "k")
        self.assertEqual(self.service.start.call_args.args[1]["action"], "describe")
        self.ws.panel.assert_called_once_with(None)
        self.assertFalse(self.panel.picking)


class PickKeepsTheCardOnTheCanvas(CanvasFixture):
    """The Canvas workspace keeps the Refine card through its own pick's job, and leaves its miss to the card."""

    def open_pick(self):
        ws, service = self.ws, self.service
        ws.navigate("select")
        service.selection_preview.side_effect = None
        service.selection.key = service.selection.matte_key = self.pc["documentKey"]
        service.selection.source = Image.new("RGB", (200, 100), "blue")
        service.selection.matte = Image.new("L", (200, 100), 0)
        self.state = service.state.snapshot.return_value

        def started(kind, _params):
            self.state.update(state="running", kind=kind, message="", fraction=0.1, elapsed=1, text="Looking…",
                              title="Object selection", previewSeq=1, model="")
            service.busy.return_value = True

        service.start.side_effect = started
        run = patch.object(select, "_run", side_effect=lambda card, work, ready: ready(work(), ""))
        run.start()
        self.addCleanup(run.stop)
        ws._pick_tool = "click"
        ws.panel("refine")
        panel = ws._refiner
        self.assertEqual(panel.tool, "click")
        point = SimpleNamespace(x=140, y=80)
        panel.press(point)
        panel.release(point)
        panel.submit()
        return panel

    def test_the_card_stays_through_its_pick_and_shows_the_miss(self):
        panel = self.open_pick()
        self.assertEqual((self.ws.side_key, self.ws.main.name), ("refine", "progress"))
        self.assertIs(self.ws._refiner, panel)
        self.assertTrue(panel.picking)
        self.service.busy.return_value = False
        self.state.update(state="error", message=MISSED, finished=5.0)
        self.sync()
        self.assertIsNone(self.ws.toast, "the miss belongs under the preview, not at the top")
        self.assertIs(self.ws._refiner, panel)
        self.assertEqual(panel.hint["text"], MISSED)
        self.sync()
        self.assertIsNone(self.ws.toast)  # not on the next look either
        self.state.update(state="error", kind="fill", message="The engine stopped.", finished=6.0)
        self.sync()
        # Another job's error still shows: on the line of its tool's card (round 2 #15), not under the preview.
        self.assertEqual(self.ws.told["text"], "The engine stopped.")

    def test_a_found_object_closes_the_card_as_before(self):
        self.open_pick()
        self.service.busy.return_value = False
        self.state.update(state="done", message="Object selected.")
        self.sync()
        self.assertIsNone(self.ws.side)
        self.assertIsNone(self.ws._refiner)
        self.assertIsNone(self.ws.told)

    def test_what_a_pick_has_to_say_is_told_once_the_card_is_gone(self):
        """On Linux and macOS a click is made in this card, and there is no slim bar to say it."""
        said = "Object selected. No smaller part was found there."
        self.open_pick()
        self.service.busy.return_value = False
        self.state.update(state="done", message=said, finished=5.0, serial=7)
        self.sync()
        self.assertEqual((self.ws.side, self.ws.told["text"]), (None, said))


# (e) + More after an Automatic removal ---------------------------------------------------------------------------


class MoreAfterAutomaticRemoval(drafts.TkCase):
    """The results card of an Automatic removal that made RORem, LaMa and Local repairs."""

    METHODS = {TEXTURE_LABEL: TEXTURE_REMOVAL, "RORem": ROREM_ID, "LaMa": LAMA_ID, "FLUX 3 Klein": FLUX3_KLEIN_ID,
               "Ideogram 4.6": IDEOGRAM46_INT8_ID, "GPT Image (OpenAI)": CLOUD}

    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        self.service = Mock()
        self.service.busy.return_value = False
        self.service._choice_kind = "fill"
        self.service.state = JobState(state="done", kind="fill", model="RORem", variation_set=4)
        self.service.layers = []
        for label in ("RORem", "LaMa", "Local"):
            self.add(label)
        self.bar = SimpleNamespace(service=self.service, profile=folder, fonts=ui.fonts(self.root), gui_hidden=False,
                                   go=SimpleNamespace(disabled=True),  # Automatic's advice is paused while results wait
                                   tab=SimpleNamespace(get=lambda: "remove"), remove_scene=AUTO,
                                   _model_ids=dict(self.METHODS), _model=lambda: "default",
                                   call_soon=lambda fn, *args: fn(*args))
        self.ws = SimpleNamespace(bar=self.bar, width=1440, height=900, mode="remove", active=True, pending=False,
                                  panel=Mock(), sync=Mock(), notice=Mock(), submit=Mock(), add_repair=Mock())
        self.card = SimpleNamespace(body=tk.Frame(self.root, bg="#152127"), ws=self.ws, bar=self.bar, close=Mock())
        self.card.body.pack()

    def add(self, label):
        i = len(self.service.layers)
        self.service.layers.append(SimpleNamespace(id=i + 1, origin=SimpleNamespace(width=24, height=24),
                                                   rgba=bytes(24 * 24 * 4), label=label))
        self.service.state.variations.append(f"Object Removal ({i + 1})")

    def review(self):
        review = canvas_results.results(self.card).__self__
        self.addCleanup(review.cleanup)
        return review

    def test_methods_not_among_the_results_come_first_and_lama_never_again(self):
        self.assertEqual(canvas_dropdown.repair_methods(self.bar, self.service.layers),
                         [("FLUX 3 Klein", FLUX3_KLEIN_ID, False), ("Ideogram 4.6", IDEOGRAM46_INT8_ID, False),
                          (TEXTURE_LABEL, TEXTURE_REMOVAL, True), ("RORem", ROREM_ID, True)])

    def test_more_opens_the_method_list(self):
        review = self.review()
        self.assertEqual(review.more["text"], "+ More ▾")
        self.assertEqual(str(review.more["state"]), "normal")
        self.assertEqual(ui.tip_of(review.more), hint("results.method"))
        with patch.object(canvas_dropdown, "more_methods") as methods:
            review.act("more")
        methods.assert_called_once_with(self.ws, review.more)
        self.ws.submit.assert_not_called()

    def test_with_nothing_left_to_offer_it_says_why(self):
        self.bar._model_ids = {"LaMa": LAMA_ID, "GPT Image (OpenAI)": CLOUD}
        review = self.review()
        self.assertEqual(str(review.more["state"]), "disabled")
        self.assertEqual(review.more.why, canvas_dropdown.NO_OTHER_METHOD)
        self.assertEqual((ui.tip_of(review.more), ui.tip_of(review.more).reason),
                         (hint("results.method"), canvas_dropdown.NO_OTHER_METHOD))

    def test_the_menu_adds_one_repair_with_the_method_picked(self):
        button = tk.Button(self.root)
        menus = []
        with patch.object(canvas_widgets, "popup", side_effect=lambda _button, built, **_: menus.append(built)):
            canvas_dropdown.more_methods(self.ws, button)
        menu_widget = menus[0]
        self.addCleanup(menu_widget.destroy)
        self.assertEqual(entries(menu_widget), [
            ("command", "Another try", "normal"), ("separator", "", ""),
            ("command", canvas_dropdown.CHOOSE, "disabled"), ("command", "Medium and large objects (FLUX 3)", "normal"),
            ("command", "Railings, grass and lines (Ideogram 4.6)", "normal"), ("separator", "", ""),
            ("command", "Patch without AI · plain backgrounds, fast  (again)", "normal"),
            ("command", "People and things (RORem)  (again)", "normal")])
        menu_widget.invoke(3)
        self.ws.add_repair.assert_called_once_with(FLUX3_KLEIN_ID)
        self.bar._model_ids["Ideogram 4.6"] = "another"  # a refresh of the method list in between
        menu_widget.invoke(4)
        self.ws.add_repair.assert_called_once()
        self.ws.notice.assert_called_with("The method list changed. Choose a method again.")
        self.service.state.variation_set += 1  # other results by now: the old menu does nothing
        menu_widget.invoke(7)
        self.ws.add_repair.assert_called_once()
        menu_widget.invoke(0)
        self.ws.add_repair.assert_called_once()

    def menu(self):
        """What + More offers now, below the heading that says one can choose oneself."""
        button, menus = tk.Button(self.root), []
        with patch.object(canvas_widgets, "popup", side_effect=lambda _button, built, **_: menus.append(built)):
            canvas_dropdown.more_methods(self.ws, button)
        self.addCleanup(menus[0].destroy)
        said = [text for kind, text, _state in entries(menus[0]) if kind == "command"]
        return said[said.index(canvas_dropdown.CHOOSE) + 1:]

    def test_first_what_is_good_for_it_and_why_the_others_are_not(self):
        """Marek marked a heap of cables, met "Wires and patterns, fast" and got fog; Omar's yard got a second rear end of his own car
        from the patch without AI. Both are offered still: last, and with the reason."""
        lama, patched = "Thin and small things, fast (LaMa)", "Patch without AI · plain backgrounds, fast"
        rorem, painter = "People and things (RORem)", "All-round, fast (DreamShaper 8)"
        self.bar._model_ids = {"LaMa": LAMA_ID, TEXTURE_LABEL: TEXTURE_REMOVAL, "Painter": "dreamshaper-8-inpainting", "RORem": "rorem-sdxl"}
        self.service.layers.clear()
        self.add("RORem")
        large, uneven = f"{lama}  ·  {repair_fit.TOO_LARGE}", f"{patched}  ·  {repair_fit.NOT_PLAIN}"
        for share, thin, plain, wanted in (
                (0.08, False, False, [painter, rorem + "  (again)", large, uneven]),
                (0.08, False, None, [painter, patched, rorem + "  (again)", large]),
                (0.004, False, False, [lama, painter, rorem + "  (again)", uneven]),
                (0.03, True, False, [lama, painter, rorem + "  (again)", uneven])):
            with self.subTest(share=share, thin=thin, plain=plain):
                self.service._removal_share, self.service._removal_thin, self.service._plain_around = share, thin, plain
                self.assertEqual(self.menu(), wanted)
        self.service._removal_share, self.service._removal_thin = 0.08, False
        self.service.layers[0].line = True  # only the thin line under a wide brush was taken out
        self.assertNotIn(large, self.menu())
        offers = [("LaMa", LAMA_ID, False), ("RORem", "rorem-sdxl", True)]
        self.service.layers[0].line = False
        self.assertEqual(canvas_dropdown.next_method(self.service, offers)[1], "rorem-sdxl")

    def test_another_try_takes_the_next_method_by_itself(self):
        """The first line of the menu, for whoever knows none of the names: what rated well for a selection this size and
        made none of the results yet; then one of those again, with another seed; the patch without AI only when there is
        nothing else."""
        rorem, lama, patch_only = ("RORem", ROREM_ID), ("LaMa", LAMA_ID), ("Patch", TEXTURE_REMOVAL)

        def offers(*fresh, again=()):
            return [(label, method, False) for label, method in fresh] + [(label, method, True) for label, method in again]

        for share, offered, wanted in ((0.005, offers(patch_only, lama, again=[rorem]), LAMA_ID),
                                       (0.05, offers(patch_only, lama, again=[rorem]), ROREM_ID),  # too large for LaMa
                                       (0.005, offers(patch_only, again=[rorem]), ROREM_ID),
                                       (0.05, offers(patch_only), TEXTURE_REMOVAL),
                                       (0.05, offers(patch_only, again=[lama]), LAMA_ID),
                                       (0.2, offers(("Qwen", QWEN21_LIGHTNING_ID), again=[rorem, patch_only]), QWEN21_LIGHTNING_ID)):
            with self.subTest([label for label, *_ in offered], share=share):
                self.assertEqual(canvas_dropdown.next_method(SimpleNamespace(_removal_share=share), offered)[1], wanted)
        self.assertEqual(canvas_dropdown.next_method(SimpleNamespace(), offers(patch_only, rorem))[1], ROREM_ID)
        button, menus = tk.Button(self.root), []
        with patch.object(canvas_widgets, "popup", side_effect=lambda _button, built, **_: menus.append(built)):
            canvas_dropdown.more_methods(self.ws, button)
        self.addCleanup(menus[0].destroy)
        menus[0].invoke(0)
        self.ws.add_repair.assert_called_once()
        self.assertIn(self.ws.add_repair.call_args.args[0], (FLUX3_KLEIN_ID, IDEOGRAM46_INT8_ID))

    def test_try_again_under_the_results_tries_at_once(self):
        """Aisha read "Studio computer does not answer. ... Try again" and got the menu, with railings, wheels and bubbles."""
        self.ws.add_repair = lambda method, **more: asked.append((method, more))
        asked, failed = [], {"all_painted": True, "spared": ""}
        review = self.review()
        with patch.object(canvas_dropdown, "more_methods") as menu:
            self.ws.last_repair = self.service.state.variation_set, IDEOGRAM46_INT8_ID, failed
            review.line.local["again"]()  # the one that failed, the same way
            self.ws.last_repair = self.service.state.variation_set - 1, IDEOGRAM46_INT8_ID, failed
            review.line.local["again"]()  # that was under other results: as Another try
            self.bar._model_ids.pop("Ideogram 4.6")
            self.ws.last_repair = self.service.state.variation_set, IDEOGRAM46_INT8_ID, failed
            review.line.local["again"]()  # it is not there any more
            menu.assert_not_called()
        self.assertEqual(asked, [(IDEOGRAM46_INT8_ID, failed), (FLUX3_KLEIN_ID, {}), (FLUX3_KLEIN_ID, {})])
        self.bar._model_ids.clear()
        review.line.local["again"]()
        self.ws.notice.assert_called_with(canvas_dropdown.NO_OTHER_METHOD)

    def test_more_after_an_edit_without_its_references_goes_on_without_them(self):
        self.ws.mode, self.bar.remove_scene, self.bar.go.disabled = "fill", "", False
        self.bar.tab = SimpleNamespace(get=lambda: "fill")
        self.ws.skipped_references = True
        review = self.review()
        self.assertEqual(review.more["text"], "+ More")
        review.act("more")
        self.ws.submit.assert_called_once_with(skip_references=True)


class AddRepair(unittest.TestCase):
    """canvas_submit.add_repair: one repair with the method picked, with Automatic left as the Remove method."""

    def setUp(self):
        ws = self.ws = Mock(active=True, pending=False, document_key="doc", mode="remove")
        bar = self.bar = ws.bar
        bar._model_ids = {"RORem": ROREM_ID, "LaMa": LAMA_ID, TEXTURE_LABEL: TEXTURE_REMOVAL, "GPT Image": CLOUD}
        bar.remove_scene = AUTO
        bar.prefs = {"removalGuide": AUTO, "removal": ""}
        bar.remove_cast.get.return_value = True
        bar.refresher.get.return_value = {"source": "studio"}
        bar.watcher.snapshot.return_value = {"connected": True, "documentKey": "doc", "selection": [1, 2, 30, 40]}
        service = self.service = bar.service
        service.busy.return_value = False
        service.layers = [object(), object(), object()]
        service._choice_kind = "fill"
        service.app_for.return_value.settings.remote_fibo = True  # the remote computer "studio"

    def test_one_repair_with_the_method_and_automatic_stays(self):
        canvas_submit.add_repair(self.ws, ROREM_ID)
        batch = self.service.state.snapshot().get("variationSet")
        self.assertEqual(self.ws.last_repair, (batch, ROREM_ID, {"all_painted": None, "spared": ""}))  # for Try again
        kind, body = self.service.start.call_args.args
        self.assertEqual(kind, "fill")
        self.assertEqual(body, {"variations": 1, "seed": -1, "model": "active", "prompt": "", "remove": True,
                                "negative": "", "removal": ROREM_ID, "cast": True, "engineSource": "studio"})
        self.assertEqual((self.bar.remove_scene, self.bar.prefs), (AUTO, {"removalGuide": AUTO, "removal": ""}))
        self.bar._model_picked.assert_not_called()
        self.bar._scene_picked.assert_not_called()
        self.bar.settings_view.generation_options.assert_not_called()  # a shared computer takes none
        self.ws.sync.assert_called()

    def test_on_this_computers_engine_the_generation_settings_go_along(self):
        self.service.app_for.return_value.settings.remote_fibo = False
        self.bar.settings_view.generation_options.return_value = {"steps": 20}
        canvas_submit.add_repair(self.ws, LAMA_ID)
        body = self.service.start.call_args.args[1]
        self.assertEqual((body["strength"], body["generation_settings"]), (1.0, {"steps": 20}))
        self.bar.settings_view.generation_submitted.assert_called_once()
        self.service.start.reset_mock()
        self.bar.settings_view.generation_options.return_value = None
        canvas_submit.add_repair(self.ws, LAMA_ID)
        self.service.start.assert_not_called()
        self.ws.notice.assert_called_with("Check generation settings before continuing.")
        canvas_submit.add_repair(self.ws, TEXTURE_REMOVAL)  # Local takes no generation settings
        self.assertNotIn("generation_settings", self.service.start.call_args.args[1])

    def test_nothing_starts_where_it_could_not_go_in(self):
        changed = "The document changed. Check the current image and try again."
        listed = "The method list changed. Choose a method again."
        cases = (
            ("busy", lambda: setattr(self.service.busy, "return_value", True), None),
            ("no results", lambda: setattr(self.service, "layers", []), None),
            ("no selection", lambda: self.bar.watcher.snapshot.return_value.pop("selection"), changed),
            ("another picture", lambda: self.bar.watcher.snapshot.return_value.update(documentKey="other"), changed),
            ("a cloud method", lambda: None, listed),
            ("gone from the menu", lambda: self.bar._model_ids.pop("RORem"), listed),
        )
        for name, change, notice in cases:
            with self.subTest(name):
                self.setUp()
                change()
                canvas_submit.add_repair(self.ws, CLOUD if name == "a cloud method" else ROREM_ID)
                self.service.start.assert_not_called()
                if notice:
                    self.ws.notice.assert_called_once_with(notice)
                else:
                    self.ws.notice.assert_not_called()


class AddedByHandIsLogged(results.Rig):
    """The real Service on the in-memory PhotoCraft: a repair + More added with a method the artist picked is not
    credited to Automatic in removal-choices.jsonl."""

    def last_log(self):
        return json.loads((self.profile / "removal-choices.jsonl").read_text(encoding="utf-8").splitlines()[-1])

    def test_a_repair_added_by_hand_is_logged_as_such(self):
        svc, _pc = self.service([results.pixel(3, "Background")])
        self.job(svc, "fill", dict(results.REMOVAL, variations=3))
        self.assertNotIn("by_hand", svc._choice_info)
        svc._choice_info["automatic"] = True  # as an Automatic removal leaves it; this rig's repairs are RORem's
        self.job(svc, "fill", dict(results.REMOVAL, variations=1, removal="lama-big"))  # + More with LaMa
        self.assertEqual([layer.label for layer in svc.layers], ["RORem", "RORem", "RORem", "LaMa"])
        self.assertEqual(svc._choice_info["by_hand"], [3])
        svc.keep("all")
        row = self.last_log()
        self.assertEqual((row["automatic"], row["by_hand"], row["offered"][3]), (True, [3], "LaMa"))

    def test_a_batch_without_added_repairs_logs_none(self):
        svc, _pc = self.service([results.pixel(3, "Background")])
        self.job(svc, "fill", dict(results.REMOVAL, variations=2))
        svc.keep("all")
        self.assertNotIn("by_hand", self.last_log())

    def test_more_edits_are_not_repairs_by_hand(self):
        svc, _pc = self.service([results.pixel(3, "Background")])
        self.job(svc, "fill", results.EDIT)
        self.job(svc, "fill", results.EDIT)  # + More
        self.assertNotIn("by_hand", svc._choice_info)


# (f) Expand follows the Edit computer ----------------------------------------------------------------------------


class ExpandFollowsTheComputer(CanvasFixture):
    """Expand runs through Edit on a shared computer and as a tool of its own on this computer's engine."""

    def setUp(self):
        super().setUp()
        self.bar.refresher.get()["models"]["expand"] = [("local-expand", "Local painter")]
        options = patch.object(self.bar.settings_view, "generation_options", return_value={})
        options.start()
        self.addCleanup(options.stop)
        self.settings = self.service.app.settings  # one computer for every tool: Edit's is Expand's

    def press_expand(self):
        self.service.start.reset_mock()
        self.bar.go.disabled = False
        self.ws.submit(margins=(0, 0, 128, 0))

    def test_a_change_of_the_edit_computer_is_followed(self):
        self.ws.navigate("expand")
        self.assertEqual(self.bar.tab.get(), "fill")
        self.settings.remote_fibo = False  # this computer's own engine now
        self.sync()
        self.assertEqual(self.bar.tab.get(), "expand")
        self.press_expand()
        kind, params = self.service.start.call_args.args
        self.assertEqual((kind, params["right"]), ("expand", 128))
        self.settings.remote_fibo = True  # the remote computer again
        self.sync()
        self.assertEqual(self.bar.tab.get(), "fill")
        self.press_expand()
        kind, params = self.service.start.call_args.args
        self.assertEqual((kind, params["_canvas_request"].margins), ("fill", (0, 0, 128, 0)))

    def test_a_press_before_the_next_look_asks_again(self):
        self.ws.navigate("expand")
        self.settings.remote_fibo = False  # and no look since
        self.press_expand()
        self.service.start.assert_not_called()
        self.assertEqual(self.toast(), ["The computer changed. Press Expand again."])
        self.assertEqual(self.bar.tab.get(), "expand")
        self.press_expand()
        self.assertEqual(self.service.start.call_args.args[0], "expand")

    def test_while_results_wait_the_tool_stays(self):
        self.ws.navigate("expand")
        self.service.layers = [SimpleNamespace(label="Expand")]
        self.service.state.snapshot.return_value.update(state="done", variations=["Expand"], variationSet=1, shown=0)
        self.settings.remote_fibo = False
        self.sync()
        self.assertEqual(self.bar.tab.get(), "fill")


# (g) New pictures of one prompt ----------------------------------------------------------------------------------


class SamePromptNames(bridgeio.BridgeCase):
    def png(self, colour):
        data = io.BytesIO()
        Image.new("RGB", bridgeio.SIZE, colour).save(data, "PNG")
        return data.getvalue()

    def test_three_pictures_of_one_prompt_get_three_names_and_each_is_found(self):
        pc, bridge = self.rig()
        names = []
        for colour in ("red", "green", "blue"):
            image = bridge.new_image_from_pngs([self.png(colour)], "Generate: A fox", None)
            names.append(image.name)
            canvas_batch._active(pc)  # its Recent thumbnails find it: one tab has its name
        self.assertEqual(names, ["Generate A fox.png", "Generate A fox 2.png", "Generate A fox 3.png"])
        self.assertEqual(pc.clashes, [])


# (h) Filter > Plug-ins > Roodini after a dialog at the start ----------------------------------------------------


class MenuAtStart(unittest.TestCase):
    MODAL = "engine.execute: command is unavailable while a modal dialog is open"

    @staticmethod
    def client(*replies):
        """A control client whose plugin.install answers ``replies`` in turn: an error to raise, or None (added)."""
        answers = list(replies)
        client = Mock()

        def run(command, **_):
            if command == "plugin.remove":
                raise ControlError("engine.execute: no such plug-in")
            if command == "plugin.install":
                answer = answers.pop(0) if answers else None
                if answer is not None:
                    raise answer
            return {}

        client.run.side_effect = run
        return client

    @staticmethod
    def installs(client):
        return [c for c in client.run.call_args_list if c.args[0] == "plugin.install"]

    def test_a_dialog_is_not_a_photocraft_without_plug_ins(self):
        with self.assertRaisesRegex(menu.MenuNotReady, "modal dialog"):
            menu.install(self.client(ControlError(self.MODAL)))
        unknown = ControlError("engine.execute: unknown command `plugin.install`")
        self.assertEqual(menu.install(self.client(unknown)), [])
        self.assertEqual(menu.install(self.client(None)), ["Roodini"])

    def test_a_photocraft_that_takes_no_entry_is_not_asked_again_and_again(self):
        """0.25, in its own words: that is for good, not for as long as a dialog is open."""
        refusal = ("engine.execute: automation command `plugin.install` uses ambient filesystem paths and is disabled; "
                   "use capability-scoped document methods")
        self.assertEqual(menu.install(self.client(ControlError(refusal))), [])
        stop, said = Mock(), []
        stop.wait.return_value = False
        self.assertEqual(menu.keep_installing(self.client(ControlError(self.MODAL), ControlError(refusal)), stop,
                                              say=lambda *words: said.append(" ".join(words))), [])
        self.assertEqual((stop.wait.call_count, said[-1]), (2, f"Filter > Plug-ins: {menu.NONE_ADDED}"))

    def test_it_tries_again_until_the_dialog_closes(self):
        client = self.client(ControlError(self.MODAL), ControlError(self.MODAL), None)
        stop = Mock()
        stop.wait.return_value = False
        said = []
        labels = menu.keep_installing(client, stop, say=lambda *words: said.append(" ".join(words)))
        self.assertEqual(labels, ["Roodini"])
        self.assertEqual(len(self.installs(client)), 3)
        self.assertEqual([c.args[0] for c in stop.wait.call_args_list], [2, 3, 5])
        self.assertEqual(said, ["Filter > Plug-ins: not added yet: " + self.MODAL,
                                "Filter > Plug-ins: Roodini (added on try 4)"])

    def test_it_ends_with_the_watch(self):
        stop = threading.Event()
        stop.set()
        client = self.client(None)
        self.assertEqual(menu.keep_installing(client, stop, say=Mock()), [])
        client.run.assert_not_called()
        watcher = menu.Watcher(Mock(), lambda _action: None)
        self.assertFalse(watcher.stopping.is_set())
        watcher.stop()
        self.assertTrue(watcher.stopping.is_set())

    def test_start_up_tries_again_in_the_background(self):
        from roodini_photocraft import __main__ as launch

        client, watcher = Mock(), Mock()
        watcher.stopping = threading.Event()
        called = threading.Event()
        out = io.StringIO()
        with patch.object(menu, "install", side_effect=menu.MenuNotReady(self.MODAL)), \
                patch.object(menu, "keep_installing", side_effect=lambda *_args: called.set()) as retry, \
                contextlib.redirect_stdout(out):
            launch._start_editor_watch(client, watcher, background=False)
            self.assertTrue(called.wait(2))
        retry.assert_called_once_with(client, watcher.stopping)
        watcher.start.assert_called_once_with()
        self.assertIn("Filter > Plug-ins: not added yet: " + self.MODAL + " - trying again in the background",
                      out.getvalue())


if __name__ == "__main__":
    unittest.main()
