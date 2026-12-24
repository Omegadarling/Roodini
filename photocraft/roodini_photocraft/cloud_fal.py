# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""fal.ai: Generate (with references), Edit inside a selection, whole-picture instruction edits, Remove and Expand.

One synchronous POST to ``https://fal.run/<endpoint>`` (``sync_mode``, nothing stored on fal's side); the picture comes
back inline as a data URI, or as a link on fal.media fetched without the key. Pictures go inline as data URIs. Only the
endpoints listed here are ever called: a fal endpoint is always one of these fixed paths.

The 0.50 models (``_MODELS``) send exactly what 0.50 sent: a masked fill (white where the model paints) for Edit, Remove
and Expand, and ``image_size`` for Generate. The 0.51 models (``_ROUTES``) each name their way of asking:

- ``ratio`` (FLUX 3.1): ``aspect_ratio`` and a ``resolution`` tier instead of a size; words alone go to the model's
  text-to-image path, a picture or references to its edit path as ``image_urls`` (the canvas first, then references).
- ``banana`` (Nano Banana 3): as ``ratio``, and Edit or Remove inside a selection with ``mask_url`` (white edits) on
  ``image_urls[0]``. The canvas is padded to the ratio it is drawn at, so the result lines up.
- ``sized`` (FLUX 3 Klein, Seedream, Muse, Qwen Image 3, GPT Image 2.6): ``image_size`` {width, height} at the canvas's
  shape; edits as ``ratio``; GPT Image also edits inside a selection with ``mask_url`` (white edits), and is asked
  for an opaque background whenever it is sent the canvas.
- ``ideogram`` (Ideogram 4.6): ``image_url`` and ``mask_url``, black where it edits (Job.mask inverts), precise edits
  that keep every pixel outside the selection; ``reference_image_urls`` for references.
- ``erase`` (FLUX Erase, Ideogram Object Removal): ``image_url`` and ``mask_url`` (white is removed), no words.
- ``outpaint`` (FLUX 2 Pro Outpaint, Pixelcut, Bria): the kept rectangle and the margins to add around it.

