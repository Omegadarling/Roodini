# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Runware: Generate (with references), Edit inside a selection, whole-picture instruction edits, Remove and Expand.

One POST to ``https://api.runware.ai/v1`` carries a list of one task. Pictures go inline as data URIs and come back
as base64 (``outputType: base64Data``), so nothing is fetched from a link afterwards. A task still running when the
request returns is read again with ``getResponse`` (see ``_processing``). The caller, ``cloud_models.render``, has
already checked the key, the task, the number of references and that the picture and selection share one canvas;
``request`` is the provider hook of that contract, ``run`` the submit-and-poll helper every Runware task goes through.

Every model's request shape is one ``_Spec`` (``_SPECS``), written from its schema on Runware's model pages
(https://runware.ai/docs/models/<id>/schema.json, read 2026-12-20). The four models of 0.50 send
exactly what they sent then (``_legacy``). Checked live (2026-12-20): FLUX.1 Dev, FLUX.1 Fill Dev, FLUX Erase and FLUX 3
Klein's plain Generate; FLUX 3.1's Edit with a reference (the picture first in referenceImages, white =
change, width and height beside the mask), FLUX 3 Klein's whole-picture edit with a reference, FLUX.2 Klein 9B's
Generate with two data-URI references, Object Eraser (the result at the picture's size) and FLUX Outpainting (the
picture plus its margins, in place, no words). Every other shape is from the schemas and says so in its
``unconfirmed``.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from PIL import Image, ImageOps

from . import cloud_http
from . import cloud_models as cm

URL = "https://api.runware.ai/v1"
GENERATE = "runware:101@1"  # FLUX.1 Dev: sides of 128 to 2048 pixels in steps of 64
FILL = "runware:102@1"  # FLUX.1 Fill Dev: Edit inside a mask and Expand
ERASE = "bfl:flux@erase"  # FLUX Erase: Remove, with no prompt and no size
KLEIN = "bfl:flux@3-image-klein"  # FLUX 3 Klein: cheap Generate, references and instruction edits
FLUX31 = "bfl:flux@3.1-image"  # FLUX 3.1 Image: the best of BFL's, Generate, Edit and instruction edits
EXPAND = "bfl:flux@outpainting"  # FLUX Outpainting: Expand with no words, margins of any size
ERASER = "runware:300@1"  # Object Eraser: the cheapest Remove
# The docs differ on where FLUX.1 Fill takes its pictures: the model's schema nests seedImage and maskImage under
# "inputs" (True), the guides put them at the top of the task (False). The live check flips this one switch if
# Runware rejects "inputs".
NESTED_INPUTS = True
# Edit inside the mask. At 0.8 (the docs' default) FLUX.1 Fill kept a fifth of the old picture under the mask and
# drew a faint ghost of what was asked (live check, 2026-12-20); a fill model works from the whole noise. The other
# seedImage and maskImage models (Qwen-Image 2512, Z-Image, Stable Diffusion, Juggernaut) take the same, unconfirmed.
STRENGTH = 1.0
# Expand: within the 0.85 to 0.95 the docs advise. Unconfirmed that Fill takes it with outpaint: None leaves it out.
OUTPAINT_STRENGTH = 0.9
DILATE = 10  # FLUX Erase widens the selection by this many pixels (0 to 25)
STEP, LOW, HIGH = 64, 128, 2048
MAX_INPUT = 20 * 1024 * 1024  # each input picture
REFERENCE_PIXELS = 2 * 1024 * 1024  # a reference picture is sent at most this large
MARGIN_PIXELS = 1536 * 1024  # Expand with margins of any size draws at most about this much
POLL_SECONDS = 3
OVERLOAD_WAIT = 10  # the longest wait before the one repeat of a request Runware was too busy to take
_PENDING = ("processing", "pending", "queued", "running", "inProgress")
_NO_IMAGE = cm.NO_IMAGE
_SAME_SHAPE = 0.06  # the most a returned picture's proportions may differ (log of the ratio)
_STRETCH = 0.25  # the most a picture is stretched to a model's set shape for an edit (log of the ratio)
_ELONGATED = "This picture is too elongated for this model. Choose another model or crop the picture."
_SET_SHAPES = "This model draws set shapes only, and none is close to this picture's. Choose another model."
_SMALL = "The picture or the kept area is too small for this model. Choose another model."
_NEEDS_REFERENCES = "This model makes pictures from reference pictures only. Add one, or choose another model."
# What Automatic sends for each task.
AUTOMATIC = {"generate": GENERATE, "edit": FILL, "remove": ERASE, "outpaint": FILL, "instruct": FLUX31}
_FLUX1 = cm.SizeRule(low=LOW, high=HIGH, multiple=STEP)
# The four models and tasks of 0.50: their requests stay exactly as they were (tests/cloud_requests_050.json).
_LEGACY = {GENERATE: ("generate",), KLEIN: ("generate",), FILL: ("edit", "outpaint"), ERASE: ("remove",)}


@dataclass(frozen=True)
class _Spec:
    """How one model's request is shaped.

    ``kind``: "classic" (seedImage and maskImage, sides and Expand margins in steps of 64, as FLUX.1 Fill);
    "references" (the picture first in referenceImages, the references after it, maskImage beside them; or the
    picture as seedImage for ``seed_image``); "fill" (seedImage and maskImage, no size: FLUX.1 Fill Pro);
    "expand" (seedImage and margins in steps of 64, no size: FLUX.1 Expand Pro); "margins" (image and margins of any
    size, no size, no words); "seed" (seedImage, maskImage and referenceImages beside it, no size); "image" (image
    and mask, at a set size: Bria); "erase" (image and mask, no words, no size).
    ``size``: ("grid", least side): FLUX.1's steps of 64; ("free", multiple, low, high, fewest pixels, most pixels,
    longest): a width and height of the model's own; ("fixed", sizes): one of the model's set sizes; ("input",):
    no size is sent, the result follows the picture. ``least``: the shortest side a picture sent may have (smaller
    references are scaled up). ``longest``: the most elongated reference (long side to short), 0 for any.
    ``mask_sizes``: the set sizes a masked edit takes (Nano Banana 3). ``mask_rgb``: the mask as an RGB PNG (a model
    that reads its red channel). ``opaque``: ask a whole-picture edit for an opaque background (GPT Image). Never an
    edit inside a selection: Runware clears everything outside it, transparent with "auto" but black when opaque, and
    the black reached a few pixels into the selection (live checks, 2026-12-22).
    ``fields``: fixed fields of the task. ``most_bytes``: the largest input file."""

    kind: str
    size: tuple = ("input",)
    least: int = 0
    longest: float = 0.0
    needs_references: bool = False
    mask_sizes: tuple = ()
    mask_rgb: bool = False
    seed_image: bool = False
    opaque: bool = False
    most_bytes: int = 0
    fields: Mapping[str, Any] = field(default_factory=dict)


def _sizes(text):
    return tuple(tuple(int(n) for n in item.split("x")) for item in text.split())


_FIXED = {
    "kontext": _sizes("1568x672 1392x752 1184x880 1248x832 1024x1024 832x1248 880x1184 752x1392 672x1568"),
    "nano-mask": _sizes("1024x1024 1248x832 832x1248 1152x864 864x1152 895x1120 1120x895 756x1344 1344x756 "
                        "1493x640 2048x512 512x2048 2816x352 352x2816"),
    "bria": _sizes("1024x1024 832x1248 1248x832 864x1152 1152x864 896x1120 1120x896 792x1408 1408x792 800x1280 "
                   "1280x800 720x1440 1440x720 672x1568 1568x672 592x1776 1776x592 512x2048 2048x512 464x2320 "
                   "2320x464 2048x2048 1536x2304 2304x1536 1536x2048 2048x1536 1536x1920 1920x1536 1152x2048 "
                   "2048x1152"),
    "bria-edit": _sizes("1024x1024 832x1248 1248x832 864x1152 1152x864 896x1120 1120x896 792x1408 1408x792 "
                        "800x1280 1280x800 720x1440 1440x720 672x1568 1568x672 592x1776 1776x592 512x2048 2048x512 "
                        "464x2320 2320x464"),
    "kandinsky": _sizes("1024x1024 640x1408 1408x640 768x1280 1280x768 896x1152 1152x896"),
    "kling4": _sizes("2048x2048 2496x1664 1664x2496 2336x1760 1760x2336 1536x2720 2720x1536 3136x1326"),
    "kling-o3": _sizes("1024x1024 1248x832 832x1248 1168x880 880x1168 768x1360 1360x768 1552x656 2048x2048 "
                       "2496x1664 1664x2496 2368x1760 1760x2368 1536x2720 2720x1536 3136x1344"),
    "krea": _sizes("1024x1024 912x1152 880x1184 832x1248 768x1360 1152x912 1184x880 1248x832 1360x768 1568x672 "
                   "2048x2048 1824x2288 1776x2368 1680x2512 1536x2736 2288x1824 2368x1776 2512x1680 2736x1536 "
                   "3136x1344"),
    "luma": _sizes("3360x1248 2912x1440 2784x1504 2464x1696 2048x2048 1696x2464 1504x2784 1440x2912 1248x3360"),
    "recraft": _sizes("1024x1024 1536x768 768x1536 1280x832 832x1280 1216x896 896x1216 1152x896 896x1152 832x1344 "
                      "1280x896 896x1280 1344x768 768x1344"),
    "riverflow": _sizes("1024x1024 1456x624 1280x720 1248x832 1152x864 1120x896 896x1120 864x1152 832x1248 "
                        "720x1280 2048x2048 3024x1296 2560x1440 2496x1664 2304x1728 2240x1792 1792x2240 1728x2304 "
                        "1664x2496 1440x2560"),
    "runway": _sizes("1920x1080 1080x1920 1024x1024 1360x768 1080x1080 1168x880 1440x1080 1080x1440 1808x768 "
                     "2112x912 1280x720 720x1280 720x720 960x720 720x960 1680x720"),
    "grok": _sizes("1024x1024 864x1152 1152x864 720x1280 1280x720 832x1248 1248x832 576x1248 1248x576 576x1280 "
                   "1280x576 704x1408 1408x704 2048x2048 1776x2368 2368x1776 1584x2816 2816x1584 1664x2496 "
                   "2496x1664 1344x2912 2912x1344 1440x3200 3200x1440 1456x2912 2912x1456"),
    "vidu": _sizes("1920x1080 1440x1440 1080x1920"),
}
_INF = math.inf


def _r(kind, **kw):
    return _Spec(kind, **kw)


# Each model: (model id, menu name, tasks, references per task, spec, price note, default_on, unconfirmed), in menu
# order. References for an edit or instruction are the ones after the picture itself. Sources: each model's schema
# (2026-12-20); the best-of choices (default_on) are at most two per tool: the newest best and,
# where it is much cheaper, a cheap one.
_FROM_DOCS = "Request shape, sizes and references are from Runware's schema, not checked live."
_AS_FILL = "Edits at strength 1.0 and Expand are taken to work as FLUX.1 Fill's, not checked live."
_MODELS = (
    (FLUX31, "FLUX 3.1 · best quality", ("generate", "edit", "instruct"), {"generate": 10, "edit": 8, "instruct": 9},
     _r("references", size=("free", 16, 192, 4096, 250_000, 16_822_272, 8.0), least=128),
     "About $0.0225 at 1 MP, $0.06 at 2K", ("generate", "edit"), ""),
    (KLEIN, "FLUX 3 Klein · fast and cheap", ("generate", "instruct"), {"generate": 4, "instruct": 3},
     _r("references", size=("grid", LOW), least=16), "About $0.0024 at 1 MP", ("generate",), ""),
    (FILL, "FLUX.1 Fill Dev", ("edit", "outpaint"), {}, _r("classic", size=("grid", LOW)),
     "About $0.0045 at 1 MP", ("edit", "outpaint"), ""),
    (ERASE, "FLUX Erase", ("remove",), {}, _r("erase", fields={"settings": {"dilatePixels": DILATE}}),
     "$0.03 for the first megapixel", True, ""),
    (ERASER, "Object Eraser", ("remove",), {}, _r("erase"), "About $0.0045 at 1 MP", True, ""),
    (EXPAND, "FLUX Outpainting", ("outpaint",), {}, _r("margins", least=128),
     "$0.10 for a result of up to about 1 MP", True, ""),
    (GENERATE, "FLUX.1 Dev", ("generate",), {}, _r("classic", size=("grid", LOW)), "About $0.007 at 1 MP", (), ""),
    ("bfl:1@2", "FLUX.1 Fill Pro", ("edit",), {}, _r("fill", least=256), "$0.05", (),
     "No size sent, the result taken to follow the picture (from Runware's schema), not checked live."),
    ("bfl:1@3", "FLUX.1 Expand Pro", ("outpaint",), {}, _r("expand", least=256), "$0.05", (),
     "Margins in steps of 64 and no size sent are from Runware's schema, not checked live."),
    ("bfl:3@1", "FLUX.1 Kontext Pro", ("generate", "instruct"), {"generate": 2, "instruct": 1},
     _r("references", size=("fixed", _FIXED["kontext"]), least=32), "$0.04", (), _FROM_DOCS),
    ("bfl:5@1", "FLUX.2 Pro", ("generate", "instruct"), {"generate": 9, "instruct": 8},
     _r("references", size=("free", 16, 256, 2048, 0, _INF, 4.0), least=256),
     "$0.03 for the first megapixel, $0.015 for each more and each sent", (), _FROM_DOCS),
    ("bfl:6@1", "FLUX.2 Flex", ("generate", "instruct"), {"generate": 10, "instruct": 9},
     _r("references", size=("free", 16, 256, 2048, 0, _INF, 4.0), least=256),
     "$0.06 per megapixel drawn and per megapixel sent", (), _FROM_DOCS),
    ("runware:400@1", "FLUX.2 Dev", ("generate", "instruct"), {"generate": 4, "instruct": 3},
     _r("references", size=("free", 16, 512, 2048, 0, _INF, 4.0), least=128, longest=8.0),
     "About $0.013 at 1 MP", (), _FROM_DOCS),
    ("runware:400@2", "FLUX.2 Klein 9B", ("generate", "instruct"), {"generate": 4, "instruct": 3},
     _r("references", size=("free", 16, 128, 2048, 0, _INF, 4.0), least=128, longest=8.0),
     "About $0.0027 at 1 MP with two references", (),
     "Whole-picture edits are from Runware's schema; Generate with references was checked live."),
    ("google:gemini-nano-banana@3", "Nano Banana 3", ("generate", "edit", "instruct"),
     {"generate": 14, "edit": 13, "instruct": 13},
     _r("references", size=("free", 16, 512, 2048, 0, _INF, 4.0), least=16, mask_sizes=_FIXED["nano-mask"],
        mask_rgb=True),
     "$0.034 at 1K, $0.05 at 2K, about $0.005 per picture sent", (), ""),
    ("openai:gpt-image@2.6-sunburst", "GPT Image 2.6 Sunburst", ("generate", "edit", "instruct"),
     {"generate": 16, "edit": 15, "instruct": 15},
     _r("references", size=("free", 16, 256, 3840, 655_360, 8_294_400, 3.0),
        opaque=True),
     "Priced by tokens: $30 per million image tokens drawn", (),
     "Whole-picture edits are from Runware's schema, not checked live."),
    ("alibaba:qwen-image@3.0-pro", "Qwen-Image 3.0 Pro", ("generate", "instruct"), {"generate": 3, "instruct": 2},
     _r("references", size=("free", 16, 384, 4096, 262_144, 4_194_304, 8.0), least=384,
        most_bytes=10 * 1024 * 1024),
     "$0.04 at 1K, $0.075 at 2K, about $0.003 per picture sent", (), ""),
    ("alibaba:qwen-image@2.1-pro", "Qwen-Image 2.1 Pro", ("generate", "instruct"), {"generate": 10, "instruct": 9},
     _r("references", size=("free", 16, 192, 4096, 262_144, 4_194_304, 8.0), least=128,
        most_bytes=10 * 1024 * 1024),
     "$0.075", (), _FROM_DOCS),
    ("alibaba:qwen-image@2512", "Qwen-Image 2512", ("generate", "edit", "outpaint"), {},
     _r("classic", size=("grid", 256)), "About $0.012 at 1 MP", (),
     _AS_FILL),
    ("alibaba:qwen-image-edit@2511", "Qwen-Image-Edit 2511", ("instruct",), {"instruct": 2},
     _r("references", size=("free", 16, 512, 2048, 0, _INF, 4.0), least=128), "About $0.05 at 1 MP", (),
     _FROM_DOCS),
    ("alibaba:wan@2.7-image-pro", "Wan 2.7 Image Pro", ("generate", "instruct"), {"generate": 9, "instruct": 8},
     _r("references", size=("free", 16, 768, 4096, 0, _INF, 5.0), least=240), "$0.075", (), _FROM_DOCS),
    ("runware:z-image@0", "Z-Image", ("generate", "edit", "outpaint"), {}, _r("classic", size=("grid", LOW)),
     "About $0.01 at 1 MP", (), _AS_FILL),
    ("bytedance:seedream@5.5", "Seedream 5.5", ("generate", "instruct"), {"generate": 10, "instruct": 9},
     _r("references", size=("free", 16, 256, 4096, 921_600, 8_294_400, 8.0), least=16, longest=16.0),
     "$0.02 up to 2.6 MP, $0.008 per picture sent", (), ""),
    ("bria:20@1", "Bria FIBO 2.0", ("generate",), {}, _r("references", size=("fixed", _FIXED["bria"])), "$0.04", (),
     _FROM_DOCS),
    ("bria:21@1", "Bria FIBO 2.0 Edit", ("edit", "instruct"), {},
     _r("image", size=("fixed", _FIXED["bria-edit"]), least=128), "$0.04", (),
     "The mask (white = change) and the set sizes are from Runware's schema, not checked live."),
    ("bria:21@2", "Bria FIBO Expand", ("outpaint",), {},
     _r("margins", least=128, fields={"providerSettings": {"bria": {"edit": "expand"}}}), "$0.04", (),
     "Expand by edit=expand with margins is inferred from Runware's schema, not checked live."),
    ("boogu:image@0.1-edit", "Boogu Image Edit", ("instruct",), {}, _r("references", least=512),
     "About $0.044 at 1 MP", (), "Its result size is taken to follow the picture (from Runware's schema), not "
                                 "checked live."),
    ("ideogram:4.6@0", "Ideogram 4.6", ("generate", "instruct"), {"generate": 5, "instruct": 4},
     _r("references", size=("free", 32, 256, 4096, 0, _INF, 6.0)), "$0.06 up to 2K (medium quality)", (),
     ""),
    ("ideogram:4.6@precise-edit", "Ideogram 4.6 Precise Edit", ("edit", "instruct"), {"edit": 3, "instruct": 4},
     _r("seed"), "$0.06 up to 2K (medium quality)", (),
     ""),
    ("ideogram:object-remover@0", "Ideogram Object Remover", ("remove",), {}, _r("erase"), "$0.03", (),
     "Its result size is taken to follow the picture (from Runware's schema), not checked live."),
    ("runware:kandinsky-5.0-image-lite@1", "Kandinsky 5.0 Lite", ("generate", "instruct"), {"generate": 1},
     _r("references", size=("fixed", _FIXED["kandinsky"]), least=128), "About $0.012 at 1 MP", (), _FROM_DOCS),
    ("klingai:kling-image@4.0", "Kling Image 4.0", ("generate", "instruct"), {"generate": 10, "instruct": 9},
     _r("references", size=("fixed", _FIXED["kling4"]), least=300, longest=2.5),
     "$0.063 at 2K, about $0.003 per picture sent", (), ""),
    ("klingai:kling-image@o3", "Kling Image O3", ("generate", "instruct"), {"generate": 10, "instruct": 9},
     _r("references", size=("fixed", _FIXED["kling-o3"]), least=128), "$0.028 at 1K and 2K", (), ""),
    ("krea:krea@3", "Krea 3", ("generate", "instruct"), {"generate": 8, "instruct": 7},
     _r("references", size=("fixed", _FIXED["krea"])), "$0.025 per megapixel, the same again per reference", (),
     ""),
    ("luma:uni@1", "Luma UNI-1", ("generate", "instruct"), {"generate": 9, "instruct": 9},
     _r("references", size=("fixed", _FIXED["luma"]), least=128, seed_image=True), "$0.04 at 2K", (),
     "The picture as seedImage and the set sizes are from Runware's schema, not checked live."),
    ("meta:muse@image-2", "Muse Image 2", ("generate", "instruct"), {"generate": 10, "instruct": 9},
     _r("references", size=("free", 16, 256, 4096, 262_144, 4_608_000, 4.0)), "$0.01", (), ""),
    ("minimax:h3@image", "MiniMax H3 Image", ("generate", "instruct"), {"generate": 16, "instruct": 15},
     _r("references", size=("free", 16, 480, 4096, 655_360, 20_000_000, 3.0), least=128, longest=4.0),
     "Priced by tokens: $3.80 per million image tokens drawn; an edit cost about $0.03", (),
     ""),
    ("prunaai:p-image@2", "P-Image-2", ("generate", "edit", "instruct"), {"generate": 10, "edit": 9, "instruct": 9},
     _r("references", size=("free", 32, 256, 3584, 0, 4_403_200, 4.0)), "$0.008 at 1K", (),
     "The mask on the first reference (white = change) is assumed from Runware's schema, not checked live."),
    ("recraft:v4.1@0", "Recraft V4.1", ("generate",), {}, _r("references", size=("fixed", _FIXED["recraft"])),
     "$0.035", (), _FROM_DOCS),
    ("sourceful:riverflow-2.5@pro", "Riverflow 2.5 Pro", ("generate", "instruct"), {"generate": 10, "instruct": 9},
     _r("references", size=("fixed", _FIXED["riverflow"]), least=128),
     "$0.086 at 1K, about $0.002 per picture sent", (), ""),
    ("runway:4@1", "Runway Gen-4 Image", ("generate",), {"generate": 3},
     _r("references", size=("fixed", _FIXED["runway"]), least=128), "$0.08 at 1K", (), _FROM_DOCS),
    ("xai:grok-imagine@image-2.0", "Grok Imagine Image 2.0", ("generate", "instruct"), {"generate": 5, "instruct": 4},
     _r("references", size=("fixed", _FIXED["grok"]), least=128), "$0.06 at 1K, about $0.01 per picture sent", (), ""),
    ("vidu:q1@image", "Vidu Q1", ("generate",), {"generate": 7},
     _r("references", size=("fixed", _FIXED["vidu"]), least=128, needs_references=True), "$0.055", (),
     "Generate from 1 to 7 references only; from Runware's schema, not checked live."),
    ("runware:97@1", "HiDream-I1 Full", ("generate",), {},
     _r("references", size=("free", 16, 128, 2048, 0, _INF, 4.0)), "About $0.023 at 1 MP", (), _FROM_DOCS),
    ("baidu:ernie-image@0", "ERNIE-Image", ("generate",), {},
     _r("references", size=("free", 16, 128, 2048, 0, _INF, 4.0)), "About $0.022 at 1 MP", (), _FROM_DOCS),
    ("runware:5@1", "Stable Diffusion 3", ("generate", "edit", "outpaint"), {}, _r("classic", size=("grid", LOW)),
     "About $0.003 at 1 MP", (), _AS_FILL),
    ("civitai:101055@128078", "Stable Diffusion XL", ("generate", "edit", "outpaint"), {},
     _r("classic", size=("grid", LOW)), "About $0.003 at 1 MP", (),
     _AS_FILL),
    ("rundiffusion:200@100", "Juggernaut Z", ("generate", "edit", "outpaint"), {}, _r("classic", size=("grid", LOW)),
     "About $0.018 at 1 MP", (), _AS_FILL),
)
_SPECS = {model: spec for model, _name, _tasks, _refs, spec, *_rest in _MODELS}


def _label(w, h):
    """A plain ratio for the catalog: "16:9", or "2.33:1" where no small one is near."""
    want = math.log(w / h)
    a, b = min(((a, b) for a in range(1, 22) for b in range(1, 22)), key=lambda p: abs(math.log(p[0] / p[1]) - want))
    if abs(math.log(a / b) - want) < 0.02:
        g = math.gcd(a, b)
        return f"{a // g}:{b // g}"
    return f"{w / h:.3g}:1" if w >= h else f"1:{h / w:.3g}"


def _rule(spec):
    kind = spec.size[0]
    if kind == "grid":
        return _FLUX1 if spec.size[1] == LOW else cm.SizeRule(low=spec.size[1], high=HIGH, multiple=STEP)
    if kind == "free":
        multiple, low, high, _fewest, _most, longest = spec.size[1:]
        return cm.SizeRule(low=low, high=high, multiple=multiple, longest=longest)
    if kind == "fixed":
        return cm.SizeRule("ratios", ratios=tuple(dict.fromkeys(_label(w, h) for w, h in spec.size[1])))
    return cm.FREE


def catalog():
    return [cm.CloudModel("runware", model, name, tasks, references=refs, size=_rule(spec), price=price,
                          default_on=on, unconfirmed=unsure)
            for model, name, tasks, refs, spec, price, on, unsure in _MODELS]


def _side(n, low=LOW):
    return max(low, min(HIGH, round(n / STEP) * STEP))


def frame(size, low=LOW):
    """The size Runware draws at for Generate and Edit: about 1 to 1.5 MP, each side a multiple of 64."""
    w, h = cm.FREE.frame(size)
    return _side(w, low), _side(h, low)


def _free(size, multiple, low, high, fewest=0, most=_INF, longest=3.0):
    """A width and height of the model's own: the canvas's shape, about 1 to 1.5 MP within the model's limits."""
    w, h = size
    if max(w, h) > longest * min(w, h):
        raise ValueError(_ELONGATED)
    area = w * h
    want = max(fewest, min(most, max(cm.FREE.pixels[0], min(cm.FREE.pixels[1], area))))
    scale = math.sqrt(want / area)
    scale = min(max(scale, low / min(w, h)), high / max(w, h))
    for step in (round, math.ceil, math.floor):
        a, b = (max(low, min(high, step(n * scale / multiple) * multiple)) for n in size)
        if fewest <= a * b <= most:
            return a, b
    raise ValueError(_ELONGATED)


def _fixed(size, sizes):
    """The model's set size nearest the canvas's shape, the smallest of the nearly as near."""
    want = math.log(size[0] / size[1])
    off = {s: abs(math.log(s[0] / s[1]) - want) for s in sizes}
    best = min(off.values())
    return min((s for s in sizes if off[s] <= best + 0.02), key=lambda s: (s[0] * s[1], off[s]))


def _input(size, least=0):
    """The size a picture is sent at when the model draws at the picture's own size."""
    w, h = cm.FREE.frame(size)
    if least and min(w, h) < least:
        scale = least / min(w, h)
        w, h = (math.ceil(n * scale / 16) * 16 for n in (w, h))
    return w, h


def _work(spec, size):
    kind = spec.size[0]
    if kind == "grid":
        return frame(size, spec.size[1])
    if kind == "free":
        return _free(size, *spec.size[1:])
    if kind == "fixed":
        return _fixed(size, spec.size[1])
    return _input(size, spec.least)


def _off(a, b):
    return abs(math.log(a[0] * b[1] / (a[1] * b[0])))


def _stretched(work, size):
    if _off(work, size) > _STRETCH:
        raise ValueError(_SET_SHAPES)


def _uri(image, most=0):
    data = cm.png(image)
    if len(data) > min(MAX_INPUT, most or MAX_INPUT):
        raise ValueError("The picture is too large to send to Runware.")
    return "data:image/png;base64," + cm.b64(image)


def _reference(image, spec):
    """One reference picture as Runware takes it: flattened, at most about 2 MP, scaled up to the model's least
    side, refused where it is more elongated than the model takes."""
    w, h = image.size
    if spec.longest and max(w, h) > spec.longest * min(w, h):
        raise ValueError(f"A reference picture is too elongated for this model (at most {spec.longest:g} to 1). "
                         "Crop it or choose another model.")
    scale = min(1.0, math.sqrt(REFERENCE_PIXELS / (w * h)))
    if spec.least and min(w, h) * scale < spec.least:
        scale = spec.least / min(w, h)
    return _uri(cm.pixels(image, (max(1, round(w * scale)), max(1, round(h * scale)))), spec.most_bytes)


def _common(task):
    """Ask for the cost and a PNG inline. Every task Roodini sends ends with these."""
    return {**task, "includeCost": True, "outputType": "base64Data", "outputFormat": "PNG"}


def _error(reply):
    errors = reply.get("errors") if isinstance(reply, dict) else None
    if not isinstance(errors, list) or not errors:
        return None
    code, wait = cloud_http.error_code({"errors": errors})
    named = f" ({code})" if code else ""
    return cloud_http.CloudError(f"Provider returned an error{named}.", code=code, retry_after=wait)


def _item(reply, task_id):
    """The reply's entry for ``task_id``, None while it is still running, or the error Runware gave."""
    if not isinstance(reply, dict):
        raise ValueError(_NO_IMAGE)
    error = _error(reply)
    if error is not None:
        raise error
    data = reply.get("data")
    if data is None:
        return None
    if not isinstance(data, list):
        raise ValueError(_NO_IMAGE)
    item = next((d for d in data if isinstance(d, dict) and d.get("taskUUID") == task_id), None)
    if item is None or _processing(item):
        return None  # getResponse may answer before the task has an entry
    return item


def _processing(item):
    """A task Runware has not finished comes back with status "processing" (live check, 2026-12-20: also in
    getResponse's own name). Any such status, with no picture yet, is read again later."""
    return item.get("status") in _PENDING and not (item.get("imageBase64Data") or item.get("imageDataURI"))


def _submit(client, headers, task):
    """Send the task once; repeat it once, with a new id, only when Runware was too busy to take it (it charges only
    for finished pictures). Returns the reply and the task's id."""
    for attempt in (0, 1):
        task_id = str(uuid.uuid4())
        try:
            return client.json(URL, headers=headers, data=[{**task, "taskUUID": task_id}]), task_id
        except cloud_http.CloudError as exc:
            wait = exc.retry_after if exc.retry_after is not None else 5
            if attempt or exc.code != "serviceOverloaded" or wait > OVERLOAD_WAIT:
                raise
            client.pause(wait)
    raise AssertionError("unreachable")


def run(client, key, task):
    """One task's picture, after polling for it while Runware works. Cancel and the client's time-out end the wait."""
    headers = {"Authorization": "Bearer " + key}
    reply, task_id = _submit(client, headers, _common(task))
    item = _item(reply, task_id)
    while item is None:
        client.pause(POLL_SECONDS)
        reply = client.json(URL, headers=headers, data=[{"taskType": "getResponse", "taskUUID": task_id}])
        item = _item(reply, task_id)
    cost = item.get("cost")
    if type(cost) in (int, float) and math.isfinite(cost) and 0 <= cost < 1000:
        client.cost = (float(cost), None)
    value = item.get("imageBase64Data") or item.get("imageDataURI")
    if not isinstance(value, str) or not value or value.startswith(("http:", "https:")):
        raise ValueError(_NO_IMAGE)  # never fetch a link: Roodini asked for the picture inline
    return client.image(value)


def _fit(result, work):
    if result.size != work:
        if abs(math.log(result.width * work[1] / (result.height * work[0]))) > _SAME_SHAPE:
            raise ValueError("The cloud result changed the image proportions.")
        result = result.resize(work, Image.Resampling.LANCZOS)
    return result


def _sized(client, work, size, verb):
    if abs(math.log(work[0] * size[1] / (work[1] * size[0]))) > 0.005:
        client.notes.append(f"Runware works in steps of 64 pixels, so it {verb} {work[0]} × {work[1]}; "
                            f"Roodini fitted the result to {size[0]} × {size[1]}.")


def _noted(client, work, size, spec, verb):
    """A note when the size Runware drew has another shape than the canvas."""
    if _off(work, size) > 0.02:
        why = "draws set sizes only, so it" if spec.size[0] == "fixed" else "works in its own size steps, so it"
        client.notes.append(f"This model {why} drew {work[0]} × {work[1]}; Roodini {verb} {size[0]} × {size[1]}.")


def _images(task, **pictures):
    if NESTED_INPUTS:
        task["inputs"] = pictures
    else:
        task.update(pictures)
    return task


def generate(client, key, prompt, size, model=None, low=LOW):
    work = frame(size, low)
    task = {"taskType": "imageInference", "model": model or GENERATE, "positivePrompt": prompt,
            "width": work[0], "height": work[1], "numberResults": 1}
    result = _fit(run(client, key, task), work)
    _sized(client, work, size, "drew")
    return ImageOps.fit(result, size, Image.Resampling.LANCZOS)


def edit(client, key, prompt, size, image, mask, model=None, low=LOW):
    work = frame(size, low)
    selection = mask.resize(work, Image.Resampling.BOX).point([0] + [255] * 255)
    if selection.getbbox() is None:
        raise ValueError("The selection is too small for this resolution.")
    # White marks what Runware may change, black what it keeps, as in Roodini's own selection.
    task = {"taskType": "imageInference", "model": model or FILL, "positivePrompt": prompt,
            "width": work[0], "height": work[1], "strength": STRENGTH}
    _images(task, seedImage=_uri(cm.pixels(image, work)), maskImage=_uri(selection))
    result = _fit(run(client, key, task), work)
    _sized(client, work, size, "worked at")
    return result.resize(size, Image.Resampling.LANCZOS)


def remove(client, key, size, image, mask, model=None):
    work = cm.FREE.frame(size)
    selection = mask.resize(work, Image.Resampling.BOX).point([0] + [255] * 255)
    if selection.getbbox() is None:
        raise ValueError("The selection is too small for this resolution.")
    task = {"taskType": "imageInference", "model": model or ERASE,
            "inputs": {"image": _uri(cm.pixels(image, work)), "mask": _uri(selection)},
            "settings": {"dilatePixels": DILATE}}
    result = _fit(run(client, key, task), work)
    return result.resize(size, Image.Resampling.LANCZOS)


def kept(mask):
    """The rectangle of the picture an Expand keeps: everything the selection leaves out."""
    protected = ImageOps.invert(mask)
    bounds = protected.getbbox()
    if not bounds or protected.crop(bounds).getextrema() != (255, 255) or bounds == (0, 0, *mask.size):
        raise ValueError("Runware expands a rectangular picture surrounded by empty canvas.")
    return bounds


def outpaint_plan(size, bounds, low=LOW):
    """Margins for Runware's outpaint, each a multiple of 64 and at least what was asked, and where in its result the
    requested canvas lies: (seed size, margins, result size, crop box)."""
    width, height = size
    left, top, right, bottom = bounds
    kw, kh = right - left, bottom - top
    asked = {"left": left, "top": top, "right": width - right, "bottom": height - bottom}
    scale = math.sqrt(max(1024**2, min(1536 * 1024, width * height)) / (width * height))
    for _ in range(64):
        sw, sh = max(STEP, round(kw * scale / STEP) * STEP), max(STEP, round(kh * scale / STEP) * STEP)
        sx, sy = sw / kw, sh / kh
        margins = {side: math.ceil(n * (sx if side in ("left", "right") else sy) / STEP) * STEP if n else 0
                   for side, n in asked.items()}
        total = sw + margins["left"] + margins["right"], sh + margins["top"] + margins["bottom"]
        if max(total) <= HIGH:
            break
        scale *= 0.92
    else:
        raise ValueError("The picture or margins are outside Runware's expansion limits.")
    if min(total) < low:
        raise ValueError("The picture or margins are outside Runware's expansion limits.")
    box = (margins["left"] - asked["left"] * sx, margins["top"] - asked["top"] * sy,
           margins["left"] + sw + asked["right"] * sx, margins["top"] + sh + asked["bottom"] * sy)
    return (sw, sh), margins, total, box


def outpaint(client, key, prompt, size, image, mask, model=None, low=LOW):
    bounds = kept(mask)
    seed, margins, total, box = outpaint_plan(size, bounds, low)
    task = {"taskType": "imageInference", "model": model or FILL, "positivePrompt": prompt,
            "width": total[0], "height": total[1],
            "outpaint": {"top": margins["top"], "right": margins["right"], "bottom": margins["bottom"],
                         "left": margins["left"]}}
    if OUTPAINT_STRENGTH is not None:
        task["strength"] = OUTPAINT_STRENGTH
    # No mask: Runware fills the margins around the picture it is given.
    _images(task, seedImage=_uri(cm.pixels(image.crop(bounds), seed)))
    result = _fit(run(client, key, task), total)
    client.notes.append(f"Runware expands in steps of 64 pixels, so it drew {total[0]} × {total[1]}; "
                        f"Roodini cropped the result back to {size[0]} × {size[1]}.")
    return result.resize(size, Image.Resampling.LANCZOS, box=box)


def margins_plan(size, bounds, least=LOW):
    """Margins of any size for an Expand that takes them so (FLUX Outpainting, Bria): the kept picture scaled to draw
    at most about ``MARGIN_PIXELS`` in all, never larger than the canvas, and at least ``least`` a side. Returns
    (seed size, margins, result size, crop box), as ``outpaint_plan``."""
    width, height = size
    left, top, right, bottom = bounds
    kw, kh = right - left, bottom - top
    scale = min(1.0, math.sqrt(MARGIN_PIXELS / (width * height)))
    scale = max(scale, least / min(kw, kh))
    if width * height * scale * scale > 4 * MARGIN_PIXELS:
        raise ValueError(_SMALL)
    seed = max(1, round(kw * scale)), max(1, round(kh * scale))
    sx, sy = seed[0] / kw, seed[1] / kh
    margins = {"top": round(top * sy), "right": round((width - right) * sx), "bottom": round((height - bottom) * sy),
               "left": round(left * sx)}
    total = seed[0] + margins["left"] + margins["right"], seed[1] + margins["top"] + margins["bottom"]
    box = (margins["left"] - left * sx, margins["top"] - top * sy,
           margins["left"] + seed[0] + (width - right) * sx, margins["top"] + seed[1] + (height - bottom) * sy)
    return seed, margins, total, box


def render(client, key, task, prompt, size, image, mask, model=None):
    if task == "generate":
        return generate(client, key, prompt, size, model)
    if task == "edit":
        return edit(client, key, prompt, size, image, mask, model)
    if task == "remove":
        return remove(client, key, size, image, mask, model)
    if task == "outpaint":
        return outpaint(client, key, prompt, size, image, mask, model)
    raise ValueError("Invalid cloud image request.")


# The shapes of the models added in 0.51. Each returns one picture of exactly job.size.

def _task(job, spec, **fields):
    return {"taskType": "imageInference", "model": job.model.model, **fields, **spec.fields}


def _classic(client, key, job, spec):
    low = spec.size[1]
    if job.task == "generate":
        return generate(client, key, job.prompt, job.size, job.model.model, low)
    if job.task == "edit":
        return edit(client, key, job.prompt, job.size, job.picture, job.mask(), job.model.model, low)
    return outpaint(client, key, job.prompt, job.size, job.picture, job.selection, job.model.model, low)


def _with_references(client, key, job, spec):
    """Generate from words and references, an instruction edit (the picture first) or an edit inside the mask (the
    picture first, the mask beside it)."""
    references = [_reference(r, spec) for r in job.references]
    size = job.size
    if job.task == "generate":
        if spec.needs_references and not references:
            raise ValueError(_NEEDS_REFERENCES)
        work = _work(spec, size)
        task = _task(job, spec, positivePrompt=job.prompt, width=work[0], height=work[1])
        if references:
            task["inputs"] = {"referenceImages": references}
        result = _fit(run(client, key, task), work)
        _noted(client, work, size, spec, "cropped the result to fill")
        return cm.filled(result, size)
    masked = job.task == "edit"
    work = _fixed(size, spec.mask_sizes) if masked and spec.mask_sizes else _work(spec, size)
    if (masked and spec.mask_sizes) or spec.size[0] == "fixed":
        _stretched(work, size)
    picture = _uri(cm.pixels(job.picture, work), spec.most_bytes)
    if masked:
        mask = job.mask(work)
        inputs = {"referenceImages": [picture, *references],
                  "maskImage": _uri(mask.convert("RGB") if spec.mask_rgb else mask)}
    elif spec.seed_image:
        inputs = {"seedImage": picture, **({"referenceImages": references} if references else {})}
    else:
        inputs = {"referenceImages": [picture, *references]}
    fields = {"positivePrompt": job.prompt}
    if spec.size[0] != "input":
        fields.update(width=work[0], height=work[1])
    if spec.opaque and not masked:
        fields["settings"] = {"background": "opaque"}
    result = _fit(run(client, key, _task(job, spec, **fields, inputs=inputs)), work)
    _noted(client, work, size, spec, "fitted the result to")
    return result if result.size == size else result.resize(size, Image.Resampling.LANCZOS)


def _fill(client, key, job, spec):
    """Edit inside the mask with no size sent (FLUX.1 Fill Pro): the result follows the picture."""
    work = _input(job.size, spec.least)
    inputs = {"seedImage": _uri(cm.pixels(job.picture, work)), "maskImage": _uri(job.mask(work))}
    result = _fit(run(client, key, _task(job, spec, positivePrompt=job.prompt, inputs=inputs)), work)
    return result.resize(job.size, Image.Resampling.LANCZOS)


def _expand(client, key, job, spec):
    """Expand with margins in steps of 64 and no size sent (FLUX.1 Expand Pro)."""
    bounds = kept(job.selection)
    seed, margins, total, box = outpaint_plan(job.size, bounds)
    if min(seed) < spec.least:
        raise ValueError(_SMALL)
    task = _task(job, spec, positivePrompt=job.prompt,
                 inputs={"seedImage": _uri(cm.pixels(job.picture.crop(bounds), seed))},
                 outpaint={"top": margins["top"], "right": margins["right"], "bottom": margins["bottom"],
                           "left": margins["left"]})
    result = _fit(run(client, key, task), total)
    client.notes.append(f"Runware expands in steps of 64 pixels, so it drew {total[0]} × {total[1]}; "
                        f"Roodini cropped the result back to {job.size[0]} × {job.size[1]}.")
    return result.resize(job.size, Image.Resampling.LANCZOS, box=box)


def _margins(client, key, job, spec):
    """Expand with margins of any size, no words and no size sent (FLUX Outpainting, Bria FIBO Expand)."""
    bounds = kept(job.selection)
    seed, margins, total, box = margins_plan(job.size, bounds, spec.least)
    task = _task(job, spec, inputs={"image": _uri(cm.pixels(job.picture.crop(bounds), seed))},
                 outpaint={"top": margins["top"], "right": margins["right"], "bottom": margins["bottom"],
                           "left": margins["left"]})
    result = _fit(run(client, key, task), total)
    return result.resize(job.size, Image.Resampling.LANCZOS, box=box)


def _seed(client, key, job, spec):
    """An edit of seedImage, inside maskImage or by an instruction, references beside it, the result at the
    picture's size (Ideogram 4.6 Precise Edit)."""
    work = _input(job.size, spec.least)
    inputs = {"seedImage": _uri(cm.pixels(job.picture, work))}
    if job.task == "edit":
        inputs["maskImage"] = _uri(job.mask(work))
    if job.references:
        inputs["referenceImages"] = [_reference(r, spec) for r in job.references]
    result = _fit(run(client, key, _task(job, spec, positivePrompt=job.prompt, inputs=inputs)), work)
    return result.resize(job.size, Image.Resampling.LANCZOS)


def _image(client, key, job, spec):
    """An edit of ``image``, inside ``mask`` or by an instruction, at one of the model's set sizes (Bria)."""
    work = _work(spec, job.size)
    _stretched(work, job.size)
    inputs = {"image": _uri(cm.pixels(job.picture, work))}
    if job.task == "edit":
        inputs["mask"] = _uri(job.mask(work))
    task = _task(job, spec, positivePrompt=job.prompt, width=work[0], height=work[1], inputs=inputs)
    result = _fit(run(client, key, task), work)
    _noted(client, work, job.size, spec, "fitted the result to")
    return result.resize(job.size, Image.Resampling.LANCZOS)


def _erase(client, key, job, spec):
    """Remove what the mask covers: no words, no size sent, the result at the picture's size."""
    work = _input(job.size, spec.least)
    task = _task(job, spec, inputs={"image": _uri(cm.pixels(job.picture, work)), "mask": _uri(job.mask(work))})
    result = _fit(run(client, key, task), work)
    return result.resize(job.size, Image.Resampling.LANCZOS)


_SHAPES = {"classic": _classic, "references": _with_references, "fill": _fill, "expand": _expand,
           "margins": _margins, "seed": _seed, "image": _image, "erase": _erase}


def _legacy(job):
    """Whether this is one of 0.50's requests, sent exactly as then."""
    return job.task in _LEGACY.get(job.model.model, ()) and not job.references


def request(client, key, job):
    """The cloud_models hook. The selection goes as the model takes it (job.mask: white where it paints for every
    Runware model); references after the picture, in the artist's order."""
    if _legacy(job):
        return render(client, key, job.task, job.prompt, job.size, job.picture, job.selection, job.model.model)
    spec = _SPECS.get(job.model.model)
    if spec is None or job.task not in job.model.tasks:
        raise ValueError(cm.UNSUPPORTED)
    return _SHAPES[spec.kind](client, key, job, spec)
