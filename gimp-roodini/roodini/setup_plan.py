# SPDX-License-Identifier: Apache-2.0
"""What the setup proposes for this computer: the engine's build, the parts, the place.

Pure functions: facts in, one proposal out. Nothing is asked of the computer here (``computer.look`` does) and nothing is
written, so ``tests/test_setup_plan.py`` can hold every table of it."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path, PureWindowsPath

from . import catalog, hardware
from .config import ENGINE_FOLDER, windows_path_problem

GB = 1024**3
ENGINE = "engine"
# The parts in the order they are fetched, each with its models, the better one first. One line to change the order.
PARTS: dict[str, tuple[str, ...]] = {
    "small": ("lama-big",),
    "people": ("rorem-sdxl",),
    "select": ("wevisone-vl-2b-bf16", "wevisone-vl-2b-int8"),
    "change": ("dreamshaper-8-inpainting",),
}
PART_OF = {model: part for part, models in PARTS.items() for model in models}
# What stays free: on the drive with Windows, on another one, and for the smallest set alone (not sure must not forbid).
KEEP_WINDOWS, KEEP_OTHER, KEEP_LEAST = 10 * GB, 2 * GB, 3 * GB
PHOTOCRAFT_ROOM = 1 * GB  # its download, the copy Windows Installer keeps, and the program
NVIDIA_LEAST = 1.75  # GB of graphics memory from which LaMa runs on an NVIDIA card (the catalog says 2.0)
CARD_LEAST = 3.75  # below that an Intel card, or a Radeon nobody knows, does nothing the processor does not do
RAM_LEAST = 11.0  # GB of memory for the large models (a guess, not tried)
PHOTOCRAFT_VERSION, PHOTOCRAFT_BYTES = "0.24.6", 171_552_768  # its Windows installer; photocraft_files.newest knows today's
THEIRS = "theirs"  # the "build" of a ComfyUI of the person's own: it is there, and Roodini only adds to it


@dataclass(frozen=True)
class Drive:
    root: str  # "C:\\"
    free: int
    windows: bool = False
    usable: bool = True  # fixed, not attached by USB, NTFS or ReFS
    name: str = ""  # what people call it, where it has no letter
    folder: str = "Roodini"  # at its root: Roodini's, of this account (computer.own_folder)

    @property
    def said(self) -> str:
        return self.name or self.root[:1]


@dataclass(frozen=True)
class Facts:
    """What computer.look found. None or "" means: could not be asked."""

    vendor: str = "none"  # nvidia, amd, intel, apple, none (no card), "" (unknown)
    card: str = ""
    vram: float | None = None  # GB of the card's own memory
    ram: float | None = None  # GB of memory in the computer
    capability: float | None = None
    driver: tuple[int, int] | None = None
    sac: int | None = 0  # Smart App Control: 0 off, 1 on, 2 trying out
    home: str = ""  # comfy_setup.default_install_dir()
    drives: tuple[Drive, ...] = ()
    photocraft: bool = True  # there already
    photocraft_bytes: int = PHOTOCRAFT_BYTES  # what is to load of it otherwise
    plugged: bool | None = True
    metered: bool | None = None
    here: dict[str, int] = field(default_factory=dict)  # bytes that are there already, by item; -1: an engine that works
    battery: bool | None = None  # it has one: a laptop
    unpacks: bool | None = None  # Windows' own tar.exe opens the engine's archive
    runtime: bool | None = None  # Microsoft's runtime for C++ is there, which the engine cannot start without


@dataclass(frozen=True)
class Proposal:
    build: str = ""  # nvidia, cu126, amd, intel, cpu (the NVIDIA archive, started with --cpu)
    engine_dir: str = ""
    models: tuple[str, ...] = ()  # catalog ids, in order
    not_planned: dict[str, str] = field(default_factory=dict)  # part: card, memory, slow, room, old (the ComfyUI, for this part)
    kind: str = ""  # all, most, unread, shared, memory, small, small-card: the bold sentence
    lines: tuple[str, ...] = ()  # amber lines, the most important first
    load: int = 0  # bytes still to download, PhotoCraft included
    first: int = 0  # bytes until PhotoCraft can open
    need: int = 0  # bytes the drive needs from now on
    drive: str = ""
    free: int = 0
    stop: str = ""  # sac, room
    engine: bool = True  # one has to be put in place


def build_for(f: Facts) -> str:
    """The first line that fits. A card gets a build of its own only where the card does something with it."""
    if f.vendor == "nvidia" and (f.vram is None or f.vram >= NVIDIA_LEAST):
        if f.capability is not None and f.capability < 5.0:
            return "cpu"
        return "cu126" if f.capability is not None and f.capability < 7.5 else "nvidia"
    if f.vendor == "amd":  # "yes": also a Ryzen AI chip that shares the computer's memory; the same archive runs with --cpu
        support = hardware.amd_build_support(f.card)
        if support == "yes" or (support == "unknown" and (f.vram or 0) >= CARD_LEAST):
            return "amd"
    if f.vendor == "intel" and (f.vram or 0) >= CARD_LEAST and "arc" in f.card.lower():
        return "intel"
    return "cpu"


def models_for(f: Facts, build: str, entries) -> tuple[list[str], dict[str, str]]:
    """(the models this computer gets, in order; the parts it does not get and why)."""
    if build == "cpu" or (build == THEIRS and f.vendor in ("none", "")):
        return ["lama-big"], dict.fromkeys(("people", "select", "change"), "card")
    if f.vram is None:  # a card whose memory could not be read: the middle set
        return ["lama-big", "wevisone-vl-2b-int8", "dreamshaper-8-inpainting"], {"people": "card"}
    hw = hardware.Hardware(f.card, int(f.vram * GB), None if f.ram is None else int(f.ram * GB), gpu_vendor=f.vendor)

    def runs(model: str) -> bool:
        return hardware.fit(catalog.by_id(entries, model), hw).level == hardware.COMFORTABLE

    roomy = f.ram is None or f.ram >= RAM_LEAST
    out, left = [], {}
    for part, choices in PARTS.items():
        large = part in ("people", "select")
        pick = next((m for m in choices if runs(m) and (roomy or not large or m.endswith("int8"))), None)
        if part == "small" or pick:
            out.append(pick or choices[0])
        else:
            slow = hardware.fit(catalog.by_id(entries, choices[0]), hw).level == hardware.OFFLOAD
            left[part] = "memory" if large and not roomy and runs(choices[0]) else "slow" if slow and roomy else "card"
    return out, left


def same_archive(one: str, other: str) -> bool:
    """Both builds come out of the same file: the one for the processor is NVIDIA's, started without a card."""
    return one == other or {one, other} == {"cpu", "nvidia"}


