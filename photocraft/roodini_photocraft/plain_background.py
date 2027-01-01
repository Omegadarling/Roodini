# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Wishes for a plain background, written into Edit: white, another plain color, none at all, or the thing cut out. No Tk here, and
nothing is asked of anybody.

Somebody who sells mugs wrote "plain white background" and "pure white, no gray", got seven pictures of a mug in gray rooms, and gave
up. A model paints a place. Select's What now? cuts the thing out exactly and puts plain white under it (``cut_out``), so
Edit says so and has a button for it (canvas_start.own_work).

``wish`` finds such words. Every part of them has to be about that background or say what stays as it is: "a white wall behind her",
"white background with flowers" and "a cat on a white background" ask for a picture, and "white background, no handle" for a change of
the mug: they are Edit's. Rather one wish too few than one taken away wrongly. With starter models Enter then waits for "Run it all the
same"."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import NamedTuple

from .added import _coloured
from .not_wanted import POLITE


class Wish(NamedTuple):
    """What is to be behind the thing."""

    colour: str = ""  # "#ffffff"; "" for nothing: the thing is cut out, with see-through around it
    name: str = ""  # that color in words, "light gray"
    thing: str = ""  # what stays, where the words say it: "the mug"
    shadow: bool = False  # they want to keep its shadow, which goes with the background


WHITE = "#ffffff"
# The plain colors people name for a background. "light" and "dark" go with each (``_shade``).
COLOURS = {
    "white": WHITE, "black": "#000000", "gray": "#9a9a9a", "red": "#d32f2f", "blue": "#2f6fd3", "green": "#3a9a4a", "yellow": "#f5d033",
    "orange": "#f08a24", "pink": "#f2a0bd", "purple": "#7d4bb3", "violet": "#7d4bb3", "brown": "#7a5236", "beige": "#e8dcc4", "cream": "#fbf4e0",
    "offwhite": "#faf7ef", "navy": "#1c2f5c", "turquoise": "#35b8b0", "teal": "#1f7f7f", "ivory": "#fffff0", "silver": "#c4c7ca", "gold": "#d4af37",
}
_NAMES = {"offwhite": "off-white"}
_LIGHTER, _DARKER = ("light", "pale", "pastel"), ("dark", "deep")
_BACK = r"(?:background|backdrop)"
_COLOUR = rf"(?:{'|'.join(COLOURS)})"
_PLAIN = r"(?:plain|solid|blank|uniform|simple|neutral|flat)"
_MOD = rf"(?:{_PLAIN}|pure|clean|bright|paper|snow|{'|'.join((*_LIGHTER, *_DARKER))}|completely|totally|entirely|fully|perfectly|just|only|all|really|very|single|simply|studio|seamless)"
# Politeness, and the words that carry the sentence. Never the name of a thing.
_AROUND = (rf"(?:{POLITE}|you|i|id|we|want|wants|would|like|love|need|needs|can|could|should|shall|must|may|will|be|is|are|"
           r"have|has|get|give|got|me|us|my|a|an|the|its?|this|that|same|one|with|in|to|into|on|for|of|as|and|then|now|also|instead|so|let|lets|"
           r"make|makes|turn|change|replace|swap|set|put|use|paint|color|colou?red|fill|do|try|add|whole|entire|complete|"
           r"photos?|pictures?|pics?|images?|png|there|here|behind|around|everything|else)")
_MUST = "must|should|shall|has|have|needs?|can|could|will|would|does|do|did"
_THING = (r"(?:(?:the|my|this|that|these|those|his|her|our) (?:(?!(?:on|in|at|with|and|or|of|to|from|behind|under|over|against|onto|out|as|like|so|is|are|exactly|just|"
          rf"alone|only|completely|the|a|an|same|noise|glare|too|also|{POLITE}|now|for|isolated|{_MUST}|{_BACK})\b)[\w-]+ ?){{1,3}}|it|him|her|them|me|us)")
_THINGS = rf"(?:{_THING}(?: ?and (?!keep|leave){_THING})*)"
# What belongs to the thing, or to the photo, and cannot be cut out: "keep the original colors".
_LOOK = (r"(?:colors?|size|text|writing|lettering|letters|logo|label|details?|proportions?|shapes?|quality|resolution|sharpness|light|lighting|texture|pattern|"
         r"position|perspective|angle|edges?|outlines?|look|style|format|dimensions|crop)")
