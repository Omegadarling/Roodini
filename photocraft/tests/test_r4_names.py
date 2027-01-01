# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 4, names: #29 "One name for each thing".

Computer, model, result, tool and selection, one word each wherever the artist reads: the computer that runs the
work is never an engine, a server, a source or a backend ("the AI engine" is only the program Roodini installs on
this computer); results are never choices, variations, repairs or candidates. A model is a few plain words in every
list, "Medium and large objects (FLUX 3)", with its codes (NVFP4, INT8, GGUF…) and its computer in the details. The
computer list says which computers are on and where they are. Stand-in bars and menus, no network."""

import ast
import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

from roodini_photocraft import (  # noqa: E402
    bar,
    canvas_bar,
    canvas_dropdown,
    canvas_engine,
    canvas_results,
    canvas_start,
    canvas_tools,
    engine_link,
    names,
    removal_plan,
)
from roodini_photocraft.service import TEXTURE_LABEL, TEXTURE_REMOVAL  # noqa: E402

from roodini import catalog, local_models  # noqa: E402
from roodini.config import Settings  # noqa: E402
from roodini.remote_models import (  # noqa: E402
    FLUX3_KLEIN_ID,
    IDEOGRAM46_BF16_ID,
    IDEOGRAM46_INT8_ID,
    LAMA_ID,
    QWEN21_LIGHTNING_ID,
    ROREM_ID,
    TURBO_ID,
)
from roodini.sources import SOURCES  # noqa: E402

SRC = ROOT / "photocraft" / "roodini_photocraft"
HERE = "Studio"
# What the review's participants read: full names with codes and the computer behind each.
REMOTE = {
    f"FLUX 3 Image Klein NVFP4 · {HERE}": FLUX3_KLEIN_ID,
    f"LaMa (Big-LaMa) · {HERE}": LAMA_ID,
    f"RORem (SDXL) · {HERE}": ROREM_ID,
    f"Ideogram 4.6 Dev INT8 · {HERE}": IDEOGRAM46_INT8_ID,
    f"Ideogram 4.6 Dev BF16 · {HERE}": IDEOGRAM46_BF16_ID,
    f"Qwen Image 2.1 Lightning v2 RL · {HERE}": QWEN21_LIGHTNING_ID,
    f"FIBO 2.0 Edit Turbo NVFP4 · Original · {HERE}": TURBO_ID,
    TEXTURE_LABEL: TEXTURE_REMOVAL,
}
CODES = re.compile(r"\b(NVFP4|INT8|FP8|BF16|GGUF|Q4_0|Original|Heretic)\b")


class ModelNames(unittest.TestCase):
    """A model in a list is a few plain words; the codes and the computer stay in its details."""

    def test_the_reviews_examples(self):
        shown = names.menu(REMOTE, "remove", (HERE,))
        self.assertEqual(shown[f"FLUX 3 Image Klein NVFP4 · {HERE}"], "Medium and large objects (FLUX 3)")
        self.assertEqual(shown[f"LaMa (Big-LaMa) · {HERE}"], "Thin and small things, fast (LaMa)")
        self.assertEqual(shown[TEXTURE_LABEL], "Patch without AI · plain backgrounds, fast")
        self.assertEqual(names.model(f"FIBO 2.0 Edit Turbo NVFP4 · Original · {HERE}", TURBO_ID, "fill", (HERE,)),
                         "A new or different object, fast (FIBO Turbo)")

    def test_the_purpose_comes_first(self):
        """"RORem? LaMa? An animal and a mattress": five people asked what these names were. What it is for stands before what it is called."""
        for key, mode, shown, short in (("rorem-sdxl", "remove", "People and things (RORem)", "RORem"), ("default", "remove", "Thin and small things, fast (LaMa)", "LaMa"),
                                        (TEXTURE_REMOVAL, "remove", "Patch without AI · plain backgrounds, fast", "Patch without AI"),
                                        ("remote-x", "fill", "My model", "My model"), (None, "remove", "Automatic", "Automatic")):
            label = {"remote-x": "My model", None: "Automatic"}.get(key, "the full name")
            self.assertEqual((names.model(label, key, mode), names.brief(label, key, mode)), (shown, short))

    def test_what_is_at_work_is_said_the_same_way(self):
        """The card of a run knows only the label of the job."""
        for label, mode, shown in (("RORem (SDXL inpainting, erase-trained) - object removal", "remove", "People and things (RORem)"), ("LaMa", "remove", "Thin and small things, fast (LaMa)"),
                                   ("Local", "remove", "Patch without AI · plain backgrounds, fast"), ("DreamShaper 8 Inpainting (SD 1.5)", "fill", "All-round, fast (DreamShaper 8)"),
                                   ("GPT Image (OpenAI)", "fill", "GPT Image (OpenAI)"), ("my dog v2 (SDXL, your file)", "fill", "my dog v2 (SDXL, your file)"), ("", "remove", "")):
            self.assertEqual(names.made_by(label, mode), shown)

    def test_no_list_shows_a_code_or_the_computer(self):
        for mode in ("remove", "fill", "expand", "generate"):
            for label, text in names.menu(REMOTE, mode, (HERE,)).items():
                self.assertNotRegex(text, CODES, (mode, label))
                self.assertNotIn(HERE, text, (mode, label))
        for table in (names.EDIT, names.REMOVE, names.GENERATE, names.CATALOG, names.REMOVES_IN_EDIT):
            for text in table.values():
                self.assertNotRegex(text, CODES)
                self.assertIn(" · ", text)  # a name, then what it is good for

    def test_a_model_without_words_of_its_own_loses_its_codes_and_its_computer(self):
        self.assertEqual(names.plain("Juggernaut XL v9 (RunDiffusion Photo v2, with Fooocus inpaint patch) · Workshop",
                                     ("Workshop",)), "Juggernaut XL")
        self.assertEqual(names.plain("FLUX.1 Fill [dev] GGUF Q4_0 (+ T5 GGUF, CLIP-L, FLUX VAE)"), "FLUX.1 Fill [dev]")
        self.assertEqual(names.model("myCheckpoint FP8 · Workshop", "remote-sdxl-my", "fill", ("Workshop",)),
                         "myCheckpoint")
        self.assertEqual(names.model("NVFP4", "remote-x", "fill"), "NVFP4")  # never empty
        # The models Roodini downloads have words of their own, the same in every tool.
        self.assertEqual(names.model("FLUX.1 Fill [dev] GGUF Q4_0 (+ T5 GGUF, CLIP-L, FLUX VAE)",
                                     "flux1-fill-dev-gguf-q4", "fill"), "Finest detail, slow (FLUX.1 Fill)")
        # Automatic, a cloud model and a word that is no model stay as they are.
        for label, key in (("Automatic", None), ("GPT Image (OpenAI)", "cloud:openai:gpt-image"),
                           ("Choose model…", "")):
            self.assertEqual(names.model(label, key, "fill", (HERE,)), label)

    def test_a_file_of_ones_own_is_called_what_it_is_called(self):
        """In 0.54.2 "my dog (1) [v2]" was "my dog []". Nothing in the name of somebody's file is a code or a detail."""
        for stem in ("my dog (1) [v2]", "photo_v3_fp16", "RealVisXL_V5.0_fp16 (copy)", "GGUF", "a - b", "v2"):
            for family in local_models.FAMILY_NAMES:
                entry = local_models.entry_for(Path(f"{stem}.safetensors"), f"checkpoints/{stem}.safetensors", 1, family,
                                               catalog.load_catalog()[0])
                for label in (entry.name, f"{entry.name} · Workshop"):
                    self.assertEqual(names.model(label, entry.id, "fill", ("Workshop",)), stem)
        two = {f"my dog {n} (SDXL, your file)": f"local-{n}" for n in ("v2", "v3")}
        self.assertEqual(list(names.menu(two, "fill").values()), ["my dog v2", "my dog v3"])
        # Remove's list makes its names shorter before.
        facts = {"models": {"remove": [("lama-big", "LaMa (Big-LaMa)")], "fill": [("a", "my dog (1) (SDXL, your file)"), ("b", "my dog (2) [v2] (SDXL, your file)")]}}
        choices = bar.removal_choices(facts)
        self.assertEqual({key: names.menu(choices, "remove")[label] for label, key in choices.items() if key in "ab"}, {"a": "my dog (1)", "b": "my dog (2) [v2]"})
        self.assertEqual(bar.short_name("my dog (2) [v2] (SDXL, your file)"), "my dog (2) [v2]")

    def test_a_list_never_offers_the_same_words_twice(self):
        pair = {"Checkpoint A FP8 · Workshop": "remote-sdxl-a", "Checkpoint A BF16 · Workshop": "remote-sdxl-b"}
        shown = names.menu(pair, "fill", ("Workshop",))
        self.assertEqual(len(set(shown.values())), 2)
        self.assertTrue(all(text.startswith("Checkpoint A (") for text in shown.values()))
        both = names.menu(REMOTE, "generate", (HERE,))
        self.assertNotEqual(both[f"Ideogram 4.6 Dev INT8 · {HERE}"], both[f"Ideogram 4.6 Dev BF16 · {HERE}"])


