# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Which thing of the photo an Edit's words speak of: "make the red leather jacket emerald green" means the red leather
jacket. "Point at it" (``point_at``) asks the Select model for it by that name: a click on the sleeve alone means the woman
who wears it.

English only, as ``edit_plan``. Where it is not sure which words are the name it says None, and a click then takes what a
click takes. A name that is a word too long does no harm: the model finds the thing all the same."""

from __future__ import annotations

from PIL import ImageColor

from . import edit_plan
from .added import _MANY, _describes

# What asks for a change of something that is there.
CHANGES = {"make", "turn", "change", "paint", "color", "colour", "recolor", "recolour", "dye", "give", "replace", "swap", "exchange",
           "remove", "delete", "erase", "clean", "brighten", "darken", "lighten", "sharpen", "blur", "repair", "fix", "polish", "cover",
           "fill", "open", "close", "straighten", "smooth", "fade", "transform", "convert", "retouch", "decorate", "wash", "iron"}
OWNER = {"the", "this", "that", "these", "those", "my", "our", "his", "her", "their", "its", "your"}
# "the color of the jacket", "the left sleeve of the shirt": the first is not a thing, the second one is.
OF_IT = {"color", "colour", "shade", "tone", "hue", "material", "fabric", "texture", "pattern", "style", "look", "size", "shape", "kind", "type"}
# The words end the name where they say what it becomes, or where it is.
ENDS = {"a", "an", "to", "into", "in", "as", "from", "on", "at", "with", "and", "or", "but", "so", "look", "looks", "appear", "be", "become",
        "more", "less", "much", "very", "really", "bit", "little", "slightly", "completely", "all", "out", "away", "off", "up",
        "for", "by", "like", "which", "who", "please", "instead", "again", "now", "then", "too", "disappear", "vanish", "behind", "beside", "near",
        "under", "over", "around", "next", "smile", "laugh", "sit", "stand", "lie", "sleep", "run", "jump", "fly", "wear", "hold",
        "bigger", "lighter", "better", "nicer", "prettier"}
# Not a thing one can point at, or all of the photo.
NO_THING = {"photo", "picture", "image", "scene", "whole", "everything", "something", "it", "them", "one", "thing", "things", "light", "lighting",
            "colors", "colours", "mood", "weather", "season", "atmosphere", "rest", "contrast", "exposure", "resolution", "quality"}
MATERIALS = {"wood", "wooden", "marble", "metal", "steel", "gold", "golden", "silver", "glass", "stone", "leather", "velvet", "silk", "denim",
             "plastic", "brick", "concrete", "copper", "bronze", "chrome", "fur", "wool", "cotton", "linen", "oak", "ivory", "emerald", "ruby",
             "sapphire", "mint", "lemon", "cream", "charcoal", "mustard", "burgundy", "maroon", "scarlet", "lilac", "lavender", "olive", "khaki"}
# These say how a color is ("light gray"), and alone they ask for another light.
SHADES = {"light", "dark", "bright", "pale", "deep"}
# All around whoever took the photo, or the time of day: another color for these is one for all of it.
ROUND_ABOUT = {"room", "livingroom", "kitchen", "bathroom", "bedroom", "lobby", "hall", "hallway", "corridor", "office", "apartment",
               "flat", "interior", "place", "morning", "day", "evening", "night"}
LONGEST = 6  # words
# After "make": what stands last says what the thing becomes ("the sky cloudy"), if nothing comes behind it but such words.
BECOMES = {"make", "turn"}
POLITE = {"please", "now", "again", "too", "instead", "thanks"}


def _paints(word: str) -> bool:
    return word in ImageColor.colormap or word in MATERIALS or word in SHADES


def _like(word: str) -> bool:
    return _paints(word) or _describes(word)


def _more_so(word: str) -> bool:
    """"greener", "longer", "redder", "shinier"; not "flower" or "sweater"."""
    return word.endswith("er") and any(_like(stem) for stem in (word[:-2], word[:-1], word[:-3], word[:-3] + "y") if len(stem) > 2)


def several(name: str) -> bool:
    """Whether ``name`` means more than one: "the windows", "the people behind me", not "the glass" or "the sleeve of the shoes"."""
    head = name.casefold().split(" of ")[0].split()[-1:]
    return bool(head) and (head[0] in _MANY or (head[0].endswith("s") and not head[0].endswith(("ss", "us", "is"))))


def name(prompt: str) -> str | None:
    """The one thing that ``prompt`` changes, as "the red leather jacket", or None."""
    return (_named(prompt) or (None,))[0]


def recolored(prompt: str) -> bool:
    """Whether ``prompt`` only gives one thing of the photo another color or material. "Make the room bright" does not: that
    is a wish for another light, and it reaches everywhere."""
    found = _named(prompt)
    if found is None or found[0].split(" of ")[0].split()[-1] in ROUND_ABOUT:
        return False
    rest = [word for word in found[1] if word not in {"to", "into", "in", "a", "an", "look", "all"}]
    return not SHADES.issuperset(rest) and all(_paints(word) for word in rest)


def replaced(prompt: str) -> bool:
    """Whether ``prompt`` puts something else in the place of one thing."""
    found = _named(prompt)
    return bool(found) and found[1][:1] in (["with"], ["by"], ["for"]) and "background" not in found[0]


def _named(prompt: str) -> tuple[str, list[str]] | None:
    """The thing, and the words that follow it. None too where two of the clauses ask for something: which one would it be?"""
    if len(prompt) > 400 or edit_plan._lettered(prompt):
        return None
    found = None
    for clause in edit_plan._CLAUSE.split(prompt.casefold().replace("’", "'")):
        words = edit_plan._WORD.findall(clause)
        start = next((i for i, word in enumerate(words) if word in CHANGES | edit_plan._ADD), None)
        if start is None:
            continue
        if words[start] not in CHANGES or found is not None:
            return None
        found = _after(words[start + 1:], words[start] in BECOMES)
        if found is None:
            return None
    return found


def _after(words: list[str], becomes: bool = False) -> tuple[str, list[str]] | None:
    """The name that ``words`` begin with, and the rest. ``becomes``: "make" stands before them, so they say what it is to be, too."""
    if not words or words[0] not in OWNER:
        return None
    whose, words = words[0], words[1:]
    taken: list[str] = []
    noun = False  # a word has come that names something, and does not only describe it
    for word in words:
        if word in ENDS or word in OWNER or word == "of" or (noun and (_like(word) or _more_so(word))):
            break
        noun = noun or not _like(word)
        taken.append(word)
    rest = words[len(taken):]
    if becomes and POLITE.issuperset(rest):
        if len(taken) == 1 and not _paints(taken[0]):
            return None  # "make her younger", "make her bald": she is meant, and "her younger" is no thing
        if len(taken) > 1 and (any(not _like(word) for word in taken[:-1]) or _like(taken[-1]) or _more_so(taken[-1])):
            rest, taken, noun = [taken[-1], *rest], taken[:-1], True  # "make the sky cloudy", "make the wood darker"
    if not taken or len(taken) > LONGEST:
        return None
    if rest and rest[0] == "of":
        if taken[-1] in OF_IT:
            return _after(rest[1:], becomes)
        owner = _after(rest[1:], becomes)
        if owner is None:
            return None
        return f"the {' '.join(taken)} of {owner[0]}", owner[1]
    if not noun:
        # "make the orange blue", "make the wood darker": the last word that only describes is the name here.
        if len(taken) < 2 or not _like(taken[-1]):
            return None
        rest, taken = [*taken[1:], *rest], taken[:1]
    if NO_THING.intersection(taken):
        return None
    said = " ".join(taken)
    return (f"{whose} {said}" if whose in {"his", "her"} else f"the {said}"), rest
