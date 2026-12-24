# SPDX-License-Identifier: Apache-2.0
"""Why the AI engine did not start, in one word that the setup has a screen for; and what a ComfyUI folder is good for.

Windows writes its messages in the person's language. Only numbers and the English texts of Python, PyTorch and ComfyUI are
read here. What carries neither ("DLL load failed while importing ...") is settled by asking Windows: did it refuse one of the
engine's files a moment ago, is a file of Microsoft's runtime missing, is one of the engine's own files gone?

A healthy start also says things that look like trouble: parts it has no use for on this computer, and other people's add-ons
that do not load. Neither counts, in a healthy log or in one that ends badly."""

from __future__ import annotations

import errno
import html
import os
import re
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from . import engine_folder
from .config import ENGINE_FOLDER, comfy_layout, engine_state, raw_layout

NEEDED_ADD_ON = "comfyui-inpaint-nodes"  # LaMa runs in it
OUR_ADD_ONS = (NEEDED_ADD_ON, "roodini-nodes", "openfill-nodes")
SELECT_NEEDS = (0, 45)  # the first ComfyUI with the node Select uses

_COLOUR = re.compile(r"\x1b\[[0-9;]*m")
_DEVICE = re.compile(r"^(?:\[\w+\] )?Device: (.+?)(?: : .*)?$", re.M)
_CALM = re.compile(r"^\[(?:INFO|DEBUG|DETAIL)\]|Found comfy_kitchen backend|OpenGL_accelerate")
_ADD_ON_FAILED = re.compile(r"Cannot import (.+?) module for custom nodes: ?(.*)")
_LISTED = re.compile(r"\d seconds( \(IMPORT FAILED\))?: (.+?)\s*$", re.M)
_RAISED = re.compile(r"^(?:\[\w+\] )?((?:\w+\.)*\w*(?:Error|Exception|Exit|Interrupt)\b.*)$", re.M)
# PyTorch about a card it has no code for, in the words of its older and its newer versions.
_NO_CODE = re.compile(r"^\W*(?:Found GPU(?P<n>\d+) )?(?P<card>\S.*?) (?:with CUDA capability sm_\d+ is not compatible|"
                      r"which is of cuda capability)", re.M)

CARD = ("driver", "nocard", "oldcard")  # what the processor can stand in for
# The first that fits, wherever the engine wrote it. Windows' own words for the first come in every language; its numbers for
# "this policy does not let me" are 4550 to 4559.
RULES = (
    ("sac", r"(?:WinError|os error) 455\d\b|Application Control policy"),
    ("virus", r"(?:WinError|os error) 22[56]\b|contains a virus or potentially unwanted"),
    ("driver", r"NVIDIA driver on your system is too old"),
    # The last three: the card is there but does not answer, most often because the computer was not restarted after its driver
    # was installed.
    ("nocard", r"Found no NVIDIA driver|Torch not compiled with CUDA enabled|No (?:CUDA|HIP|XPU) (?:GPUs|devices) are available|"
               r"(?:CUDA|HIP) driver initialization failed|(?:CUDA|HIP) unknown error|Unexpected error from (?:cuda|hip)GetDeviceCount"),
    ("pagefile", r"(?:WinError|os error) 1455\b|paging file is too small|\bMemoryError\b|not enough memory|out of memory"),
    ("oldcard", r"no kernel image is available|hipErrorNoBinaryForGpu"),
    ("disk", r"(?:WinError|os error) 112\b|Errno 28\b|No space left on device"),
    ("port", r"error while attempting to bind on address|WinError 100(?:13|48)\b"),
)
_LIBRARY = re.compile(r"WinError (?:126|127|193|1114)\b|DLL load failed|or one of its dependencies")
_HALF = re.compile(r"No module named|cannot import name|can't open file .*main\.py")
_CRASH = re.compile(r"access violation|Windows fatal exception|0xC0000005|\b3221225477\b", re.I)
# How a program ends that Windows itself stopped: the numbers are the same in every language.
_ENDS = {
    **dict.fromkeys(range(0xC0E90001, 0xC0E90010), "sac"), 0xC0000428: "sac", 0xC0000017: "pagefile", 0xC000012D: "pagefile",
    0xC0000135: "library", 0xC0000138: "library", 0xC0000139: "library", 0xC000007B: "library", 0xC0000142: "library",
    0xC0000005: "crash", 0xC0000374: "crash", 0xC0000409: "crash", 0xC00000FD: "crash",
}
_NO_SUCH_INSTRUCTION = 0xC000001D