_NO_THING = re.compile(rf"\b{_LOOK}$")
_SHADOW = re.compile(r"\b(?:shadows?|reflections?)\b")
_ITS_LOOK = re.compile(rf"(?:please )?(?:but |and )*(?:keep|leave|preserve) (?:(?!{_BACK}\b)[\w-]+ ){{0,3}}?(?:{_LOOK}|(?P<shadow>shadows?|reflections?)) (?:on|of|under|below|behind) {_THING}(?: .*)?$")
_KEPT = r"(?:exactly|just|only|completely|totally|as|in|like|the same|alone|unchanged|untouched|please|how|the way|but|where|same|and|here|there|now)"
# What a part of the wish may be besides the wish itself. The first one can name the thing.
_KEEP = re.compile(rf"(?:please )?(?:but |and |only |just )*(?:keep|leave|preserve)(?: only| just)? (?P<thing>{_THINGS})\b ?(?P<too>too|also|as well)?(?: ?{_KEPT}\b.*)?$|"
                   rf"(?P<stays>{_THINGS})(?: ?(?:must|should|shall|has to|have to|needs? to))? ?(?:stays?|remains?)\b.*$")
_STAYS = re.compile(r"(?:please )?(?:but |and )*(?:(?:dont|do not|never|without) (?:change|changing|touch|touching|alter|altering)\b.*|"
                    r"nothing else\b.*|(?:the )?same (?!background\b)[\w ]+|(?:keep|leave) (?:everything|all|the rest)\b.*|(?:everything|all the rest|the rest)(?: else)? (?:stays?|as (?:it|they))\b.*)$")
# What is not wanted may only be something of the background: "no handle" and "no text on the mug" change the thing.
_NOT = re.compile(r"(?:please )?(?:(?:but|and|with|i (?:want|need)|there (?:should|must|shall) be) )*(?:no|not|without|never|zero)(?: any)? "
                  rf"(?:(?:any|more|other|the|a|an|harsh|hard|soft|dark|ugly|visible|distracting|{'|'.join(COLOURS)}|or|and|nor|no|not|{_MOD}|"
                  r"shadows?|reflections?|textures?|patterns?|gradients?|vignettes?|noise|clutter|props?|decorations?|objects?|things?|items?|distractions?|people|person|persons|"
                  r"anybody|anyone|anything|else|tables?|walls?|windows?|floors?|rooms?|furniture|surface|scene|scenery|horizon|corners?|lines?|borders?|frames?|stains?|"
                  r"in the background|behind|around|at all|please|it|him|her|them)\b ?)+$")
_MUST_NOT = re.compile(rf"(?:please )?(?:but |and )*{_THING} ?(?:(?:must|should|shall) not|mustnt|shouldnt) (?:be )?(?:chang|touch|alter)\w*\b.*$")
_FOR = re.compile(r"(?:just )?(?:like|as|for|so) .*\b(?:paper|snow|shops?|stores?|catalog(?:ue)?s?|canva|amazon|etsy|ebay|website|online|product|passport|id|listing|logo|poster)\b.*$")
_FOR_END = re.compile(r" (?:just )?(?:like|as|for) (?=.*\b(?:paper|snow|shops?|stores?|catalog(?:ue)?s?|canva|amazon|etsy|ebay|website|online|product|passport|id|listing|logo|poster)\b).*$")
_POLITE = re.compile(rf"(?:\s*\b(?:{_AROUND})\b)*\s*$")
# The wish itself.
_GONE = re.compile(rf"(?:{_THING} (?:with|has) )?(?:\b{_AROUND}\b )*(?:(?:remove|delete|erase|take|cut|clear|crop|drop|hide|get|strip|lose|no|without|removed?)(?: away| out| off| rid of)?) "
                   rf"(?:(?:the|any|all|a|my|its|this|whole|entire|of|old) )*{_BACK}(?: (?:away|out|off|completely|entirely|please|from|of|behind|around|the|this|my|photo|picture|image|it|him|her|them|now|thanks|thank|you))*$|"
                   rf"(?:\b(?:{_AROUND}|{_MOD})\b )*(?:transparent|see ?through|invisible|empty) {_BACK}(?: \b{_AROUND}\b)*$|"
                   rf"(?:\b{_AROUND}\b )*{_BACK} (?:\b(?:{_AROUND}|{_MOD})\b )*(?:transparent|see ?through|invisible|removed|gone|away|off)(?: \b{_AROUND}\b)*$")
