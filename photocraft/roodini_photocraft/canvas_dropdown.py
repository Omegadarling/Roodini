# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Native menus for the Canvas toolbar buttons and drawn dropdowns."""

import tkinter as tk

from . import canvas_cloud, canvas_engine, canvas_start, layer_scope, names, removal_plan
from . import canvas_widgets as cw
from .pick_queue import only_picks
from .removal_advice import AUTO

GROW_AMOUNTS = (1, 2, 4, 6, 8, 12)
VIEW_ACTIONS = (("Fit on screen", "fit"), ("Actual pixels (100%)", "actual"),
                ("Zoom in", "zoom_in"), ("Zoom out", "zoom_out"))
# + More after an Automatic removal, when every method of the Remove menu made a repair that would only come again.
NO_OTHER_METHOD = "No other method can add a result here. Keep or discard these results."


def _models(ws, menu, choose):
    bar = ws.bar
    removing = ws.mode == "remove"
    current = AUTO if removing and bar.remove_scene == AUTO else bar.model_choice.get()
    menu.selected = tk.StringVar(menu, current)
    values = dict(bar._model_ids)
    if removing and AUTO not in values:
        values = {AUTO: None, **values}

    def pick(label, model_id):
        # A refresh may reuse a display name for a different (even paid) model.
        if not (removing and label == AUTO) and bar._model_ids.get(label) != model_id:
            ws.notice("The model list changed. Choose the model again.")
            return
        if not ws._apply_advanced():
            return
        if removing:
            ws._method(label)
        else:
            bar._model_picked(label)
            ws.sync()

    # A few plain words per model (round 4 #29); the full name stays the value, so a pick is the same model.
    shown = names.menu(values, ws.mode, names.computers(bar))
    local = False
    for label, model_id in values.items():
        if canvas_cloud.manual(model_id):
            if local:
                menu.add_separator()
                local = False
        else:
            local = True
        menu.add_radiobutton(label=shown.get(label, label), variable=menu.selected, value=label,
                             command=choose(lambda name=label, key=model_id: pick(name, key)))
    if values:
        menu.add_separator()
        menu.add_command(label="Model details…", command=choose(lambda: ws.panel("method")))
    else:
        menu.add_command(label="No models available", state="disabled")
        menu.add_separator()
        if canvas_start.lacks(ws):
            menu.add_command(label=canvas_start.MENU, command=choose(lambda: canvas_start.open_setup(ws)))
    menu.add_command(label="Manage models…", command=choose(lambda: ws.panel("models")))


def _reference_models(ws, menu, choose):
    """The Edit models that can use every attached reference (the Edit card's "Choose a model that can"), cloud models
    by their own limit for this Edit (a whole picture's or a selection's)."""
    bar = ws.bar
    need = max(1, len(bar.references.current_rows()))
    rows = {row.get("id"): row for row in (bar.refresher.get() or {}).get("rows") or []}

    def limit(key):
        if canvas_cloud.manual(key):
            return canvas_cloud.reference_limit(bar, key)
        return int((rows.get(key) or {}).get("max_references") or 0)

    able = [(label, key) for label, key in bar._model_ids.items() if limit(key) >= need]

    def pick(label, model_id):
        if bar._model_ids.get(label) != model_id:
            ws.notice("The model list changed. Choose the model again.")
            return
        if not ws._apply_advanced():
            return
        bar._model_picked(label)
        ws.sync()

    shown = names.menu(dict(able), ws.mode, names.computers(bar))
    for label, key in able:
        menu.add_command(label=shown.get(label, label),
                         command=choose(lambda name=label, model_id=key: pick(name, model_id)))
    if not able:
        menu.add_command(label="No model here can use references", state="disabled")
    menu.add_separator()
    menu.add_command(label="Manage models…", command=choose(lambda: ws.panel("models")))


def _same_every_time(method):
    """LaMa and MAT make the same repair of the same selection every time: never offered again."""
    from .bar import PROMPT_FREE

    return method == "default" or method in PROMPT_FREE or method in removal_plan.FAMILIES["lama"]


def repair_methods(bar, layers):
    """What + More offers after an Automatic removal, as (label, method, again): every method of the Remove menu but
    the paid cloud ones, those that made none of the results first. ``again`` marks one that made one of them already;
    a method that makes the same repair every time is not offered again."""
    from .bar import short_name

    made = {short_name(str(getattr(layer, "label", "") or "")) for layer in layers}
    fresh, again = [], []
    for label, method in bar._model_ids.items():
        if not isinstance(method, str) or canvas_cloud.manual(method):
            continue
        if (removal_plan.SHORT.get(method) or short_name(label)) not in made:
            fresh.append((label, method, False))
        elif not _same_every_time(method):
            again.append((label, method, True))
    return fresh + again


