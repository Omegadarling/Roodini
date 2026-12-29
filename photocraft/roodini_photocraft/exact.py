# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Make exact: the exact object, or objects, a rough selection means.

It goes by the shape of the selection, never by its rectangle: a lasso round two cups means two cups, one round the
upper half of a person means the person, and one round an empty piece of wall means nothing. Each separate piece of the
shape is asked by itself, and a piece with nothing clear in it stays as it was drawn. What is found is never cut at the
edge that was drawn.

The objects come from the model's list (``WeVisOne.listed``) of a close-up in the picture's own pixels. The whole
picture's list (``WeVisOne.objects``) tells where the close-up cuts an object off, or shows nothing that counts. Of a
piece of which that finds little the model is asked again, in other words and closer up (``_again``). A piece that lies on
one of the picture's things can mean a part of it, an arm or a wheel (``_in_parts``)."""

from __future__ import annotations

import math
from typing import NamedTuple

from PIL import Image, ImageChops

from roodini.backend import BackendUnavailable, GenerationCancelled

from .local_removal import grow_support
from .pieces import pieces
from .selection_cache import Cut
from .wevisone import NothingFound, cut_off, model_frame

LOOKING = "Looking for the object in your selection…"
NOTHING_INSIDE = ("Nothing clear inside your selection, so it stays as it is. Draw it a little wider, or type what it "
                  "is.")
# How much of an object lies inside a piece, and how much of the piece it covers. Chosen on 20 drawn cases, then tried
# on photos (both in tests/test_v53_exact.py).
INSIDE = 0.5  # an object counts with half of it inside,
COVERS, SOME = 0.9, 0.2  # or when it covers nearly all of the piece with a fifth of it inside: brushed, not to the edge
ALONG, CRUMB, ALIKE = 0.8, 0.002, 0.1  # another object that lies inside comes along, unless it covers next to nothing
# and is a crumb beside the first one too: the birds of a flock far away are all as small
LEAST = 0.003  # all together cover this much: a leaf on a lake is not what a lasso there means, but a lasso round
# something very small is loose
OUT = 0.1  # more than this share of what was found lies outside: the artist is told
MOST = 12  # pieces that are asked; the smaller ones stay as they were drawn
GAP = 1 / 96  # of the picture's longer side: pieces no further apart than this are one, such as strokes of a brush
CLOSE = 0.75  # a close-up of this share of the picture or more is the whole picture instead, as for a box pick
# A piece of which less than this is found is asked about again: with as much around it as before, then with a tenth. On
# photos the first list held the backpacks of four people but not the people, and a sofa but not the cushions on it.
# These words brought the people, and a framed picture; the closer look brought the cushions.
WEAK, THINGS, AROUND = 0.25, "all distinct people, animals and objects", (0.5, 0.1)
MORE = 1.1  # it finds more only when it covers this much more; otherwise the two agree, and that is that
LOOKS, SECONDS = 4, 15.0  # at most so many questions for one selection, and so long for the answer to one
ON = 0.05  # of a piece lies on the picture's things: then it may be round a part of one. A thin stick fills little of it
# A piece is drawn round a part when so much of the part lies inside and no edge of the piece is far from it: at most this
# share of the piece's own length there, and beside a long part (LONG times as long as wide), which fills little of what is
# drawn round it, this share of the part's length. So an outline over the upper half of a person is not drawn round the
# head, nor one round the chest and one arm round the arm. Measured 2026-12-29 with the parts of 28 pictures: outlines a
# tenth too small meant the right one for 74 of 95 parts and a wrong one for 3, and a fifth too wide for 69 and 6. Of 1,006
# that were drawn over some of a thing 32 took a part of it.
PART_INSIDE, PART_ENDS, PART_SIDES, LONG = 0.7, 0.3, 0.35, 1.5
HALF = [0] * 128 + [255] * 128


