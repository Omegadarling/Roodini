# SPDX-License-Identifier: Apache-2.0
"""Did a removal remove the object? Checked on a staged result before the artist sees it."""

from __future__ import annotations

import math

from PIL import Image, ImageChops, ImageFilter, ImageStat

from roodini import quality
from roodini.geometry import Rect, plan_native_removal

from . import removal_plan, removal_tone, scratch, small_repair
from .reach import part_of, removal_mask, thin, unit
from .rim import _ring_mean

SIDE = 192  # the longer side of the context the check looks at
DETAIL_DROP = 0.10  # at least ten percentage points less fine detail than the surroundings
PATCH = 7  # levels: in an even sky a place that differs by as much is seen. Results where nothing was to be seen differed by 5 at most
# A painter's repair beside an eraser's (``invented``), on ground with less fine detail than PLAIN: levels apart, and the
# share of the hole that is as far apart.
PLAIN, APART, A_THING = 0.30, 30, 0.2


def _composite_crop(visible: Image.Image, selection: Image.Image | None, layer, crop) -> Image.Image:
    """Composite only the intersection of a check's window and the staged layer, in document coordinates."""
    result = visible.crop(crop).convert("RGB")
    origin = layer.origin
    size = (origin.width, origin.height)
    left, top = max(crop[0], origin.x), max(crop[1], origin.y)
    right, bottom = min(crop[2], origin.right), min(crop[3], origin.bottom)
    if left >= right or top >= bottom:
        return result
    part = (left - origin.x, top - origin.y, right - origin.x, bottom - origin.y)

    def read(mode, data):
        # frombuffer shares the unmodified layer bytes, even when most of the layer is outside this crop.
        plane = Image.frombuffer(mode, size, data, "raw", mode, 0, 1)
        return plane if part == (0, 0, *size) else plane.crop(part)

    pixels = read("RGBA", layer.rgba)
    alpha = pixels.getchannel("A")
    if layer.mask_kind == "pixels" and layer.mask is not None:
        alpha = ImageChops.multiply(alpha, read("L", layer.mask))
    elif layer.mask_kind == "selection" and selection is not None:
        alpha = ImageChops.multiply(alpha, selection.crop((left, top, right, bottom)))
    result.paste(pixels.convert("RGB"), (left - crop[0], top - crop[1]), alpha)
    return result


def composite(visible: Image.Image, selection: Image.Image | None, layer) -> Image.Image:
    """The canvas as PhotoCraft will show it with the staged ``layer`` on top."""
    return _composite_crop(visible, selection, layer, (0, 0, *visible.size))


def _span(core: Image.Image, axis: int) -> int:
    """Extent along one axis, discounting a stray speck at either end."""
    size = (core.width, 1) if axis == 0 else (1, core.height)
    levels = core.resize(size, Image.Resampling.BOX).tobytes()
    tail = max(255 / core.size[1 - axis] + 0.5, sum(levels) / 400)  # one pixel or 0.25% at each end

    def margin(values):
        total = 0
        for i, value in enumerate(values):
            total += value
            if total > tail:
                return i
        return len(levels)

    return max(0, len(levels) - margin(levels) - margin(reversed(levels)))


def _sparse_across_frame(selection: Image.Image, box, hist=None) -> bool:
    """Long, sparse selections such as wires or scattered objects, unlike a solid foreground subject."""
    width, height = selection.size
    if 2 * (box[2] - box[0]) < width and 2 * (box[3] - box[1]) < height:
        return False
    if hist is None:
        hist = selection.histogram()
    area = sum(level * count for level, count in enumerate(hist)) / 255
    # Stay within the range studied and require a substantial opaque core. A faint feather can
    # reach all the way to the picture's edge even when the object itself is quite compact.
    share = area / (width * height)
    sure = sum(hist[192:])
    threshold = 128
    if share > 0.10:
        # A large soft fringe can surround a thin network of branches or strings.
        # Count the confident part only if it is substantial, still small in the
        # frame, and the original mask was too diffuse to count as a broad object.
        if not (area / 3 <= sure < 2 * area / 3 and 0.01 <= sure / (width * height) <= 0.10):
            return False
        threshold = 192
    elif share < 0.01 or sure < area * 2 / 3:
        return False
    core = selection.point([0] * threshold + [255] * (256 - threshold))
    w, h = _span(core, 0), _span(core, 1)
    if not w or not h or (2 * w < width and 2 * h < height):
        return False
    fill = sum(hist[threshold:]) / (w * h)
    return fill <= 0.25 or (fill <= 0.5 and max(w, h) >= 8 * min(w, h))


