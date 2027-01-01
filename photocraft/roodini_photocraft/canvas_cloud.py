# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Opt-in, per-tool cloud model menus for the Canvas controls."""

from __future__ import annotations

import threading
import tkinter as tk

from . import canvas_widgets as cw
from . import howto, ui
from .canvas_model_list import ModelList, model_label
from .canvas_strip import PAID as PAID  # the colour of the line before a run that may be paid, also on the toolbars
from .cloud_images import SENDS_PICTURES
from .cloud_settings import PROVIDERS

TOOLS = {"generate": "Generate", "edit": "Edit", "remove": "Remove", "outpaint": "Expand"}
NOTE = "1 result · charges may apply"
UNAVAILABLE = "Cloud model unavailable"
WORDS = "Only your words are sent."
# Edit with no selection, or with Whole picture chosen: a model that changes the whole picture by an instruction.
SELECTION_ONLY = ("This model changes only a selection. Choose Only the selection, or a model that changes the whole "
                  "picture.")
REFERENCES_OFF = "Allow sending the image and mask in Cloud services to send your references to this model."
UNCHECKED = "Not checked live yet: "
LOADING = "Loading…"


def manual(model):
    return isinstance(model, str) and model.startswith("cloud:")


def _in_words(names, last="and"):
    """Edit; Generate and Edit; Generate, Edit and Remove."""
    return f" {last} ".join(filter(None, (", ".join(names[:-1]), *names[-1:])))


def _names(ids):
    return _in_words([PROVIDERS[i][0] for i in ids], "or")


def _allowed(bar, images):
    """Providers Automatic may use, by name. Reading saved keys can be expensive. Recheck on settings changes."""
    cloud = getattr(bar.service, "cloud", None)
    revision = getattr(cloud, "revision", None)
    if not isinstance(revision, int):
        return ()
    key = revision, images
    if getattr(bar, "_paid_key", None) != key:
        try:
            bar._paid_names = tuple(cloud.automatic(images))
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            bar._paid_names = ()
        bar._paid_key = key
    return bar._paid_names