class Look(NamedTuple):
    """What the model listed in one part of the picture."""

    part: tuple[int, int, int, int]  # left, top, right, bottom, in the picture's pixels
    frame: tuple[int, int]  # how large the model saw it: the size of the objects
    cuts: list[Cut]
    cores: list[Image.Image]  # the solid part of each, black and white
    open: list[bool]  # which of them run into an edge of the part where the picture goes on


class Meant(NamedTuple):
    """The objects one piece of the shape means."""

    taken: list[int]  # which of them, the best one first
    reaches: bool = False  # more than OUT of them lies outside the piece
    covers: float = 0.0  # how much of the piece they cover


def solid(mask):
    """Where ``mask`` is at least half as strong as at its strongest, black and white: faint glass counts too."""
    level = max(8, round(mask.getextrema()[1] * 0.5))
    return mask.point([0] * level + [255] * (256 - level))


def area(mask):
    return mask.histogram()[255]


def meant(rows) -> list[int]:
    """Which objects one piece means, the best one first. ``rows``: how much of each lies inside the piece, and how much
    of the piece it covers."""
    fit = [i for i, (inside, covers) in enumerate(rows) if inside >= INSIDE or (covers >= COVERS and inside >= SOME)]
    if not fit:
        return []
    best = max(fit, key=lambda i: rows[i][0] * rows[i][1])
    crumb = min(CRUMB, ALIKE * rows[best][1])
    return [best] + [i for i, (inside, covers) in enumerate(rows)
                     if i != best and inside >= ALONG and covers >= crumb]


def choose(cores, piece) -> Meant:
    """What one ``piece`` of the shape means. The objects and it are black and white and of one size."""
    whole, rows = area(piece), []
    for core in cores:
        size, shared = area(core), area(ImageChops.darker(core, piece))
        rows.append((shared / size, shared / whole) if size else (0.0, 0.0))
    taken = meant(rows)
    if not taken:
        return Meant([])
    union = cores[taken[0]]
    for i in taken[1:]:
        union = ImageChops.lighter(union, cores[i])
    size, out = area(union), area(ImageChops.subtract(union, piece))
    covers = (size - out) / whole
    return Meant(taken, out > OUT * size, covers) if covers >= LEAST else Meant([])


def _meant(look, piece, complete=False) -> Meant:
    """``choose`` among the objects of ``look`` that lie near ``piece``; with ``complete`` only those it shows to their
    end."""
    box = piece.getbbox()
    if box is None:
        return Meant([])
    near = [i for i, cut in enumerate(look.cuts)
            if cut.box[0] < box[2] and box[0] < cut.box[2] and cut.box[1] < box[3] and box[1] < cut.box[3]
            and not (complete and look.open[i])]
    found = choose([look.cores[i] for i in near], piece)
    return found._replace(taken=[near[i] for i in found.taken])


def _look(part, cuts, source):
    edges = part[0] > 0, part[1] > 0, part[2] < source.width, part[3] < source.height
    size = part[2] - part[0], part[3] - part[1]
    frame = cuts[0].size if cuts else tuple(max(1, round(n * min(1.0, 1024 / max(size)))) for n in size)
    return Look(part, frame, cuts, [solid(cut) for cut in cuts], [cut_off(cut, edges) for cut in cuts])


def _whole(model, app, source, progress, cancel):
    """The whole picture: the list the light has asked for already, where there is one."""
    try:
        cuts = model.objects(app, source, cancel)  # it starts no engine, and waits only a little for a busy one
    except BackendUnavailable:
        cuts = model.listed(app, source, progress, cancel)
    return _look((0, 0, *source.size), cuts, source)


def _around(size, box, more=AROUND[0]):
    """The part of the picture that a close-up of ``box`` shows: ``more`` of its longer side on each side, half of it as
    for a box pick."""
    pad = max(16, math.ceil(max(box[2] - box[0], box[3] - box[1]) * more))
    return max(0, box[0] - pad), max(0, box[1] - pad), min(size[0], box[2] + pad), min(size[1], box[3] + pad)


def _scale(look):
    """How many of the picture's pixels one pixel of ``look`` is, across and down."""
    return (look.part[2] - look.part[0]) / look.frame[0], (look.part[3] - look.part[1]) / look.frame[1]