def _broad_subject(selection, hist, context, mask):
    """A substantial foreground subject, excluding thin lines, faint masks and most of a canvas."""
    area = sum(level * count for level, count in enumerate(hist)) / 255
    fraction = area / (selection.width * selection.height)
    if not 0.01 <= fraction <= 0.50 or sum(hist[192:]) < 2 * area / 3:
        return False
    # Smaller subjects benefit on moderately textured surfaces. Keep the previous
    # choice on clean backdrops and dense patterns, and for uncertain samples.
    if fraction < 0.03 and not DETAIL_DROP <= (_surrounding_detail(context, mask) or 0) < 0.5:
        return False
    core = selection.point([0] * 128 + [255] * 128)
    w, h = _span(core, 0), _span(core, 1)
    return bool(w and h and max(w, h) <= 6 * min(w, h) and sum(hist[128:]) >= 0.25 * w * h)


def _detail_share(picture: Image.Image, sample: Image.Image) -> float | None:
    """Fraction of the sample with a strong luminance difference from its local average."""
    luma = picture.convert("L")
    residual = ImageChops.difference(luma, luma.filter(ImageFilter.BoxBlur(1)))
    hist = residual.histogram(mask=sample)
    count = sum(hist)
    return sum(hist[8:]) / count if count >= 64 else None


def _apart(one: Image.Image, other: Image.Image) -> Image.Image:
    """How far two pictures are apart at each pixel, in the channel where that is most."""
    red, green, blue = ImageChops.difference(one, other).split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue)


def _ground(context: Image.Image, core: Image.Image, step: int = 16) -> Image.Image:
    """``context`` with the colours around ``core`` carried into it, a ring at a time: what plain ground would look like."""
    known, picture = ImageChops.invert(core.point([0] + [255] * 255)), context
    while known.getextrema()[0] == 0:
        near, cover = _ring_mean(picture, known, step)
        reached = cover.point(lambda v: 255 if v >= 24 else 0)
        if ImageChops.subtract(reached, known).getbbox() is None:
            break  # nothing around it at all
        picture, known = Image.composite(picture, near, known), ImageChops.lighter(known, reached)
    return picture


def _rim(core: Image.Image, *, inside: bool = False) -> Image.Image:
    """Pixels 3–6 from a binary boundary at the check's scale."""
    # A 13x13 box containing even one bright pixel rounds to a nonzero value.
    # This gives the same support as a max filter without sorting neighbourhoods.
    mask = ImageChops.invert(core) if inside else core
    present = [0] + [255] * 255
    far = mask.filter(ImageFilter.BoxBlur(6)).point(present)
    near = mask.filter(ImageFilter.BoxBlur(2)).point(present)
    return ImageChops.subtract(far, near)


def _surrounding_detail(original: Image.Image, core: Image.Image) -> float | None:
    """Sample 3–6 pixels outside the expanded selection at the check's scale."""
    return _detail_share(original, _rim(core))


def _cleaner_fill(core, outer, nearby, context, flux, ideogram, rorem):
    """On a quiet surface, reject a light or dark halo only when both peers agree."""
    inner = _rim(core, inside=True)
    if inner.histogram()[255] < 64:
        return False
    reference = ImageStat.Stat(context, outer).median

    def error(picture, band):
        return math.dist(ImageStat.Stat(picture, band).median, reference)

    shift = [a - b for a, b in zip(ImageStat.Stat(ideogram, inner).median, reference, strict=True)]
    if min(shift) < 8 and max(shift) > -8:
        return False
    if max(error(flux, inner), error(rorem, inner)) * 2 > math.hypot(*shift):
        return False
    first, last = error(flux, core), error(rorem, core)
    if max(first, last) >= error(ideogram, core):
        return False
    # A soft blur can hide a seam. Match the texture of the surroundings
    # before breaking a tie on color.
    a, b = (_detail_share(picture, core) for picture in (flux, rorem))
    if a is None or b is None or abs(b - nearby) > 0.03:
        return False
    return (abs(b - nearby), last) < (abs(a - nearby), first)


