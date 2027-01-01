# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Wishes that are PhotoCraft's own work: brighter, darker, straight, smaller. No Tk here, and nothing is asked of anybody.

Somebody wrote "make the photo brighter" into Edit. A small model does not know what that is: it painted a woman in an evening dress in
the place of his barbecue. PhotoCraft does it with a slider and changes nothing else. ``wish`` finds such words, and the Edit card then
says where the slider is, with a button that opens it (canvas_start.own_work).

**Only wishes about the whole.** "Make the coat brighter" names a thing, and is Edit's. So every word of the wish has to be about the
photo, or "it", and about its light, colour, size or place, or be one that says nothing by itself; one word that is not lets it
through. While a part of the photo is selected, "it" is that part: brighter is still a slider, which then changes only what is selected,
but smaller or turned is not. Where the words were meant otherwise after all, one press on "Run it all the same" is enough
(canvas_tools.prompt), so the everyday words stand in the lists too: "The photo should be brighter" was not known, and cost a castle."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import NamedTuple

from .not_wanted import POLITE


class Way(NamedTuple):
    """Where PhotoCraft does something."""

    where: str  # as one goes there
    menu: str = ""  # the menu's id, "" for a tool that has none (ui.menu.invoke)


LIGHT = Way("Image, Adjustments, Brightness/Contrast", "image.adjustments.brightnessContrast")
COLOUR = Way("Image, Adjustments, Vibrance", "image.adjustments.vibrance")
WARMTH = Way("Image, Adjustments, Photo Filter", "image.adjustments.photoFilter")
GREY = Way("Image, Adjustments, Black & White", "image.adjustments.blackWhite")
TURN = Way("Image, Image Rotation, Arbitrary", "image.rotation.arbitrary")
CROP = Way("the Crop Tool, among the tools at the left")
SHARP = Way("Filter, Sharpen, Smart Sharpen", "filter.sharpen.smartSharpen")
NOISE = Way("Filter, Noise, Reduce Noise", "filter.noise.reduceNoise")
SIZE = Way("Image, Image Size", "image.imageSize")
WAYS = (LIGHT, COLOUR, WARMTH, GREY, TURN, CROP, SHARP, NOISE, SIZE)
LINE = "PhotoCraft does this itself: {where}."
ANEW = " Edit would paint a new picture instead."  # with the models Roodini gets for this computer
ANEW_THERE = " Edit would paint something new there instead."  # the same while a part is selected
PART = " Only what is selected changes there."
# In a picture of several layers. After a removal the patch is one, and stays dark over a photo made brighter.
CHOSEN = " Only the chosen layer changes there: for the whole photo choose Layer, Flatten Image first."
# Somebody wrote "make it colorful" beside a photo of their great-grandparents. Whether a photo has any colour is not known here, so it is
# said to everybody.
STRONGER = " That makes the colors stronger that are there: a black and white photo stays as it is."
WEAKER = " Move its sliders to the left for less color."
# "Less colorful", "too vivid", "reduce the saturation"; not "less faded" or "not too colorful enough".
_WEAKER = re.compile(r"\b(?:less|too|reduce|lower|decrease|not (?:so|that|as))(?: (?:the|its|much|many|very|of|all|so|a|bit|more|strong))* (?:colou?rs?|colou?rful|vivid|vibran(?:t|ce)|saturat(?:ed|ion))\b", re.IGNORECASE)

