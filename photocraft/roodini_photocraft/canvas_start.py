# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What the tools say of something this computer still lacks, and the way to it.

The AI engine and its parts are put here by the setup (setup_run), which has a card of its own (guide_card). Here is what the other cards
and the Computer bar say meanwhile: how large the part is that a tool waits for, when it is here, and a press that has it loaded next
(``awaited``). Where nobody has asked for it, the same place leads to the setup's card. ``part_line`` shows that on the cards of Edit,
Generate and Expand, ``select_offer`` on those of Select, ``way_in`` in the settings. ``no_models_line`` is what a card says where a
tool has no model to choose."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from roodini.setup_plan import PARTS

from . import canvas_cloud, engine_link, ui
from . import canvas_widgets as cw
from . import setup_words as w
from .engine_routes import MODES
from .howto import hint
from .names import CATALOG
from .scale import px

ENGINE = "engine"
MODELS = "models"
PAINTS = {"generate": "txt2img", "txt2img": "txt2img", "expand": "expand"}  # what a tool's own models can do; Edit's: "fill"
PART_MODELS = frozenset(m for models in PARTS.values() for m in models)
MENU = w.MENU  # Settings, the Computer bar's menu, and every button that leads to the setup's card
CLICK = " Click to set it up."
# What the Computer bar's tooltip adds while the setup is under way, by the keys of setup_words.BAR.
CLICK_SETUP = {"getting": " Click the line below to see how far it is.", "paused": " Click the line below to go on.", "stuck": " Click the line below to see why.",
               "needs": " Click to see why."}
# The same for this computer's engine without a model for the tool, and stopped where Roodini does not start it
# (engine_link.NO_MODELS, NOT_RUNNING): the menu's first entry, and what the Computer bar's tooltip adds.
GET_MODEL, CLICK_MODEL = "Get a model…", " Click to get one."
ENGINE_SETTINGS, CLICK_SETTINGS = "AI engine settings…", " Click for its settings."
LOOKING = "Looking for models on {name}…"
NO_MODEL = "No model is installed yet. Get one in Settings > Manage models."
NO_MODEL_HERE = "No model for this tool is installed yet. Get one in Settings > Manage models."
NO_MODEL_THERE = "{name} has no model for this tool. Choose another computer, or add a model on {name}."
# A few plain words per model, in the tools' words; the code names stay in Manage models.
PLAIN = {
    "lama-big": "LaMa · removes objects, fast",
    "mat-places512": "MAT · removes objects, fast",
    "dreamshaper-8-inpainting": "DreamShaper 8 · new pictures, edits and Expand",
    "realistic-vision-v6-inpainting": "Realistic Vision 6 · photos: new pictures, edits and Expand",
    "realvisxl-v5": "RealVisXL 5 · photos, larger and slower: new pictures, edits and Expand",
    # Select's model in its two sizes, each saying how it differs (names.CATALOG, as in Manage models).
    "wevisone-vl-2b-int8": CATALOG["wevisone-vl-2b-int8"],
    "wevisone-vl-2b-bf16": CATALOG["wevisone-vl-2b-bf16"],
}
# On the Select card while its model is missing (``select_offer``).
SELECT_NEEDS = "Select needs its own model to find objects."
SELECT_GET = "Get Select's model"
SELECT_GETTING = "Select's model: {status}. You can keep working."
SELECT_STOPPED = "The download of Select's model stopped."
LOADS_IT = "Roodini downloads it now. The line below “This computer” shows how far it is."  # after Get it under a result (``get_better``)
JUST_CAME = 20.0  # seconds in which a part that has come may still be missing in the toolbars' lists
JOBS = (("txt2img", "new pictures"), ("fill", "edits"), ("expand", "Expand"), ("remove", "removes objects"))


def _usable(row) -> bool:
    return bool(row.get("installed") and row.get("runnable", True) and not row.get("missing_models")
                and not row.get("missing_nodes"))


def _selects(row) -> bool:
    """A model of the Select tool (catalog capability "select"): never runnable, as it never generates."""
    return "select" in (row.get("capabilities") or ())