def archive_of(build: str, manifest) -> tuple[int, int]:
    """(bytes to download, bytes unpacked) of the engine's archive."""
    chosen = manifest.for_build(build)
    return chosen.archive_size, chosen.unpacked_bytes


def needs(f: Facts, build: str, models: Iterable[str], manifest, entries) -> tuple[int, int]:
    """(bytes to load, bytes the drive needs from now on). The archive stays until the engine has started once, before the
    models come, so the drive holds either both of the engine's forms or the engine with its models."""
    archive, unpacked = archive_of(build, manifest)
    models = [catalog.by_id(entries, m) for m in models]
    rest = sum(max(0, e.total_size - f.here.get(e.id, 0)) for e in models)
    if ENGINE in f.here and f.here[ENGINE] < 0:  # -1: it is there and works
        return rest, rest
    left = max(0, archive - f.here.get(ENGINE, 0))
    return left + rest, max(left + unpacked, unpacked + rest)


def place_problem(path: str) -> str:
    """Why the engine cannot work in this folder: letters (LaMa's file is opened by C's fopen), long, or ""."""
    if not path.isascii():
        return "letters"
    python = PureWindowsPath(path) / ENGINE_FOLDER / "python_embeded" / "python.exe"
    return "long" if windows_path_problem(Path(str(python)), "win32") else ""


