# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""How sharp a result comes out: the share of the picture's resolution the model draws it at.

Each model draws at its own working size: about one megapixel for FIBO and Qwen, four for FLUX 3 Klein and H3. A crop
larger than that is drawn smaller and the result is enlarged to fit, so it looks soft at 100% zoom. On the artist's
pictures wider than 3,000 px every result since 8 December was drawn at 25% to 69%, and nothing on screen said so.
Now the cards say so before a run whose sharpest result falls under ``SOFT``, and a result drawn under ``SHOWN``
carries its figure on the review card.

The figures come from the sizes the jobs ask for: ``edit_scale`` follows App.generative_fill (a test holds the two
together), Expand the outpaint planner and Generate workflow.txt2img_size (generate_size.layer). A result's own figure
comes from its job: App.generative_fill tells the bridge (``PCLayer.drawn``). Pure: no Tk and no network.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from functools import lru_cache

from openfill import geometry, workflow
from openfill.backend import (
    FLUX3_KLEIN_EDIT_TEMPLATE,
    H3_IMAGE_EDIT_TEMPLATE,
    IDEOGRAM46_TEMPLATE,
    MOSS_ANYPAINT_TEMPLATE,
    QWEN21_EDIT_TEMPLATE,
    ModelSpec,
)
from openfill.config import model_visible

from . import edit_plan, outpaint

SOFT = 0.70    # a run whose sharpest result is drawn under this share is said to be soft before it starts
SHOWN = 0.85   # a result drawn under this share shows its figure (Expand plans for 0.9 and lands at 0.86 or more)

EDIT_LINE = "This area will be drawn at {}. Select a smaller area for more detail."
WHOLE_LINE = "The whole picture will be drawn at {}. A smaller area comes out sharper."
GENERATE_LINE = "This picture will be drawn at {} and enlarged to fit. A smaller area comes out sharper."
GENERATE_TIP = "{model} draws this layer at {width} × {height} px."
EXPAND_LINE = "The new area will be drawn at {}. Expand in two smaller steps for more detail."
EXPAND_NOTICE = "The new area is deep, so it was drawn at {}. Add the space in two smaller steps for more detail."
ENLARGED = "A result drawn below 100% is enlarged to fit and looks soft at 100% zoom."
DRAWN = "Drawn at {} of the picture's resolution and enlarged to fit."
THUMB_TIP = "{} · drawn at {} of the picture's resolution"

# The size each edit model draws a crop at (App.generative_fill). The SDXL edits go by their profile's working size.
_DRAWN = {
    "fibo2_edit": workflow.fibo_trained_size,
    QWEN21_EDIT_TEMPLATE: workflow.qwen21_reference_size,
    FLUX3_KLEIN_EDIT_TEMPLATE: workflow.flux3_klein_size,
    H3_IMAGE_EDIT_TEMPLATE: workflow.h3_image_size,
    IDEOGRAM46_TEMPLATE: workflow.ideogram46_removal_size,
    MOSS_ANYPAINT_TEMPLATE: workflow.moss_anypaint_size,
}


def known(drawn) -> float | None:
    """``drawn`` as a share of the picture's resolution, or None where it is not a positive number."""
    if isinstance(drawn, bool) or not isinstance(drawn, (int, float)):
        return None
    return float(drawn) if math.isfinite(drawn) and drawn > 0 else None


def percent(share: float) -> int:
    """A share as the whole percentage the cards show: at least 1, at most 100."""
    return max(1, round(min(1.0, share) * 100))


def figure(drawn) -> str:
    """"58%" for a result drawn at 0.58 of the picture's resolution; "" where that is SHOWN or more, or not known."""
    share = known(drawn)
    if share is None or percent(share) >= round(SHOWN * 100):
        return ""
    return f"{percent(share)}%"


def caption(label: str, drawn) -> str:
    """"Qwen · 58%": a result's label and, where it shows, its figure."""
    return " · ".join(part for part in (label, figure(drawn)) if part)


def share_of(label: str, bounds, picture) -> float:
    """The selection's share of the picture: as measured (selection_advice.area_label: "33.3%", "<0.1%", ">99.9%"),
    else its box's share."""
    found = re.fullmatch(r"\s*([<>]?)\s*(\d+(?:\.\d+)?)\s*%\s*", str(label or ""))
    if found:
        return min(1.0, float(found.group(2)) / 100)
    width, height = picture
    return min(1.0, bounds[2] * bounds[3] / (width * height))