def bar_with(ids, tab="remove", choice=""):
    bar = Mock()
    bar._model_ids = dict(ids)
    bar.tab.get.return_value = tab
    bar.model_choice.get.return_value = choice
    bar.computer.return_value = SimpleNamespace(name=HERE)
    bar.service.routes.describe.side_effect = RuntimeError("no routes in this test")
    bar.fonts.body.measure.side_effect = len
    return bar


class ModelLists(unittest.TestCase):
    """The model menu, the model button, the Remove bar and the Model details card show the plain words; picking keeps
    the full name, so saved picks and logs are unchanged."""

    def test_the_model_menu_shows_plain_words_and_picks_the_full_name(self):
        ws = Mock(mode="remove")
        ws.bar = bar = bar_with(REMOTE)
        bar.remove_scene = ""
        menu = Mock()
        with patch.object(canvas_dropdown.tk, "StringVar", side_effect=lambda _menu, value: value):
            canvas_dropdown._models(ws, menu, lambda action: action)
        radios = {c.kwargs["label"]: c.kwargs for c in menu.add_radiobutton.call_args_list}
        self.assertIn("Medium and large objects (FLUX 3)", radios)
        self.assertIn("Patch without AI · plain backgrounds, fast", radios)
        for label in radios:
            self.assertNotIn(HERE, label)
            self.assertNotRegex(label, CODES)
        radios["Medium and large objects (FLUX 3)"]["command"]()
        ws._method.assert_called_once_with(f"FLUX 3 Image Klein NVFP4 · {HERE}")
        self.assertEqual(radios["Medium and large objects (FLUX 3)"]["value"], f"FLUX 3 Image Klein NVFP4 · {HERE}")

    def test_the_model_button_and_the_remove_bar(self):
        label = f"Qwen Image 2.1 Lightning v2 RL · {HERE}"
        bar = bar_with(REMOTE, tab="fill", choice=label)
        self.assertEqual(canvas_tools._method_text(bar, 1000),
                         "Color, material or lettering, fast (Qwen Lightning)   ▾")
        bar = bar_with(REMOTE, tab="remove")
        self.assertEqual(canvas_bar._method_name(bar, f"FLUX 3 Image Klein NVFP4 · {HERE}"), "FLUX 3")
        self.assertEqual(canvas_bar._method_name(bar, TEXTURE_LABEL), "Patch without AI")
        self.assertEqual(canvas_bar._method_name(bar, "Automatic"), "Automatic")

    def test_the_more_menu_after_an_automatic_removal(self):
        offers = [(f"FLUX 3 Image Klein NVFP4 · {HERE}", FLUX3_KLEIN_ID, False), (TEXTURE_LABEL, TEXTURE_REMOVAL, True)]
        shown = names.menu({label: method for label, method, _again in offers}, "remove", (HERE,))
        self.assertEqual(list(shown.values()), ["Medium and large objects (FLUX 3)",
                                                "Patch without AI · plain backgrounds, fast"])
        self.assertEqual(canvas_dropdown.NO_OTHER_METHOD,
                         "No other method can add a result here. Keep or discard these results.")


