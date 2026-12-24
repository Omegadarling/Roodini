# SPDX-License-Identifier: Apache-2.0
"""What this computer is, asked once before the setup proposes anything: card, driver, memory, drives, Smart App Control.

Every question has a time limit and an "unknown", and none waits for another. No administrator rights, no window, nothing is
changed, and nothing is asked of a network drive or the internet."""

from __future__ import annotations

import ctypes
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, NamedTuple

from . import hardware, legacy
from .config import ENGINE_FOLDER, ENGINE_STATE_FILE
from .setup_plan import GB, Drive, Facts, place_problem, room

WINDOWS = sys.platform == "win32"
FIXED, NETWORK, REMOVABLE = 3, 4, 2  # GetDriveTypeW
UNPLUGS = (7, 12, 13)  # USB, SD, MMC: the bus tells what "fixed" does not, an external disk calls itself fixed too
FORMATS = ("NTFS", "ReFS")  # what Roodini proposes by itself
SMALL_FILES = ("FAT", "FAT16", "FAT32")  # these cannot hold a file of 4 GB
SMI = ("name", "memory.total", "compute_cap", "driver_version")


def together(questions: Mapping[str, Callable[[], Any]], wait: float) -> dict[str, Any]:
    """The answers that came within ``wait`` seconds, asked side by side. One that raises or hangs has none, and holds up nobody."""
    answers: dict[str, Any] = {}

    def ask(name: str, question: Callable[[], Any]) -> None:
        try:
            answers[name] = question()
        except Exception:  # noqa: BLE001 - "unknown" is an answer everywhere
            pass

    threads = [threading.Thread(target=ask, args=(name, question), name=f"Roodini asks {name}", daemon=True) for name, question in questions.items()]
    end = time.monotonic() + wait
    for t in threads:
        t.start()
    for t in threads:
        t.join(max(0.0, end - time.monotonic()))
    return dict(answers)


def look(wait: float = 3.0) -> Facts:
    """All facts, asked side by side; what does not answer within ``wait`` seconds stays unknown."""
    # The programs end themselves a little earlier, so that nothing is left running when the answer is given.
    got = together({"nvidia": lambda: nvidia_cards(wait * 0.9), "adapters": hardware.os_adapters, "apple": hardware.gpu_from_apple_silicon,
                    "ram": hardware.system_ram, "sac": smart_app_control, "drives": lambda: drives(wait * 0.9), "power": power,
                    "unpacks": lambda: unpacks(wait * 0.9), "runtime": runtime, "home": home}, wait)
    vendor, card, vram, capability, driver = the_card(got.get("nvidia"), got.get("adapters"), got.get("apple"))
    ram = got.get("ram")
    plugged, battery = got.get("power") or (None, None)
    return Facts(vendor=vendor, card=card, vram=vram, ram=ram / GB if ram else None, capability=capability, driver=driver, sac=got.get("sac"),
                 home=got.get("home") or "", drives=tuple(got.get("drives") or ()), plugged=plugged, battery=battery, unpacks=got.get("unpacks"),
                 runtime=got.get("runtime"))


# ---- the graphics card ------------------------------------------------------------------------------------------------------


class Card(NamedTuple):
    vendor: str  # as Facts.vendor
    name: str = ""
    vram: float | None = None  # GB
    capability: float | None = None
    driver: tuple[int, int] | None = None


def the_card(nvidia: list[Card] | None, adapters: list[hardware.Adapter] | None, apple: tuple[str, int, int] | None = None) -> Card:
    """The one card that will do the work, with everything about it from the same source: the strongest NVIDIA card, else the
    strongest the system lists. An old card beside a new one must not decide about the engine's build, even when it has more memory:
    the engine takes the faster one."""
    if nvidia:
        return max(nvidia, key=lambda c: (c.capability is None or c.capability >= 7.5, c.vram or 0))
    if apple:
        return Card("apple", apple[0], apple[1] / GB)
    best = hardware.pick_adapter(adapters)
    if best is not None:
        return Card(best.vendor, best.name, best.vram_bytes / GB if best.vram_bytes else None)
    return Card("" if adapters is None else "none")