Request fields, sizes and mask colours are from each endpoint's public schema (fal.ai/api/openapi, read 2026-12-20).
Checked live (2026-12-20): FLUX 3.1 and FLUX 3 Klein (Generate, and whole-picture edits with a reference),
Nano Banana 3 (Generate, and Edit inside a selection with nine references: white edits, the padded 16:9 shape kept),
FLUX Erase and FLUX 2 Pro Outpaint. Each answered ``images[0].url`` as a data URI (sync_mode); FLUX Erase rescales
its result to multiples of 32 (1456 x 720 came back 1440 x 704, lined up), which ``cm.aligned`` fits back. What was
not checked with a real call is said in the model's ``unconfirmed`` note. Checked live (2026-12-22): every other 0.51
model. GPT Image 2.6 answered masked edits with transparent areas, so an edit asks for an opaque background.
"""

from __future__ import annotations

import math

from PIL import Image, ImageOps

from . import cloud_models as cm

URL = "https://fal.run/"
RESULT_HOSTS = ("fal.media",)
_GEN = ("generate",)
_FILL = ("edit", "remove", "outpaint")
FILL = "fal-ai/flux-pro/v1/fill"  # takes no image_size: it draws at the picture's own
FLUX31 = "blackforestlabs/flux-3.1/text-to-image"
AUTOMATIC = {"generate": "fal-ai/flux-2-pro", **{task: FILL for task in _FILL}, "instruct": FLUX31}
_MODELS = {
    "fal-ai/flux-2-pro": ("FLUX.2 Pro", _GEN),
    "fal-ai/flux-2-max": ("FLUX.2 Max", _GEN),
    "fal-ai/flux-2-flex": ("FLUX.2 Flex", _GEN),
    "fal-ai/flux-2": ("FLUX.2 Dev", _GEN),
    "fal-ai/flux-2/klein/4b": ("FLUX.2 Klein 4B", _GEN),
    "fal-ai/flux-2/klein/9b": ("FLUX.2 Klein 9B", _GEN),
    "fal-ai/flux-pro/v1.1": ("FLUX.1.1 Pro", _GEN),
    "fal-ai/flux/dev": ("FLUX.1 Dev", _GEN),
    "fal-ai/flux/schnell": ("FLUX.1 Schnell", _GEN),
    "fal-ai/qwen-image": ("Qwen Image", _GEN),
    "fal-ai/qwen-image-2512": ("Qwen Image 2512", _GEN),
    "fal-ai/z-image/base": ("Z-Image Base", _GEN),
    "fal-ai/z-image/turbo": ("Z-Image Turbo", _GEN),
    FILL: ("FLUX.1 Fill Pro", _FILL),
    "fal-ai/flux-lora/inpainting": ("FLUX LoRA Inpainting", _FILL),
    "fal-ai/qwen-image-edit/inpaint": ("Qwen Image Inpaint", _FILL),
}

_FLUX31_SIZE = cm.SizeRule("ratios", ratios=("21:9", "2:1", "16:9", "3:2", "7:5", "4:3", "5:4", "1:1", "4:5", "3:4",
                                             "5:7", "2:3", "9:16", "1:2"),
                           tiers=(("1k", 1.6 * 1024 * 1024), ("2k", math.inf)))
# Nano Banana 3 takes any ratio string; these are the ones Google lists for its image models, plus fal's 4:1 and 1:4.
_BANANA_SIZE = cm.SizeRule("ratios", ratios=("21:9", "16:9", "3:2", "4:3", "5:4", "1:1", "4:5", "3:4", "2:3", "9:16",
                                             "4:1", "1:4"),
                           tiers=(("1K", 1.6 * 1024 * 1024), ("2K", math.inf)))
_KLEIN_SIZE = cm.SizeRule(low=256)
_IDEOGRAM_SIZE = cm.SizeRule(low=256, multiple=32)
_PNG = {"output_format": "png"}

# model id: (way of asking, edit path or None, fixed body fields, reference limits (least side, longest side, RGB)).
_ROUTES = {
    FLUX31: ("ratio", "blackforestlabs/flux-3.1/edit-image", {**_PNG, "enable_prompt_expansion": False}, (256, 4096)),
    "blackforestlabs/flux-3.1/fast/text-to-image": (
        "ratio", "blackforestlabs/flux-3.1/fast/edit-image", {**_PNG, "enable_prompt_expansion": False}, (256, 4096)),
    "blackforestlabs/flux-3/klein/text-to-image": (
        "sized", "blackforestlabs/flux-3/klein/edit-image", {**_PNG, "enable_prompt_expansion": False}, (64, 4096)),
    "google/nano-banana-3": ("banana", "google/nano-banana-3/edit", _PNG, (64, 4096)),
    "openai/gpt-image-2.6/sunburst/text-to-image": (
        "sized", "openai/gpt-image-2.6/sunburst/edit", {**_PNG, "quality": "medium"}, (64, 4096)),
    "openai/gpt-image-2.6/flare/text-to-image": (
        "sized", "openai/gpt-image-2.6/flare/edit", {**_PNG, "quality": "medium"}, (64, 4096)),
    "bytedance/seedream/v5.5/text-to-image": (
        "sized", "bytedance/seedream/v5.5/edit", {**_PNG, "watermark": False}, (64, 4096)),
    "meta/muse-image-2": ("sized", "meta/muse-image-2/edit", _PNG, (64, 4096)),
    "alibaba/qwen-image-3/text-to-image": (
        "sized", "alibaba/qwen-image-3/edit", {**_PNG, "enable_prompt_expansion": False}, (384, 2048, "RGB")),
    "ideogram/v4.6": ("ideogram", "ideogram/v4.6/edit", {"quality": "medium"}, (64, 4096)),
    "fal-ai/flux-pro/v1/erase": ("erase", None, _PNG, ()),
    "fal-ai/ideogram/object-removal": ("erase", None, {}, ()),
    "fal-ai/flux-2-pro/outpaint": ("outpaint", None, {**_PNG, "mode": "high", "auto_crop": False}, ()),
    "pixelcut/expand": ("outpaint", None, _PNG, ()),
    "bria/fibo-edit-1.5/expand": ("outpaint", None, {}, ()),
}
# Expand limits per endpoint: (most pixels on one side of the margins, least side of the kept picture).
_MARGINS = {"fal-ai/flux-2-pro/outpaint": (2048, 64), "pixelcut/expand": (2000, 128),
            "bria/fibo-edit-1.5/expand": (4096, 64)}


def _new():
    """The 0.51 models, newest of each family first. default_on: at most two per tool, the best and a cheap one."""
    generate_edit = ("generate", "instruct")
    model = cm.CloudModel
    return [
        model("fal", FLUX31, "FLUX 3.1 · best quality", generate_edit, references={"generate": 10, "instruct": 9},
              size=_FLUX31_SIZE, price="$0.03 at 1K, $0.06 at 2K", default_on=("generate",)),
        model("fal", "blackforestlabs/flux-3.1/fast/text-to-image", "FLUX 3.1 Fast · cheaper", generate_edit,
              references={"generate": 10, "instruct": 9}, size=_FLUX31_SIZE, price="$0.015 at 1K, $0.04 at 2K"),
        model("fal", "blackforestlabs/flux-3/klein/text-to-image", "FLUX 3 Klein · fast and cheap", generate_edit,
              references={"generate": 10, "instruct": 9}, size=_KLEIN_SIZE, seed=True, count=True,
              price="$0.009 at 1K, $0.014 at 2K", default_on=("generate", "edit")),
        model("fal", "google/nano-banana-3", "Nano Banana 3", ("generate", "edit", "instruct", "remove"),
              references={"generate": 10, "edit": 9, "instruct": 9}, size=_BANANA_SIZE, seed=True, count=True,
              price="Billed by tokens: about $0.045 at 1K, $0.09 with nine reference pictures", default_on=("edit",),
              unconfirmed="Checked live at 16:9 only; its other ratios are from Google's list."),
        model("fal", "openai/gpt-image-2.6/sunburst/text-to-image", "GPT Image 2.6 Sunburst", cm.TASKS,
              references={"generate": 16, "edit": 15, "instruct": 15}, count=True,
              price="Billed by tokens: $8 in, $30 out per million picture tokens"),
        model("fal", "openai/gpt-image-2.6/flare/text-to-image", "GPT Image 2.6 Flare", cm.TASKS,
              references={"generate": 16, "edit": 15, "instruct": 15}, count=True,
              price="Billed by tokens: $8 in, $30 out per million picture tokens"),
        model("fal", "bytedance/seedream/v5.5/text-to-image", "Seedream 5.5", generate_edit,
              references={"generate": 10, "instruct": 9}, count=True,
              price="$0.03 at 1K, $0.0525 at 2K; edits add $0.012 per picture sent"),
        model("fal", "ideogram/v4.6", "Ideogram 4.6 · lettering", ("generate", "edit", "instruct"),
              references={"edit": 3, "instruct": 4}, mask="black", size=_IDEOGRAM_SIZE, seed=True, count=True,
              price="$0.06 at medium quality, up to 2K",
              unconfirmed="Whole-picture edits and the price are from fal's docs, not checked live."),
        model("fal", "meta/muse-image-2", "Muse Image 2 · low cost", generate_edit,
              references={"generate": 10, "instruct": 9}, count=True, price="$0.01",
              unconfirmed="Reference pictures are from fal's docs, not checked live."),
        model("fal", "alibaba/qwen-image-3/text-to-image", "Qwen Image 3", generate_edit,
              references={"generate": 3, "instruct": 2}, seed=True, negative=True, count=True,
              price="Edits $0.04 at 1K, $0.075 at 2K",
              unconfirmed="The price of a new picture is not published."),
        model("fal", "fal-ai/flux-pro/v1/erase", "FLUX Erase · removes without words", ("remove",),
              price="$0.03 for the first megapixel, $0.004 for each more", default_on=("remove",)),
        model("fal", "fal-ai/ideogram/object-removal", "Ideogram Object Removal", ("remove",), price="$0.03"),
        model("fal", "fal-ai/flux-2-pro/outpaint", "FLUX 2 Pro Outpaint", ("outpaint",),
              price="$0.03 for the first megapixel, $0.015 for each more", default_on=("outpaint",)),
        model("fal", "pixelcut/expand", "Pixelcut Expand · cheapest", ("outpaint",), price="$0.02"),
        model("fal", "bria/fibo-edit-1.5/expand", "Bria Expand (FIBO Edit 1.5)", ("outpaint",), seed=True,
              price="$0.04"),
    ]


def catalog():
    return [cm.CloudModel("fal", model, name, tasks) for model, (name, tasks) in _MODELS.items()] + _new()


def _short(job):
    return job.model.name.split(" · ")[0]


def _reference(picture, limits):
    """A reference picture as a data URI, within the endpoint's sides (scaled up or down) and at most 1.5 MP, so ten
    of them still fit one request. "RGB": transparency flattened on grey, for an endpoint that refuses alpha."""
    least, longest, *flat = limits
    w, h = picture.size
    scale = min(1.0, math.sqrt(1536 * 1024 / (w * h)), longest / max(w, h))
    scale = max(scale, least / min(w, h))
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    if min(size) < least or max(size) > longest:
        raise ValueError("A reference picture is too long and narrow for this model. Crop it or choose another model.")
    if flat:
        return cm.data_uri(cm.pixels(picture, size))
    return cm.data_uri(picture if size == picture.size else picture.resize(size, Image.Resampling.LANCZOS))


def _url(result):
    """The picture's address: ``images[0].url`` or, for single-picture endpoints, ``image.url``."""
    if not isinstance(result, dict):
        raise ValueError(cm.NO_IMAGE)
    if any(result.get("has_nsfw_concepts") or []):
        raise ValueError(cm.NO_IMAGE)
    if "images" not in result and isinstance(result.get("image"), dict):
        return cm.required(result["image"].get("url"))
    return cm.first(result, "images", "url")