def drive_of(f: Facts, place: str) -> Drive:
    """The drive a folder is on; one that was not asked about has no room that we know of."""
    inside = [d for d in f.drives if place.upper().startswith(d.root.upper())]
    return max(inside, key=lambda d: len(d.root), default=Drive(PureWindowsPath(place).anchor or "/", 0))


def places(f: Facts) -> list[tuple[Drive, str]]:
    """Where it may go: the usual folder, else one at the root of Windows' drive; then the other drives, most room first."""
    out = []
    for d in sorted((d for d in f.drives if d.usable or d.windows), key=lambda d: (not d.windows, -d.free)):
        usual = f.home if f.home[:3].upper() == d.root.upper() and not place_problem(f.home) else ""
        out.append((d, usual or d.root + d.folder + r"\ComfyUI"))
    return out


def decide(f: Facts, manifest, entries, place: str = "", build: str = "", skip: tuple[str, ...] = ()) -> Proposal:
    """``place``: the folder the person chose, or the engine's own once it is there; no other one is looked at then. ``build``: of the
    engine that is there (``THEIRS`` for somebody's own ComfyUI), else the one that suits the card. ``skip``: parts that this engine
    cannot run, whatever the card can do."""
    build = build or build_for(f)
    wanted, left = models_for(f, build, entries)
    wanted, left = [m for m in wanted if PART_OF[m] not in skip], {**dict.fromkeys(skip, "old"), **left}
    pc = 0 if f.photocraft else f.photocraft_bytes

    def fitting(d: Drive, keep: int, models) -> list[str]:
        """The parts that fit, taken in their order; one that does not is skipped, the smaller Select stands in for the large."""
        own = PHOTOCRAFT_ROOM if d.windows and not f.photocraft else 0
        got: list[str] = []
        for m in models:
            choices = PARTS["select"][PARTS["select"].index(m):] if PART_OF[m] == "select" else (m,)
            fits = next((c for c in choices
                         if d.free - own - needs(f, build, [*got, c], manifest, entries)[1] >= keep), None)
            if fits:
                got.append(fits)
            elif PART_OF[m] == "small":
                return []
        return got

    spots = [(drive_of(f, place), place)] if place else places(f)
    found = [(d, where, got) for d, where in spots
             if (got := fitting(d, KEEP_WINDOWS if d.windows else KEEP_OTHER, wanted))]
    if found:
        d, where, got = max(found, key=lambda x: len(x[2]))  # the first of the fullest: Windows' drive when it is one of them
    else:
        d, where = next(((d, w) for d, w in spots if d.windows or place), (Drive("C:\\", 0, True), f.home))
        got = fitting(d, KEEP_LEAST, wanted[:1])
    there = f.here.get(ENGINE, 0) < 0  # Smart App Control is no question any more for an engine that works
    stop = "sac" if f.sac == 1 and not there else "" if got else "room"
    for m in wanted:
        if not any(PART_OF[g] == PART_OF[m] for g in got):
            left[PART_OF[m]] = "room"
    load, need = needs(f, build, got or wanted[:1], manifest, entries)
    after = d.free - need - (PHOTOCRAFT_ROOM if d.windows and not f.photocraft else 0)
    least = manifest.min_driver(build)
    old = f.driver is not None and least is not None and f.driver < least
    lines = [key for key, on in (
        ("driver", old), ("room", "room" in left.values()), ("new-card", build in ("amd", "intel")),
        ("letters", not place and d.windows and place_problem(f.home) == "letters"), ("moved", not place and not d.windows and bool(got)),
        ("tight", d.windows and bool(got) and after < KEEP_WINDOWS), ("costs", f.metered is True),
        ("plug", f.plugged is False)) if on]
    # The sentence is about the computer; missing room is an amber line, so a small drive never makes a good card look weak.
    kind = ("small" if build == "cpu" or (build == THEIRS and f.vendor in ("none", "")) else
            "shared" if len(wanted) == 1 and build == "amd" else "small-card" if len(wanted) == 1 else
            "unread" if f.vram is None else "memory" if "memory" in left.values() else
            "most" if left.get("people") in ("card", "slow") else "all")
    return Proposal(build, where, tuple(got), left, kind, tuple(lines), pc + load, pc, need, d.said, d.free, stop, not there)


