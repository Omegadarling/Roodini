# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Submit Canvas choices through the guarded job service."""

import tkinter as tk

from . import canvas_reach, layer_scope, my_photo, outcome, quick_mask, selection_advice
from .canvas_cloud import manual as cloud_model
from .canvas_work import CanvasRequest
from .edit_plan import AUTO_EDIT
from .later import Reading
from .pick_queue import only_picks
from .removal_advice import TEXTURE_REMOVAL
from .tips import NOT_ANSWERING

# The run button of each tool, for a press that came between a computer change and the next refresh.
AGAIN = {"expand": "Expand", "fill": "Run edit", "generate": "Generate"}
# Edit's references and a model that cannot use them: only a press of "Run without references" runs without them.
SKIP_ENTER = "{who} can't use your references. Press Run without references, or choose a model that can."
NO_PROMPT = "Describe the picture you want to generate."
# An Edit without words, with a model that paints what is described: it has nothing to paint, and Roodini's own engine
# would take the selected thing out instead. (The other models may go on from the picture's edge without words.)
NO_WORDS = "Write what should be there. To take something out, use Remove."
# An Edit with nothing selected; the card has a button for either way.
SELECT_FIRST = "Nothing is selected yet. Point at what should change, or take the whole photo."


def selection_id(pc):
    """The selection as Generate's "Whole picture" remembers it: the picture and the selection's bounds. Unlike the
    selection key it stays the same across strokes and layer clicks; a new selection, or another picture, is another."""
    bounds = pc.get("selection")
    if not bounds:
        return None
    return selection_advice.picture_key(pc), tuple(bounds)


def whole_picture(ws, pc):
    """Whether Generate fills the whole picture although there is a selection: the artist chose "Whole picture" for
    this selection (``ws.whole_for``). A new selection fills only itself again until they choose it once more."""
    key = selection_id(pc)
    return key is not None and getattr(ws, "whole_for", None) == key


def as_made(service, pc):
    """``pc`` as + More takes it: with the selection the waiting results were made with (Service.made_on), whatever is
    selected now, or nothing. ``pc`` itself when no results wait, or when that selection is not known."""
    made_on = getattr(service, "made_on", None) if getattr(service, "layers", None) else None
    found = made_on() if callable(made_on) else None
    return {**pc, "selection": found[0]} if isinstance(found, tuple) else pc


def skip_text(bar):
    """Who cannot use the Edit references: "Automatic" or "This model"."""
    return "Automatic" if bar._model() == AUTO_EDIT else "This model"