def _rows(facts) -> list[dict]:
    """The rows of every model of the engine: in Select the facts keep them apart from Select's own
    (bar.Refresher.select_look)."""
    rows = facts.get("engine_rows", facts.get("rows"))
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _with_fit(bar, rows) -> list[dict]:
    """``rows`` with each one's hardware fit on this computer ("unknown" when the graphics card was not read)."""
    from roodini import hardware

    catalog = getattr(bar.service.app, "catalog", ())
    entries = {getattr(e, "id", ""): e for e in catalog} if isinstance(catalog, (list, tuple)) else {}
    hw = getattr(bar.refresher, "hw", None)
    for row in rows:
        entry = entries.get(row.get("id"))
        row.setdefault("family", getattr(entry, "family", "") or None)
        if entry is not None and hw is not None:
            try:
                row["fit"] = hardware.fit(entry, hw).level
            except Exception:  # noqa: BLE001 - an unknown fit never hides a model
                row["fit"] = "unknown"
    return rows


def _own_engine(bar) -> bool:
    """Whether the tool in use runs on Roodini's own engine."""
    service = bar.service
    try:
        return service.app.settings.remote_fibo is False and service.app_for(bar.tab.get()) is service.app
    except Exception:  # noqa: BLE001 - a bar without routes says nothing
        return False


def needs_setup(bar) -> str:
    """What Roodini's own engine still lacks before any tool can work: ENGINE (no ComfyUI), MODELS (an engine and
    not one usable model; in Select, only while its own model is missing too), or "" (set up, or not known yet, or a
    tool on another computer)."""
    if not _own_engine(bar):
        return ""
    facts = bar.refresher.get()
    if not isinstance(facts, dict) or not facts or facts.get("remote") or facts.get("error"):
        return ""
    if facts.get("comfy_ok") is False:
        return ENGINE
    if bar.tab.get() == "select" and facts.get("select_model") is not False:
        return ""
    if (facts.get("comfy_ok") and isinstance(facts.get("rows"), list) and not facts.get("cached")
            and not any(_usable(row) for row in _rows(facts))):
        return MODELS
    return ""


def plain_name(row) -> str:
    """A suggested model in a few plain words: "LaMa · removes objects, fast"."""
    if row.get("id") in PLAIN:
        return PLAIN[row["id"]]
    name = str(row.get("name") or row.get("id") or "")
    name = name.split(" (")[0].split(" - ")[0].strip() or name
    caps = row.get("capabilities") or ()
    jobs = [words for cap, words in JOBS if cap in caps]
    return name + (" · " + ", ".join(jobs) if jobs else "")


def select_choice(bar, facts=None) -> dict | None:
    """The model for Select to offer on this computer, or None when one is installed or on its way, or none suits it:
    by the catalog's hardware fit, the largest that fits the graphics card comfortably (BF16 on 8 GB cards), else the
    smallest that can run (INT8), also when the card could not be read. A partly downloaded one is offered to finish."""
    facts = bar.refresher.get() if facts is None else facts
    rows = [dict(row) for row in _rows(facts) if _selects(row) and not row.get("remote")]
    if not rows or any(row.get("installed") or _coming(row) for row in rows):
        return None
    partial = [row for row in rows if row.get("partial")]
    if partial:
        return partial[0]
    rows = [row for row in _with_fit(bar, rows) if row.get("fit", "unknown") != "too_big"]
    roomy = [row for row in rows if row.get("fit") == "comfortable"]
    if roomy:
        return max(roomy, key=lambda row: int(row.get("bytes") or 0))
    return min(rows, key=lambda row: int(row.get("bytes") or 0)) if rows else None


def _coming(row) -> bool:
    return str(row.get("statusText") or "").startswith(("Downloading", "Waiting"))


def _size(rows) -> str:
    from roodini.catalog import human_size

    return human_size(sum(int(row.get("bytes") or 0) for row in rows))


# What is missing ------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Missing:
    """What a card says of something a tool lacks, and the button that helps ("" for none). ``calm``: it comes, and nobody has to do
    anything for it. Like the Computer bar the line is amber only for what waits for the person."""

    words: str
    button: str = ""
    press: Callable[[], None] | None = None
    about: Any = ""
    calm: bool = False