_CUT = re.compile(rf"(?:please )?(?:(?:can|could) you )?(?:just |only )*(?:cut|clip) (?P<one>{_THING}) ?out(?: (?:exactly|please|cleanly|neatly|for me|now))*$|"
                  rf"(?:please )?(?:(?:can|could) you )?(?:just |only )*(?:cut ?out|isolate|extract) (?P<two>{_THING})(?: ?(?:exactly|please|cleanly|neatly|for me|now))*$|"
                  r"(?:please )?(?:cut ?out|cut it out)$")
_WORDS = re.compile(rf"(?:\s*\b(?:{_AROUND}|{_MOD}|{_COLOUR}|{_BACK})\b)+\s*$")  # "make the background plain white"
# "make everything else white", "everything around the mug white", "everything white except the mug".
_REST = re.compile(rf"(?:\b{_AROUND}\b )*?everything (?:else |around (?P<around>{_THING}) ?|but (?P<but>{_THING}) ?)(?:(?:{_AROUND}|{_MOD}) )*(?P<one>(?:{'|'.join((*_LIGHTER, *_DARKER))}) )?(?P<colour>{_COLOUR})$|"
                   rf"(?:\b{_AROUND}\b )*?everything (?:(?:{_AROUND}|{_MOD}) )*(?P<two>(?:{'|'.join((*_LIGHTER, *_DARKER))}) )?(?P<other>{_COLOUR}) (?:except|excluding|besides|apart from|other than|but)(?: for)? (?P<except>{_THINGS})(?: ?(?:{POLITE}|you|now|for me))*$")
_CLEAR = re.compile(rf"(?:\b{_AROUND}\b )*(?:transparent|see ?through)(?: \b{_AROUND}\b)*$")  # "make it transparent"
_ALONE = re.compile(rf"(?:(?:just|only|simply) )?(?:the )?(?P<bare>(?:(?:{_COLOUR}) )?(?!(?:{_AROUND}|{_MOD}|{_COLOUR}|{_BACK}|text|letters?|lettering|words?|writing)\b)[\w-]+) on (?=(?:(?:a|{_MOD}) )*{_COLOUR}(?: {_BACK})?$)")
# The color that is there now: "from gray to white", "replace the gray background with white".
_FROM = re.compile(rf"(\b(?:change|turn|convert|make|switch|swap|paint|color)\b.*\b{_BACK}) from (?:(?:{_MOD}|{_COLOUR}) )+(?=(?:in)?to\b)")
_WAS = re.compile(rf"(\b(?:change|turn|convert|make|switch|swap|replace|paint|color)) (?:(?:the|this|my) )?(?:(?:{_MOD}|{_COLOUR}|old|ugly|current|original) )+(?={_BACK} (?:(?:in)?to|with|by|from)\b)")
_BEHIND = re.compile(rf" (?:behind|around) (?P<thing>{_THING})$")
# "Make the dress red on a white background" is two wishes. Edit's, for the button here would leave the first one out.
_DOES_MORE = re.compile(rf"(?:\b{_AROUND}\b )*?(?:make|turn|change|paint|color|colou?red) (?!it |him |her on |them |me |us )(?!(?:a |an |my )?(?:photo|picture|image)s? )")
_ON = re.compile(rf"(?:\b{_AROUND}\b )*?(?:\b(?:put|place|set|show|have|cut|leave|stand|get|photograph)\b )?(?:out )?(?P<thing>{_THING})? ?(?:out |alone |only |just |by itself |itself |standing |sitting |isolated |is |are |and put it )*"
                 rf"\b(?P<how>on|onto|against|in front of|with) (?P<rest>(?:(?:a|an|the|{_MOD}|{_COLOUR}|and) )*(?:{_COLOUR}|{_BACK}|{_PLAIN}|transparent {_BACK})(?: (?:{_BACK}|{_COLOUR}|please|now|instead|thanks|thank|you|only))*)$")


