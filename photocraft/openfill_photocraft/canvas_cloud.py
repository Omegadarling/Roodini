# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Opt-in, per-tool cloud model menus for the Canvas controls."""

from __future__ import annotations

import threading
import tkinter as tk

from . import canvas_widgets as cw
from . import ui
from .cloud_settings import PROVIDERS

TOOLS = {"generate": "Generate", "edit": "Edit", "remove": "Remove", "outpaint": "Expand"}
NOTE = "1 variation · API charges may apply"
UNAVAILABLE = "Cloud model unavailable"


def manual(model):
    return isinstance(model, str) and model.startswith("cloud:")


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
    cloud = getattr(bar.service, "cloud", None)
    revision = getattr(cloud, "revision", None)
    if not isinstance(revision, int) or tool not in TOOLS:
        return ()
    # Reading saved credentials can be expensive. Recheck on settings changes.
    key = revision, tool
    if getattr(bar, "_cloud_key", None) != key:
        bar._cloud_choices = cloud.choices(tool)
        bar._cloud_key = key
    return bar._cloud_choices


def extend(bar, choices, wanted):
    """Merge cloud rows *after* choosing a local default. Never default to a paid request."""
    tool = task(bar)
    current = bar.model_choice.get()
    if current not in choices:
        current = wanted if wanted in choices else next(iter(choices), "")
    pick = bar._cloud_picks.get(tool)
    if pick:
        current = UNAVAILABLE
    for model_id, label in _choices(bar, tool):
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
    holder = cw.frame(body)
    refresh_page = None

    def choose(provider):
        nonlocal refresh_page
        selector.configure(text=providers[provider] + "   ▾")
        for child in holder.winfo_children():
            child.destroy()
        page = cw.frame(holder)
        if provider == "local":
            refresh_page = local(card, page)
        else:
            refresh_page = _catalog(card, page, provider, pick, hint)

    selector = pick(strip, "", [(v, k) for k, v in providers.items()], choose, expand=True, fill="x")
    cw.button(strip, "Cloud setup", lambda: card.ws.panel("cloud"), tone="flat", side="right")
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
        return "Cloud setup · " + ", ".join(missing) + "."
    if not data["allow_images"]:
        return "Generate only. Allow image uploads in Cloud setup for other tools."
    return "Choose which tools show each model. Changes save immediately."


def _catalog(card, body, provider, pick, hint):
    bar, cloud = card.bar, card.bar.service.cloud
    data = cloud.model_status()
    if provider == "anthropic":
        hint(body, "Anthropic can advise Automatic. It has no image models to add here.")
        return None
    page, added, tool = 0, False, ""
    capacity = max(1, min(4, (card.ws.height - 330) // 92))
    query = tk.StringVar(body)
    buttons = cw.frame(body, pady=(0, 7))
    search = cw.frame(body, pady=(0, 6))
    cw.label(search, "Find", color=cw.DIM)
    cw.entry(search, query, expand=True, fill="x")
    info = hint(body, "")
    hint(body, NOTE, cw.MINT)
    cw.line(body)
    listing = cw.frame(body)
    footer = cw.frame(body, pady=(7, 0))

    def save(row, modes):
        nonlocal data
        try:
            data = cloud.set_model(row["id"], modes)
        except (OSError, ValueError, RuntimeError):
            draw()
            info.configure(text="Could not save. Check Cloud setup and try again.")
            return
        bar._fill_models()
        draw()

    def model_row(row):
        name = row["name"]
        line = cw.frame(listing, pady=(3, 0))
        modes = row["modes"]
        tasks = [t for t in TOOLS if t in row["tasks"]]
        title = cw.label(line, ui.ellipsize(name, bar.fonts.bold, 242), bold=True)
        ui.tip(title, name + "\n" + row["id"].split(":", 2)[-1])
        if row["added"]:
            cw.button(line, "Remove", lambda: save(row, []), side="right", tone="flat")
        elif row["available"]:
            button = cw.button(line, "Add", lambda: save(row, [tool] if tool else tasks), side="right", tone="active")
            destination = TOOLS.get(tool, "all supported tools")
            ui.tip(button, "Add to " + destination + ". This does not enable cloud services.")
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

                cw.check(checks, TOOLS[t], enabled, toggle, padx=1)
        cw.line(listing)

    def draw():
        nonlocal page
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
        page = min(max(page, 0), max(0, (len(rows) - 1) // capacity))
        start = page * capacity
        for child in listing.winfo_children():
            child.destroy()
        if not rows:
            empty = "No matches." if needle or tool else "No models added. Open Catalog to choose one."
            hint(listing, empty if all_rows else "Refresh the public catalog to see available image models.")
        for row in rows[start:start + capacity]:
            model_row(row)
        counter.configure(text=f"{start + 1}–{min(start + capacity, len(rows))} / {len(rows)}" if rows else "0")
        back.configure(state="normal" if start else "disabled")
        more.configure(state="normal" if start + capacity < len(rows) else "disabled")

    def change(view, selected):
        nonlocal added, tool, page
        added, tool, page = view, selected, 0
        draw()

    def move(delta):
        nonlocal page
        page += delta
        draw()

    def refresh():
        nonlocal data
        if cloud.revision != data["revision"]:
            data = cloud.model_status()
            draw()

    def finish(ok):
        if not body.winfo_exists():
            return
        reload_button.configure(state="normal", text="Refresh")
        if ok:
            refresh()
            bar._fill_models()
        else:
            info.configure(text="Could not refresh the public catalog. Saved choices are unchanged.")

    def discover():
        def fetch():
            try:
                cloud.refresh_models(provider)
            except (OSError, ValueError, RuntimeError):
                bar.call_soon(finish, False)
            else:
                bar.call_soon(finish, True)

        reload_button.configure(state="disabled", text="Loading…")
        threading.Thread(target=fetch, name="openfill-cloud-catalog", daemon=True).start()

    tabs = {v: cw.button(buttons, "", lambda value=v: change(value, tool), fill="x", expand=True)
            for v in (False, True)}
    picker = pick(search, "", [("All tools", "")] + [(v, k) for k, v in TOOLS.items()],
                  lambda selected: change(added, selected), side="right")
    if provider in data["refreshable"]:
        reload_button = cw.button(footer, "Refresh", discover, tone="flat")
        ui.tip(reload_button, "Fetch the public list of image models. No image or API key is sent.")
    back = cw.button(footer, "‹", lambda: move(-1), tone="flat")
    counter = cw.label(footer, "", small=True, color=cw.DIM)
    more = cw.button(footer, "›", lambda: move(1), tone="flat")
    cw.button(footer, "Done", card.close, tone="go", icon="check", side="right", fill="x", expand=True)
    query.trace_add("write", lambda *_: change(added, tool))
    draw()
    return refresh
