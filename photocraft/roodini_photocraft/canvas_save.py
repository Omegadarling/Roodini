# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""After Keep: one line beside the bar that says that the photo's file is as it was and offers **Save a picture…** and **Hold
for original**, and the small card behind the first, which the toolbar has a button of its own for: a name, JPG or PNG, a
folder, and whether the file shall say that AI was used. A cut-out is a step like a Keep and has the same line (``cut``).

The line stays while somebody works on, so it is asked anew at every look whether it is still true (``now``): of the
picture in front, of a Keep that was undone, of a file PhotoCraft has written since, of a picture that was changed after it
was saved (after_keep). Line and card belong to a picture, not to the name of its tab (pictures.Picture): two photos can have
one name, and Ctrl+S gives a photo another one.

The card reads the picture as soon as it is open (Service.read_picture), and writes the file from what it has read
(save_picture): so a press on Save is answered at once, and a PhotoCraft that is busy or has been closed meanwhile costs
neither the file nor the name. A name that was typed is there again when the card is opened once more. The card goes along
with the picture in front, and a Save that was pressed is finished or its failure told, wherever the person is by then."""

from __future__ import annotations

import re
import threading
import time
import tkinter as tk
from pathlib import Path
from types import SimpleNamespace

from . import canvas_say, guide_card, save_picture, ui
from . import canvas_widgets as cw
from .after_keep import Kept, Saved
from .bridge import BridgeError, PictureGone
from .canvas_strip import SETTLE
from .control import ControlError
from .first_lesson import KEPT, is_sample
from .howto import hint
from .look_back import LookBack
from .pick_queue import only_picks
from .pictures import Picture, Pictures
from .save_picture import JPG, LAYERED, NO_BEFORE, PNG, Exists
from .scale import px

TITLE = "Save a picture"
MENU = TITLE + "…"
UNCHANGED = "Your photo file is as it was."
NOT_YET = "The new version is not saved yet."
NO_FILE_YET = "This picture is not saved yet."
SOFT_SPOTS = "Soft spots? Paint over a small one and press Remove it again."
BY_PHOTOCRAFT = "PhotoCraft has saved it in {name}."
UNDONE = "The result you kept was undone."
SAVED = "Saved: {name}"
# PhotoCraft's own question at closing is about the layers. Whoever reads it fears for the photo.
AT_THE_END = "If PhotoCraft asks when you close it, that is about the layers only."
# It names the photo, and its Save sounds like losing that, Don't Save like losing the work. After Flatten Image Save does write into
# the photo (tried with 0.25), so the button that is right in every case is named.
ASKS = "When you close it, PhotoCraft asks once more: you can press Don't Save."
DARK = "Some programs show its see-through parts black: that is normal."
# In its place where PhotoCraft no longer answered, or the picture was closed: the file is what was read when the card opened.
MAYBE_OLDER = "Anything you changed after you opened Save a picture may be missing in it."
READING = "Reading the picture…"
SAVING = "Saving…"
WRITES = "The file is being written."  # why the buttons are off for that moment
SIZE = " · {width} × {height} pixels, full size"  # behind the picture's name
BOTH_SIZE = " · {width} × {height} pixels, side by side"
PICTURE, BOTH = "The picture", "Before and after"  # what goes into the file
WORDS = "Write Before and After on the halves"
WHITE = "A JPG has no see-through parts. They become white."
THERE = "There is a file called {name} already."
ITSELF = "{name} is your photo itself. Replacing it cannot be undone."
REPLACE, OTHER_NAME = "Replace it", "Use another name"
NEEDS_NAME = "Type a name first."
BUSY = "PhotoCraft does not answer just now. Press Save again in a moment."
CLOSED = "The picture was closed."
FAILED = "That did not work. Press Save to try again."
NOT_SAVED = "{name} was not saved. {why}"  # told on a notice, where the card is gone
TOO_LONG, TOO_SOON = "It took too long.", "PhotoCraft was closed before Roodini had read it."
SAY = "Say in the file that AI was used"
NO_AI = "Roodini knows of no AI in this picture, so it says nothing."
SAYS_ALREADY = "Your photo's own file says so already. The new one will, too."
LAYERS = "To go on another day, with all layers: File \u203a Save As in PhotoCraft."
NOTE, WORDS_ON, KIND = "saveNote", "saveWords", "saveKind"  # bar.json: the ticks and the format, as they were left
WIDE = 380  # the card's text, in design pixels
PICKS_END = 20.0  # seconds a pick of Select's may still take before the picture is read
SETTLES = 1.0  # seconds after which it is certain which picture is in front: a Keep from another one has its own there a moment


# the line after a Keep -------------------------------------------------------------------------------------------------


def kept(ws, note="", taken=0) -> bool:
    """A Keep has worked: its line, on whatever tool is open. ``note``: what the Keep had to say (Service.keep). ``taken``: how
    many other results can still be brought back. False for the lesson's sample, which is nobody's photo."""
    service, keep = ws.bar.service, _last_keep(ws)
    who = _of_keep(keep) or _here(ws) or Picture()
    if is_sample({"name": who.name}):
        return False
    actions = ["save", *(["other" if taken == 1 else "others"] if taken else [])]
    if guide_card.tour_is_due(ws):
        actions.append("tour")
    words = note or "Kept."
    if keep is not None and keep.soft and not who.soft_told:
        words, who.soft_told = f"{words} {SOFT_SPOTS}", True
    _put(ws, _of_a_step(who, keep, words, actions, service))
    return True


def _of_a_step(who, keep, words, actions, service) -> dict:
    """The line about what was kept or cut out in the picture ``who``. ``words``: what comes first."""
    told = canvas_say.told(f"{words} {_of_the_file(who, keep)}", level="done", actions=actions, tool=canvas_say.EVERY,
                           serial=service.state.snapshot().get("serial", 0), document=who.name)
    return dict(told, who=who, keep=keep, words=words)


def _of_the_file(who, keep) -> str:
    """What the line says of the photo's file and of the new version."""
    if keep is not None and keep.saved:
        return BY_PHOTOCRAFT.format(name=keep.saved)
    if who.name.startswith(save_picture.GENERATED) or save_picture.stem(who.name) == who.name:
        return NO_FILE_YET
    return NOT_YET if keep is not None and not keep.untouched else f"{UNCHANGED} {NOT_YET}"