def _cost(client, result):
    usage = result.get("usage") if isinstance(result, dict) else None
    cost = usage.get("cost") if isinstance(usage, dict) else None
    if type(cost) in (int, float) and 0 <= cost <= 100:
        client.cost = (float(cost), None)


def _send(client, key, path, body):
    headers = {"Authorization": "Key " + key, "X-Fal-Store-IO": "0"}
    result = client.json(URL + path, headers=headers, data={**body, "sync_mode": True})
    url = _url(result)
    _cost(client, result)
    return client.image(url, hosts=RESULT_HOSTS)


def _drawn(client, job, result, shape):
    """A new picture drawn at a listed ratio, cropped to fill the canvas, with a note when the ratio differs."""
    a, b = map(float, shape.split(":"))
    if abs(math.log(job.size[0] * b / (job.size[1] * a))) > 0.005:
        client.notes.append(f"{_short(job)} draws set shapes, so it drew {shape}; "
                            f"Roodini fitted the result to {job.size[0]} × {job.size[1]}.")
    return cm.filled(result, job.size)


def _whole(client, job, result):
    """A whole-picture edit from a model that may keep only a nearby shape: aligned when it kept the canvas's shape,
    otherwise cropped to fill it, with a note (the result is one layer over the whole picture)."""
    try:
        return cm.aligned(result, job.size)
    except ValueError:
        client.notes.append(f"{_short(job)} returned another shape; Roodini fitted it to "
                            f"{job.size[0]} × {job.size[1]}.")
        return cm.filled(result, job.size)


