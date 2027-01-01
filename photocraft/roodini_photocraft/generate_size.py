# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Resolve new-image proportions against the same working sizes used by text_to_image."""

from __future__ import annotations

import math
from functools import lru_cache

from roodini import geometry, workflow
from roodini.backend import ModelSpec
from roodini.config import model_visible

from . import generate

_LANDSCAPE = ("5:4", "4:3", "3:2", "16:10", "16:9", "2:1", "21:9", "2.39:1", "3:1", "4:1")
RATIOS = ("1:1", *_LANDSCAPE, *(":".join(reversed(r.split(":"))) for r in _LANDSCAPE))
MP = 1_000_000
# The shapes with a word for each: 21 rows of figures told nobody which of them is upright, or as a postcard is.
SHAPES = (("1:1", "Square 1:1"), ("4:5", "Upright 4:5, a post"), ("3:4", "Upright 3:4, a page"), ("2:3", "Upright 2:3, a postcard"), ("9:16", "Upright 9:16, a phone"),
          ("4:3", "Wide 4:3, a slide"), ("3:2", "Wide 3:2, a photo"), ("16:9", "Wide 16:9, a screen"), ("21:9", "Wide 21:9, a movie"))


def menu(now: str) -> list[tuple[str, str]]:
    """(ratio, words) for the menu: the shapes with a word, and the one in use ``now`` if it is another."""
    return [*SHAPES, *([] if now in dict(SHAPES) else [(now, short(now))])]


def others(now: str) -> list[str]:
    return [ratio for ratio in RATIOS if ratio not in dict(menu(now))]


def short(ratio: str) -> str:
    """"Upright 2:3", for the button."""
    wide, high = map(float, ratio.split(":"))
    return f"{'Square' if wide == high else 'Wide' if wide > high else 'Upright'} {ratio}"


def parse(ratio, megapixels):
    if ratio not in RATIOS:
        raise ValueError("Choose a listed aspect ratio.")
    try:
        value = float(str(megapixels).strip().replace(",", "."))
    except ValueError:
        value = 0
    if not math.isfinite(value) or value <= 0:
        raise ValueError("Enter a positive megapixel value, such as 1.5.")
    return value


@lru_cache(maxsize=512)
def _grid(ratio, area, multiple, low, high):
    """Choose both sides together. Keep portrait rotations symmetric, even at 4:1."""
    a, b = map(float, ratio.split(":"))
    aspect = max(a, b) / min(a, b)
    x = math.sqrt(area * aspect) / multiple
    y = math.sqrt(area / aspect) / multiple
    candidates = []
    for w in range(max(1, round(x) - 2), round(x) + 3):
        for h in range(max(1, round(y) - 2), round(y) + 3):
            pixels = w * h * multiple**2
            if not (h <= w <= h * workflow.TXT2IMG_MAX_RATIO and low <= pixels <= high):
                continue
            # Keep the requested shape close while fitting the pixel budget.
            score = 2 * math.log((w / h) / aspect)**2 + math.log(pixels / area)**2
            candidates.append((score, w * multiple, h * multiple))
    if not candidates:
        raise ValueError("No supported dimensions for this model. Try another ratio.")
    _, width, height = min(candidates)
    return (width, height) if a >= b else (height, width)


def dimensions(app, spec, ratio, megapixels, name=""):
    value = parse(ratio, megapixels)
    rule = workflow.TXT2IMG_SIZES.get(spec.effective_template)
    if rule:
        low, high, step = rule.low, rule.high, rule.multiple
        area = min(high, max(low, value * MP))
        slack = workflow.TXT2IMG_AREA_SLACK
        w, h = _grid(ratio, area, step, low * (1 - slack), high * (1 + slack))
    else:
        # Managed checkpoints use side limits rather than an area range.
        profile = app.profile_for(spec)
        step = profile.multiple
        a, b = map(float, ratio.split(":"))
        aspect = max(a, b) / min(a, b)
        high = profile.max_side**2 / aspect
        low = min(high, profile.min_side**2 * aspect)
        area = min(high, max(low, value * MP))
        w, h = _grid(ratio, area, step, 1, math.inf)
        size = geometry.working_size(w, h, profile)
        w, h = size.width, size.height
    return {"width": w, "height": h, "megapixels": w * h / MP, "step": step,
            "minMP": low / MP, "maxMP": high / MP, "model": name}


def resolve(app, model, ratio, megapixels, *, prompt="", references=0, rows=None):
    """Use the current engine's inventory. Never rescan a server on a keystroke."""
    if str(model).startswith("cloud:"):
        if references:
            from . import cloud_models

            known = cloud_models.find(model)
            if known is None or known.max_references("generate") < references:
                raise ValueError("Remove the references or choose a model that accepts them.")
        value = parse(ratio, megapixels)
        a, b = map(float, ratio.split(":"))
        if max(a, b) > 3 * min(a, b) and not model.startswith("cloud:openrouter:"):
            raise ValueError("Choose a cloud image ratio between 1:3 and 3:1.")
        # The adapter fits the returned raster to this canvas. No engine lookup
        # or new credential lookup is needed while someone types a size.
        low, high, step = 1024**2, 1536 * 1024, 16
        w, h = _grid(ratio, min(high, max(low, value * MP)), step, low, high)
        if not model.startswith("cloud:openrouter:"):
            w, h = min(w, 3 * h), min(h, 3 * w)
        return {"width": w, "height": h, "megapixels": w * h / MP, "step": step,
                "minMP": low / MP, "maxMP": high / MP, "model": "Cloud canvas"}
    spec, name = _engine_model(app, model, prompt, references, rows)
    return dimensions(app, spec, ratio, megapixels, name)