def cut(ws, words, key="", more=()) -> bool:
    """A cut-out has worked: the same line as after a Keep, in place of whatever was said of this picture, such as that it was
    saved before. ``words``: what became of the picture, which Select's slim bar says itself. ``key``: the document as it is
    now; as long as nothing else is done to it, the line has Undo too, and ``more``, what can be done next with what was cut out."""
    keep = _last_keep(ws)
    who = _of_keep(keep)
    if who is None or not who.same(_here(ws)) or is_sample({"name": who.name}):
        return False
    before = next((told for told in _lines(ws) if _who(told).same(who)), None)
    # Not Bring back: what was taken out belongs to the photo, and beside the cut-out it would be a scrap on nothing. After an
    # Undo the line before is there again, and offers it.
    tour = [key for key in (before or {}).get("actions", ()) if key == "tour"]
    _put(ws, dict(_of_a_step(who, keep, words, ("save", *more, *tour), ws.bar.service), cut=words, key=key, before=before, scrap=True))
    return True


def _here(ws) -> Picture | None:
    """The picture in front, None where none is open."""
    doc = ws.bar.watcher.snapshot().get("document") or {}
    if not doc.get("name"):
        return None
    known = getattr(ws.bar.service, "pictures", None)
    return (known.of(doc) if isinstance(known, Pictures) else None) or Picture(doc["name"], doc.get("path") or "", doc.get("index"))


def _of_keep(keep) -> Picture | None:
    """The picture something was kept in."""
    return None if keep is None or not keep.name else keep.picture or Picture(keep.name)


def _who(told) -> Picture:
    """The picture a line is about."""
    return told.get("who") or Picture(told["document"])


def _last_keep(ws):
    keep = getattr(ws.bar.service, "last_keep", None)
    return keep if isinstance(keep, Kept) else None


def _put(ws, told):
    """``told`` is the line now: in its own picture, and in the one that was in front when it was said, for whoever has just
    pressed the button there. A line about another picture waits under it, to be seen there again."""
    ws.told = dict(told, said_in=None, said_at=time.monotonic(), under=_without(canvas_say.pictures(ws), _who(told)))
    ws.last_layout = None
    ws.sync()


def _without(told, who):
    """``told`` and the lines under it without the one about the picture ``who``, and without those that belong to one tool."""
    if told is None or told.get("tool") != canvas_say.EVERY:
        return None
    under = _without(told.get("under"), who)
    return under if _who(told).same(who) else dict(told, under=under)


