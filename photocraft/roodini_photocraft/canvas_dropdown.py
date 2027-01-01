# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Native menus for the Canvas toolbar buttons and drawn dropdowns."""

import tkinter as tk

from . import (
    canvas_cloud,
    canvas_engine,
    canvas_start,
    canvas_submit,
    cast,
    layer_scope,
    names,
    outcome,
    removal_plan,
    repair_fit,
)
from . import canvas_widgets as cw
from .pick_queue import only_picks
from .removal_advice import AUTO, TEXTURE_REMOVAL

GROW_AMOUNTS = (1, 2, 4, 6, 8, 12)
VIEW_ACTIONS = (("Fit on screen", "fit"), ("Actual pixels (100%)", "actual"),
                ("Zoom in", "zoom_in"), ("Zoom out", "zoom_out"))
# + More after an Automatic removal, when every method of the Remove menu made a repair that would only come again.
NO_OTHER_METHOD = "No other method can add a result here. Keep or discard these results."
# The first two lines there, for whoever only wants it better and knows none of the names (``tries``).
ANOTHER = "Another try"
ANOTHER_WAY = "Another way, not tried yet"
CHOOSE = "Or choose the way yourself"
ALL_PAINTED, LINE_ALONE = "All I painted over", "Only the thin line"  # where there was one in it (``scratch``)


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
        cw.menu_heading(menu, "No models available")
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
        cw.menu_heading(menu, "No model here can use references")
    menu.add_separator()
    menu.add_command(label="Manage models…", command=choose(lambda: ws.panel("models")))


def _same_every_time(method):
    """LaMa and MAT make the same repair of the same selection every time: never offered again."""
    from .bar import PROMPT_FREE

    return method == "default" or method in PROMPT_FREE or method in removal_plan.FAMILIES["lama"]


def _name(label, method):
    """What stands under a result of ``method``, which the menu calls ``label``."""
    from .bar import short_name

    return removal_plan.SHORT.get(method) or short_name(label)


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
        if _name(label, method) not in made:
            fresh.append((label, method, False))
        elif not _same_every_time(method):
            again.append((label, method, True))
    return fresh + again


def next_method(service, offers):
    """The one of ``offers`` (``repair_methods``) that "Another try" takes: the next one that rated well for a selection this
    size and made none of the results yet, else one of those that did, with another seed. One that has just failed, or whose
    result was not shown because the thing still stood in it, comes after those, and the patch without AI last. Where a
    thin line was found the plan is that of what this try will take, the line or all that was painted (``Service._takes_line``)."""
    ids = {method for _label, method, _again in offers}
    failed = getattr(service, "_gave_nothing", None)
    failed = failed if isinstance(failed, frozenset) else ()
    share, thin = getattr(service, "_removal_share", None), getattr(service, "_removal_thin", None) is True
    line = None
    if any(getattr(layer, "line", False) is True for layer in getattr(service, "layers", None) or ()):
        line = service._takes_line(True, None)
        share, thin = getattr(service, "_painted_share", None) or share, False
    plan = removal_plan.line_steps(0.002, ids) if line else removal_plan.steps(share if isinstance(share, float) else 0.05, ids, 5, thin=thin)
    rated = [method for method, _count in plan]

    def place(offer):
        label, method, again = offer
        return (method == TEXTURE_REMOVAL, bool(repair_fit.why_not(service, method)), _name(label, method) in failed,
                method not in rated, again, rated.index(method) if method in rated else 0)

    return min(offers, key=place)


def tries(service, offers):
    """What the menu begins with, as [(words, the offer)]: the way of the result that is shown once more, with another seed, and the
    one that suits this place best of those that made no result yet. Where that way makes the same picture every time, or nearly, as
    RORem does, there is one line, and it takes what ``next_method`` says; so it does where a thin line was found."""
    layers, shown = tuple(getattr(service, "layers", None) or ()), service.state.snapshot().get("shown", 0)
    first = next_method(service, offers)
    if not 0 <= shown < len(layers) or any(getattr(layer, "line", False) is True for layer in layers):
        return [(ANOTHER, first)]
    label, method = getattr(layers[shown], "label", ""), getattr(layers[shown], "method", "")
    failed = getattr(service, "_gave_nothing", None)
    failed = failed if isinstance(failed, frozenset) else ()
    same = next((offer for offer in sorted(offers, key=lambda offer: offer[1] != method)  # both sizes of Ideogram have one name
                 if offer[2] and _name(*offer[:2]) == label and label not in failed
                 and offer[1] not in removal_plan.FAMILIES["rorem"] and offer[1] != TEXTURE_REMOVAL), None)
    if same is None:
        return [(ANOTHER, first)]
    made = {getattr(layer, "label", "") for layer in layers} | set(failed)
    fresh = [offer for offer in offers if _name(*offer[:2]) not in made and offer[1] != TEXTURE_REMOVAL
             and not repair_fit.why_not(service, offer[1])]
    return [(ANOTHER, same), *([(ANOTHER_WAY, next_method(service, fresh))] if fresh else [])]