def _engine_model(app, model, prompt, references, rows):
    """(spec, name) of the engine's model a Generate job with ``model`` runs."""
    catalog = getattr(app, "catalog", ())
    if not isinstance(catalog, (list, tuple)):
        catalog = ()
    if rows is None and not app.settings.remote_fibo and model in ("active", "", generate.AUTO):
        catalog = app.installed_models(generate.CAPABILITY)
    entries = {e.id: e for e in catalog if generate.CAPABILITY in e.capabilities}
    if rows is None:
        rows = {key: {"name": e.name, "template": e.template,
                      "generateReferenceLimit": workflow.generate_reference_limit(e)}
                for key, e in entries.items() if model_visible(app.settings, key, generate.KIND)}
    if model in ("active", "", generate.AUTO):
        available = [key for key, row in rows.items()
                     if not references or row.get("generateReferenceLimit", 0) >= references]
        model = (generate.choose(available, prompt) if model == generate.AUTO else generate.default_model(available))
    if model not in rows:
        raise ValueError("Choose an available Generate model for these references.")
    row = rows[model]
    entry = entries.get(model)
    if entry:
        spec = ModelSpec(arch=entry.arch, template=entry.template or "")
    else:
        # The native panel can briefly show the previous engine inventory during refresh.
        # Use its template for a provisional preview. The job resolves again before rendering.
        if row.get("template") not in workflow.TXT2IMG_SIZES:
            raise ValueError("Waiting for the selected model’s size limits.")
        spec = ModelSpec(template=row["template"])
    return spec, row.get("name", model)


def crop_note(app, model, width, height, *, prompt="", references=0, rows=None):
    """The Generate card's line for a selection or canvas longer than the model draws, which the picture is cropped
    to fill (``workflow.txt2img_crops``). Empty for any other area, for a cloud model and for a checkpoint, which draws
    any shape."""
    if min(width, height) < 1 or not workflow.txt2img_crops(width, height) or str(model).startswith("cloud:"):
        return ""
    try:
        spec, _name = _engine_model(app, model, prompt, references, rows)
        size = workflow.txt2img_size(spec, width, height, crop=True)
    except ValueError:
        return ""
    if size is None:
        return ""
    shape = f"{round(2 * max(size) / min(size)) / 2:g}"
    wide = width > height
    return (f"This area is very {'wide' if wide else 'tall'}. Roodini draws a "
            f"{shape + ':1' if wide else '1:' + shape} picture and crops it to fit.")


def layer(app, model, width, height, *, prompt="", references=0, rows=None):
    """What Generate draws for a layer of ``width`` x ``height`` (the canvas or the selection), as App.text_to_image
    asks for it: {"width", "height", "share", "model"}, ``share`` being how much of the layer's resolution the picture
    has (a smaller one is enlarged to fit; for a long area cropped to fit, along its length). None for a cloud model,
    whose size is the provider's, and while the model or its size rule is not known yet."""
    if min(width, height) < 1 or str(model).startswith("cloud:"):
        return None
    try:
        spec, name = _engine_model(app, model, prompt, references, rows)
        # Only an editor that crops a long area to fit is given the larger picture that covers it (crops_long_boxes).
        size = workflow.txt2img_size(spec, width, height,
                                     crop=bool(getattr(getattr(app, "io", None), "crops_long_boxes", False)))
        if size is None:
            work = geometry.working_size(width, height, app.profile_for(spec))
            size = work.width, work.height
    except ValueError:
        return None
    return {"width": size[0], "height": size[1], "share": min(1.0, size[0] / width, size[1] / height), "model": name}


def caption(plan, *, compact=False):
    """The size line for a new picture: its pixels and megapixels. The model's step ("16 px steps") is left out, as
    it told the artist nothing to act on; ``compact`` cards once left it out too."""
    return f"{plan['width']} × {plan['height']}  ·  {plan['megapixels']:.2f} MP"


def preview(service, body):
    from .engine_routes import mode_for

    kind = body.get("kind", generate.KIND)
    if kind not in (generate.KIND, "txt2img"):
        raise ValueError("Choose Generate to set image size.")
    app = service.app_for(mode_for(kind))
    source = app.settings.fibo_source if app.settings.remote_fibo else ""
    if body.get("engineSource", source) != source:
        raise ValueError("The computer changed. Check the current model.")
    count = body.get("referenceCount", 0)
    if type(count) is not int or count < 0:
        raise ValueError("Invalid reference count.")
    return resolve(app, str(body.get("model") or "active"), body.get("ratio"), body.get("megapixels"),
                   prompt=str(body.get("prompt", "")), references=count)