def now(ws, told):
    """``told``, or one of the lines under it, as it is true at this moment; None where there is nothing to say."""
    if told is None:
        return None
    here, who, keep, slim = _here(ws), _who(told), told.get("keep"), ws.mode == "select" and ws.slim()
    mine, shown = who.same(here), None
    if here is not None and time.monotonic() - told["said_at"] < SETTLES:
        told["said_in"] = here
    if here is None:
        shown = _once_closed(told)
    elif mine and (any(told.get(file) is not None and told[file].changed for file in ("file", "whole")) or (keep is not None and keep.undone)):
        back = _brings(ws, told, who)
        if keep is None or told.get("cut"):  # the file is not what one sees any more; or the cut-out is undone
            return _the_one_before(ws, told, who)
        shown = dict(told, text=UNDONE, level="info", actions=back, document=who.name) if back else None
    elif mine or (told.get("said_in") is not None and here.same(told["said_in"])):
        # What was said of the file then may be otherwise by now, and Save As has given the picture another name.
        text = f"{told['words']} {_of_the_file(who, keep)}" if told.get("words") else told["text"]
        shown = dict(told, text=text, document=who.name, actions=(*(key for key in told["actions"] if key not in canvas_say.BRINGS and (key != "soft" or _is_last(ws, told))), *_brings(ws, told, who)))
        if not mine:  # Save a picture… would take the one in front, and what PhotoCraft may ask is about the other
            shown = dict(shown, text=_alone(shown), actions=tuple(key for key in shown["actions"] if key != "save"))
        elif told.get("cut") and slim and not keep.saved:
            shown = dict(shown, text=text.removeprefix(told["cut"]).lstrip())  # its first line says it
        elif told.get("rest"):
            shown = dict(shown, text=f"{_alone(told)} {_rest(told, who)}".rstrip())
        if mine and _looks_back(ws):
            shown = dict(shown, actions=(*shown["actions"], "hold"))
        if mine and told.get("cut") and not slim and _is_last(ws, told):  # Select's slim bar has its own Undo
            shown = dict(shown, actions=(*shown["actions"], "undo"))
    return shown if shown is not None else now(ws, told.get("under"))


def _rest(told, who) -> str:
    """What a line about a saved file says behind its name, as it is now: what to know of PhotoCraft's question at closing, only
    while it is certain that the file shows all of the picture."""
    file, saved = told.get("whole"), who.keep.saved if who.keep is not None else ""
    if file is None or file.changed:  # only before and after, side by side: that is not the picture
        return BY_PHOTOCRAFT.format(name=saved) if saved else NOT_YET
    if not file.sure:
        return ""
    return AT_THE_END if saved else told["rest"]  # PhotoCraft has saved it since, and has nothing to ask


def _is_last(ws, told) -> bool:
    """Whether the cut-out is the last that was done to its picture. A look at the original (look_back) moves the document's key, and
    nothing in the History."""
    seen, history = ws.bar.watcher.snapshot(), told["keep"].history
    return bool(told.get("key")) and (told["key"] == seen.get("documentKey") or (history != () and tuple(seen.get("history") or ()) == history))


def _brings(ws, told, who) -> tuple:
    """Bring back, on a line about the picture ``who``: for as long as Roodini has the results that were taken out there."""
    own, service = tuple(key for key in told["actions"] if key in canvas_say.BRINGS), ws.bar.service
    count = service.aside_count(who) if callable(getattr(service, "aside_count", None)) else None
    if type(count) is not int:
        return own
    if told.get("scrap") or (not count and service.aside_count()):  # those there are belong to another picture
        return ()
    if not count:
        return own
    return own or (("bring",) if service.aside_all() is True else ("other",) if count == 1 else ("others",))


def _the_one_before(ws, told, who):
    """In place of ``told``, which is over: the line there was about the same picture. Without one, that results can still be
    brought back, where that is so."""
    before, under = told.get("before"), told.get("under")
    found = now(ws, dict(before, under=under) if before else under)
    back = _brings(ws, dict(told, scrap=False), who) if found is None else ()
    words = ws.bar.service.aside_words() if back else ""
    return dict(told, text=words, level="info", actions=back, document=who.name) if isinstance(words, str) and words else found


def _looks_back(ws) -> bool:
    """Whether the picture in front can show how it was before Roodini's changes (look_back)."""
    look = getattr(ws.bar.service, "look_back", None)
    return isinstance(look, LookBack) and look.possible()


def _alone(told) -> str:
    """The words of a line without what only concerns whoever has that picture in front of them."""
    return told["text"].removesuffix(told.get("rest", "")).rstrip()


def _lines(ws):
    """The lines there are about pictures, the newest first."""
    told, found = canvas_say.pictures(ws), []
    while told is not None and told.get("tool") == canvas_say.EVERY:
        found.append(told)
        told = told.get("under")
    return found