def _boxed(job, shape):
    """Nano Banana edits inside a selection: the canvas padded with grey (and the mask with kept pixels) to the ratio
    it draws at, so its result lines up. Returns the picture, the mask and where the canvas lies in them."""
    w, h = cm.FREE.frame(job.size)
    a, b = map(float, shape.split(":"))
    big = (w, max(h, round(w * b / a))) if w * b >= h * a else (max(w, round(h * a / b)), h)
    left, top = (big[0] - w) // 2, (big[1] - h) // 2
    box = (left, top, left + w, top + h)
    picture = Image.new("RGB", big, (128, 128, 128))
    picture.paste(cm.pixels(job.picture, (w, h)), box[:2])
    mask = Image.new("L", big, 0 if job.model.mask == "white" else 255)
    mask.paste(job.mask((w, h)), box[:2])
    return picture, mask, box


def _pictures(job, limits, work):
    """The pictures an edit path takes: the canvas first (at ``work``) when there is one, then the references."""
    urls = [cm.data_uri(cm.pixels(job.picture, work))] if job.picture is not None else []
    return urls + [_reference(r, limits) for r in job.references]


def _ratio(client, key, job, style, edit, fixed, limits):
    rule = job.model.size
    shape, tier = rule.ratio(job.size), rule.tier(job.size)
    body = {**fixed, "prompt": job.prompt, "resolution": tier}
    if job.task == "generate" and not job.references:
        return _drawn(client, job, _send(client, key, job.model.model, {**body, "aspect_ratio": shape}), shape)
    if job.task == "generate":
        body.update(aspect_ratio=shape, image_urls=[_reference(r, limits) for r in job.references])
        return _drawn(client, job, _send(client, key, edit, body), shape)
    if job.task == "instruct":
        body.update(aspect_ratio="auto", image_urls=_pictures(job, limits, cm.FREE.frame(job.size)))
        return _whole(client, job, _send(client, key, edit, body))
    if style != "banana":
        raise ValueError(cm.UNSUPPORTED)
    picture, mask, box = _boxed(job, shape)
    refs = [_reference(r, limits) for r in job.references]
    body.update(aspect_ratio=shape, image_urls=[cm.data_uri(picture), *refs], mask_url=cm.data_uri(mask))
    result = cm.aligned(_send(client, key, edit, body), picture.size)
    return result.resize(job.size, Image.Resampling.LANCZOS, box=box)


