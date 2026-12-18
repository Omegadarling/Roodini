# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 4, bar: #28 "Put Expand on the toolbar" (a tool of its own right after Edit) and #30 "Settings that do nothing
should say so" (Avoid, Change amount and the Generation settings greyed with one line where the job leaves them out;
a fixed seed or Avoid text shown on the card).

What reaches a job is checked against App.sampling itself, with catalog entries shaped as remote discovery and the
bundled catalog make them. Withdrawn windows, a stand-in editor, no network."""

import itertools
import sys
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-openfill"), str(ROOT / "photocraft" / "tests")]

import test_canvas_bar as canvas  # noqa: E402
from openfill_photocraft import (  # noqa: E402
    canvas_bar,
    canvas_engine,
    canvas_reach,
    canvas_strip,
    mac_menu,
)
from openfill_photocraft import canvas_widgets as cw  # noqa: E402
from openfill_photocraft import generate as gen  # noqa: E402
from openfill_photocraft.edit_plan import AUTO_EDIT  # noqa: E402

from openfill.app import App  # noqa: E402
from openfill.backend import (  # noqa: E402
    FLUX3_KLEIN_EDIT_TEMPLATE,
    H3_IMAGE_EDIT_TEMPLATE,
    IDEOGRAM46_TEMPLATE,
    MOSS_ANYPAINT_TEMPLATE,
    MOSS_IMAGE_TEMPLATE,
    QWEN21_EDIT_TEMPLATE,
    QWEN21_LIGHTNING_FILE,
)
from openfill.catalog import FileSpec, ModelEntry  # noqa: E402
from openfill.config import Settings  # noqa: E402
from openfill.remote_models import (  # noqa: E402
    DEV_ID,
    FLUX3_KLEIN_ID,
    H3_IMAGE_ID,
    IDEOGRAM46_INT8_ID,
    MOSS_ANYPAINT_ID,
    MOSS_IMAGE_ID,
    QWEN21_LIGHTNING_ID,
    TURBO_ID,
)

event = canvas.event
FILL = ("fill", "edit", "txt2img")


def entry(ident, arch, template, *, unet="", checkpoint="", capabilities=FILL, source="remote"):
    files = tuple(FileSpec(role, "", folder + name) for role, folder, name in
                  (("unet", "diffusion_models/", unet), ("checkpoint", "checkpoints/", checkpoint)) if name)
    return ModelEntry(id=ident, name=ident, tier="edit", capabilities=capabilities, arch=arch, template=template,
                      page="", license_name="", license_url="", gated=False, source_type="", uploader="",
                      min_vram_gb=0, requires_nodes=(), requires_models=(), files=files, source=source)


# As remote discovery names them (remote_models, remote_sdxl) and as the bundled catalog has them (local engine).
REMOTE = {
    TURBO_ID: entry(TURBO_ID, "fibo2", "fibo2_edit", unet="fibo2_edit_turbo_nvfp4.safetensors"),
    DEV_ID: entry(DEV_ID, "fibo2", "fibo2_edit", unet="fibo2_dev_nvfp4.safetensors"),
    QWEN21_LIGHTNING_ID: entry(QWEN21_LIGHTNING_ID, "qwen_image", QWEN21_EDIT_TEMPLATE, unet=QWEN21_LIGHTNING_FILE),
    H3_IMAGE_ID: entry(H3_IMAGE_ID, "h3_image", H3_IMAGE_EDIT_TEMPLATE, unet="h3.safetensors"),
    MOSS_ANYPAINT_ID: entry(MOSS_ANYPAINT_ID, "moss_image", MOSS_ANYPAINT_TEMPLATE, unet="moss.safetensors"),
    FLUX3_KLEIN_ID: entry(FLUX3_KLEIN_ID, "flux3_klein", FLUX3_KLEIN_EDIT_TEMPLATE, unet="flux3.safetensors"),
    "remote-sdxl": entry("remote-sdxl", "sdxl", "sdxl_edit", checkpoint="juggernaut.safetensors"),
    MOSS_IMAGE_ID: entry(MOSS_IMAGE_ID, "moss_image", MOSS_IMAGE_TEMPLATE, unet="moss_sft.safetensors",
                         capabilities=("txt2img",)),
    IDEOGRAM46_INT8_ID: entry(IDEOGRAM46_INT8_ID, "ideogram46", IDEOGRAM46_TEMPLATE, unet="ideogram.safetensors",
                              capabilities=("txt2img",)),
}
LOCAL = {
    "sd15": entry("sd15", "sd15", "sd15_inpaint", checkpoint="sd15.safetensors", source="bundled"),
    "sdxl": entry("sdxl", "sdxl", "sdxl_fooocus", checkpoint="sdxl.safetensors", source="bundled"),
    "flux": entry("flux", "flux", "flux_fill", unet="flux1-fill.safetensors", source="bundled"),
    "qwen": entry("qwen", "qwen_image", "qwen_edit", unet="qwen.safetensors", source="bundled"),
}


def engine(entries, *, remote=True):
    app = SimpleNamespace(catalog=list(entries), settings=Settings(remote_fibo=remote), models_root=None)
    app.sampling = lambda *args: App.sampling(app, *args)
    return app


def stand_in(app, model, tab="fill", ids=()):
    """The few parts of the Bar that canvas_reach reads."""
    return SimpleNamespace(_model=lambda: model, tab=SimpleNamespace(get=lambda: tab),
                           service=SimpleNamespace(app_for=lambda _tool: app),
                           refresher=SimpleNamespace(get=dict), _model_ids={str(i): i for i in ids})


class Reach(unittest.TestCase):
    """What reaches the picture, read from the job's own sampling (the verdicts' tables, verify-settings)."""

    def test_edit_models_picked_by_hand_on_a_shared_computer(self):
        app = engine(REMOTE.values())
        expected = {  # (Avoid, Change amount)
            TURBO_ID: (False, False), DEV_ID: (True, False), QWEN21_LIGHTNING_ID: (False, False),
            H3_IMAGE_ID: (False, False), MOSS_ANYPAINT_ID: (False, False), FLUX3_KLEIN_ID: (False, False),
            "remote-sdxl": (True, True),
        }
        for model, (avoid, amount) in expected.items():
            with self.subTest(model=model):
                found = canvas_reach.reach(stand_in(app, model), "fill")
                self.assertEqual((found.negative, found.strength), (avoid, amount))
                unused = [name for name, used in (("Avoid", avoid), ("Change amount", amount)) if not used]
                self.assertEqual(found.line, canvas_reach.NOT_USED.format(" or ".join(unused)) if unused else "")
        self.assertEqual(canvas_reach.reach(stand_in(app, TURBO_ID), "fill").line,
                         "This model does not use Avoid or Change amount.")

    def test_generate_models(self):
        app = engine(REMOTE.values())
        for model, avoid in {DEV_ID: True, MOSS_IMAGE_ID: True, "remote-sdxl": True, FLUX3_KLEIN_ID: False,
                             QWEN21_LIGHTNING_ID: False, H3_IMAGE_ID: False, IDEOGRAM46_INT8_ID: False}.items():
            with self.subTest(model=model):
                found = canvas_reach.reach(stand_in(app, model, "generate"), "generate")
                self.assertEqual(found.negative, avoid)
                self.assertEqual(found.line, "" if avoid else "This model does not use Avoid.")  # no Change amount

    def test_openfill_s_own_engine(self):
        app = engine(LOCAL.values(), remote=False)
        for model, avoid in {"sd15": True, "sdxl": True, "flux": False, "qwen": True}.items():
            with self.subTest(model=model):
                found = canvas_reach.reach(stand_in(app, model), "fill")
                self.assertEqual((found.negative, found.strength), (avoid, True))

    def test_automatic(self):
        app = engine(REMOTE.values())
        # Edit's Automatic on a computer with FIBO Turbo, Qwen and H3: neither reaches a picture.
        found = canvas_reach.reach(stand_in(app, AUTO_EDIT), "fill")
        self.assertEqual((found.negative, found.strength, found.line), (False, False, canvas_reach.AUTOMATIC_OWN))
        self.assertEqual(found.line, "Automatic uses its own settings. Pick a model to use these.")
        self.assertEqual(canvas_reach.reach(stand_in(app, AUTO_EDIT, "fill"), "expand").line,
                         canvas_reach.AUTOMATIC_OWN)
        # Without FIBO Turbo Automatic runs FIBO Dev, which uses Avoid (and still no Change amount).
        no_turbo = engine(e for e in REMOTE.values() if e.id != TURBO_ID)
        found = canvas_reach.reach(stand_in(no_turbo, AUTO_EDIT), "fill")
        self.assertEqual((found.negative, found.strength), (True, False))
        self.assertEqual(found.line, "Automatic does not use Change amount.")
        self.assertTrue(canvas_reach.reach(stand_in(no_turbo, AUTO_EDIT), "expand").negative)
        # Generate's Automatic: FLUX 3 for a scene and Ideogram for lettering, neither uses Avoid.
        ids = (gen.AUTO, FLUX3_KLEIN_ID, IDEOGRAM46_INT8_ID, QWEN21_LIGHTNING_ID)
        found = canvas_reach.reach(stand_in(app, gen.AUTO, "generate", ids), "generate")
        self.assertEqual((found.negative, found.line), (False, canvas_reach.AUTOMATIC_OWN))

    def test_unknown_sends_everything_as_before(self):
        app = engine(REMOTE.values())
        for bar in (stand_in(app, "cloud:openai:gpt-image"), stand_in(app, "not-on-this-computer"),
                    stand_in(engine([]), AUTO_EDIT), stand_in(SimpleNamespace(catalog=None), DEV_ID)):
            with self.subTest(model=bar._model()):
                self.assertEqual(canvas_reach.reach(bar, "fill"), canvas_reach.Reach())
        broken = stand_in(app, DEV_ID)
        broken.service.app_for = lambda _tool: (_ for _ in ()).throw(RuntimeError("no engine"))
        self.assertEqual(canvas_reach.reach(broken, "fill"), canvas_reach.Reach())

    def test_sent_and_the_line(self):
        values = {"seed": 1234, "negative": "people, text", "strength": 0.48}
        sdxl, turbo = stand_in(engine(REMOTE.values()), "remote-sdxl"), stand_in(engine(REMOTE.values()), TURBO_ID)
        self.assertEqual(canvas_reach.sent(sdxl, "fill", values), values)
        self.assertEqual(canvas_reach.sent(turbo, "fill", values), {"seed": 1234})
        self.assertEqual(values, {"seed": 1234, "negative": "people, text", "strength": 0.48})  # kept on the card
        self.assertEqual(canvas_reach.chosen(sdxl, "fill", values),
                         "Set for every run: Seed 1234 · Avoid: people, text · Change amount 0.48")
        self.assertEqual(canvas_reach.chosen(turbo, "fill", values), "Set for every run: Seed 1234")
        self.assertEqual(canvas_reach.chosen(turbo, "fill", {"negative": "x"}), "")
        self.assertEqual(canvas_reach.chosen(sdxl, "fill", {"seed": -1, "negative": ""}), "")
        long = canvas_reach.chosen(sdxl, "generate", {"negative": "a" * 80})
        self.assertTrue(long.endswith("…") and len(long) < 70, long)


class Rig(unittest.TestCase):
    """The whole Canvas bar with test_canvas_bar's stand-in editor (scale pinned to 100% there)."""

    def setUp(self):
        fixture = self.fixture = canvas.CanvasTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.bar, self.ws, self.service, self.pc = fixture.bar, fixture.canvas, fixture.service, fixture.pc
        self.service.state.cancel_requested = False

    def tearDown(self):
        del self.bar, self.ws, self.service, self.pc, self.fixture

    def widgets(self, parent, kind):
        for child in parent.winfo_children():
            if isinstance(child, kind):
                yield child
            yield from self.widgets(child, kind)

    def labels(self, card):
        """The words on the card: labels that are placed, in frames that are placed, up to the card's body."""
        def shown(widget):
            while widget is not card.body:
                if not widget.winfo_manager():
                    return False
                widget = widget.master
            return True

        return [w.cget("text") for w in self.widgets(card.body, tk.Label) if shown(w)]