# ---- after the engine's own test ----------------------------------------------------------------------------------------------


def card_name(device: str) -> str:
    """The card in the engine's own words: "cuda:0 NVIDIA GeForce RTX 4060 : cudaMallocAsync" is an "NVIDIA GeForce RTX 4060". "" when
    it names none ("cpu", "mps")."""
    name = re.sub(r"^\w+(:\d+)?(\s+|$)", "", device.split(" : ", 1)[0].strip()) if re.match(r"^(cuda|xpu|hip|mps|cpu|privateuseone)\b", device) else device
    return name.strip()


def tested(f: Facts, device: str, memory: int) -> Facts:
    """The same computer as its engine found it. What it says about the card is the truth from now on (``memory`` in MB)."""
    name = card_name(device)
    return replace(f, card=name or f.card, vendor=hardware.vendor_from_name(name) or f.vendor, vram=memory / 1024 if memory else f.vram)


def after_test(f: Facts, build: str, models: Iterable[str], entries) -> tuple[dict[str, str], list[str]]:
    """What the engine's own test changes: (the parts of ``models`` that do not suit the card after all, and why; the models that do
    although nobody planned them)."""
    has = {PART_OF[m] for m in models if m in PART_OF}
    wanted, left = models_for(f, build, entries)
    return {part: why for part, why in left.items() if part in has}, [m for m in wanted if PART_OF[m] not in has]


def room(n: int, needed: bool = False) -> str:
    """Free room and room that is ``needed``, as a person says it: whole gigabytes from ten on. What is needed is rounded up, so that
    making as much room as it says is enough."""
    if n >= 999.5 * GB and not needed:
        return f"{n / GB / 1024:.1f} TB"
    if n >= 9.95 * GB:
        return f"{math.ceil(n / GB) if needed else round(n / GB)} GB"
    if n >= GB / 10:
        return f"{math.ceil(n / GB * 10) / 10 if needed else n / GB:.1f} GB"
    return f"{math.ceil(n / 1024**2)} MB"


# ---- times, as a person says them ------------------------------------------------------------------------------------------
IN_PLACE, OPENING = 180, 90  # seconds: putting the engine in place (74 s on a fast PC); installing PhotoCraft (a guess)


def seconds(n: int, mbit: float, share: float = 0.9) -> float:
    return n * 8 / (mbit * 1e6 * share)


def say(s: float) -> str:
    """Never seconds, never a false precision: whole minutes to ten, then fives, from an hour on halves."""
    m = s / 60
    if m < 1.5:
        return "a minute"
    if m < 10:
        return f"{round(m)} minutes"
    if m < 58:
        return f"{5 * round(m / 5)} minutes"
    half = max(2, round(m / 30))
    if half == 2:
        return "an hour"
    if half == 3:
        return "an hour and a half"
    return f"{half // 2} and a half hours" if half % 2 else f"{half // 2} hours"


def times(p: Proposal, mbit: float = 50) -> tuple[str, str]:
    """(all of it, until PhotoCraft opens with the sample) on a line of ``mbit``."""
    return say(seconds(p.load, mbit) + (IN_PLACE if p.engine else 0)), say(seconds(p.first, mbit) + (OPENING if p.first else 30))
