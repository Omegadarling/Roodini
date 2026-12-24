# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Magnific: Generate (Magnific One, Mystic, Nano Banana, Seedream, GPT Image), Edit inside a selection and Remove
(Ideogram), whole-picture instruction edits (Nano Banana, Seedream, GPT Image) and Expand (FLUX Pro, Ideogram,
Seedream 4.5).

API v1 (``/v1/ai/...``): a request returns a ``task_id``; Roodini reads ``<endpoint>/<task_id>`` on the API host every
2 s, with the key, until the task is COMPLETED, then fetches its picture without the key from an allowed host only
(``poll_v1``). API v2 (``/v2/images/generate/<model>``): a request returns ``creation_id``s; Roodini reads
``/v2/creations/<creation_id>`` the same way (``poll_v2``). Never a URL or an id from a reply is followed unchecked.
Pictures and reference pictures go inline as base64, never as links; v2 uploads (a signed PUT to another host) are not
used, so v2 Retouch and v2 Expand are not offered.
"""

from __future__ import annotations

import math
import re

from PIL import Image, ImageOps

from . import cloud_http
from . import cloud_models as cm

URL = "https://api.magnific.com/v1/ai/"
URL_V2 = "https://api.magnific.com/v2/"
# A v1 task's finished picture: on cdn-magnific.freepik.com (live check of Magnific One, 2026-12-20); the
# ai-statics hosts are the ones of 0.50, kept in case older tasks still answer with them.
RESULT_HOSTS = ("cdn-magnific.freepik.com", "ai-statics.freepik.com", "ai-statics.magnific.com")
# Where a v2 creation's picture may be fetched from: pikaso.cdnpk.net (live checks of Nano Banana 3 and Seedream 5.5,
# 2026-12-22). The docs name no host for it; cdn.freepik.com is the host in their example of GET
# /v1/creations/recent (docs.magnific.com, 2026-12-20).
RESULT_HOSTS_V2 = (*RESULT_HOSTS, "pikaso.cdnpk.net", "cdn.freepik.com")
EXPAND = "image-expand/flux-pro"
AUTOMATIC = {"generate": "mystic/realism", "outpaint": EXPAND}
_MYSTIC = {
    1: "square_1_1",
    4 / 3: "classic_4_3",
    3 / 4: "traditional_3_4",
    16 / 9: "widescreen_16_9",
    9 / 16: "social_story_9_16",
    20 / 9: "smartphone_horizontal_20_9",
    9 / 20: "smartphone_vertical_9_20",
    3 / 2: "standard_3_2",
    2 / 3: "portrait_2_3",
    2: "horizontal_2_1",
    1 / 2: "vertical_1_2",
    5 / 4: "social_5_4",
}
_TASK = re.compile(r"[A-Za-z0-9_-]{1,128}")
_PENDING = ("CREATED", "IN_PROGRESS", "PENDING", "QUEUED")
_PENDING_V2 = ("queued", "processing")
_MODELS = {
    "mystic/realism": "Mystic Realism",
    "mystic/super_real": "Mystic Super Real",
    "mystic/editorial_portraits": "Mystic Editorial Portraits",
    "mystic/fluid": "Mystic Fluid",
    "mystic/zen": "Mystic Zen",
    "mystic/flexible": "Mystic Flexible",
}
CREDITS = "Magnific credits; not in Magnific's price list"
# Credit prices from Magnific's own list (GET /v2/credit-prices, 2026-12-20). The list
# prices v2 paths; a v1 model is given the price of the same model there.
PRICES = {
    "mystic": "50 Magnific credits",
    "magnific-one": "325 Magnific credits at 1K, 600 at 2K (high quality, as Roodini asks)",
    "nano-banana-2-1": "50 Magnific credits at 1K, 65 at 2K",
    "seedream-5-pro": "95 Magnific credits at 1.5K, 175 at 2K",
    "nano-banana-3": "50 Magnific credits at 1K, 65 at 2K",
    "seedream-5-5": "25 Magnific credits at 1K, 40 at 2K",
    "mystic-2-5": "50 Magnific credits",
    "mystic-2-5-flexible": "80 Magnific credits",
    "mystic-2-5-fluid": "80 Magnific credits",
}
SENSITIVE = "Provider refused the prompt as sensitive."  # outcome.cloud's "as sensitive" line
ONE_K = 1.6 * 1024 * 1024  # the largest canvas a 1K picture (about 1 MP) serves: enlarged at most 1.27 times a side
_REMOVE = "Remove the selected object completely and continue the background naturally."

# The new models (0.51). Their ids are their v1 paths after /v1/ai/, or "v2/<model>" for API v2.
ONE = "magnific-one"
BANANA = "text-to-image/nano-banana-2-1"
SEEDREAM = "text-to-image/seedream-v5-pro"
GPT = "text-to-image/gpt-image-2-5"
IDEOGRAM = "ideogram-image-edit"
EXPAND_IDEOGRAM = "image-expand/ideogram"
EXPAND_SEEDREAM = "image-expand/seedream-v4-5"
BANANA3 = "v2/imagen-nano-banana-3"
SEEDREAM55 = "v2/seedream-5-5"
MYSTIC25 = {"v2/mystic-2-5": "Mystic 2.5", "v2/mystic-2-5-flexible": "Mystic 2.5 Flexible",
            "v2/mystic-2-5-fluid": "Mystic 2.5 Fluid"}
# The most canvas pixels an expansion of these is sent: Ideogram draws about 1 MP whatever it is sent, and Seedream
# 4.5 scales every canvas to at least 3,686,400 pixels and takes pictures of at most 10 MB.
_MOST = {EXPAND_IDEOGRAM: 2 * 1024 * 1024, EXPAND_SEEDREAM: 3_686_400}
_V2_NEW = "Only its request and price were checked live; no picture was drawn yet."
# Asked to keep the canvas's shape ("auto"), these draw at a listed ratio and squeeze the whole picture into it (a 2:1
# canvas came back 16:9, nothing cut off: live check, 2026-12-22), so the result is stretched back, never cropped.
_SQUEEZES = (SEEDREAM55,)
_MOST_SQUEEZED = 0.25  # the largest change of shape taken for that (log of the ratio)

# Named ratios of the v1 models that take them, by the plain ratio Roodini's SizeRule chooses.
_SEEDREAM_RATIOS = {"1:1": "square_1_1", "16:9": "widescreen_16_9", "9:16": "social_story_9_16",
                    "2:3": "portrait_2_3", "3:4": "traditional_3_4", "3:2": "standard_3_2", "4:3": "classic_4_3",
                    "21:9": "cinematic_21_9"}
_GPT_RATIOS = {"1:1": "square_1_1", "4:3": "classic_4_3", "3:4": "traditional_3_4", "16:9": "widescreen_16_9",
               "9:16": "social_story_9_16", "21:9": "film_horizontal_21_9", "3:2": "standard_3_2",
               "2:3": "portrait_2_3", "2:1": "horizontal_2_1", "3:1": "banner_3_1"}
_ONE_K = (("1k", ONE_K), ("2k", math.inf))


def _rule(ratios, tiers=_ONE_K):
    return cm.SizeRule("ratios", ratios=tuple(ratios), tiers=tiers)


_SIZES = {
    ONE: _rule(("1:1", "2:1", "3:1", "2:3", "3:2", "3:4", "4:3", "16:9", "9:16", "21:9")),
    BANANA: _rule(("1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"),
                  (("1K", ONE_K), ("2K", math.inf))),
    # 1.5k: up to about 2.36 MP, the economical tier; 2k: up to about 4.19 MP.
    SEEDREAM: _rule(tuple(_SEEDREAM_RATIOS), (("1.5k", 2.36e6), ("2k", math.inf))),
    GPT: _rule(tuple(_GPT_RATIOS)),
    BANANA3: _rule(("1:1", "21:9", "16:9", "9:16", "4:3", "4:5", "5:4", "3:4", "3:2", "2:3")),
    SEEDREAM55: _rule(("1:1", "4:3", "3:4", "16:9", "9:16", "3:2", "2:3", "21:9")),
    # Mystic 2.5 has no resolution to choose.
    "v2/mystic-2-5": _rule(("1:1", "16:9", "9:16", "2:3", "3:4", "1:2", "2:1", "4:5", "3:2", "4:3"), ()),
    "v2/mystic-2-5-flexible": _rule(("1:1", "16:9", "9:16", "2:3", "3:4", "1:2", "2:1", "4:5", "3:2", "4:3"), ()),
    "v2/mystic-2-5-fluid": _rule(("1:1", "16:9", "9:16", "3:4"), ()),
}


def catalog():
    mystic = cm.SizeRule("ratios", ratios=("1:1", "4:3", "3:4", "16:9", "9:16", "20:9", "9:20", "3:2", "2:3", "2:1",
                                           "1:2", "5:4"), tiers=(("1k", math.inf),))
    # A Mystic style reference (``style_reference``, base64) is the one reference picture it takes.
    models = [cm.CloudModel("magnific", model, name, ("generate",), references={"generate": 1}, size=mystic,
                            price=PRICES["mystic"], unconfirmed="The style reference picture is from the docs.")
              for model, name in _MODELS.items()]
    models.append(cm.CloudModel("magnific", EXPAND, "FLUX Pro Expand", ("outpaint",), price=CREDITS,
                                default_on=("outpaint",)))
    model = _new
    models += [
        # Checked live, 2026-12-20: Magnific One's Generate, Nano Banana 2.1's whole-picture edit (the
        # canvas inline as its first reference, "auto" keeping its 2:1 shape) and Ideogram Edit inside a selection.
        model(ONE, "Magnific One · best quality", ("generate",), default_on=("generate",),
              price=PRICES["magnific-one"]),
        model(BANANA, "Nano Banana 2.1", ("generate", "instruct"), references={"generate": 14, "instruct": 13},
              default_on=("edit",), price=PRICES["nano-banana-2-1"]),
        model(SEEDREAM, "Seedream 5.0 Pro", ("generate", "instruct"), references={"generate": 10, "instruct": 9},
              price=PRICES["seedream-5-pro"],
              unconfirmed="Reference pictures and whole-picture edits are from the docs."),
        model(GPT, "GPT Image 2.5", ("generate", "instruct"), references={"generate": 16, "instruct": 15},
              price=CREDITS + "; medium quality", unconfirmed="Reference pictures and edits are from the docs."),
        # Ideogram's mask is black where it edits (the docs). Up to 3 style reference pictures for an edit, which
        # together must stay under its 10 MB.
        model(IDEOGRAM, "Ideogram Edit", ("edit", "remove"), references={"edit": 3}, mask="black",
              default_on=("edit", "remove")),
        model(EXPAND_IDEOGRAM, "Ideogram Expand", ("outpaint",),
              unconfirmed="Not checked live; it draws about 1 MP, enlarged to the canvas."),
        model(EXPAND_SEEDREAM, "Seedream 4.5 Expand", ("outpaint",),
              unconfirmed="Not checked live; it draws at least 3.7 MP."),
        model(BANANA3, "Nano Banana 3", ("generate", "instruct"), references={"generate": 6, "instruct": 5},
              price=PRICES["nano-banana-3"],
              unconfirmed="Reference pictures and whole-picture edits are from the docs, not checked live."),
        model(SEEDREAM55, "Seedream 5.5", ("generate", "instruct"), references={"generate": 6, "instruct": 5},
              price=PRICES["seedream-5-5"]),
    ]
    models += [model(path, name, ("generate",), price=PRICES[path.removeprefix("v2/")], unconfirmed=_V2_NEW)
               for path, name in MYSTIC25.items()]
    return models


def _new(model, name, tasks, *, price=CREDITS, **extra):
    return cm.CloudModel("magnific", model, name, tasks, size=_SIZES.get(model, cm.FREE), price=price, **extra)


def _expand(image, mask):
    # The expand API expects only the retained rectangle. Omitted sides are
    # expanded by default, so always include explicit zeros for unchanged sides.
    protected = ImageOps.invert(mask)
    bounds = protected.getbbox()
    if not bounds or protected.crop(bounds).getextrema() != (255, 255):
        raise ValueError("Magnific requires a rectangular image surrounded by empty canvas.")
    left, top, right, bottom = bounds
    sides = {"left": left, "top": top, "right": image.width - right, "bottom": image.height - bottom}
    w, h = right - left, bottom - top
    if min(w, h) < 256 or w * h > 20_000_000 or max(sides.values()) > 2048:
        raise ValueError("The image or requested margins are outside Magnific's expansion limits.")
    source = image.crop(bounds)
    return {"image": cm.b64(cm.pixels(source, source.size)), **sides}


def poll_v1(client, url, headers, state, *, attempts=60, wait=2):
    """A v1 task's picture: ``state`` is the first reply's ``data``. Reads ``url/<task_id>`` on the API host until the
    task is COMPLETED (the picture fetched without the key, from RESULT_HOSTS), and fails on any other ending.

    The shape, live (2026-12-20): POST answers ``{"data": {"task_id", "status": "CREATED", "error": null,
    "generated": []}}``; each poll the same with "IN_PROGRESS", then "COMPLETED" with ``generated`` one signed link on
    cdn-magnific.freepik.com (Magnific One after about 25 s, Nano Banana 2.1 after 12 s, Ideogram Edit after 28 s)."""
    if not isinstance(state, dict):
        raise ValueError(cm.NO_IMAGE)
    # Poll the known API host only. Never attach a key to a URL from a response.
    task_id = cm.required(state.get("task_id"))
    if not _TASK.fullmatch(task_id):
        raise ValueError(cm.NO_IMAGE)
    for attempt in range(attempts + 1):
        if not isinstance(state, dict) or state.get("task_id") != task_id:
            break
        if state.get("status") == "COMPLETED":
            items, flagged = state.get("generated"), state.get("has_nsfw")
            if flagged is True or (isinstance(flagged, list) and any(flagged)):
                raise cloud_http.CloudError(SENSITIVE)
            if not isinstance(items, list) or not items:
                break
            return client.image(cm.required(items[0]), hosts=RESULT_HOSTS)
        if attempt == attempts or state.get("status") not in _PENDING:
            break
        client.pause(wait)
        state = client.json(f"{url}/{task_id}", headers=headers).get("data")
    raise ValueError(cm.NO_IMAGE)


def poll_v2(client, headers, reply, *, attempts=85, wait=2):
    """A v2 creation's picture. ``reply`` is the whole first reply. The shape used, from the v2 docs (2026-12-20):
    ``POST /v2/images/generate/<model>`` answers 202 ``{"data": [{"creation_id", "status"}], "meta": {}}``, one entry
    per picture; ``GET /v2/creations/<creation_id>`` answers ``{"data": {"creation_id", "status", "url"}}``, status
    ``queued`` or ``processing`` until ``completed`` (then ``url`` is the picture) or ``failed``. Reads the API host
    only, every ``wait`` s, and fetches ``url`` without the key from RESULT_HOSTS_V2."""
    entries = reply.get("data") if isinstance(reply, dict) else None
    if not isinstance(entries, list) or not entries or not isinstance(entries[0], dict):
        raise ValueError(cm.NO_IMAGE)
    state = entries[0]
    creation = cm.required(state.get("creation_id"))
    if not _TASK.fullmatch(creation):
        raise ValueError(cm.NO_IMAGE)
    for attempt in range(attempts + 1):
        if not isinstance(state, dict) or state.get("creation_id") != creation:
            break
        if state.get("status") == "completed":
            return client.image(cm.required(state.get("url")), hosts=RESULT_HOSTS_V2)
        if attempt == attempts or state.get("status") not in _PENDING_V2:
            break
        client.pause(wait)
        answer = client.json(f"{URL_V2}creations/{creation}", headers=headers)
        state = answer.get("data") if isinstance(answer, dict) else None
    raise ValueError(cm.NO_IMAGE)


def _send(client, url, headers, body):
    """POST a request. Moderation's refusal (v2's HTTP 451) is said in plain words; nothing is retried."""
    try:
        return client.json(url, headers=headers, data=body)
    except cloud_http.CloudError as exc:
        if "HTTP 451" in str(exc):
            raise cloud_http.CloudError(SENSITIVE) from None
        raise


def _scaled(size, most):
    """``size`` made proportionally smaller to hold at most ``most`` pixels (never larger)."""
    area = size[0] * size[1]
    if area <= most:
        return tuple(size)
    scale = math.sqrt(most / area)
    return max(1, round(size[0] * scale)), max(1, round(size[1] * scale))


def _picture(image, most=1.6 * 1024 * 1024):
    """A picture as base64 PNG, flattened, no metadata, at most ``most`` pixels in its own shape."""
    return cm.b64(cm.pixels(image, _scaled(image.size, most)))


def _references(job, budget=12 * 1024 * 1024, most=1.6 * 1024 * 1024):
    """The artist's references as base64 PNGs, in their order, each small enough that all of them stay well inside
    one request (cloud_http.MAX_JSON)."""
    if not job.references:
        return []
    each = min(most, budget / len(job.references))
    return [_picture(reference, each) for reference in job.references]


def _shaped(client, job, result, drawn):
    """The picture at the canvas's size. ``drawn``: the plain ratio the model was asked for, or "auto" (it kept the
    shape of the picture it was given). A set shape that differs is cropped to fill the canvas, and a note says so;
    a whole-picture edit asked for "auto" must keep its shape (``cm.aligned``), or it is stretched back (``_SQUEEZES``)
    or cropped, with a note."""
    if drawn == "auto":
        try:
            return cm.aligned(result, job.size)
        except ValueError:
            change = abs(math.log(result.width * job.size[1] / (result.height * job.size[0])))
            if job.model.model in _SQUEEZES and change <= _MOST_SQUEEZED:
                client.notes.append(f"{job.model.name} squeezed the picture to a set shape, so Roodini stretched the "
                                    "result back to fit it.")
                return result.resize(job.size, Image.Resampling.LANCZOS)
            client.notes.append("Magnific changed the picture's shape, so Roodini cropped the result to fit it.")
            return cm.filled(result, job.size)
    a, b = map(float, drawn.split(":"))
    if abs(math.log(job.size[0] * b / (job.size[1] * a))) > 0.005:
        client.notes.append(f"Magnific draws set shapes, so it drew {drawn}; "
                            f"Roodini fitted the result to {job.size[0]} × {job.size[1]}.")
    return cm.filled(result, job.size)


def _mystic(job):
    ratio = job.size[0] / job.size[1]
    closest = min(_MYSTIC, key=lambda r: abs(math.log(ratio / r)))
    body = {"model": job.model.model.removeprefix("mystic/"), "aspect_ratio": _MYSTIC[closest], "resolution": "1k"}
    if job.references:
        body["style_reference"] = _references(job)[0]
    return URL + "mystic", body


def _v1(job):
    """(url, body, drawn) of a new v1 model's request, its words still to be added. ``drawn``: the plain ratio asked
    for, "auto" when the model keeps the shape of the picture it is given, "" for an edit or an expansion."""
    path, rule = job.model.model, job.model.size
    if path in (EXPAND_IDEOGRAM, EXPAND_SEEDREAM):
        # The same rectangle as FLUX Pro Expand, on a canvas made smaller first: these draw a size of their own.
        work = _scaled(job.size, _MOST[path])
        return URL + path, _expand(cm.pixels(job.picture, work), job.mask(work)), ""
    if path == IDEOGRAM:
        work = cm.FREE.frame(job.size)
        body = {"image": cm.b64(cm.pixels(job.picture, work)), "mask": cm.b64(job.mask(work)),
                "rendering_speed": "DEFAULT", "magic_prompt": "OFF"}
        if job.references:
            # Its references share 10 MB: three of at most 0.5 MP each stay well under it.
            body["style_reference_images"] = _references(job, budget=1.5 * 1024 * 1024, most=0.5 * 1024 * 1024)
        return URL + path, body, ""
    rule.check(job.size)
    whole = job.task == "instruct"
    # The canvas first (the model edits the first picture), then the references in the artist's order.
    pictures = ([_picture(job.picture)] if job.picture is not None else []) + _references(job)
    shape, tier = rule.ratio(job.size), rule.tier(job.size)
    if path == ONE:
        return URL + path, {"mode": "quality", "quality": "high", "resolution": tier, "aspect_ratio": shape}, shape
    if path == BANANA:
        # With the canvas first, "auto" follows its shape; Generate asks for the nearest listed ratio.
        drawn = "auto" if whole else shape
        body = {"resolution": tier, "aspect_ratio": drawn}
        if pictures:
            body["reference_images"] = [{"image": item, "mime_type": "image/png"} for item in pictures]
        return URL + path, body, drawn
    if path == SEEDREAM:
        # Seedream takes only its named ratios, also for an edit.
        body = {"resolution": tier, "aspect_ratio": _SEEDREAM_RATIOS[shape]}
        if pictures:
            body["reference_images"] = pictures
            return URL + path + "-edit", body, shape
        return URL + path, body, shape
    if path == GPT:
        body = {"quality": "medium", "output_format": "png", "num_images": 1}
        if whole:
            # "auto" keeps the pictures' shape; with "auto" only 1k leaves the size to the model. Sunburst is the
            # variant made for editing.
            body.update(reference_images=pictures, variant="sunburst", resolution="1k", aspect_ratio="auto")
            return URL + path + "-edit", body, "auto"
        body.update(variant="flare", resolution=tier, aspect_ratio=_GPT_RATIOS[shape])
        if pictures:
            body["reference_images"] = pictures
            return URL + path + "-edit", body, shape
        return URL + path, body, shape
    raise ValueError(cm.UNSUPPORTED)


def _v2(job):
    """(url, body, drawn) of an API v2 generation, its words still to be added."""
    rule = job.model.size
    rule.check(job.size)
    drawn = "auto" if job.task == "instruct" else rule.ratio(job.size)
    body = {"count": 1, "aspect_ratio": drawn}
    tier = rule.tier(job.size)
    if tier:
        body["resolution"] = tier
    pictures = ([_picture(job.picture)] if job.picture is not None else []) + _references(job)
    if pictures:
        body["references"] = [{"type": "image", "base64": "data:image/png;base64," + item} for item in pictures]
    return URL_V2 + "images/generate/" + job.model.model.removeprefix("v2/"), body, drawn


def request(client, key, job):
    headers = {"x-magnific-api-key": key}
    path = job.model.model
    if path in _MODELS or path == EXPAND:  # the models of 0.50: requests unchanged
        if job.task == "generate":
            url, body = _mystic(job)
        else:
            url = URL + EXPAND
            body = _expand(job.picture, job.mask())
        body["prompt"] = job.prompt
        result = poll_v1(client, url, headers, _send(client, url, headers, body).get("data"))
        if job.task == "generate":
            return cm.filled(result, job.size)
        # FLUX Expand rounds both edges to 16 pixels, and may proportionally
        # scale down the entire canvas. A substantial aspect change is unsafe.
        return cm.aligned(result, job.size)
    if path.startswith("v2/"):
        url, body, drawn = _v2(job)
        body["prompt"] = job.prompt
        result = poll_v2(client, headers, _send(client, url, headers, body))
    else:
        url, body, drawn = _v1(job)
        # Remove is sent Roodini's removal words (cloud_jobs); Ideogram needs words, so it never goes without.
        body["prompt"] = job.prompt if job.prompt.strip() or job.task != "remove" else _REMOVE
        result = poll_v1(client, url, headers, _send(client, url, headers, body).get("data"), attempts=85)
    if job.task in cm.MASKED:
        # Edits and expansions come back at the picture's shape, rounded (to 16 or 32 pixels) and scaled.
        return cm.aligned(result, job.size)
    return _shaped(client, job, result, drawn)