def open_setup(ws) -> None:
    """The setup's card, for every button and menu that leads to it."""
    from . import guide_card  # it stands on the bars, and they on this module

    guide_card.open_card(ws)


def setup_here(ws):
    """The setup of the AI on this computer. None where every tool works on another one: whoever has chosen that hears nothing of a
    setup here, unless the setup is where it was chosen. None too for a test's stand-in."""
    from . import guide_card  # as above

    setup = guide_card.setup_of(ws) if hasattr(ws, "bar") else None
    if setup is None or not setup.offered:
        return None
    service, wish = ws.bar.service, setup.wish
    here = (wish is not None and wish.made) or any(service.app_for(mode) is service.app for mode in MODES)
    return setup if here else None


def in_menu(ws, computer) -> bool:
    """Whether the Computer bar's menu begins with the way to the setup: for whoever has used it, and where something is missing. An
    artist who has had an engine and models all along finds it in Settings."""
    setup = setup_here(ws)
    if setup is None:
        return False
    return bool(setup.wish and setup.wish.made) or computer.state in (engine_link.NOT_INSTALLED, engine_link.NO_MODELS)


def _to_the_card(ws, words, calm=False) -> Missing:
    return Missing(words, MENU, lambda: open_setup(ws), hint("setup.open"), calm)


def awaited(ws, part) -> Missing | None:
    """A ``part`` of the setup that was asked for and that the tool does not have yet. None: nobody has asked for it, or it is here.
    One that has just come counts as on its way: until the toolbars' next look the tool would not find it."""
    setup = setup_here(ws)
    wish = setup.wish if setup is not None else None
    if wish is None or not wish.made:
        return None
    coming = [m for m in wish.items() if m not in wish.got]
    just = [m for m in PARTS[part] if 0 <= time.time() - wish.got.get(m, 0) < JUST_CAME and m in wish.items()]
    model = next((m for m in PARTS[part] if m in coming or m in just), "")
    if not model:
        return None
    if model in just:
        return Missing(w.LATER[0].format(size=setup.size(part), soon="a moment"), calm=True)
    state, size = engine_link.setting_up(setup), setup.size(part)
    if state in ("paused", "stuck", "needs"):  # when it is here nobody can say now
        words = f"{w.LATER[0].partition('. ')[0].format(size=size)}. {engine_link.SETTING_UP[state]}"
        action, go_on = w.S["paused"].main
        return Missing(words, go_on, lambda: setup.act(action), hint("setup.go_on"), True) if state == "paused" else _to_the_card(ws, words, state != "needs")
    words = w.LATER[0].format(size=size, soon=setup.until(part))
    facts = ws.bar.refresher.get()
    current = facts.get("current") if isinstance(facts, dict) else None
    next_one = wish.first == model or (current or {}).get("model_id") == model or [m for m in coming if m in PART_MODELS] == [model]
    return Missing(words, calm=True) if next_one else Missing(words, w.LATER[1], lambda: setup.act("first", part), hint("setup.first"), True)


def lacks(ws) -> Missing | None:
    """Why Edit, Generate or Expand cannot run on this computer: their part is on its way, or there is no model for them at all. None
    where they can, also with a cloud model, and where there are only cloud models to choose from."""
    if setup_here(ws) is None or not _own_engine(ws.bar) or canvas_cloud.manual(ws.bar._model()):
        return None
    bar = ws.bar
    facts, tab = bar.refresher.get(), bar.tab.get()
    if not isinstance(facts, dict):
        return None
    models = facts.get("models")
    if (models or {}).get(PAINTS.get(tab, "fill")):
        return None  # one that paints is here; the removal models that Edit lists too do not
    found = awaited(ws, "change")
    if found is not None or bar._model_ids:
        return found  # else "Choose a model" is what helps: a paid one, or for Edit a removal model as ever
    if needs_setup(bar) == ENGINE:
        return _to_the_card(ws, engine_link.OWN_SENTENCES[engine_link.NOT_INSTALLED])
    if facts.get("cached") or not isinstance(models, dict) or (tab not in PAINTS and models.get("remove")):
        return None  # not looked for yet, or a removal model that Edit does not list
    return _to_the_card(ws, no_models_line(bar, None).partition(". ")[0] + ".")


