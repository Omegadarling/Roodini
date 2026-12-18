# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""A first start that leads somewhere (round 4, #27).

On a computer without OpenFill's AI engine, or with an engine and no model at all, the Local setup card
(canvas_engine.local_engine) opens by itself once: it says that OpenFill needs an AI engine, that it is free and runs
on this computer, and once the engine is there it offers one or two models that suit this computer with one button
(``block``), picked by catalog.recommended with this computer's graphics card (hardware.fit). The Models card shows the
same block while nothing is installed. ``no_models_line`` replaces "Waiting for models" where none are coming.
"""

from __future__ import annotations

import threading

from . import canvas_widgets as cw
from .names import CATALOG
from .scale import px

ENGINE = "engine"
MODELS = "models"
OFFERED = "setupOffered"  # bar.json: the needs whose card has opened by itself once (``offer``)
TITLE = "Set up OpenFill"
HEADLINE = "OpenFill needs an AI engine. It is free and runs on this computer."
DOWNLOAD = "Download the AI engine"
EXISTING = "I already have ComfyUI"
MENU = "Set up the AI engine…"  # the Computer bar's menu while this computer has none
CLICK = " Click to set it up."
# The same for this computer's engine without a model for the tool, and stopped where OpenFill does not start it
# (engine_link.NO_MODELS, NOT_RUNNING): the menu's first entry, and what the Computer bar's tooltip adds.
GET_MODEL, CLICK_MODEL = "Get a model…", " Click to get one."
ENGINE_SETTINGS, CLICK_SETTINGS = "AI engine settings…", " Click for its settings."
THEN_MODELS = "Then OpenFill suggests one or two models that suit this computer."
MODELS_HEADLINE = "Start here: {what} that suit this computer."
READY_LINE = "The models are installed. Make a selection in your picture, then choose Remove or Edit."
GETTING = "Downloading. You can keep working, and this card shows how far it is."
NOT_STARTED = "Could not start the download. Check Manage models and try again."
LOOKING = "Looking for models on {name}…"
NO_MODEL = "No model is installed yet. Get one in Settings > Manage models."
NO_MODEL_HERE = "No model for this tool is installed yet. Get one in Settings > Manage models."
NO_MODEL_THERE = "{name} has no model for this tool. Choose another computer, or add a model on {name}."
LIMIT = 2
# A few plain words per suggested model, in the tools' words; the code names stay in Manage models.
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
# Select's model, offered after the starters and once they are in (``select_choice``).
SELECT_OFFER = "And for Select, which finds objects for you:"
JOBS = (("txt2img", "new pictures"), ("fill", "edits"), ("expand", "Expand"), ("remove", "removes objects"))


def _usable(row) -> bool:
    return bool(row.get("installed") and row.get("runnable", True) and not row.get("missing_models")
                and not row.get("missing_nodes"))


def _selects(row) -> bool:
    """A model of the Select tool (catalog capability "select"): never runnable, as it never generates."""
    return "select" in (row.get("capabilities") or ())


def _got(row) -> bool:
    """An asked-for model that is there and can be used: a tool's model, or Select's."""
    return _usable(row) or bool(_selects(row) and row.get("installed"))


def _with_fit(bar, rows) -> list[dict]:
    """``rows`` with each one's hardware fit on this computer ("unknown" when the graphics card was not read)."""
    from openfill import hardware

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


def needs_setup(bar) -> str:
    """What OpenFill's own engine still lacks before any tool can work: ENGINE (no ComfyUI), MODELS (an engine and
    not one usable model), or "" (set up, or not known yet, or a tool on another computer)."""
    service = bar.service
    try:
        if service.app.settings.remote_fibo is not False:
            return ""
        tab = bar.tab.get()
        if tab == "select" or service.app_for(tab) is not service.app:
            return ""
    except Exception:  # noqa: BLE001 - a bar without routes says nothing
        return ""
    facts = bar.refresher.get()
    if not isinstance(facts, dict) or not facts or facts.get("remote") or facts.get("error"):
        return ""
    if facts.get("comfy_ok") is False:
        return ENGINE
    rows = facts.get("rows")
    if (facts.get("comfy_ok") and isinstance(rows, list) and not facts.get("cached")
            and not any(_usable(row) for row in rows)):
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