def _smi(fields: tuple[str, ...], wait: float) -> list[list[str]]:
    """The lines nvidia-smi prints, cut into fields. Raises when there is none, or when it does not answer in time."""
    exe = shutil.which("nvidia-smi")
    if exe is None and WINDOWS:  # Windows' own folder, also where PATH was changed
        exe = os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "nvidia-smi.exe")
    if exe is None or not os.path.isfile(exe):
        raise FileNotFoundError("nvidia-smi")
    said = _run([exe, "--query-gpu=" + ",".join(fields), "--format=csv,noheader"], wait)
    if said.returncode:
        raise OSError(f"nvidia-smi ended with {said.returncode}")
    # From the right: a card's name may hold a comma, the numbers do not.
    return [[x.strip() for x in line.rsplit(",", len(fields) - 1)] for line in said.stdout.splitlines() if line.strip()]


def _run(command: list[str], wait: float) -> subprocess.CompletedProcess[str]:
    hidden = {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=wait, stdin=subprocess.DEVNULL, **hidden)


def _number(text: str) -> float | None:
    """The number a field begins with ("8188 MiB"); None for "[N/A]" and the like."""
    found = re.match(r"\d+(\.\d+)?", text)
    return float(found[0]) if found else None


def _version(text: str) -> tuple[int, int] | None:
    found = re.match(r"(\d+)\.(\d+)", text)
    return (int(found[1]), int(found[2])) if found else None


def nvidia_cards(wait: float = 2.7) -> list[Card]:
    cards = []
    for line in _smi(SMI, wait):
        if len(line) == len(SMI) and line[0]:
            name, memory, capability, driver = line
            mib = _number(memory)
            cards.append(Card("nvidia", name, mib / 1024 if mib else None, _number(capability), _version(driver)))
    return cards


def card(wait: float = 15.0) -> Card | None:
    """The NVIDIA card, asked with more patience than ``look`` has: in many laptops it sleeps, and takes some seconds to wake up. None
    when it does not answer this time either."""
    try:
        cards = nvidia_cards(wait)
    except (OSError, subprocess.SubprocessError):
        return None
    return the_card(cards, None) if cards else None


def driver_now() -> tuple[int, int] | None:
    """The NVIDIA driver that runs now."""
    try:
        return next(v for line in _smi(("driver_version",), 10.0) if (v := _version(line[0])))
    except (OSError, subprocess.SubprocessError, StopIteration):
        return None


# ---- Windows ------------------------------------------------------------------------------------------------------------------


def smart_app_control() -> int | None:
    """0 off, 1 on, 2 trying out; None where Windows does not have it."""
    if not WINDOWS:
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\CI\Policy") as key:
            value = winreg.QueryValueEx(key, "VerifiedAndReputablePolicyState")[0]
    except OSError:
        return None
    return value if value in (0, 1, 2) else None


def unpacks(wait: float = 2.7) -> bool | None:
    """Whether Windows' own tar.exe can open the engine's archive. The one of Windows 10 has no LZMA."""
    if not WINDOWS:
        return None
    said = _run([os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "tar.exe"), "--version"], wait)
    return "liblzma" in said.stdout