def _texture_consensus(context, core, flux, ideogram, rorem):
    """Keep a detailed repair when the two agreeing alternatives both erase texture."""
    if not _restores_texture(context, core, flux, ideogram):
        return False
    nearby = _surrounding_detail(context, core)
    if nearby is None:
        return False
    for band in (core, _rim(core, inside=True)):
        for picture in (flux, rorem):
            detail = _detail_share(picture, band)
            if detail is None or detail > 0.5 * nearby:
                return False
    return True


def _color_cast(context, core, flux, ideogram, rorem, *, outside=None, nearby=None) -> bool:
    """Does only the leading repair tint a textured surface right up to its edge?"""
    if outside is None:
        outside = _rim(core)
        nearby = _detail_share(context, outside)
    if nearby is None or not DETAIL_DROP <= nearby < 0.5:
        return False
    reference = ImageStat.Stat(context, outside).median

    def shifted(mask):
        def changes(image):
            sample = ImageStat.Stat(image, mask).median
            return [a - b for a, b in zip(sample, reference, strict=True)]

        def tint(delta):
            # Equal shifts in brightness are not a tint.
            return max(delta) - min(delta)

        # A less saturated but much darker or lighter repair is unsafe too.
        if tint(changes(ideogram)) < 16:
            return False
        proposal = changes(flux)
        return max(map(abs, proposal)) <= 16 and tint(proposal) <= 8 and tint(changes(rorem)) <= 8

    # Both peers must agree with the exterior. A single close match can
    # simply be a blurred fill, especially when a shadow crosses a seam.
    if not shifted(core):
        return False
    inside = _rim(core, inside=True)
    if inside.histogram()[255] < 64 or not shifted(inside):
        return False
    detail = _detail_share(flux, core)
    return detail is not None and abs(detail - nearby) <= nearby / 4


def _restores_texture(context, core, leader, alternative):
    """Check both the seam and the interior against the visible material outside a large repair."""
    outside, inside = _rim(core), _rim(core, inside=True)
    nearby = _detail_share(context, outside)
    if nearby is None or not DETAIL_DROP <= nearby < 0.5:
        return False
    for sample in (core, inside):
        before = _detail_share(leader, sample)
        if before is None or before >= 0.9 * nearby:
            return False
        after = _detail_share(alternative, sample)
        if after is None or abs(after - nearby) >= min(nearby / 3, nearby - before):
            return False
    # Matching texture alone can promote a visibly discolored patch.
    reference = ImageStat.Stat(context, outside).median
    shift = math.dist(ImageStat.Stat(alternative, inside).median, reference)
    return shift < 24 or shift <= 2 * math.dist(ImageStat.Stat(leader, inside).median, reference)