_PHOTOS = r"photos?|photographs?|pictures?|pics?|images?|scans?|shots?|snapshots?|everything|whole|entire"
# What the photo shall be, or have more or less of. The first way whose words are there is the one that is named. "Light" is a lamp as well:
# it counts only where it says how something is.
_WISHES = (
    (GREY, r"black (?:and|&|n) white|b ?& ?w|gr[ae]yscale|monochrome|desaturated?|colou?rless|(?:no|without|remove|take out|take away) (?:the |all |any )*colou?rs?"),
    (LIGHT, r"(?:bright|light|dark)(?:er|en|est)|bright|dark|darkness|(?:more|less) light|brightness|lighting|"
            rf"(?:it|{_PHOTOS}|be|look|too|so|very|quite|really|enough|bit) light(?! (?:up|on|off))|"
            r"contrast(?:y|ier)?|expos(?:e|ure)|(?:under|over)exposed|dull|dim|gloomy"),
    (WARMTH, r"warm(?:er)?|cooler|colder|colou?r temperature|(?:too|less) (?:yellow|blue|red|green)|yellowish|bluish"),
    (COLOUR, r"(?:more|less|stronger|better|richer|nicer|add|some|in|back) colou?r|colou?rs|colou?rful|colou?ri[sz]ed?|vivid|vibran(?:t|ce)|saturat(?:e|ed|ion)|washed out|faded"),
    (TURN, r"straight(?:en|er)?|(?<!a )horizon|level|crooked|tilted|rotated?|upright|sideways|upside down"),
    (CROP, r"crop(?:ped)?|trim(?:med)?"),
    (SHARP, r"sharp(?:en|er|ness)?|(?:un|de)blur|blurr(?:y|ed)|(?:no|less|remove|fix|reduce) (?:the |all |any )*blur|clearer|crisp(?:er)?|out of focus"),
    (NOISE, r"nois[ey]|grain(?:y)?|denoise"),
    (SIZE, r"resized?|smaller|file size|megabytes|mb"),
)
_OF_A_PART = (GREY, LIGHT, WARMTH, COLOUR, SHARP, NOISE)  # what PhotoCraft does to a selection alone too
_PHOTO = re.compile(rf"\b(?:{_PHOTOS})\b")
_ANY = "|".join(f"(?:{words})" for _way, words in _WISHES)
# What may stand around it: politeness, the photo itself, how much, and the words that carry a sentence. Never the name of a thing or of
# somebody ("make him brighter"), and no colour. Apostrophes are taken out first: "it's" is its, "don't" is dont.
_AROUND = (rf"{POLITE}|"
           r"i|im|id|ive|we|you|me|us|my|our|your|mine|its?|this|that|thats|these|those|there|here|the|a|an|of|in|on|to|for|as|at|and|or|but|also|because|if|why|when|"
           r"is|isnt|are|arent|was|be|being|been|has|have|had|do|does|doesnt|dont|did|can|cant|cannot|could|couldnt|would|should|shouldnt|shall|must|may|might|will|"
           r"want|wants|would like|like|need|needs|let|lets|help|try|think|see|seems?|"
           rf"{_PHOTOS}|old|complete|full|all|overall|thing|"
           r"looks?|make|makes|making|get|gets|turn|turned|give|bring|come|came|comes|change|convert|fix|correct|adjust|improve|restore|increase|decrease|raise|lower|reduce|boost|add|remove|set|"
           r"bit|little|lot|lots|much|very|really|quite|rather|pretty|kind|sort|slightly|somewhat|far|way|more|less|too|so|just|only|again|still|not|now|no|some|any|enough|even|"
           r"maybe|perhaps|possible|nicer?|stronger|good|bad|better|than|before|back|normal|right|"
           r"by|from|with|out|up|down|left|clockwise|counterclockwise|degrees?|percent|px|pixels?|\d+")
# Black and white can be what the photo is, not what it shall be: "add color to this black and white photo" was answered with the slider that
# takes color away. Then the rest of the words decide, and where they say nothing ("restore this old black and white photo") it is Edit's.
# "Not black and white" asks for color, but "it is still not black and white" and "why not" ask for black and white.
_GREY = r"(?:black (?:and|&|n) white|b ?& ?w|gr[ae]yscale|monochrome|colou?rless)"
_GREY_PHOTO = rf"(?:(?:old|nice|good|normal) )?{_GREY} (?:{_PHOTOS})"
_IT = rf"it|this|that|these|those|the|my|our|old|{_PHOTOS}"
_BECOMES = re.compile(rf"\b(?:(?:as|(?<!is )it|make|get|want|like|be|give (?:me|us|it)|to have|(?:can|could|may) (?:i|we) have|(?:make|turn|want|like|get)(?: (?:{_IT}|colou?r(?:ful|ed)?))+|(?:turn|change|convert)\b.* to) an?|"
                      rf"(?:turn|change|convert)\b.* to) {_GREY_PHOTO}\b(?! (?:(?:a|bit|little|much|look) )*(?:better|nicer|good|more|less|{_ANY})\b)|"
                      rf"^(?:(?:a|just|only|please|now|in|as) )*{_GREY_PHOTO}(?: (?:please|pls|plz|thanks|thank you|now|only))*$")
_IS_GREY = re.compile(rf"\b{_GREY} (?=(?:{_PHOTOS})\b)|"
                      rf"\b(?:is|are|was|its|thats|from|looks|came|comes|(?:do|does|did)\b.* look)(?: (?:{_IT}|only|just|all|still|in|so|very|too|again|out))* {_GREY}\b")
_AS_IT_IS = rf"(?: (?:{_IT}|be|want|make|turn|look|like|in|a|an|so|just|only|all|still|really|even))*"
_NOT_GREY = re.compile(rf"\b(?:not|dont|shouldnt|isnt|less|no|remove|take away){_AS_IT_IS} {_GREY}\b")
_NOT_YET = re.compile(rf"\b(?:(?:why|is|are|its|thats|still)(?: (?:{_IT}|still|really|even))* (?:not|dont)|isnt|arent){_AS_IT_IS} {_GREY}\b(?! (?:{_PHOTOS})\b)")
# Too pale is no wish for less color either.
_PALE = re.compile(rf"\b(?:is|are|was|its|thats|looks|seems|came|too|(?:do|does|did)\b.* look)(?: (?:{_IT}|a|bit|little|quite|rather|really|just|only|all|still|so|too|very|out))* (?:colou?rless|desaturated)\b(?! (?:{_PHOTOS})\b)")
# Wishes for the opposite of what is behind Smart Sharpen and Reduce Noise. PhotoCraft has sliders for those too, but Edit gets them, unless
# something else is wished for as well ("sharper, but not too sharp"). "It has more noise than before" is a complaint and no such wish.
_SOFT, _MUCH = r"(?:blurr(?:y|ed)|noisy|grainy)", r"a|bit|little|lots?|much|even|slightly|somewhat|very|really|quite|rather|pretty|so|too|look|be"
_NOISE_IS = re.compile(rf"\b(?:is|was|has|had|got|remove|reduce|decrease|lower|(?:do|does|did)\b.* have|(?:\w+s|these|those|they) have)"
                       rf"(?: (?:there|here|still|now|far|way|got|with|some|more|less|of|{_IT}|{_MUCH}))* (?:noise|grain)\b")
