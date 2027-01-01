# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What somebody does not want, taken out of the words for a model that paints what it reads. No Tk here, and nothing is asked of anybody.

"A green meadow instead of the fence and the gravel" made a new fence three times, and "no gray" made gray: a model that paints from a
description knows "fence" and "gray", and neither "instead" nor "no". So ``split`` takes such parts out of the wish and gives them back
by themselves. The model gets them as what must not be there (its negative words), where it reads such words, and the note under the
results says so (Service._describe). Models that follow an instruction get the sentence as it is.

What is to stay as it is ("keep the mug exactly as it is") is taken out as well, and not forbidden: it lies outside the marked area,
and a model that reads "mug" paints another one. A wish with letters to be written is left alone.

Only what is surely the unwanted thing comes out: a short name right after "no" or "instead of". A verb, a place or a time ends it and
stays with the wish ("a street without cars at night" is a street at night), and where a sentence can be read in two ways ("a woman
with no makeup and long hair") the model gets it as it was written, as before there was this module."""

from __future__ import annotations

import re
from functools import lru_cache
from itertools import pairwise
from typing import NamedTuple

from roodini.workflow import MOSS_ANYPAINT_TEMPLATE, SDXL_EDIT_TEMPLATES

from .added import _coloured

# The templates of the models that paint what the words describe. Told what to do ("make the coat blue") they paint a coat, some blue, and
# whatever else the words name. The others follow an instruction.
DESCRIBED = ("sd15_inpaint", "sdxl_fooocus", "flux_fill", *SDXL_EDIT_TEMPLATES, MOSS_ANYPAINT_TEMPLATE)


class Parts(NamedTuple):
    """A wish in two: what shall be there ("" where it says only what shall not), and what shall not."""

    words: str
    unwanted: tuple[str, ...] = ()


# What people are polite with. It is no part of any wish (``photocraft_itself`` and ``plain_background`` read it, too).
POLITE = "please|pls|plz|thanks|thank|thx|kindly|hi|hey|hello|ok|okay|sorry"
_LETTERS = re.compile(r"[\"\u201c\u201d]|\b(?:text|lettering|letters|caption|headline|title|says|saying|reads|spell\w*|writ\w+|slogan)\b", re.IGNORECASE)
_NAMELESS = {"it", "he", "she", "they", "this", "that", "there", "i", "we", "you", "him", "her", "them", "me", "us"}
_WHO = r"(?:it|he|she|they|this|that|there|i|we|you|(?:the|his|her|my|our) [\w-]+)"
_HOW = r"(?:should|shall|must|may|might|can|could|would|will|do|does|is|are)"
_VERBS = r"(?:be|have|look like|look|show|contain|want|need|like|see|get|add|paint|put|draw|make|include|use|give|let|wear|wearing|hold|holding)"
_STAY = r"(?:chang|touch|alter|mov|modify|los|crop|cut|remov|delet|cover|hid|damag|destroy|forget|affect)\w*"
_SO = r"(?:(?:and|but|so|while|please|also|then|just) )*"
# In this order: the first that is found nearest to the beginning is taken. The second word says how an "and" is read after it (_unwanted).
_MARKS = (
    ("stay", re.compile(rf"\b{_SO}(?:do not|dont|don't|never|without) {_STAY}\b", re.IGNORECASE)),
    ("stay", re.compile(rf"\b{_SO}{_WHO} (?:(?:should|must|shall|may) not|(?:should|must)n'?t) (?:be )?{_STAY}\b", re.IGNORECASE)),
    ("verb", re.compile(rf"\b{_SO}{_WHO}(?: really| also)? (?:{_HOW}(?: not| never)|(?:should|must|could|would|do|does|is|are)n'?t|cannot|can't)(?: {_VERBS})+ ", re.IGNORECASE)),
    ("verb", re.compile(rf"\b{_SO}(?:do not|dont|don't|never)(?: {_VERBS})+ ", re.IGNORECASE)),
    ("no", re.compile(r"(?:\b(?:and|but|or|with|has|have|having|there (?:is|are|should be|must be|shall be)) )*\b(?:no|without(?: any)?|free of) "
                      r"(?!(?:longer|matter|doubt|idea|problem|entry|parking|smoking|end|fail|need|way)\b|\d)", re.IGNORECASE)),
    ("instead", re.compile(r"(?:\b(?:and|but) )?\b(?:instead of|rather than|in place of) ", re.IGNORECASE)),
    ("no", re.compile(r"(?:\b(?:and|but) )?(?<!why )\bnot (?!only\b|just\b|yet\b|far\b|sure\b)(?:(?:wearing|holding|having|carrying|showing) )?", re.IGNORECASE)),
    ("remove", re.compile(rf"\b{_SO}(?:remove|delete|erase|take away|take out|get rid of) ", re.IGNORECASE)),
)
# "a dog that is not on a leash", "a man who can not swim": that says how something is, and names nothing.
_HOW_IT_IS = re.compile(r"(?:\b(?:is|are|was|were|be|am|do|does|did|can|could|should|shall|must|may|might|will|would|has|have|had|that|who|which|to)|'s|'re) $", re.IGNORECASE)
_SWAP = re.compile(rf"\b{_SO}(?:replace|swap|substitute) (?P<all>[^,.;!?]+)", re.IGNORECASE)
_AWAY = re.compile(rf"\b{_SO}take (?P<old>(?:(?! and |[,.;!?]).)+?) (?:away|out)(?=$|[,.;!?]| and\b| please\b| of\b)(?: of (?:the |this |my )?(?:photo|picture|image|scene)\b)?", re.IGNORECASE)


def _set(words: str) -> frozenset[str]:
    return frozenset(words.split())


_ONE = "a|an|some|lots|many|several|two|three|another"  # what begins something new
_THESE = "the|his|her|its|my|our|your|their|this|that|these|those"
_DETERMINERS = set(f"{_THESE}|a|an|some|two|three|another|it|him|them|all".split("|"))
_BEFORE = _set("any all other more additional extra such no to be too so very new old visible like it him them me us") | set(f"{_ONE}|{_THESE}".split("|"))
_PLACES = _set("in on at behind near around from to for beside next under over above below between along against inside outside before after during across through beyond by "
              "into onto of as")
# What begins another part of the wish.
_ON_IT_GOES = _set("and but while with so because then just only except than when where if or nor "
                  "it he she they we i you there let make put add paint show give have has want wants would like need use draw see set place keep leave turn change should shall must "
                  "will can could is are was were be do does dont don't please instead")
_WHICH = {"that", "which", "who", "whose"}
_LAST = _set("anymore anywhere please thanks visible left either there here now today")
_THINGS_IN_ING = _set("building clothing painting ceiling lightning ring string king wing evening morning railing awning thing spring earring lighting wedding swing covering writing "
                     "drawing wiring piping bedding packaging scaffolding sling sibling duckling")
_SIGN = {"sign", "sticker", "label", "zone", "symbol"}
# Verbs behind "and" in "remove the stains and clean the wall". The second ones are things as well: "the car and plant a tree", "the chair and plant".
_DOES = _set("clean smooth open close brighten darken lighten sharpen straighten repair fix restore replace change turn fill cover extend build polish wash dry whiten soften blur "
             "recolor recolour hang install remove delete erase bring move")
_DOES_OR_IS = _set("plant light park iron dress tie paint color colour grow lay stand mount wrap cut trim comb style")
_COLOURS = {"red", "blue", "green", "yellow", "orange", "pink", "purple", "violet", "brown", "black", "white", "gray", "grey", "beige", "golden", "silver", "light", "dark",
            "bright", "pale", "colorful", "colourful"}
_COLOUR = "|".join(sorted(_COLOURS))
# "A red instead of a blue car": a red what?
_ONLY_A_COLOUR = re.compile(rf"(?:^|\b(?:{_ONE}|{_THESE}) )(?:{_COLOUR})[ ,;]*$", re.IGNORECASE)
_A_COLOURED = re.compile(rf"(?:(?:{_ONE}|{_THESE}) )?(?:{_COLOUR}) (?!(?:and|or|but|please)\b)[\w'-]", re.IGNORECASE)
# What stays as it is: a whole part of the wish that says so. "Leave the window open", "keep it dark" and "keep a small lamp" say how something is to be.
_EXCEPT = re.compile(r"\b(?:except|excluding|besides|apart from|other than)\b", re.IGNORECASE)
_AS_IT_IS = (r"(?:(?:exactly|completely|just|all|totally|entirely) )?(?:as (?:it|he|she|they)(?: is| are|s)?|as is|like (?:it|he|she|they) (?:is|are)|the (?:very )?same|"
             r"the way (?:it|he|she|they) (?:is|are)|unchanged|untouched|unaltered|intact|alone)")
_NAME = rf"(?:(?!(?:{'|'.join(sorted(_PLACES | _ON_IT_GOES | _WHICH))})\b)[\w'-]+)"
_KNOWN = rf"(?:{_THESE}) (?:(?:red|blue|green|yellow|black|white|gray|grey|brown|original|old|wooden|big|small|little|whole) )?{_NAME}"
_REST = r"(?:(?! and | but | while )[^,.;!?])*"  # to the end of that part
_TWO = rf"{_NAME}(?: {_NAME})?"
_MORE = re.compile(rf"(?:(?:, ?(?:(?:{_THESE}) )?{_TWO})*,? (?:or|nor) (?:(?:{_THESE}) )?{_TWO}|(?:, ?(?:{_THESE}) {_TWO})*,? and (?:{_THESE}) {_TWO})?", re.IGNORECASE)  # ", wall, floor or bench"
_END = r"(?=$|[,.;!?]| (?:and|but|while)\b)"
_STAYS = tuple(re.compile(pattern, re.IGNORECASE) for pattern in (
    rf"\b{_SO}(?:keep|leave|preserve) (?:(?! and (?:put|make|add|paint|let)\b)(?:[^,.;!?]|, (?=(?:{_THESE})\b)))+? {_AS_IT_IS}\b{_REST}",
    rf"\b{_SO}(?:keep|leave|preserve) {_KNOWN}(?:(?:, and|,| and) {_KNOWN})*{_END}",
    rf"\b{_SO}(?:(?:{_THESE}|nothing|everything|all) )?[\w'-]+ (?:must|should|shall|has to|have to|needs to|need to) (?:(?:stay|remain|be) {_AS_IT_IS}\b{_REST}|(?:stay|remain){_END})",
    r"(?<=[,.;!?] )(?:exactly )?(?:the )?(?:very )?same [\w-]+(?: [\w-]+)?(?=$|[,.;!?])(?!,? (?:but|in|with|just|only)\b)",
))
_FIRST = re.compile(r"^(?:(?:the|a|an|any|all|this|that|these|those|his|her|its|their|my|our|your|other|more|additional|extra|such|some|no|of|to|be|too|so|very|"
                    r"another|new|old|visible|signs?|kinds?|sorts?|traces?|like|in|on|it|him|them|me|us)\b ?)+", re.IGNORECASE)
_PLACE = re.compile(rf"(?:^| )(?:{'|'.join(sorted(_PLACES - {'of'}))})\b.*$", re.IGNORECASE)
_NOTHING = {"", "one", "thing", "things", "else", "anything", "anything else", "nothing", "everything", "change", "changes", "it", "him", "her", "them", "same", "way", "much", "many",
            "background", "backdrop", "surroundings", "place", "thanks", "looking"}  # what "replace the background with a beach" is not to be without
# Words that alone are no wish: "she should", "make sure there are".
_EMPTY = _NAMELESS | _PLACES | _WHICH | _LAST | _set(
    "just now then also and but or so want wants would like need needs have has having make makes sure let is are am was were be do does should shall must can could will "
    "a an the my his its our with put get give show more only very much lot lots") | set(POLITE.split("|"))
# Why a thing is to go: "it is ugly", "I don't know him". That is no wish.
_TAKES = re.compile(r"\b(?:remove|delete|erase|take|get rid of)\b", re.IGNORECASE)
_REASON = re.compile(r"(?!.*\band (?:put|make|add|paint|show|plant|place|let|use|draw|fill|give)\b)\s*(?:(?:because|since|cause)\b.*|(?:it|he|she|they|that|this)(?:'s|'re)? (?!(?:should|shall|must|may|can|could|needs?|has|have|will|would)\b)[\w'-]+\b.*|"
                     r"(?:i|we) (?:don't|dont|do not|can't|cannot|hate|dislike)\b.*)", re.IGNORECASE)
# "I don't like the sofa, make it green": what is left speaks of the thing that would be gone.
_DISLIKED = re.compile(rf"\b(?:do not|don't|dont|never) (?:want|like|need) (?:{_THESE})\b", re.IGNORECASE)
_OF_IT = re.compile(r"\b(?:make|paint|turn|color|colour|dye|give|let|have|want) (?:it|them)\b(?! (?:a|an|the|look|into|to)\b)", re.IGNORECASE)
# "Hi, a sandy beach. Thank you!": a model that paints what it reads painted somebody who said it.
_GREETING = re.compile(rf"(?:^|(?<=[,.;!?] ))(?:\b(?:{POLITE}|you|very|much|so|a lot|there|for|your|help|in advance)\b ?)+(?:[,.;!?]+ ?|$)", re.IGNORECASE)
_WHOLE = _set("photo picture image scene background backdrop place")  # "the photo should not be dark, a sunny day"


class _Unsure(ValueError):
    """The sentence can be read in two ways."""


@lru_cache(maxsize=32)
def split(wish: str) -> Parts:
    """``wish`` in two. One that says nothing of what is not wanted comes back as it was, and so does one that can be read in two ways."""
    text = " ".join(str(wish or "").replace("\u2019", "'").split())
    if not text or _LETTERS.search(text):
        return Parts(wish)
    text = _GREETING.sub("", text).strip() or text
    text = re.sub(r"\b(?:no[ -]?one|nobody)\b(?: else)?", "no people", text, flags=re.IGNORECASE)
    text = re.sub(r"\bany ?(?:one|body)\b", "people", text, flags=re.IGNORECASE)
    kept, unwanted = [], []
    try:
        for pattern in _STAYS:
            text = pattern.sub(_stays, text)
        for sentence in re.split(r"(?<=[.;!?]) ", text):
            kept.append(_sentence(sentence, unwanted))
        words = _tidy(" ".join(kept))
        if _DISLIKED.search(text) and _OF_IT.search(words):
            raise _Unsure
    except _Unsure:
        return Parts(wish)
    if words == _tidy(" ".join(str(wish).replace("\u2019", "'").split())):
        return Parts(wish)
    names = dict.fromkeys(name for tail in unwanted for name in _names(tail))
    names = tuple(name for name in names if not re.search(rf"\b{re.escape(name)}\b", words, re.IGNORECASE))
    if not any(_says(part) and not (names and _TAKES.search(text) and _REASON.fullmatch(part)) for part in re.split(r"[,.;!?]", words)):
        words = ""
    if (not words and not names) or (names and re.search(r"\bones?\b", words, re.IGNORECASE)):
        return Parts(wish)  # "the red car, I want a blue one": one of what?
    return Parts(words, names)


def _stays(found) -> str:
    """What is to stay as it is, taken out."""
    if _EXCEPT.search(found[0]):
        raise _Unsure  # "keep everything as it is except the sofa"
    return ""


def _says(words: str) -> bool:
    """Whether ``words`` name anything."""
    return any(word.casefold() not in _EMPTY for word in re.findall(r"[\w-]+", words.replace("'s ", " ")))


def _sentence(text: str, unwanted: list[str]) -> str:
    """``text`` without what it says is not wanted, which goes to ``unwanted``."""
    while (found := _SWAP.search(text)) is not None:
        old = re.split(r" with ", found["all"], flags=re.IGNORECASE)
        old = old if len(old) > 1 else re.split(r" (?:by|for) ", found["all"], flags=re.IGNORECASE)
        if len(old) != 2:
            raise _Unsure  # "replace the car with a horse and the tree with a lamp"
        unwanted.append(old[0])
        before = text[:found.start()].rstrip()
        # "Remove the gravel and replace it with grass": the grass begins another part of the wish.
        text = f"{before}{';' if _says(re.split(r'[,.;!?]', before)[-1]) else ''} {old[1]}{text[found.end():]}".lstrip()
    while (found := _AWAY.search(text)) is not None:
        unwanted.append(found["old"])
        text = text[:found.start()] + text[found.end():]
    for _again in range(12):
        found = min(((mark.start(), -mark.end(), kind, mark) for kind, pattern in _MARKS if (mark := pattern.search(text))), default=None)
        if found is None:
            break
        _start, _end, kind, mark = found
        before, rest = text[:mark.start()], text[mark.end():]
        if mark[0].casefold().startswith("not ") and (_HOW_IT_IS.search(before) or (re.match(r"(?:so|too|as|very) ", rest) and before[-2:-1] not in ("", ",", ";"))):
            raise _Unsure  # "make his hair not so long"
        if kind != "stay" and _ONLY_A_COLOUR.search(before) and _A_COLOURED.match(rest):
            raise _Unsure  # "a red instead of a blue car"
        if kind == "verb" and re.search(r"\b(?:make|let|paint) $", mark[0], re.IGNORECASE) and re.match(rf"(?:{_THESE})\b", rest, re.IGNORECASE):
            raise _Unsure  # "don't make the sky too dark"
        if kind == "stay":
            rest = rest[re.match(_REST, rest).end():]
            rest = rest[_MORE.match(rest).end():]
        else:
            without = kind == "remove" or re.search(r"\b(?:without|free of)\b", mark[0], re.IGNORECASE) is not None
            tail, rest = _unwanted(rest, "no" if kind == "verb" else kind, not _says(re.split(r"[,.;!?]", before)[-1]), bare=without, verb=kind == "verb")
            unwanted.extend(tail)
            who = re.search(rf"\b(?:the|his|her|my|our) ([\w-]+)(?: really| also)? {_HOW}", mark[0], re.IGNORECASE) if kind == "verb" else None
            if (who is not None and who[1].casefold() not in _WHOLE and _says(rest) and not re.search(rf"\b{re.escape(who[1])}\b", before + rest, re.IGNORECASE)
                    and all(_coloured(word) for word in " ".join(tail).casefold().split())):
                raise _Unsure  # "the walls should not be white but green"
            if kind == "instead" and not _says(before + rest):
                raise _Unsure  # "instead of the fence green grass"
        text = f"{before}{'' if before[-1:] in ('', ' ') else ' '}{rest}"
    return re.sub(r";(?= )", ",", text)


def _unwanted(text: str, how: str, first: bool, *, bare: bool = False, verb: bool = False) -> tuple[list[str], str]:
    """(the names that ``text`` begins with, what is left of it): it follows "no", "instead of" or "remove" (``how``). ``first``: nothing
    that is wanted stands before it in this part of the sentence, so a place or what somebody does belongs to the unwanted thing. ``bare``:
    a list goes on without "the" ("without people, cars and bikes"). ``verb``: "I don't want" and the like, which may be said of how
    something is ("the sky so dark")."""
    words = [(word[0], word.start(), word.end()) for word in re.finditer(r"[\w'-]+|[^\w\s]", text)]
    names, at = [], 0

    def word(n):
        return words[n][0].casefold() if n < len(words) else ""

    def is_word(n):
        return re.match(r"[\w']", word(n)) is not None

    def does(n):
        """"Clean the wall", "plant a tree", "smooth skin": something to do, and no thing."""
        return is_word(n + 1) and ((word(n + 1) in _DETERMINERS and word(n) not in _BEFORE) or (word(n) in _DOES and word(n + 1) not in _PLACES | _LAST | {"and", "or", "but"}))

    def is_noun(n):
        """"A trash can", "the TV set"; not "cars can" or "the lamp set a vase there"."""
        after = _PLACES - {"for", "to"} | _LAST | {"and", "or", "but", *(_DETERMINERS if word(n) == "can" else ())}
        return word(n) in ("can", "set") and (not is_word(n + 1) or word(n + 1) in after)

    def name(n):
        """(the words before it such as "the", how many words the name has, where it ends) of the name that begins at ``n``."""
        begins = n
        while word(n) in _BEFORE and word(n + 1) not in ("", ",", "."):
            n += 1
        article, starts = word(begins) if word(begins) in f"{_ONE}|{_THESE}".split("|") else "", n
        longest = 4 if article else 2
        while is_word(n) and ((now := word(n)) not in _ON_IT_GOES | _WHICH | _LAST or (n > starts and is_noun(n))):
            if n > starts and now in _DOES | _DOES_OR_IS and is_word(n + 1):
                if word(n + 1) in _DETERMINERS:
                    break  # "instead of the fence plant a hedge"
                if how == "instead":
                    raise _Unsure  # "instead of the fence plant trees"
            if now == "of" and n > starts and word(n + 1):
                n += 2 if word(n + 1) in _BEFORE else 1
                longest += 3
                continue
            if now in _PLACES or now in _BEFORE or (n > starts and now.endswith("ing") and now not in _THINGS_IN_ING):
                break
            n += 1
        count = n - starts
        colour = next((k for k in range(starts + 1, n) if word(k) in _COLOURS and word(k - 1) not in _COLOURS), None)
        if not count or count > longest or colour is not None or word(n - 1) in {"one", "ones"} or (how != "remove" and _SIGN & {word(n - 1), word(n)}):
            raise _Unsure  # "no clouds blue sky", "the no parking sign", "the glass one"
        if verb and count > 1 and article in _THESE.split("|") and _coloured(word(n - 1)):
            raise _Unsure  # "I don't want her hair long"
        return article, count, n

    def ends(n, more=frozenset()):
        return not re.match(r"[\w']", word(n)) or word(n) in _LAST | {"but", "please"} | more

    def listed(n, article):
        """Whether a list goes on behind the comma at ``n``: "fence, gravel or people", "the hose, the bucket and the ladder". None where it
        may, or what is wanted begins there: "no fence, flowers and trees"."""
        same = article if article in _THESE.split("|") else ""
        k, plain, more = n, not article or bool(same), 0  # ``plain``: only bare names have come, "bin", and nothing of how they are

        def last(k):
            """Behind an "and" at ``k``: the last one, with which that part of the wish ends."""
            if word(k + 1) == (same or None) or (how == "remove" and word(k + 1) in _THESE.split("|")):
                return True
            if not plain or word(k + 1) in _ON_IT_GOES | _WHICH | _DETERMINERS or does(k + 1):
                return False
            _found, count, end = name(k + 1)
            return (True if bare else None if more else False) if count <= 2 and ends(end, _PLACES | {"and"} if how == "remove" else {"and"}) and not any(_coloured(word(i)) for i in range(k + 1, end)) else False

        try:
            while word(k) == ",":
                k += 1
                if word(k) in ("or", "nor"):
                    return True
                if word(k) == "and":
                    return last(k)
                begins = k
                found, _count, k = name(k)
                if found != article and (found or not same):
                    return False
                if found != article or not same:
                    if same and not bare:
                        return False
                    plain = plain and not any(_coloured(word(i)) for i in range(begins, k))
                more += 1
            if word(k) in ("or", "nor"):
                return True
            if word(k) == "and":
                return last(k)
            if how != "remove" or not plain or not ends(k):
                return False
            return True if same and all_same(n, same) else None if more > 1 else False  # "the car, the bin, the bench"
        except _Unsure:
            return False

    def all_same(n, same):
        while word(n) == ",":
            if word(n + 1) != same:
                return False
            n = name(n + 1)[2]
        return True

    in_list = False

    while True:
        article, _count, end = name(at)
        names.append(text[words[at][1]:words[end - 1][2]])
        at, link = end, word(end)
        goes_on = link == "," and listed(end, article)
        if goes_on is None:
            raise _Unsure
        if goes_on:
            in_list = True
            at += 1
            link = word(at) if word(at) in ("or", "nor", "and") else ","
            at += link != ","
        elif link in ("or", "nor", "&", "/"):
            at += 1
        elif link == "and" and word(at + 1) not in (_ON_IT_GOES | _WHICH | {"no", "not", "without", "never"}) and not does(at + 1):
            found, count, end = name(at + 1)
            if found in _ONE.split("|"):
                if how == "no" and article in ("a", "an") and count == 1 and ends(end):
                    raise _Unsure  # "without a tie and a jacket"
                if how != "instead" or count > 1 or article not in ("a", "an"):
                    break  # "without a fence and a blue sky"
            elif found:
                if how == "no" and (not article or not ends(end)):
                    raise _Unsure  # "without the cloth and the vase on it"
            elif not (count == 1 if how != "no" else first and count == 1 and ends(end)) and how != "remove" and not in_list:
                raise _Unsure  # "with no makeup and long hair"
            at += 1
        else:
            break
    while True:  # "no people in it at all"
        if (word(at) == "at" and word(at + 1) == "all") or (word(at) in _PLACES and word(at + 1) in _NAMELESS and ends(at + 2, _PLACES | {"and"})):
            at += 2
        elif (word(at) in _LAST and word(at + 1) not in ("is", "are", "should", "must", "shall", "will")) or (word(at) in ("on", "off", "in") and ends(at + 1)):
            at += 1
        else:
            break
    if verb and ((word(at) in ("too", "very", "quite", "really", "this", "that", "as") and _coloured(word(at + 1))) or (word(at) == "too" and is_word(at + 1))
                 or (word(at) == "so" and is_word(at + 1) and word(at + 1) not in _NAMELESS | _DETERMINERS | _ON_IT_GOES | _DOES)
                 or (word(at) == "to" and word(at + 1) in ("be", "look", "have", "get", "become", "seem"))):
        raise _Unsure  # "I don't want the sky so dark", "... the car to be red"
    his = how == "remove" and first and (word(at) in _PLACES or word(at) == "with" or word(at).endswith("ing")) and not re.search(r"\b(?:background|backdrop)$", names[-1], re.IGNORECASE)
    if word(at) in _WHICH or his or (first and (word(at) in _PLACES or word(at).endswith("ing"))):
        which = word(at) in _WHICH
        at += 1
        at += his and word(at) in ("a", "an")  # "the man with a red hat"
        while (now := word(at)) and re.match(r"[\w']", now) and now not in ("and", "but", "while", "just", "only", "please", "a", "an") and (which or now not in _ON_IT_GOES):
            at += 1
        if his and word(at) == "and" and word(at + 1) not in _ON_IT_GOES and not (does(at + 1) and word(at + 1) not in _DETERMINERS):
            raise _Unsure  # "the boy in the blue shirt and red cap"
    return names, text[words[at][1]:] if at < len(words) else ""


def _names(tail: str) -> list[str]:
    """The things that ``tail`` names, without what stands around them."""
    names = []
    for part in re.split(r"\s*(?:[,/&]|\band\b|\bor\b|\bnor\b)\s*", tail, flags=re.IGNORECASE):
        name = _PLACE.sub("", _FIRST.sub("", part.strip(" .;!?"))).strip(" -'")
        name = _FIRST.sub("", name).strip()
        if name.casefold() not in _NOTHING:
            names.append(name)
    return names


def _tidy(text: str) -> str:
    """Without the commas and the "and" that are left where something was taken out."""
    text = " ".join(text.split())
    before = None
    while text != before:
        before = text
        text = re.sub(r"\s+([,.;!?])", r"\1", text)
        text = re.sub(r"([,;])(?=\s*[,.;!?])", "", text)
        text = re.sub(r"([.!?])(?:\s*[.!?,;])+", r"\1", text)
        text = re.sub(r"\b(?:and|but|with|so|while|or|please|then|also)(?=\s*(?:[,.;!?]|$))", "", text, flags=re.IGNORECASE)
        text = re.sub(r"(?:^|(?<=[.;!?] ))(?:[,;.!?]\s*|(?:and|but|so|or|then|instead)\b\s*)", "", text, flags=re.IGNORECASE)
        text = " ".join(re.sub(r"\b(?:and|but) (?=with\b)", "", text, flags=re.IGNORECASE).split())
    return text.strip(" ,;")


# "Put Biscuit in a green meadow", "let him sit on a beach", "change the background to a beach".
_PUT = re.compile(r"^(?:(?:please|now|can you|could you|i want you to|just) )*(?:put|place|set|show|let|have|move|take|bring|give|see|make) (?P<who>[\w'-]+(?: [\w'-]+){0,6}?) "
                  r"(?:(?:sit|stand|lie|lay|be|run|play|walk|appear|swim|sleep)(?:s|t?ting|ing|ning)? )?"
                  r"(?P<how>in front of|in|on|at|into|onto|to|by|near|against|before|under|inside) (?=\w)", re.IGNORECASE)
# The same said without a verb, as the box asks for it ("What shall be there instead?"): "the dog in a green meadow".
_THERE = re.compile(r"^(?P<who>[\w'-]+(?: [\w'-]+){0,6}?) (?:(?:is|are) )?(?:(?:sitting|standing|lying|running|playing|walking|swimming|sleeping|sits|stands|lies) )?"
                    r"(?P<how>in front of|in|on|at|by|near|against|under|inside) (?=\w)", re.IGNORECASE)
_CLOTHES = (r"(?:dress|shirt|t-?shirt|blouse|suit|tuxedo|hat|cap|helmet|jacket|coat|vest|jeans|pants|trousers|shorts|skirt|sweater|hoodie|uniform|costume|gown|robe|kimono|armor|"
            r"swimsuit|bikini|scarf|tie|shoes|boots|glasses|sunglasses|pajamas)")
_WEARS = re.compile(rf"(?:(?:{_THESE}|a|an) )?(?:(?:[\w-]+ ){{0,3}}?{_CLOTHES}|{_COLOUR})(?: (?:in front of|in|on|at|into|onto|to|by|near|against|before|under|inside) (?=\w)|(?P<all>[.!]?)$)", re.IGNORECASE)
_TURN = re.compile(r"^(?:(?:please|now|can you|could you|just|i want) )*(?:(?:make|change|turn|set|convert) )?(?:the |his |her |its |my )?(?:whole )?(?:background|backdrop|surroundings|place)"
                   r"(?: (?:should be|shall be|must be|to be|is|into|to|look like|with|as|of))* (?=\w)", re.IGNORECASE)
# Who may be meant where the pick has no name for what it left out ("it", after PhotoCraft's own Inverse).
_HE = _set("man men boy boys guy guys son sons husband brother brothers boyfriend uncle nephew groom father dad daddy grandpa grandfather granddad")
_SHE = _set("woman women girl girls lady ladies daughter daughters wife sister sisters girlfriend aunt niece bride mother mom mum mommy mummy grandma grandmother granny nana")
_NAMED = _set("father dad daddy grandpa grandfather granddad mother mom mum mommy mummy grandma grandmother granny nana")  # without "my" as well
_PEOPLE = _HE | _SHE | _set("child children kid kids baby babies toddler friend friends couple family person people parents grandparents twins team group cousin cousins siblings partner "
                            "colleagues grandchildren grandkids folks")
# One thing by several names. What the pick calls "the children" are "my kids" for whoever writes.
_ALIKE = (_PEOPLE, _set("dog dogs puppy puppies pup doggy doggie pet pets animal animals"), _set("cat cats kitten kittens kitty pet pets animal animals"),
          _set("horse horses pony ponies foal animal animals"), _set("bird birds parrot pet animal"), _set("rabbit rabbits bunny pet animal"))
_SOMEBODY = frozenset().union(*_ALIKE)


def place(words: str, stays: str = "") -> str:
    """``words`` for the picture around a thing (``stays``, "the dog"): the place alone. The thing is there and stays, and a model that
    reads "Biscuit" or "him" paints somebody. Only that thing's name goes: of "put balloons in the sky" the balloons are the wish. "" is
    never the answer."""
    text = " ".join(str(words or "").split())
    if _LETTERS.search(text):
        return words
    for pattern in (_PUT, _THERE):
        found = pattern.match(text)
        if found is None or not _is_it(found["who"], stays, said=pattern is _PUT):
            continue
        rest = text[found.end():]
        wears = _WEARS.match(rest) if found["how"].casefold() == "in" else None  # "the woman in the red dress on a beach"
        if wears is None:
            return rest
        return words if wears["all"] is not None else rest[wears.end():]
    rest = _TURN.sub("", text, count=1)
    return rest if rest != text and rest else words


def _heads(stays: str) -> set[str]:
    return {thing.split()[-1].casefold() for thing in things(stays) if thing}


def _is_it(who: str, stays: str, said: bool = True) -> bool:
    """Whether ``who`` is what stays: "him", "Biscuit", "my dog", "the kids" where the children do, or by its name, "the big brown dog".
    ``said``: "put" or the like stands before it. Without that a word that begins with a capital may be any ("Balloons in the sky")."""
    heads, whose = _heads(stays), ""
    known, alike = heads or _SOMEBODY, frozenset().union(*(names for names in _ALIKE if names & heads))
    for part in re.split(r"\band\b", who):
        names = re.split(r"\bwith\b", part, flags=re.IGNORECASE)[0].split()
        if not names:
            return False
        lower = [name.casefold() for name in names]
        whose = lower[0] if lower[0] in _THESE.split("|") else whose  # "the bride and groom"
        if len(names) == 1 and lower[0] in _NAMELESS:
            continue
        if said and all(name[:1].isupper() for name in names) and len(names) <= 2:
            continue  # a name of its own
        if set(lower) & (_PLACES | _WHICH) or lower[0] in _ONE.split("|"):
            return False
        if lower[-1] in known and (said or whose or (heads and len(names) == 1)):
            continue
        if whose in ("my", "our") and lower[-1] in _SOMEBODY:
            continue
        if lower[-1] in alike and (whose or lower[-1] in _NAMED) and not any(lower[-1] in one and heads <= other for one, other in ((_HE, _SHE), (_SHE, _HE))):
            continue
        return False
    return True


def names_it(words: str, stays: str) -> bool:
    """Whether ``words`` for the place still name who stays there: a painter that does not see them would paint them once more."""
    heads = _heads(stays)
    alike = frozenset().union(*(names for names in _ALIKE if names & heads)) if heads else _SOMEBODY
    said = [word.casefold() for word in re.findall(r"[\w'-]+", words)]
    if (heads | {"he", "she", "him"}) & set(said) or _NAMED & alike & set(said):
        return True
    if any(one in _THESE.split("|") and two in alike for one, two in pairwise(said)):
        return True
    first = _THERE.match(words)  # "Biscuit in a green meadow", or "Snow on the mountains"
    return first is not None and re.fullmatch(r"[A-Z][\w'-]*[^\Ws]", first["who"]) is not None


def things(name: str) -> tuple[str, ...]:
    """What "the cat and the skateboard" names, as negative words."""
    return tuple(_names(str(name or "")[:120].replace(" with ", " and ")))


# With these the color is what is not wanted: nobody asks for a person without eyes, or a place without a sky.
_ALWAYS = _set("eye eyes teeth tooth hair skin lips face sky water light")


def negative(names, words: str = "", *, alone: bool = False) -> str:
    """``names`` as a model reads them: "container" for "blue container", for the color alone would take the blue out of the sky as well.
    What ``words`` ask for is never among them. ``alone``: nothing else was wished for ("remove the red eyes"), so the color stays."""
    plain = [name if alone or name.split()[-1].casefold() in _ALWAYS else " ".join(part for part in name.split() if part.casefold() not in _COLOURS) or name for name in names]
    return ", ".join(name for name in dict.fromkeys(plain) if name.casefold() not in words.casefold())


NOTE = "Not wanted: {names}."


def note(unwanted) -> str:
    """What the note under the results says."""
    return NOTE.format(names=", ".join(unwanted))
