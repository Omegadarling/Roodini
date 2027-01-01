# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Which screen is shown, and its words filled in. Pure functions: the wish, where its items stand and what one look knows go in,
one ``View`` comes out. The window before PhotoCraft and the card in it draw the same View. No Tk, no files, no clock.

``tests/test_setup_view.py`` plays whole evenings and many thousand random states against it."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from roodini.setup_plan import IN_PLACE, PARTS, say

from . import setup_words as w

ORDER = ("engine", *PARTS)
ENGINE = "engine"
# What the worker or the start doctor says, and its screen. SOFT goes on by itself; HARD needs the person.
SOFT = {"network": "offline", "blocked": "blocked", "signin": "signin", "busy": "busy", "disk": "room", "held": "file_held", "drive": "drive_gone", "other": "other"}
HARD = {"sac": "sac", "virus": "taken", "scanner": "taken", "runtime": "runtime", "driver": "driver", "nocard": "nocard", "oldcard": "oldcard",
        "pagefile": "memory", "damaged": "damaged", "halfdone": "damaged", "crash": "damaged", "unknown": "unknown", "hash": "changed", "notfound": "moved",
        "exists": "exists"}
OF_A_PART = ("hash", "notfound", "exists", "sac")  # of the hard ones, those that a model can have too; the others speak of the engine
ASKS = ("signin", "disk", "drive")  # of the soft ones, those only she can end: the card opens by itself for them too
LONG = 600  # seconds without a byte: "Still cannot reach ..." with what usually helps
PAGES = ("ways", "place", "what", "theirs", "service", "off", "taking", "gone", "check", "checked", "tools", "more_now", "fault")
OTHER_WAYS = ("computer", "paid", "none")  # the AI is not on this computer: nothing of it is loaded here
ASIDE = "aside"  # the step of a part that is here, and put aside while the engine is replaced (setup_state.ASIDE)
LOADED = ("unpacking", "parts", "trying", ASIDE)  # steps after the last byte has come
PLACING = 0.5  # putting the engine in place counts as much as loading half of it once more: two minutes in which no byte comes
OWN_BAR = ("check", "taking", "runtime")  # what takes a while there is not the setup itself
WITH_ROWS = ("run", "paused", "testing", "ready", "ready_slow", "ready_off", "ready_soon", "part", "still", "adopt")
TRYING = ("testing", "check")  # what waits until every tool was tried
MARK = {"ready": "done", "here": "done", "needs": "amber", "stuck": "amber", "held": "amber", "off": "amber", "idle": "amber",
        **dict.fromkeys(("starts", "getting", "checking", "unpacking", "parts", "trying"), "now")}


@dataclass
class Item:
    """setup_state.Item, told by its part and not by its model."""

    part: str
    state: str  # done, running, waiting, queued, held, failed, removed, missing
    here: int = 0
    done: int = 0
    total: int = 0
    step: str = ""
    why: str = ""
    detail: str = ""


@dataclass
class Wish:
    """The fields of setup.json that the screen needs."""

    asked: bool = True  # "Set it up" was pressed
    way: str = "here"
    paused: bool = False
    proven: dict = field(default_factory=dict)  # part: {"ok": bool, "why": str, "seconds": float}
    lesson: dict = field(default_factory=dict)  # sky, person, own: "", going, done, skipped


@dataclass
class Look:
    """What this look knows beside the wish."""

    window: bool = False  # the window before PhotoCraft, else the card in it
    items: list = field(default_factory=list)
    sizes: dict = field(default_factory=dict)  # part: bytes to download
    not_planned: dict = field(default_factory=dict)  # part: card, memory, slow, room
    engine: dict = field(default_factory=dict)  # roodini-engine.json: cpu, why, device
    rate: float = 0.0
    quiet: float = 0.0  # seconds since the last byte
    connected: bool = True
    dialog: bool = False  # PhotoCraft asks something
    busy: bool = False  # a job runs or results wait
    step: str = ""  # first_lesson.step: "sky.paint" ...
    own_photo: bool = False
    sample: bool = True  # the sample picture can be shown
    page: str = ""  # a page she opened
    opened: bool = False  # she opened the card herself
    hidden: bool = False  # she closed a calm card: nothing opens by itself any more but a new trouble
    told: tuple = ()  # the troubles she has closed ("Later"): the Computer bar still says "needs you"
    due: bool = True  # something is missing and nobody chose another way
    stop: str = ""  # Proposal.stop
    system: str = "win32"  # win32, comfy (macOS and Linux without an engine), intel_mac
    elsewhere: bool = False  # another window of Roodini holds the setup
    blanks: dict = field(default_factory=dict)  # None: every line with this blank is left out
    looking: bool = False  # this computer is still being asked what it is
    way: str = "here"  # the way the question on the screen is about, before the press
    note: str = ""  # one more line on the screen that shows: what a press has led to
    warn: tuple = ()  # the blanks whose line is amber, beside {amber} and {no}
    drop: tuple = ()  # buttons that have no use here and now
    stays: tuple = ()  # parts that are not Roodini's to take off: they lay in the person's own ComfyUI before
    progress: float | None = None  # how far a check, a removal or a small download is
    choices: tuple = ()  # (key, name, second line, chosen, words of the bright button then): the rows with a dot of "ways" and "place"
    table: tuple = ()  # (key, name, size, from, license): the rows of "what"
    log: tuple = ()  # what Details shows, once it was asked for
    asleep: bool = False  # the tools cannot be tried: the engine does not run, and nobody may start it
    power: str = ""  # of the engine: "off" while it waits for a press of Start, "starting", else ""


