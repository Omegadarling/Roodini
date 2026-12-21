# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""OpenRouter: Generate (with reference pictures) and whole-picture instruction edits through its Images endpoint.

Every model goes through one endpoint, ``POST https://openrouter.ai/api/v1/images`` (cloud_advice.generate): the
prompt, the nearest of the model's aspect ratios, a resolution tier, and pictures as ``input_references`` (data
URIs). For an instruction edit the canvas is the first picture (the one the model edits: "input_image_role": "edit"
in OpenRouter's model list), then the artist's references. The canvas is sent padded with grey to the ratio asked
for, and the margins are cropped off the result, so it lines up with the picture under it. The result comes back
inline (``data[0].b64_json``); ``usage.cost`` says what it cost.

The models, their ratios, resolutions, reference limits and prices are from OpenRouter's public model list
(``/api/v1/images/models`` and each model's ``/endpoints``, read 2026-12-20). The four
starters are the models 0.50 offered: what they send for Generate is unchanged. ``discovered`` describes a model from
OpenRouter's public list, which cloud_catalog validates field by field first: words only, Generate only.

Automatic's OpenRouter route calls cloud_advice.generate itself (cloud_jobs), so ``AUTOMATIC`` is empty here.
"""

from __future__ import annotations

import math
import re

from PIL import Image

from . import cloud_advice, cloud_http
from . import cloud_models as cm

# FLUX 3.1's edit inside a selection sends the selection as a "mask" through OpenRouter's passthrough options for
# Black Forest Labs. Its shape (a data URL in provider.options) and its colours (white = change, as FLUX Fill) are
# from OpenRouter's documentation in passing only, so the task is hidden until a live check confirms it.
OFFER_UNCONFIRMED = False

# The 0.50 starters: words only then; they all accept text-only prompts and the same 1K aspect ratios.
STARTERS = {
    "google/gemini-nano-banana-3": "Nano Banana 3",
    "google/gemini-nano-banana-2.1": "Nano Banana 2.1",
    cloud_advice.IMAGE_MODEL: "Nano Banana 2 (Gemini 3.1 Flash Image)",
    "google/gemini-3.1-flash-lite-image": "Nano Banana 2 Lite (Gemini 3.1 Flash Lite Image)",
}
AUTOMATIC = {}

_FLUX = ("21:9", "2:1", "16:9", "3:2", "7:5", "4:3", "5:4", "1:1", "4:5", "3:4", "5:7", "2:3", "9:16", "1:2", "9:21")
_GPT = ("1:1", "3:2", "2:3", "4:3", "3:4", "16:9", "9:16", "21:9", "4:5", "5:4", "2:1", "1:2", "3:1", "1:3")
_SEEDREAM = ("1:1", "1:2", "2:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "9:19.5", "19.5:9",
             "9:20", "20:9", "9:21", "21:9")
_WIDE = ("1:1", "1:2", "1:3", "1:4", "2:1", "2:3", "3:1", "2.35:1", "3:2", "3:4", "4:1", "4:3", "4:5", "5:2", "5:4",
         "5:7", "7:5", "9:16", "16:9", "9:19.5", "19.5:9", "9:20", "20:9", "9:21", "21:9")  # Muse Image 2
_MINIMAX = tuple(r for r in _WIDE if r not in ("1:4", "4:1"))
_MAI = ("1:1", "4:3", "3:4", "16:9", "9:16", "3:2", "2:3")
_QWEN = ("1:1", "1:2", "1:4", "2:1", "2:3", "3:2", "3:4", "4:1", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9", "9:21")
_KREA = ("1:1", "4:3", "3:2", "16:9", "4:5", "2:3", "9:16")
# A canvas up to about 1.6 MP is drawn at 1K, a larger one at 2K (never 4K: the price climbs fast).
_TWO_TIERS = (("1K", 1.6 * 1024 * 1024), ("2K", math.inf))
# The most pixels a picture is sent at for each tier (the canvas of an edit), and per reference.
_SEND = {"1K": 1024 * 1024, "2K": 2048 * 2048}
_REFERENCE_PIXELS = 1024 * 1024
_ALL_REFERENCE_PIXELS = 10 * 1024 * 1024
_SMALLEST_SIDE = 256  # FLUX 3 refuses a picture with a shorter side (OpenRouter's model list)
_GREY = (128, 128, 128)
_FROM_LIST = "OpenRouter's model list"


def _size(ratios, resolution):
    if not ratios:
        return cm.SizeRule(longest=float("inf"))
    return cm.SizeRule("ratios", ratios=tuple(ratios), tiers=((resolution, float("inf")),) if resolution else (),
                       longest=float("inf"))


def _model(model, name, ratios, tiers, references, *, tasks=("generate", "instruct"), output_format="png",
           supports_n=True, price="", default_on=(), unconfirmed="", seed=False, **options):
    """A curated model: ``references`` is the most pictures it takes in all (an edit's canvas is one of them)."""
    refs = {"generate": references, "instruct": references - 1, "edit": references - 1}
    rule = cm.SizeRule("ratios", ratios=ratios, tiers=tiers, longest=float("inf"))
    return cm.CloudModel("openrouter", model, name, tasks, references={t: refs[t] for t in tasks}, size=rule,
                         seed=seed, price=price, default_on=default_on, unconfirmed=unconfirmed,
                         options={"ratios": ratios, "output_format": output_format, "supports_n": supports_n,
                                  **options})


def catalog():
    ratios = tuple(cloud_advice.IMAGE_RATIOS)
    # Best-of: Nano Banana 3's Generate only, the request 0.50 sent. Its whole-picture edit and FLUX 3 Klein are kept
    # out of the menus until a live check passes: the checks of 2026-12-20 could not run, as
    # OpenRouter refused the saved key (HTTP 401) before reading the request.
    starters = {
        "google/gemini-nano-banana-3": dict(price="$30 per 1M output picture tokens", default_on=("generate",)),
        "google/gemini-nano-banana-2.1": dict(price="$30 per 1M output picture tokens"),
        cloud_advice.IMAGE_MODEL: dict(price="$60 per 1M output picture tokens"),
        "google/gemini-3.1-flash-lite-image": dict(price="$30 per 1M output picture tokens"),
    }
    models = [cm.CloudModel("openrouter", model, name, ("generate", "instruct"),
                            references={"generate": 14, "instruct": 13}, size=_size(ratios, "1K"),
                            unconfirmed=("Reference pictures and whole-picture edits are from " + _FROM_LIST
                                         + ", not checked live."),
                            options={"ratios": ratios, "resolution": "1K", "supports_n": True}, **starters[model])
              for model, name in STARTERS.items()]
    flux_tasks = ("generate", "edit", "instruct") if OFFER_UNCONFIRMED else ("generate", "instruct")
    models += [
        _model("black-forest-labs/flux-3-1-image", "FLUX 3.1 · best quality", _FLUX, _TWO_TIERS, 10,
               tasks=flux_tasks, quality="high", smallest=_SMALLEST_SIDE, price="$0.0225 at 1K, $0.045 at 2K",
               unconfirmed=("Reference pictures and whole-picture edits are from " + _FROM_LIST
                            + (". Edit inside a selection (its mask) is from the docs in passing." if OFFER_UNCONFIRMED
                               else "."))),
        _model("black-forest-labs/flux-3-image-klein", "FLUX 3 Klein · fast and cheap", _FLUX, _TWO_TIERS, 10,
               seed=True, smallest=_SMALLEST_SIDE, price="$0.009 at 1K, $0.014 at 2K",
               unconfirmed="Reference pictures and whole-picture edits are from " + _FROM_LIST + "."),
        _model("bytedance-seed/seedream-5-5", "Seedream 5.5", _SEEDREAM, _TWO_TIERS, 10,
               price="$0.02 (larger up to $0.035), plus $0.008 per picture sent",
               unconfirmed="Reference pictures, whole-picture edits and the 2K price are from " + _FROM_LIST + "."),
        _model("meta/muse-image-2", "Muse Image 2 · low cost", _WIDE, _TWO_TIERS, 10, price="$0.01",
               unconfirmed="Reference pictures and whole-picture edits are from " + _FROM_LIST + "."),
        _model("minimax/minimax-h3-image", "MiniMax H3", _MINIMAX, _TWO_TIERS, 16,
               price="$3.80 per 1M output picture tokens",
               unconfirmed="Reference pictures and whole-picture edits are from " + _FROM_LIST + "."),
        _model("minimax/minimax-h3-image-highspeed", "MiniMax H3 Highspeed · fast", _MINIMAX, _TWO_TIERS, 16,
               price="$7.60 per 1M output picture tokens",
               unconfirmed="Reference pictures and whole-picture edits are from " + _FROM_LIST + "."),
        _model("qwen/qwen-image-2.1-pro", "Qwen Image 2.1 Pro", _QWEN, _TWO_TIERS, 10, output_format=None, seed=True,
               price="$0.046 at 1K or 2K",
               unconfirmed="Reference pictures and whole-picture edits are from " + _FROM_LIST + "."),
        _model("microsoft/mai-image-2.7", "MAI-Image-2.7", _MAI, (), 5, output_format=None,
               price="$34 per 1M output picture tokens",
               unconfirmed="Reference pictures and whole-picture edits are from " + _FROM_LIST + "."),
        _model("microsoft/mai-image-2.7-flash", "MAI-Image-2.7 Flash · fast", _MAI, (), 5, output_format=None,
               price="$10 per 1M output picture tokens",
               unconfirmed="Reference pictures and whole-picture edits are from " + _FROM_LIST + "."),
        _model("openai/gpt-image-2.6-sunburst", "GPT Image 2.6 Sunburst", _GPT, (), 16,
               price="Tokens: $8 per 1M picture in, $30 per 1M out",
               unconfirmed="Reference pictures and whole-picture edits are from " + _FROM_LIST + "."),
        _model("openai/gpt-image-2.6-flare", "GPT Image 2.6 Flare", _GPT, (), 16,
               price="Tokens: $8 per 1M picture in, $30 per 1M out",
               unconfirmed="Reference pictures and whole-picture edits are from " + _FROM_LIST + "."),
        # K3 Edit needs at least one picture, so it only edits (the canvas is always the first one).
        _model("krea/k3-edit", "Krea K3 Edit", _KREA, _TWO_TIERS, 8, tasks=("instruct",), output_format=None,
               supports_n=False, seed=True, price="$0.03 plus $0.02 per picture sent (2K: $0.06 plus $0.07)",
               unconfirmed="Whole-picture edits are from " + _FROM_LIST + "."),
    ]
    return models


def discovered(model, name, ratios, resolution, output_format, supports_n):
    """A model from OpenRouter's public list, from fields cloud_catalog has already validated."""
    return cm.CloudModel("openrouter", model, name, ("generate",), size=_size(ratios, resolution),
                         unconfirmed="Listed by OpenRouter; not checked by Roodini.",
                         options={"ratios": tuple(ratios), "resolution": resolution, "output_format": output_format,
                                  "supports_n": supports_n})


# Plain words for the HTTP statuses OpenRouter documents. Nothing of the reply is kept.
_STATUS = {
    400: "OpenRouter refused the request for this model.",
    401: "OpenRouter refused the key. Check it in Cloud services.",
    402: "OpenRouter needs more credits for this model.",
    403: "OpenRouter refused the request (moderation or an account limit).",
    408: "OpenRouter took too long. Try again.",
    429: "OpenRouter is busy. Try again in a moment.",
    502: "The model's provider did not finish the picture. Try again or choose another model.",
    503: "No provider of this model is available on OpenRouter now. Try again or choose another model.",
}


def _plain_error(exc):
    found = re.fullmatch(r"Provider returned HTTP (\d{3})\.", str(exc))
    words = _STATUS.get(int(found.group(1))) if found else None
    return cloud_http.CloudError(words) if words else exc


def _scaled(size, most, smallest=0):
    """``size`` scaled to at most ``most`` pixels (never larger), and up to a shortest side of ``smallest``."""
    w, h = size
    scale = min(1.0, math.sqrt(most / (w * h)))
    if smallest and min(w, h) * scale < smallest:
        # Raised so the shorter side is exactly ``smallest``.
        return (smallest, max(smallest, round(h * smallest / w))) if w <= h else \
            (max(smallest, round(w * smallest / h)), smallest)
    return max(1, math.floor(w * scale)), max(1, math.floor(h * scale))


def _padded(ratio, size):
    """The canvas grown to the ratio (width, height), and where the canvas sits in it (left, top)."""
    x, y = map(float, ratio.split(":"))
    w, h = size
    if w * y < h * x:
        grown = (max(w, round(h * x / y)), h)
    else:
        grown = (w, max(h, round(w * y / x)))
    return grown, ((grown[0] - w) // 2, (grown[1] - h) // 2)


def _reference(image, most, smallest):
    """A reference picture as a PNG data URI, at most ``most`` pixels; transparency kept."""
    size = _scaled(image.size, most, smallest)
    picture = image if size == image.size else image.resize(size, Image.Resampling.LANCZOS)
    return cm.data_uri(picture)


def request(client, key, job):
    model = job.model
    options = model.options
    resolution = model.size.tier(job.size) or None
    smallest = options.get("smallest", 0)
    extra = {"quality": options["quality"]} if options.get("quality") else {}
    pictures, size, place = [], job.size, None
    if job.picture is not None:
        # An edit: the canvas first, grown with grey to the ratio the model draws, so the result lines up.
        ratio = model.size.ratio(job.size)
        size, place = _padded(ratio, job.size)
        sent = _scaled(size, _SEND.get(resolution, _SEND["1K"]), smallest)
        canvas = Image.new("RGB", size, _GREY)
        canvas.paste(cm.pixels(job.picture, job.size), place)
        pictures.append(cm.data_uri(canvas.resize(sent, Image.Resampling.LANCZOS) if sent != size else canvas))
        if size != job.size:
            client.notes.append(f"OpenRouter draws {ratio} pictures: Roodini sent the picture with grey margins to "
                                "that shape and cut them off the result.")
        if job.task == "edit":
            # The selection in the model's own colours; the margins are kept, as everything outside it.
            keep = 0 if model.mask == "white" else 255
            mask = Image.new("L", size, keep)
            mask.paste(job.mask(), place)
            mask = mask.resize(sent, Image.Resampling.BOX) if sent != size else mask
            if model.mask == "white":
                mask = mask.point([0] + [255] * 255)
            else:
                mask = mask.point([0] * 255 + [255])
            extra["provider"] = {"options": {"black-forest-labs": {"mask": cm.data_uri(mask)}}}
    if job.references:
        each = min(_REFERENCE_PIXELS, _ALL_REFERENCE_PIXELS // len(job.references))
        pictures += [_reference(r, each, smallest) for r in job.references]
    try:
        result = cloud_advice.generate(key, job.prompt, size, client, model=model.model,
                                       ratios=list(options["ratios"]), resolution=resolution,
                                       output_format=options.get("output_format"), supports_n=options["supports_n"],
                                       references=pictures, extra=extra)
    except cloud_http.CloudError as exc:
        raise _plain_error(exc) from None
    if place is None:
        return cm.filled(result, job.size)
    result = cm.aligned(result, size)
    return result.crop((place[0], place[1], place[0] + job.size[0], place[1] + job.size[1]))
