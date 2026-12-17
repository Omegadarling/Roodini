# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Submit Canvas choices through the guarded job service."""

from . import layer_scope, outcome
from .canvas_cloud import manual as cloud_model
from .canvas_work import CanvasRequest
from .edit_plan import AUTO_EDIT
from .removal_advice import TEXTURE_REMOVAL
from .tips import NOT_ANSWERING

# The run button of each tool, for a press that came between a computer change and the next refresh.
AGAIN = {"expand": "Expand", "fill": "Run edit", "generate": "Generate"}
# Edit's references and a model that cannot use them: only a press of "Run without references" runs without them.
SKIP_ENTER = "{who} can't use your references. Press Run without references, or choose a model that can."


def skip_text(bar):
    """Who cannot use the Edit references: "Automatic" or "This model"."""
    return "Automatic" if bar._model() == AUTO_EDIT else "This model"


def submit(ws, margins=None, *, skip_references=False):
    """``skip_references``: the artist pressed "Run without references", so an Edit whose model cannot use the
    attached references runs without them. Enter in the prompt never does: it says what to do instead."""
    bar, mode = ws.bar, ws.mode
    service = bar.service
    if not ws.active or ws.pending or service.busy():
        return
    if service.layers and (mode not in ("remove", "fill") or service._choice_kind != "fill"):
        ws.notice("Keep or discard the current results first.")
        return
    if bar.tab.get() != ws._tab():
        # The computer changed since the last refresh (Workspace._surfaces follows it): Expand runs through Edit on a
        # shared computer and as a tool of its own on this computer's engine. Ask again rather than run elsewhere.
        bar.select_tab(ws._tab())
        ws.notice(f"The computer changed. Press {AGAIN.get(mode, 'Run')} again.")
        ws.sync()
        return
    if mode == "remove":
        bar.generate(canvas=True)
        ws.sync()
        return
    if mode not in ws.drafts:
        return
    if bar.go.disabled:
        computer = bar.computer()
        ws.notice(computer.sentence if bar.needs_computer() and not computer.live
                  else "Check the model and reference settings before running.")
        return
    pc = bar.watcher.snapshot()
    if not pc.get("connected") or pc.get("waiting"):
        ws.notice(NOT_ANSWERING)
        return
    # Generate's New image takes nothing from the picture in front, so a change there does not stop it.
    new_picture = mode == "generate" and (ws.target == "image" or not pc.get("document"))
    if not new_picture and ((pc.get("documentKey") or "") != ws.document_key
                            or pc.get("selectionKey") != ws.selection_key):
        ws.notice("The document changed. Check the current image and try again.")
        return
    prompt = ws.drafts[mode].get().strip()
    params = {"model": bar._model(), "prompt": prompt, "variations": bar.variation_count(mode),
              "negative": "", "seed": -1, **ws.settings[mode]}
    manual = str(params["model"]).startswith("cloud:")
    facts = bar.refresher.get()
    if "source" in facts:
        params["engineSource"] = facts["source"]
    request = CanvasRequest(document=ws.document_key)
    kind = mode
    skipping = False
    if mode == "generate":
        if not prompt:
            ws.notice("Describe the picture you want to generate.")
            return
        request.new_image = ws.target == "image" or not pc.get("document")
        if request.new_image:
            try:
                params.update(bar.creation_params(prompt))
            except ValueError as err:
                ws.notice(str(err))
                return
        if service.reference_rows(mode):
            params["useReferences"] = True
    elif mode == "fill":
        if not pc.get("selection"):
            ws.notice("Make a selection or Select All to edit the whole image.")
            return
        # + More continues past the existing edit layers. Keep the original seed
        # in Advanced for a fresh run, and leave random seeds to the engine.
        if service.layers and params["seed"] >= 0:
            params["seed"] = (params["seed"] + len(service.layers)) % (1 << 32)
        if manual or bar._reference_options(facts)[0]:
            if service.reference_rows():
                params["useReferences"] = True
        elif service.reference_rows():
            # The model cannot use the references: the edit goes without them only when Run said so.
            skipping = True
            if not skip_references:
                ws.notice(SKIP_ENTER.format(who=skip_text(bar)))
                return
        if not manual and not service.app_for("fill").settings.remote_fibo:
            params.setdefault("strength", 1.0)
    elif mode == "expand":
        if not pc.get("document") or not margins or not any(margins):
            ws.notice("Open an image and choose the margins to expand.")
            return
        if manual or service.app_for("fill").settings.remote_fibo:
            # The shared engine's band planner works on an empty selection around the image.
            kind = "fill"
            request.margins = tuple(margins)
            if not manual:
                params["model"] = AUTO_EDIT
            params["prompt"] = prompt or "outpaint"
        else:
            left, top, right, bottom = margins
            params.update(left=left, top=top, right=right, bottom=bottom)
    if not request.new_image:
        # The layer choice as the card shows it (layer_scope.view); a hidden chosen layer stops a first run here.
        view = layer_scope.view(pc, mode, layer_scope.on_layer(bar), margins if mode == "expand" else None)
        if view.blocked and not service.layers:
            ws.notice(view.blocked)
            return
        params.update(view.params)
    params["_canvas_request"] = request
    try:
        if mode != "generate" and not manual:
            values = bar.settings_view.generation_options()
            if values is None:
                ws.panel("generation")
                ws.notice("Check generation settings before continuing.")
                return
            if values:
                params["generation_settings"] = values
        service.start(kind, params)
    except Exception as err:  # noqa: BLE001 - service reports setup and stale-document errors here
        ws.notice(outcome.refusal(err))
        return
    if mode == "fill":
        ws.skipped_references = skipping  # + More then goes on as this batch did (canvas_results._Results.act)
    if mode != "generate" and not manual:
        bar.settings_view.generation_submitted()
    bar._remember(prompt)
    bar._save_prefs()
    bar._say("")
    ws.sync()