_WITH_NOISE = re.compile(rf"\bwith(?: (?:some|more|of|{_MUCH}))* (?:noise|grain)\b")
_TO_HAVE = re.compile(r"\b(?:(?:make|want|turn|like) (?:it|mine|an?)(?! (?:better|nicer|good|less))|look)\b")  # with a lot of grain
_REPAIR = re.compile(r"\b(?:fix|correct|improve|help|restore|reduce|remove|why|lots?)\b")
_OTHER_WAY = re.compile(
    r"\b(?:less|(?<!\bnot )(?<!\bisnt )(?<!\barent )too|(?:reduce|lower|decrease|remove)(?: the)?) (?:sharp(?:ness)?|crisp)\b|"
    rf"\b(?:add|give|increase|raise|boost|more|(?:want|like|need|with) (?:some|more|a))(?: (?:it|this|the|my|{_PHOTOS}|some|more|of|{_MUCH}))* (?:noise|grain)\b|"
    rf"(?<!dont )\b(?:make|turn|want|like|should)(?: (?:it|this|that|mine|the|my|{_PHOTOS}|more|{_MUCH}))* {_SOFT}\b(?! (?:(?!(?:the|this|that|my|a|like|whole)\b)\w+ ){{0,2}}(?:{_PHOTOS})\b)|"
    rf"^(?:(?:please|{_MUCH}) )*more {_SOFT}\b")
# "Make me smaller", and not "make me a brighter photo", "make me the whole photo brighter".
_SOMEBODY = re.compile(rf"\bmake (?:me|us) (?:(?:a|bit|little|lot|much|far|way|slightly|somewhat|even|look) )*(?:{_ANY})(?! (?:\w+ ){{0,3}}(?:{_PHOTOS})\b)")
_WISH, _ONLY = re.compile(rf"\b(?:{_ANY})\b"), re.compile(rf"(?:\s*\b(?:{_ANY}|{_AROUND})\b)+\s*")


@lru_cache(maxsize=32)
def wish(words: str, part: bool = False) -> Way | None:
    """Where PhotoCraft does what ``words`` ask for. None for every wish that is Edit's: one that names a thing, or that nobody foresaw.
    ``part``: a part of the photo is selected."""
    text = " ".join(re.sub(r"[^\w&/ ]+", " ", re.sub("['\u2019]", "", str(words or "").lower())).split())
    if _SOMEBODY.search(text):
        return None
    if not text or len(text) > 120 or not _WISH.search(text) or not _ONLY.fullmatch(text):
        return None
    rest = _NOISE_IS.sub(" noise ", text)
    if _REPAIR.search(text) and not _TO_HAVE.search(text):
        rest = _WITH_NOISE.sub(" noise ", rest)
    rest, none = _OTHER_WAY.sub(" ", rest), None  # ``none``: the way where the other words say nothing
    not_yet = _NOT_YET.search(text)
    if not (_BECOMES.search(text) or (not_yet and not re.search(r"\b(?:make|turn|want|add|give|bring|more)\b", _NOT_YET.sub(" ", text)))):
        none = GREY if not_yet else COLOUR if _NOT_GREY.search(text) or _PALE.search(text) else None
        rest = _IS_GREY.sub(" ", _PALE.sub(" ", _NOT_GREY.sub(" ", rest)))
    way = next((way for way, sought in _WISHES if re.search(rf"\b(?:{sought})\b", rest)), none)
    if way is None:
        return None
    return way if not part or way in _OF_A_PART or _PHOTO.search(text) else None


def line(way: Way, *, anew: bool, several: bool = False, part: bool = False, words: str = "") -> str:
    """What the Edit card says of ``words``. ``anew``: the model in use would paint a new picture; ``several``: the picture has more than one layer;
    ``part``: a part of it is selected. One of the two at a time: the layers are said once nothing is selected any more."""
    reach = "" if way not in _OF_A_PART else PART if part else CHOSEN if several else ""
    return LINE.format(where=way.where) + ("" if way is not COLOUR else WEAKER if _WEAKER.search(words) else STRONGER) + reach + ("" if not anew else ANEW_THERE if part else ANEW)