def _shade(words: list[str]) -> tuple[str, str] | None:
    """(the color, its name) that ``words`` name, or None for none. Raises ValueError for two."""
    named = [word for word in words if word in COLOURS]
    if len(set(named)) > 1:
        raise ValueError("two colors")
    if not named:
        return None
    name, before = named[0], words[words.index(named[0]) - 1] if words.index(named[0]) else ""
    colour = COLOURS[name]
    if before in _LIGHTER + _DARKER and name not in ("white", "black"):
        light = before in _LIGHTER
        parts = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
        colour = "#" + "".join(f"{round(n + (255 - n) * 0.55) if light else round(n * 0.5):02x}" for n in parts)
        name = f"{'light' if light else 'dark'} {name}"
    return colour, _NAMES.get(name, name)


def shade(name: list[str]) -> str:
    """The color ("#ffffff") of a background called ``name``, in words: "light", "blue", "background"."""
    return (_shade(name) or (WHITE,))[0]


@lru_cache(maxsize=32)
def wish(words: str, behind: bool | None = None) -> Wish | None:
    """What ``words`` want behind the thing, or None for every other wish. ``behind``: the picture around something is what is selected,
    so "pure white" alone is about it, too. False: a thing is, and "make it transparent" may mean that; None: nobody knows."""
    text = re.sub("['\u2019]", "", str(words or "").casefold())
    if not text.strip() or len(text) > 240:
        return None
    text = re.sub(r"\bback[ -](?=ground|drop)", "back", text).replace("grey", "gray").replace("coloured", "colored").replace("colour", "color")
    text = re.sub(r"\boff[ -]white\b", "offwhite", re.sub(r"\bbg\b", "background", text))
    text = re.sub(r"\beverything ([\w ]+?) but (?=the |my |this )", r"everything \1 except ", text)
    text = _FROM.sub(r"\1 ", _WAS.sub(r"\1 the ", text))
    parts = [" ".join(re.sub(r"[^\w -]+", " ", part).replace(" - ", " ").split()) for part in re.split(r"[,.;!?\n]+| but | while ", text)]
    parts = [part for whole in parts for part in _split(whole) if part]
    asked, gone, colour, thing, loose, shadow = False, False, None, "", False, False
    try:
        for part in parts:
            if (look := _ITS_LOOK.fullmatch(part)) is not None:
                shadow = shadow or bool(look["shadow"])
            elif (kept := _KEEP.fullmatch(part)) is not None:
                named = _named(kept)
                if _SHADOW.search(named):
                    shadow = True
                elif not kept["too"] and not _NO_THING.search(named):
                    thing = thing or named
            elif (_STAYS.fullmatch(part) or _MUST_NOT.fullmatch(part) or _NOT.fullmatch(part) or _FOR.fullmatch(part)
                  or _POLITE.fullmatch(part)):
                continue
            elif _GONE.fullmatch(part) or (found := _CUT.fullmatch(part)) is not None:
                asked = gone = True
                thing = thing or ("" if _GONE.fullmatch(part) else _named(found))
            elif _CLEAR.fullmatch(part):
                gone, loose = True, True
            elif (found := _REST.fullmatch(part)) is not None:
                named, tone = (found["around"] or found["but"] or found["except"] or "").split(), (found["one"] or found["two"] or "").split()
                while found["except"] is None and named and named[-1] in (*_LIGHTER, *_DARKER, "plain", "pure"):
                    tone.insert(0, named.pop())  # "everything around the mug light blue"
                shade = _shade([*tone, found["colour"] or found["other"]])
                asked, thing = True, thing or _name(" ".join(named))
                if colour is not None and shade != colour:
                    return None
                colour = shade
            else:
                part = _FOR_END.sub("", part)
                if (alone := _ALONE.match(part)) is not None:  # "mug on white"
                    part = f"the {alone['bare']} on {part[alone.end():]}"
                if (after := _BEHIND.search(part)) is not None:
                    thing, part = thing or _named(after), part[:after.start()]
                about = re.search(rf"\b{_BACK}\b", part) is not None
                if _WORDS.fullmatch(part):
                    shade = _shade(part.split())
                    if about and shade is None and re.search(rf"\b(?:{_PLAIN})\b", part):
                        shade = WHITE, "white"  # "a plain background"
                    if shade is None:
                        return None
                    asked, loose = asked or about, loose or not about
                elif (found := _ON.fullmatch(part)) is not None and (about or (found["thing"] and found["how"] != "with")):
                    shade = _shade(found["rest"].split())  # "put the white mug on a blue background"
                    named = (found["thing"] or "").split()
                    if named and (_DOES_MORE.match(part) or (len(named) > 2 and _coloured(named[-1]))):
                        return None
                    if "transparent" in part:
                        gone = True
                    elif shade is None and not re.search(rf"\b{_PLAIN} {_BACK}\b", part):
                        return None
                    shade = shade or (None if gone else (WHITE, "white"))
                    asked, thing = True, thing or _named(found)
                else:
                    return None
                if shade is not None and colour is not None and shade != colour:
                    return None
                colour = colour or shade
    except ValueError:
        return None
    if not (asked or (behind and loose) or (gone and loose and behind is not False)) or not (gone or colour):
        return None  # "make it white" may mean the thing
    return Wish(*(colour or ("", "")), thing, shadow)