class RemovalChecks:
    """Reuse the original crop and prepared mask across all the repairs of one unchanged selection."""

    def __init__(self, visible: Image.Image, selection: Image.Image | None, exact: Image.Image | None = None,
                 line: scratch.Line | None = None):
        """``exact``: the outline Roodini's Select found, as the repairs' own border knows it (``reach``). ``line``: the
        thin line that is what the selection was made for."""
        self.visible = visible
        self.selection = selection
        self.line = line
        self._samples = []
        self.box = selection.getbbox() if selection is not None else None
        self.window, self.thin = None, False
        if self.box is None:
            return
        left, top, right, bottom = self.box
        ctx = plan_native_removal(Rect(left, top, right - left, bottom - top), Rect(0, 0, *visible.size)).context
        self.crop = (ctx.x, ctx.y, ctx.right, ctx.bottom)
        scale = min(1.0, SIDE / max(ctx.width, ctx.height))
        self.size = (max(8, round(ctx.width * scale)), max(8, round(ctx.height * scale)))
        pixel, chosen = unit(visible.size), selection.crop(self.crop)
        known = part_of(exact, selection.size, self.crop)
        # A scratch across a face, a wire before mountains: what it runs over is supposed to be there still, so a repair
        # that keeps the old picture's lines is the good one.
        self.thin = thin(chosen, visible.size)
        mask = removal_mask(chosen, known, pixel).resize(self.size, Image.Resampling.BOX)
        # Only selected pixels contribute to the score. Keep their one-pixel neighbours for the
        # gradient and the distance to the first unselected pixel. Crop *after* reducing so a
        # small mark on a large canvas still uses exactly the original samples and edge distances.
        self.core = mask.point([0] * 128 + [255] * 128)
        bounds = self.core.getbbox()
        if bounds is None:
            return
        self.window = (
            max(0, bounds[0] - 1),
            max(0, bounds[1] - 1),
            min(self.size[0], bounds[2] + 1),
            min(self.size[1], bounds[3] + 1),
        )
        mask = mask.crop(self.window)
        self.context = visible.crop(self.crop).convert("RGB").resize(self.size, Image.Resampling.BOX)
        self.original = self._buffer(self.context)
        self.distance = quality.signed_distance(*mask.size, mask.tobytes())

    def _buffer(self, reduced):
        small = reduced.crop(self.window)
        return quality.Buffer(*small.size, small.tobytes(), 3)

    def _persistence(self, rgb):
        return quality.edge_persistence(
            self.original, self._buffer(rgb.resize(self.size, Image.Resampling.BOX)), self.distance
        )

    def _sample(self, layer):
        # A staged repair is immutable during a job. Keep only reduced images
        # in this check, so comparing the final trio costs no second 4K pass.
        for staged, small in self._samples:
            if staged is layer:
                return small
        result = _composite_crop(self.visible, self.selection, layer, self.crop)
        small = result.resize(self.size, Image.Resampling.BOX)
        if len(self._samples) < 6:
            self._samples.append((layer, small))
        return small

    def patch_shows(self, layer, smooth) -> int:
        """By how many levels ``layer`` differs, where it differs most, from ``smooth``, the surroundings carried on without AI. That one
        is made only where they are very even, such as a clear sky, and there every difference is a patch one sees."""
        if self.window is None:
            return 0
        one, other = (self._sample(each).filter(ImageFilter.GaussianBlur(1.5)) for each in (layer, smooth))
        red, green, blue = ImageChops.difference(one, other).split()
        counts = ImageChops.lighter(ImageChops.lighter(red, green), blue).histogram(mask=self.core)
        left = 0.02 * sum(counts)
        for level in range(255, 0, -1):
            left -= counts[level]
            if left < 0:
                return level
        return 0

    def even_first(self, layers: list, smooth) -> list:
        """``layers`` in their order, but none first whose patch shows in an even sky while another's does not: that one is what
        somebody keeps who does not look at all of them. Nothing is taken out. ``smooth`` is one of them."""
        shown = []
        for at, layer in enumerate(layers):
            shown.append(0 if layer is smooth else self.patch_shows(layer, smooth))
            if shown[at] < PATCH:
                return [layer, *layers[:at], *layers[at + 1:]]
        return layers

    def object_remains(self, layer) -> bool:
        if self.line is not None:  # not whether the picture under the brush has changed, but whether the line has gone
            box = scratch.around(self.line, self.visible.size)
            return scratch.left(self.line.mask.crop(box), self.visible.crop(box),
                                _composite_crop(self.visible, self.selection, layer, box), max(1.0, unit(self.visible.size)), self.line.sure)
        if self.window is None or self.thin:
            return False
        value = self._persistence(self._sample(layer))
        return value is not None and value > quality.STILL_THERE

    def guide_left(self, layer) -> bool:
        if self.box is None:
            return False
        return _guide_left(self.visible, self.selection, layer, self.box)

    def invented(self, layer, eraser) -> bool:
        """Whether a painter's repair ``layer`` put a thing of its own on plain ground: a stone where a mug stood on a
        table. A large part looks quite different from what an ``eraser`` made there, and it is the painter's that stands
        out from the ground around the hole: where the eraser left a dark smear, the painter's clean table is the good
        one. In a busy scene the two differ in any case, and the painter's is often the better one (cars behind a
        container).

        Tried on 27 repairs: things covered 0.22 to 0.53 of the hole on plain ground, clean ones 0.00 to 0.16, and two
        with a dark wedge 0.23 and 0.26. A post before a door, 0.16 wide, gets through. All of the things stood out from
        the ground more than the eraser's repair did."""
        if self.window is None or self.thin or not (getattr(layer, "rgba", None) and getattr(eraser, "rgba", None)):
            return False
        nearby = _surrounding_detail(self.context, self.core)
        if nearby is None or nearby >= PLAIN:
            return False
        a, b = (self._sample(one).filter(ImageFilter.BoxBlur(2)) for one in (layer, eraser))
        apart = self._where_apart(a, b)
        if apart is None:
            return False
        ground = _ground(self.context, self.core)
        return ImageStat.Stat(_apart(a, ground), apart).mean[0] > ImageStat.Stat(_apart(b, ground), apart).mean[0]

    def _where_apart(self, a, b) -> Image.Image | None:
        """Where in the hole two repairs look quite different, or None where that is too little for a thing."""
        apart = ImageChops.darker(_apart(a, b).point(lambda v: 255 if v >= APART else 0), self.core)
        large = ImageStat.Stat(apart).sum[0] > A_THING * max(1.0, ImageStat.Stat(self.core).sum[0])
        return apart if large else None

    def differ(self, layer, eraser) -> bool:
        """Whether a painter's repair and an eraser's are so far apart that one of them can have a thing in it that the
        other has not. On any ground, unlike ``invented``: it only says where it is worth asking (``newcomer``)."""
        if self.window is None or self.thin or not (getattr(layer, "rgba", None) and getattr(eraser, "rgba", None)):
            return False
        a, b = (self._sample(one).filter(ImageFilter.BoxBlur(2)) for one in (layer, eraser))
        return self._where_apart(a, b) is not None

    def replacements(self, layers, methods) -> set[int]:
        """Compare only independent methods, never seeds from the same model."""
        if (self.window is None or len(layers) < 3 or len(layers) != len(methods)
                or len(set(methods)) != len(methods) or not all(getattr(layer, "rgba", None) for layer in layers)):
            return set()
        from .replacement import rejected

        return rejected(self.context, self.core, [self._sample(layer) for layer in layers])

    def _repair_detail(self, layer) -> float | None:
        return _detail_share(self._sample(layer), self.core)

    def _outlier(self, layers, first):
        """Is the predicted winner markedly different from both other repairs?

        Blur away grain. Change the lead only when the other two agree much
        more closely. A small difference on a plain surface is not evidence.
        """
        a, b, c = (self._sample(layers[i]).filter(ImageFilter.BoxBlur(2)) for i in (first, 1 - first, 2))

        def distance(x, y):
            delta = ImageChops.difference(x, y).convert("L")
            return ImageStat.Stat(delta, self.core).mean[0]

        agreement = distance(b, c)
        gap = min(distance(a, b), distance(a, c))
        if gap >= max(10, 1.35 * agreement):
            return True
        # On a smooth backdrop a faint silhouette can survive the colour check.
        # Require close agreement elsewhere AND a distinct rim on just this repair.
        if gap < max(6, 3 * agreement):
            return False
        nearby = _surrounding_detail(self.context, self.core)
        if nearby is None or nearby >= DETAIL_DROP:
            return False
        rim = ImageChops.subtract(self.core.filter(ImageFilter.MaxFilter(5)), self.core.filter(ImageFilter.MinFilter(5)))
        if rim.histogram()[255] < 64:
            return False

        def contrast(i):
            image = self._sample(layers[i])
            detail = ImageChops.difference(image, image.filter(ImageFilter.BoxBlur(3))).convert("L")
            return ImageStat.Stat(detail, rim).mean[0]

        return contrast(first) > 2 * max(0.4, contrast(1 - first), contrast(2))

    def preferred_order(self, layers: list, methods: list[str], *, original_selection: Image.Image | None = None) -> list:
        """Choose the initially visible repair among accepted methods, keeping all alternatives.

        RORem more often clears a sparse, scene-spanning path. For a broad subject, a
        surviving Ideogram repair did better in the paired reviews. All extra variations
        and the fallback order for a missing or rejected method stay in place.
        """
        if self.window is None or len(layers) != len(methods) or len(methods) < 2:
            return layers
        if methods[0] not in removal_plan.FAMILIES["flux3"]:
            return layers
        other = 2 if methods[1] in removal_plan.FAMILIES["ideogram"] else 1
        if other >= len(methods) or methods[other] not in removal_plan.FAMILIES["rorem"]:
            return layers
        hist = self.selection.histogram()
        sparse = _sparse_across_frame(self.selection, self.box, hist)
        if not sparse and original_selection is not None and original_selection.size == self.selection.size:
            # A cast shadow can push a thin subject past the sparse area cutoff.
            # Keep the full cleanup mask for all image, context and detail checks.
            box = original_selection.getbbox()
            sparse = bool(box and _sparse_across_frame(original_selection, box))
        if not sparse:
            if other != 2 or not all(
                getattr(layer, "rgba", None) and (layer.mask_kind != "pixels" or layer.mask)
                for layer in layers[:3]
            ):
                return layers
            first = 1 if _broad_subject(self.selection, hist, self.context, self.core) else 0
            # A shadow or reflection alone can take a solid subject past half
            # the canvas. Only recover the broad-subject preference if the
            # alternative also carries the surrounding texture into the repair.
            if (first == 0 and original_selection is not None
                    and original_selection.size == self.selection.size
                    and sum(i * n for i, n in enumerate(hist)) > 127.5 * self.selection.width * self.selection.height
                    and _broad_subject(original_selection, original_selection.histogram(), self.context, self.core)
                    and _restores_texture(self.context, self.core, self._sample(layers[0]), self._sample(layers[1]))):
                first = 1
            if first == 1 and self.core.histogram()[255] >= 0.30 * self.core.width * self.core.height:
                from .surface_boundary import restores_boundary

                if restores_boundary(self.context, self.core, [self._sample(layer) for layer in layers[:3]]):
                    return [layers[2], layers[0], layers[1], *layers[3:]]
            share = sum(level * count for level, count in enumerate(hist)) / (
                255 * self.selection.width * self.selection.height
            )
            outlier = self._outlier(layers, first)
            if outlier:
                if first != 1 or share < 0.10 or not _texture_consensus(
                    self.context, self.core, *(self._sample(layer) for layer in layers[:3])
                ):
                    first = 1 - first
            elif first == 1:
                if 0.01 <= share < 0.03 and small_repair.prefer_flux(
                    share, self.core, *(self._sample(layer) for layer in layers[:3])
                ):
                    return layers
                if share >= 0.10:
                    outside = _rim(self.core)
                    nearby = _detail_share(self.context, outside)
                    if nearby is not None and nearby < 0.5:
                        pictures = [self._sample(layer) for layer in layers[:3]]
                        if nearby < DETAIL_DROP:
                            if _cleaner_fill(self.core, outside, nearby, self.context, *pictures):
                                return [layers[2], layers[0], layers[1], *layers[3:]]
                        elif _color_cast(self.context, self.core, *pictures, outside=outside, nearby=nearby):
                            return layers
            # Keep the strong line, sparse-mask and color decisions above.
            # Only reconsider a washed-out broad repair or a dim majority fill.
            if (
                not outlier
                and ((first == 1 and 0.10 <= share <= 0.50) or (first == 0 and share > 0.50))
                and removal_tone.prefer_alternative(
                    self.context, self.core, _rim(self.core), _rim(self.core, inside=True),
                    self._sample(layers[first]), self._sample(layers[1 - first]), extensive=share > 0.50,
                )
            ):
                first = 1 - first
            if first == 1:
                return [layers[1], layers[0], *layers[2:]]
            return layers
        for layer in (layers[0], layers[other]):
            if not getattr(layer, "rgba", None) or (layer.mask_kind == "pixels" and not layer.mask):
                return layers
        nearby = _surrounding_detail(self.context, self.core)
        if nearby is None or nearby >= 0.5:  # Pervasive texture makes even a narrow blurred band stand out.
            return layers
        # Keep a repair that matches the surface when the alternative loses most of its detail.
        # A quieter backdrop cannot exhibit this drop, so it needs no further compositing.
        if nearby >= DETAIL_DROP:
            proposed = self._repair_detail(layers[other])
            if proposed is None:
                return layers
            if nearby - proposed >= DETAIL_DROP:
                first = self._repair_detail(layers[0])
                if first is None or (2 * proposed < first and abs(first - nearby) <= nearby / 2):
                    return layers
        ordered = layers.copy()
        ordered[0], ordered[other] = ordered[other], ordered[0]
        return ordered


