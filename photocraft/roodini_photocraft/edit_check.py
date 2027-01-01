# SPDX-License-Identifier: Apache-2.0
"""Compare replacement candidates while all the staged results are still available."""

from __future__ import annotations

import re
from dataclasses import replace

from PIL import Image, ImageChops, ImageFilter, ImageStat

from roodini.remote_models import QWEN21_LIGHTNING_ID, TURBO_ID

from .removal_check import _composite_crop

# At this scale the original selection spans about 100 pixels. Ignore the first two pixels
# beyond its outline (normal edge blending), then check out to the usual 8% swap expansion.
SIDE = 128
MAX_PIXELS = 4_000_000
DETAIL_FLOOR = 8  # Mean RGB deviation from a one-pixel blur at preview scale.
# An edit changed nothing to be seen when, softened a little (a model redraws the finest grain whatever it is asked), fewer
# than one pixel in 2,000 of the selection differs by SEEN levels, and the whole of it by less than SLIGHT on average.
# FIBO's six edits that left a red shirt red measured none and 4.3 at most; the least it did, the shirt's print alone in
# green, 1 in 11 and 8.3 (2026-12-24).
SEEN, FEW, SLIGHT = 24, 1 / 2000, 6.0
# Where the model cut something out and left the rest see-through, the photo shows there, and the edges of the thing are drawn
# anew all round: lines, up to 1 pixel in 230 of the photo. So only what is left of a change without its outer EDGE pixels
# counts then. That was 1 in 590 at most in nine such pictures, for the shadow of a dog that the model had kept faintly
# (2026-12-31). SEE_THROUGH: so much of the result shows the photo; it was 40 % at least there, and nothing in every full one.
SEE_THROUGH, EDGE, FEW_CUT = 0.2, 4, 1 / 400


def _mean(image, mask):
    return sum(ImageStat.Stat(image, mask).mean) / 3


def _detail(image, mask):
    blurred = image.filter(ImageFilter.GaussianBlur(1))
    return _mean(ImageChops.difference(image, blurred), mask)


def _preview(visible, layer, crop, size):
    # A pixel mask is feathered before display. Work on a copy and keep both actual layers intact.
    if layer.feather > 0:
        bounds = (layer.origin.width, layer.origin.height)
        mask = Image.frombuffer("L", bounds, layer.mask, "raw", "L", 0, 1)
        mask = mask.filter(ImageFilter.GaussianBlur(layer.feather / 2))
        layer = replace(layer, mask=mask.tobytes(), feather=0)
    return _composite_crop(visible, None, layer, crop).resize(size, Image.Resampling.BILINEAR)


def only_cut_out(visible, selection, layer) -> bool:
    """Whether the model merely cut something out for ``layer``: what it left see-through shows the photo, and what it drew is
    the photo, too."""
    return layer.see_through >= SEE_THROUGH and unchanged(visible, selection, [layer], edges=True)


def unchanged(visible, selection, layers, *, edges=False) -> bool:
    """Whether every one of ``layers`` left what is selected as it was. ``edges``: but for lines drawn anew."""
    core = selection.point([0] * 128 + [255] * 128)
    box = core.getbbox()
    if not box or not layers:
        return False
    core = core.crop(box)
    step = max(1, round((core.width * core.height / MAX_PIXELS) ** 0.5))  # a whole large picture: a smaller copy says it

    def seen(picture):
        return (picture if step == 1 else picture.reduce(step)).filter(ImageFilter.BoxBlur(2))

    core = core if step == 1 else core.reduce(step).point([0] * 128 + [255] * 128)
    before, inside = seen(visible.crop(box).convert("RGB")), core.histogram()[255]
    for layer in layers:
        change = ImageChops.difference(before, seen(_composite_crop(visible, selection, layer, box)))
        red, green, blue = change.split()
        most = ImageChops.lighter(ImageChops.lighter(red, green), blue).point([0] * SEEN + [255] * (256 - SEEN))
        if edges:
            most = most.filter(ImageFilter.MinFilter(2 * EDGE + 1))
        if (max(ImageStat.Stat(change, core).mean) >= SLIGHT
                or ImageChops.darker(most, core).histogram()[255] > (FEW_CUT if edges else FEW) * inside):
            return False
    return inside > 0


def _samples(visible, selection, plan, layers, count):
    if (
        len(plan) != 3
        or len(layers) != 3
        or plan[0].model != TURBO_ID
        or plan[1].model != QWEN21_LIGHTNING_ID
        or plan[0].settings.get("fibo_edit_mode") != "replace"
    ):
        return None
    if any(getattr(layer, "mask_kind", None) != "pixels" or not getattr(layer, "mask", None) for layer in layers[:count]):
        return None
    if any(layer.feather > 0 and layer.origin.width * layer.origin.height > MAX_PIXELS for layer in layers[:count]):
        return None
    # Locate the solid subject even if the soft mask has a tail across the canvas.
    box = selection.point([0] * 128 + [255] * 128).getbbox()
    if not box:
        return None
    left, top, right, bottom = box
    span = max(right - left, bottom - top)
    if span < 64:
        return None
    pad = round(0.12 * span)
    crop = (
        max(0, left - pad),
        max(0, top - pad),
        min(selection.width, right + pad),
        min(selection.height, bottom + pad),
    )
    width, height = crop[2] - crop[0], crop[3] - crop[1]
    if width * height > MAX_PIXELS:
        return None
    size = tuple(max(1, round(edge * SIDE / (span + 2 * pad))) for edge in (width, height))
    core = selection.crop(crop).resize(size, Image.Resampling.BILINEAR).point([0] * 128 + [255] * 128)
    if core.histogram()[255] < 128:
        return None
    source = visible.crop(crop)
    sparse_alpha = False
    if source.mode == "RGBA":
        # Generated photos can have a few deeper alpha dips. Allow at most
        # one per 10,000 pixels, and only act on clear evidence of spill.
        # Still abstain on holes, sustained transparency or appreciable mean loss.
        alpha = source.getchannel("A").histogram()
        dips = sum(alpha[:224])
        sparse_alpha = dips > 0
        if any(alpha[:64]) or dips * 10_000 > width * height or sum(alpha[:240]) * 1000 > width * height:
            return None
        if sum((255 - level) * n for level, n in enumerate(alpha)) > width * height:
            return None
    before = source.convert("RGB").resize(size, Image.Resampling.BILINEAR)
    previews = [_preview(visible, layer, crop, size) for layer in layers[:count]]
    return core, sparse_alpha, before, previews