def painted_ways(offers_of, layers):
    """What + More offers beside the methods where a removal found a thin line in the paint (``scratch``): [(words, the
    method, whether it takes all that was painted)]. Both ways stay open as long as the results wait: where the program
    guessed wrong, one try is not enough. The method is the best one for it that made no such result yet, else the best of
    those that make another one every time. Where the plan knows none of those that are here, they come as in the list."""
    if not any(getattr(layer, "line", False) is True for layer in layers or ()):
        return []
    names_of = {method: _name(label, method) for label, method in offers_of.items() if isinstance(method, str) and not canvas_cloud.manual(method)}
    ids = set(names_of)
    ways = []
    for words, whole, plan in ((ALL_PAINTED, True, removal_plan.steps(0.05, ids, 5)), (LINE_ALONE, False, removal_plan.line_steps(0.002, ids))):
        made = {getattr(layer, "label", "") for layer in layers if (getattr(layer, "line", False) is True) is not whole}
        methods = [method for method, _count in plan] or sorted(names_of, key=lambda method: method == TEXTURE_REMOVAL)
        fresh = [method for method in methods if names_of[method] not in made]
        method = next(iter(fresh or [method for method in methods if not _same_every_time(method)]), None)
        if method is not None:
            ways.append((words, method, whole))
    return ways


def keep_shadow(ws):
    """One more result with the shadow or the reflection left in the photo, made as the one that is shown."""
    bar, layers = ws.bar, tuple(ws.bar.service.layers)
    words = cast.along(layers)
    if not words:
        return
    shown = ws.bar.service.state.snapshot().get("shown", 0)
    label = getattr(layers[shown], "label", "") if 0 <= shown < len(layers) else ""
    ids = {name: method for name, method in bar._model_ids.items() if isinstance(method, str) and not canvas_cloud.manual(method)}
    method = next((method for name, method in ids.items() if label in (_name(name, method), name)), None)
    if method is None:
        offers = repair_methods(bar, layers)
        method = next_method(bar.service, offers)[1] if offers else None
    if method is None:
        ws.notice(NO_OTHER_METHOD)
        return
    ws.add_repair(method, spared=words)


def more_methods(ws, button):
    """+ More after an Automatic removal: ``tries``, then a menu of methods, each adding one repair
    (Workspace.add_repair). Automatic stays the Remove method for the next selection. Paid cloud methods are left out: a paid run starts from the Remove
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
    for words, (label, method, _again) in tries(service, offers):
        menu.add_command(label=words, command=choose(lambda name=label, key=method: pick(name, key)))
    for words, way, whole in painted_ways(bar._model_ids, service.layers):
        menu.add_command(label=words, command=choose(lambda method=way, all_=whole: ws.add_repair(method, all_painted=all_)))
    along = cast.along(service.layers)
    if along:
        menu.add_command(label=outcome.ACTIONS[cast.keeps(along)], command=choose(lambda: keep_shadow(ws)))
    menu.add_separator()
    cw.menu_heading(menu, CHOOSE, bar.fonts.small)
    shown = names.menu({label: method for label, method, _again in offers}, "remove", names.computers(bar))
    before, made = None, {getattr(layer, "label", ""): getattr(layer, "method", "") for layer in service.layers}
    for label, method, again, why in repair_fit.in_order(service, offers):
        if before not in (None, (again, bool(why))):
            menu.add_separator()  # the methods already among the results, then those that are not made for this
        before = again, bool(why)
        exactly = made.get(_name(label, method)) in (None, "", method)  # not at the large Ideogram where the small one made it
        menu.add_command(label=shown.get(label, label) + ("  (again)" if again and exactly else "") + (f"  ·  {why}" if why else ""),
                         command=choose(lambda name=label, key=method: pick(name, key)))
    cw.popup(button, menu)


def more_pictures(ws, button, shown, kin):
    """+ More of Generate's pictures: as many again from the same words, or relatives of the one that is shown (``shown``, its
    place), where the model ``kin`` can make them (relatives.model_for)."""
    service = ws.bar.service
    count = canvas_submit.how_many(ws)
    menu = tk.Menu(button, tearoff=False, background=cw.BG, foreground=cw.TEXT, font=ws.bar.fonts.body,
                   activebackground=cw.ACTIVE, activeforeground=cw.MINT)
    batch = service.state.snapshot().get("variationSet")

    def run(like):
        # Windows can bring the answer after the menu has gone: only for the pictures it was opened for.
        if button.winfo_exists() and service.layers and service.state.snapshot().get("variationSet") == batch:
            canvas_submit.more_pictures(ws, like, kin)

    paid = str((getattr(service, "_batch", None) or {}).get("asked", {}).get("model", "")).startswith("cloud:")  # one for each request
    menu.add_command(label="1 more from the same words (paid)" if paid else f"{count} more from the same words", command=lambda: run(None))
    if kin:
        menu.add_command(label=f"{count} more like number {shown + 1}" if len(service.layers) > 1 else f"{count} more like this one", command=lambda: run(shown))
    button.menu = menu  # the newest one, for tests
    cw.popup(button, menu)


def try_again(ws):
    """Try again, in a note under the results of an Automatic removal: the one more result that failed, made the same way, else
    what "Another try" takes. It opened the menu of + More, with railings, wheels and bubbles in it."""
    bar = ws.bar
    batch, method, more = getattr(ws, "last_repair", None) or (None, None, {})
    if batch != bar.service.state.snapshot().get("variationSet") or method not in bar._model_ids.values():
        offers = repair_methods(bar, bar.service.layers)
        if not offers:
            ws.notice(NO_OTHER_METHOD)
            return
        method, more = next_method(bar.service, offers)[1], {}
    ws.add_repair(method, **more)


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