@dataclass
class View:
    key: str
    title: str
    lines: list
    rows: list  # (part, name, state words, action or None, fraction or None)
    fraction: float | None
    main: tuple | None
    more: tuple
    links: tuple
    details: str = ""
    foot: tuple | None = None  # (words, fraction, amber): how far the setup is, under a lesson's card
    part: str = ""  # what the screen is about: every press hands it back
    tones: tuple = ()  # one for each line: "", strong, amber
    marks: tuple = ()  # one for each row: done, now, amber or ""
    choices: tuple = ()
    table: tuple = ()
    log: tuple = ()
    letters: tuple = ()  # (a quiet question, (action, words), ...): letters.offer
    keys: str = ""  # and the line under it: letters.by_keys
    below: tuple = ()  # small lines under the table
    tips: dict = field(default_factory=dict)  # {action: its hint}, for a hint with a figure in it


def ready(part: str, wish: Wish, look: Look) -> bool:
    item = next((i for i in look.items if i.part == part), None)
    return bool(item and item.state == "done" and (part == ENGINE or (wish.proven.get(part) or {}).get("ok")))


def trouble(wish: Wish, look: Look) -> tuple[str, str, Item | None]:
    """("hard", "soft" or "", the screen, the item it is about). An engine that runs without its card is a trouble too, but not while it
    is being tried again: a screen that stays as it was after "Try again" looks as if nobody had listened."""
    broken = next((i for i in look.items if i.state == "failed"), None)
    if broken:  # "The AI engine did not start" is for the engine alone; a part that could not be loaded has a screen of its own
        return "hard", HARD.get(broken.why, "unknown") if broken.part == ENGINE or broken.why in OF_A_PART else "part", broken
    tried = all(i.state == "done" for i in look.items if i.part == ENGINE)
    if look.engine.get("cpu") and look.engine.get("why") and wish.way == "here" and tried:
        return "hard", HARD.get(look.engine["why"], "nocard"), None
    waits = next((i for i in look.items if i.state == "waiting"), None)
    if waits and not wish.paused:
        key = "blocked" if waits.why == "network" and look.quiet > LONG else SOFT.get(waits.why, "offline")
        return ("hard" if waits.why in ASKS else "soft"), key, waits
    return "", "", None


def which(wish: Wish | None, look: Look) -> str:
    """The key of the one screen, or "" for none. The order is the design: never over PhotoCraft's own question, never over a run or
    its results, the lesson before the troubles, a trouble before the next step."""
    if look.dialog or (not look.connected and not look.window):
        return ""
    if look.elsewhere:
        return "elsewhere" if look.opened else ""
    if look.page in PAGES and not look.busy:
        return look.page
    if wish is None or not wish.asked:
        if look.busy or (not look.opened and (look.hidden or not look.due)):
            return ""
        if not look.due:
            return "adopt"
        if look.way in OTHER_WAYS:
            return "plan_way"
        if look.system != "win32":
            return {"intel_mac": "intel_mac"}.get(look.system, "comfy_app")
        if look.looking:  # nothing comes by itself only to say that it is still looking
            return "look" if look.opened or look.window else ""
        return {"sac": "sac_first", "room": "no_room"}.get(look.stop, "plan")
    sky, person, own = (wish.lesson.get(k, "") for k in ("sky", "person", "own"))
    if look.busy:
        return look.step if "going" in (sky, person) else ""
    if sky == "going" and look.step:
        return look.step
    kind, key, _item = trouble(wish, look)
    if kind == "hard" and not wish.paused and (look.opened or key not in look.told):
        return key
    if look.opened:
        return home(wish, look, key)
    if look.window:
        return home(wish, look, key)
    if person == "going" and look.step:
        return look.step
    if look.hidden:
        return ""
    if not sky and look.sample:
        return "sky.paint"
    small, proof = next((i for i in look.items if i.part == "small"), None), (wish.proven.get("small") or {}).get("ok")
    if small and small.state == "done" and proof is False and "part" not in look.told:
        return "part"  # she waits for this one, so it comes by itself; of the others she reads when she opens the card
    works = ready("small", wish, look)
    # Skip has ended the lessons (until 0.56 it left out one alone), and a result in a photo of her own is lesson enough.
    if works and not person and sky != "skipped" and own not in ("kept", "done") and look.sample and not look.own_photo:
        return "person.paint"
    if small and small.state != "removed" and proof is not False and not works and wish.way in ("here", "theirs") and not look.own_photo and own not in ("done", "kept"):
        return "paused" if wish.paused else "waiting"
    if own in ("done", "skipped", "kept"):  # "kept": up to 0.56 a card said how to save it (now canvas_save's line)
        return ""
    return "" if look.own_photo else "own"