def _moved(piece, look, other):
    """``piece``, drawn in ``look``, as it lies in the ``other``."""
    (across, down), (wide, high) = _scale(look), _scale(other)
    left, top = (o - n for o, n in zip(other.part[:2], look.part[:2], strict=True))
    return piece.transform(other.frame, Image.Transform.AFFINE,
                           (wide / across, 0, left / across, 0, high / down, top / down))


def _again(model, app, source, look, piece, more, cancel):
    """(another look at one ``piece`` drawn in ``look``, what it means there), asked for ``THINGS`` with ``more`` of the
    picture around it; None when that fails: a courtesy, so what was found before stands. Only what this look shows to
    its end counts: a wall or a table runs out of it."""
    across, down = _scale(look)
    left, top, right, bottom = piece.getbbox()
    x, y = look.part[:2]
    part = _around(source.size, (x + math.floor(left * across), y + math.floor(top * down),
                                 x + math.ceil(right * across), y + math.ceil(bottom * down)), more)
    try:
        _ask, segment = model.questions(app, cancel, SECONDS)
        cuts = [Cut(mask) for mask in segment(model_frame(source.crop(part)), THINGS)]
    except GenerationCancelled:
        raise
    except Exception as err:
        if cancel():
            raise GenerationCancelled("Selection cancelled.") from err
        app.log.info("exact: not asked again (%s)", err)
        return None
    again = _look(part, cuts, source)
    return again, _meant(again, _moved(piece, look, again), complete=True)


def _near(its, box):
    """Whether no edge of a piece in ``box`` is far from something in ``its`` box (PART_ENDS, PART_SIDES)."""
    size = its[2] - its[0], its[3] - its[1]
    gaps, along = [PART_ENDS * (box[2] - box[0]), PART_ENDS * (box[3] - box[1])], 0 if size[0] >= size[1] else 1
    if size[along] >= LONG * size[1 - along]:
        gaps[1 - along] = PART_SIDES * size[along]
    return all(abs(its[i] - box[i]) <= gaps[i % 2] for i in range(4))


def _drawn_round(look, piece) -> Meant:
    """The one part in ``look`` that ``piece`` was drawn round, or brushed over: of several the one that fills it most."""
    box, whole, best = piece.getbbox(), area(piece), Meant([])
    if box is None:
        return best
    for i, core in enumerate(look.cores):
        its, size = core.getbbox(), area(core)
        inside = area(ImageChops.darker(core, piece)) if its is not None else 0
        covers = inside / whole
        brushed = covers >= COVERS and inside >= INSIDE * size
        if covers > max(best.covers, LEAST) and (brushed or (inside >= PART_INSIDE * size and _near(its, box))):
            best = Meant([i], size - inside > OUT * size, covers)
    return best


def _in_parts(model, app, source, look, piece, whole, progress, cancel):
    """(a look at the parts of the picture's things, the one that ``piece``, drawn in ``look``, is round), where it lies
    on one of those things; else None. No more lists of parts are asked for than that takes, and when a question fails
    the piece stays as it was drawn."""
    here, cover = _moved(piece, look, whole), Image.new("L", whole.frame)
    for core in whole.cores:
        cover = ImageChops.lighter(cover, core)
    if not area(here) or area(ImageChops.darker(here, cover)) < ON * area(here):
        return None
    every, more = False, 0  # what is known already comes first
    while not every:
        try:
            cuts, every = model.parts(app, source, progress, cancel, more)
        except GenerationCancelled:
            raise
        except Exception as err:
            if cancel():
                raise GenerationCancelled("Selection cancelled.") from err
            app.log.info("exact: no parts (%s)", err)
            return None
        if cuts:
            parts = _look((0, 0, *source.size), cuts, source)
            found = _drawn_round(parts, _moved(piece, look, parts))
            if found.taken:
                return parts, found
        more = 1
    return None


