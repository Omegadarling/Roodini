# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""More like this one: relatives of a picture Roodini has made. "Number 4 was charming", somebody said of four foxes, and nothing
gave her brothers and sisters of it: + More makes as many again of the same words, each another fox.

A model that takes reference pictures gets this one, and for every relative another view of it in words. Asked only for "another pose
and composition" FLUX 3 and Qwen drew the same picture again, twelve times out of twelve; told from where it is seen, they kept the
character, the style and the colors and made a new picture of them. The starter models take no references: they begin from the picture
itself, and change what is in it more than how it is laid out (``BEGIN``).

Only the kinds of model that were tried are here. Where none of them is at hand nobody is offered relatives (``model_for``)."""

from __future__ import annotations

import io
from collections.abc import Iterable

from PIL import Image

from roodini import workflow
from roodini.backend import FLUX3_KLEIN_EDIT_TEMPLATE, QWEN21_EDIT_TEMPLATE, GenerationCancelled
from roodini.workflow import model_display_name

from . import generate, made_with

# The views of each kind of model, in the order the relatives are made; after the last one from the start.
OTHER_WAY = "facing the other way, in a different pose, the face still visible if there is one"
POSE = "in a completely different pose, doing something else"
FAR, NEAR = "seen from further away, smaller, with more of the surroundings", "a close-up, seen from slightly below"
ABOVE = "seen from above, in a different pose"
# Another pose is beyond Qwen: the fox got two heads, and the car a man beside it.
VIEWS = {FLUX3_KLEIN_EDIT_TEMPLATE: (OTHER_WAY, POSE, FAR, NEAR, ABOVE), QWEN21_EDIT_TEMPLATE: (OTHER_WAY, NEAR, FAR)}
WORDS = ("The same character, thing or place as in {picture}, {view}. New composition. "
         "Exactly the same style, technique and colors as {picture}.")
# How much is made anew where a model begins from the picture. At 0.55 the same one came back, at 0.8 somebody else.
BEGIN = {"sd15_inpaint": 0.7}
SIDE = 2048  # the picture is given to a model no larger than this
SOME = "{made} of {asked} pictures made. {why}"


def model_for(rows: Iterable[dict], used: str = "") -> str:
    """The id of the model that makes relatives on the computer with these model ``rows``, "" where none there can: one of the kind
    that does it best, whichever has made the picture; of several of that kind the one that has made it (``used``)."""
    rows = [row for row in rows or () if isinstance(row, dict)]
    there = {model for model, _name in generate.models(rows)}
    for kind in (*VIEWS, *BEGIN):  # the best first
        able = [row["id"] for row in rows if row.get("id") in there and row.get("template") == kind
                and (kind in BEGIN or row.get("generateReferenceLimit", 0) >= 1)]
        if able:
            return used if used in able else generate.default_model(able)
    return ""


def words(template: str, view: int) -> str:
    """What a model that takes pictures is told, for the relative number ``view``."""
    syntax = workflow.generate_reference_options_of(template)[1]
    views = VIEWS[template]
    return WORDS.format(picture=syntax.replace("N", "1") if syntax else "image 1", view=views[view % len(views)])


def picture_of(layer, size: tuple[int, int] | None = None) -> bytes:
    """All of a result as a PNG: no larger than a model takes, or in ``size``."""
    picture = Image.frombytes("RGBA", (layer.origin.width, layer.origin.height), layer.rgba)
    ground = Image.new("RGB", picture.size, "white")
    ground.paste(picture, (0, 0), picture.getchannel("A"))
    if size is not None:
        ground = ground.resize(size, Image.Resampling.LANCZOS)
    else:
        ground.thumbnail((SIDE, SIDE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    ground.save(out, "PNG", compress_level=1)
    return out.getvalue()


def make(service, image, app, p: dict, seed: int, count: int) -> list:
    """``count`` relatives of the result ``p["_like"]`` as new layers for ``image``, one run each, every one seen another way. One
    that fails ends the row, and those before it are shown."""
    from .service import _choices  # it has this module

    like, model, first = p["_like"], str(p["model"]), int(p.get("_views", 0))
    entry = next((e for e in app.catalog if e.id == model), None)
    template = getattr(entry, "template", "") or ""
    name, kept = made_with.unsigned(like.name), []
    how = {"begin": (picture_of(like), BEGIN[template])} if template in BEGIN else {"reference_images": (picture_of(like),)}
    on_transfer, service.bridge.on_transfer = getattr(service.bridge, "on_transfer", None), None  # nothing goes to PhotoCraft before the last
    for number in range(count):
        if service.state.cancel_requested:
            raise GenerationCancelled("cancelled between two pictures")
        with service.state.lock:
            service.state.stage, service.state.stage_word = (number, count), "Result"
        told = str(p.get("prompt", "")) if template in BEGIN else words(template, first + number)
        try:
            with _choices(app, written=str(p.get("prompt", ""))):
                app.text_to_image(image, told, str(p.get("negative", "")) if template in BEGIN else "", 0, 0, 1,
                                  seed + first + number if seed >= 0 else seed, model, generate.KIND, **how)
        except GenerationCancelled:
            raise
        except Exception as err:  # those that are made already are still shown
            if service.state.cancel_requested or not kept:
                raise
            from . import outcome

            app.log.info("more like this one: %s failed: %s", model, err)
            service._noted(SOME.format(made=len(kept), asked=count, why=f"The next one failed ({outcome.reason(err, app)})."), "warn")
            break
        finally:
            made, image.pending, image.pending_group = list(image.pending or ()), [], ""  # held here until all are made
            image.layers = [layer for layer in image.layers if layer not in made]
        kept += made
    service.bridge.on_transfer = on_transfer
    for index, layer in enumerate(kept):
        layer.name = name if len(kept) == 1 else f"{name} ({index + 1})"
        layer.label = model_display_name(getattr(entry, "name", "") or model)
        layer.relative, layer.visible, layer.anew = True, index == 0, like.anew
    image.layers.extend(kept)
    image.pending, image.pending_group = list(kept), name if len(kept) > 1 else ""
    with service.state.lock:
        service.state.stage = (0, 1)
    service._tell_apart((*service.layers, *kept), lines=False)  # what is said of the others holds still, with the numbers of now
    return kept