class DetailsCard(unittest.TestCase):
    """Settings' Model details card (canvas_tools.method) on a real bar: plain words on the buttons, the full name in
    the tooltip."""

    def test_plain_words_on_the_buttons_and_the_full_name_in_the_tooltip(self):
        import tkinter as tk

        if __package__:
            from . import test_canvas_bar as canvas
        else:
            import test_canvas_bar as canvas
        from roodini_photocraft import ui

        fixture = canvas.CanvasTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        bar, ws = fixture.bar, fixture.canvas
        ws.navigate("remove")
        ws.sync()
        ws.panel("method")
        buttons = list(fixture._widgets(ws.side.body, tk.Button))
        texts = [b["text"] for b in buttons]
        self.assertTrue(any(t.startswith(("Patch without AI", "✓ Patch without AI")) for t in texts), texts)
        self.assertFalse(any(TEXTURE_LABEL in t for t in texts), texts)
        patch_button = next(b for b in buttons if "Patch without AI" in b["text"])
        self.assertIn(f"Full name: {TEXTURE_LABEL}", ui.tip_of(patch_button))
        automatic = next(b for b in buttons if b["text"].lstrip("✓ ").startswith("Automatic"))
        self.assertIn("Tries the models", automatic["text"])  # not "Choose from available methods"
        self.assertTrue(canvas_tools.AUTOMATIC_TIP.startswith("Tries the models"))
        del bar, ws, fixture