def clean(log: str) -> str:
    """A log without its colours, for comparing."""
    return _COLOUR.sub("", log).replace("\r\n", "\n").replace("\r", "\n")


def device(log: str) -> str:
    """What the engine computes on: "cuda:0 NVIDIA GeForce RTX 4060", "cpu", or "" when it did not get that far."""
    found = _DEVICE.search(clean(log))
    return found[1].strip() if found else ""


def memory(log: str) -> tuple[int, int]:
    """(MB of the graphics card, MB of the computer) as the engine sees them; (0, 0) when it did not get that far. Without a
    card the first number is the computer's memory as well."""
    found = re.search(r"Total VRAM (\d+) MB, total RAM (\d+) MB", clean(log))
    return (int(found[1]), int(found[2])) if found else (0, 0)


def reason(log: str, code: int | None, folder: Path, *, card: bool, add_ons: bool = True) -> tuple[str, str]:
    """(the reason, a detail for Details); ("", "") when nothing is wrong. ``log`` is what the engine wrote since this start,
    ``code`` how it ended (None: it still runs or was stopped), ``folder`` its ComfyUI folder, ``card``: it was to use the
    graphics card. ``add_ons``: Roodini's own must be in it."""
    text, folder = clean(log), Path(folder)
    if code == 0 and device(text):
        return _finished(text, folder, card, add_ons)
    said = "\n".join(_own_lines(text))
    for name, pattern in RULES:
        found = None if name in CARD and not card else re.search(pattern, said, re.I)
        if found:
            return _card_or_code(name, folder), _line(said, found.start())
    number = (code or 0) & 0xFFFFFFFF
    ends, how, last = _ENDS.get(number, ""), f"it ended with {number:#x}", _last_error(said)
    if ends in ("sac", "pagefile"):
        return ends, how
    if _LIBRARY.search(last) or ends == "library":
        return _library(folder, last or how)
    if _HALF.search(last):
        return _taken(folder, "halfdone", last)
    crash, no_code = _CRASH.search(said), _NO_CODE.search(text) if card else None
    if no_code:
        return _card_or_code("oldcard", folder), _line(text, no_code.start("card"))
    if crash or ends == "crash":
        return _taken(folder, "crash", _line(said, crash.start()) if crash else how)
    if number == _NO_SUCH_INSTRUCTION:
        return "unknown", "this processor does not know an instruction the engine uses (0xc000001d)"
    return _taken(folder, "unknown", last or next((line for line in reversed(said.splitlines()) if line.strip()), "")[:300])


def from_error(err: OSError) -> tuple[str, str]:
    """The same for what Windows answered Roodini itself, when it started a program or wrote a file."""
    number, detail = getattr(err, "winerror", None) or 0, str(err)[:300]
    if number // 10 == 455:
        return "sac", detail
    known = {225: "virus", 226: "virus", 1455: "pagefile", 8: "pagefile", 14: "pagefile", 112: "disk", 39: "disk",
             193: "damaged"}
    if number in known or err.errno == errno.ENOSPC:
        return known.get(number, "disk"), detail
    return "damaged" if isinstance(err, FileNotFoundError) else "unknown", detail


def _finished(text: str, folder: Path, card: bool, add_ons: bool) -> tuple[str, str]:
    """The engine came to its end. Does it use the card, and are Roodini's add-ons in it?"""
    on = device(text)
    if card and on.lower().startswith("cpu"):
        return "nocard", "Device: cpu"
    for old in _NO_CODE.finditer(text) if card else ():  # said about every card in the computer, also the one beside
        if old["card"] in on or (old["n"] is not None and on.startswith(f"cuda:{old['n']} ")):
            return _card_or_code("oldcard", folder), _line(text, old.start("card"))
    if not add_ons:
        return "", ""
    listed = {re.split(r"[\\/]", path)[-1]: bool(failed) for failed, path in _LISTED.findall(text)}
    broken = next((name for name in OUR_ADD_ONS if listed.get(name)), "")
    if not broken and NEEDED_ADD_ON in listed:
        return "", ""
    why = next((why for path, why in _ADD_ON_FAILED.findall(text) if broken and re.split(r"[\\/]", path)[-1] == broken), "")
    detail = f"{broken}: {why or 'it did not load'}" if broken else f"{NEEDED_ADD_ON} was not loaded"
    sure = next((name for name, pattern in RULES if name not in CARD and re.search(pattern, why, re.I)), "")
    if sure:
        return sure, detail
    return _library(folder, detail) if _LIBRARY.search(why) else _taken(folder, "damaged", detail)