def home(wish: Wish, look: Look, waits: str = "") -> str:
    """The card "Set up Roodini": how far it is, or what is ready."""
    if wish.way in OTHER_WAYS:
        return "here" if look.window else "ways"
    todo = [i for i in look.items if i.state not in ("done", "removed")]
    if wish.paused and todo:
        return "paused"
    if waits:
        return waits
    if todo:
        return "still" if look.window else "run"
    if look.window:
        return "here"
    tested = [i.part for i in look.items if i.state == "done" and i.part != ENGINE]
    if any(p not in wish.proven for p in tested):
        return "testing"
    if any(not wish.proven[p].get("ok") for p in tested):
        return "part"
    if look.power:
        return "ready_soon" if look.power == "starting" else "ready_off"
    return "ready_slow" if look.engine.get("cpu") else "ready"


def bar_line(wish: Wish | None, look: Look) -> str:
    """The second line of the Computer bar while a setup is open: one word, or nothing."""
    if wish is None or not wish.asked or not look.items:
        return ""
    todo = [i for i in look.items if i.state not in ("done", "removed")]
    kind = trouble(wish, look)[0]
    key = ("needs" if kind == "hard" and not wish.paused else "paused" if wish.paused and todo else "stuck" if kind == "soft" else "" if not todo else
           "trying" if any(i.state == "running" and i.step == "trying" for i in todo) else "getting")
    return w.BAR[key].format(percent=percent(done_share(look))) if key else ""


def percent(share: float) -> str:
    """How far it is. As long as that is shown something is still to come, so it is never 100%."""
    return f"{min(99, round(100 * share))}%"


def done_bytes(look: Look) -> tuple[int, int]:
    """(bytes that are here, bytes in all) of what is wanted. An engine that is being put in place counts as loaded."""
    have = total = 0
    for i in look.items:
        if i.state != "removed":
            size = look.sizes.get(i.part, 0)
            total += size
            have += size if i.state == "done" else loaded(i, size)
    return have, total


def loaded(i: Item, size: int) -> int:
    """The bytes of an unfinished part that have come. After the last one the worker counts files, not bytes."""
    if i.step in LOADED:
        return size
    return min(size, max(i.here, i.done if i.step in ("", "loading") else 0))


def done_share(look: Look) -> float:
    """How far it is, for the bars and the percent. The engine's files are counted while they are put in place: somebody watched the
    same 17% for two minutes and took it for stuck. An archive that is here whole is no engine in place: after the computer was
    switched off in the middle of that it is unpacked from its beginning, and until then it counts as at that beginning."""
    have, total = done_bytes(look)
    for i in look.items:
        if i.part == ENGINE and i.state != "removed":
            work = PLACING * look.sizes.get(ENGINE, 0)
            total += work
            have += work * (1 if i.state == "done" else 1 - in_place(i) / IN_PLACE)
    return have / total if total else 1.0


def until(part: str, look: Look) -> float | None:
    """Seconds until ``part`` is here: everything before it in the queue, and putting the engine in place. None while bytes are to come
    and nobody knows yet how fast. One that is here already is not waited for, whatever else the worker is at."""
    left = 0.0
    if any(i.part == part and i.state == "done" for i in look.items):
        return left
    for i in look.items:
        if i.state not in ("done", "removed"):
            size = look.sizes.get(i.part, 0)
            to_come = size - loaded(i, size)
            if to_come > 0 and look.rate <= 0:
                return None
            left += (to_come / look.rate if to_come > 0 else 0) + (in_place(i) if i.part == ENGINE else 0)
        if i.part == part:
            break
    return left