def part_line(card, parent, *, wrap, find=lacks, tone="", **pack):
    """A line on a card that is there only while something is missing (``find``): why, and the button that helps. ``wrap()`` is the room
    for both, and ``pack`` names its neighbour (``before``, ``after``), for it is packed when it has something to say. Returns its
    refresh, which answers the words, "" while there is nothing to say."""
    ws, area = card.ws, cw.frame(parent)
    pack = cw.spaced({"fill": "x", **pack})
    area.pack_forget()
    label = cw.label(area, "", small=True)
    label.configure(justify="left")
    shown = {"key": None, "press": None, "words": "", "button": None}

    def refresh():
        found, room = find(ws), wrap()
        key = (found.words, found.button, found.calm, room) if found else None
        if key != shown["key"]:
            shown["key"] = key
            _button(shown, area, found, tone=tone, side="right")
            if found is None:
                area.pack_forget()
                label.configure(text="")
                return ""
            beside = shown["button"].winfo_reqwidth() + px(14) if shown["button"] else 0
            label.configure(text=found.words, wraplength=max(px(120), room - beside), fg=_colour(found))
            if not area.winfo_manager():
                area.pack(**pack)
        shown["press"] = found.press if found else None
        return found.words if found else ""

    return refresh


def _button(shown, parent, found, **pack) -> None:
    """The button of ``found``. It stays the same one while only the words beside it change ("about 12 minutes"): one that is made anew
    under the pointer loses the press that has just begun."""
    words = found.button if found else ""
    if words == shown["words"]:
        return
    if shown["button"] is not None:
        shown["button"].destroy()
    shown.update(words=words, button=cw.button(parent, words, lambda: shown["press"](), **pack) if words else None)
    if words:
        ui.tip(shown["button"], found.about)


def _colour(found) -> str:
    return cw.DIM if found.calm or not found.button else cw.WARN


def way_in(card, parent, *, tone="", **pack):
    """On the cards of the settings, while this computer has no engine or not one model: the way to the setup's card."""
    def find(ws):
        setup = setup_here(ws)
        need = "" if setup is None else needs_setup(ws.bar)
        if not need:
            return None
        state = engine_link.setting_up(setup)
        words = (engine_link.SETTING_UP[state] if state else engine_link.OWN_SENTENCES[engine_link.NOT_INSTALLED] if need == ENGINE
                 else NO_MODEL.partition(". ")[0] + ".")
        return _to_the_card(ws, words, state not in ("", "needs"))

    return part_line(card, parent, wrap=lambda: px(352), find=find, tone=tone, **pack)


def get_better(ws) -> None:
    """Get it was pressed under a result that one more part does better (Service._better_part)."""
    setup = setup_here(ws)
    if setup is not None:
        setup.act("get", "people")
        ws.notice(LOADS_IT, tone="ok")


def select_lacks(ws) -> str:
    """Why nothing can be found in the picture yet, in a sentence, or "": the engine or Select's model is missing. Known for
    Roodini's own engine only."""
    bar = ws.bar
    refresher = getattr(bar, "refresher", None)
    facts = refresher.get() if refresher is not None else None
    if not isinstance(facts, dict) or not _own_engine(bar):
        return ""
    engine = needs_setup(bar) == ENGINE
    if not engine and facts.get("select_model") is not False:
        return ""
    part = awaited(ws, "select")
    if part is not None:
        return part.words
    return engine_link.OWN_SENTENCES[engine_link.NOT_INSTALLED] if engine else SELECT_NEEDS


