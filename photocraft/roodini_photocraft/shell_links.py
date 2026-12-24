# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What the installer needs from the Windows shell, asked directly: shortcuts (.lnk) and where the person's own folders are.

Windows PowerShell could do it too, but each start of it takes up to two seconds, opens a black window beside a program
that has none, and is forbidden on some computers. No imports of the rest of the package."""

from __future__ import annotations

import ctypes
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

PROFILE = "{5E6C858F-0E22-4760-9AFE-EA3317B67173}"
DESKTOP = "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}"

_SHELL_LINK = "{00021401-0000-0000-C000-000000000046}"
_ISHELL_LINK = "{000214F9-0000-0000-C000-000000000046}"
_IPERSIST_FILE = "{0000010B-0000-0000-C000-000000000046}"
# Places in the two interfaces' tables of functions (ShObjIdl_core.h, ObjIdl.h).
_QUERY, _RELEASE = 0, 2
_GET_PATH, _GET_DESCRIPTION, _SET_DESCRIPTION, _GET_WORKDIR, _SET_WORKDIR = 3, 6, 7, 8, 9
_GET_ARGUMENTS, _SET_ARGUMENTS, _GET_ICON, _SET_ICON, _SET_PATH = 10, 11, 16, 17, 20
_LOAD, _SAVE = 5, 6
_ROOM = 1024  # characters; a shortcut's arguments may be longer than a path


class _Guid(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]

    @classmethod
    def of(cls, text: str) -> _Guid:
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


def known_folder(guid: str) -> Path | None:
    """One of the person's own folders as Windows shows it (``DESKTOP``, ``PROFILE``), None when it does not say.
    OneDrive and companies move the desktop; ``%USERPROFILE%\\Desktop`` is then another folder, or none."""
    if sys.platform != "win32":
        return None
    try:
        shell, ole = ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32")
        shell.SHGetKnownFolderPath.argtypes = [
            ctypes.POINTER(_Guid), ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        found = ctypes.c_void_p()
        failed = shell.SHGetKnownFolderPath(ctypes.byref(_Guid.of(guid)), 0, None, ctypes.byref(found))
        try:
            return None if failed or not found.value else Path(ctypes.wstring_at(found.value))
        finally:
            ole.CoTaskMemFree(found)
    except (AttributeError, OSError, ValueError):
        return None


def _call(thing: ctypes.c_void_p, place: int, *values: Any) -> int:
    """Function number ``place`` of a COM object; its result, or OSError when it failed."""
    table = ctypes.cast(ctypes.cast(thing, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
    kinds = [ctypes.c_wchar_p if isinstance(value, str) else ctypes.c_int if isinstance(value, int) else ctypes.c_void_p
             for value in values]
    result = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *kinds)(table[place])(thing, *values)
    if place != _RELEASE and result < 0:
        raise ctypes.WinError(result)
    return result


@contextmanager
def _link() -> Iterator[tuple[ctypes.c_void_p, ctypes.c_void_p]]:
    """(the shortcut, the same as a file), let go of afterwards."""
    ole = ctypes.WinDLL("ole32")
    pointers = ctypes.POINTER(ctypes.c_void_p)
    ole.CoCreateInstance.argtypes = [ctypes.POINTER(_Guid), ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_Guid), pointers]
    ole.CoCreateInstance.restype = ctypes.c_long
    begun = ole.CoInitialize(None) >= 0  # each thread for itself; "already begun, but otherwise" does no harm
    link, file = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        result = ole.CoCreateInstance(ctypes.byref(_Guid.of(_SHELL_LINK)), None, 1, ctypes.byref(_Guid.of(_ISHELL_LINK)),
                                      ctypes.byref(link))
        if result < 0:
            raise ctypes.WinError(result)
        kind = _Guid.of(_IPERSIST_FILE)
        _call(link, _QUERY, ctypes.byref(kind), ctypes.byref(file))
        yield link, file
    finally:
        for thing in (file, link):
            if thing.value:
                _call(thing, _RELEASE)
        if begun:
            ole.CoUninitialize()


def write(link: Path, target: str, arguments: str, workdir: Path, icon: str, description: str) -> None:
    """Make the shortcut ``link``, or replace it. ``icon``: "C:\\file.ico,0"."""
    picture, _, number = icon.rpartition(",")
    with _link() as (shell, file):
        for place, text in ((_SET_PATH, str(target)), (_SET_ARGUMENTS, arguments), (_SET_WORKDIR, str(workdir)),
                            (_SET_DESCRIPTION, description)):
            _call(shell, place, text)
        _call(shell, _SET_ICON, picture or icon, int(number or 0) if picture else 0)
        _call(file, _SAVE, str(link), 1)


def read(link: Path) -> dict[str, str]:
    """What a shortcut starts: target, arguments, workdir, icon, description. OSError when it cannot be read."""
    with _link() as (shell, file):
        _call(file, _LOAD, str(link), 0)
        text = ctypes.create_unicode_buffer(_ROOM * 8)

        def ask(place: int, *more: Any) -> str:
            text.value = ""
            _call(shell, place, ctypes.cast(text, ctypes.c_void_p), len(text), *more)
            return text.value

        number = ctypes.c_int()
        icon = ask(_GET_ICON, ctypes.byref(number))
        return {"target": ask(_GET_PATH, None, 0), "arguments": ask(_GET_ARGUMENTS), "workdir": ask(_GET_WORKDIR),
                "icon": f"{icon},{number.value}", "description": ask(_GET_DESCRIPTION)}
