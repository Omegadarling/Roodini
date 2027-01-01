# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Whether a result of "Add a plant here" has a plant in it: the results without one come after the others.

An edit that adds something makes several results, and in about one in six the thing is missing, or stands outside the
marked area so that only a stump of it shows (31 of 195 results, 2026-12-31). Three steps find those, each only where
the one before leaves a doubt:

* Nothing has changed in the marked area (``edit_check.unchanged``): the thing is missing. That was half of them.
* Much of the marked area has changed, or a small part of it very clearly, and the change ends in it (``doubt``): the
  thing is there. The model's whole picture is read for that (``workflow.whole_picture``), also what it drew outside the
  marked area, where the layer's mask hides it.
* Else the Select model is asked for the thing, by the words of the wish, in the model's whole picture. An outline it
  finds is the added thing when enough of it lies in the marked area and differs from the photo (``shows``). The boat
  that was there already, drawn a little differently, is not another boat: then the photo is asked about, too.

None that has the thing was taken for one without it. An engine changes models for a question, and asked between two
edits it changes them twice: that made a job 13 s longer. So the questions come after the last edit, for ``SECONDS`` at
most, and only those worth waiting for (``_next``): in about one job of five, and wherever "another" thing is added.

Only the order changes. Nothing is left out, and nothing in a layer is another than without the look (``Look.take``
lays the photo back outside the marked area, as the engine does else). Two things were tried and are not done: to show
nothing of a result but the thing and its shadow (it lost flowers, half a saucer and soft shadows), and to put a thing
that is cut off at the edge behind a whole one (a good dog without the tip of its tail went behind one half hidden).

