"""What Roodini in GIMP has in its settings. Reads only, and needs nothing but Python: the window before PhotoCraft asks too."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from . import brand


def gimp_comfy_dirs() -> list[str]:
    """ComfyUI folders set in the GIMP plug-in's settings (as Roodini, or as OpenFill) (newest GIMP first)."""
    home = Path.home()
    if sys.platform == "win32":
        bases = [Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming") / "GIMP"]
    elif sys.platform == "darwin":
        bases = [home / "Library" / "Application Support" / "GIMP"]
    else:
        config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
        bases = [config / "GIMP", home / ".var" / "app" / "org.gimp.GIMP" / "config" / "GIMP"]
    found = []
    for base in bases:
        for name in brand.GIMP_CONFIG_FOLDERS:  # the plug-in's folder as Roodini, then as OpenFill
            for cfg in sorted(base.glob(f"*/{name}/config.json"), reverse=True):
                try:
                    folder = json.loads(cfg.read_text(encoding="utf-8")).get("comfy_dir")
                except (OSError, ValueError):
                    continue
                if isinstance(folder, str) and folder and folder not in found:
                    found.append(folder)
    return found