def best_for_people(look: Look) -> str | None:
    """The line that says when the part for people is here, which comes after the first one. None where it does not come."""
    wanted = any(i.part == "people" and i.state not in ("done", "removed", "failed") for i in look.items)
    seconds = until("people", look) if wanted else None
    return w.FOR_PEOPLE.format(time=f"about {say(seconds)}") if seconds is not None else None


def in_place(engine: Item) -> float:
    """Seconds from the engine's last byte until it has proven itself."""
    if engine.step == "unpacking" and engine.total:
        return IN_PLACE * (1 - 0.8 * min(1.0, engine.done / engine.total))
    return IN_PLACE * {"parts": 0.2, "trying": 0.15}.get(engine.step, 1.0)


def row(part: str, wish: Wish, look: Look) -> tuple:
    kind, item, fraction = state_of(part, wish, look)
    size = human(look.sizes.get(part, 0))
    blanks = {"size": size, "percent": percent(fraction or 0), "count": f"{item.done:,}" if item else "", "files": f"{item.total:,}" if item else "",
              "n": look.blanks.get(f"room.{part}", size)}
    # Before the first "Set it up" nothing was tried yet: a part that is here can be taken off all the same.
    act = None if part == ENGINE or (item is not None and item.step == ASIDE) else w.ROW.get("ready" if kind == "here" and not look.window else kind)
    act = None if act and act[0] == "remove" and part in look.stays else act
    return part, w.ABILITY[part], fill(w.STATE[kind], blanks), (act[0], fill(act[1], blanks)) if act else None, fraction


def state_of(part: str, wish: Wish, look: Look) -> tuple[str, Item | None, float | None]:
    """(the key of STATE, the item, how far it is) of one row."""
    item = next((i for i in look.items if i.part == part), None)
    why = look.not_planned.get(part)
    if item is None or item.state == "removed" or (not wish.asked and item.state != "done"):
        return why if (item is None or not wish.asked) and why else "none", item, None
    if item.state == "done":
        proof = wish.proven.get(part)
        if look.power and not look.window and (part == ENGINE or (proof and proof.get("ok"))):  # no tool is ready without it
            return "here" if part != ENGINE else "starts" if look.power == "starting" else "idle", item, None
        return ("ready" if part == ENGINE or (proof and proof.get("ok")) else "off" if proof else "driver" if look.engine.get("why") == "driver" and part != "small" else
                "here" if look.window or not wish.asked else "trying"), item, None
    if item.state == "failed":
        return "needs", item, None
    if item.step == ASIDE:
        return "here", item, None
    if wish.paused:
        return "paused", item, None
    if item.state == "waiting":
        return "stuck", item, None
    if item.state == "running":
        return ({"unpacking": "unpacking", "parts": "parts", "trying": "trying", "checking": "checking"}.get(item.step, "getting"), item,
                item.done / item.total if item.total else None)
    if look.engine.get("cpu") and look.engine.get("why") in ("nocard", "oldcard") and part != "small":
        return "held", item, None
    ahead = [i.part for i in look.items if i.state in ("queued", "held", "missing") and i.step != ASIDE]
    return "next" if ahead and ahead[0] == part else "waiting", item, None