class ExpandOnTheToolbar(Rig):
    """#28: Expand is the tool right after Edit, and its button opens the Expand card."""

    def test_order_and_place(self):
        self.ws.sync()
        strip = self.ws.strips["operations"]
        tools = [hit for hit in strip.hits if hit[4] in canvas_bar.TOOL_MODES]
        self.assertEqual([hit[4] for hit in tools], ["generate", "select", "fill", "expand", "remove"])
        fill, expand = tools[2], tools[3]
        self.assertEqual(expand[0], fill[0] + fill[2] + 2)   # right after Edit, the same gap as between the others
        for left, right in itertools.pairwise(tools):
            self.assertLess(left[0] + left[2], right[0])     # none overlaps the next
        self.assertLessEqual(tools[-1][0] + tools[-1][2], 663)  # all before the line at the bar's right
        self.assertEqual(list(mac_menu.TOOLS), ["generate", "select", "fill", "expand", "remove"])

    def test_the_compact_row_keeps_the_order(self):
        self.bar.prefs["canvasCompact"] = True
        self.ws.sync()
        strip = self.ws.strips["operations"]
        self.assertLess(strip.dw, canvas_strip.SIZES["operations"][0])
        tools = [hit for hit in strip.hits if hit[4] in canvas_bar.TOOL_MODES]
        self.assertEqual([hit[4] for hit in tools], ["generate", "select", "fill", "expand", "remove"])
        layout = next(hit for hit in strip.hits if hit[4] == "layout")
        self.assertLess(tools[-1][0] + tools[-1][2], layout[0])

    def test_the_button_opens_the_expand_card(self):
        self.ws.sync()
        strip = self.ws.strips["operations"]
        x, y, w, h, *_ = next(hit for hit in strip.hits if hit[4] == "expand")
        strip._down(event(x + w // 2, y + h // 2))
        strip._up(event(x + w // 2, y + h // 2))
        self.assertEqual(self.ws.mode, "expand")
        self.assertEqual(self.ws.main.name, "expand")
        self.assertIn("Expand canvas", self.labels(self.ws.main))
        self.assertEqual(self.bar.prefs["canvasTool"], "expand")


AUTOMATIC = canvas_reach.Reach(False, False, canvas_reach.AUTOMATIC_OWN)
IGNORES_AVOID = canvas_reach.Reach(False, True, "This model does not use Avoid.")


class SettingsThatDoNothing(Rig):
    """#30 on the cards: the settings card greys what the model leaves out and says why; the job does not get it."""

    def open_settings(self, mode, reach):
        self.ws.navigate(mode)
        with patch.object(canvas_reach, "reach", return_value=reach):
            self.ws.panel("advanced")
        return self.ws.side

    def test_automatic_greys_avoid_and_change_amount_with_one_line(self):
        card = self.open_settings("fill", AUTOMATIC)
        self.assertIn(canvas_reach.AUTOMATIC_OWN, self.labels(card))
        self.assertEqual(str(card.avoid_field.cget("state")), "disabled")
        self.assertEqual([str(c.cget("state")) for c in card.amount_controls], ["disabled", "disabled"])
        # Live: the slider's value stayed bright white while the slider was off; now it is greyed too.
        self.assertEqual(str(card.amount_controls[1].cget("fg")), cw.DISABLED)
        self.assertEqual(card.avoid_field.why, canvas_reach.AUTOMATIC_OWN)
        # Live: a click on the empty Avoid box lands on its example text, which said nothing; now it does.
        field = card.avoid_field
        hint = field.placeholder
        hint.winfo_id()
        with patch.object(field._root(), "after_idle") as later, \
                patch.object(field, "winfo_width", return_value=300), patch.object(field, "winfo_height", return_value=30):
            hint.event_generate("<ButtonPress-1>", x=3, y=3)
            hint.event_generate("<ButtonRelease-1>", x=3, y=3)
        later.assert_called_once()
        self.assertEqual(later.call_args.args[1], canvas_reach.AUTOMATIC_OWN)
        seed = next(self.widgets(card.body, tk.Entry))
        self.assertEqual(str(seed.cget("state")), "normal")  # the seed reaches Automatic: it stays
        # A model that uses them: on again, without the line.
        with patch.object(canvas_reach, "reach", return_value=canvas_reach.Reach()):
            card.refresh()
        self.assertNotIn(canvas_reach.AUTOMATIC_OWN, self.labels(card))
        self.assertEqual(str(card.avoid_field.cget("state")), "normal")
        self.assertEqual([str(c.cget("state")) for c in card.amount_controls], ["normal", "normal"])
        self.assertEqual(str(card.amount_controls[1].cget("fg")), cw.TEXT)

    def test_a_model_that_ignores_avoid(self):
        card = self.open_settings("generate", IGNORES_AVOID)
        self.assertIn("This model does not use Avoid.", self.labels(card))
        self.assertEqual(str(card.avoid_field.cget("state")), "disabled")
        self.assertEqual(card.amount_controls, [])  # Generate has no Change amount

    def test_the_job_gets_only_what_reaches_it(self):
        ws = self.ws
        ws.navigate("fill")
        ws.drafts["fill"].set("Make the coat blue")
        ws.settings["fill"] = {"seed": 7, "negative": "people", "strength": 0.5}
        self.bar.go.disabled = False
        with patch.object(canvas_reach, "reach", return_value=AUTOMATIC):
            ws.submit()
        kind, body = self.service.start.call_args.args
        self.assertEqual((kind, body["seed"], body["negative"]), ("fill", 7, ""))
        self.assertNotIn("strength", body)
        self.assertEqual(ws.settings["fill"], {"seed": 7, "negative": "people", "strength": 0.5})  # kept on the card
        self.service.start.reset_mock()
        with patch.object(canvas_reach, "reach", return_value=canvas_reach.Reach()):
            ws.submit()
        _kind, body = self.service.start.call_args.args
        self.assertEqual((body["seed"], body["negative"], body["strength"]), (7, "people", 0.5))


class SeedOnTheCard(Rig):
    """#30: a fixed seed or Avoid text is said on the tool's card, with Reset."""

    def line(self, card):
        return card.settings_line.words.cget("text"), bool(card.settings_line.frame.winfo_manager())

    def test_edit_generate_and_expand_cards_show_it(self):
        for mode in ("fill", "generate", "expand"):
            with self.subTest(mode=mode):
                self.ws.navigate(mode)
                self.ws.sync()
                self.assertEqual(self.line(self.ws.main), ("", False))
                self.ws.settings[mode].update(seed=1234, negative="people")
                self.ws.sync()
                self.assertEqual(self.line(self.ws.main), ("Set for every run: Seed 1234 · Avoid: people", True))

    def test_avoid_the_model_leaves_out_is_not_said(self):
        self.ws.navigate("fill")
        self.ws.settings["fill"].update(seed=1234, negative="people", strength=0.5)
        with patch.object(canvas_reach, "reach", return_value=AUTOMATIC):
            self.ws.sync()
        self.assertEqual(self.line(self.ws.main), ("Set for every run: Seed 1234", True))

    def test_reset_clears_and_closes_the_settings_card(self):
        ws = self.ws
        ws.navigate("generate")
        ws.settings["generate"].update(seed=42)
        ws.panel("advanced")
        self.assertEqual(ws.side_key, "advanced")
        ws.sync()
        ws.main.settings_line.reset.invoke()
        self.assertEqual(ws.settings["generate"], {})
        self.assertIsNone(ws.side)
        self.assertEqual(self.line(ws.main), ("", False))
        ws.drafts["generate"].set("A flowering tree")
        self.bar.go.disabled = False
        ws.submit()
        _kind, body = self.service.start.call_args.args
        self.assertEqual((body["seed"], body["negative"]), (-1, ""))


class GenerationCard(Rig):
    """#30 in Settings > Generation: which runs it reaches, and Auto-feather greyed where nothing uses it."""

    def test_shared_computer_says_who_uses_it(self):
        self.ws.panel("generation")
        texts = self.labels(self.ws.side)
        self.assertIn(canvas_engine.GENERATION_SHARED, texts)
        self.assertIn(canvas_engine.FIBO_ONLY, texts)
        feather = next(b for b in self.widgets(self.ws.side.body, tk.Checkbutton)
                       if b.cget("text") == "Auto-feather selection")
        self.assertEqual(str(feather.cget("state")), "normal")

    def test_own_engine_greys_auto_feather(self):
        self.service.app.settings = Settings(remote_fibo=False, active_model="test")
        self.ws.panel("generation")
        texts = self.labels(self.ws.side)
        self.assertIn(canvas_engine.FEATHER_UNUSED, texts)
        self.assertNotIn(canvas_engine.GENERATION_SHARED, texts)
        feather = next(b for b in self.widgets(self.ws.side.body, tk.Checkbutton)
                       if b.cget("text") == "Auto-feather selection")
        self.assertEqual(str(feather.cget("state")), "disabled")
        area = next(s for s in self.widgets(self.ws.side.body, tk.Scale))
        self.assertEqual(str(area.cget("state")), "disabled")
        # Live: Feather area's value stayed bright and its tooltip did not say why; now both do.
        self.assertEqual(str(area.cget("fg")), cw.DISABLED)
        self.assertEqual(area.why, canvas_engine.FEATHER_UNUSED)


if __name__ == "__main__":
    unittest.main()