def close(ws) -> None:
    """The × of the line that shows. One about another picture stays, for when that is in front."""
    told = canvas_say.pictures(ws)
    shown = now(ws, told)
    if shown is not None:
        setattr(ws, "about" if getattr(ws, "about", None) else "told", _without(told, _who(shown)))


def _once_closed(told):
    """What is left of a line about a picture when no picture is open any more: where the new file is, if there is one."""
    if "folder" not in told["actions"]:
        return None
    return dict(told, text=_alone(told), actions=tuple(key for key in told["actions"] if key in ("folder", "next")))


def was_kept(service) -> bool:
    """Whether the results that have just gone from their card were kept, and not undone or closed."""
    return service.state.snapshot().get("ended") in KEPT


# the card ----------------------------------------------------------------------------------------------------------------


def open_card(ws) -> None:
    """Save a picture…: the button on the toolbar, on the line, and in the right-click menu. Neither a pick nor a quick command of
    Roodini's own stands in the way: the picture is read once they are done."""
    service = ws.bar.service
    if only_picks(ws):
        service = SimpleNamespace(busy=lambda: False, layers=service.layers)
    why = cw.blocked(service, ws.bar.watcher.snapshot(), ws.pending and not ws._quick)
    if why:
        ws.notice(why)
    else:
        ws.panel("save")
        _into_the_name(ws, getattr(ws.side, "save", None))


def _into_the_name(ws, made, tries=20) -> None:
    """The cursor blinks in the name, so one sees that Enter will save. PhotoCraft has the keyboard again afterwards. After a press on the
    line the card gets its place a moment later than after one on the toolbar: Enter went to PhotoCraft then."""
    if made is None or made.closed or ws.side is not made.card:
        return
    if ws.side.point is None:
        if tries:
            ws.bar.root.after(30, _into_the_name, ws, made, tries - 1)
        return
    made.field.focus_force()
    made._mark_name()
    made.came = time.monotonic()


def show_folder(ws) -> None:
    """Show in folder, on the line that says what was saved: that very file."""
    path = (now(ws, canvas_say.pictures(ws)) or {}).get("path")
    try:
        if path is None or not Path(path).parent.is_dir():
            raise OSError
        save_picture.show(path)
    except OSError:
        ws.notice("That folder is not there any more.")


