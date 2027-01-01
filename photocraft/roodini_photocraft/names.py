# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""One name for each thing (round 4, #29). No Tk here.

The artist reads five words: computer (the machine that runs the work; "the AI engine" only for the program Roodini
installs on this computer), model, result, tool and selection. A model's list name is a few plain words: what it is
good for, and what it is called behind that, "Medium and large objects (FLUX 3)": to most people the name alone says
nothing. The tables below hold both as "name · purpose". The codes in its full name (NVFP4, INT8, GGUF,
BF16, Original…) and the computer it is on stay in its details: the tooltip and the Model details card. Lists of
computers say where each one is: on this computer, in your network, or a cloud service.

Only what is shown changes: a model's full name stays the key of its menu, of saved picks and of every log.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from roodini.local_models import YOURS
from roodini.remote_models import (
    DEV_HERETIC_ID,
    DEV_ID,
    FLUX3_KLEIN_ID,
    H3_IMAGE_ID,
    IDEOGRAM46_BF16_ID,
    IDEOGRAM46_BF16_MAGIC_ID,
    IDEOGRAM46_INT8_ID,
    IDEOGRAM46_INT8_MAGIC_ID,
    LAMA_ID,
    MOSS_ANYPAINT_ID,
    MOSS_IMAGE_ID,
    QWEN21_FULL_ID,
    QWEN21_LIGHTNING_ID,
    ROREM_ID,
    TURBO_HERETIC_ID,
    TURBO_ID,
)

from .removal_advice import TEXTURE_REMOVAL

# Where a computer is, as the computer lists head it.
THIS_COMPUTER = "This computer"
NETWORK = "In your network"
CLOUD = "Cloud services"
PLACES = (THIS_COMPUTER, NETWORK)
LOOPBACK = ("127.0.0.1", "localhost", "::1")

# The words that are never shown for a model in a list: precisions, file formats and encoder versions.
CODES = re.compile(r"\b(?:NVFP4|MXFP4|NF4|FP4|FP8|FP16|FP32|BF16|INT4|INT8|GGUF|Q\d(?:_[0-9A-Z]+)*|SFT|RL"
                   r"|v\d+(?:\.\d+)*|Original|safetensors|e4m3fn)\b", re.IGNORECASE)

