# SPDX-License-Identifier: Apache-2.0
"""The names the GIMP plug-in registers, and the ones it registered as OpenFill (before the rename to Roodini).

No GIMP imports, so the names and the choice of compatibility aliases can be tested without GIMP.

- Procedures: ``python-fu-roodini-<action>`` under Filters > Roodini.
- Scripts and keyboard shortcuts that call the old ids (``python-fu-openfill-<action>``) keep working: the same
  procedures are also registered under the old ids, without a menu entry, but only while no OpenFill plug-in
  (``gimp-openfill``) is installed beside this one. That plug-in registers those ids itself; two plug-ins with the
  same procedure id would clash, so then the old ids stay its own.
- GIMP asks a plug-in for its procedures when the plug-in is new or changed, and remembers the answer: after an
  OpenFill plug-in is added or removed later, the aliases follow the next time GIMP queries this plug-in.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path

PLUGIN = "gimp-roodini"  # the plug-in folder and its entry script (gimp-roodini/gimp-roodini.py)
LEGACY_PLUGINS = ("gimp-openfill",)  # OpenFill's folder and entry script, before the rename
MENU = "<Image>/Filters/Roodini"
LEGACY_MENU = "<Image>/Filters/OpenFill"
PREFIX = "python-fu-roodini-"
LEGACY_PREFIX = "python-fu-openfill-"
ACTIONS = ("generative-fill", "generative-expand", "text-to-image", "settings", "stop-backend")

PROC_FILL, PROC_EXPAND, PROC_TXT2IMG, PROC_SETTINGS, PROC_STOP = (PREFIX + action for action in ACTIONS)
PROCEDURES = (PROC_FILL, PROC_EXPAND, PROC_TXT2IMG, PROC_SETTINGS, PROC_STOP)
# old id -> new id, for scripts and shortcuts made for OpenFill
ALIASES = {LEGACY_PREFIX + action: PREFIX + action for action in ACTIONS}


def canonical(name: str) -> str | None:
    """The procedure ``name`` stands for: itself for a Roodini id, the new id for an old OpenFill id, else None."""
    if name in PROCEDURES:
        return name
    return ALIASES.get(name)


def is_alias(name: str) -> bool:
    return name in ALIASES


def plugin_folders(this_entry: str | os.PathLike, profile: str | os.PathLike | None = None) -> list[Path]:
    """The plug-in folders to look in for an OpenFill plug-in: the one this plug-in is installed in (as installed:
    a link is not followed into the repository behind it), and the profile's own ``plug-ins`` folder."""
    folders = [Path(os.path.abspath(this_entry)).parent.parent]
    if profile:
        mine = Path(profile) / "plug-ins"
        if os.path.normcase(os.path.abspath(mine)) != os.path.normcase(os.path.abspath(folders[0])):
            folders.append(mine)
    return folders


def legacy_plugins(folders: Iterable[str | os.PathLike]) -> list[Path]:
    """The OpenFill plug-ins installed in ``folders``: a folder named like OpenFill's with its entry script in it.
    Only looked at, never changed."""
    found = []
    for folder in folders:
        for name in LEGACY_PLUGINS:
            entry = Path(folder) / name / f"{name}.py"
            try:
                if entry.is_file():
                    found.append(entry.parent)
            except OSError:
                continue
    return found


def procedures(folders: Iterable[str | os.PathLike]) -> list[str]:
    """What the plug-in registers: Roodini's procedures, and the old OpenFill ids as aliases unless an OpenFill
    plug-in in ``folders`` registers them itself."""
    names = list(PROCEDURES)
    if not legacy_plugins(folders):
        names += list(ALIASES)
    return names
