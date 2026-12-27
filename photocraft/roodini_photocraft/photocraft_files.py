# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""PhotoCraft itself: where it is, the newest one, whose signature it carries, and how it is installed without a question.

There is one search for it (``find``). The window before PhotoCraft, the companion and the installers all ask here, so
they never mean two different copies. Nothing here has a window; what waits for the network or for Windows Installer is
called on a thread of its own."""

from __future__ import annotations

import http.client
import json
import os
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from roodini import downloads
from roodini.downloads import DownloadError

from . import places, profiles

OLDEST = (0, 24, 0)  # every command Roodini uses is in its list
SIGNER = "Learning Machines Inc"
REPO = "https://github.com/storytold/photocraft"
PAGE = "https://getartcraft.com/apps/photocraft"  # where its makers send newcomers
USER_AGENT = "Roodini"
EXE = places.PHOTOCRAFT_EXE
# photocraft.exe's component in PhotoCraft's Windows installer (packaging: photocraft.wxs): the same in every version.
COMPONENT = "{A6DE41B7-A80F-4C59-A17E-BB68065BF67E}"
UPGRADE = "{D9660F32-2D0A-4ABE-B73D-17BE25F1542C}"  # and what all its versions share
CHOSEN_FILE = "photocraft-path.txt"  # in the profile: the copy picked by hand ("Choose where it is")
OWN_FOLDER = places.PHOTOCRAFT  # in Roodini's program folder: the copy without an installer that Roodini unpacked
PORTABLE, DATA_FOLDER = "portable.txt", places.PHOTOCRAFT_DATA  # beside photocraft.exe: "keep the settings here", and these
# What Windows Installer ends with.
DONE = (0, 3010, 1641)  # the last two: some files are replaced when Windows starts the next time
CANCELLED, BUSY = 1602, 1618  # BUSY: another installation runs
NOT_ALLOWED = (1625, 1925, 1303)  # this computer's rules forbid installers, or want an administrator

Say = Callable[[int, int], None]  # bytes that are here, bytes in all
__all__ = ["DownloadError", "Found", "Release", "choose", "fetch", "find", "install", "newest", "signed_by", "tidy", "too_old",
           "tried", "unpack_portable", "why_not"]


@dataclass(frozen=True)
class Found:
    path: Path
    version: tuple[int, ...] = ()  # () when it could not be read
    everyone: bool = False  # installed for everyone: changing it needs an administrator


@dataclass(frozen=True)
class Release:
    version: tuple[int, ...]
    file: str
    url: str
    size: int
    sha256: str


def numbers(text: str) -> tuple[int, ...]:
    """The first version in ``text`` ("photocraft-0.24.6-windows-x64" -> (0, 24, 6)), () without one. Versions are
    compared as these numbers: as text, 0.9 would be newer than 0.24."""
    match = re.search(r"\d+(?:\.\d+)+", text)
    return tuple(int(n) for n in match[0].split(".")[:4]) if match else ()


def words(version: Iterable[int]) -> str:
    return ".".join(str(n) for n in version)


def too_old(found: Found) -> bool:
    """Older than Roodini needs. One whose version cannot be read is not: not knowing never forbids."""
    return bool(found.version) and found.version < OLDEST


# where it is ----------------------------------------------------------------------------------------------------------


def find(chosen: Path | None = None) -> Found | None:
    """The PhotoCraft to use on this computer, or None: the first of ``candidates`` that is new enough, else the first
    there is. ``chosen``: one picked by hand just now; else the one kept in the profile is looked at first."""
    first = None
    for path in dict.fromkeys(candidates(chosen)):
        found = _look_at(path)
        if found is not None:
            if not too_old(found):
                return found
            first = first or found
    return first


def candidates(chosen: Path | None = None) -> list[Path]:
    """Every place PhotoCraft can be in, best first."""
    picked = chosen or chosen_before(profiles.default_profile())
    out = [picked] if picked else []
    for name in (os.environ.get("PHOTOCRAFT_BIN"), "photocraft"):
        on_path = shutil.which(name) if name else None
        if on_path:
            out.append(Path(on_path))
    home = Path.home()
    if sys.platform == "win32":
        return out + windows_places(home)
    return out + (_mac_places(home) if sys.platform == "darwin" else _linux_places(home))


def _look_at(path: Path) -> Found | None:
    """The PhotoCraft at ``path`` with its version; None when there is none, or a nightly one: that build has no control
    channel, so Roodini cannot reach it."""
    try:
        if not path.is_file() or not os.access(path, os.X_OK):
            return None
    except OSError:  # a path Windows refuses to look at
        return None
    if sys.platform != "win32":
        return Found(path, _bundle_version(path) if sys.platform == "darwin" else _folder_version(path))
    name, version = file_info(path)
    if "nightly" in f"{name} {version}".casefold():
        return None
    return Found(path, numbers(version), _for_everyone(path))


def chosen_before(profile: Path) -> Path | None:
    """The copy that was picked by hand, as long as it is there."""
    try:
        text = (Path(profile) / CHOSEN_FILE).read_text(encoding="utf-8").strip()
        return Path(text) if text and Path(text).is_file() else None
    except (OSError, ValueError):
        return None


def choose(profile: Path, path: Path) -> None:
    """Keep the copy that was picked by hand."""
    Path(profile).mkdir(parents=True, exist_ok=True)
    (Path(profile) / CHOSEN_FILE).write_text(str(path), encoding="utf-8")


def _newest_first(paths: Iterable[Path], name: Callable[[Path], str]) -> list[Path]:
    return sorted(paths, key=lambda path: (numbers(name(path)), str(path)), reverse=True)


def windows_places(home: Path) -> list[Path]:
    """Every place photocraft.exe can be on Windows, best first: where Windows Installer says it is, the registry, the
    folders of PhotoCraft's installers, the copy Roodini unpacked, and the portable zip, unpacked. Its installer
    suggests "Only for me": then the program is in this user's Programs folder and its registry keys are this user's,
    not everyone's."""
    local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
    everyone = _program_files()
    installed = installer_path()
    out = [Path(installed)] if installed else []
    out += [Path(path) for path in registry_paths()]
    out.append(local / "Programs" / "ArtCraft" / "PhotoCraft" / EXE)  # since 0.17, for this user
    out += [folder / "ArtCraft" / "PhotoCraft" / EXE for folder in everyone]  # since 0.17, for everyone
    out += [folder / "PhotoCraft" / EXE for folder in (*everyone, local / "Programs")]  # up to 0.16
    out.append(own_folder() / EXE)
    cloud = os.environ.get("ONEDRIVE")
    moved = [Path(cloud) / name for name in ("Desktop", "Documents")] if cloud else []
    unpacked: list[Path] = []
    for folder in (home / "Downloads", home / "Desktop", home / "Documents", *moved, home, Path("C:/"), Path("C:/AI")):
        try:
            if folder.is_dir():  # "Extract All" puts the zip's own folder into another one of the same name
                unpacked += folder.glob(f"photocraft*/{EXE}")
                unpacked += folder.glob(f"photocraft*/photocraft*/{EXE}")
        except OSError:
            continue
    return out + _newest_first(unpacked, lambda path: f"{path.parent.name} {path.parent.parent.name}")