def submit(ws, margins=None, *, skip_references=False, all_the_same=False, words=None):
    """``skip_references``: the artist pressed "Run without references", so an Edit whose model cannot use the
    attached references runs without them. ``all_the_same``: they pressed "Run it all the same", so a wish that
    PhotoCraft does itself goes to a model that paints anew (canvas_start.own_work). Enter in the prompt never does
    either: it says what to do instead. ``words``: the
    prompt as it was when a run was pressed that had to wait for the picks; None: as it is now."""
    bar, mode = ws.bar, ws.mode
    service = bar.service
    if not ws.active or ws.pending:
        return
    if only_picks(ws):  # its selection is on the way: it waits behind them, and looks at everything again then
        if words is None:  # what the artist writes meanwhile is for the next run
            words = ws.drafts[mode].get() if mode in ws.drafts else ""
        if mode == "generate" and not words.strip():
            ws.notice(NO_PROMPT)
        else:
            ws._after_picks(mode, lambda: submit(ws, margins, skip_references=skip_references, all_the_same=all_the_same, words=words))
        return
    if service.busy():
        return
    # + More after an Expand on a shared computer draws the same frame again (Service.expand_more).
    more_expand = mode == "expand" and bool(service.layers) and service._choice_kind == "expand"
    if more_expand and service.expand_more():
        ws.notice(service.expand_more())
        return
    if service.layers:
        more_pressed(ws)
    if service.layers and not more_expand and (mode not in ("remove", "fill") or service._choice_kind != "fill"):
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
    if mode == "fill" and not service.layers and not all_the_same:
        from . import canvas_start

        itself = canvas_start.own_work(ws, words)
        if itself is not None and not itself.calm:  # never by the way to a model that would paint a new picture
            ws.notice(itself.words)
            return
    pc = bar.watcher.snapshot()
    if not pc.get("connected") or pc.get("waiting"):
        ws.notice(NOT_ANSWERING)
        return
    if mode == "fill" and not service.layers:
        from . import meant

        written = ws.drafts[mode].get() if words is None else words
        if all_the_same:
            meant.kept(ws, written)
        elif meant.holds(ws, pc, written, lambda said=None: submit(ws, margins, skip_references=skip_references, words=said)):
            return
    # Generate's New image takes nothing from the picture in front, so a change there does not stop it.
    new_picture = mode == "generate" and (ws.target == "image" or not pc.get("document"))
    if not new_picture and ((pc.get("documentKey") or "") != ws.document_key
                            or pc.get("selectionKey") != ws.selection_key):
        ws.notice("The document changed. Check the current image and try again.")
        return
    pc = as_made(service, pc)
    prompt = (ws.drafts[mode].get() if words is None else words).strip()
    batch_prompt = getattr(ws, "batch_prompt", None)
    if mode == "fill" and service.layers and isinstance(batch_prompt, str) and batch_prompt:
        # + More makes more of the same: the batch's own words, not a Next prompt written while it ran (round 3 #23).
        prompt = batch_prompt
    # Only the settings that reach the picture: Avoid or Change amount the model leaves out is greyed on its card and
    # not sent, so it cannot change Automatic's plan unseen (canvas_reach, round 4 #30).
    params = {"model": bar._model(), "prompt": prompt, "variations": bar.variation_count(mode),
              "negative": "", "seed": -1, **canvas_reach.sent(bar, mode, ws.settings[mode])}
    manual = str(params["model"]).startswith("cloud:")
    if mode == "fill" and params["model"] == AUTO_EDIT:
        params["exactly"] = True  # the number that is lit on the card is the number that comes
    facts = bar.refresher.get()
    if "source" in facts:
        params["engineSource"] = facts["source"]
    request = CanvasRequest(document=ws.document_key)
    kind = mode
    skipping = False
    if mode == "generate":
        if not prompt:
            ws.notice(NO_PROMPT)
            return
        if my_photo.asks(ws, prompt):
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
        if not request.new_image and whole_picture(ws, pc):
            params["wholePicture"] = True  # the layer fills the canvas, unmasked, whatever is selected (round 3 #26)
    elif mode == "fill":
        from . import canvas_cloud

        if not prompt and canvas_reach.describes(bar):
            ws.notice(NO_WORDS)
            return
        # No selection, or Whole picture chosen, with a model that changes the whole picture by an instruction: the
        # picture and the words go, no selection (cloud_jobs.fill).
        whole = canvas_cloud.whole_edit(bar, pc, prompt=prompt)
        if canvas_cloud.wants_whole(bar, pc) and pc.get("selection") and not whole:
            ws.notice(canvas_cloud.SELECTION_ONLY)
            return
        if not pc.get("selection") and not whole:
            ws.notice(quick_mask.reason(pc) or SELECT_FIRST)
            return
        if whole:
            params["wholePicture"] = True
        # + More continues past the existing edit layers. Keep the original seed
        # in Advanced for a fresh run, and leave random seeds to the engine.
        if service.layers and params["seed"] >= 0:
            params["seed"] = (params["seed"] + len(service.layers)) % (1 << 32)
        if bar._reference_options(facts)[0]:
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
            from . import canvas_select_bar  # it stands on the cards, and they on this module

            # + More: the service knows what the first ones were made around (Service._made_from).
            if isinstance(stays := None if whole or service.layers else canvas_select_bar.around(ws, pc), str) and stays:
                params["around"] = stays  # a new place around the dog, who stays (Service._edit_by_hand)
    elif mode == "expand":
        if more_expand:
            # The first run's frame, whatever the card shows now.
            margins = (getattr(service, "_expand_frame", None) or {}).get("margins") or margins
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
    except Reading:  # as it was pressed, also when they write on meanwhile
        words = ws.drafts[mode].get() if words is None else words
        ws.later.wait(lambda: submit(ws, margins, skip_references=skip_references, all_the_same=all_the_same, words=words))
        return
    except Exception as err:  # noqa: BLE001 - service reports setup and stale-document errors here
        ws.notice(outcome.refusal(err))
        return
    if mode == "fill":
        ws.skipped_references = skipping  # + More then goes on as this batch did (canvas_results._Results.act)
        ws.batch_prompt = prompt  # and with its words
    if mode in ("fill", "generate") and not service.layers:
        ws.ran = mode, prompt  # out of the box once a result of it is kept (canvas_results)
    if mode != "generate" and not manual:
        bar.settings_view.generation_submitted()
    bar._remember(prompt)
    bar._save_prefs()
    bar._say("")
    ws.sync()


