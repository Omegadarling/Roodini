# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What becomes of the words somebody has written for Edit and Generate, when they change the tool or while a run goes on.

"My words are gone, gotta type again": they had written what they wanted into Generate, got a stranger's cat, and went on to
Edit. So the words go along between the two (``along``), as long as nothing has come of them: once a result is kept they
leave both boxes (canvas_start.used_up).

And while a run goes on its card has a box for the next words. It showed those that were just running: "Is it going to do it
twice?" So that box has words of its own (``Workspace.next_words``), and is empty. The ones that run stay in the tool's box and
are there again when the run has failed, was cancelled or its results are discarded, unless others were written meanwhile
(``settle``)."""

from __future__ import annotations

from difflib import SequenceMatcher

TOOLS = ("generate", "fill")
VERSION = 0.6  # so much alike are two versions of one wish: "sunglasses on the cat" and "sunglasses on the cat, blue ones"


def along(ws, mode: str, *, at_once: bool = False) -> None:
    """``ws`` is on its way to the tool ``mode``: what waits in the box of the other one goes along. Other words that wait
    here stay, unless a button has promised it (``at_once``); an earlier version of the same ones gives way. Whatever gives way is at the
    top of History. Words are brought once: who has emptied the box does not want them."""
    here = getattr(ws, "mode", "")
    if here in TOOLS:
        ws.wrote_in = here
    came = getattr(ws, "wrote_in", "")
    drafts = getattr(ws, "drafts", None)
    if mode not in TOOLS or came not in TOOLS or came == mode or not isinstance(drafts, dict):
        return
    brought = ws.brought = getattr(ws, "brought", None) or {}
    words, there = drafts[came].get(), drafts[mode].get()
    if not words.strip() or words == there or (words == brought.get(mode) and not at_once):
        return
    if there.strip():
        # What has come from there, or an earlier version of what comes now. Everything else is a wish of its own.
        same = there == brought.get(mode) or (there == brought.get(came) and SequenceMatcher(None, there, words).ratio() >= VERSION)
        if not same and not at_once:
            return
        ws.bar.keep_unsent(there, words)
    drafts[mode].set(words)
    brought[mode] = words


def settle(ws) -> None:
    """No run goes on any more: what was written for the next one is in the tool's box now. The words that ran are in History."""
    waiting = getattr(ws, "next_words", None)
    if not isinstance(waiting, dict):
        return
    for mode, box in waiting.items():
        words = box.get()
        if words.strip():
            ws.drafts[mode].set(words)
        if words:
            box.set("")