def _add(result, part, mask):
    """Add ``mask``, drawn for this ``part`` of the picture at any size, to ``result``, a mask of the picture."""
    size = part[2] - part[0], part[3] - part[1]
    if mask.size != size:
        mask = mask.resize(size, Image.Resampling.BILINEAR)
    result.paste(ImageChops.lighter(result.crop(part), mask), part[:2])


def _objects(look, taken):
    """The objects ``taken`` from ``look`` together, as a pick loads them."""
    union = look.cuts[taken[0]].clean()
    for i in taken[1:]:
        union = ImageChops.lighter(union, look.cuts[i].clean())
    return union


def _as_drawn(rough, look, stays, found):
    """``rough`` in the part of ``look`` where nothing clear was ``found``: the pieces that stay, each with its soft
    edge. A pixel of an edge belongs to the piece that is nearer."""
    step = max(2, round(max(look.frame) / 200))
    for _turn in range(4):
        stays = ImageChops.subtract(grow_support(stays, step), found)
        found = ImageChops.subtract(grow_support(found, step), stays)
    here = rough.crop(look.part)
    return ImageChops.darker(here, stays.resize(here.size, Image.Resampling.NEAREST))


def find(model, app, source, rough, progress, cancel) -> tuple[Image.Image, bool]:
    """(the exact selection, whether it reaches out of ``rough``) for ``source``, the picture, and ``rough``, the drawn
    selection as a mask. ``model`` is the WeVisOne that lists the objects. NothingFound(NOTHING_INSIDE) when nothing in
    it is clear."""
    if rough.size != source.size:
        rough = rough.resize(source.size, Image.Resampling.BILINEAR)
    shape = solid(rough)
    box = shape.getbbox()
    if box is None:
        raise NothingFound(NOTHING_INSIDE)
    progress(0.05, LOOKING)
    part, whole = _around(source.size, box), None
    if (part[2] - part[0]) * (part[3] - part[1]) < CLOSE * source.width * source.height:
        look = _look(part, model.listed(app, source.crop(part), progress, cancel), source)
    else:
        look = whole = _whole(model, app, source, progress, cancel)
    drawn = shape.crop(look.part).resize(look.frame, Image.Resampling.BOX).point(HALF)
    result, found, reaches = Image.new("L", source.size), Image.new("L", look.frame), False
    gap = max(4, round(GAP * max(source.size) * look.frame[0] / (look.part[2] - look.part[0])))  # as the model saw it
    looks = LOOKS
    for piece in pieces(drawn, block=gap, most=MOST):
        if cancel():
            raise GenerationCancelled("Selection cancelled.")
        where, best = look, _meant(look, piece)
        if look is not whole and (not best.taken or any(look.open[i] for i in best.taken)):
            # Nothing counts in the close-up, or an object it cuts off, so nobody knows how much of it lies inside.
            if whole is None:
                progress(0.5, LOOKING)
                whole = _whole(model, app, source, progress, cancel)
            wide = _meant(whole, _moved(piece, look, whole))
            if wide.taken:
                where, best = whole, wide
            elif best.taken:
                best = _meant(look, piece, complete=True)
        for more in AROUND:
            if best.covers >= WEAK or not looks:
                break
            looks -= 1
            progress(0.7, LOOKING)
            again = _again(model, app, source, look, piece, more, cancel)
            if again is None:
                looks = 0
            elif again[1].covers > MORE * best.covers:
                where, best = again
            elif best.taken:
                break  # two looks agree
        if not best.taken:
            where, best = _in_parts(model, app, source, look, piece, whole, progress, cancel) or (where, best)
        if best.taken:
            _add(result, where.part, _objects(where, best.taken))
            found, reaches = ImageChops.lighter(found, piece), reaches or best.reaches
    if found.getbbox() is None:
        raise NothingFound(NOTHING_INSIDE)
    stays = ImageChops.subtract(drawn, grow_support(found, gap - 1))  # a crumb this close is no piece of its own
    if stays.getbbox() is not None:
        _add(result, look.part, _as_drawn(rough, look, stays, found))
    return result, reaches