def _sized(client, key, job, edit, fixed, limits):
    work = job.model.size.frame(job.size)
    body = {**fixed, "prompt": job.prompt, "image_size": {"width": work[0], "height": work[1]}}
    if job.task == "generate" and not job.references:
        return cm.aligned(_send(client, key, job.model.model, body), job.size)
    body["image_urls"] = _pictures(job, limits, work)
    if job.picture is not None and job.model.model.startswith("openai/"):
        body["background"] = "opaque"  # "auto" left parts of an edit transparent (live check, 2026-12-22)
    if job.task in cm.MASKED:
        body["mask_url"] = cm.data_uri(job.mask(work))
    return cm.aligned(_send(client, key, edit, body), job.size)


def _ideogram(client, key, job, edit, fixed, limits):
    work = job.model.size.frame(job.size)
    body = {**fixed, "prompt": job.prompt}
    if job.task == "generate":
        body.update(image_size={"width": work[0], "height": work[1]}, enable_prompt_expansion=False)
        return cm.aligned(_send(client, key, job.model.model, body), job.size)
    body["image_url"] = cm.data_uri(cm.pixels(job.picture, work))
    if job.references:
        body["reference_image_urls"] = [_reference(r, limits) for r in job.references]
    if job.task == "edit":
        mask = job.mask(work)
        if mask.getextrema() != (0, 255):
            raise ValueError("Ideogram 4.6 needs part of the picture outside the selection. Make the selection "
                             "smaller, or edit the whole picture.")
        # Precise edits restore every pixel outside the region they edit, at the picture's own size.
        body.update(mask_url=cm.data_uri(mask), edit_precision="high", context_window="auto")
    else:
        body["edit_precision"] = "regular"
    return cm.aligned(_send(client, key, edit, body), job.size)


