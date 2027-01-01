# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Generate with a photo open, and words that ask for a change of it: "put cool sunglasses on the cat" got a stranger's gray cat, while his
own lay open on the screen. The small line about Edit had been overlooked.

So the press asks first (``asks``): **Change my photo** opens Edit with the words, and **Make a new picture** goes on. It is not asked of
words that describe a picture (``order``), of somebody who has chosen New image or New layer themself, or twice of the same words.

English only, as edit_plan. ``order`` rather takes an order for a description than the other way round: then everything is as it was."""

from __future__ import annotations

import re
import time
import tkinter as tk
from typing import Any

from . import canvas_widgets as cw
from . import save_picture, words_along
from .howto import hint
from .scale import px

ASK, MINE, NEW = "Change your photo, or make a new picture?", "Change my photo", "Make a new picture"
REST = 0.5  # seconds after the question has come in which a press is not meant for it: many people double-click everything
READY = 3.0  # seconds that Edit may take to have its models there, before its button has to be pressed by hand

_POLITE = re.compile(r"^(?:(?:please|pls|plz|now|just|hey|hi|ok|okay|and|also|then|roodini|kindly|maybe)\b[ ,]*|(?:can|could|would|will) you (?:please )?|(?:i|we) (?:want|need|would like|d like) (?:you )?to |lets )+")
_MINE = r"(?:the|my|our|his|her|their|its|this|that|these|those)"
_WHO = r"(?:it|him|her|them|everything|everyone|everybody|all)"
_SOME = r"(?:a|an|some|one|two|three|four|five|more|another|any|all)"
# What always changes something that is there. Not "add to cart", "remove before flight".
_ALWAYS = re.compile(r"(?:add|insert|remove|delete|erase|photoshop|edit out)\b(?! (?:to|of|on|off|before|after|at|by|from|in|for|and|or|is|button|sign|key)\b)(?! [\w-]+ (?:sign|button|key|slot|tag)\b) ?[\w']")
# These need a thing that is there already: "make the cat blue", and not "make a poster", "paint a fox" or "change of seasons".
_VERBS = (r"(?:make|turn|change|give|paint|color|colou?r|recolou?r|dye|replace|swap|exchange|cover|dress|fill|fix|repair|clean|move|rotate|flip|tilt|straighten|"
          r"brighten|darken|lighten|sharpen|blur|smooth|crop|zoom|enlarge|shrink|resize|hide|open|close|transform|convert|retouch|restore|clean up|tidy up|decorate|wrap|lift|lower|extend|widen|"
          r"cut|take|get rid of|wash|shave|trim|light up|soften|remake|redo|fade|tint|keep|leave|whiten|put|place|set|stick|attach)")
_ITS = re.compile(rf"{_VERBS} (?:{_WHO}\b|{_MINE} (?!most\b|best\b|world\b|frame\b|\w+est\b)[\w'])")
_US = re.compile(r"(?:put|place|move|make|turn|dress) (?:me|us)\b(?! (?:an?|some|one|two|the)\b)")
_OFF = re.compile(rf"take (?:off|out|away|down) (?:{_MINE}|{_WHO})\b")
# Something new comes onto what is there: "put sunglasses on the cat", "place a vase on my table", "give my dog a hat" (above).
_ONTO = re.compile(rf"(?:put|stick|hang|(?:place|set) {_SOME}) (?!of\b|on\b|in\b)(?:[\w'-]+ ){{1,6}}?(?:on|onto|in|into|over|behind|under|around|beside|between|next to|in front of|to) (?:{_MINE} |{_WHO}\b|me\b|us\b)|"
                   rf"(?:(?:draw|paint) {_SOME}|write) (?:[\w'-]+ ){{1,6}}?(?:on|onto) (?:{_MINE} |{_WHO}\b|me\b|us\b)")
# A picture to be made, whatever it says: "make the cover of a magazine", "change the world, protest poster".
_A_PICTURE = re.compile(r"\b(?:posters?|logos?|icons?|stickers?|banners?|flyers?|illustrations?|advert\w*|postcards?|wallpapers?|covers?|comics?|infographics?|paintings?|drawings?|sketch(?:es)?|"
                        r"portraits?|photographs?|movie still|renders?|watercolou?rs?|cartoons?|clip ?art|t-?shirt design|greeting cards?)\b")
_NEW_ONE = re.compile(rf"make the (?:[\w'-]+ )?{_A_PICTURE.pattern} (?:of|for) an? ")
_MY_PICTURE = re.compile(rf"\b{_MINE} (?:[\w'-]+ )?(?:posters?|logos?|icons?|stickers?|banners?|covers?|paintings?|drawings?|portraits?|photographs?|postcards?|cartoons?)\b")


def order(words: str) -> bool:
    """Whether ``words`` ask for a change of something that is there, and do not describe a picture."""
    said = re.sub(r"['\u2019]", "", " ".join(str(words or "").casefold().split()))
    said = _POLITE.sub("", re.sub(r"[\"“”()]", " ", said)).strip()
    first = re.split(r"[.;!?\n]", said, maxsplit=1)[0]
    if _NEW_ONE.match(first):
        return False
    if any(way.match(first) for way in (_ITS, _US, _OFF)):  # "turn it into a painting", not "change the world, protest poster"
        return not _A_PICTURE.search(first.partition(",")[2])
    return (_A_PICTURE.search(first) is None or _MY_PICTURE.search(first) is not None) and any(way.match(first) for way in (_ALWAYS, _ONTO))


def _applies(ws: Any) -> bool:
    """Whether a photo of their own is in front, and nobody has said themself where the picture goes."""
    doc = ws.bar.watcher.snapshot().get("document") or {}
    return bool(ws.mode == "generate" and doc.get("name") and not getattr(ws, "chosen_target", "") and ws.target == "image"
                and not str(doc["name"]).startswith(save_picture.GENERATED) and not ws.bar.service.layers)


def asks(ws: Any, words: str) -> bool:
    """Generate was pressed: whether the card asks first."""
    words = words.strip()
    if not _applies(ws) or getattr(ws, "_new_picture_for", None) == words or not order(words):
        return False
    ws._photo_asked = words
    ws.last_layout = None
    ws.sync()
    if ws.main is not None:
        ws.main.settle(REST)
    return True


def asked(ws: Any) -> bool:
    """Whether the question stands there now: until other words are written."""
    words = getattr(ws, "_photo_asked", None)
    if words is not None and (not _applies(ws) or ws.drafts["generate"].get().strip() != words):
        words = ws._photo_asked = None
    return words is not None


def new_picture(ws: Any) -> None:
    ws._new_picture_for, ws._photo_asked = getattr(ws, "_photo_asked", None), None
    ws.submit()
    ws.sync()


def change_mine(ws: Any) -> None:
    """Edit, with the words. Where something is selected the run begins, as with a press of its button; else Edit's own line says what
    comes first."""
    ws._photo_asked = None
    words_along.along(ws, "fill", at_once=True)
    if ws.open_tool("fill") and ws.bar.watcher.snapshot().get("selection"):
        _run(ws, ws.drafts["fill"].get(), time.monotonic() + READY)


def _run(ws: Any, words: str, until: float) -> None:
    if not ws.active or ws.mode != "fill" or ws.drafts["fill"].get() != words:
        return
    if ws.bar.go.disabled and time.monotonic() < until:
        ws.bar.root.after(100, _run, ws, words, until)
    else:
        from .canvas_tools import run_from_prompt  # its card shows the question: imported here, not at the top

        run_from_prompt(ws)


def row(card: Any, parent: Any, run: Any, **pack: Any):
    """The question on Generate's card, in place of its button ``run``. Returns its refresh."""
    ws, area = card.ws, cw.frame(parent, **pack)
    wide = tk.Frame(area, bg=area["bg"], height=1)  # as wide as the card is with its button, so that nothing moves under the pointer
    wide.pack(side="top")
    words = cw.label(area, ASK, bold=True)
    mine = cw.button(area, MINE, lambda: change_mine(ws), icon="canvas-wand", tone="go", side="right")
    new = cw.button(area, NEW, lambda: new_picture(ws), side="right")
    for button, about in ((mine, "card.mine"), (new, "card.new")):
        cw.ui.tip(button, hint(about))
    new.lower(mine)  # Tab goes from left to right
    place = run.pack_info()
    where = area.pack_info()
    area.pack_forget()

    def refresh() -> None:
        on = asked(ws)
        if on == bool(area.winfo_manager()):
            return
        if on:
            wide.configure(width=parent.winfo_width() if parent.winfo_width() > 1 else parent.winfo_reqwidth())
            run.pack_forget()
            words.configure(wraplength=max(px(110), min(px(670), ws.width - px(74)) - mine.winfo_reqwidth() - new.winfo_reqwidth() - px(24)), justify="left")
            area.pack(**where)
        else:
            area.pack_forget()
            run.pack(**place)

    return refresh