def own_folder() -> Path:
    """Where Roodini unpacks PhotoCraft on a computer that does not allow installers."""
    return places.windows_home() / OWN_FOLDER


def _program_files() -> list[Path]:
    values = (os.environ.get("PROGRAMW6432"), os.environ.get("PROGRAMFILES") or r"C:\Program Files")
    return [Path(value) for value in dict.fromkeys(values) if value]


def installer_path() -> str:
    """photocraft.exe where Windows Installer put it, also into a folder of the user's own choice, or "". It only asks."""
    try:
        import ctypes
        from ctypes import wintypes

        locate = ctypes.WinDLL("msi").MsiLocateComponentW
        locate.argtypes, locate.restype = [wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)], ctypes.c_int
        size = wintypes.DWORD(1024)
        path = ctypes.create_unicode_buffer(size.value)
        return path.value if locate(COMPONENT, path, ctypes.byref(size)) == 3 else ""  # 3: installed here
    except (ImportError, AttributeError, OSError):
        return ""


def _installed_for() -> set[str]:
    """Whom Windows Installer has PhotoCraft for: "user", "everyone"."""
    try:
        import ctypes
        from ctypes import wintypes

        msi = ctypes.WinDLL("msi")
        out, index = set(), 0
        while index < 16:
            code = ctypes.create_unicode_buffer(39)
            if msi.MsiEnumRelatedProductsW(ctypes.c_wchar_p(UPGRADE), 0, index, code):
                break
            size, value = wintypes.DWORD(64), ctypes.create_unicode_buffer(64)
            if msi.MsiGetProductInfoW(code, ctypes.c_wchar_p("AssignmentType"), value, ctypes.byref(size)) == 0:
                out.add("everyone" if value.value == "1" else "user")
            index += 1
        return out
    except (ImportError, AttributeError, OSError):
        return set()