def edit_size(template: str, picture, selection, padding: float, *, profile: geometry.ModelProfile,
              full: bool = False) -> tuple[geometry.Rect, float] | None:
    """The crop an edit with ``template`` shows the model for a selection of the box ``selection`` (x, y, width,
    height) on a picture of ``picture`` (width, height), and the share of the picture's resolution it draws it at, as
    App.generative_fill sizes them on a shared engine: the box grown by ``padding`` times its longer side
    (geometry.context_rect, at least ``profile.min_context``), or for FIBO with Full image context (``full``) the whole
    picture, drawn at the model's own working size. None where the template is not an edit's or the size cannot be
    told."""
    if template not in workflow.SELECTION_EDIT_TEMPLATES:
        return None
    image = geometry.Rect(0, 0, int(picture[0]), int(picture[1]))
    target = geometry.Rect(*(int(value) for value in selection)).intersect(image)
    if target.is_empty():
        return None
    try:
        crop = image if full and template == "fibo2_edit" else geometry.context_rect(target, image, profile, padding)
        sized = _DRAWN.get(template)
        if sized is None:   # the SDXL edits
            return crop, min(1.0, geometry.working_size(crop.width, crop.height, profile).scale)
        width, height = sized(crop.width, crop.height)
    except ValueError:   # a shape the model refuses: the run says so itself
        return None
    return crop, min(1.0, width / crop.width, height / crop.height)


def edit_scale(template: str, picture, selection, padding: float, *, profile: geometry.ModelProfile,
               full: bool = False) -> float | None:
    """The share of the picture's resolution of ``edit_size``, or None."""
    sized = edit_size(template, picture, selection, padding, profile=profile, full=full)
    return None if sized is None else sized[1]


@dataclass(frozen=True)
class Preview:
    """What an Edit run draws at: each result's label and share, in the order they are made, and whether the selection
    is the whole picture."""

    steps: tuple[tuple[str, float], ...]
    whole: bool = False

    @property
    def best(self) -> float:
        """The sharpest result: Automatic makes several, and the artist keeps one."""
        return max((share for _label, share in self.steps), default=1.0)


@lru_cache(maxsize=64)
def edit_preview(picture, selection, share: float, model: str, models, full: bool = False,
                 context_percent: float = 100.0, prompt: str = "") -> Preview | None:
    """The Edit run's Preview for ``model`` (an engine model or Automatic) among ``models``, the visible Edit models as
    (id, template, profile). Automatic runs the steps of edit_plan.plan for ``prompt``, in its order and with their own
    settings: FIBO Preserve with the whole picture, FIBO Replace and the others with their padding. A model picked by
    hand runs with the saved FIBO context (``full``, ``context_percent``). A box drawn for something added "here" gets
    another plan, which needs the selection's pixels: not told here. None where it cannot be told."""
    entries = {ident: (template, profile) for ident, template, profile in models}
    whole = share >= edit_plan.WHOLE
    if model == edit_plan.AUTO_EDIT:
        planned = [(step.label or edit_plan.short_label(step.model), step.model, step.settings)
                   for step in edit_plan.plan(prompt, share, set(entries))]
    elif model in entries:
        planned = [("", model, {"fibo_context_mode": "full" if full else "local",
                                "fibo_context_percent": context_percent})]
    else:
        return None
    steps = []
    for label, ident, settings in planned:
        template, profile = entries[ident]
        fibo = template == "fibo2_edit"
        padding = (float(settings.get("fibo_context_percent", 100.0)) / 100 if fibo
                   else float(settings.get("context_padding", geometry.PROMPT_PADDING)))
        scale = edit_scale(template, picture, selection, padding, profile=profile,
                           full=fibo and settings.get("fibo_context_mode") == "full")
        if scale is None:
            return None
        steps.append((label, scale))
    return Preview(tuple(steps), whole) if steps else None


def edit_line(preview: Preview | None) -> tuple[str, str]:
    """The Edit card's line before a run whose sharpest result is drawn under SOFT, and its tooltip; ("", "") for any
    other run."""
    if preview is None or not preview.steps or preview.best >= SOFT:
        return "", ""
    line = (WHOLE_LINE if preview.whole else EDIT_LINE).format(f"{percent(preview.best)}%")
    if len(preview.steps) == 1:
        return line, ENLARGED
    return line, " · ".join(f"{label} {percent(share)}%" for label, share in preview.steps) + ". " + ENLARGED


