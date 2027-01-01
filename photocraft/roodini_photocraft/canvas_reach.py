# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Which of a tool's own settings (Seed, Avoid, Change amount) reach its job, and what the cards say about them
(round 4 #30: settings that do nothing say so).

What reaches the picture is read from the job's own rules, never from a list of model names:

* Automatic (Edit's, Expand's on a shared computer, and Generate's) runs the models it picks with the settings its
  results were rated with (edit_plan.SETTINGS, outpaint.SETTINGS). A setting reaches it only where one of the models it
  may run here uses it (FIBO Dev where no FIBO Turbo is shown: Avoid). Otherwise Avoid only stops its local colour
  alternative (Service._edit_candidates) and Change amount its early preview and result checks, so neither is sent.
  The seed always is: Automatic draws its results from it.
* A model picked by hand: App.sampling gives the guidance and the strength its job samples with. Avoid works only with
  guidance above 1 (FLUX.1 Fill takes its guidance through FluxGuidance and samples at 1, workflow._sampler_cfg), and
  Change amount only where the job keeps the strength it is given (FIBO, Qwen 2.1, FLUX 3, MiniMax H3, MOSS and
  Ideogram sample at 1.0 whatever is asked).
* A cloud model, or a model this computer has not described yet, is unknown: everything is sent, as before.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import canvas_cloud, removal_plan, ui
from . import canvas_widgets as cw
from . import generate as gen
from .edit_plan import AUTO_EDIT
from .howto import hint
from .not_wanted import DESCRIBED
from .scale import px

AUTOMATIC_OWN = "Automatic uses its own settings. Pick a model to use these."
AUTOMATIC_NOT = "Automatic does not use {}."
NOT_USED = "This model does not use {}."
# The settings that every run of a tool uses, on its card, so a forgotten seed is seen (round 4 #30).
SET_PREFIX = "Set for every run: "
RESET = "Reset"
AVOID_SHOWN = 32  # characters of the Avoid text the line shows
PROBE = 0.5       # a strength the job keeps only where Change amount works

REMOVES = ("inpaint_model", "sdxl_eraser", "flux_eraser")  # these read no words


@dataclass(frozen=True)
class Reach:
    """Whether Avoid (``negative``) and Change amount (``strength``) reach the picture, and the card's line when one
    of them does not. Unknown counts as yes."""

    negative: bool = True
    strength: bool = True
    line: str = ""


def _inventory(bar):
    """(the tool's engine, its models in memory). Never asks the engine: an inventory not read yet is empty."""
    app = bar.service.app_for(bar.tab.get())
    entries = getattr(app, "catalog", None)
    return app, list(entries) if isinstance(entries, (list, tuple)) else []


def _honours(app, entries, model):
    """(Avoid, Change amount) for a model picked by hand, as its job samples it (App.sampling), or None where the
    model is not known here."""
    from roodini import catalog as cat

    entry = next((entry for entry in entries if getattr(entry, "id", None) == model), None)
    if entry is None:
        return None
    spec = cat.model_spec_for(entry, entries, getattr(app, "models_root", None))
    sampling = app.sampling(spec, 1, -1, PROBE)
    own = spec.prompt_free or spec.eraser  # their own prompt and strength: nothing typed is used
    guidance = 1.0 if spec.arch == "flux" else float(sampling.cfg)
    return guidance > 1.0 and not own, abs(float(sampling.denoise) - PROBE) < 1e-6 and not own


def describes(bar) -> bool:
    """Whether the Edit model in use wants to be told what shall be there, not what to do (DESCRIBED). A cloud model,
    Automatic and a model not known here follow an instruction."""
    try:
        model = bar._model()
        if not isinstance(model, str) or canvas_cloud.manual(model) or model == AUTO_EDIT:
            return False
        app, entries = _inventory(bar)
        if model in ("", "active"):
            return _to_come(bar, app, entries)
        entry = next((entry for entry in entries if getattr(entry, "id", None) == model), None)
        return getattr(entry, "template", "") in DESCRIBED
    except Exception:  # noqa: BLE001 - an example in an empty box must never stop the card
        return False


def _to_come(bar, app, entries) -> bool:
    """``describes`` while no model is chosen: its part of the setup is still on its way, or has come this moment. On Roodini's own engine
    the active model runs, and else the one that comes: with "make the coat blue" in the empty box somebody learned the wrong way to
    ask a minute before it was there."""
    if app is not bar.service.app or app.settings.remote_fibo is not False:
        return False  # not known what that computer will use
    facts = bar.refresher.get() or {}
    here = [entry.id for entry in entries if entry.id in {model for model, _name in (facts.get("models") or {}).get("fill") or ()}
            and entry.template not in REMOVES]
    active = facts.get("active") or getattr(app.settings, "active_model", "")
    model = active if active in here else here[0] if here else removal_plan.PAINTER
    return any(getattr(entry, "id", None) == model and getattr(entry, "template", "") in DESCRIBED for entry in entries)


def _automatic(bar, mode, app, entries):
    """The models Automatic of ``mode`` may run on this computer: for Edit the first shown of each family it uses
    (edit_plan.FAMILIES), for Expand the first of outpaint.MODELS (Service._outpaint_model), for Generate its pick
    for lettering and for anything else (generate.choose)."""
    from roodini.config import model_visible

    from . import edit_plan, outpaint

    if mode == "generate":
        ready = [m for m in getattr(bar, "_model_ids", {}).values()
                 if isinstance(m, str) and m not in gen._MAGIC and m != gen.AUTO]
        plain = next((m for m in gen._PLAIN if m in ready), None)
        other = gen.default_model([m for m in ready if m not in gen._PLAIN] or ready)
        return [m for m in (plain, other) if m]
    shown = [entry.id for entry in entries
             if "fill" in getattr(entry, "capabilities", ()) and model_visible(app.settings, entry.id, "edit")]
    if mode == "expand":
        return [next((m for m in outpaint.MODELS if m in shown), None)] if shown else []
    picks = [next((m for m in family if m in shown), None) for family in edit_plan.FAMILIES.values()]
    found = [m for m in picks if m]
    empty = next((m for m in outpaint.MODELS if m in shown), None)  # an Edit of empty canvas (Service._outpaint)
    return found + ([empty] if empty else [])


def reach(bar, mode) -> Reach:
    """What the next run of ``mode`` ("generate", "fill" or "expand") does with Avoid and Change amount."""
    try:
        model = bar._model()
        if not isinstance(model, str) or canvas_cloud.manual(model):
            return Reach()
        app, entries = _inventory(bar)
        if not entries:
            return Reach()
        if model in (AUTO_EDIT, gen.AUTO):
            # Whatever a model it may run uses still goes with the job; a model not known here counts as using it.
            found = [_honours(app, entries, m) for m in _automatic(bar, mode, app, entries) if m]
            if not found or None in found:
                return Reach()
            negative, strength = any(f[0] for f in found), any(f[1] for f in found)
            automatic = True
        else:
            negative, strength = _known(bar, app, entries, model)
            automatic = False
    except LookupError:
        return Reach()
    except Exception:  # noqa: BLE001 - a hint on a card must never stop it: unknown sends everything, as before
        return Reach()
    unused = [name for name, used in (("Avoid", negative), ("Change amount", strength or mode != "fill"))
              if not used]
    if not unused:
        return Reach(negative, strength)
    if automatic:
        everything = len(unused) == 2 or mode != "fill"
        return Reach(negative, strength, AUTOMATIC_OWN if everything else AUTOMATIC_NOT.format(unused[0]))
    return Reach(negative, strength, NOT_USED.format(" or ".join(unused)))


def _known(bar, app, entries, model):
    """(Avoid, Change amount) for the model picked by hand; LookupError where it is not known here."""
    if model in ("", "active"):
        facts = bar.refresher.get() or {}
        model = facts.get("active") or getattr(app.settings, "active_model", "")
    found = _honours(app, entries, model)
    if found is None:
        raise LookupError(model)
    return found


def sent(bar, mode, values) -> dict:
    """The settings of ``values`` (a tool's ws.settings) that its job gets: the ones that reach the picture."""
    values = dict(values or {})
    found = reach(bar, mode)
    if not found.negative:
        values.pop("negative", None)
    if not found.strength:
        values.pop("strength", None)
    return values


def chosen(bar, mode, values) -> str:
    """The card's line for the settings every run of ``mode`` uses, or "": a fixed seed, Avoid text and Change amount,
    as far as they reach the picture."""
    values = sent(bar, mode, values)
    parts = []
    seed = values.get("seed", -1)
    if isinstance(seed, int) and seed >= 0:
        parts.append(f"Seed {seed}")
    avoid = " ".join(str(values.get("negative") or "").split())
    if avoid:
        parts.append("Avoid: " + (avoid if len(avoid) <= AVOID_SHOWN else avoid[:AVOID_SHOWN - 1].rstrip() + "…"))
    strength = values.get("strength")
    if mode == "fill" and isinstance(strength, (int, float)) and strength != 1.0:
        parts.append(f"Change amount {float(strength):.2f}")
    return SET_PREFIX + " · ".join(parts) if parts else ""


def clear(ws, mode):
    """The line's Reset: a random seed, no Avoid text and no Change amount for ``mode``. An open settings card for the
    tool closes, so it cannot put its old values back."""
    ws.settings[mode].clear()
    if ws.side is not None and ws.side_key == "advanced":
        ws._drop("side")
    ws.last_layout = None
    ws.sync()


def row(parent, ws, mode, bar):
    """The line under a tool's card that says what every run uses, with Reset. Shown only while something is set.
    Returns its refresh. A workspace without settings for ``mode`` shows nothing."""
    frame = cw.frame(parent, pady=(4, 0))
    words = cw.label(frame, "", color=cw.WARN, small=True)
    words.configure(justify="left")
    ui.tip(words, hint("run.chosen"))
    reset = cw.button(frame, RESET, lambda: clear(ws, mode), tone="flat", side="right")
    ui.tip(reset, hint("run.reset"))
    frame.pack_forget()

    def refresh():
        settings = getattr(ws, "settings", None)
        values = settings.get(mode) if isinstance(settings, dict) else None
        text = chosen(bar, mode, values) if isinstance(values, dict) else ""
        if words.cget("text") != text:
            words.configure(text=text)
        if text and not frame.winfo_manager():
            frame.pack(fill="x", pady=px((4, 0)))
        elif not text and frame.winfo_manager():
            frame.pack_forget()

    refresh.frame, refresh.words, refresh.reset = frame, words, reset
    return refresh


def told_what_to_do(bar) -> bool:
    """Whether the Edit model in use sees what is there and changes it the way it is told: on this computer Qwen Image Edit (the
    catalog's "edit"). The others are shown a hole, and paint what the words describe into it. One that is not known counts as such."""
    try:
        model, (_app, entries) = bar._model(), _inventory(bar)
        return any("edit" in (getattr(entry, "capabilities", None) or ()) for entry in entries if getattr(entry, "id", None) == model)
    except Exception:  # noqa: BLE001 - as in ``reach``: a line on a card must never stop it
        return False