def _split(part: str) -> list[str]:
    """A part of the wish in two where "and" begins another one: "remove the background and make it white"."""
    return re.split(r" and (?=(?:please |then |just )?(?:keep|leave|make|put|place|set|turn|change|replace|fill|remove|cut|dont|do not|without|no|nothing|the rest|everything|paint|color|let|it|same)\b)| (?=(?<!\bdo )(?<!\bdoes )(?<!\bshould )(?<!\bmust )(?<!\bshall )(?<!\bis )(?<!\bbe )not (?!only|just|too|so|change|touch|alter))| (?=(?:without|with no) (?!(?:a |any |the )?back))", part)


def _named(found) -> str:
    """The thing a part of the wish names, "" for "it" and for the photo itself."""
    return _name(next((value for key, value in found.groupdict().items() if value and key not in ("too", "how", "rest")), ""))


def _name(words: str) -> str:
    name = " ".join(words.split())
    first, _space, rest = name.partition(" ")
    if not rest or re.search(rf"\b(?:{_BACK}|photo|picture|image|rest|object|thing|subject|product|item|main)\b", rest):
        return ""
    return f"{'the' if first in ('this', 'that') else first} {rest}"


# What Edit says of it, and its button ----------------------------------------------------------------------------------------------

LINE = "Roodini can cut out {what} exactly, {on}."
IN_FRONT, SELECTED = "what stands in front", "what is selected"
NO_SHADOW = " The shadow goes with the background."
ANEW = " Edit would paint a new place instead."  # with the models that paint what is described


def line(found: Wish, *, anew: bool, selected: str = "") -> str:
    """What the Edit card says of the wish. ``selected``: what is cut out is what is selected now, and not what the words name."""
    return (LINE.format(what=selected or found.thing or IN_FRONT, on=f"on plain {found.name}" if found.colour else "with nothing behind")
            + (NO_SHADOW if found.shadow else "") + (ANEW if anew else ""))


_SURROUNDINGS = re.compile(r"(?:(?:the|a|whole|entire) )*(?:[\w-]+ )?(?:walls?|sky|floor|ground|curtains?|room|scenery|landscape)(?: (?:behind|around|of|in)\b.*)?", re.IGNORECASE)


def behind_all(words: str, searched: str, shape: bool | None) -> bool:
    """Whether ``words`` are about the background, and that is what is selected, as a thing of its own: by what Select has ``searched`` for
    ("the wall"), or by its ``shape`` (sides.shape_of)."""
    return re.search(r"\b(?:back[ -]?(?:ground|drop)|bg)\b", words, re.IGNORECASE) is not None and (shape is True or _SURROUNDINGS.fullmatch(searched.strip()) is not None)


def same(thing: str, other: str) -> bool:
    """Whether "the mug" and "the brown mug" can be one thing. True where one of them has no name."""
    one, two = (set(name.casefold().split()) - {"the", "my", "his", "her", "our", "a", "an", "and", "these", "those", "it"} for name in (thing, other))
    return not one or not two or bool(one & two)


def button(found: Wish) -> str:
    return f"Put it on {found.name}" if found.colour else "Cut it out"
