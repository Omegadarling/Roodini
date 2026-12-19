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
"""

from __future__ import annotations

import os
from pathlib import Path

TITLE = "Roodini for PhotoCraft"
LEGACY_TITLES = ("OpenFill for PhotoCraft",)
XDG = "roodini-photocraft"
LEGACY_XDG = ("openfill-photocraft",)

# A profile the artist chose with an environment variable stays where they put it: the new name first, then the old.
PROFILE_ENV = ("ROODINI_PHOTOCRAFT_PROFILE", "OPENFILL_PHOTOCRAFT_PROFILE")


def env(*names: str) -> str:
    """The first of ``names`` that is set and not empty, else "" (ROODINI_* is listed before OPENFILL_*)."""
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    return ""


def local_appdata() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")


def roaming_appdata() -> Path:
    return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")


def windows_home() -> Path:
    """The program folder on Windows: app/ (the companion, the core and the model lists) and backups/."""
    return local_appdata() / TITLE


def legacy_windows_homes(home: Path | None = None) -> list[Path]:
    """The program folders OpenFill for PhotoCraft used, beside ``home`` (the new one by default)."""
    parent = (home or windows_home()).parent
    return [parent / name for name in LEGACY_TITLES]


def windows_profile() -> Path:
    return roaming_appdata() / TITLE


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
