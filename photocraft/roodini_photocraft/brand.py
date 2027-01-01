# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The names Roodini writes where others can see them, beside the ones it wrote as OpenFill (0.48 and earlier).

New names are written; both are recognised, each by an exact name or an exact pattern, never by a loose match. No Tk,
no imports of the rest of the package, so every module (and the installer) can use it.
"""

from __future__ import annotations

import os
import re
import sys
from typing import Any

NAME = "Roodini"
LEGACY_NAME = "OpenFill"

# Environment variables: ROODINI_* first, then the OPENFILL_* an older setup or script may still set.
ENV_PREFIX = "ROODINI_"
LEGACY_ENV_PREFIX = "OPENFILL_"


def env(suffix: str, default: str | None = None) -> str | None:
    """``ROODINI_<suffix>``, else the old ``OPENFILL_<suffix>``, else ``default``. An empty value counts as unset, as
    before (``os.environ.get(...)`` was tested for truth)."""
    for prefix in (ENV_PREFIX, LEGACY_ENV_PREFIX):
        value = os.environ.get(prefix + suffix)
        if value:
            return value
    return default


# PhotoCraft's Filter > Plug-ins entry. Its label is also the name of the History step a pick leaves.
PLUGIN_PREFIX = "app.roodini."
LEGACY_PLUGIN_PREFIXES = ("app.openfill.",)
MENU_LABEL = NAME
LEGACY_MENU_LABELS = (LEGACY_NAME,)
PLUGIN_AUTHOR = NAME

# The History step results are folded into when the job has no title.
RESULT_STEP = f"{NAME} result"
# A new picture made from kept results, when its own name leaves nothing usable.
RESULTS_PICTURE = f"{NAME} results"

# Tabs and channels Roodini makes in PhotoCraft for itself (bridge.py, selection.py, menu.py).
EXPORT_TAB = f"{NAME} export"
MASK_TAB = f"{NAME} mask"
SELECTION_CHANNEL = f"{NAME} selection"
SAMPLES_CHANNEL = f"{NAME} texture samples"
OWN_PREFIXES = (NAME, LEGACY_NAME)  # a helper tab of either name is ours: written as Roodini, OpenFill's recognised
EXPORT_TABS = tuple(f"{prefix} export" for prefix in OWN_PREFIXES)
MASK_TABS = tuple(f"{prefix} mask" for prefix in OWN_PREFIXES)
_OWN = "(?:" + "|".join(re.escape(prefix) for prefix in OWN_PREFIXES) + ")"
# "Roodini mask.png", "Roodini mask 2.png", a one-off "Roodini mask 4108-7.png"; the same with OpenFill.
HELPER_TAB = re.compile(_OWN + r" (.+?)(?: \d+(?:-\d+)?)?\.png")
# The copies it reads a picture and its selection through: "Roodini export", and "Roodini export 2" beside another one.
COPY_TAB = re.compile(_OWN + r" (?:export|mask)(?: \d+)?")
# Its own short-lived tabs: the copies, and the helper pictures (menu.Watcher keeps showing the artist's picture).
SCRATCH_TAB = re.compile(_OWN + r" (?:(?:export|mask)(?: \d+)?|(?:layer|mask)(?: \d+| \d+-\d+)?\.png)")


def helper_file(stem: str) -> str:
    """The base name of a helper picture Roodini opens: "Roodini mask"."""
    return f"{NAME} {stem}"


# Roodini's own guide to installing, which every "How to install" opens (docs/install.md in the public repository).
INSTALL_GUIDE = "https://github.com/Omegadarling/Roodini/blob/main/docs/install.md"


def install_guide(amd: bool = False, platform: str = sys.platform) -> str:
    """The address of the guide's section on getting the AI engine on this system, with an AMD graphics card or not."""
    if platform == "win32":
        section = "amd-on-windows" if amd else "what-download-comfyui-does-windows"
    else:
        section = "amd-on-linux" if amd and platform != "darwin" else "set-up-comfyui-yourself-linux-macos"
    return f"{INSTALL_GUIDE}#{section}"


# The companion's page and its launcher: the key travels in this header (the old one is still accepted).
KEY_HEADER = "X-Roodini-Key"
LEGACY_KEY_HEADER = "X-OpenFill-Key"
SERVER_NAME = "RoodiniPhotoCraft"

# ComfyUI: the subfolder the selection pictures are uploaded to (the core keeps its own under the same name).
UPLOAD_FOLDER = "roodini"

# The GIMP plug-in's settings folder inside each GIMP profile: Roodini's, then OpenFill's.
GIMP_CONFIG_FOLDERS = ("roodini", "openfill")

# The values a panel sends for Automatic. Saved settings, ratings and requests from before the rename carry the old
# ones: read, they become the new ones. Exact values only: a model file, a prompt or a path is never changed.
AUTO_IDS = {
    "openfill-auto": "roodini-auto",
    "openfill-auto-edit": "roodini-auto-edit",
    "openfill-auto-generate": "roodini-auto-generate",
}


def method_id(value: Any) -> Any:
    """``value`` with an old Automatic id replaced by its new one; anything else as it is."""
    return AUTO_IDS.get(value, value) if isinstance(value, str) else value


# The fields that hold a model or method id: bar.json's choices, a panel's request, a rating, a kept-choice record.
METHOD_FIELDS = ("generateModel", "editModel", "removal", "model", "method", "kept", "offered")


def method_ids(record: Any, fields: tuple[str, ...] = METHOD_FIELDS) -> Any:
    """``record`` (a dict read from a saved file or a request) with an old Automatic id in one of ``fields`` (a value,
    or a list of values) replaced by its new one. A new dict when something changed; ``record`` itself is never
    changed, and nothing else in it (prompts, names, paths) is looked at."""
    if not isinstance(record, dict):
        return record
    out = None
    for key in fields:
        value = record.get(key)
        new = [method_id(v) for v in value] if isinstance(value, list) else method_id(value)
        if new != value:
            out = dict(record) if out is None else out
            out[key] = new
    return record if out is None else out