The look is a courtesy: for a wish without an outline (fog, warmth, words on a wall) and for one whose thing is not
surely named there is none, and without the Select model, on an engine that is busy, off or slow, and after any error
a doubtful result keeps its place.
"""

from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass, field
from functools import partial

from PIL import Image, ImageChops, ImageColor, ImageFilter

from roodini.geometry import flatten_over_mean

from . import edit_check, edit_plan, same_photo

SECONDS = 8.0      # from the last result on, for all questions: the first took 3.6 to 4.9 s, a further one 1.7 to 1.9
SLOW_REST = 600.0  # s without questions after two jobs in a row that waited so long for no answer at all
LITTLE = 0.2       # less of the marked area than this has changed: the thing may be small, or missing
ENDS = 0.7         # less than this share of the largest change lies in the marked area: it may be the stump of a thing
CLEAR = 40         # but by so many levels no wall or lawn changes that a model merely draws again: a change as strong ...
PLAIN = 0.025      # ... over this share of the marked area is the thing, however small it is, when it ends there
SMALL = 512        # changes are read on a copy with sides up to this
INSIDE = 0.4       # an outline is the added thing when this share of it lies in the marked area ...
CHANGED = 0.3      # ... and this share of it differs from the photo
SURELY = 0.7       # where less of it does, it may be a thing of the photo, drawn again
SAME = 0.75        # and it is, when it shares so much of its place with one the photo has
LEVELS = 18        # by so many levels of a colour, softened a little: a model redraws the finest grain everywhere
DOT = 30           # pixels: a smaller outline is none
LOOKING = "Looking at the results…"
CUT_OUT = "For a cut-out, use Select › What now?"
ANYTHING_ELSE = "For anything else, press + More."

# The wish in words ----------------------------------------------------------------------------------------------------

# These words begin the place ("a vase on the table": see _JOINS), or say what the thing does there ...
_PLACE = {
    "onto", "at", "to", "into", "near", "next", "beside", "besides", "behind", "under", "over", "above", "below",
    "along", "around", "across", "through", "against", "between", "by", "from", "for", "so", "that", "which",
    "who", "here", "there", "where", "standing", "sitting", "lying", "walking", "running", "leaning", "flying",
    "hanging", "swimming", "parked", "floating", "resting", "going", "looking", "facing", "coming", "made",
    "without", "then", "while", "up", "down", "off", "away", "outside", "inside", "left", "right", "about", "like", "as",
    "again", "too", "also", "please", "now", "back", "instead", "is", "are", "should", "it", "they", "reading", "playing",
    "rising", "falling", "drifting", "waving", "smiling", "jumping", "eating", "drinking", "talking", "climbing",
    "sleeping", "growing", "blowing", "watching", "working", "dancing", "matching",
}
# ... and these do before "the", "his" and the like. Before "a" or a bare word they belong to the thing: "knights on
# horses", "a girl in a yellow dress".
_JOINS = {"on", "in", "with", "holding", "wearing", "carrying", "riding", "of"}
_KNOWN = {
    "the", "his", "her", "its", "their", "my", "our", "your", "this", "that", "these", "those", "him", "them",
    "it", "top", "front",
}
_FIRST = {
    "a", "an", "the", "some", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "several", "few", "many", "another", "second", "third", "more", "extra", "additional", "same", "similar", "other",
    "my", "our", "his", "her", "their", "its",
}
# "Some warmth", "more contrast" and a bare "rust" are no things one can count, and have no outline.
_UNCOUNTED = {"some", "few", "many", "several", "more", "extra", "additional", "similar", "other"}
# Such a thing is there already, says the wish ("another car", "a second one", "a boat like the blue one"): then a change
# alone does not show that there is one more.
_AGAIN = re.compile(r"(?:(?:an?|the|one|two|three|some|few|\d+) )*(?:another|second|third|more|extra|additional|same|similar)\b|"
                    r".*\b(?:the|this|that|these|those) (?:\w+ )?(?:ones?|others?|first)"
                    r"(?=$| (?:,|in|on|at|from|here|there|already)\b)")
# No thing has been named: "add another one", "add something nice", "put him in a suit".
_NO_NAME = {
    "one", "ones", "it", "him", "them", "me", "us", "something", "anything", "someone", "somebody", "thing", "things",
    "stuff", "object", "objects", "item", "items",
}
# What a thing is like. A comma or a word like "standing" after these alone does not end it: "a small, brown dog", "a small
# standing lamp". And where none but these were found, the thing itself was not: no look, for a line about "the small"
# would be nonsense. A word that is missing here costs a look at most (see the comma in ``wish``).
_LIKE = {
    "big", "bigger", "large", "larger", "small", "smaller", "little", "tiny", "huge", "giant", "mini", "miniature", "tall",
    "taller", "short", "long", "wide", "broad", "narrow", "thin", "thick", "slim", "slender", "fat", "high", "low", "deep",
    "flat", "old", "older", "new", "young", "ancient", "antique", "modern", "vintage", "retro", "fresh", "clean", "dirty",
    "dry", "wet", "broken", "empty", "full", "open", "shiny", "glossy", "matte", "rough", "smooth", "soft", "fluffy",
    "furry", "hairy", "leafy", "bushy", "curly", "dusty", "rusty", "mossy", "muddy", "wooden", "golden", "woollen", "bright",
    "dark", "light", "pale", "clear", "transparent", "warm", "round", "square", "oval", "straight", "pointy", "pretty", "cute",
    "lovely", "nice", "elegant", "fancy", "plain", "simple", "classic", "rustic", "cozy", "cosy", "stylish", "realistic",
    "friendly", "happy", "sad", "angry", "scary", "lonely", "single", "heavy", "strong", "real", "red", "yellow", "green",
    "blue", "purple", "pink", "brown", "black", "white", "gray", "grey", "beige", "turquoise", "teal", "navy", "crimson",
}
_LIKE_ENDS = re.compile(r"\w{3,}(?:ful|less|ous)|\w{4,}(?<![be])ed")   # colorful, striped; not seabed, seaweed
# What has no outline of its own, or none the Select model could follow.
_NO_OUTLINE = re.compile(
    r"\b(?:fog|mist|haze|smoke|steam|snow|snowfall|snowflakes|rain\w*|drizzle|frost|dew|sunlight|sunshine|sunbeams?|"
    r"light|lights|lighting|glow|shadows?|shade|rays?|flare|bokeh|blur|grain|noise|texture|pattern|tint|sparkles?|"
    r"glitter|reflections?|clouds?|sky|water|puddles?|waves|text|words?|letters?|lettering|caption|title|logo|"
    r"wallpaper|paint|colou?rs?|background|stripes|dots|graffiti|stars|fire|flames|splash\w*|dust|grass|moss|ivy|"
    r"crowd|weather|storm|lightning|sunset|sunrise|dawn|dusk|night|warmth|depth|drama|mood|atmosphere|ambiance|vibes?|"
    r"feel|feeling|effects?|filter|vignette|highlights?|contrast|saturation|sharpness|details?|focus|volume|smile|grin|"
    r"expression|tan|makeup|freckles|wrinkles|rust|dirt|mud|layer|dusting|touch|hint|bit|lot|sense|amount)$",
    re.IGNORECASE)
_MANY = {"people", "men", "women", "children", "geese", "sheep", "fish", "deer", "mice", "teeth", "feet", "cattle", "police"}
_END = re.compile(r"[;.!?\n…]+|\b(?:but|then)\b")   # what ends a clause whatever it says; a comma may not
_TOKEN = re.compile(rf"{edit_plan._WORD.pattern}|,")
# After a comma these go on with something else than what the thing is like: "a plant, keep the desk as it is".
_ORDERS = edit_plan._ADD | edit_plan._SWAP | edit_plan._CHANGE | edit_plan._NEGATIVE | {"keep", "leave", "do", "let", "remove"}


@dataclass(frozen=True)
class Wish:
    """What is to be added: its ``name`` in the wish's own words ("large green indoor plant"), whether they mean
    several, how the thing is called in the line under the results ("plant"), and whether the wish says that there is
    one already ("another plant")."""

    name: str
    several: bool
    short: str
    again: bool = False

    @property
    def question(self) -> str:
        """What the Select model is asked for: every one of them, because "the glass" left a second one out."""
        return f"all the {self.name}" if self.several else f"every {self.name}"


def _describes(word: str) -> bool:
    word = word.rsplit("-", 1)[-1]
    return word in _LIKE or _LIKE_ENDS.fullmatch(word) is not None


def _coloured(word: str) -> bool:
    return _describes(word) or word in ImageColor.colormap


def wish(prompt: str, share: float) -> Wish | None:
    """The thing ``prompt`` adds to a marked area that is ``share`` of the picture. None when it adds nothing, when the
    thing has no outline, when it is not sure which word names it, and for two things at once ("a plate and a fork"): the
    outline of one says nothing about the other."""
    if edit_plan._intent(prompt, share) not in ("add", "attach") or edit_plan._lettered(prompt):
        return None
    for clause in _END.split(prompt.replace("’", "'")):
        words = _TOKEN.findall(clause)
        verb = next((i for i, word in enumerate(words) if word.casefold() in edit_plan._ADD | {"give"}), None)
        if verb is not None:
            return _thing(words[verb].casefold(), words[verb + 1:])
    return None


_ALL_GONE = re.compile(r"\b(?:remove|delete|erase|rid of|take|away) (?:everything|all (?:but|except|of it)\b)", re.IGNORECASE)


def keeps_the_photo(prompt: str) -> bool:
    """Whether an edit of the whole photo by ``prompt`` has to be the same photo: when it surely does nothing but add a thing
    or take one away. "Put us on a beach", "show it from above" and "make the dog play in the snow" ask for another picture
    of the same people or things, and with a new light, a season, a painting or another background no model has left the
    photo (0 of 48 by H3)."""
    if edit_plan.takes_away(prompt):
        return _ALL_GONE.search(prompt) is None
    return edit_plan.only_adds(prompt) and wish(prompt, 0.5) is not None


def _thing(verb: str, words: list[str]) -> Wish | None:
    """What stands after ``verb`` (words and commas) as a Wish."""
    low = [word.casefold() for word in words]
    again = _AGAIN.match(" ".join(low)) is not None
    if verb == "give":   # "Give the dog a red scarf": the thing comes after who gets it
        start = next((i for i, word in enumerate(low) if i and word in edit_plan._ARTICLE), len(low))
        words, low = words[start:], low[start:]
    elif verb in ("put", "place") and low and low[0] in _KNOWN:
        return None   # "put the man in a suit", "place the vase on the left": what they name is in the photo already
    counted = False
    if low[:2] == ["lots", "of"]:
        words, low = words[2:], low[2:]
    while low and (low[0] in _FIRST or low[0].isdigit() or low[0] in (",", "also", "please")):
        counted = counted or low[0] in _FIRST - _UNCOUNTED or low[0].isdigit()
        words, low = words[1:], low[1:]
    if not low or low[0] in _NO_NAME:
        return None
    name, thing, noun = [], None, False   # ``noun``: a word has come that does more than describe what follows
    for i, word in enumerate(low):
        after = low[i + 1] if i + 1 < len(low) else ""
        if word == ",":
            if not noun:
                continue   # "a small, brown dog"
            if not after or after in _PLACE | _JOINS | _ORDERS or after.isdigit():
                break      # "a plant, 2 m tall"
            return None    # "a dog, a cat"; or it was no noun but a word that _LIKE lacks: "a floral, blue rug"
        if word == "and" and name and _coloured(name[-1]) and _coloured(after):
            name.append(words[i])   # "a red and white striped umbrella"
            continue
        if word in ("and", "or") and thing is None:
            return None
        if word in _JOINS and (word == "of" or (after and after not in _KNOWN)):
            if thing is None:
                thing = list(name) if noun else []
                of = word == "of"
            noun = False   # "a man in a long, black coat"
        elif word in _PLACE | _JOINS or word in ("and", "or"):
            if noun or not after or not word.endswith("ing"):
                break      # but "a small standing lamp"
        elif word in _FIRST and noun and thing is None:
            if name[-1].endswith("ing"):
                name.pop()   # "a man feeding a dog"
            break
        elif word not in _FIRST and not _describes(word):
            noun = True
        name.append(words[i])
    if thing is None:
        thing, of = name if noun else [], False
    while thing and _LIKE_ENDS.fullmatch(thing[-1].casefold()):
        thing.pop()   # "a man dressed as a pirate"
    if not noun:
        name, of = thing, False   # nothing came after "with"
    head = thing[-1].casefold() if thing else ""
    several = head in _MANY or (head.endswith("s") and not head.endswith(("ss", "us", "is")))
    if (not thing or head in _NO_NAME or _describes(head) or head in edit_plan._ATTRIBUTE or _NO_OUTLINE.search(head)
            or not (several or counted)):
        return None
    if of:
        short = " ".join(name)   # "a glass of wine", "a pair of sneakers": no name without the rest
    else:
        short = " ".join(thing if len(thing) <= 2 else thing[-1:])
    if again and thing[0].casefold() != "new":
        short = f"new {short}"   # "the car is missing" would be odd beside the car that is there
    return Wish(" ".join(name), several, short, again)


# The look at one result -----------------------------------------------------------------------------------------------

def _solid(mask: Image.Image, level: int = 128) -> Image.Image:
    return mask.point([0] * level + [255] * (256 - level))


def _count(mask: Image.Image) -> int:
    return mask.histogram()[255]


def _differs(photo: Image.Image, result: Image.Image, soften: float, levels: int = LEVELS) -> Image.Image:
    """White where ``result`` differs from ``photo`` (both RGB)."""
    one, two = (picture.filter(ImageFilter.GaussianBlur(soften)) for picture in (photo, result))
    red, green, blue = ImageChops.difference(one, two).split()
    return _solid(ImageChops.lighter(ImageChops.lighter(red, green), blue), levels)


def _largest(differs: Image.Image, marked: Image.Image) -> tuple[int, int]:
    """How much of the largest connected change lies in the marked area, and how large it is as a whole."""
    rows, width, largest = marked.tobytes(), marked.width, (0, 0)
    for part in edit_plan._parts(differs.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))):
        inside = sum(rows.count(255, y * width + start, y * width + end) for y, start, end in part)
        largest = max(largest, (inside, sum(end - start for _y, start, end in part)))
    return largest


def doubt(photo: Image.Image, result: Image.Image, marked: Image.Image) -> float | None:
    """None when what has changed shows that the thing is in the marked area. It is open when little has, or when the
    largest change there goes on beyond it: then the share of the marked area that the largest clear change covers.
    ``photo`` and ``result`` (the model's whole picture) are RGB, ``marked`` is what the layer's mask shows, all of one
    size."""
    scale = min(1.0, SMALL / max(photo.size))
    size = (max(1, round(photo.width * scale)), max(1, round(photo.height * scale)))
    photo, result, marked = (picture.resize(size, Image.Resampling.BOX) for picture in (photo, result, marked))
    marked, differs = _solid(marked), _differs(photo, result, 1.0)
    room = _count(marked)
    if _count(ImageChops.darker(differs, marked)) >= LITTLE * room:
        inside, whole = _largest(differs, marked)
        if inside >= ENDS * whole:
            return None
    inside, whole = _largest(_differs(photo, result, 1.0, CLEAR), marked)
    return None if inside >= PLAIN * room and inside >= ENDS * whole else inside / max(1, room)


def _same(one: Image.Image, two: Image.Image) -> bool:
    """Whether two outlines cover the same place."""
    both = _count(ImageChops.darker(one, two))
    return both >= SAME * (_count(one) + _count(two) - both) > 0


def shows(photo: Image.Image, result: Image.Image, marked: Image.Image, outlines, before=lambda: (), again=False) -> bool:
    """Whether one of the Select model's ``outlines`` is something new in the marked area (pictures as for
    ``doubt``). A thing the photo has there already is not, also when the model has drawn it a little differently:
    ``before`` gives the outlines of such things in the photo, and is asked only where that may be, or when the wish says
    that there is one (``again``)."""
    differs, marked = _differs(photo, result, 1.5), _solid(marked)
    for outline in outlines:
        thing = _fitted(outline, photo.size)
        size, changed = _count(thing), _count(ImageChops.darker(thing, differs))
        if size < DOT or changed < CHANGED * size or _count(ImageChops.darker(thing, marked)) < INSIDE * size:
            continue
        if (changed >= SURELY * size and not again) or not any(_same(thing, _fitted(old, photo.size)) for old in before()):
            return True
    return False


def _fitted(outline: Image.Image, size: tuple[int, int]) -> Image.Image:
    return _solid(outline if outline.size == size else outline.resize(size, Image.Resampling.BICUBIC))


# The looks of one job -------------------------------------------------------------------------------------------------

class NoLook:
    """A job without a look: everything as it is without this module."""

    options: dict = {}   # what the job chooses for the engine's part (App.choosing)

    def order(self, kept: list, first=lambda results: results) -> list:
        return first(kept)

    def strays(self, kept: list) -> list:
        """The results that are worth making anew."""
        return []

    def in_order(self, bridge, image, layers: list) -> list:
        """``order`` for the layers of one engine run, named and staged anew where it changes."""
        places = {id(layer): place for place, layer in enumerate(layers)}
        order = [places[id(layer)] for layer in self.order(layers)]
        if order == sorted(order):
            return layers
        return bridge.reorder_variations(image, layers, order, re.sub(r" \(\d+\)$", "", layers[0].name))


NOTHING = NoLook()


class Sorted(NoLook):
    """A look that puts the results which ``lacks`` something behind the others, and names them in a line."""

    def __init__(self, service, image) -> None:
        self.service, self.image = service, image

    def take(self, bridge, layers) -> None:
        """The bridge has made ``layers``."""

    def lacks(self, kept: list) -> list[bool]:
        raise NotImplementedError

    def teller(self):
        """What makes the line of the card's results: it gives the line, "" for none, and whether that is not worth saying
        as long as nothing else is known."""
        raise NotImplementedError

    def order(self, kept: list, first=lambda results: results) -> list:
        """``kept`` with the results that lack something behind the others, which are put in order by ``first``."""
        lacks = self.lacks(kept)
        self.image.look = None
        if any(lacks) and not all(lacks):
            behind = [layer for layer, lack in zip(kept, lacks, strict=True) if lack]
            kept = first([layer for layer, lack in zip(kept, lacks, strict=True) if not lack]) + behind
        else:
            kept = first(kept)
        self._say(kept)
        return kept

    def _say(self, kept: list) -> None:
        """The line under the results: which of those on the card lack something, with the ones from before + More."""
        before, tell = getattr(self.service, "layers", None) or (), self.teller()
        text, unsure = tell((*before, *kept))
        if text and not unsure:
            self.service._noted(text, "which")
            self.service._added_said = tell, text
        elif not before:
            self.service._added_said = None


def begin(service, image, prompt: str, wanted: int, *, only_whole: bool = False) -> NoLook:
    """The look at the results of the edit of ``image`` that ``service`` begins now, with ``wanted`` of them (0: none that
    can be looked at). ``only_whole``: only at an edit of the whole photo, which asks no other model."""
    if wanted < 1:
        return NOTHING
    try:
        _visible, selection = service.bridge._snapshot(image)
        if selection is None or selection.getbbox() is None:
            return NOTHING
        share = sum(level * n for level, n in enumerate(selection.histogram())) / 255 / (selection.width * selection.height)
        if share >= edit_plan.WHOLE:
            image.look = (WholeLook if keeps_the_photo(prompt) else CutLook)(service, image)
            return image.look
        if only_whole:
            return NOTHING
        found = None
        if wanted > 1 and getattr(service, "selection", None) is not None:   # else nothing to put in order, or no Select
            found = wish(prompt, share)
    except Exception as err:  # noqa: BLE001 - never worth an edit
        service.app.log.info("added: no look (%s)", err)
        return NOTHING
    image.look = CutLook(service, image) if found is None else Look(service, image, found)
    return image.look


@dataclass(frozen=True)
class Found:
    """What was found out about one result. It stays on its layer (``PCLayer.found``): + More adds results to the card, and
    the line under them speaks of all."""

    name: str         # what was to be added
    missing: bool
    cut: bool         # it is, but the photo has changed there, not as wished: a stump of the thing may show
    perhaps: bool     # nobody asked whether it is, and there is little to see


@dataclass
class _Seen:
    """One result: whether it has the thing (None while it is open), and what a question about it needs."""

    there: bool | None
    pictures: tuple = field(default=(), repr=False)   # (photo, result, marked), as large as the Select model takes them
    little: bool = False   # while it is open: what has clearly changed is little


class Look(Sorted):
    """Reads the results of one job as they come (``take``) and puts them in order at its end (``order``)."""

    options = {"whole_picture": True}

    def __init__(self, service, image, found: Wish) -> None:
        super().__init__(service, image)
        self.wish = found
        self._photo: Image.Image | None = None
        self._before: list | None = None    # the outlines of such things in the photo, once they were asked for
        self._came = time.monotonic()       # when the last result came
        self._seen: dict[int, _Seen] = {}   # by id of the layer: ``order`` still has them

    def take(self, bridge, layers) -> None:
        """The bridge has made ``layers`` of the model's whole pictures. Each gets the photo back outside the marked
        area (the engine does that when it is not asked for the whole picture), and is read."""
        self._came = time.monotonic()
        try:
            visible, selection = bridge._snapshot(self.image)
            for layer in layers:
                shown = _shown(layer, selection)
                if shown is None:
                    continue
                at = layer.origin
                size = (at.width, at.height)
                whole = Image.frombytes("RGBA", size, layer.rgba)
                photo = visible.crop((at.x, at.y, at.x + at.width, at.y + at.height)).convert("RGBA")
                back = Image.frombytes("RGBA", size, flatten_over_mean(photo.tobytes()))
                back.paste(whole, (0, 0), _solid(shown, 1))
                layer.rgba = back.tobytes()
                self._seen[id(layer)] = self._read(visible, selection, layer, whole, shown)
        except Exception as err:  # noqa: BLE001 - what was not laid back is hidden by the layer's mask
            self.service.app.log.info("added: no look (%s)", err)

    def _read(self, visible, selection, layer, whole, shown) -> _Seen:
        if edit_check.unchanged(visible, selection, [layer]):
            return _Seen(False)
        if self._photo is None:
            from .wevisone import model_frame  # it loads the Select model's side of the program

            photo = Image.new("RGB", visible.size, (112, 112, 112))
            photo.paste(visible, mask=visible.getchannel("A") if visible.mode == "RGBA" else None)
            self._photo = model_frame(photo)
        photo, result, marked = self._photo, self._photo.copy(), Image.new("L", self._photo.size)
        for part, onto in ((whole.convert("RGB"), result), (shown, marked)):
            _lay(part, onto, layer.origin, photo.width / visible.width, photo.height / visible.height)
        clear = doubt(photo, result, marked)
        if clear is None and not self.wish.again:   # where there is one already, the change may be that one, drawn again
            return _Seen(True)
        return _Seen(None, (photo, result, marked), clear is not None and clear < LITTLE)

    def lacks(self, kept: list) -> list[bool]:
        """Which of ``kept`` lack the thing. When none has it, nothing is changed and nothing is said: then it may be the
        word that the Select model does not know."""
        self._ask(kept)
        there = [self._there(layer) for layer in kept]
        self.service.app.log.info("added: %s", [{True: "there", False: "missing", None: "open"}[found] for found in there])
        for layer in kept:
            seen = self._seen.get(id(layer), _Seen(True))
            missing = seen.there is False
            layer.found = Found(self.wish.name, missing, missing and bool(seen.pictures), seen.there is None and seen.little)
        return [found is False for found in there]

    def teller(self):
        return partial(_on_the_card, self.wish)

    def _there(self, layer) -> bool | None:
        seen = self._seen.get(id(layer))
        return True if seen is None else seen.there   # one that could not be read keeps its place

    def _next(self, kept: list, asked: bool = False):
        """The first open result whose answer is worth waiting for, None when there is none: one that stands before a
        result which is known to have the thing, or before all others. As long as none is known to have it, what is known
        says little: perhaps none has. And once the engine has ``asked`` its first question a further one is quick: then
        none passes one that lacks the thing without being asked about."""
        there = [self._there(layer) for layer in kept]
        lost = False in there and True not in there
        for place, layer in enumerate(kept):
            behind = there[place + 1:]
            if there[place] is None and (lost or True in behind or (place == 0 and None in behind)
                                         or (asked and False in there[:place])):
                return layer
        return None

    def _ask(self, kept: list) -> None:
        """Ask the Select model about the results that are open and matter, on the engine it uses, if that is running."""
        state, app = self.service.state, self.service.app
        layer, until = self._next(kept), self._came + SECONDS

        def stopped() -> bool:
            return state.cancel_requested or state.use_finished

        def over() -> bool:
            return stopped() or time.monotonic() >= until

        if layer is None or over() or self._resting():
            return
        answered = False
        try:
            with state.lock:
                state.text = LOOKING
            _ask, segment = self.service.selection.model.questions(
                self.service.app_for("select"), over, until - time.monotonic(), idle=True)

            def before() -> list:
                if self._before is None:
                    self._before = segment(self._photo, self.wish.question)
                return self._before

            while layer is not None and not over():
                seen, at = self._seen[id(layer)], time.monotonic()
                found = segment(seen.pictures[1], self.wish.question)
                answered = True
                seen.there = shows(*seen.pictures, found, before, self.wish.again)
                app.log.info("added: asked, %s (%.1f s)", "there" if seen.there else "missing", time.monotonic() - at)
                layer = self._next(kept, asked=True)
        except Exception as err:  # noqa: BLE001 - a look is never worth an edit
            if stopped():
                return
            app.log.info("added: no answer (%s)", err)
        late = not answered and time.monotonic() >= until
        self.service._late_looks = (self._late()[0] + 1 if late else 0, time.monotonic())

    def _late(self) -> tuple[int, float]:
        """How many jobs in a row had their answers too late, and when the last one was."""
        return getattr(self.service, "_late_looks", (0, 0.0))

    def _resting(self) -> bool:
        late, when = self._late()
        return late >= 2 and time.monotonic() - when < SLOW_REST


class CutLook(Sorted):
    """Puts the results last that are just the photo because the model only cut something out of it (Qwen Image 2.1: always
    when it is asked for a cut-out, now and then for any other wish), and says so. Costs nothing for any other result."""

    def __init__(self, service, image) -> None:
        super().__init__(service, image)
        self._cut: dict = {}   # layer: whether it is such a one

    def _is_cut(self, layer) -> bool:
        if not getattr(layer, "see_through", 0.0):
            return False
        if layer not in self._cut:
            try:
                visible, selection = self.service.bridge._snapshot(self.image)
                self._cut[layer] = edit_check.only_cut_out(visible, selection, layer)
                self.service.app.log.info("cut out: %s is %.0f%% see-through%s", layer.label or "a result", 100 * layer.see_through,
                                          ", and else the photo" if self._cut[layer] else "")
            except Exception as err:  # noqa: BLE001 - never worth an edit
                self.service.app.log.info("cut out: no look (%s)", err)
                self._cut[layer] = False
        return self._cut[layer]

    def lacks(self, kept: list) -> list[bool]:
        cut = [self._is_cut(layer) for layer in kept]
        for layer, is_cut in zip(kept, cut, strict=True):
            layer.found = OfWhole(False, is_cut)
        return cut

    def teller(self):
        return _not_edited


class WholeLook(CutLook):
    """Tells the edits of the whole photo that are still the photo from new pictures (``same_photo``), and puts these
    last. Only for a wish that leaves the rest of the photo alone (``keeps_the_photo``). Nobody waits for it: a result is
    read once it has been shown, in about 0.05 s."""

    def __init__(self, service, image) -> None:
        super().__init__(service, image)
        self._new: dict = {}   # layer: whether it is a new picture

    def _is_new(self, layer) -> bool:
        if layer not in self._new:
            try:
                visible, _selection = self.service.bridge._snapshot(self.image)
                at = layer.origin
                box = (at.x, at.y, at.x + at.width, at.y + at.height)
                photo = visible if box == (0, 0, *visible.size) else visible.crop(box)
                alike = same_photo.likeness(_flat(photo), _flat(Image.frombuffer(
                    "RGBA", (at.width, at.height), layer.rgba, "raw", "RGBA", 0, 1)))
                self.service.app.log.info("whole photo: %s is %.2f like it", layer.label or "a result", alike)
                self._new[layer] = alike < same_photo.ANOTHER
            except Exception as err:  # noqa: BLE001 - never worth an edit
                self.service.app.log.info("whole photo: no look (%s)", err)
                self._new[layer] = False
        return self._new[layer]

    def strays(self, kept: list) -> list:
        """The new pictures, where another result shows that this wish can be done on the photo itself, or where there is
        no other. When all of several are new pictures, that may well be what was asked for."""
        new = [layer for layer in kept if self._is_new(layer)]
        return new if len(new) < len(kept) or len(kept) == 1 else []

    def better(self, layers: list):
        """The first of ``layers``, made anew for a new picture, that may take its place: the photo, with something done to
        it. None: the new picture stays, for it may at least show what was asked for."""
        def edited(layer) -> bool:
            try:
                visible, selection = self.service.bridge._snapshot(self.image)
                return not (self._is_cut(layer) or edit_check.unchanged(visible, selection, [layer]))
            except Exception as err:  # noqa: BLE001 - never worth an edit
                self.service.app.log.info("whole photo: could not tell whether it was changed (%s)", err)
                return True

        return next((layer for layer in layers if not self._is_new(layer) and edited(layer)), None)

    def lacks(self, kept: list) -> list[bool]:
        cut = super().lacks(kept)
        new = [self._is_new(layer) for layer in kept]
        for layer, is_new, is_cut in zip(kept, new, cut, strict=True):
            layer.found = OfWhole(is_new, is_cut)
        return [is_new or is_cut for is_new, is_cut in zip(new, cut, strict=True)]


@dataclass(frozen=True)
class OfWhole:
    """What was found out about a result beside the photo it was made of (``PCLayer.found``)."""

    new: bool   # another picture, not the photo
    cut_out: bool = False   # just the photo: the model only cut something out of it


def _flat(picture: Image.Image) -> Image.Image:
    """``picture`` with a plain grey where it is see-through."""
    if picture.mode != "RGBA" or picture.getchannel("A").getextrema()[0] == 255:
        return picture
    flat = Image.new("RGB", picture.size, (112, 112, 112))
    flat.paste(picture, mask=picture.getchannel("A"))
    return flat


def _shown(layer, selection) -> Image.Image | None:
    """What ``layer``'s mask shows of it, in the layer's own box. None for a mask that PhotoCraft still changes."""
    at = layer.origin
    if layer.grow or layer.feather:
        return None
    if layer.mask_kind == "pixels" and layer.mask is not None:
        return Image.frombytes("L", (at.width, at.height), layer.mask)
    if layer.mask_kind == "selection" and selection is not None:
        return selection.crop((at.x, at.y, at.x + at.width, at.y + at.height))
    return None


def _lay(part: Image.Image, onto: Image.Image, at, across: float, down: float) -> None:
    """``part``, which lies ``at`` a box of the photo, on a copy of it that is ``across`` and ``down`` times as large: on
    the pixels of the copy it covers wholly, each from the very place it comes from."""
    left, top = math.ceil(at.x * across), math.ceil(at.y * down)
    right, bottom = math.floor((at.x + at.width) * across), math.floor((at.y + at.height) * down)
    if right <= left or bottom <= top:
        return
    box = (max(0.0, left / across - at.x), max(0.0, top / down - at.y),
           min(at.width, right / across - at.x), min(at.height, bottom / down - at.y))
    if (right - left, bottom - top) != part.size:
        part = part.resize((right - left, bottom - top), Image.Resampling.LANCZOS, box=box, reducing_gap=2.0)
    onto.paste(part, (left, top))


def _found(layers) -> list[tuple[int, object]]:
    """What was found out about each of the card's results, with its number there."""
    return [(number, getattr(layer, "found", None)) for number, layer in enumerate(layers, 1)]