_HERETIC = ", fewer refusals"
# Edit (and Expand): what each model is good for.
EDIT = {
    TURBO_ID: "FIBO Turbo · a new or different object, fast",
    TURBO_HERETIC_ID: f"FIBO Turbo{_HERETIC} · a new or different object, fast",
    DEV_ID: "FIBO Dev · finer detail, slow",
    DEV_HERETIC_ID: f"FIBO Dev{_HERETIC} · finer detail, slow",
    QWEN21_LIGHTNING_ID: "Qwen Lightning · color, material or lettering, fast",
    QWEN21_FULL_ID: "Qwen · color, material or lettering, slow",
    FLUX3_KLEIN_ID: "FLUX 3 · repaints the selection",
    H3_IMAGE_ID: "MiniMax H3 · follows instructions, quick",
    MOSS_ANYPAINT_ID: "MOSS AnyPaint · repaints to blend in",
}
# Remove: what each method removes best (removal_table's ratings, tips.METHODS and tips.MODELS).
REMOVE = {
    "default": "LaMa · thin and small things, fast",
    LAMA_ID: "LaMa · thin and small things, fast",
    ROREM_ID: "RORem · people and things",
    FLUX3_KLEIN_ID: "FLUX 3 · medium and large objects",
    QWEN21_LIGHTNING_ID: "Qwen Lightning · hidden shapes such as a wheel",
    IDEOGRAM46_INT8_ID: "Ideogram 4.6 · railings, grass and lines",
    IDEOGRAM46_BF16_ID: "Ideogram 4.6 large · railings, grass and lines",
    H3_IMAGE_ID: "MiniMax H3 · copies from the surroundings, for grass, walls, sky",
    MOSS_ANYPAINT_ID: "MOSS AnyPaint · fills from the surroundings",
    DEV_ID: "FIBO Dev · water and bubbles, slow",
    TEXTURE_REMOVAL: "Patch without AI · plain backgrounds, fast",
}
# Generate: what each model draws best.
GENERATE = {
    FLUX3_KLEIN_ID: "FLUX 3 · up to 4 megapixels",
    QWEN21_LIGHTNING_ID: "Qwen Lightning · fast",
    QWEN21_FULL_ID: "Qwen · slower, more steps",
    H3_IMAGE_ID: "MiniMax H3 · large pictures, quick",
    TURBO_ID: "FIBO Turbo · fast",
    TURBO_HERETIC_ID: f"FIBO Turbo{_HERETIC} · fast",
    DEV_ID: "FIBO Dev · detailed, slow",
    DEV_HERETIC_ID: f"FIBO Dev{_HERETIC} · detailed, slow",
    MOSS_IMAGE_ID: "MOSS Image · whole pictures",
    IDEOGRAM46_INT8_ID: "Ideogram 4.6 · logos, posters and lettering",
    IDEOGRAM46_BF16_ID: "Ideogram 4.6 large · logos, posters and lettering",
    IDEOGRAM46_INT8_MAGIC_ID: "Ideogram 4.6, magic prompt · full layouts from a few words",
    IDEOGRAM46_BF16_MAGIC_ID: "Ideogram 4.6 large, magic prompt · full layouts from a few words",
}
# The models Roodini downloads (models/catalog.json), in every tool. The start card's words (canvas_start.PLAIN)
# name the tools a starter is for; a tool's own list says what it is good at instead.
CATALOG = {
    "sd15-inpainting": "Stable Diffusion 1.5 · small graphics cards, fast",
    "sdxl-base": "SDXL · sharper, needs 8 GB",
    "juggernaut-xl-v9": "Juggernaut XL · photos",
    "flux1-fill-dev-gguf-q4": "FLUX.1 Fill · finest detail, slow",
    "flux1-fill-dev-gguf-q6": "FLUX.1 Fill · finest detail, for 12 GB cards",
    "flux1-fill-dev": "FLUX.1 Fill · finest detail, large",
    "qwen-image-edit-2511-gguf-q4": "Qwen Image Edit · follows instructions",
    "lama-big": "LaMa · thin and small things, fast",
    "mat-places512": "MAT · small objects, fast",
    "rorem-sdxl": "RORem · people and things",
    "flux1-fill-object-removal-lora": "FLUX removal · large selections, slow",
    "realistic-vision-v6-inpainting": "Realistic Vision 6 · photos",
    "dreamshaper-8-inpainting": "DreamShaper 8 · all-round, fast",
    "realvisxl-v5": "RealVisXL 5 · photos, larger and slower",
    # Select's model in two sizes: how they differ (live, round 4: "for 8 GB cards" beside the other said nothing).
    # Short enough to read whole in Manage models' rows, whose second line names Select (live, round 4 follow-up:
    # "…; smaller, for cards u..." was cut there); the setup card says "And for Select, …" above it.
    "wevisone-vl-2b-int8": "WeVisOne-VL · smaller, for cards under 8 GB",
    "wevisone-vl-2b-bf16": "WeVisOne-VL · more exact, for 8 GB cards or more",
}
# What a result or a method is called where the artist reads it, for the labels the logs and ratings keep as they are
# (removal_plan.SHORT, recolor.LABEL, local_text.LABEL, service.TEXTURE_LABEL): the old words "Local" and "repair".
RESULTS = {
    "Local": "Patch without AI",
    "Local background repair": "Patch without AI",
    "Local color": "Color without AI",
    "Local text": "Lettering without AI",
}
# A removal model in Edit's list, where it removes what is selected.
REMOVES_IN_EDIT = {
    LAMA_ID: "LaMa · removes objects, fast",
    ROREM_ID: "RORem · removes people and things",
    IDEOGRAM46_INT8_ID: "Ideogram 4.6 · removes objects",
    IDEOGRAM46_BF16_ID: "Ideogram 4.6 large · removes objects",
}