def more_pressed(ws):
    """+ More has been pressed: which result was shown then, and where the pointer lay (canvas_results._Results.fresh)."""
    ws.last_more = None
    st = ws.bar.service.state.snapshot()
    try:
        pointer = ws.bar.root.winfo_pointerxy()
    except (AttributeError, tk.TclError):  # a double without a window
        pointer = None
    ws.more_from = st.get("variationSet"), st.get("shown"), pointer


def how_many(ws) -> int:
    """How many + More of Generate's pictures makes: as many as were asked for."""
    asked = (getattr(ws.bar.service, "_batch", None) or {}).get("asked") or {}
    return int(asked.get("variations") or 1)


def more_pictures(ws, like=None, kin=""):
    """+ More of Generate's pictures (Service.more_pictures): from the same words, or relatives of the result ``like`` with the model
    ``kin``. The second one also after an Edit of the whole photo."""
    bar = ws.bar
    service = bar.service
    if not ws.active or ws.pending or service.busy() or not service.layers:
        return
    pc = bar.watcher.snapshot()
    if not pc.get("connected") or pc.get("waiting"):
        ws.notice(NOT_ANSWERING)
        return
    more_pressed(ws)
    ws.last_more = service.state.snapshot().get("variationSet"), like, kin  # for Try again, should it fail
    edit = {"variations": bar.variation_count("fill"), "prompt": getattr(ws, "batch_prompt", "") or ""} if ws.mode == "fill" else {}
    try:
        service.more_pictures(like, model=kin, document=pc.get("documentKey") or "", **edit)
    except Exception as err:  # noqa: BLE001 - service reports setup and stale-document errors here
        ws.notice(outcome.refusal(err))
        return
    bar._say("")
    ws.sync()


def add_repair(ws, method, *, all_painted=None, spared=""):
    """+ More after an Automatic removal: one more repair with ``method``, picked from its menu
    (canvas_dropdown.more_methods). The repair goes in hidden and numbered, as + More's always do. Nothing here
    changes Remove's method, its menu or the saved preferences, so Automatic stays the method for the next removal.
    ``all_painted``: everything under the brush (True), or only the thin line in it (False; ``scratch``). None: as before.
    ``spared``: the shadow or reflection that this one leaves in the photo, whatever the tick says."""
    bar = ws.bar
    service = bar.service
    if not ws.active or ws.pending or service.busy():
        return
    if ws.mode != "remove" or not service.layers or service._choice_kind != "fill":
        return
    if cloud_model(method) or method not in bar._model_ids.values():
        ws.notice("The method list changed. Choose a method again.")
        return
    pc = as_made(service, bar.watcher.snapshot())
    if (not pc.get("connected") or pc.get("waiting") or (pc.get("documentKey") or "") != ws.document_key
            or not pc.get("selection")):
        ws.notice("The document changed. Check the current image and try again.")
        return
    more_pressed(ws)
    # As Bar.generate's removal, without Automatic's advice: this repair is the method's own.
    body = {"variations": 1, "seed": -1, "model": "active", "prompt": "", "remove": True, "strength": 1.0,
            "negative": "", "removal": method, "cast": bar.remove_cast.get(), **({"allPainted": all_painted} if all_painted is not None else {}),
            **({"cast": False, "spared": spared} if spared else {})}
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
    ws.last_repair = service.state.snapshot().get("variationSet"), method, {"all_painted": all_painted, "spared": spared}  # for Try again, should it fail
    try:
        service.start("fill", body)
    except Reading:
        ws.later.wait(lambda: add_repair(ws, method, all_painted=all_painted, spared=spared))
        return
    except Exception as err:  # noqa: BLE001 - service reports setup and stale-document errors here
        ws.notice(outcome.refusal(err))
        return
    if not independent:
        bar.settings_view.generation_submitted()
    bar._say("")
    ws.sync()