def _rim(pc):
    """Whether the selection's bounds hold a point of the canvas's rim, where an Edit can fill empty margins."""
    try:
        x, y, w, h = (int(v) for v in pc["selection"][:4])
        width, height = int(pc["document"]["width"]), int(pc["document"]["height"])
    except (KeyError, IndexError, TypeError, ValueError):
        return True
    points = ((0, 0), (width // 2, 0), (width - 1, 0), (0, height // 2), (width - 1, height // 2),
              (0, height - 1), (width // 2, height - 1), (width - 1, height - 1))
    return any(x <= px < x + w and y <= py < y + h for px, py in points)


def automatic_route(bar, mode, pc, *, prompt="", size=None, values=None, references=False, whole=False):
    """The paid providers the next Automatic run of this tool may use, from settings and the editor's facts alone:
    never the network or the canvas. () where it stays on the artist's computers. ``whole``: Edit changes the whole
    picture (``whole_edit``), which only a paid service that makes whole-picture edits does."""
    from . import cloud_jobs, cloud_route, generate
    from .edit_plan import AUTO_EDIT
    from .removal_advice import AUTO
    from .removal_plan import AUTO_REMOVAL
    from .service import selection_share

    model, layers = bar._model(), getattr(bar.service, "layers", None)
    if mode == "generate":
        automatic = model == generate.AUTO and not references
    elif mode == "fill":
        automatic = model == AUTO_EDIT and not layers and not (whole and references)  # + More stays on the computer
    elif mode == "remove":
        advice = getattr(bar, "_advice", None) or {}
        automatic = getattr(bar, "remove_scene", "") == AUTO and advice.get("method") == AUTO_REMOVAL and not layers
    else:
        automatic = False  # Expand stays on the computer. Only a cloud model picked there is sent.
    values = {} if mode == "remove" else values or {}  # Remove sends no seed, Avoid or Change amount
    count = 1 if mode == "remove" else bar.variation_count(mode)
    shown = {"negative": values.get("negative", ""), "strength": values.get("strength")}
    if not automatic or not cloud_route.eligible(shown, values.get("seed", -1), count):
        return ()
    keys = _allowed(bar, mode != "generate")
    if not keys:
        return ()
    if mode != "generate":
        doc = pc.get("document") or {}
        size = doc.get("width"), doc.get("height")
    if not size or not all(type(v) is int for v in size):
        size = None
    local = None
    if mode == "generate":
        local = cloud_route.local_models([i for i in getattr(bar, "_model_ids", {}).values() if isinstance(i, str)])
    # The shadow step is on unless the artist turned it off. It may widen what a removal sends.
    cast = getattr(getattr(bar, "remove_cast", None), "get", lambda: True)()
    task = {"generate": "generate", "fill": "instruct" if whole else "edit", "remove": "remove"}[mode]
    return cloud_jobs.automatic_providers(keys, task, prompt, size, share=selection_share(pc), local=local,
                                          edge=mode == "fill" and _rim(pc), wider=mode == "remove" and bool(cast))


def paid_line(bar, mode, pc, *, short=False, **facts):
    """One line before a run that may use a paid service: who, and whether the picture leaves the computer. "" when
    the run stays on the artist's computers. Generate sends only the words. ``short`` fits the Remove toolbar."""
    model = bar._model()
    if manual(model):
        names, sure, picture = provider_name(model), True, mode != "generate"
        if not picture and facts.get("references") and reference_limit(bar, model):
            return f"This uses {names} (paid) and sends your words and reference pictures."
    else:
        ids = automatic_route(bar, mode, pc, **facts)
        if not ids:
            return ""
        # Advisers get the words only. A picture goes only to a provider that edits pictures.
        names, sure = _names(ids), False
        picture = mode != "generate" and any(i in SENDS_PICTURES for i in ids)
    if short and picture:
        return ("Uses " if sure else "May use ") + names + " (paid) · sends the whole picture"
    verb = "uses" if sure else "may use"
    if picture:
        return f"This {verb} {names} (paid) and {'sends' if sure else 'send'} the whole picture."
    return f"This {verb} {names} (paid). {WORDS}"


def _selected(pc):
    return bool(pc.get("selection"))


def wants_whole(bar, pc):
    """Edit asks for the whole picture: a picture is open and it has no selection, or the artist chose Whole picture
    for this selection (``Workspace.edit_whole_for``, as Generate's ``whole_for``)."""
    if not isinstance(pc, dict) or task(bar) != "edit" or not pc.get("document"):
        return False
    if not _selected(pc):
        return True
    from .canvas_submit import selection_id

    key = selection_id(pc)
    return key is not None and getattr(getattr(bar, "canvas_bars", None), "edit_whole_for", None) == key


def describe(bar, model=None):
    """The menus' facts of a cloud model (CloudSettings.describe), or None."""
    model = bar._model() if model is None else model
    cloud = getattr(bar.service, "cloud", None)
    if not manual(model) or not isinstance(getattr(cloud, "revision", None), int):
        return None
    try:
        facts = cloud.describe(model)
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
        return None
    return facts if isinstance(facts, dict) else None


def edits_selection(bar):
    """Whether the Edit model in use can edit inside a selection (every local one can)."""
    facts = describe(bar)
    return facts is None or "edit" in facts["tasks"]


def can_instruct(bar, pc, *, prompt=""):
    """Whether this Edit can change the whole picture: a picked cloud model that makes whole-picture edits, or
    Automatic when a paid service it may use makes them."""
    from .edit_plan import AUTO_EDIT

    model = bar._model()
    if manual(model):
        facts = describe(bar, model)
        return bool(facts and "instruct" in facts["tasks"])
    return model == AUTO_EDIT and bool(automatic_route(bar, "fill", pc, prompt=prompt or "edit", whole=True))


def whole_edit(bar, pc, *, prompt=""):
    """Whether the next Edit changes the whole picture: it asks for it (``wants_whole``) or its model edits only
    whole pictures, and the model can."""
    if not isinstance(pc, dict) or task(bar) != "edit" or not pc.get("document"):
        return False
    if not (wants_whole(bar, pc) or not edits_selection(bar)):
        return False
    return can_instruct(bar, pc, prompt=prompt)


def reference_limit(bar, model=None, mode_task=None, *, consent=True):
    """How many reference pictures a cloud model takes for the tool in use (0 for a local model: its row says).
    ``consent``: 0 while sending pictures is off. While results wait it is for + More, which works on the selection
    they were made with."""
    facts = describe(bar, model)
    if facts is None:
        return 0
    if mode_task is None:
        from .canvas_submit import as_made

        mode_task = task(bar)
        if mode_task == "edit" and (wants_whole(bar, as_made(bar.service, bar.watcher.snapshot()))
                                    or "edit" not in facts["tasks"]):
            mode_task = "instruct"
    if not consent:
        return 1 if facts.get("takes_references") else 0
    return int((facts.get("references") or {}).get(mode_task, 0))


def task(bar):
    tab = bar.tab.get()
    if tab == "fill" and getattr(getattr(bar, "canvas_bars", None), "mode", None) == "expand":
        # Shared engines run Expand through Edit. Keep the menus independent.
        return "outpaint"
    return {"fill": "edit", "expand": "outpaint"}.get(tab, tab)


def provider_name(model):
    provider = model.split(":", 2)[1]
    return PROVIDERS.get(provider, (provider,))[0]


def pending_settings(ws):
    values = ws.settings[ws.mode]
    return (values.get("seed", -1) != -1 or values.get("negative")
            or values.get("strength") not in (None, 1.0))


def _choices(bar, tool):
    """The cloud models a menu offers for ``tool``, or "instruct" for Edit's that change the whole picture."""
    cloud = getattr(bar.service, "cloud", None)
    revision = getattr(cloud, "revision", None)
    if not isinstance(revision, int) or (tool not in TOOLS and tool != "instruct"):
        return ()
    # Reading saved credentials can be expensive. Recheck on settings changes.
    lists = getattr(bar, "_cloud_lists", None)
    if not isinstance(lists, dict) or lists.get("revision") != revision:
        lists = bar._cloud_lists = {"revision": revision}
    if tool not in lists:
        lists[tool] = cloud.choices(tool)
    bar._cloud_choices, bar._cloud_key = lists[tool], (revision, tool)
    return lists[tool]


def extend(bar, choices, wanted, *, keep=False):
    """Merge cloud rows *after* choosing a local default. Never default to a paid request. ``keep``: the list is not
    known now (the computer does not answer) or lacks the artist's pick, so the current choice stays as it is, or the
    wanted one while there is none; never a fallback to the first.

    A choice that is not in the list gives way to another one only as long as it is missing (``bar._gave_way``): a busy
    computer leaves models out of one answer and has them again ten seconds later."""
    tool = task(bar)
    current = bar.model_choice.get()
    gave = bar._gave_way
    chosen, instead = gave.pop(tool, (None, None))
    if chosen is not None and current in ("", instead):  # else the artist has picked something since
        current = chosen
    if current not in choices:
        if keep:
            current = current or wanted or ""
        else:
            missing, current = current, wanted if wanted in choices else next(iter(choices), "")
            if missing and current:
                gave[tool] = missing, current
    pick = bar._cloud_picks.get(tool)
    if pick:
        current = UNAVAILABLE
    offered = list(_choices(bar, tool))
    watcher = getattr(bar, "watcher", None)
    if tool == "edit" and watcher is not None and wants_whole(bar, watcher.snapshot()):
        # The whole picture: only models that change a whole picture are offered, and the pick stays as it is.
        whole = list(_choices(bar, "instruct"))
        offered = whole + [row for row in offered if row[0] == pick and row not in whole]
    for model_id, label in offered:
        name = label
        index = 1
        while name in choices:
            index += 1
            name = f"{label} ({index})"
        choices[name] = model_id
        if model_id == pick:
            current = name
    return current


def manage(card, body, local, pick, hint):
    bar = card.bar
    cloud = getattr(bar.service, "cloud", None)
    if not isinstance(getattr(cloud, "revision", None), int):
        return local(card, body)
    providers = {"local": "ComfyUI", **{key: spec[0] for key, spec in PROVIDERS.items()}}
    strip = cw.frame(body, pady=(0, 8))
    cw.label(strip, "Provider", color=cw.DIM)
    holder = cw.frame(body, fill="both", expand=True)
    refresh_page = None

    def choose(provider):
        nonlocal refresh_page
        selector.configure(text=providers[provider] + "   ▾")
        card.model_list = None
        for child in holder.winfo_children():
            child.destroy()
        page = cw.frame(holder, fill="both", expand=True)
        if provider == "local":
            refresh_page = local(card, page)
        else:
            refresh_page = _catalog(card, page, provider, pick, hint)

    selector = pick(strip, "", [(v, k) for k, v in providers.items()], choose, expand=True, fill="x")
    ui.tip(selector, howto.hint("models.source"))
    ui.tip(cw.button(strip, "Cloud services", lambda: card.ws.panel("cloud"), tone="flat", side="right"),
           howto.hint("cloud.open"))
    model = bar._cloud_picks.get(task(bar))
    choose(model.split(":", 2)[1] if manual(model) else "local")

    def refresh():
        if refresh_page:
            refresh_page()

    return refresh


def _prerequisites(data, provider):
    item = data["providers"][provider]
    missing = []
    if not data["enabled"]:
        missing.append("turn on cloud services")
    if not item["enabled"]:
        missing.append("enable " + item["name"])
    if not item["configured"]:
        missing.append("add an API key")
    if missing:
        return "Cloud services · " + ", ".join(missing) + "."
    rows = [row for row in data.get("models", ()) if row["provider"] == provider]
    if item.get("sends") and not any(set(row["tasks"]) - {"generate"} for row in rows):
        return "Generate only. " + item["sends"]  # Banana API: words only, whatever the picture switch says
    if not data["allow_images"]:
        return "Generate only. Allow image uploads in Cloud services for other tools."
    return "Choose which tools show each model. Changes save immediately."


def _catalog(card, body, provider, pick, hint):
    bar, cloud = card.bar, card.bar.service.cloud
    data = cloud.model_status()
    if provider == "anthropic":
        hint(body, "Anthropic can advise Automatic. It has no image models to add here.")
        return None
    added, tool = False, ""
    query = tk.StringVar(body)
    buttons = cw.frame(body, pady=(0, 7))
    search = cw.frame(body, pady=(0, 6))
    cw.label(search, "Find", color=cw.DIM)
    ui.tip(cw.entry(search, query, placeholder="Model name", expand=True, fill="x"), howto.hint("models.find"))
    info = hint(body, "")
    hint(body, NOTE, cw.MINT)
    cw.line(body)
    inventory = ModelList(card, body)
    footer = cw.frame(body, pady=(7, 0))

    def save(row, modes):
        nonlocal data
        try:
            data = cloud.set_model(row["id"], modes)
        except (OSError, ValueError, RuntimeError):
            inventory.invalidate(row["id"])
            draw()
            info.configure(text="Could not save. Check Cloud services and try again.")
            return
        bar._fill_models()
        draw()

    def model_row(listing, row):
        name = row["name"]
        line = cw.frame(listing, pady=(3, 0))
        modes = row["modes"]
        tasks = [t for t in TOOLS if t in row["tasks"]]
        if row["added"]:
            ui.tip(cw.button(line, "Remove", lambda: save(row, []), side="right", tone="flat"),
                   howto.hint("cloud.model.remove"))
        elif row["available"]:
            wanted = [tool] if tool else tasks
            button = cw.button(line, "Add", lambda: save(row, wanted), side="right", tone="active")
            ui.tip(button, howto.hint("cloud.model.add", tools=_in_words([TOOLS[t] for t in wanted])))
        title = model_label(line, name, bar.fonts.bold, bold=True, expand=True)
        facts = [row["id"].split(":", 2)[-1], row.get("price") or ""]
        if row.get("unconfirmed"):
            facts.append(UNCHECKED + row["unconfirmed"])
        ui.tip(title, howto.hint("cloud.model.details", detail="\n".join([name] + [f for f in facts if f])))
        if not row["available"]:
            hint(listing, "No longer listed. Remove it or try refreshing.")
        elif not row["added"]:
            hint(listing, " · ".join(TOOLS[t] for t in tasks))
        else:
            checks = cw.frame(listing)
            for t in tasks:
                enabled = tk.BooleanVar(checks, t in modes)

                def toggle(key=t, flag=enabled):
                    save(row, [k for k in tasks if (flag.get() if k == key else k in modes)])

                ui.tip(cw.check(checks, TOOLS[t], enabled, toggle, padx=1), howto.hint("cloud.model.tool"))
        cw.line(listing)

    def draw(*, reset=False):
        all_rows = [row for row in data["models"] if row["provider"] == provider]
        mine = sum(row["added"] for row in all_rows)
        for view, button in tabs.items():
            button.configure(text=f"Added ({mine})" if view else "Catalog",
                             bg=cw.ACTIVE if added == view else cw.BG,
                             fg=cw.MINT if added == view else cw.DIM)
        info.configure(text=_prerequisites(data, provider))
        picker.configure(text=TOOLS.get(tool, "All tools") + "   ▾")
        needle = query.get().casefold().strip()
        rows = [r for r in all_rows if (not added or r["added"]) and (not tool or tool in r["tasks"])
                and needle in (r["name"] + " " + r["id"]).casefold()]
        empty = "No matches." if needle or tool else "No models added. Open Catalog to choose one."
        if not all_rows:
            empty = "Refresh the public catalog to see available image models."
        inventory.populate(rows, model_row, reset=reset, scope=tool, empty=empty, hint=hint)

    def change(view, selected):
        nonlocal added, tool
        added, tool = view, selected
        draw(reset=True)

    def refresh():
        nonlocal data
        if cloud.revision != data["revision"]:
            data = cloud.model_status()
            draw()

    def finish(ok):
        if not body.winfo_exists():
            return
        reload_button.configure(text="Refresh")
        cw.enable(reload_button, True)
        if ok:
            refresh()
            bar._fill_models()
        else:
            info.configure(text="Could not refresh the public catalog. Your saved settings are unchanged.")

    def discover():
        def fetch():
            try:
                cloud.refresh_models(provider)
            except (OSError, ValueError, RuntimeError):
                bar.call_soon(finish, False)
            else:
                bar.call_soon(finish, True)

        reload_button.configure(text=LOADING)
        cw.enable(reload_button, False, LOADING)
        threading.Thread(target=fetch, name="roodini-cloud-catalog", daemon=True).start()

    tabs = {v: cw.button(buttons, "", lambda value=v: change(value, tool), fill="x", expand=True)
            for v in (False, True)}
    for view, tab in tabs.items():
        ui.tip(tab, howto.hint("cloud.added" if view else "cloud.catalog"))
    picker = pick(search, "", [("All tools", "")] + [(v, k) for k, v in TOOLS.items()],
                  lambda selected: change(added, selected), side="right")
    ui.tip(picker, howto.hint("models.tool"))
    if provider in data["refreshable"]:
        reload_button = cw.button(footer, "Refresh", discover, tone="flat")
        ui.tip(reload_button, howto.hint("cloud.refresh"))
    inventory.navigation(footer)
    cw.button(footer, "Done", card.close, tone="go", icon="check", side="right", fill="x", expand=True)
    ui.follow(body, query, lambda *_: change(added, tool))
    draw()
    return refresh