def _not_edited(layers) -> tuple[str, bool]:
    """The line for the results ``layers`` of the card that are no longer the photo, and for those that are nothing else. It
    is always worth saying."""
    looked = [(number, found) for number, found in _found(layers) if isinstance(found, OfWhole)]
    new, cut = [n for n, found in looked if found.new], [n for n, found in looked if found.cut_out]
    said = []
    if new:
        what = "is a new picture" if len(new) == 1 else "are new pictures"
        said.append(f"{numbered(new).capitalize()} {what}, not your photo.")
    if cut:
        every = len(cut) == len(layers)
        where = "Your photo looks the same" if every else f"{numbered(cut).capitalize()} look{'s' if len(cut) == 1 else ''} like your photo"
        said.append(f"{where}: the AI only cut something out of it. {CUT_OUT}{f' {ANYTHING_ELSE}' if every else ''}")
    return " ".join(said), False


def _on_the_card(wish: Wish, layers) -> tuple[str, bool]:
    """The line for the results ``layers`` of the card, "" when none lacks the thing, and whether all of them lack it."""
    looked = [(number, found) for number, found in _found(layers) if isinstance(found, Found) and found.name == wish.name]
    missing = [number for number, found in looked if found.missing]
    if not missing:
        return "", False
    perhaps = [number for number, found in looked if found.perhaps]
    return line(wish, missing, perhaps, any(found.cut for _number, found in looked)), len(missing) == len(looked)