def persistence(before: Image.Image, after: Image.Image, selection: Image.Image) -> float | None:
    """``quality.edge_persistence`` for whole pictures: the removal's own context, reduced."""
    checks = RemovalChecks(before, selection)
    if checks.window is None:
        return None
    return checks._persistence(after.crop(checks.crop).convert("RGB"))


def object_remains(visible: Image.Image, selection: Image.Image | None, layer) -> bool:
    """True when the staged removal ``layer`` leaves the selected object's edges in place."""
    return RemovalChecks(visible, selection).object_remains(layer)


# ---- A greyed-selection removal (Ideogram 4.6) that kept the guide ---------------------------------------------------
GUIDE_GREY = (
    128  # the level of the grey the removal's reference shows the selection in (workflow.IDEOGRAM46_GUIDE_GREY)
)
GUIDE_LEFT = 0.15  # this share of the selection still flat mid grey: the model kept the guide instead of painting
# Measured on 129 test removals (2026-12-10): the four the panel gave one star for it had 20%, 70%, 97% and
# 100%; the next highest was 6% and every other under 2%.


def _flat_grey(rgb: Image.Image) -> Image.Image:
    """Where an RGB picture is flat, neutral mid grey (255) and where it is not (0)."""
    bands = rgb.split()
    found = None
    for band in bands:
        close = band.point(lambda v: 255 if abs(v - GUIDE_GREY) <= 12 else 0)
        found = close if found is None else ImageChops.multiply(found, close)
    high = ImageChops.lighter(ImageChops.lighter(bands[0], bands[1]), bands[2])
    low = ImageChops.darker(ImageChops.darker(bands[0], bands[1]), bands[2])
    neutral = ImageChops.subtract(high, low).point(lambda v: 255 if v <= 8 else 0)
    # Flat: the level changes by at most 3 to the pixel on the left and the one above together, read on a copy
    # softened over 3 pixels, so the guide stays flat under grain matched onto it and painted background does not.
    level = rgb.convert("L", matrix=(1 / 3, 1 / 3, 1 / 3, 0)).filter(ImageFilter.BoxBlur(1))
    steps = ImageChops.add(
        ImageChops.difference(level, ImageChops.offset(level, 1, 0)),
        ImageChops.difference(level, ImageChops.offset(level, 0, 1)),
    )
    even = steps.point(lambda v: 255 if v <= 3 else 0)
    return ImageChops.multiply(ImageChops.multiply(found, neutral), even)