def more_methods(ws, button):
    """+ More after an Automatic removal: a menu of methods, each adding one repair (Workspace.add_repair). Automatic
    stays the Remove method for the next selection. Paid cloud methods are left out: a paid run starts from the Remove
    bar, which says who is paid and that the picture is sent."""
    bar = ws.bar
    service = bar.service
    batch = service.state.snapshot().get("variationSet")

    def ready():
        return bool(ws.active and not bar.gui_hidden and ws.mode == "remove" and not ws.pending
                    and not service.busy() and service.layers and button.winfo_exists()
                    and service.state.snapshot().get("variationSet") == batch)

    def choose(callback):
        # Windows can dispatch this after tk_popup returns. Recheck the tool, the job and the results.
        def run():
            if ready():
                callback()
        return run

    def pick(label, method):
        if bar._model_ids.get(label) != method:
            ws.notice("The method list changed. Choose a method again.")
            return
        ws.add_repair(method)

    if not ready():
        return
    offers = repair_methods(bar, service.layers)
    if not offers:
        ws.notice(NO_OTHER_METHOD)
        return
    menu = tk.Menu(button, tearoff=False, background=cw.BG, foreground=cw.TEXT, font=bar.fonts.body,
                   activebackground=cw.ACTIVE, activeforeground=cw.MINT)
    menu.add_command(label="Add one result with", state="disabled")
    shown = names.menu({label: method for label, method, _again in offers}, "remove", names.computers(bar))
    for position, (label, method, again) in enumerate(offers):
        if again and position and not offers[position - 1][2]:
            menu.add_separator()  # the methods already among the results come last
        menu.add_command(label=f"{shown.get(label, label)}  (again)" if again else shown.get(label, label),
                         command=choose(lambda name=label, key=method: pick(name, key)))
    cw.popup(button, menu)


def _scope(ws, menu, choose):
    """The layer choice (``layer_scope``): "This layer and what is below it (Photo)" or "Whole picture"."""
    bar = ws.bar
    view = layer_scope.view(bar.watcher.snapshot(), ws.mode, True)
    menu.selected = tk.BooleanVar(menu, layer_scope.on_layer(bar))
    menu.add_radiobutton(label=view.menu or layer_scope.LAYER_ITEM.format(name="the chosen layer"),
                         variable=menu.selected, value=True, command=choose(lambda: ws._scope(True)))
    menu.add_radiobutton(label=layer_scope.PICTURE_ITEM, variable=menu.selected, value=False,
                         command=choose(lambda: ws._scope(False)))


def _pixels(ws, menu, choose):
    menu.selected = tk.IntVar(menu, ws.pixels)
    for amount in sorted({*GROW_AMOUNTS, ws.pixels}):
        menu.add_radiobutton(label=f"{amount} px", variable=menu.selected, value=amount,
                             command=choose(lambda n=amount: ws._amount(n)))
    menu.add_separator()
    menu.add_command(label="Custom…", command=choose(lambda: ws.panel("pixels")))


def show(ws, button, action="method", offset=None):
    """Track a single native menu without replacing the user's open inspector."""
    bar, mode = ws.bar, ws.mode

    def ready():
        if not ws.active or bar.gui_hidden or mode != ws.mode or not button.winfo_exists():
            return False
        # The Fit menu only changes the view: it works while results wait.
        waiting = bool(bar.service.layers) and action != "view"
        if ws.pending or (bar.service.busy() and not only_picks(ws)) or waiting:  # a run waits behind picks
            ws.notice(cw.blocked(bar.service, pending=ws.pending))
            return False
        return ws._mask_ready()

    def choose(callback):
        # Windows can dispatch this after tk_popup returns. Recheck the tool and job.
        def run():
            if ready():
                callback()
        return run

    if not ready():
        return
    menu = tk.Menu(button, tearoff=False, background=cw.BG, foreground=cw.TEXT, font=bar.fonts.body,
                   activebackground=cw.ACTIVE, activeforeground=cw.MINT, selectcolor=cw.MINT)
    if action == "method":
        _models(ws, menu, choose)
    elif action == "pixels":
        _pixels(ws, menu, choose)
    elif action == "view":
        key = ws.document_key
        for label, value in VIEW_ACTIONS:
            menu.add_command(label=label, command=choose(lambda v=value: ws._editor(v, key)))
    elif action == "engine":
        canvas_engine.engine_menu(ws, menu, choose)
    elif action == "reference_models":
        _reference_models(ws, menu, choose)
    elif action == "scope":
        _scope(ws, menu, choose)
    cw.popup(button, menu, offset=offset)
