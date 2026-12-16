# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Public image catalogs for manual selection. Browsing never needs an API key."""

from __future__ import annotations

import re

from PIL import Image, ImageOps

from . import cloud_advice, cloud_http, cloud_images

_ROUTER_URL = "https://openrouter.ai/api/v1/images/models"
_ROUTER_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}/[A-Za-z0-9][A-Za-z0-9_.-]{0,95}(?::free)?")
_RATIO = re.compile(r"[1-9]\d?(?:\.\d{1,3})?:[1-9]\d?(?:\.\d{1,3})?", re.ASCII)
_FORMATS = ("png", "jpeg", "webp")
_RESOLUTIONS = ("1K", "768", "512", "1.5K", "2K")
# These models all accept text-only prompts and the same 1K aspect ratios.
_ROUTER_STARTERS = {
    "google/gemini-nano-banana-3": "Nano Banana 3",
    "google/gemini-nano-banana-2.1": "Nano Banana 2.1",
    cloud_advice.IMAGE_MODEL: "Nano Banana 2 (Gemini 3.1 Flash Image)",
    "google/gemini-3.1-flash-lite-image": "Nano Banana 2 Lite (Gemini 3.1 Flash Lite Image)",
}
_INVALID = "Unsupported cloud model or capabilities."


def _fixed(provider, model):
    if provider == "openrouter":
        name = _ROUTER_STARTERS[model]
        return {
            "id": "cloud:openrouter:" + model,
            "provider": provider,
            "name": name,
            "tasks": ["generate"],
            "ratios": list(cloud_advice.IMAGE_RATIOS),
            "resolution": "1K",
            "supports_n": True,
        }
    name, tasks = cloud_images.MODEL_OPTIONS[provider][model]
    return {"id": f"cloud:{provider}:{model}", "provider": provider, "name": name, "tasks": list(tasks)}


def builtin():
    """Offline choices, independent of which models the user adds to their menus."""
    catalogs = {**cloud_images.MODEL_OPTIONS, "openrouter": _ROUTER_STARTERS}
    return [_fixed(provider, model) for provider, models in catalogs.items() for model in models]


def validate(row):
    """Rebuild a JSON-safe choice. Never replay arbitrary catalog metadata as request options."""
    if not isinstance(row, dict) or not isinstance(row.get("id"), str):
        raise ValueError(_INVALID)  # noqa: TRY004 - malformed rows are invalid catalog data
    parts = row["id"].split(":", 2)
    if len(parts) != 3 or parts[0] != "cloud" or row.get("provider") != parts[1]:
        raise ValueError(_INVALID)
    _, provider, model = parts
    if model in cloud_images.MODEL_OPTIONS.get(provider, {}) or (
        provider == "openrouter" and model in _ROUTER_STARTERS
    ):
        return _fixed(provider, model)

    # Only OpenRouter's dedicated Images endpoint accepts dynamically discovered IDs.
    # IDs are JSON values, never interpolated into URLs or HTTP headers.
    if provider != "openrouter" or row.get("tasks") != ["generate"] or not _ROUTER_ID.fullmatch(model) or ".." in model:
        raise ValueError(_INVALID)
    ratios = row.get("ratios")
    resolution = row.get("resolution")
    output = row.get("output_format")
    supports_n = row.get("supports_n")
    if (
        not isinstance(ratios, list)
        or len(ratios) > 64
        or not all(isinstance(r, str) and _RATIO.fullmatch(r) for r in ratios)
        or resolution not in (None, *_RESOLUTIONS)
        or output not in (None, *_FORMATS)
        or not isinstance(supports_n, bool)
    ):
        raise ValueError(_INVALID)
    name = row.get("name")
    if (
        not isinstance(name, str)
        or not 1 <= len(name) <= 100
        or not name.isprintable()
        or any(c in name for c in '<>&"\\')
        or "://" in name
        or not name.strip()
    ):
        name = model
    return {
        "id": row["id"],
        "provider": provider,
        "name": name.strip(),
        "tasks": ["generate"],
        "ratios": list(dict.fromkeys(ratios)),
        "resolution": resolution,
        "output_format": output,
        "supports_n": supports_n,
    }