class _Save:
    def __init__(self, card):
        self.card, self.ws, self.bar = card, card.ws, card.bar
        self.service = card.bar.service
        self.closed = False
        self.writes = False  # the thread makes the file
        self.lost = NOT_SAVED.format(name="Your picture", why=TOO_LONG)  # what is said when Roodini ends without the file (Bar.run)
        self.came = time.monotonic()  # when it has come with the cursor in the name
        self.turn = 0  # goes up with every picture the card turns to: an answer about the one before counts for nothing
        self._about(_here(self.ws))
        self._build()
        card.cleanup = self.cleanup
        self._load()

    def _about(self, who):
        """The card is about the picture ``who`` from now on, which is in front."""
        self.turn += 1
        self.who = self.front = who
        self.picture = who.name if who is not None else save_picture.UNNAMED
        self.ready = None  # save_picture.Ready, once the picture is read
        self.folder = None  # where to, once it is known
        self.names = {}  # the name Roodini proposes, for the picture alone and for before and after
        self.saved = self.touched = False
        self.working = ""  # what the thread is at (READING, SAVING), "" while it is at nothing
        self.asked = False  # Save was pressed before the picture was read
        draft = getattr(self.ws, "save_draft", None) or {}
        self.draft = draft if self._drafted() else {}
        self.kind, self.both = self.draft.get("kind", ""), bool(self.draft.get("both"))

    def _drafted(self) -> bool:
        """Whether a name that was typed and not used is this picture's."""
        draft = getattr(self.ws, "save_draft", None)
        return bool(draft) and self.who is not None and self.who.same(draft["who"])

    def _build(self):
        cw.header(self.card, TITLE)
        area = cw.frame(self.card.body, padx=12, pady=(2, 10))
        self.about = self._line(area, READING, pady=(0, 6))
        row = cw.frame(area, pady=(0, 6))
        self.whats = {}
        for both, text in ((False, PICTURE), (True, BOTH)):
            self.whats[both] = cw.button(row, text, lambda b=both: self.choose_what(b), tone="flat")
            ui.tip(self.whats[both], hint("save.both" if both else "save.one"))
        self.name = tk.StringVar(area, self.draft.get("name", ""))
        self.worded = tk.BooleanVar(area, self.bar.prefs.get(WORDS_ON, True) is not False)
        self.wording = cw.check(cw.frame(area, pady=(0, 6)), WORDS, self.worded, self._words_changed)
        ui.tip(self.wording, hint("save.words"))
        self.wording.master.pack_forget()  # there only for before and after, under the button that is pressed for them
        self.named = row = cw.frame(area)
        cw.label(row, "Name").configure(width=7)
        self.field = cw.entry(row, self.name, width=30, fill="x", expand=True)
        cw.prompt_tip(self.field, hint("save.name"))  # a long name as a whole
        for key in ("<Return>", "<KP_Enter>"):
            self.field.bind(key, self._enter)
        ui.follow(area, self.name, self._typed)
        self.kinds = {}
        for kind in (JPG, PNG):
            self.kinds[kind] = cw.button(row, kind.upper(), lambda k=kind: self.choose(k), tone="flat")
            ui.tip(self.kinds[kind], hint("save." + kind, quality=save_picture.QUALITY))
        self.white = self._line(area, "")  # only for a picture with see-through parts, and then always there
        row = cw.frame(area, pady=(6, 0))
        cw.label(row, "Folder").configure(width=7)
        self.where = cw.label(row, "", color=cw.DIM)
        self.other = cw.button(row, "Another folder…", self.ask_folder, tone="flat", side="right")
        ui.tip(self.other, hint("save.folder"))
        self.say = tk.BooleanVar(area, bool(self.bar.prefs.get(NOTE, False)))
        self.tick = cw.check(cw.frame(area, pady=(6, 0)), SAY, self.say, self._note_changed)
        ui.tip(self.tick, hint("save.ai"))
        self.words = self._line(area, " ")  # always there: the card must not grow under the pointer that ticks it
        self._line(area, LAYERS, pady=(4, 0))
        self.problem = self._line(area, "", color=cw.WARN, pady=(4, 0))
        self.ask = cw.frame(area, pady=(4, 0))  # the question about a file that is there already
        for text, act in ((REPLACE, lambda: self.save(replace=True)), (OTHER_NAME, self.another_name)):
            b = cw.button(self.ask, text, act)
            ui.tip(b, hint("save.replace" if text == REPLACE else "save.other"))
        self.ask.pack_forget()
        self.foot = cw.frame(area, pady=(8, 0))
        self.go = cw.button(self.foot, "Save", self.save, tone="go", fill="x", expand=True)
        ui.tip(self.go, hint("save.go"))
        self.card.wants = self.field  # the keyboard begins in the name, and Enter there saves
        self._show_kind()
        self._refresh()

    def _line(self, area, text, *, color=cw.DIM, pady=(0, 0)):
        row = cw.frame(area, pady=pady)
        line = cw.label(row, text, color=color, small=True)
        line.configure(wraplength=px(WIDE), justify="left")
        line.row, line.gap = row, pady
        return line

    @staticmethod
    def _tell(line, text, before=None):
        """``text`` on ``line``, which goes while it has nothing to say."""
        if line.cget("text") != text:
            line.configure(text=text)
        if text and not line.row.winfo_manager():
            line.row.pack(fill="x", pady=px(line.gap), **({"before": before} if before is not None else {}))
        elif not text and line.row.winfo_manager():
            line.row.pack_forget()

    @property
    def goes_on(self) -> bool:
        """Save was pressed, and nothing has come of it yet. Without a word to Tk's thread, which may be about to end."""
        return self.asked or (self.working == SAVING and self.writes)

    # what the person does ----------------------------------------------------------------------------------------------

    def choose(self, kind):
        self.kind = self.bar.prefs[KIND] = kind
        self.bar._save_prefs()
        self._answered()
        self._show_kind()

    def choose_what(self, both):
        """The picture alone, or before and after."""
        self.both = both
        if not self.touched and self.names:
            self._propose()
        self._answered()
        self._show_kind()

    def _show_kind(self):
        if self.closed:
            return
        for buttons, chosen in ((self.kinds, self.kind or JPG), (self.whats, self.both)):
            for which, button in buttons.items():
                on = which == chosen
                button.configure(bg=cw.ACTIVE if on else cw.BG, fg=cw.MINT if on else cw.DIM)

    def _propose(self):
        self.name.set(self.names[self.both])
        self.touched = False  # it was not the person who wrote it
        self._show_number()
        self._mark_name()

    def _show_number(self):
        """A name that is longer than its field shows its end where a number stands there: that is all that tells it from the file that
        was saved before, and it seemed that the same name was offered again."""
        if not self.closed and re.search(r" \d+$", self.name.get()):
            cw.cursor_to_end(self.field)

    def _enter(self, _event=None):
        """Enter in the name saves, once the card can have been seen: not the second one of two quick presses on Save a picture…, nor one
        that is still held down."""
        if ui.enter_counts(self.field) and time.monotonic() - self.came >= SETTLE:
            self.save()
        return "break"

    def _mark_name(self):
        """With the cursor in it the proposed name is marked, as in every program's own window: a letter writes over it."""
        try:
            if self.field.focus_get() is self.field:
                self.field.selection_range(0, "end")
                self.field.icursor("end")
        except (KeyError, tk.TclError):  # a window Tk itself made has the keyboard
            pass

    def _typed(self, *_):
        self.touched = True
        self._answered()

    def _answered(self):
        """Something was changed: the question about the file, or what went wrong, belongs to what stood there before."""
        if self.closed:
            return
        if self.ask.winfo_manager():
            self.ask.pack_forget()
        self._tell(self.problem, "")
        self._refresh()

    def _note_changed(self):
        self.bar.prefs[NOTE] = bool(self.say.get())
        self.bar._save_prefs()
        self._refresh()

    def _words_changed(self):
        self.bar.prefs[WORDS_ON] = bool(self.worded.get())
        self.bar._save_prefs()
        self._answered()

    def ask_folder(self):
        from tkinter import filedialog

        chosen = filedialog.askdirectory(parent=self.card.window, title="Where to save the picture", mustexist=True,
                                         **({"initialdir": str(self.folder)} if self.folder is not None else {}))
        if chosen and not self.closed:
            self.folder = Path(chosen)
            self._answered()

    def another_name(self):
        name, _kind = save_picture.typed(self.name.get(), self.kind or JPG)
        self.name.set(save_picture.proposed(name, self.folder, both=self.both))
        self.field.focus_set()
        cw.cursor_to_end(self.field)

    # the picture, on a thread of its own ---------------------------------------------------------------------------------

    def _load(self):
        self._work(READING, self._read, self._is_read)

    def _read(self):
        ends = time.monotonic() + PICKS_END
        while (self.ws._quick or (self.service.busy() and only_picks(self.ws))) and time.monotonic() < ends:
            time.sleep(0.05)
        ready = self.service.read_picture(self.who)  # another tab may have been clicked since
        folder = Path(self.draft["folder"]) if self.draft.get("folder") else ready.photo.parent if ready.photo else None
        if folder is None or not folder.is_dir():
            folder = save_picture.usual_folder()
        return ready, folder, {both: save_picture.proposed(ready.name, folder, made=ready.made, both=both) for both in (False, True)}

    def _is_read(self, found):
        self.ready, self.folder, self.names = found
        self.picture, self.who = self.ready.name, self.ready.whose or self.who
        self.both = self.both and self.ready.before is not None
        if not self.kind:
            self.kind = PNG if self.ready.see_through or self.bar.prefs.get(KIND) == PNG else JPG
        if not self.touched and not self.draft.get("name"):
            self._propose()
        self._show_kind()
        if self.asked:
            self.save()

    def save(self, replace=False):
        if self.working == SAVING:
            return
        if self.ready is None:  # it is being read, and is saved as soon as it is there; or it could not be read before
            self.asked = True
            if not self.working:
                self._load()
            self._refresh()
            return
        self.asked = False
        name, kind = save_picture.typed(self.name.get(), self.kind or JPG)
        if not name:
            self._went_wrong(NEEDS_NAME)
            if not self.closed:
                self.field.focus_set()
            return
        self.kind, folder, say, both, worded = kind, self.folder, bool(self.say.get()), self.both, bool(self.worded.get())
        self._show_kind()

        def write():
            self.ready = self.service.picture_again(self.ready)
            return save_picture.save(self.ready, folder, name, kind, say=say, replace=replace, both=both, worded=worded)

        self._work(SAVING, write, lambda path: self._is_saved(path, both))

    def _is_saved(self, path, both=False):
        ws, self.saved = self.ws, True
        who = self.ready.whose or getattr(self, "who", None) or Picture(self.picture)
        draft = getattr(ws, "save_draft", None)
        if draft and who.same(draft["who"]):
            ws.save_draft = None  # used
        if ws.side is self.card:
            ws.panel(None)
        keep = who.keep or _last_keep(ws)
        keep = keep if keep is not None and who.same(_of_keep(keep)) else None
        if save_picture.same(path, self.ready.photo):
            for one in (keep, *who.keeps):
                if one is not None:
                    one.untouched = False  # Replace it, on the photo itself: from now on that file is the new version
        before = next((told for told in _lines(ws) if _who(told).same(who)), None)
        if before is not None and before.get("file") is not None:
            before = before.get("before")
        # What the line before it offers stays, also that of a Discard, which belongs to its tool.
        last = before or (ws.told if (ws.told or {}).get("document") == who.name else None) or {}
        text, rest = SAVED.format(name=path.name) + ".", self._at_the_end(keep, path)
        known = getattr(self.service, "pictures", None)
        for one in (getattr(self.service, "last_save", None), *(picture.save for picture in (known.all if isinstance(known, Pictures) else ()))):
            if isinstance(one, Saved) and one.written is not None and save_picture.same(one.written, path):
                one.replaced()  # Replace it, on a file of Roodini's
        file = self.service.last_save = Saved(who.name, self.ready.history, picture=self.ready.whose, path=path if rest == ASKS and not both else None,
                                              pair=both, moment=self.ready.moment, sure=not self.ready.unsure, written=path)
        # Before and after, side by side, is not the picture itself. That may lie in a file of its own already.
        whole = who.save if both and isinstance(who.save, Saved) and not who.save.pair and not who.save.changed else None if both else file
        who.save = whole or file
        if whole is None and rest in (ASKS, AT_THE_END):
            rest = NOT_YET
        # The other tools were offered on the line of the Keep, and make room here for the way to the next photo.
        actions = [*(["save", "folder"] if whole is None or (both and not whole.sure) else ["folder"] if self.ready.made else ["folder", "next"]),
                   *(key for key in last.get("actions", ()) if key in canvas_say.BRINGS)]
        if path.suffix.lower() == f".{PNG}" and self.ready.see_through and not both:
            text += f" {DARK}"
        _put(ws, dict(canvas_say.told(f"{text} {rest}".rstrip(), level="done", actions=tuple(actions),
                                      tool=canvas_say.EVERY, document=who.name,
                                      serial=self.service.state.snapshot().get("serial", 0)), plain=True, rest="" if self.ready.unsure else rest,
                      file=file, whole=whole, who=who, path=path, photo=self.ready.photo, before=before, scrap=self.ready.cut))
        if getattr(self.service, "recent", None) is not None:
            self.service.recent.saved(path)

    def _at_the_end(self, keep, path) -> str:
        """What to know of the question PhotoCraft asks when the picture is closed."""
        ready = self.ready
        if ready.unsure:
            return MAYBE_OLDER
        if not (ready.steps or ready.cut or ready.touched):
            return ""  # nothing of Roodini's is in it, so no question comes because of it
        its_file = {Path(name).suffix.lower() for name in (ready.name, ready.photo) if name}
        if ready.made or its_file & LAYERED or (keep is not None and (keep.saved or not keep.untouched)) or save_picture.same(path, ready.photo):
            return AT_THE_END
        return ASKS

    def _work(self, words, job, then):
        self.working, turn, self.writes = words, self.turn, words == SAVING
        self._answered()

        def done(found, error):
            if turn != self.turn:
                return  # the card has turned to another picture meanwhile
            wanted, self.working = words == SAVING or self.asked, ""
            self.asked = self.asked and error is None
            if error is None and (wanted or not self.closed):  # a Save that was pressed is finished in any case
                then(found)
            elif error is not None and (wanted or not self.closed):
                self._failed(error)
            if self.closed:
                return
            self._refresh()
            self.ws.last_layout = None
            self.ws.sync()

        def run():
            try:
                found = job()
            except Exception as err:  # noqa: BLE001 - every press ends in something one can see
                self.service.app.log.info("save a picture: %s: %s", type(err).__name__, err)
                why = THERE.format(name=err.path.name) if isinstance(err, Exists) else self._why(err)
                self.lost = NOT_SAVED.format(name=self.picture, why=TOO_SOON if why == BUSY else why)
                self.writes = False
                self.bar.call_soon(done, None, err)
            else:
                self.saved, self.writes = self.saved or words == SAVING, False
                self.bar.call_soon(done, found, None)

        threading.Thread(target=run, name="Roodini save a picture", daemon=True).start()

    def _failed(self, error):
        if isinstance(error, Exists):
            gone = self.closed or self._elsewhere()  # nobody can press Replace it then
            self._went_wrong((ITSELF if error.photo and not gone else THERE).format(name=error.path.name))
            if not gone:
                self.ask.pack(fill="x", pady=px((4, 0)), before=self.foot)
        else:
            self._went_wrong(self._why(error))

    def _went_wrong(self, why):
        """On the card; on a notice where the card is closed or the person has gone to another picture. The name waits."""
        if self.closed or self._elsewhere():
            self.touched = True
            self._remember()
            self.ws.notice(NOT_SAVED.format(name=self.picture, why=why))
        else:
            self._tell(self.problem, why, self.foot)

    @staticmethod
    def _why(error):
        if isinstance(error, PictureGone):
            return CLOSED
        if isinstance(error, (BridgeError, ControlError)):
            return BUSY
        return str(error) if isinstance(error, RuntimeError) else FAILED

    # what is seen --------------------------------------------------------------------------------------------------------

    def _elsewhere(self):
        """Whether another picture than the card's is in front by now."""
        here = _here(self.ws)
        return here is not None and not here.same(self.front)

    def _follow(self):
        """The card goes along with the picture in front: whoever clicks another tab wants to save that one, and the only
        thing that names the picture is the small first line. A Save that was pressed is finished first."""
        if not self._elsewhere() or self.working == SAVING or self.asked:
            return
        self.front = _here(self.ws)
        if self.front.same(self.who):
            return  # back again after a Save that was pressed
        self._remember()
        self._about(self.front)
        self.name.set(self.draft.get("name", ""))
        self.touched = False
        self._show_kind()
        self._load()

    def _refresh(self):
        if self.closed:
            return
        self._follow()
        ready = self.ready
        if ready is None:
            self._tell(self.about, self.working or self.picture)
        else:
            (width, height), words = ready.image.size, SIZE
            if self.both and ready.before is not None:
                height, left, right, gap = save_picture.pair_size(ready.before, ready.image.size, self.kind or JPG)
                width, words = left + gap + right, BOTH_SIZE
            size, font = words.format(width=width, height=height), self.bar.fonts.small
            # On one line, also with a long name: the controls below stay where they were while the picture was read.
            self._tell(self.about, ui.ellipsize(ready.name, font, px(WIDE - 4) - font.measure(size)) + size)
        folder = str(self.folder) if self.folder is not None else ""
        shown = ui.ellipsize(self.folder.name or folder, self.bar.fonts.body, px(170)) if folder else ""
        if self.where.cget("text") != shown:
            self.where.configure(text=shown)
            ui.tip(self.where, folder)
        clear = ready is not None and ready.see_through
        self._tell(self.white, "" if not clear else WHITE if (self.kind or JPG) == JPG else " ", self.where.master)
        said = " "
        if ready is not None:
            source, words = save_picture.note(ready) if self.say.get() else ready.marked
            said = words if self.say.get() and words else SAYS_ALREADY if source else NO_AI if self.say.get() else " "
        self._tell(self.words, said)
        saving = self.working == SAVING or self.asked
        text = SAVING if saving else "Save"
        if self.go.cget("text") != text:
            self.go.configure(text=text)
        for control in (self.go, self.other, *self.kinds.values(), self.whats[False]):
            cw.enable(control, not saving, WRITES)
        before = ready is not None and ready.before is not None
        cw.enable(self.whats[True], before and not saving, WRITES if saving else NO_BEFORE if ready is not None else READING)
        cw.enable(self.wording, not saving, WRITES)
        if self.both != bool(self.wording.master.winfo_manager()):
            if self.both:
                self.wording.master.pack(fill="x", pady=px((0, 6)), before=self.named)
            else:
                self.wording.master.pack_forget()

    def _remember(self):
        """What was typed waits for the next card of this picture. A name of another picture's is left alone."""
        ws = self.ws
        if self.touched and not self.saved:
            ws.save_draft = {"who": self.who or Picture(self.picture), "name": self.name.get(), "kind": self.kind, "both": self.both,
                             "folder": str(self.folder or "")}
        elif self._drafted():
            ws.save_draft = None

    def cleanup(self):
        """The card goes."""
        if not self.closed:
            self.closed = True
            self._remember()


def build(card):
    """``panel:save``."""
    card.save = made = _Save(card)
    service = card.bar.service
    service.saves = [*unfinished(service), made]
    return made._refresh


def unfinished(service) -> list:
    """The cards whose Save was pressed and whose file is not there yet, also after they were closed: Roodini does not end before that
    (Bar.run), nor make way for an update (updates.not_now). The file is made on a thread, which would end with it."""
    found = getattr(service, "saves", None)
    return [made for made in found if made.goes_on] if isinstance(found, list) else []
