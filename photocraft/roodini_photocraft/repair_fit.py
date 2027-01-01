# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What + More says about a method that is not made for what is marked now.

A name such as "small things" or "plain backgrounds" is read as a promise by whoever has a wire, or is in a hurry: LaMa left fog
where a heap of cables had been, and the patch without AI put a second rear end of the person's own car into the yard. The menu
offers them all the same, last, and says beside them why not."""

from __future__ import annotations

from typing import Any

from roodini.geometry import Rect, plan_native_removal
from roodini.remote_models import LAMA_ID

from . import removal_plan
from .local_removal import smooth_background
from .removal_advice import TEXTURE_REMOVAL
from .removal_structure import structured_background

SMALL = frozenset({"default", "mat-places512", *removal_plan.FAMILIES["lama"]})  # made for thin and small things
TOO_LARGE = "this is too large for it"
NOT_PLAIN = "it is not plain here"


def plain(visible: Any, selection: Any) -> bool | None:
    """Whether the patch without AI would find plain surroundings, as ``bridge.remove_with_texture`` looks at them. For a removal that
    did not try it: while only the first part of the AI is there."""
    try:
        left, top, right, bottom = selection.getbbox()
        context = plan_native_removal(Rect(left, top, right - left, bottom - top), Rect(0, 0, *visible.size)).context
        box = context.x, context.y, context.right, context.bottom
        source, alpha = visible.crop(box), selection.crop(box)
        return any(way(source, alpha, lambda *_said: None, lambda: False, horizontal=0.5) is not None
                   for way in (structured_background, smooth_background))
    except Exception:  # noqa: BLE001 - then the menu says nothing about it
        return None


def why_not(service: Any, method: str) -> str:
    """Why ``method`` is not made for the removal whose results wait in ``service``, in a few words, or "" (it is, or nobody knows)."""
    if method in SMALL:
        share = getattr(service, "_removal_share", None)
        if not isinstance(share, float) or getattr(service, "_removal_thin", None) is True or removal_plan.rated(share, {LAMA_ID}):
            return ""
        layers = getattr(service, "layers", None) or ()
        return "" if layers and all(getattr(layer, "line", False) is True for layer in layers) else TOO_LARGE
    if method == TEXTURE_REMOVAL:  # Automatic has looked, and made none
        return NOT_PLAIN if getattr(service, "_plain_around", None) is False else ""
    return ""


def in_order(service: Any, offers: list) -> list:
    """The ``offers`` of + More (canvas_dropdown.repair_methods) as (label, method, again, why not): first what rated well for a
    selection this size, then the other ones, then those that have made a result already, and last what is not made for it."""
    share = getattr(service, "_removal_share", None)
    ids = {method for _label, method, _again in offers}
    rated = [method for method, _count in removal_plan.steps(share, ids, thin=getattr(service, "_removal_thin", None) is True)
             ] if isinstance(share, float) else []
    rows = [(label, method, again, why_not(service, method)) for label, method, again in offers]

    def place(row):
        _label, method, again, why = row
        return bool(why), again, method not in rated, rated.index(method) if method in rated else 0

    return sorted(rows, key=place)