def runtime() -> bool | None:
    """Whether Windows has Microsoft's runtime for programs written in C++. Nearly every computer does: some program has brought it."""
    if not WINDOWS:
        return None
    folder = os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32")
    return all(os.path.isfile(os.path.join(folder, name)) for name in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"))


def home() -> str:
    """Where Roodini puts its engine when nothing speaks against it (comfy_setup.default_install_dir)."""
    return str(legacy.managed_engine_dir(os.environ))


class _Power(ctypes.Structure):
    _fields_ = [("line", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_ubyte), ("life", ctypes.c_ulong),
                ("full", ctypes.c_ulong)]


def power() -> tuple[bool | None, bool | None]:
    """(plugged in, there is a battery)."""
    if not WINDOWS:
        return None, None
    said = _Power()
    if not _kernel().GetSystemPowerStatus(ctypes.byref(said)):
        return None, None
    battery = None if said.flag == 255 else not said.flag & 128
    return {0: False, 1: True}.get(said.line), battery


def metered(wait: float = 20.0) -> bool | None:
    """Whether Windows holds this connection for one that costs money by the gigabyte. It takes about three seconds, so it is asked
    on the side. Only Windows' own setting is read; nothing is sent."""
    if not WINDOWS:
        return None
    script = ("[void][Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime];"
              "$p=[Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile();"
              "if($p){$p.GetConnectionCost().NetworkCostType}")
    try:
        said = _run([os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), r"System32\WindowsPowerShell\v1.0\powershell.exe"),
                     "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script], wait).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return {"Unrestricted": False, "Fixed": True, "Variable": True}.get(said)


_dlls: dict[str, Any] = {}


def _kernel() -> Any:
    """kernel32 with the types of what is called here: a copy of our own, because ctypes shares the usual one with everybody."""
    if "kernel32" not in _dlls:
        from ctypes import wintypes as t

        k = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        k.CreateFileW.restype = t.HANDLE
        k.CreateFileW.argtypes = [t.LPCWSTR, t.DWORD, t.DWORD, t.LPVOID, t.DWORD, t.DWORD, t.HANDLE]
        k.DeviceIoControl.argtypes = [t.HANDLE, t.DWORD, t.LPVOID, t.DWORD, t.LPVOID, t.DWORD, ctypes.POINTER(t.DWORD), t.LPVOID]
        k.CloseHandle.argtypes = [t.HANDLE]
        k.GetVolumeInformationW.argtypes = [t.LPCWSTR, t.LPWSTR, t.DWORD, t.LPVOID, t.LPVOID, t.LPVOID, t.LPWSTR, t.DWORD]
        k.GetDriveTypeW.argtypes = [t.LPCWSTR]
        k.QueryDosDeviceW.argtypes = [t.LPCWSTR, t.LPWSTR, t.DWORD]
        _dlls["kernel32"] = k
    return _dlls["kernel32"]


# ---- drives --------------------------------------------------------------------------------------------------------------------


class Volume(NamedTuple):
    """What Windows knows about a drive letter. None: it did not say."""

    kind: int  # GetDriveTypeW
    format: str | None = None  # NTFS, exFAT ...
    bus: int | None = None  # STORAGE_BUS_TYPE of the disk under it


def drives(wait: float = 2.7) -> list[Drive]:
    """The drives inside this computer, Windows' own first. A disk that sleeps answers late: then the others are here without it."""
    if not WINDOWS:
        return [whole_disk()]
    system = system_drive()
    letters = [f"{chr(65 + i)}:\\" for i in range(26) if _kernel().GetLogicalDrives() >> i & 1]
    # Fixed ones only: a network drive that is away would hold everything up, and nothing here is asked of it.
    fixed = [root for root in letters if _kernel().GetDriveTypeW(root) == FIXED]
    got = together({root: lambda root=root: _drive(root, root == system) for root in fixed}, wait)
    return sorted((d for d in got.values() if d), key=lambda d: (not d.windows, d.root))


def system_drive() -> str:
    return (os.environ.get("SYSTEMDRIVE") or "C:")[:2].upper() + "\\"


def _drive(root: str, windows: bool) -> Drive | None:
    if _alias(root):
        return None
    said = volume(root)
    fits = said.format in FORMATS and said.bus is not None and said.bus not in UNPLUGS
    return Drive(root, free_on(root) or 0, windows, windows or fits, folder=own_folder(root) if windows else "Roodini")


def own_folder(root: str) -> str:
    """Roodini's folder at the root of Windows' drive. It is for the account that made it (comfy_setup.only_mine), so a second one
    of this computer gets one of its own."""
    for name in ("Roodini", *(f"Roodini-{n}" for n in range(2, 10))):
        if not (folder := Path(root + name)).exists() or _can_write(folder):
            return name
    return "Roodini"


def _alias(root: str) -> bool:
    """A letter that somebody gave to a folder (``subst``). It is gone after the next start of Windows."""
    name = ctypes.create_unicode_buffer(1024)
    return bool(_kernel().QueryDosDeviceW(root[:2], name, 1024)) and name.value.startswith("\\??\\")


def volume(root: str) -> Volume:
    k = _kernel()
    kind = k.GetDriveTypeW(root)
    if kind == NETWORK:
        return Volume(kind)
    k.SetThreadErrorMode(0x8001, None)  # no "There is no disk in the drive" window for an empty card reader
    fs = ctypes.create_unicode_buffer(64)
    known = k.GetVolumeInformationW(root, None, 0, None, None, None, fs, 64)
    return Volume(kind, fs.value if known else None, _bus(root))


def _bus(root: str) -> int | None:
    """STORAGE_DEVICE_DESCRIPTOR.BusType of the disk under a drive letter. Opened without any access, so it needs no rights."""
    k = _kernel()
    handle = k.CreateFileW("\\\\.\\" + root[:2], 0, 3, None, 3, 0, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        return None
    try:
        ask, answer, size = ctypes.create_string_buffer(12), ctypes.create_string_buffer(1024), ctypes.c_ulong()
        known = k.DeviceIoControl(handle, 0x2D1400, ask, 12, answer, 1024, ctypes.byref(size), None)  # StorageDeviceProperty
        return int.from_bytes(answer.raw[28:32], "little") if known and size.value >= 32 else None
    finally:
        k.CloseHandle(handle)


def whole_disk(folder: Path | None = None) -> Drive:
    """macOS and Linux: the volume a folder is on, the person's own one or ``folder``, under the name people know it by."""
    spot = folder or Path.home()
    while not os.path.ismount(spot) and spot != spot.parent:
        spot = spot.parent
    name = str(spot)
    if sys.platform == "darwin":
        name = next((p.name for p in Path("/Volumes").glob("*") if p.is_symlink() and p.resolve() == Path("/")), "Macintosh HD") if name in (
            "/", "/System/Volumes/Data") else spot.name
    return Drive(str(spot), free_on(str(spot)) or 0, True, True, name)


def free_on(path: str | Path) -> int | None:
    """Bytes this person may still write there; None when nobody can say. The folder need not exist yet."""
    try:
        return shutil.disk_usage(_nearest(Path(path))).free
    except OSError:
        return None


def _nearest(path: Path) -> Path:
    """The folder, or the nearest one above it that is there."""
    for p in (path, *path.parents):
        if p.is_dir():
            return p
    raise FileNotFoundError(str(path))


# ---- one folder -----------------------------------------------------------------------------------------------------------------


def check_place(folder: str, need: int) -> tuple[str, dict[str, str]]:
    """("", {"path": …}) when the engine can live in ``folder``, else a key of ``setup_words.PLACE_NO`` and its blanks. The folder to
    use is always the blank ``path``: ``D:\\`` becomes ``D:\\Roodini\\ComfyUI``, and so does a folder with other things in it. What
    cannot be found out forbids nothing."""
    path = _whole(folder)
    if WINDOWS:  # before anything is looked at there: a computer that is away lets one wait
        spot = Volume(NETWORK) if str(path).startswith("\\\\") else volume(path.anchor)
        if spot.kind == NETWORK:
            return "network", {"path": str(path)}
    path = Path(engine_place(str(path)))
    said = {"path": str(path)}
    if WINDOWS and (spot.kind == REMOVABLE or spot.bus in UNPLUGS):
        return "usb", said
    cloud = cloud_name(path)
    if cloud:
        return "cloud", {**said, "name": cloud}
    if WINDOWS:
        if spot.format in SMALL_FILES:
            return "format", said
        problem = place_problem(str(path))
        if problem == "letters":
            return "letters", {**said, "letter": next(c for c in str(path) if not c.isascii())}
        if problem:
            return problem, said
    free = free_on(path)
    if free is not None and free < need:
        return "room", {**said, "free": room(free), "n": room(need, needed=True)}
    return ("" if _can_write(path) else "write"), said


def _whole(folder: str) -> Path:
    return Path(os.path.abspath(os.path.expanduser(str(folder).strip().strip('"'))))


def engine_place(folder: str) -> str:
    """The folder for the engine when somebody points at ``folder``. Never among other things, and never where a ComfyUI of the
    person's own lies: the engine's folder is Roodini's, and is taken away again with it. The file with the engine's state tells one
    of ours; a ``ComfyUI_windows_portable`` alone does not."""
    path = _whole(folder)
    if path.name == ENGINE_FOLDER:
        path = path.parent
    try:
        there = {p.name for p in path.iterdir()}
    except OSError:
        there = set()
    if path != path.parent and (not there or ENGINE_STATE_FILE in there or path in legacy.managed_engine_dirs()):
        return str(path)
    if path.name.lower() == "roodini":
        return str(path / "ComfyUI")
    return str(path / "Roodini" / "ComfyUI")


def _can_write(path: Path) -> bool:
    """Try it, and leave nothing behind. Not with tempfile: on Windows that goes on trying in a folder one may not write to."""
    made: list[Path] = []
    probe = path / f".roodini-{os.getpid()}.tmp"
    try:
        made = [p for p in (path, *path.parents) if not p.exists()]  # the deepest first
        path.mkdir(parents=True, exist_ok=True)
        probe.write_bytes(b"")
        return True
    except OSError:
        return False
    finally:
        for undo in (probe.unlink, *(p.rmdir for p in made)):  # only folders that were not there before, and rmdir takes empty ones only
            try:
                undo()
            except OSError:
                pass


def cloud_name(path: Path) -> str:
    """Who copies this folder to the internet, "" when nobody is known to."""
    try:
        spot = _nearest(path)
    except OSError:
        return ""
    if WINDOWS:
        try:
            said = ctypes.create_string_buffer(2048)
            size = ctypes.c_ulong()
            # CF_SYNC_ROOT_INFO_PROVIDER: a status of four bytes, then the name. Every program that uses Windows' cloud files is known.
            if ctypes.WinDLL("cldapi").CfGetSyncRootInfoByPath(ctypes.c_wchar_p(str(spot)), 2, said, 2048, ctypes.byref(size)) == 0:  # type: ignore[attr-defined]
                return said.raw[4:516].decode("utf-16-le", "replace").split("\0")[0] or "a cloud service"
        except OSError:
            pass  # Windows before 1709
    real = os.path.normcase(os.path.abspath(spot))
    for root, name in _cloud_folders():
        root = os.path.normcase(os.path.abspath(root))
        if real == root or real.startswith(root.rstrip(os.sep) + os.sep):
            return name
    return ""


def _cloud_folders() -> list[tuple[str, str]]:
    """Folders of programs that do not use Windows' cloud files, by what they write down themselves."""
    out = [(os.environ[key], "OneDrive") for key in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial") if os.environ.get(key)]
    for base in (os.environ.get("APPDATA"), os.environ.get("LOCALAPPDATA"), str(Path.home() / ".dropbox")):
        try:
            said = json.loads((Path(base or "") / ("info.json" if base and base.endswith(".dropbox") else "Dropbox/info.json")).read_text(encoding="utf-8"))
            out += [(str(account["path"]), "Dropbox") for account in said.values() if account.get("path")]
        except (OSError, ValueError, AttributeError, TypeError):
            continue
    people = Path.home()
    return [*out, (str(people / "iCloudDrive"), "iCloud"), (str(people / "My Drive"), "Google Drive"), (str(people / "Google Drive"), "Google Drive")]


# ---- which system -----------------------------------------------------------------------------------------------------------------


def system() -> str:
    """win32, where Roodini puts an engine in place; intel_mac, where none runs; comfy: the person installs ComfyUI's own app."""
    if WINDOWS:
        return "win32"
    if sys.platform == "darwin" and platform.machine() != "arm64":
        try:  # a Python for Intel on an Apple chip says "x86_64" too
            if _run(["sysctl", "-n", "hw.optional.arm64"], 5.0).stdout.strip() != "1":
                return "intel_mac"
        except (OSError, subprocess.SubprocessError):
            return "intel_mac"
    return "comfy"
