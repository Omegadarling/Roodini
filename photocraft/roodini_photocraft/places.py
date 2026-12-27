# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Where Roodini for PhotoCraft keeps its program and its settings, and where it kept them as OpenFill for PhotoCraft
(0.48 and earlier). One place for these folder names, so the installer, going back (versions.py) and the profile
lookup (bridge.default_profile) agree. No Tk and no imports of the rest of the package.

==========================  =======================================  ==========================================
what                        Roodini (0.49 and later)                 OpenFill for PhotoCraft (0.48 and earlier)
==========================  =======================================  ==========================================
Windows program             %LOCALAPPDATA%\\Roodini for PhotoCraft   %LOCALAPPDATA%\\OpenFill for PhotoCraft
Windows profile             %APPDATA%\\Roodini for PhotoCraft        %APPDATA%\\OpenFill for PhotoCraft
Linux program / profile     $XDG_DATA_HOME / $XDG_CONFIG_HOME        .../openfill-photocraft
                            /roodini-photocraft
macOS program and profile   ~/Library/Application Support/           .../OpenFill for PhotoCraft
                            Roodini for PhotoCraft
==========================  =======================================  ==========================================

The old folders are never moved or changed: they stay as they were, for an earlier version and for safety.

A home that keeps several versions side by side (versions.py) may lie anywhere: whatever runs from it asks for it there, not by
its name (``kept_home``), and it may name another folder for the settings (``noted_profile``).
"""

from __future__ import annotations

import os
from pathlib import Path

TITLE = "Roodini for PhotoCraft"
LEGACY_TITLES = ("OpenFill for PhotoCraft",)
XDG = "roodini-photocraft"
LEGACY_XDG = ("openfill-photocraft",)

# The PhotoCraft without an installer that Roodini unpacks into its program folder, its program, and beside that the folder for its
# settings (photocraft_files.py). Said here because the uninstaller asks for them, also of a Roodini that is damaged.
PHOTOCRAFT, PHOTOCRAFT_EXE, PHOTOCRAFT_DATA = "PhotoCraft", "photocraft.exe", "PhotoCraftData"

# A profile the artist chose with an environment variable stays where they put it: the new name first, then the old.
PROFILE_ENV = ("ROODINI_PHOTOCRAFT_PROFILE", "OPENFILL_PHOTOCRAFT_PROFILE")


def env(*names: str) -> str:
    """The first of ``names`` that is set and not empty, else "" (ROODINI_* is listed before OPENFILL_*)."""
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    return ""


KEPT = ".versions"  # in the home's app/: one folder for each version that is kept
UPDATE_LOCK = "update.lock"  # in the profile: held while an update, or somebody by hand, changes what is installed
HELPER_LOCK = "update-helper.lock"  # beside it: held by the helper of an update from its first moment on (updates.py)
PROFILE_NOTE = "profile.txt"  # in such a home: the folder with the settings, where it is not the usual one


def kept_home(runtime: Path | None = None) -> Path | None:
    """The home this program runs from (or the one in ``runtime``) when several versions are kept there, else None."""
    runtime = Path(__file__).resolve().parents[1] if runtime is None else Path(runtime)
    inside = runtime.parent.name == KEPT and runtime.parent.parent.name == "app"
    return runtime.parents[2] if inside else None


def noted_profile(home: Path | None = None) -> Path | None:
    """The folder with the settings that such a home names, None where it names none."""
    home = home or kept_home()
    try:
        text = (home / PROFILE_NOTE).read_text(encoding="utf-8-sig").strip() if home is not None else ""
    except (OSError, ValueError):
        return None
    return Path(text) if text and Path(text).is_absolute() else None


def local_appdata() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")


def roaming_appdata() -> Path:
    return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")


def windows_home() -> Path:
    """The program folder on Windows: app/ (the companion, the core and the model lists) and backups/."""
    return kept_home() or local_appdata() / TITLE


def legacy_windows_homes(home: Path | None = None) -> list[Path]:
    """The program folders OpenFill for PhotoCraft used, beside ``home`` (the new one by default). One that keeps several versions
    may lie anywhere: then also those in the usual place."""
    parents = [(home or windows_home()).parent]
    if home is None and local_appdata() not in parents:
        parents.append(local_appdata())
    return [parent / name for parent in parents for name in LEGACY_TITLES]


def windows_profile() -> Path:
    return noted_profile() or roaming_appdata() / TITLE


def legacy_windows_profiles() -> list[Path]:
    return [roaming_appdata() / name for name in LEGACY_TITLES]


def data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def mac_support() -> Path:
    """macOS: the program (app/) and the companion's profile share this folder."""
    return Path.home() / "Library" / "Application Support" / TITLE


def legacy_mac_supports() -> list[Path]:
    return [Path.home() / "Library" / "Application Support" / name for name in LEGACY_TITLES]