def add_repair(ws, method):
    """+ More after an Automatic removal: one more repair with ``method``, picked from its menu
    (canvas_dropdown.more_methods). The repair goes in hidden and numbered, as + More's always do. Nothing here
    changes Remove's method, its menu or the saved preferences, so Automatic stays the method for the next removal."""
    bar = ws.bar
    service = bar.service
    if not ws.active or ws.pending or service.busy():
        return
    if ws.mode != "remove" or not service.layers or service._choice_kind != "fill":
        return
    if cloud_model(method) or method not in bar._model_ids.values():
        ws.notice("The method list changed. Choose a method again.")
        return
    pc = bar.watcher.snapshot()
    if (not pc.get("connected") or pc.get("waiting") or (pc.get("documentKey") or "") != ws.document_key
            or not pc.get("selection")):
        ws.notice("The document changed. Check the current image and try again.")
        return
    # As Bar.generate's removal, without Automatic's advice: this repair is the method's own.
    body = {"variations": 1, "seed": -1, "model": "active", "prompt": "", "remove": True, "strength": 1.0,
            "negative": "", "removal": method, "cast": bar.remove_cast.get()}
    facts = bar.refresher.get()
    if "source" in facts:
        body["engineSource"] = facts["source"]
    shared = service.app_for("remove").settings.remote_fibo
    if shared:
        body.pop("strength")  # the method's own tested default
    independent = shared or method == TEXTURE_REMOVAL  # these removals take no generation settings
    if not independent:
        values = bar.settings_view.generation_options()
        if values is None:
            ws.notice("Check generation settings before continuing.")
            return
        if values:
            body["generation_settings"] = values
    try:
        service.start("fill", body)
    except Exception as err:  # noqa: BLE001 - service reports setup and stale-document errors here
        ws.notice(outcome.refusal(err))
        return
    if not independent:
        bar.settings_view.generation_submitted()
    bar._say("")
    ws.sync()