def starters(bar, facts=None) -> list[dict]:
    """Up to LIMIT models to start with on this computer, best first (catalog.recommended): LaMa and DreamShaper 8
    unless this computer's graphics card or free disk space rule one out."""
    from openfill import catalog as cat

    facts = bar.refresher.get() if facts is None else facts
    rows = [dict(row) for row in (facts.get("rows") or []) if isinstance(row, dict) and not row.get("remote")]
    return cat.recommended(_with_fit(bar, rows), limit=LIMIT)


def select_choice(bar, facts=None) -> dict | None:
    """The model for Select to offer on this computer, or None when one is installed or on its way, or none suits it:
    by the catalog's hardware fit, the largest that fits the graphics card comfortably (BF16 on 8 GB cards), else the
    smallest that can run (INT8), also when the card could not be read. A partly downloaded one is offered to finish."""
    facts = bar.refresher.get() if facts is None else facts
    rows = [dict(row) for row in (facts.get("rows") or [])
            if isinstance(row, dict) and _selects(row) and not row.get("remote")]
    if not rows or any(row.get("installed") or str(row.get("statusText") or "").startswith(("Downloading", "Waiting"))
                       for row in rows):
        return None
    partial = [row for row in rows if row.get("partial")]
    if partial:
        return partial[0]
    rows = [row for row in _with_fit(bar, rows) if row.get("fit", "unknown") != "too_big"]
    roomy = [row for row in rows if row.get("fit") == "comfortable"]
    if roomy:
        return max(roomy, key=lambda row: int(row.get("bytes") or 0))
    return min(rows, key=lambda row: int(row.get("bytes") or 0)) if rows else None


def _size(rows) -> str:
    from openfill.catalog import human_size

    return human_size(sum(int(row.get("bytes") or 0) for row in rows))


def get(bar, ids, done) -> None:
    """Download the suggested models, each with the extra parts it needs, off the Tk thread: one press for all.
    ``done(text)`` runs on the Tk thread with "" when every request went in, else why not."""
    app = bar.service.app

    def work():
        from openfill.backend import ModelMissing

        why = ""
        for model_id in ids:
            try:
                app.queue_node_install(model_id)  # nothing when its parts are there
                app.queue_download(model_id)
            except ModelMissing as err:  # disk space, a Hugging Face login: the app's own plain sentence
                why = why or str(err)
            except Exception:  # noqa: BLE001 - never echo server details
                why = why or NOT_STARTED
        bar.refresher.wake.set()
        bar.call_soon(done, why)

    threading.Thread(target=work, name="OpenFill first models", daemon=True).start()


