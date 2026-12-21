# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""One description of every cloud image model (``CloudModel``), and the one way a request reaches its provider.

Each provider module (cloud_openai, cloud_fal, cloud_magnific, cloud_runware, cloud_banana, cloud_openrouter) lists
its models in ``catalog()``, names the ones Automatic uses in ``AUTOMATIC`` and sends a request in
``request(client, key, job)``. ``render`` checks everything a request may carry before any of it is sent: the key, the
task, the picture and selection, the reference pictures and their number, and that a model which takes words only is
given nothing else. The hook then gets a ``Job``: the selection already in the model's own polarity on request
(``Job.mask``), the references as clean pictures, and it returns one picture of exactly the canvas's size.

Nothing here reads a key, a setting or the network. A description comes from Roodini's own code only: a catalog row
read back from a file or a provider's list is rebuilt from these descriptions (cloud_catalog.validate), never replayed.
Each provider module lists its models with these fields.
"""

from __future__ import annotations

import base64
import io
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

from PIL import Image, ImageOps

# generate: a new picture from words (and references); edit: inside the selection; instruct: the whole picture by an
# instruction, no selection; remove: the selected object, no words; outpaint: Expand, empty margins around the picture.
TASKS = ("generate", "edit", "instruct", "remove", "outpaint")
# The menus' tools (cloud-models.json's modes) and the tasks each covers. Edit is both kinds of edit.
TOOLS = {"generate": ("generate",), "edit": ("edit", "instruct"), "remove": ("remove",), "outpaint": ("outpaint",)}
PICTURE_TASKS = ("edit", "instruct", "remove", "outpaint")
MASKED = ("edit", "remove", "outpaint")
MASKS = ("white", "black")  # the colour of the area a model changes in the mask it is sent
PROVIDERS = ("openai", "fal", "magnific", "runware", "bananaapi", "openrouter")
MOST_REFERENCES = 16
NO_IMAGE = "No usable cloud image was returned."
UNSUPPORTED = "This model does not support the requested operation."
_MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,159}", re.ASCII)
_RATIO = re.compile(r"[1-9]\d?(?:\.\d{1,3})?:[1-9]\d?(?:\.\d{1,3})?", re.ASCII)
_SAME_SHAPE = 0.06  # the most a returned picture's proportions may differ (log of the ratio)


def tool_of(task):
    """The menu tool a task belongs to ("instruct" is Edit's)."""
    return next((tool for tool, tasks in TOOLS.items() if task in tasks), "")


def _plain(name):
    return (isinstance(name, str) and 1 <= len(name) <= 100 and name.isprintable() and name.strip() == name
            and not any(c in name for c in '<>&"\\') and "://" not in name)


@dataclass(frozen=True)
class SizeRule:
    """How a model takes its size.

    ``free``: a width and height of its own, each ``low`` to ``high`` pixels and a multiple of ``multiple``; Roodini
    draws about ``pixels`` (the least and most) and fits the result to the canvas (``frame``). ``ratios``: one of the
    listed aspect ratios (``ratio``) at a resolution tier (``tier``): ``tiers`` are (name, most canvas pixels it
    serves), smallest first, and the last serves every larger canvas. ``longest``: the most elongated canvas (long
    side / short side) the model is offered for."""

    kind: str = "free"
    low: int = 64
    high: int = 2048
    multiple: int = 16
    pixels: tuple[int, int] = (1024 * 1024, 1536 * 1024)
    ratios: tuple[str, ...] = ()
    tiers: tuple[tuple[str, float], ...] = ()
    longest: float = 3.0

    def __post_init__(self):
        object.__setattr__(self, "ratios", tuple(self.ratios))
        object.__setattr__(self, "tiers", tuple((str(n), float(p)) for n, p in self.tiers))
        object.__setattr__(self, "pixels", tuple(self.pixels))
        if self.kind not in ("free", "ratios") or not 1 <= self.multiple <= 256 or not 1 <= self.low <= self.high:
            raise ValueError("Invalid size rule.")
        if not 0 < self.pixels[0] <= self.pixels[1] or self.longest < 1:
            raise ValueError("Invalid size rule.")
        if self.kind == "ratios" and (not self.ratios or not all(_RATIO.fullmatch(r) for r in self.ratios)):
            raise ValueError("Invalid size rule.")

    def check(self, size):
        if max(size) > self.longest * min(size):
            raise ValueError("This image is too elongated for the cloud model.")

    def frame(self, size):
        """The width and height to ask for: about ``pixels`` in all, the canvas's shape, each side a multiple."""
        self.check(size)
        w, h = size
        area = w * h
        scale = math.sqrt(max(self.pixels[0], min(self.pixels[1], area)) / area)
        a, b = (max(self.low, min(self.high, round(n * scale / self.multiple) * self.multiple)) for n in size)
        most = self.longest
        return min(a, int(most * b)), min(b, int(most * a))

    def ratio(self, size):
        """The listed aspect ratio nearest the canvas's."""
        want = size[0] / size[1]

        def distance(r):
            x, y = map(float, r.split(":"))
            return abs(math.log(want * y / x))

        return min(self.ratios, key=distance)

    def tier(self, size):
        """The smallest resolution tier that serves the canvas, or "" when there are none."""
        area = size[0] * size[1]
        return next((name for name, most in self.tiers if area <= most), self.tiers[-1][0] if self.tiers else "")

    def row(self):
        data = {"kind": self.kind, "longest": self.longest}
        if self.kind == "free":
            data.update(low=self.low, high=self.high, multiple=self.multiple)
        else:
            data.update(ratios=list(self.ratios), tiers=[name for name, _ in self.tiers])
        return data


FREE = SizeRule()


@dataclass(frozen=True)
class CloudModel:
    """One model of one provider, as Roodini offers it. Every field is Roodini's own, never a provider's reply.

    ``references``: the most reference pictures per task (a task left out takes none). ``mask``: the colour of the
    area the model changes in its mask; Roodini's own selection is white there, and ``Job.mask`` inverts it for a
    "black" model. ``seed`` / ``negative`` / ``count``: whether the model can take a fixed seed, an Avoid text and more
    than one result (cloud jobs send none of them yet: the artist's settings must be the defaults). ``sends_pictures``:
    False for a provider that takes words only (Banana API), whatever is asked. ``default_on``: the menu tools
    (``TOOLS``) where the model is in the best-of list until the artist chooses (True: all of its tools).
    ``unconfirmed``: facts not checked live yet, in a few words; "" when all were. ``options``: fixed request options
    of Roodini's own (or validated from a public list, cloud_catalog), for the provider's hook."""

    provider: str
    model: str
    name: str
    tasks: tuple[str, ...]
    references: Mapping[str, int] = field(default_factory=dict)
    mask: str = "white"
    size: SizeRule = FREE
    seed: bool = False
    negative: bool = False
    count: bool = False
    sends_pictures: bool = True
    price: str = ""
    default_on: Any = ()
    unconfirmed: str = ""
    options: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        tasks = tuple(t for t in TASKS if t in self.tasks)
        if (self.provider not in PROVIDERS or not isinstance(self.model, str) or not _MODEL_ID.fullmatch(self.model)
                or ".." in self.model or "//" in self.model or not _plain(self.name)
                or not tasks or len(tasks) != len(tuple(self.tasks)) or len(set(self.tasks)) != len(tasks)):
            raise ValueError("Invalid cloud model description.")
        references = dict(self.references)
        if any(t not in tasks or type(n) is not int or not 0 <= n <= MOST_REFERENCES for t, n in references.items()):
            raise ValueError("Invalid cloud model description.")
        if self.mask not in MASKS or not isinstance(self.size, SizeRule):
            raise ValueError("Invalid cloud model description.")
        if not all(type(v) is bool for v in (self.seed, self.negative, self.count, self.sends_pictures)):
            raise ValueError("Invalid cloud model description.")
        if not self.sends_pictures and (set(tasks) - {"generate"} or any(references.values())):
            raise ValueError("A model that takes words only cannot be sent pictures.")
        tools = tuple(tool for tool, covered in TOOLS.items() if set(covered) & set(tasks))
        on = self.default_on
        on = tools if on is True else () if on is False else tuple(tool for tool in TOOLS if tool in on)
        if set(on) - set(tools) or (self.default_on not in (True, False) and len(on) != len(tuple(self.default_on))):
            raise ValueError("Invalid cloud model description.")
        if not isinstance(self.price, str) or not isinstance(self.unconfirmed, str):
            raise ValueError("Invalid cloud model description.")
        object.__setattr__(self, "tasks", tasks)
        object.__setattr__(self, "references", MappingProxyType({t: n for t, n in references.items() if n}))
        object.__setattr__(self, "default_on", on)
        object.__setattr__(self, "options", MappingProxyType(dict(self.options)))

    @property
    def id(self):
        return f"cloud:{self.provider}:{self.model}"

    def max_references(self, task):
        return self.references.get(task, 0)

    def tools(self):
        """The menu tools that can show this model."""
        return tuple(tool for tool, covered in TOOLS.items() if set(covered) & set(self.tasks))

    def row(self):
        """The JSON-safe catalog row: what a menu, a file and the browser see. Read back through cloud_catalog.validate,
        which rebuilds it from the description and ignores anything else a row carries."""
        data = {
            "id": self.id,
            "provider": self.provider,
            "name": self.name,
            "tasks": list(self.tasks),
            "references": dict(self.references),
            "mask": self.mask,
            "size": self.size.row(),
            "seed": self.seed,
            "negative": self.negative,
            "count": self.count,
            "sends_pictures": self.sends_pictures,
            "price": self.price,
            "default_on": list(self.default_on),
            "unconfirmed": self.unconfirmed,
        }
        for key, value in self.options.items():
            data[key] = list(value) if isinstance(value, tuple) else value
        return data


def _modules():
    from . import cloud_banana, cloud_fal, cloud_magnific, cloud_openai, cloud_openrouter, cloud_runware

    return {"openai": cloud_openai, "fal": cloud_fal, "magnific": cloud_magnific, "runware": cloud_runware,
            "bananaapi": cloud_banana, "openrouter": cloud_openrouter}


def module(provider):
    """The provider's module: its ``catalog()``, ``AUTOMATIC`` and ``request``."""
    modules = _modules()
    if provider not in modules:
        raise ValueError("Unknown cloud provider.")
    return modules[provider]


def builtin():
    """Every model Roodini offers, in its providers' order. Built afresh: a provider may offer a model only while one of
    its switches says so (cloud_banana.OFFER_UNCONFIRMED)."""
    models, seen = [], set()
    for provider, source in _modules().items():
        for model in source.catalog():
            if not isinstance(model, CloudModel) or model.provider != provider or model.id in seen:
                raise ValueError("Invalid cloud model catalog.")
            seen.add(model.id)
            models.append(model)
    return models


def find(model_id):
    """The built-in model with this id ("cloud:provider:model"), or None."""
    return next((m for m in builtin() if m.id == model_id), None) if isinstance(model_id, str) else None


def automatic(provider, task):
    """The model Automatic uses for this provider and task, or None."""
    name = getattr(module(provider), "AUTOMATIC", {}).get(task)
    return find(f"cloud:{provider}:{name}") if name else None


def references_words(limit):
    if not limit:
        return "This model takes no reference pictures. Remove them or choose a model that takes them."
    noun = "reference" if limit == 1 else "references"
    return f"This model takes {limit} {noun}. Remove extras or change models."


# Pictures, as every hook sends them.

def pixels(image, size):
    """Flatten transparencies without sending hidden colours, EXIF or document metadata."""
    result = Image.new("RGB", image.size, (128, 128, 128))
    result.paste(image.convert("RGB"), mask=image.convert("RGBA").getchannel("A"))
    return result.resize(size, Image.Resampling.LANCZOS) if size != image.size else result


def png(image):
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def b64(image):
    return base64.b64encode(png(image)).decode("ascii")


def data_uri(image):
    return "data:image/png;base64," + b64(image)


def required(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(NO_IMAGE)
    return value


def first(result, name, key):
    """``result[name][0][key]``, a non-empty string, or the error that no usable picture came back."""
    entries = result.get(name) if isinstance(result, dict) else None
    if not isinstance(entries, list) or not entries or not isinstance(entries[0], dict):
        raise ValueError(NO_IMAGE)
    return required(entries[0].get(key))


def aligned(result, size):
    """A picture drawn at the canvas's shape, at the canvas's size. A substantial change of shape is refused: the
    result would no longer line up with the picture under it."""
    if abs(math.log(result.width * size[1] / (result.height * size[0]))) > _SAME_SHAPE:
        raise ValueError("The cloud result changed the image proportions.")
    return result if result.size == size else result.resize(size, Image.Resampling.LANCZOS)


def filled(result, size):
    """A new picture at the canvas's size, cropped to its shape (a model that draws set shapes)."""
    return ImageOps.fit(result, size, Image.Resampling.LANCZOS)


def _reference(item):
    """A reference picture with no metadata: RGB, or RGBA where it has transparency."""
    if isinstance(item, (bytes, bytearray)):
        with Image.open(io.BytesIO(bytes(item)), formats=("PNG",)) as source:
            source.load()
            item = source.copy()
    if not isinstance(item, Image.Image):
        raise ValueError("Invalid reference picture.")
    alpha = "A" in item.getbands() or "transparency" in item.info
    picture = item.convert("RGBA" if alpha else "RGB")
    picture.info.clear()
    return picture


@dataclass(frozen=True)
class Job:
    """One checked request, for a provider's ``request(client, key, job)``.

    ``picture``: the canvas (edit, instruct, remove, outpaint) or None (generate). ``selection``: Roodini's own
    selection at the canvas's size, white where the model may change it, every partly selected pixel made white; None
    for generate and instruct. ``references``: the reference pictures to send, in the artist's order."""

    model: CloudModel
    task: str
    prompt: str
    size: tuple[int, int]
    picture: Image.Image | None = None
    selection: Image.Image | None = None
    references: tuple[Image.Image, ...] = ()

    def mask(self, size=None):
        """The selection as this model takes it: at ``size`` (the canvas's by default), every partly covered pixel in
        the edit area, which is black for a "black" model and white otherwise."""
        if self.selection is None:
            raise ValueError("This request has no selection.")
        selection = self.selection
        if size is not None and tuple(size) != selection.size:
            selection = selection.resize(tuple(size), Image.Resampling.BOX).point([0] + [255] * 255)
            if selection.getbbox() is None:
                raise ValueError("The selection is too small for this resolution.")
        return ImageOps.invert(selection) if self.model.mask == "black" else selection


def check_key(key):
    if not isinstance(key, str) or not re.fullmatch(r"[!-~]{1,4096}", key):
        raise ValueError("Invalid cloud credential.")


def render(model, key, task, prompt, size, picture, mask, client, *, references=()):
    """Check a request, then send it through the model's provider: one picture of ``size``. Fails before anything
    is sent for an invalid request, and never retries a paid call. The caller handles consent (which providers and
    whether pictures may be sent) and the final compositing, with the artist's own selection and its soft edges."""
    check_key(key)
    if not isinstance(model, CloudModel):
        raise ValueError("Invalid cloud model description.")
    size = tuple(size)
    if task not in model.tasks or len(size) != 2 or min(size) < 1:
        raise ValueError(UNSUPPORTED)
    references = tuple(references or ())
    if len(references) > model.max_references(task):
        raise ValueError(references_words(model.max_references(task)))
    if not model.sends_pictures and (picture is not None or mask is not None or references):
        raise ValueError("This provider takes words only.")
    selection = None
    if task == "generate":
        if picture is not None or mask is not None:
            raise ValueError("Text generation accepts a prompt only.")
    elif task == "instruct":
        if picture is None or picture.size != size or mask is not None:
            raise ValueError("A whole-picture edit takes the picture and no selection.")
    else:
        if picture is None or mask is None or picture.size != size or mask.size != size or mask.mode != "L":
            raise ValueError("The image and selection need to share the same canvas.")
        # A soft selection still needs a solid centre for the model. The original grey ramp stays for the local
        # compositing step.
        selection = mask.point([0] + [255] * 255)
        selection.info.clear()
        if selection.getbbox() is None:
            raise ValueError("The selection is empty.")
    job = Job(model, task, prompt, size, picture, selection, tuple(_reference(r) for r in references))
    result = module(model.provider).request(client, key, job)
    if not isinstance(result, Image.Image) or result.size != size:
        raise ValueError(NO_IMAGE)
    return result