def _enum(params, key):
    data = params[key]
    if not isinstance(data, dict) or data.get("type") != "enum":
        raise ValueError(_INVALID)
    values = data.get("values")
    if not isinstance(values, list) or len(values) > 128 or not all(isinstance(v, str) for v in values):
        raise ValueError(_INVALID)
    return values


def _permits(params, key, number):
    if key not in params:
        return True
    spec = params[key]
    return (
        isinstance(spec, dict)
        and spec.get("type") == "range"
        and type(spec.get("min")) is int
        and type(spec.get("max")) is int
        and spec["min"] <= number <= spec["max"]
    )


def _router_entry(item):
    model = item["id"]
    arch = item["architecture"]
    inputs, outputs = arch["input_modalities"], arch["output_modalities"]
    params = item["supported_parameters"]
    if (
        not isinstance(model, str)
        or not isinstance(params, dict)
        or not isinstance(inputs, list)
        or "text" not in inputs
        or set(inputs) - {"text", "image", "file"}
        or not isinstance(outputs, list)
        or "image" not in outputs
        or set(outputs) - {"image", "text"}
        or not _permits(params, "input_references", 0)
        or not _permits(params, "n", 1)
    ):
        raise ValueError(_INVALID)
    row = {
        "id": "cloud:openrouter:" + model,
        "provider": "openrouter",
        "name": item.get("name"),
        "tasks": ["generate"],
        "ratios": [],
        "supports_n": "n" in params,
    }
    if "aspect_ratio" in params:
        row["ratios"] = [r for r in _enum(params, "aspect_ratio") if r != "auto"]
    for key, allowed in (("resolution", _RESOLUTIONS), ("output_format", _FORMATS)):
        if key in params:
            options = _enum(params, key)
            value = next((v for v in allowed if v in options), None)
            if not value:  # e.g. vector-only renderers
                raise ValueError(_INVALID)
            row[key] = value
    return validate(row)


def discover(provider):
    """Explicit refresh. The other providers use curated, adapter-specific catalogs."""
    if provider not in (*cloud_images.MODEL_OPTIONS, "openrouter", "anthropic"):
        raise ValueError("Unknown cloud provider.")
    rows = {row["id"]: row for row in builtin() if row["provider"] == provider}
    if provider != "openrouter":
        return list(rows.values())
    try:
        response = cloud_http.Client(provider, lambda: None, timeout=12).json(_ROUTER_URL)
        items = response["data"]
        if not isinstance(items, list) or not 0 < len(items) <= 4096:
            raise ValueError(_INVALID)
        accepted = False
        for item in items:
            try:
                row = _router_entry(item)
            except (ValueError, KeyError, TypeError):
                continue
            rows.setdefault(row["id"], row)
            accepted = True
        if not accepted:
            raise ValueError(_INVALID)
    except (cloud_http.CloudError, OSError, ValueError, TypeError, KeyError, RecursionError):
        raise ValueError("Could not refresh the OpenRouter image catalog. Please try again.") from None
    return sorted(rows.values(), key=lambda row: (row["name"].casefold(), row["id"]))


def render(row, key, task, prompt, size, image, mask, client):
    """Send only the requested model. The caller handles consent and final compositing."""
    choice = validate(row)
    if task not in choice["tasks"]:
        raise ValueError("This model does not support the requested operation.")
    model = choice["id"].split(":", 2)[2]
    if choice["provider"] == "openrouter":
        if image is not None or mask is not None:
            raise ValueError("Text generation accepts a prompt only.")
        result = cloud_advice.generate(
            key,
            prompt,
            size,
            client,
            model=model,
            ratios=choice["ratios"],
            resolution=choice["resolution"],
            output_format=choice.get("output_format"),
            supports_n=choice["supports_n"],
        )
        return ImageOps.fit(result, size, Image.Resampling.LANCZOS)
    return cloud_images.render(choice["provider"], key, task, prompt, size, image, mask, client, model=model)