class ComputerList(unittest.TestCase):
    """The computer menu says where each computer is and whether it is on; Roodini's own engine is "This
    computer"."""

    def setUp(self):
        engine_link._reset()
        self.addCleanup(engine_link._reset)
        self.ws = Mock(mode="fill")
        bar = self.ws.bar
        bar._model.return_value = "local"
        bar.fonts.body.measure.side_effect = len
        self.service = service = bar.service
        service.app.settings.remote_fibo = True
        service.app.settings.fibo_source = "studio"
        service.routes.sources = {
            "studio": SimpleNamespace(url="http://127.0.0.1:8188", ssh_alias=None),
            "laptop": SimpleNamespace(url="http://192.168.1.5:8188", ssh_alias=None),
            "workshop": SimpleNamespace(url="http://127.0.0.1:18188", ssh_alias="workshop"),
        }
        service.routes.describe.return_value = {
            "enabled": False, "shared": "Studio", "routes": dict.fromkeys(canvas_engine.MODES, "shared"),
            "choices": [{"id": "shared", "name": "Shared · Studio", "modes": canvas_engine.MODES},
                        {"id": "studio", "name": "Studio", "modes": canvas_engine.MODES},
                        {"id": "laptop", "name": "Laptop", "modes": canvas_engine.MODES},
                        {"id": "workshop", "name": "Workshop", "modes": canvas_engine.MODES}]}

    def labels(self):
        menu = Mock()
        with patch.object(canvas_engine.tk, "StringVar", side_effect=lambda _menu, value: value):
            canvas_engine.engine_menu(self.ws, menu, lambda action: action)
        return [c.kwargs.get("label") for c in menu.method_calls if c[0] in ("add_command", "add_radiobutton")]

    def test_this_computer_first_then_the_network_each_with_whether_it_is_on(self):
        link = engine_link.link_for("http://192.168.1.5:8188", "Laptop")
        link.seen(True, "", 0.0)
        labels = self.labels()
        here, network = labels.index(names.THIS_COMPUTER), labels.index(names.NETWORK)
        self.assertLess(here, network)
        self.assertEqual(labels[here + 1:network], ["Studio"])
        self.assertEqual(labels[network + 1:network + 3], ["Laptop · on", "Workshop"])
        self.assertNotIn(names.CLOUD, labels)

    def test_the_built_in_comfyui_and_openfills_own_engine_are_on_this_computer(self):
        # The built-in source (roodini.sources.SOURCES) is a ComfyUI on this computer's loopback address.
        (local,) = SOURCES
        self.service.routes.sources[local.id] = SimpleNamespace(url=local.url, ssh_alias=None)
        self.assertEqual(canvas_engine._place(self.service, local.id), names.THIS_COMPUTER)
        self.assertEqual(canvas_engine._place(self.service, "workshop"), names.NETWORK)  # through SSH
        self.service.app.settings.remote_fibo = False
        self.assertEqual(canvas_engine._place(self.service, "managed"), names.THIS_COMPUTER)

    def test_the_menu_heading_names_whose_computer_it_is(self):
        # Live: "Shared computer" and "Remove computer" read as a computer shared with others and as an action.
        labels = self.labels()
        self.assertEqual(labels[0], canvas_engine.EVERY_TOOL)
        self.service.routes.describe.return_value = dict(self.service.routes.describe.return_value, enabled=True,
                                                         routes={m: "studio" for m in canvas_engine.MODES})
        self.ws.mode = "remove"
        with patch.object(canvas_engine, "_routes", return_value=[("Studio", "studio")]):
            self.assertEqual(self.labels()[0], "Computer for Remove")

    def test_a_cloud_model_is_listed_under_cloud_services(self):
        self.ws.bar._model.return_value = "cloud:openai:example"
        labels = self.labels()
        self.assertEqual(labels[labels.index(names.CLOUD) + 1], "OpenAI · runs this tool")

    def test_where_a_computer_is(self):
        self.assertEqual(names.place_of("http://127.0.0.1:8000"), names.THIS_COMPUTER)
        self.assertEqual(names.place_of("http://127.0.0.1:18188", "workshop"), names.NETWORK)  # through SSH
        self.assertEqual(names.place_of("http://studio.local:8188"), names.NETWORK)
        self.assertEqual(names.place_of(None, here=True), names.THIS_COMPUTER)

    def test_roodinis_own_engine_is_this_computer(self):
        service = Mock(engine="ready")
        app = SimpleNamespace(settings=Settings(remote_fibo=False))
        own = engine_link._own(service, app, "edit", {"comfy_ok": True})
        self.assertEqual(own.name, "This computer")
        bar = Mock()
        bar.refresher.get.return_value = {}
        self.assertEqual(canvas_start.no_models_line(bar, own), "Looking for models on this computer…")
        helper = engine_link._own(service, SimpleNamespace(selection_helper=True), "select", {})
        self.assertEqual(helper.name, "This computer")
        self.assertEqual(names.inline(own.name), "this computer")