def _own_lines(text: str) -> list[str]:
    """What is left of a log without its calm lines and without the troubles of add-ons that are not Roodini's."""
    out: list[str] = []
    for line in text.splitlines():
        if _CALM.search(line):
            continue
        out.append(line)
        failed = _ADD_ON_FAILED.search(line)
        if failed and re.split(r"[\\/]", failed[1])[-1] not in OUR_ADD_ONS:
            begins = [i for i, before in enumerate(out) if "Traceback (most recent call last)" in before]
            records = [i for i in begins if out[i].startswith("[")]  # one record can hold a chain of them
            del out[(records or begins or [len(out) - 1])[-1]:]
    return out


def _last_error(said: str) -> str:
    """The exception a program ended with: the line below its last traceback."""
    at = said.rfind("Traceback (most recent call last)")
    if at >= 0:
        below = said[at:].splitlines()[1:]
        return next((line.strip()[:300] for line in below if line.strip() and not line[0].isspace()), "")
    found = _RAISED.findall(said) or re.findall(r".*can't open file .*", said)
    return found[-1].strip()[:300] if found else ""


def _line(text: str, at: int) -> str:
    return text[text.rfind("\n", 0, at) + 1:].split("\n", 1)[0].strip()[:300]


def _card_or_code(name: str, folder: Path) -> str:
    """Only the build for new NVIDIA cards has a sister for older ones. For any other build a card it has no code for is one it
    cannot see."""
    return "nocard" if name == "oldcard" and _build(folder) != "nvidia" else name


def _build(folder: Path) -> str:
    """Which build the engine is: as noted when it was put in place, else as its PyTorch says."""
    noted = engine_state(folder.parent).get("build")
    if noted:
        return "nvidia" if noted == "cpu" else str(noted)
    try:
        version = (folder / engine_folder.PYTHON / "Lib" / "site-packages" / "torch" / "version.py").read_text(encoding="utf-8")
    except (OSError, ValueError):
        return "nvidia"
    made_for = re.search(r"\+(cu|rocm|xpu|cpu)(\d*)", version)
    if made_for is None or (made_for[1] == "cu" and int(made_for[2] or 0) >= 130):
        return "nvidia"
    return {"cu": "cu126", "rocm": "amd", "xpu": "intel"}.get(made_for[1], "nvidia")


def _library(folder: Path, line: str) -> tuple[str, str]:
    """A library did not load, and nobody says why."""
    refused = refused_files(folder)
    if refused:
        return "sac", f"Windows refused {', '.join(refused[:3])}"
    missing = missing_runtime()
    if missing:
        return "runtime", f"missing in Windows: {', '.join(missing)}"
    if smart_app_control() == 1:
        return "sac", line
    return _taken(folder, "damaged", line, asked=True)


def _taken(folder: Path, otherwise: str, line: str, asked: bool = False) -> tuple[str, str]:
    """``otherwise``, unless Windows refused one of the engine's files or something took one away."""
    refused = [] if asked else refused_files(folder)
    if refused:
        return "sac", f"Windows refused {', '.join(refused[:3])}"
    try:
        gone = engine_folder.gone(folder)
    except OSError:
        gone = []  # nobody can look into it just now
    return ("scanner", taken_away(gone)) if gone else (otherwise, line)


def taken_away(names: Iterable[str]) -> str:
    names = list(names)
    files = "1 file is" if len(names) == 1 else f"{len(names)} files are"
    return f"{files} gone again: {', '.join(names[:3])}{', ...' if len(names) > 3 else ''}"


# ---- what Windows knows ------------------------------------------------------------------------------------------------


def _system32() -> Path:
    return Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"