def _tool(mode: str) -> str:
    if mode in ("generate", "txt2img"):
        return "generate"
    return "remove" if mode == "remove" else "edit"


def result(label: object) -> str:
    """How a result's label (the method or model that made it) is shown: "Local" -> "Patch without AI". Only what is
    shown changes; the label itself stays the key of the logs, the ratings and the keep order."""
    text = label if isinstance(label, str) else ""
    return RESULTS.get(text, text)


def strip_places(name: str, places=()) -> str:
    """``name`` without the computer it is on: "Qwen Image 2.1 Lightning v2 RL · Studio" -> "Qwen Image 2.1
    Lightning v2 RL". Only a known computer's name is taken off, as the name's last part."""
    for place in sorted({p for p in places if isinstance(p, str) and p}, key=len, reverse=True):
        if name.endswith(" · " + place):
            return name[:-len(place) - 3]
    return name


def plain(name: str, places=()) -> str:
    """A name with its codes, its computer and its parenthesised details left out: "FLUX.1 Fill [dev] GGUF Q4_0 (+ T5
    GGUF, CLIP-L, FLUX VAE)" -> "FLUX.1 Fill [dev]". Never empty: a name that is only codes stays as it is. A file of the
    artist's own is called what it is called, whatever its name looks like: "my dog (1) [v2]"."""
    text = strip_places(str(name or ""), places)
    if text.endswith(YOURS):
        return text.rpartition(" (")[0] or text
    text = re.sub(r"\s*\([^)]*\)", "", text).split(" - ")[0]
    text = CODES.sub("", text)
    parts = [" ".join(part.split()) for part in text.split("·")]
    text = " · ".join(part for part in parts if part)
    return text.strip(" ,·") or str(name or "")


def purpose_first(text: str) -> str:
    """"RORem · people and things" as it is shown: "People and things (RORem)". The patch without AI says what it is in its name."""
    name, dot, purpose = text.partition(" · ")
    if not dot or text == REMOVE[TEXTURE_REMOVAL]:
        return text
    return f"{purpose[:1].upper()}{purpose[1:]} ({name})"


def _entry(key: str, tool: str) -> str:
    """The words of a model Roodini knows ("name · purpose"), or ""."""
    table = {"remove": REMOVE, "generate": GENERATE}.get(tool, EDIT)
    return table.get(key) or (REMOVES_IN_EDIT.get(key, "") if tool == "edit" else "") or CATALOG.get(key, "")


def brief(label: str, model_id: object = "", mode: str = "", places=()) -> str:
    """The name alone, where there is no room for more: "RORem", "Patch without AI"."""
    entry = _entry(model_id, _tool(mode)) if isinstance(model_id, str) else ""
    return entry.partition(" · ")[0] or model(label, model_id, mode, places)


def made_by(label: str, mode: str = "") -> str:
    """What is at work, on the card of a run that goes on: "People and things (RORem)" for the label a job has ("RORem", "Local", "LaMa
    (Big-LaMa) · Studio"). One that Roodini has no words for stays as it is."""
    said, tool = result(label), _tool(mode)
    name = plain(said)
    for table in ({"remove": REMOVE, "generate": GENERATE}.get(tool, EDIT), REMOVES_IN_EDIT if tool == "edit" else {}, CATALOG, REMOVE):
        for entry in table.values():
            if entry.partition(" · ")[0] in (said, name, name.removesuffix(" Inpainting")):
                return purpose_first(entry)
    return said