def say_anew(service) -> None:
    """Results left the card, or came back to it, and the others have new numbers: the line names those. Also when all that are
    left lack the thing: that another one had it is known. With the lock of the service's state held."""
    said = getattr(service, "_added_said", None)
    if said is None:
        return
    tell, old = said
    text, _unsure = tell(service.layers)
    for told, was, now in ((service.state.notices, old, text), (service.state.notes, (old, "which"), (text, "which"))):
        at = told.index(was) if was in told else len(told)
        told[at:at + 1] = [now] if text else []
    service._added_said = tell, text


def line(found: Wish, missing: list[int], perhaps: list[int], cut: bool) -> str:
    """What stands under the results: their numbers on the card. Nothing about their places: + More adds further ones
    after them. ``cut``: a stump of the thing may show in one of the ``missing``. Those where it is ``perhaps`` missing are
    named too: without them the line would say that they have it."""
    lacks = f"missing{' or mostly cut off' if cut else ''} in {numbered(missing)}"
    more = f", and perhaps in {numbered(perhaps)}" if perhaps else ""
    return f"The {found.short} {'are' if found.several else 'is'} {lacks}{more}."


def numbered(numbers: list[int]) -> str:
    if len(numbers) == 1:
        return f"result {numbers[0]}"
    return f"results {', '.join(map(str, numbers[:-1]))} and {numbers[-1]}"