# The words the review counted ("Ran a count over the strings"): never in what the cards, bars and notices say.
WORDS = re.compile(r"\b(engines?|servers?|backends?|sources?|variations?|repairs?|candidates?|choices)\b", re.I)
AI_ENGINE = re.compile(r"\bAI engine\b", re.I)  # the program Roodini installs: its one name
FILES = ("canvas_*.py", "engine_link.py", "removal_plan.py", "removal_advice.py", "cloud_jobs.py", "generate.py",
         "selection.py", "cast.py")
# Matched or kept on purpose: the GIMP sentences outcome recognises, and the saved key of the patch without AI.
KEYS = {TEXTURE_LABEL}


def shown_strings(path):
    """The strings of ``path`` that can reach the artist: not docstrings, log lines, dictionary keys, comparisons or
    single words (panel names, keys)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skip = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                skip.add(id(first.value))
        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if name in ("info", "warning", "debug", "error", "exception", "Thread", "get", "panel", "startswith"):
                skip.update(id(sub) for sub in ast.walk(node))
        elif isinstance(node, ast.Subscript):
            skip.update(id(sub) for sub in ast.walk(node.slice))
        elif isinstance(node, ast.Compare):
            skip.update(id(sub) for sub in ast.walk(node))
    for node in ast.walk(tree):
        if (isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip
                and " " in node.value.strip() and node.value not in KEYS):
            yield node.lineno, node.value


class OneWordEach(unittest.TestCase):
    def test_the_cards_say_computer_and_result(self):
        found = [f"{path.name}:{line}: {text}"
                 for pattern in FILES for path in sorted(SRC.glob(pattern))
                 for line, text in shown_strings(path) if WORDS.search(AI_ENGINE.sub("", text))]
        self.assertEqual(found, [])

    def test_the_words_that_were_there(self):
        self.assertEqual(canvas_results.STOPPING_REST, "Stopping the other results…")
        self.assertEqual(canvas_engine.ADD_COMPUTER, "Add a computer")
        self.assertNotIn("repair", removal_plan.TIP)
        self.assertNotIn("Local", removal_plan.TIP)
        self.assertEqual(engine_link.OWN, names.THIS_COMPUTER)


if __name__ == "__main__":
    unittest.main()