def _erase(client, key, job, fixed):
    work = job.model.size.frame(job.size)
    body = {**fixed, "image_url": cm.data_uri(cm.pixels(job.picture, work)), "mask_url": cm.data_uri(job.mask(work))}
    return cm.aligned(_send(client, key, job.model.model, body), job.size)


def kept(job):
    """The rectangle of the picture an Expand keeps, at the canvas's size: everything the selection leaves out."""
    protected = ImageOps.invert(job.selection)
    bounds = protected.getbbox()
    if not bounds or protected.crop(bounds).getextrema() != (255, 255) or bounds == (0, 0, *job.size):
        raise ValueError(f"{_short(job)} expands a rectangular picture surrounded by empty canvas. "
                         "For other shapes choose FLUX.1 Fill Pro.")
    return bounds


def _outpaint(client, key, job, fixed):
    bounds = kept(job)
    work = job.model.size.frame(job.size)
    sx, sy = work[0] / job.size[0], work[1] / job.size[1]
    left, top = round(bounds[0] * sx), round(bounds[1] * sy)
    right, bottom = round(bounds[2] * sx), round(bounds[3] * sy)
    sides = {"left": left, "top": top, "right": work[0] - right, "bottom": work[1] - bottom}
    most, least = _MARGINS[job.model.model]
    if min(right - left, bottom - top) < least or max(sides.values()) > most:
        raise ValueError(f"The picture or its margins are outside {_short(job)}'s expansion limits.")
    source = cm.data_uri(cm.pixels(job.picture.crop(bounds), (right - left, bottom - top)))
    path = job.model.model
    if path == "fal-ai/flux-2-pro/outpaint":
        body = {**fixed, "image_url": source, **{"expand_" + side: n for side, n in sides.items()}}
    elif path == "pixelcut/expand":
        body = {**fixed, "image_url": source, **sides}
    else:
        body = {**fixed, "image_url": source, "canvas_size": list(work), "original_image_location": [left, top],
                "prompt": job.prompt}
    return cm.aligned(_send(client, key, path, body), job.size)


def _legacy(client, key, job):
    """The 0.50 models: exactly the request 0.50 sent."""
    work = job.model.size.frame(job.size)
    headers = {"Authorization": "Key " + key, "X-Fal-Store-IO": "0"}
    body = {"prompt": job.prompt, "output_format": "png", "sync_mode": True}
    path = job.model.model
    if path != FILL:
        body["image_size"] = {"width": work[0], "height": work[1]}
    if job.picture is not None:
        body["image_url"] = cm.data_uri(cm.pixels(job.picture, work))
        body["mask_url"] = cm.data_uri(job.mask(work))
    result = client.json(URL + path, headers=headers, data=body)
    if any(result.get("has_nsfw_concepts") or []):
        raise ValueError(cm.NO_IMAGE)
    return cm.aligned(client.image(cm.first(result, "images", "url"), hosts=RESULT_HOSTS), job.size)


def request(client, key, job):
    if job.model.model in _MODELS:
        return _legacy(client, key, job)
    if job.model.model not in _ROUTES:
        raise ValueError(cm.UNSUPPORTED)
    style, edit, fixed, limits = _ROUTES[job.model.model]
    job.model.size.check(job.size)
    if style in ("ratio", "banana"):
        return _ratio(client, key, job, style, edit, fixed, limits)
    if style == "sized":
        return _sized(client, key, job, edit, fixed, limits)
    if style == "ideogram":
        return _ideogram(client, key, job, edit, fixed, limits)
    if style == "erase":
        return _erase(client, key, job, fixed)
    return _outpaint(client, key, job, fixed)