def select_offer(card, parent, *, small, **pack):
    """What Select still lacks on Roodini's own engine, on the Select card and under the Refine card's preview: its part of
    the setup, with when it is here (``awaited``); the engine, with the way to the setup's card; or its model, with its
    size and one button that gets it (``select_choice``), then how far the download is. Packed only while something is
    missing.

    Returns its refresh, which answers what the line stands for: "setup" or "models" (keys of outcome.ACTIONS), or "".
    ``told``: a pick has just found that the model is missing, which is certain also where the toolbars could not tell.
    ``on`` False hides the line."""
    bar, ws = card.bar, card.ws
    pack = cw.spaced({"fill": "x", **pack})
    area = cw.frame(parent)
    row = cw.frame(area)
    line = cw.label(row, "", small=True)
    line.configure(wraplength=px(262 if small else 380), justify="left")
    beneath = cw.frame(area) if small else row  # where the button stands
    area.pack_forget()
    shown = {"words": "", "button": None, "press": None}
    state = {"key": None, "asked": "", "until": 0.0, "seen": False, "said": "", "told": False, "on": True}

    def press(row):
        setup = setup_here(ws)
        if setup is None:
            ws.panel("models")
            return
        setup.act("get", row["id"])
        state.update(asked=row["id"], until=time.monotonic() + 15, said="")  # until the next looks show the download itself
        refresh(state["told"], state["on"])

    def lacking(facts):
        """(what the line stands for, what it says), or None."""
        if not _own_engine(bar):  # nothing of this is known, or can be got, where Select runs on another computer
            state.update(asked="", seen=False, said="")
            return None
        part, engine = awaited(ws, "select"), needs_setup(bar) == ENGINE
        if engine or (part is not None and facts.get("select_model") is not True):
            found = part or _to_the_card(ws, engine_link.OWN_SENTENCES[engine_link.NOT_INSTALLED])
            state.update(asked="", seen=False, said="")
            return "setup" if engine else "models", found
        if facts.get("select_model") is True:
            state.update(asked="", seen=False, said="")
            return None
        if not state["told"] and facts.get("select_model") is not False:
            return None
        rows = [row for row in _rows(facts) if _selects(row)]
        coming = next((row for row in rows if _coming(row)), None)
        if coming is not None:
            state.update(asked="", seen=True, said="")
            return "models", Missing(SELECT_GETTING.format(status=coming["statusText"]))
        if state["seen"]:
            state.update(seen=False, said=SELECT_STOPPED)
        if state["asked"] and time.monotonic() < state["until"]:
            return "models", Missing(SELECT_GETTING.format(status="Waiting"))
        row = select_choice(bar, facts)
        words = state["said"] or SELECT_NEEDS
        if row is None:  # neither size suits this computer, or none is listed: Manage models shows what there is
            return "models", Missing(words, "Manage models", lambda: ws.panel("models"), hint("do.models"))
        return "models", Missing(words, f"{SELECT_GET} ({_size([row])})", lambda: press(row), hint("select.model"))

    def refresh(told=False, on=True):
        state.update(told=told, on=on)
        refresher = getattr(bar, "refresher", None)
        facts = refresher.get() if refresher is not None else None
        stands, found = (lacking(facts) if on and isinstance(facts, dict) else None) or ("", None)
        key = (found.words, found.button, found.calm) if found else None
        if key != state["key"]:
            state["key"] = key
            _button(shown, beneath, found, side="left" if small else "right", fill="x", expand=small)
            if found:
                line.configure(text=found.words, fg=_colour(found))
                if small:  # an empty frame would keep the height of its last button
                    beneath.pack(fill="x", pady=px((4, 0))) if found.button else beneath.pack_forget()
                if not area.winfo_manager():
                    area.pack(**pack)
            else:
                area.pack_forget()
                line.configure(text="")
        shown["press"] = found.press if found else None
        return stands

    return refresh


def no_models_line(bar, computer) -> str:
    """What the Generate and Edit cards say where the tool has no model to choose (never "waiting" for models that
    are not coming): still looking, none installed here yet, or none on the tool's computer."""
    facts = bar.refresher.get()
    from .names import inline

    name = inline(getattr(computer, "name", "") or "this computer")
    if not facts or facts.get("cached") or ("rows" not in facts and not facts.get("models")):
        return LOOKING.format(name=name)
    if getattr(computer, "remote", False):
        return NO_MODEL_THERE.format(name=name)
    if not any(_usable(row) for row in _rows(facts)):
        return NO_MODEL
    return NO_MODEL_HERE