def view(wish: Wish | None, look: Look) -> View | None:
    key = which(wish, look)
    if not key:
        return None
    wish = wish or Wish(asked=False)
    have, total = done_bytes(look)
    kind, reason_key, item = trouble(wish, look)
    all_left, soon = until("", look), until("small", look)
    # An engine that runs without its card is a trouble without an item. A tool that failed its test has the next word.
    bad = ENGINE if kind and not item and key == reason_key else next((p for p in ORDER if (wish.proven.get(p) or {}).get("ok") is False), "")
    subject = item.part if item else bad or ENGINE
    others = [p for p in PARTS if p != bad and any(i.part == p and i.state == "done" for i in look.items)]
    reason = w.REASON.get(item.why, w.REASON["load"]) if item else w.REASON.get((wish.proven.get(bad) or {}).get("why", ""), w.REASON["empty"]) if bad else ""
    blanks = {
        "done": human(have), "so_far": f" The {human(have)} you have are kept." if have else "", "get": human(total), "left": f"about {say(all_left)} left" if all_left is not None else "the time shows with the next download" if any(i.state == "running" and i.step in LOADED for i in look.items) else "the time shows in a moment",
        "soon": f"about {say(soon)}" if soon is not None else "a while", "people": best_for_people(look), "percent": percent(done_share(look)), "name": w.ABILITY[subject],
        "size": human(look.sizes.get(subject, 0)), "reason": reason,
        "others": w.OTHERS if bad and not item and others and all((wish.proven.get(p) or {}).get("ok") for p in others) else "", "device": look.engine.get("device_words", "your graphics card"),
        "seconds": str(max(2, round((wish.proven.get("small") or {}).get("seconds", 0)))), "file": item.detail if item else "", **look.blanks,
    }
    blanks["left_for_all"] = f"{blanks['left']} for all of it" if all_left is not None else blanks["left"]
    blanks.setdefault("host", "huggingface.co")  # the worker names the one it waits for
    blanks.setdefault("card", "your card")
    for name in ("unread", "gimp"):  # lines that only some computers get
        blanks.setdefault(name, "")
    note = look.note or (w.NOTE["asleep"] if look.asleep and key in TRYING else w.NOTE["idle"] if look.power == "off" and key == "adopt" else "")
    made = screen(key, blanks, drop=look.drop + (() if look.sample else ("demo",)) + (() if look.power == "off" else ("start_engine",)), warn=look.warn, note=note)
    if key in WITH_ROWS:
        parts = [p for p in ORDER if p in look.sizes or p in look.not_planned]
        made.rows, made.marks = [row(p, wish, look) for p in parts], tuple(MARK.get(state_of(p, wish, look)[0], "") for p in parts)
    made.fraction = look.progress if look.progress is not None and key in OWN_BAR else done_share(look) if key in ("run", "paused", "still", *SOFT.values()) and total else None
    made.details, made.part, made.log = item.detail if item else "", item.part if item else bad, tuple(look.log)
    made.choices, made.table = tuple(look.choices) if key in ("ways", "place") else (), tuple(look.table) if key == "what" else ()
    if key.startswith(("sky.", "person.")) or key in ("waiting", "own", "tools"):
        made.foot = foot(wish, look, blanks)
    return made


def screen(key: str, blanks: dict, *, drop: tuple = (), warn: tuple = (), note: str = "") -> View:
    """One screen of setup_words with its blanks filled in: also for those that only the window before PhotoCraft knows. A blank that
    is None takes its line with it; a line break in a blank makes two lines."""
    x, lines, tones = w.S[key], [], []
    kept = lambda all_of: [line for line in all_of if not any(blanks.get(n, "") is None for n in re.findall(r"\{(\w+)\}", line))]  # noqa: E731
    for line in kept(x.lines):
        tone = "strong" if line in ("{can}", "{way}") else "amber" if line[1:-1] in ("amber", "no", *warn) else ""
        for text in fill(line, blanks).split("\n"):
            if text.strip():
                lines.append(text.strip())
                tones.append(tone)
    if note:
        lines.append(note)
        tones.append("amber")
    button = lambda b: (b[0], fill(b[1], blanks))  # noqa: E731
    more, links = (tuple(button(b) for b in group if b[0] not in drop) for group in (x.more, x.links))
    tips = {action: fill(words, blanks) for action, words in w.HINT.items() if "{" in words and action in {b[0] for b in more}}
    return View(key, fill(x.title, blanks), lines, [], None, button(x.main) if x.main and x.main[0] not in drop else None, more, links, tones=tuple(tones),
                below=tuple(fill(line, blanks) for line in kept(x.below)), tips=tips)


def foot(wish: Wish, look: Look, blanks: dict) -> tuple | None:
    """The thin bar and its line under a lesson's card; None when there is nothing left to set up."""
    todo = [i for i in look.items if i.state not in ("done", "removed")]
    kind, key, _item = trouble(wish, look)
    if not todo and not kind:
        return None
    now = next((i for i in look.items if i.state == "running"), None)
    small = next((i for i in look.items if i.part == "small"), None)
    line = ("paused" if wish.paused else "needs" if kind == "hard" else "stuck" if kind == "soft" else "trying" if now and now.step == "trying" else
            "first" if small and small.state != "done" else "getting")
    title = w.S[key].title if key else ""
    return fill(w.FOOT[line], {**blanks, "title": fill(title[:1].lower() + title[1:], blanks)}), done_share(look), line in ("stuck", "needs", "paused")


def fill(text: str, blanks: dict) -> str:
    for _ in range(3):
        text = re.sub(r"\{(\w+)\}", lambda m: str(blanks.get(m[1], m[0])), text)
    return text


def human(n: int) -> str:
    return f"{n / 1024**3:.1f} GB" if n >= 1024**3 else f"{n / 1024**2:.0f} MB"


def join(names: list) -> str:
    names = list(dict.fromkeys(names))
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1] if names else ""