def registry_paths() -> list[str]:
    """photocraft.exe as PhotoCraft's installers noted it: first for this user, then for everyone."""
    try:
        import winreg
    except ImportError:
        return []
    found = []
    for hive, view in ((winreg.HKEY_CURRENT_USER, 0), (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY),
                       (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY)):
        for name, value, whole in ((r"Software\PhotoCraft", "InstallDir", False),
                                   (r"Software\Microsoft\Windows\CurrentVersion\App Paths\photocraft.exe", "", True)):
            try:
                with winreg.OpenKey(hive, name, 0, winreg.KEY_READ | view) as key:
                    path = str(winreg.QueryValueEx(key, value)[0]).strip().strip('"')
            except OSError:
                continue
            if path:
                found.append(path if whole else str(Path(path) / EXE))
    return found


def _for_everyone(path: Path) -> bool:
    if any(path.is_relative_to(folder) for folder in _program_files()):
        return True
    installed = installer_path()
    return bool(installed) and Path(installed) == path and _installed_for() == {"everyone"}


def file_info(path: Path) -> tuple[str, str]:
    """(product name, product version) that a Windows program carries, "" for what it does not say. Starts nothing."""
    try:
        import ctypes
        from ctypes import wintypes as w

        api = ctypes.WinDLL("version")
        api.GetFileVersionInfoSizeW.argtypes = [w.LPCWSTR, ctypes.POINTER(w.DWORD)]
        api.GetFileVersionInfoW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p]
        api.VerQueryValueW.argtypes = [ctypes.c_void_p, w.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(w.UINT)]
        size = api.GetFileVersionInfoSizeW(str(path), None)
        data = ctypes.create_string_buffer(size or 1)
        if not size or not api.GetFileVersionInfoW(str(path), 0, size, data):
            return "", ""
        at, length = ctypes.c_void_p(), w.UINT()

        def ask(name: str) -> bool:
            return bool(api.VerQueryValueW(data, name, ctypes.byref(at), ctypes.byref(length))) and length.value > 0

        languages = [(0x409, 1200), (0x409, 1252), (0x409, 0)]
        if ask(r"\VarFileInfo\Translation"):
            pairs = ctypes.cast(at, ctypes.POINTER(w.WORD))
            languages = [(pairs[i], pairs[i + 1]) for i in range(0, length.value // 2, 2)] + languages

        def text(name: str) -> str:
            for language, page in languages:
                if ask(rf"\StringFileInfo\{language:04x}{page:04x}\{name}"):
                    return ctypes.wstring_at(at, length.value).split("\0")[0].strip()
            return ""

        return text("ProductName"), text("ProductVersion")
    except (ImportError, AttributeError, OSError, ValueError):
        return "", ""


def _mac_places(home: Path) -> list[Path]:
    # Finder-launched apps should not search protected Desktop/Downloads folders.
    return [folder / "PhotoCraft.app/Contents/MacOS" / name for folder in (Path("/Applications"), home / "Applications")
            for name in ("PhotoCraft", "photocraft")]


def _bundle_version(program: Path) -> tuple[int, ...]:
    try:
        info = plistlib.loads((program.parent.parent / "Info.plist").read_bytes())
        return numbers(str(info.get("CFBundleShortVersionString") or ""))
    except (OSError, ValueError, plistlib.InvalidFileException):
        return ()


def _linux_places(home: Path) -> list[Path]:
    out = [Path("/usr/bin/photocraft"), Path("/opt/photocraft/bin/photocraft"), home / ".local" / "bin" / "photocraft"]
    share = home / ".local" / "share"
    for folder in (*(share / name for name in (profiles.DATA_DIRNAME, *profiles.LEGACY_DATA_DIRNAMES)),
                   home / "Applications", home / "Downloads", home / ".local" / "bin", home / "Desktop"):
        if folder.is_dir():
            out += _newest_first(folder.glob("photocraft-*/bin/photocraft"), lambda path: path.parent.parent.name)
            out += _newest_first(folder.glob("photocraft-*.AppImage"), lambda path: path.name)
    return out


def _folder_version(program: Path) -> tuple[int, ...]:
    """The version in the name of an unpacked archive or an AppImage. PhotoCraft is not started to ask it."""
    try:
        real = program.resolve()
    except (OSError, RuntimeError):
        real = program
    for name in (real.name, real.parent.parent.name):
        if name.startswith("photocraft-"):
            return numbers(name)
    return ()


# the newest one -------------------------------------------------------------------------------------------------------


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None  # the address of the next page is the answer


class _Follow(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, *rest: Any) -> Any:
        new = super().redirect_request(req, *rest)
        if new is not None:
            new.method = req.get_method()  # a question about the size stays one: nothing is loaded for it
        return new


def _ask(url: str, *, follow: bool = True, head: bool = False, timeout: float = 20.0) -> tuple[int, Any, bytes]:
    """(status, headers, up to 64 KB) of a small answer. OSError when there is none."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method="HEAD" if head else "GET")
    try:
        # As the patient download goes: through a proxy that only Windows can name, and past a company's certificate.
        with downloads._Way.to(url).open(request, timeout, _Follow if follow else _Stay) as reply:
            return reply.status, reply.headers, b"" if head else reply.read(65536)
    except urllib.error.HTTPError as err:
        with err:
            return err.code, err.headers, b""
    except (http.client.HTTPException, ValueError) as err:
        raise OSError(f"no usable answer from {url}: {err!r}") from err


def architecture() -> str:
    """What the processor is ("x64", "arm64", "x86"), also when this Python runs on it by emulation."""
    machine = platform.machine().lower()
    if sys.platform == "win32":
        try:
            import ctypes

            kernel = ctypes.WinDLL("kernel32")
            kernel.GetCurrentProcess.restype = ctypes.c_void_p
            kernel.IsWow64Process2.argtypes = [ctypes.c_void_p, *[ctypes.POINTER(ctypes.c_ushort)] * 2]
            own, real = ctypes.c_ushort(), ctypes.c_ushort()
            if kernel.IsWow64Process2(kernel.GetCurrentProcess(), ctypes.byref(own), ctypes.byref(real)):
                machine = {0x8664: "x64", 0xAA64: "arm64", 0x14C: "x86"}.get(real.value, machine)
        except (AttributeError, OSError):  # Windows 10 before 1709
            pass
    return {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64", "i386": "x86", "i686": "x86"}.get(machine, machine)


def file_name(version: str, portable: bool = False) -> str:
    """The file of a release that fits this computer, as PhotoCraft names them."""
    arch = architecture()
    if sys.platform == "win32":
        return f"photocraft-{version}-windows-{arch}{'-portable.zip' if portable else '.msi'}"
    if sys.platform == "darwin":
        return f"photocraft-{version}-macos-universal.dmg"
    return f"photocraft-{version}-linux-{ {'x64': 'x86_64', 'arm64': 'aarch64'}.get(arch, arch) }.tar.gz"


def newest(portable: bool = False) -> Release:
    """The newest release for this computer. Raises OSError when it cannot be asked.

    Not over GitHub's interface for programs, which answers only 60 times an hour: the forward from ``releases/latest``
    names the newest version, and that version's list of checksums names every file. An answer without a file for this
    computer (a release that is just being published), or with one that is too old for Roodini (its makers took the last ones
    back), leads to the one Roodini was tried with (``tried``)."""
    status, headers, _body = _ask(f"{REPO}/releases/latest", follow=False)
    target = str((headers.get("Location") if headers else "") or "").rstrip("/")
    tag = target.rsplit("/releases/tag/", 1)[-1] if status in (301, 302, 303, 307, 308) else ""
    if not re.fullmatch(r"v?\d+\.\d+\.\d+", tag) or numbers(tag) < OLDEST:
        return tried(portable)
    name = file_name(tag.lstrip("v"), portable)
    status, _headers, body = _ask(f"{REPO}/releases/download/{tag}/SHA256SUMS.txt")
    listed = re.search(rf"^([0-9A-Fa-f]{{64}}) [ *]{re.escape(name)}\s*$", body.decode("ascii", "replace"), re.M)
    if status != 200 or listed is None:
        return tried(portable)
    url = f"{REPO}/releases/download/{tag}/{name}"
    try:
        status, headers, _body = _ask(url, head=True)
        size = int(headers.get("Content-Length") or 0) if status == 200 else 0
    except (OSError, ValueError):
        size = 0  # the checksum decides; the size is for the bar
    return Release(numbers(tag), name, url, size, listed[1].lower())


def pins_file() -> Path:
    """Every address, size and SHA-256 Roodini's setup brings along, beside the package (and in the release's files)."""
    return Path(__file__).resolve().parent.parent / "pins.json"


def tried(portable: bool = False) -> Release:
    """The release this Roodini was tried with, from ``pins.json``. OSError when it has no file for this computer."""
    try:
        pins = json.loads(pins_file().read_text(encoding="utf-8"))["photocraft"]
        name = file_name(pins["version"], portable)
        pin = pins["files"][name]
        return Release(numbers(pins["version"]), name, f"{REPO}/releases/download/v{pins['version']}/{name}",
                       int(pin["size"]), str(pin["sha256"]))
    except (KeyError, TypeError, ValueError) as err:
        raise OSError(f"PhotoCraft has no file for this computer ({err!r})") from err


def tidy(folder: Path) -> None:
    """Remove what was loaded of PhotoCraft, and ``folder`` when nothing else lies in it: Roodini's starter keeps its own
    files there."""
    for file in Path(folder).glob("photocraft-*"):
        try:
            file.unlink()
        except OSError:  # held for a moment: the next time
            pass
    try:
        Path(folder).rmdir()
    except OSError:
        pass


def wait_for_line(to: Path, **more: Any) -> None:
    """Come back when PhotoCraft's page answers again. It loads the newest release's small list of checksums, patiently, and
    leaves nothing in the folder ``to``."""
    Path(to).mkdir(parents=True, exist_ok=True)
    file = Path(to) / "SHA256SUMS.txt"
    file.unlink(missing_ok=True)
    downloads.patient(f"{REPO}/releases/latest/download/{file.name}", file, None, None, **more)
    file.unlink(missing_ok=True)


def fetch(release: Release, to: Path, say: Say = lambda _done, _total: None, cancel: Callable[[], bool] | None = None,
          **more: Any) -> Path:
    """Load ``release`` into the folder ``to``, patiently, and check its SHA-256 (``downloads.patient``; ``more`` goes
    there: waiting, nudged). Raises ``downloads.DownloadError``."""
    Path(to).mkdir(parents=True, exist_ok=True)
    downloads.patient(release.url, Path(to) / release.file, release.size or None, release.sha256, cancel=cancel,
                      progress=lambda done, total, _speed: say(done, total or release.size), **more)
    return Path(to) / release.file


# is it theirs? --------------------------------------------------------------------------------------------------------


def signed_by(path: Path) -> str:
    """Whose valid signature ``path`` carries, "" for none. The certificate itself changes every few days, so only the
    organisation's name can be compared."""
    if sys.platform != "win32":
        return ""
    try:
        # From this computer's store first. A new Windows fetches the root certificate when it first needs it, so a "no"
        # is asked again with leave to look on the network.
        if _trust(path, 0x1000) and _trust(path, 0):
            return ""
        return _organisation(path)
    except (ImportError, AttributeError, OSError, ValueError):
        return ""


def _trust(path: Path, flags: int) -> int:
    """0 when Windows trusts the file's signature (WinVerifyTrust), else its reason. No window, no question."""
    import ctypes
    from ctypes import wintypes as w

    class Guid(ctypes.Structure):
        _fields_ = [("a", w.DWORD), ("b", w.WORD), ("c", w.WORD), ("d", ctypes.c_ubyte * 8)]

    class FileInfo(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("path", w.LPCWSTR), ("handle", w.HANDLE), ("known", ctypes.c_void_p)]

    class TrustData(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("policy", ctypes.c_void_p), ("sip", ctypes.c_void_p), ("ui", w.DWORD),
                    ("revoke", w.DWORD), ("choice", w.DWORD), ("file", ctypes.POINTER(FileInfo)), ("action", w.DWORD),
                    ("state", w.HANDLE), ("url", w.LPCWSTR), ("flags", w.DWORD), ("context", w.DWORD),
                    ("signature", ctypes.c_void_p)]

    verify = ctypes.WinDLL("wintrust").WinVerifyTrust
    verify.argtypes, verify.restype = [w.HWND, ctypes.POINTER(Guid), ctypes.c_void_p], ctypes.c_long
    file = FileInfo(ctypes.sizeof(FileInfo), str(path), None, None)
    # No window, no look for withdrawn certificates (it would need the network), one file.
    data = TrustData(size=ctypes.sizeof(TrustData), ui=2, revoke=0, choice=1, file=ctypes.pointer(file), action=1, flags=flags)
    generic = Guid(0x00AAC56B, 0xCD44, 0x11D0, (ctypes.c_ubyte * 8)(0x8C, 0xC2, 0x00, 0xC0, 0x4F, 0xC2, 0x95, 0xEE))
    result = verify(None, ctypes.byref(generic), ctypes.byref(data))
    data.action = 2  # what the first call holds is let go
    verify(None, ctypes.byref(generic), ctypes.byref(data))
    return result


def _organisation(path: Path) -> str:
    """The organisation in the signing certificate of ``path``."""
    import ctypes
    from ctypes import wintypes as w

    crypt = ctypes.WinDLL("crypt32")
    pointer = ctypes.c_void_p
    crypt.CryptQueryObject.argtypes = [w.DWORD, pointer, w.DWORD, w.DWORD, w.DWORD, *[pointer] * 6]
    crypt.CryptMsgGetParam.argtypes = [pointer, w.DWORD, w.DWORD, pointer, ctypes.POINTER(w.DWORD)]
    crypt.CertFindCertificateInStore.argtypes = [pointer, w.DWORD, w.DWORD, w.DWORD, pointer, pointer]
    crypt.CertFindCertificateInStore.restype = pointer
    crypt.CertGetNameStringW.argtypes = [pointer, w.DWORD, w.DWORD, pointer, w.LPWSTR, w.DWORD]
    crypt.CertFreeCertificateContext.argtypes = crypt.CryptMsgClose.argtypes = [pointer]
    crypt.CertCloseStore.argtypes = [pointer, w.DWORD]
    store, message = pointer(), pointer()
    # The signature embedded in a file, in binary form.
    if not crypt.CryptQueryObject(1, ctypes.c_wchar_p(str(path)), 0x400, 0x2, 0, None, None, None, ctypes.byref(store),
                                  ctypes.byref(message), None):
        return ""
    try:
        size = w.DWORD()
        if not crypt.CryptMsgGetParam(message, 7, 0, None, ctypes.byref(size)):  # 7: the signer's certificate
            return ""
        signer = ctypes.create_string_buffer(size.value)
        crypt.CryptMsgGetParam(message, 7, 0, signer, ctypes.byref(size))
        certificate = crypt.CertFindCertificateInStore(store, 0x10001, 0, 0xB0000, signer, None)
        if not certificate:
            return ""
        name = ctypes.create_unicode_buffer(256)
        crypt.CertGetNameStringW(certificate, 3, 0, ctypes.c_char_p(b"2.5.4.10"), name, 256)  # its O=
        crypt.CertFreeCertificateContext(certificate)
        return name.value
    finally:
        crypt.CryptMsgClose(message)
        crypt.CertCloseStore(store, 0)


# installing it --------------------------------------------------------------------------------------------------------


def install(msi: Path, log: Path, everyone: bool = False, run: Callable[..., Any] = subprocess.run) -> int:
    """Install for this user, without a window. The exit code of Windows Installer.

    ``everyone``: bring a copy up to date that was installed for everyone. Windows then asks for an administrator, which
    it can only do with its own small progress window."""
    context = ["/passive", "ALLUSERS=1"] if everyone else ["/qn", "ALLUSERS=2", "MSIINSTALLPERUSER=1"]
    command = [str(Path(os.environ.get("SYSTEMROOT") or r"C:\Windows") / "System32" / "msiexec.exe"),
               "/i", os.path.realpath(msi),  # Windows Installer cannot follow a link in the way to the file
               context[0], "/norestart", "/l*v", str(log), *context[1:]]
    done = run(command, stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return int(done.returncode)


def why_not(log: Path, lines: int = 40) -> str:
    """Of Windows Installer's long log, the steps that failed ("Return value 3") with what stands before each."""
    try:
        raw = Path(log).read_bytes()
    except OSError:
        return ""
    text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "replace").splitlines()
    keep: set[int] = set()
    for at, line in enumerate(text):
        if "Return value 3" in line:
            keep.update(range(max(0, at - 6), at + 1))
    chosen = [text[at] for at in sorted(keep)] or text
    return "\n".join(line.strip() for line in chosen[-lines:] if line.strip())


def _rename(folder: Path, to: Path, seconds: float = 30.0) -> None:
    """Patiently: a virus scanner may still look at one of the new files, and Windows moves no folder then."""
    end = time.monotonic() + seconds
    while True:
        try:
            folder.rename(to)
            return
        except PermissionError:
            if time.monotonic() > end:
                raise
        time.sleep(0.25)


def unpack_portable(archive: Path, to: Path, theirs: Callable[[Path], bool] = lambda _exe: True) -> Path | None:
    """Unpack the portable zip and return its photocraft.exe, or None when that is not ``theirs`` (signed by its makers). A copy
    that is in ``to`` already is replaced only when the new one is whole and theirs. Its marker file goes: without it PhotoCraft
    keeps its settings where an installed one does, so they do not lie in Roodini's folder."""
    to = Path(to)
    fresh, old = to.with_name(to.name + ".new"), to.with_name(to.name + ".old")
    if old.is_dir() and not to.exists():  # the computer went off between the two renames below: settings may lie in there
        old.rename(to)
    for left in (fresh, old):
        shutil.rmtree(left, ignore_errors=True)
    try:
        with zipfile.ZipFile(archive) as pack:
            pack.extractall(fresh)
    except (zipfile.BadZipFile, RuntimeError, ValueError) as err:
        shutil.rmtree(fresh, ignore_errors=True)
        raise OSError(f"{Path(archive).name} could not be unpacked: {err}") from err
    except OSError:
        shutil.rmtree(fresh, ignore_errors=True)
        raise
    root = fresh
    if not (root / EXE).is_file():  # its files in a folder of their own
        inner = [folder for folder in root.iterdir() if (folder / EXE).is_file()]
        if len(inner) != 1:
            shutil.rmtree(fresh, ignore_errors=True)
            raise OSError(f"{Path(archive).name} holds no {EXE}")
        root = inner[0]
    good = False
    try:
        good = theirs(root / EXE)  # before the copy that is there goes: its settings may lie in it
    finally:
        if not good:
            shutil.rmtree(fresh, ignore_errors=True)
    if not good:
        return None
    if (to / PORTABLE).is_file() and (to / DATA_FOLDER).is_dir():  # it was updated by itself and keeps its settings here
        shutil.copytree(to / DATA_FOLDER, root / DATA_FOLDER, dirs_exist_ok=True)
    else:
        (root / PORTABLE).unlink(missing_ok=True)
    if to.exists():
        to.rename(old)
    try:
        _rename(root, to)
    except OSError:
        if old.exists() and not to.exists():
            old.rename(to)
        raise
    for left in (fresh, old):
        shutil.rmtree(left, ignore_errors=True)
    return to / EXE