def edit_models(app) -> dict[str, tuple[str, str]]:
    """The models Edit shows on this engine, from the inventory in memory, as id: (template, arch). Never asks the
    engine (App.installed_models would refresh it from the network)."""
    catalog = getattr(app, "catalog", ())
    if not isinstance(catalog, (list, tuple)):
        return {}
    return {entry.id: (entry.template or "", entry.arch) for entry in catalog
            if "fill" in entry.capabilities and model_visible(app.settings, entry.id, "edit")}


def line_for(app, pc, model: str, measured: str = "", active: str = "", prompt: str = "") -> tuple[str, str]:
    """The Edit card's soft line for the picture and selection in ``pc`` (the watcher's snapshot) and ``model``, with
    its tooltip: ("", "") off a shared engine (the managed one tiles and refines at full size), without a picture or a
    selection, for a cloud model (the provider's size is not known here) and where it cannot be told. ``measured`` is
    the selection's measured share (area_label), ``active`` the engine's active model, ``prompt`` the words typed
    (Automatic's order of edits follows them)."""
    try:
        settings = app.settings
        doc = pc.get("document") or {}
        bounds = pc.get("selection")
        picture = doc.get("width"), doc.get("height")
        if (settings.remote_fibo is not True or not bounds or len(bounds) != 4 or str(model).startswith("cloud:")
                or not all(isinstance(side, int) and side > 0 for side in picture)):
            return "", ""
        models = edit_models(app)
        if not models:
            return "", ""
        if model in ("", "active"):  # App.active_model_id, without asking the engine
            fill = [entry.id for entry in app.catalog if "fill" in entry.capabilities]
            model = active or (settings.active_model if settings.active_model in fill else next(iter(fill), ""))
        entries = tuple(sorted((ident, template, app.profile_for(ModelSpec(arch=arch, template=template)))
                               for ident, (template, arch) in models.items()))
        preview = edit_preview(picture, tuple(int(value) for value in bounds),
                               round(share_of(measured, bounds, picture), 4), model, entries,
                               settings.fibo_context_mode == "full", float(settings.fibo_context_percent),
                               " ".join(str(prompt or "").split()) if model == edit_plan.AUTO_EDIT else "")
        return edit_line(preview)
    except Exception:  # noqa: BLE001 - a hint before the run must never stop the card
        return "", ""


def outpaint_model(app) -> str | None:
    """The model an Expand runs with on a shared engine (Service._outpaint_model for Automatic, which an Expand always
    is there): the first of outpaint.MODELS that Edit shows. None off a shared engine or without one of them."""
    settings = getattr(app, "settings", None)
    if getattr(settings, "remote_fibo", False) is not True:
        return None
    shown = edit_models(app)
    return next((model for model in outpaint.MODELS if model in shown), None)


def expand_scale(size, margins, model: str) -> float | None:
    """The share of the picture's resolution an Expand of a picture of ``size`` by ``margins`` (left, top, right,
    bottom) draws the new area at with ``model``: its coarsest part (outpaint.plan on outpaint.framed). None where
    the margins make no band."""
    found = outpaint.framed(size, margins)
    if found is None:
        return None
    parts = outpaint.plan(found, outpaint.megapixels(model), sized=outpaint.working(model))
    return min((part.scale for part in parts), default=None)


def expand_line(share) -> str:
    """The Expand card's line before a run whose new area is drawn under SOFT, else ""."""
    share = known(share)
    return EXPAND_LINE.format(f"{percent(share)}%") if share is not None and share < SOFT else ""


def expand_notice(low: float) -> str:
    """Said with the results of an Expand (or an Edit of empty canvas) whose new area was drawn under SOFT."""
    return EXPAND_NOTICE.format(f"{percent(low)}%")


def generate_line(share) -> str:
    """The Generate card's line before a layer drawn under SOFT and enlarged to fit, else ""."""
    share = known(share)
    return GENERATE_LINE.format(f"{percent(share)}%") if share is not None and share < SOFT else ""


def generate_tip(drawn: dict) -> str:
    """The tooltip of that line: the size the model draws the layer at (generate_size.layer)."""
    return GENERATE_TIP.format(**drawn) + " " + ENLARGED


def preview(service, body) -> dict[str, str]:
    """The browser's Edit line (/api/edit/drawn): the Edit card's words for the model ``body`` names, against the
    picture in front (the watcher's snapshot) and the selection's measured share."""
    from .selection_advice import area_label

    pc = service.photocraft()
    app = service.app_for("fill") if hasattr(service, "routes") else service.app
    line, tip = line_for(app, pc, str(body.get("model") or "active"), area_label(getattr(service, "bridge", None), pc),
                         prompt=str(body.get("prompt") or ""))
    return {"line": line, "tip": tip}