def _guide_window(box, size):
    pad = max(8, round(max(box[2] - box[0], box[3] - box[1]) * 0.08))
    return pad, (max(0, box[0] - pad), max(0, box[1] - pad), min(size[0], box[2] + pad), min(size[1], box[3] + pad))


def guide_share(before: Image.Image, after: Image.Image, selection: Image.Image) -> float:
    """The share of the selection that is flat, neutral mid grey in ``after`` and was not in ``before``. 0 where the
    surroundings are themselves flat mid grey (a studio backdrop): there a flat grey repair is the right one."""
    box = selection.getbbox()
    if box is None:
        return 0.0
    inside = selection.crop(box).point(lambda v: 255 if v >= 128 else 0)
    count = inside.histogram()[255]
    if not count:
        return 0.0
    pad, wide = _guide_window(box, before.size)
    scale = min(1.0, 384 / max(wide[2] - wide[0], wide[3] - wide[1]))
    size = (max(8, round((wide[2] - wide[0]) * scale)), max(8, round((wide[3] - wide[1]) * scale)))
    solid = selection.crop(wide).resize(size, Image.Resampling.BOX).point(lambda v: 255 if v >= 128 else 0)
    ring = ImageChops.subtract(
        solid.filter(ImageFilter.MaxFilter(2 * min(7, max(1, round(pad * scale / 2))) + 1)), solid
    )
    around = ring.histogram()[255]
    backdrop = _flat_grey(before.crop(wide).convert("RGB").resize(size, Image.Resampling.BOX))
    if around and ImageChops.multiply(backdrop, ring).histogram()[255] > 0.5 * around:
        return 0.0
    now, was = _flat_grey(after.crop(box).convert("RGB")), _flat_grey(before.crop(box).convert("RGB"))
    kept = ImageChops.multiply(ImageChops.multiply(now, ImageChops.invert(was)), inside)
    return kept.histogram()[255] / count


def _guide_left(visible, selection, layer, box):
    _, wide = _guide_window(box, visible.size)
    after = _composite_crop(visible, selection, layer, wide)
    return guide_share(visible.crop(wide).convert("RGB"), after, selection.crop(wide)) > GUIDE_LEFT


def guide_left(visible: Image.Image, selection: Image.Image | None, layer) -> bool:
    """True when the staged removal ``layer`` still shows the grey its model was given the selection in."""
    box = selection.getbbox() if selection is not None else None
    return box is not None and _guide_left(visible, selection, layer, box)