def refused_files(folder: str | Path, minutes: int = 10) -> list[str]:
    """Files of ``folder`` that Windows refused to load in the last minutes: its own list names them (event 3077), and
    everybody may read it."""
    if sys.platform != "win32":
        return []
    lately = f"*[System[(EventID=3077) and TimeCreated[timediff(@SystemTime) <= {minutes * 60000}]]]"
    try:
        answer = subprocess.run(
            [str(_system32() / "wevtutil.exe"), "qe", "Microsoft-Windows-CodeIntegrity/Operational", f"/q:{lately}",
             "/c:50", "/rd:true", "/f:xml"],
            capture_output=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return []
    # The list says \Device\HarddiskVolume3\... instead of C:\..., so only the end of the way to the folder is compared.
    way = Path(folder)
    tail = "\\".join(["", *way.parts[1 if way.anchor else 0:][-2:], ""]).lower()
    names = re.findall(r"<Data Name=['\"]File ?Name['\"]>([^<]+)<", answer.stdout.decode("utf-8", "replace"), re.I)
    files = [html.unescape(name) for name in names]
    return list(dict.fromkeys(name.rsplit("\\", 1)[-1] for name in files if tail in name.lower()))


def missing_runtime() -> list[str]:
    """The files of Microsoft's Visual C++ runtime that Windows does not have."""
    if sys.platform != "win32":
        return []
    names = ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll")
    return [name for name in names if not (_system32() / name).is_file()]


def smart_app_control() -> int | None:
    """0 off, 1 on, 2 trying out; None where Windows does not have it."""
    if sys.platform != "win32":
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\CI\Policy") as key:
            return int(winreg.QueryValueEx(key, "VerifiedAndReputablePolicyState")[0])
    except (OSError, ValueError):
        return None


# ---- somebody's own ComfyUI --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Found:
    kind: str  # good, old (runs, but Select needs a newer one), nothing (no ComfyUI here), no-python (none of its own)
    path: str = ""  # the folder to use: the one that was chosen, or one level up from an inner "ComfyUI"
    version: str = ""


def look_at(folder: str | Path) -> Found:
    """What a folder with somebody's ComfyUI is good for. Reads only. People choose the folder above or inside the right one,
    or the file main.py itself, so those are looked at too."""
    root = Path(folder)
    if root.suffix.lower() == ".py":
        root = root.parent
    inner = root / "ComfyUI"
    places = (root, root.parent, root / ENGINE_FOLDER, inner, inner / ENGINE_FOLDER)
    without = ""
    for place in places:
        if place == root.parent and root.name.lower() not in ("comfyui", engine_folder.PYTHON):
            continue  # a neighbour of the chosen folder is not what was meant
        try:
            layout = comfy_layout(place)
            if layout is None or not _is_comfyui(layout["main"].parent):
                continue
            if raw_layout(place.parent) is not None and comfy_layout(place.parent) is None:
                continue  # inside an engine that Roodini is still putting in place
        except OSError:
            continue  # Windows does not let anybody look in there
        if own_python(place):
            version = version_of(layout["main"].parent)
            return Found("good" if _numbers(version) >= SELECT_NEEDS else "old", str(place), version)
        without = without or str(place)
    return Found("no-python", without, version_of(Path(without))) if without else Found("nothing")


def too_old_for_select(folder: str | Path) -> bool:
    """The ComfyUI in this folder says that it is older than Select needs. False where it does not say."""
    layout = comfy_layout(folder)
    inner = layout["main"].parent if layout is not None else None
    return inner is not None and (inner / "comfyui_version.py").is_file() and _numbers(version_of(inner)) < SELECT_NEEDS


def own_python(folder: str | Path) -> bool:
    """This ComfyUI has a Python of its own. Without one Roodini's would run it, which has no PyTorch."""
    layout = raw_layout(folder)
    return layout is not None and Path(layout["python"]).is_relative_to(folder)


def _is_comfyui(inner: Path) -> bool:
    """Many programs have a main.py."""
    return (inner / "comfy").is_dir() or (inner / "comfyui_version.py").is_file() or (inner / "folder_paths.py").is_file()


def version_of(inner: str | Path) -> str:
    """ComfyUI's version from its own file, read as text. The ones before January 2025 have none."""
    try:
        text = (Path(inner) / "comfyui_version.py").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "0.2 or older"
    found = re.search(r"__version__\s*=\s*['\"]([0-9][^'\"]*)", text)
    return found[1] if found else "0.2 or older"


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version.split(" ")[0])[:2])