def block(card, parent):
    """The start-here block: on OpenFill's own engine with no usable model, the suggested models in plain words and
    one button that gets them all; then how far the downloads are, and that it is done. After the suggested models,
    and once they are in, the model for Select (``select_choice``) with its size and a button of its own. Returns its
    refresh."""
    bar = card.bar
    area = cw.frame(parent)
    state = {"key": None, "asked": (), "said": ""}

    def press(rows):
        if bar.service.busy():
            state["said"] = "Wait for the current operation to finish, then try again."
            state["key"] = None
            refresh()
            return
        state["asked"] = tuple(row["id"] for row in rows)
        state["said"] = GETTING

        def done(why):
            if why:
                state["said"], state["asked"] = why, ()
            state["key"] = None
            if area.winfo_exists():
                refresh()

        get(bar, state["asked"], done)
        state["key"] = None
        refresh()

    def refresh():
        facts = bar.refresher.get()
        need = needs_setup(bar)
        rows = {row.get("id"): row for row in facts.get("rows") or [] if isinstance(row, dict)}
        asked = [rows[i] for i in state["asked"] if i in rows]
        pick = select_choice(bar, facts)
        extra = (pick["id"],) if pick else ()
        if asked and not all(_got(row) for row in asked):
            shown = ("getting", tuple((row.get("id"), row.get("statusText", "")) for row in asked), state["said"])
        elif asked and need != MODELS:
            shown = ("ready", extra)
        elif need == MODELS:
            shown = ("offer", tuple(row["id"] for row in starters(bar, facts)), state["said"], extra)
        else:
            shown = ()
        if shown == state["key"]:
            return
        state["key"] = shown
        for child in area.winfo_children():
            child.destroy()
        if not shown:
            return
        wrap = px(352)
        offered_select = [rows[i] for i in shown[-1] if i in rows] if shown[0] in ("ready", "offer") else []

        def select_line(words):
            # Select's model after the starters, with its size: its own button, so the starters stay one press.
            for row in offered_select:
                cw.label(cw.frame(area, pady=(4, 2)), SELECT_OFFER, color=cw.DIM,
                         small=True).configure(wraplength=wrap, justify="left")
                line = cw.frame(area, pady=1)
                cw.label(line, plain_name(row)).configure(wraplength=px(270), justify="left")
                cw.label(line, row.get("size") or "", color=cw.DIM, small=True, side="right")
                cw.button(cw.frame(area, pady=(4, 4)), f"{words} ({_size([row])})", lambda r=row: press([r]),
                          tone="flat", fill="x", expand=True)

        if shown[0] == "ready":
            cw.label(cw.frame(area, pady=(0, 6)), READY_LINE, color=cw.MINT).configure(wraplength=wrap, justify="left")
            select_line("Get it")
            cw.line(area)
            return
        if shown[0] == "getting":
            for row in asked:
                line = cw.frame(area, pady=2)
                cw.label(line, plain_name(row)).configure(wraplength=px(250), justify="left")
                cw.label(line, row.get("statusText") or "Waiting", color=cw.DIM, small=True, side="right")
            cw.label(cw.frame(area, pady=(4, 6)), state["said"] or GETTING, color=cw.DIM,
                     small=True).configure(wraplength=wrap, justify="left")
            cw.line(area)
            return
        offered = [rows[i] for i in shown[1] if i in rows]
        if not offered:
            select_line("Get it")
            if offered_select:
                cw.line(area)
            return  # nothing else in the list suits this computer: Manage models shows all of it
        what = "two free models" if len(offered) == 2 else "a free model" if len(offered) == 1 else "free models"
        cw.label(cw.frame(area, pady=(0, 4)), MODELS_HEADLINE.format(what=what),
                 bold=True).configure(wraplength=wrap, justify="left")
        for row in offered:
            line = cw.frame(area, pady=1)
            cw.label(line, plain_name(row)).configure(wraplength=px(270), justify="left")
            cw.label(line, row.get("size") or "", color=cw.DIM, small=True, side="right")
        words = "Get both" if len(offered) == 2 else "Get it" if len(offered) == 1 else "Get them"
        cw.button(cw.frame(area, pady=(6, 4)), f"{words} ({_size(offered)})", lambda: press(offered), tone="go",
                  fill="x", expand=True)
        if state["said"]:
            cw.label(cw.frame(area, pady=(0, 4)), state["said"], color=cw.WARN, small=True).configure(
                wraplength=wrap, justify="left")
        select_line("Get it")
        cw.line(area)

    refresh()
    return refresh


def offer(ws) -> bool:
    """Open the Local setup card by itself, once for each need (no engine; an engine without a model), the first
    time OpenFill finds it with nothing else on screen. True when it opened the card."""
    bar = ws.bar
    if not ws.active or ws.side or ws.pending or bar.gui_hidden or bar.canvas_waiting:
        return False
    if bar.service.busy() or bar.service.layers:
        return False
    need = needs_setup(bar)
    if not need:
        return False
    offered = bar.prefs.get(OFFERED)
    offered = list(offered) if isinstance(offered, list) else []
    if need in offered:
        return False
    ws.panel("local_engine")
    if not (ws.side and ws.side_key == "local_engine"):
        return False
    bar.prefs[OFFERED] = [*offered, need]
    bar._save_prefs()
    return True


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
    if not any(_usable(row) for row in facts.get("rows") or [] if isinstance(row, dict)):
        return NO_MODEL
    return NO_MODEL_HERE
