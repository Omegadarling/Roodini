# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Native menus for the Canvas toolbar buttons and drawn dropdowns."""

import tkinter as tk

from . import canvas_cloud, canvas_engine
from . import canvas_widgets as cw
from .removal_advice import AUTO

GROW_AMOUNTS = (1, 2, 4, 6, 8, 12)
VIEW_ACTIONS = (("Fit on screen", "fit"), ("Actual pixels (100%)", "actual"),
                ("Zoom in", "zoom_in"), ("Zoom out", "zoom_out"))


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

    local = False
    for label, model_id in values.items():
        if canvas_cloud.manual(model_id):
            if local:
                menu.add_separator()
                local = False
        else:
            local = True
        menu.add_radiobutton(label=label, variable=menu.selected, value=label,
                             command=choose(lambda name=label, key=model_id: pick(name, key)))
    if values:
        menu.add_separator()
        menu.add_command(label="Model details…", command=choose(lambda: ws.panel("method")))
    else:
        menu.add_command(label="No models available", state="disabled")
        menu.add_separator()
    menu.add_command(label="Manage models…", command=choose(lambda: ws.panel("models")))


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
        if ws.pending or bar.service.busy() or bar.service.layers:
            ws.notice("Finish the current operation or review its results first.")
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
    cw.popup(button, menu, offset=offset)