def prefer_preserve(prompt, visible, selection, plan, layers) -> bool:
    """For a change of material, check the third result before accepting a changed background."""
    if (len(plan) != 3 or plan[2].model != TURBO_ID or plan[2].settings.get("fibo_edit_mode") != "preserve"
            or not re.search(r"\b(?:turn|convert|transform|change|make)\b", prompt, re.IGNORECASE)
            or not re.search(r"\b(?:copper|metal|gold|silver|bronze|brass|ceramic|wood|stone|marble|glass|porcelain)\b", prompt, re.IGNORECASE)
            or not re.search(r"\b(?:identical|unchanged|same|preserve|retain)\b", prompt, re.IGNORECASE)):
        return False
    sample = _samples(visible, selection, plan, layers, 3)
    if sample is None:
        return False
    core, sparse_alpha, before, (_, chosen, preserve) = sample
    if sparse_alpha:
        return False
    # Compare only when Preserve makes a real change, retains the shape's
    # fine details and substantially reduces the cast on a quiet surround.
    rim = ImageChops.subtract(core.filter(ImageFilter.MaxFilter(7)), core)
    if rim.histogram()[255] < 128:
        return False
    old = ImageChops.difference(before, chosen)
    new = ImageChops.difference(before, preserve)
    return (_mean(new, core) >= max(30, 0.60 * _mean(old, core))
            and _detail(preserve, core) >= max(4, 0.9 * _detail(before, core), 0.9 * _detail(chosen, core))
            and _mean(old, rim) >= max(6, 1.5 * _mean(new, rim)))


def prefer_second(visible, selection, plan, layers, *, share=0.0) -> bool:
    """Compare two replacement edits when Qwen has made a substantive alternative.

    On archived object swaps, a large rewrite beyond the old outline often touched adjacent subjects.
    An excessive increase in fine detail inside it also accompanied clutter and duplicated parts.
    Neither test can recognize the requested object. Keep all choices, and abstain on weak evidence.
    """
    sample = _samples(visible, selection, plan, layers, 2)
    if sample is None:
        return False
    core, sparse_alpha, before, (first, second) = sample
    change = ImageChops.difference(second, before)
    amount = _mean(change, core)
    if amount < 24:
        return False
    other_detail = _detail(second, core)
    if other_detail < 3:
        return False  # Avoid promoting a flat patch or a smear.
    original = ImageChops.difference(first, before)
    first_amount = _mean(original, core)
    if amount < first_amount / 2:
        return False  # The quieter edit may simply have left the original in place.
    if share >= 0.30:
        # Broad, tightly framed swaps rarely expose an eight-pixel outer band.
        # Prefer a clean immediate rim only with comparable change and detail.
        if sparse_alpha or share >= 0.50:
            return False
        rim = ImageChops.subtract(core.filter(ImageFilter.MaxFilter(7)), core)
        return (rim.histogram()[255] >= 128 and amount >= first_amount
                and other_detail >= 0.9 * _detail(first, core)
                and _mean(original, rim) > max(12, 2.5 * _mean(change, rim)))
    band = ImageChops.subtract(core.filter(ImageFilter.MaxFilter(17)), core.filter(ImageFilter.MaxFilter(5)))
    if band.histogram()[255] >= 128:
        spill, alternative = _mean(original, band), _mean(change, band)
        if spill > max(16, 2.5 * alternative):
            return True
        # For a large swap, favour a cleaner boundary when the alternative
        # makes a comparable change and retains the first repair's detail.
        large = 0.15 <= share < 0.30
        if alternative > spill + 8:
            return False
        if not sparse_alpha and amount > 4 * first_amount / 3:
            return True
        if large:
            first_detail = _detail(first, core)
            if spill > alternative + 8 and amount >= 0.9 * first_amount and other_detail >= 0.9 * first_detail:
                return True
            # A clean outer band can hide a replacement cut off right at the
            # selection. Keep a detailed first edit when the second changes
            # less of the subject or leaves a stronger immediate seam.
            if not sparse_alpha and max(spill, alternative) < 2 and DETAIL_FLOOR <= first_detail <= 1.3 * other_detail:
                if amount < 0.9 * first_amount:
                    return False
                rim = ImageChops.subtract(core.filter(ImageFilter.MaxFilter(7)), core)
                if rim.histogram()[255] >= 128 and _mean(change, rim) > _mean(original, rim) + 8:
                    return False
            # Replace often kept parts of large subjects. Size alone was a poor
            # predictor when it retained fine detail without adding clutter.
            return not sparse_alpha and not (DETAIL_FLOOR <= first_detail <= _detail(before, core))
    return not sparse_alpha and _detail(first, core) > max(DETAIL_FLOOR, 1.3 * max(_detail(before, core), other_detail))
