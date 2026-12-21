# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Image adapters for Automatic and explicit, validated model choices.

A request returns one complete image aligned to the requested canvas. The caller
applies the artist's original selection locally, including any soft edges. The models and their requests live in
cloud_models and the provider modules; this module keeps Automatic's choices and the views older callers use.
"""

from __future__ import annotations

from PIL import Image

from . import cloud_banana, cloud_fal, cloud_magnific, cloud_openai, cloud_runware
from . import cloud_models as cm

_NO_IMAGE = cm.NO_IMAGE
_AUTOMATIC = {"openai": cloud_openai, "fal": cloud_fal, "magnific": cloud_magnific, "runware": cloud_runware,
              "bananaapi": cloud_banana}
# The model Automatic uses per (provider, task), by name. OpenRouter's Generate is cloud_advice's (cloud_route).
MODELS = {(provider, task): cm.automatic(provider, task).name
          for provider, source in _AUTOMATIC.items() for task in source.AUTOMATIC}
# The providers that may be sent the picture and selection. Banana API is never one: it takes words only.
SENDS_PICTURES = ("openai", "fal", "magnific", "runware")
# Every built-in model but OpenRouter's, as {provider: {model: (name, tasks)}}.
MODEL_OPTIONS = {provider: {m.model: (m.name, m.tasks) for m in cm.builtin() if m.provider == provider}
                 for provider in _AUTOMATIC}


def _working_size(size: tuple[int, int]) -> tuple[int, int]:
    """A single common frame for the pixels and selection, near 1 to 1.5 MP."""
    return cm.FREE.frame(size)


_pixels = cm.pixels
_png = cm.png
_base64 = cm.b64
_required = cm.required
_first = cm.first


def render(
    provider: str,
    key: str,
    task: str,
    prompt: str,
    size: tuple[int, int],
    image: Image.Image | None,
    mask: Image.Image | None,
    client,
    *,
    model: str | None = None,
    references=(),
) -> Image.Image:
    """Render one image with Automatic's model for the task, or the named one. Fail before upload for invalid
    requests, without retrying a paid call."""
    cm.check_key(key)
    if (provider, task) not in MODELS or min(size) < 1:
        raise ValueError("Invalid cloud image request.")
    if model is None:
        chosen = cm.automatic(provider, task)
    else:
        chosen = cm.find(f"cloud:{provider}:{model}") if isinstance(model, str) else None
        if chosen is None or task not in chosen.tasks:
            raise ValueError(cm.UNSUPPORTED)
    return cm.render(chosen, key, task, prompt, size, image, mask, client, references=references)