def model(label: str, model_id: object = "", mode: str = "", places=()) -> str:
    """How a model (or removal method) is shown in a tool's list and on its card: a few plain words. ``label`` is its
    full name, the menu's key; ``model_id`` what it runs; ``mode`` the tool (remove, fill, expand, generate)."""
    label = str(label or "")
    key = model_id if isinstance(model_id, str) else ""
    if entry := _entry(key, _tool(mode)):
        return purpose_first(entry)
    if key.startswith("cloud:") or not key:
        return strip_places(label, places)  # a cloud model, Automatic, or a word that is no model
    return plain(label, places)


def menu(labels: dict, mode: str = "", places=()) -> dict[str, str]:
    """{full name: shown name} for one list. Two models that would read the same keep their full names apart (the
    shown name, then the full name in brackets), so a list never offers the same words twice."""
    shown = {label: model(label, key, mode, places) for label, key in labels.items()}
    counts: dict[str, int] = {}
    for text in shown.values():
        counts[text] = counts.get(text, 0) + 1
    return {label: (text if counts[text] == 1 else f"{text} ({strip_places(label, places)})")
            for label, text in shown.items()}


def details(label: str, place: str = "") -> str:
    """The details line of a model: its full name, with its codes, and the computer it is on."""
    label = str(label or "")
    name = strip_places(label, (place,)) if place else label
    return f"Full name: {name}" + (f" · on {place}" if place and name != label else "")


def computers(bar) -> tuple[str, ...]:
    """The names of the computers Roodini knows, as model names end with them. Never asks the network."""
    found = []
    try:
        found.append(bar.computer().name)
    except Exception:  # noqa: BLE001 - a bar without a computer names none
        pass
    try:
        data = bar.service.routes.describe()
        found.extend(str(c.get("name", "")).split(" · ")[-1] for c in data.get("choices") or ())
        found.append(str(data.get("shared") or ""))
    except Exception:  # noqa: BLE001
        pass
    try:
        found.append(bar.service.app.source_label())
    except Exception:  # noqa: BLE001
        pass
    return tuple(dict.fromkeys(name for name in found if isinstance(name, str) and name))


def tool_mode(bar) -> str:
    """The tool whose list the bar shows: remove, fill (Edit and Expand) or generate."""
    try:
        tab = bar.tab.get()
    except Exception:  # noqa: BLE001
        return ""
    return tab if isinstance(tab, str) else ""


def shown_models(bar, mode: str = "") -> dict[str, str]:
    """{full name: shown name} for the bar's current model list (bar._model_ids)."""
    ids = getattr(bar, "_model_ids", None)
    ids = ids if isinstance(ids, dict) else {}
    return menu(ids, mode or tool_mode(bar), computers(bar))


def shown_model(bar, label: str, mode: str = "") -> str:
    """How the bar's model or method ``label`` is shown on a card or button."""
    if not label:
        return label
    names = shown_models(bar, mode)
    if label in names:
        return names[label]
    ids = getattr(bar, "_model_ids", None)
    key = ids.get(label, "") if isinstance(ids, dict) else ""
    return model(label, key, mode or tool_mode(bar), computers(bar))


def shown_brief(bar, label: str, mode: str = "") -> str:
    """The name alone of the bar's model or method ``label``."""
    ids = getattr(bar, "_model_ids", None)
    key = ids.get(label, "") if isinstance(ids, dict) else ""
    return brief(label, key, mode or tool_mode(bar), computers(bar)) if label else label


def place_of(url: object, ssh_alias: object = None, here: bool = False) -> str:
    """Where a computer is: THIS_COMPUTER for Roodini's own engine (``here``) or a ComfyUI on this computer's own
    address, NETWORK for any other address and for one reached through an SSH connection."""
    if here:
        return THIS_COMPUTER
    if isinstance(ssh_alias, str) and ssh_alias:
        return NETWORK
    try:
        host = urlsplit(url).hostname if isinstance(url, str) else None
    except ValueError:
        host = None
    return THIS_COMPUTER if host in LOOPBACK else NETWORK


def inline(name: str) -> str:
    """A computer's name inside a sentence: "this computer" for Roodini's own engine, else the name."""
    return "this computer" if name == THIS_COMPUTER else name
