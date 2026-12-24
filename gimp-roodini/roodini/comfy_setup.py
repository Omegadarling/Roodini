# OpenFill - generative fill for GIMP 3
# Copyright (C) 2026 Beckett Harriman
# SPDX-License-Identifier: Apache-2.0
"""Getting a working ComfyUI onto a PC that has none.

Pure Python, no GTK. Four parts:

* the pinned manifest (``models/comfy_setup.json``: release assets, sizes, SHA-256,
  custom node commit, the unpacker and OpenCV's wheel);
* :func:`detect_comfy`, which finds a ComfyUI the user already has;
* :func:`preflight`, the checks before a multi-gigabyte download (graphics card,
  free disk space, port);
* :func:`set_up_engine`, the five steps that put Roodini's own engine in place, with
  :func:`unpack_engine`, :func:`add_parts` and :func:`try_both` for the worker to bind, and
  :func:`run_setup`, the same for a task of GIMP's Roodini.
"""

from __future__ import annotations

import contextlib
import ctypes
import errno
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
import zlib
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from . import downloads, engine_doctor, engine_folder, hardware, legacy
from .catalog import LEGACY_BUNDLED_NODES, NodeSpec, default_custom_nodes_dir, human_size
from .config import (
    ENGINE_STATE_FILE,
    UNPACK_MARKERS,
    comfy_layout,
    engine_state,
    raw_layout,
    windows_path_problem,
)
from .shared_files import read_json, write_json

MANIFEST_FILENAME = "comfy_setup.json"
GB = 1024**3
# Free space the whole first-run set needs on the target drive: the 2 GB archive,
# its unpacked copy, the two starting models and some room to work.
NEED_FREE_BYTES = 12 * GB
MIN_VRAM_GB = 4.0
UNPACK_MARKER, *LEGACY_UNPACK_MARKERS = UNPACK_MARKERS  # the others: left by a download cut short before the rename
# The five steps of putting Roodini's own engine in place, each noted in roodini-engine.json before it begins. A cut leads
# back to the beginning of its own step only, and only "done" is an engine (config.comfy_layout).
STEPS = ("loading", "unpacking", "parts", "trying", "done")
# The builds of the engine. "cpu" is the archive for NVIDIA cards, started with --cpu.
BUILDS = ("nvidia", "cu126", "amd", "intel", "cpu")
STATES = ("downloading", "verifying", "unpacking", "nodes", "packages", "trying")
# Share of the overall progress bar each state covers (download and unpacking dominate).
STATE_SPAN = {
    "downloading": (0.0, 0.55),
    "verifying": (0.55, 0.60),
    "unpacking": (0.60, 0.90),
    "nodes": (0.90, 0.95),
    "packages": (0.95, 0.97),
    "trying": (0.97, 1.0),
}
_PIP_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*==[0-9][A-Za-z0-9.+!_-]*$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
# Where the ComfyUI archive may come from: ComfyUI's official GitHub releases. The repository moved to Comfy-Org
# (from v0.45.0 on the manifest uses that address); the old one redirects there and is still accepted.
RELEASE_PREFIXES = (
    "https://github.com/Comfy-Org/ComfyUI/releases/download/",
    "https://github.com/comfyanonymous/ComfyUI/releases/download/",
)
UNPACKER_PREFIX = "https://github.com/ip7z/7zip/releases/download/"  # 7-Zip's own releases
WHEEL_PREFIX = "https://files.pythonhosted.org/packages/"  # where pypi.org keeps its files


class SetupError(RuntimeError):
    """A setup step failed; the message is written for the user."""


class StepError(SetupError):
    """A step of the engine's setup failed, with the reason as one word that setup_view has a screen for: sac, virus,
    scanner, runtime, driver, nocard, oldcard, pagefile, damaged, halfdone, crash, memory, unknown."""

    def __init__(self, code: str, text: str = "") -> None:
        super().__init__(text or code)
        self.code = code


def set_engine(install_dir: Path, **changes: Any) -> dict[str, Any]:
    """Note how far the engine in ``install_dir`` is (``roodini-engine.json``, written by the worker only)."""
    data = {**_noted(install_dir), **changes, "changed": time.time()}
    write_json(Path(install_dir) / ENGINE_STATE_FILE, data)
    return data


def _noted(install_dir: Path) -> dict[str, Any]:
    """What is noted there, {} for nothing or a ruined file. While another program holds the file nobody can say:
    ``PermissionError``, because whoever took that for nothing would forget the engine's build, or load all of it again."""
    path = Path(install_dir) / ENGINE_STATE_FILE
    said = read_json(path)
    if not said:
        try:
            said = json.loads(path.read_text(encoding="utf-8-sig"))
        except (FileNotFoundError, ValueError):
            said = {}
    return said if isinstance(said, dict) else {}


# ---------------------------------------------------------------- manifest ----


@dataclass(frozen=True)
class Pinned:
    """A file that comes along with the archive, pinned like it."""

    name: str
    url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class SetupManifest:
    """The validated ``comfy_setup.json``."""

    version: str
    release_page: str
    folder: str
    archive_name: str
    archive_url: str
    archive_size: int
    archive_sha256: str
    unpacked_bytes: int
    amd_instructions: str
    nodes: tuple[NodeSpec, ...]
    pip: tuple[str, ...]
    # The same release built for NVIDIA cards below ``older_below_compute`` (CUDA 12.6 PyTorch):
    # (archive name, url, size, sha256), or None.
    older_asset: tuple[str, str, int, str] | None = None
    older_below_compute: float = 0.0
    # The same release made for AMD cards (ROCm): (archive name, url, size, sha256), or None.
    amd_asset: tuple[str, str, int, str] | None = None
    # The same release made for Intel's Arc cards, or None.
    intel_asset: tuple[str, str, int, str] | None = None
    files: int = 0  # files in the unpacked engine, for the bar while it unpacks
    drivers: tuple[tuple[str, tuple[int, int]], ...] = ()  # the oldest graphics driver, by build
    build: str = "nvidia"  # whose archive this is, one of BUILDS
    measured: tuple[tuple[str, int, int], ...] = ()  # build, files, bytes unpacked: where they are not those of the first one
    unpacker: Pinned | None = None  # 7-Zip's small unpacker, for a Windows whose tar.exe cannot read the archive
    wheels: tuple[Pinned, ...] = ()  # the packages of ``pip`` as files, so that they are pinned like everything else

    def needs_older_build(self, compute_capability: float | None) -> bool:
        """True when the card's compute capability is below what the main build's PyTorch supports."""
        return bool(self.older_asset and compute_capability and compute_capability < self.older_below_compute)

    def for_older_gpus(self) -> SetupManifest:
        """This manifest with the archive for older NVIDIA cards (same folder, nodes and packages)."""
        return self._other("cu126", self.older_asset)

    def for_amd(self) -> SetupManifest:
        """This manifest with the archive for AMD cards (same folder, nodes and packages)."""
        return self._other("amd", self.amd_asset)

    def for_intel(self) -> SetupManifest:
        """This manifest with the archive for Intel's Arc cards (same folder, nodes and packages)."""
        return self._other("intel", self.intel_asset)

    def _other(self, build: str, asset: tuple[str, str, int, str] | None) -> SetupManifest:
        if not asset:
            return self
        name, url, size, sha = asset
        files, unpacked = next(((files, size) for one, files, size in self.measured if one == build), (0, 0))
        return replace(self, build=build, archive_name=name, archive_url=url, archive_size=size, archive_sha256=sha,
                       unpacked_bytes=unpacked or self.unpacked_bytes, files=files or self.files)

    def for_build(self, build: str) -> SetupManifest:
        """This manifest with the archive of ``build`` (one of ``BUILDS``)."""
        if build == "cpu":
            return replace(self, build="cpu")
        other = {"cu126": self.for_older_gpus, "amd": self.for_amd, "intel": self.for_intel}.get(build)
        return other() if other else self

    def min_driver(self, build: str) -> tuple[int, int] | None:
        """The oldest graphics driver ``build`` runs with, None where nothing is known."""
        return dict(self.drivers).get(build)

    def chosen(self, older_gpu: bool = False, amd: bool = False) -> SetupManifest:
        """The manifest of the archive a :class:`Preflight` picked."""
        if amd:
            return self.for_amd()
        return self.for_older_gpus() if older_gpu else self

    @property
    def download_bytes(self) -> int:
        """The ComfyUI archive."""
        return self.archive_size


def _driver(text: str) -> tuple[int, int]:
    major, _, minor = str(text).partition(".")
    return int(major), int(minor or 0)


def _pinned(raw: Mapping[str, Any], prefix: str) -> Pinned:
    """A file of the manifest beside the archive; raises ``SetupError`` unless it is pinned and comes from ``prefix``."""
    one = Pinned(str(raw["name"]), str(raw["url"]), int(raw["size"]), str(raw["sha256"]).lower())
    if not one.url.startswith(prefix) or not one.url.endswith("/" + one.name):
        raise SetupError(f"comfy_setup.json: {one.name} must come from {prefix}: {one.url}")
    if not downloads.is_safe_name(one.name) or not _SHA_RE.match(one.sha256) or one.size <= 0:
        raise SetupError(f"comfy_setup.json: {one.name!r} needs a safe name, its size and a SHA-256")
    return one


def parse_manifest(raw: Mapping[str, Any]) -> SetupManifest:
    """Validate ``raw``; raises ``SetupError`` when anything is missing or unsafe."""
    try:
        c = raw["comfyui"]
        a = c["asset"]
        url = str(a["url"])
        name = str(a["name"])
        folder = str(c["folder"])
        sha = str(a["sha256"]).lower()
        size = int(a["size"])
        nodes = tuple(
            NodeSpec(n["repo"], n["folder"], n["commit"], n.get("license", ""), str(n.get("files_sha256") or "").lower())
            for n in raw.get("nodes", [])
        )
        pip = tuple(str(p) for p in raw.get("pip", []))
        older = c.get("older_gpus") or {}
        older_asset = None
        if older:
            oa = older["asset"]
            older_asset = (str(oa["name"]), str(oa["url"]), int(oa["size"]), str(oa["sha256"]).lower())
        older_below = float(older.get("below_compute") or 0.0)
        amd = c.get("amd") or {}
        amd_asset = None
        if amd:
            aa = amd["asset"]
            amd_asset = (str(aa["name"]), str(aa["url"]), int(aa["size"]), str(aa["sha256"]).lower())
        intel = c.get("intel") or {}
        intel_asset = None
        if intel:
            ia = intel["asset"]
            intel_asset = (str(ia["name"]), str(ia["url"]), int(ia["size"]), str(ia["sha256"]).lower())
        drivers = tuple(
            (build, _driver(asset["min_driver"]))
            for build, asset in (("nvidia", a), ("cu126", (older or {}).get("asset") or {}))
            if asset.get("min_driver")
        )
        measured = tuple(
            (build, int(part.get("files") or 0), int(part.get("unpacked_bytes") or 0))
            for build, part in (("cu126", older), ("amd", amd), ("intel", intel))
        )
        unpacker = _pinned(raw["unpacker"], UNPACKER_PREFIX) if raw.get("unpacker") else None
        wheels = tuple(_pinned(w, WHEEL_PREFIX) for w in raw.get("wheels", []))
    except (KeyError, TypeError, ValueError) as err:
        raise SetupError(f"comfy_setup.json is incomplete: {err!r}") from err
    others = [asset for asset in (older_asset, amd_asset, intel_asset) if asset]
    for u in (url, *(asset[1] for asset in others)):
        if not u.startswith(RELEASE_PREFIXES):
            raise SetupError(f"the ComfyUI archive must come from the official GitHub releases: {u}")
    if older_asset and (
        not downloads.is_safe_name(older_asset[0]) or not _SHA_RE.match(older_asset[3]) or older_asset[2] <= 0
    ):
        raise SetupError("comfy_setup.json: the archive for older cards needs a safe name, its size and a SHA-256")
    if amd_asset and (not downloads.is_safe_name(amd_asset[0]) or not _SHA_RE.match(amd_asset[3]) or amd_asset[2] <= 0):
        raise SetupError("comfy_setup.json: the archive for AMD cards needs a safe name, its size and a SHA-256")
    if intel_asset and (
        not downloads.is_safe_name(intel_asset[0]) or not _SHA_RE.match(intel_asset[3]) or intel_asset[2] <= 0
    ):
        raise SetupError("comfy_setup.json: the archive for Intel cards needs a safe name, its size and a SHA-256")
    if not downloads.is_safe_name(name) or not downloads.is_safe_name(folder):
        raise SetupError("comfy_setup.json holds an unsafe file or folder name")
    if not _SHA_RE.match(sha) or size <= 0:
        raise SetupError("comfy_setup.json needs the archive size and a SHA-256")
    for n in nodes:
        try:
            downloads.validate_node_spec(n.repo, n.folder, n.commit)
        except ValueError as err:
            raise SetupError(str(err)) from err
        if n.files_sha256 and not _SHA_RE.match(n.files_sha256):
            raise SetupError(f"comfy_setup.json: files_sha256 of {n.folder} is not a SHA-256")
    for p in pip:
        if not _PIP_RE.match(p):
            raise SetupError(f"pip packages must be pinned with ==: {p!r}")
    return SetupManifest(
        version=str(c.get("version", "")),
        release_page=str(c.get("release_page", "")),
        folder=folder,
        archive_name=name,
        archive_url=url,
        archive_size=size,
        archive_sha256=sha,
        unpacked_bytes=int(c.get("unpacked_bytes") or 0),
        amd_instructions=str(c.get("amd_instructions", "")),
        nodes=nodes,
        pip=pip,
        older_asset=older_asset,
        older_below_compute=older_below,
        amd_asset=amd_asset,
        intel_asset=intel_asset,
        files=int(c.get("files") or 0),
        drivers=drivers,
        measured=measured,
        unpacker=unpacker,
        wheels=wheels,
    )


def manifest_candidates() -> list[Path]:
    """Where ``comfy_setup.json`` may live: next to the plug-in (copied install) or in the repo."""
    plugin_dir = Path(__file__).resolve().parent.parent
    return [plugin_dir / "models" / MANIFEST_FILENAME, plugin_dir.parent / "models" / MANIFEST_FILENAME]


def load_manifest(path: Path | None = None) -> SetupManifest:
    """Load the bundled manifest (or ``path``)."""
    for candidate in [path] if path else manifest_candidates():
        if candidate and candidate.is_file():
            with open(candidate, encoding="utf-8") as fh:
                return parse_manifest(json.load(fh))
    raise SetupError("comfy_setup.json was not found next to the plug-in; reinstall Roodini")


def total_download_bytes(manifest: SetupManifest, model_sizes: list[int]) -> int:
    """What the first run downloads in all: ComfyUI plus the starting models."""
    return manifest.download_bytes + sum(model_sizes)


def download_notice(manifest: SetupManifest) -> str:
    """The size the notice shows, as plain words (``about 1.9 GB``)."""
    return f"about {human_size(manifest.download_bytes)}"


# ------------------------------------------------------------------- paths ----


def default_install_dir(env: Mapping[str, str] | None = None) -> Path:
    """``%LOCALAPPDATA%\\Roodini\\ComfyUI`` (``~/.roodini/ComfyUI`` elsewhere), or the ``OpenFill`` folder of the
    same name where ComfyUI was downloaded before the rename: that engine keeps working where it is
    (:func:`legacy.managed_engine_dir`). ``ROODINI_INSTALL_DIR`` (or ``OPENFILL_INSTALL_DIR``) is a test hook:
    install somewhere else than the user's profile."""
    return legacy.managed_engine_dir(os.environ if env is None else env)


def comfy_dir_for(install_dir: Path, manifest: SetupManifest) -> Path:
    """The ComfyUI folder (the one holding ``python_embeded``) inside ``install_dir``."""
    return Path(install_dir) / manifest.folder


# --------------------------------------------------------------- detection ----


@dataclass(frozen=True)
class Candidate:
    """A ComfyUI install found on this PC."""

    path: Path
    source: str  # plain words: "portable folder", "Stability Matrix", ...


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


# Fixed places people unpack the portable build to (plus Pinokio's root).
FIXED_ROOTS = (Path("C:/AI/ComfyUI"), Path("C:/"), Path("C:/ComfyUI"))
FIXED_PINOKIO = (Path("C:/pinokio"),)
# Comfy Desktop, the app of ComfyUI's makers, keeps a list of what it has set up in a folder with one of these names (read in
# its source; on Linux it is the second one).
DESKTOP_APPS = ("Comfy Desktop", "comfyui-desktop-2")


def fixed_drives() -> list[Path]:
    """The roots of the drives in this computer (Windows). Network drives are left out: asking one that sleeps, or a computer
    that is off, holds everything up for a minute."""
    if sys.platform != "win32":
        return []
    kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
    letters = kernel.GetLogicalDrives()
    roots = [f"{chr(65 + i)}:\\" for i in range(26) if letters >> i & 1]
    return [Path(root) for root in roots if kernel.GetDriveTypeW(root) == 3]


def _portables_in(folder: Path) -> list[Path]:
    """Folders right in ``folder`` that sound like ComfyUI: Windows' Explorer unpacks the archive into one named after it."""
    try:
        with os.scandir(folder) as found:
            return [Path(e.path) for e in sorted(found, key=lambda e: e.name) if "comfy" in e.name.lower() and e.is_dir()]
    except OSError:
        return []


def _portables_on(drives: Iterable[Path], wait: float = 1.0) -> dict[Path, list[Path]]:
    """The same for each drive, right on it and in its folder "AI", asked side by side. A drive that sleeps takes many seconds
    to wake up and a broken one never answers: those are left out, and a window that opens does not wait for them."""
    found: dict[Path, list[Path]] = {}

    def look(drive: Path) -> None:
        found[drive] = [*_portables_in(drive), *_portables_in(drive / "AI")]

    threads = [threading.Thread(target=look, args=(drive,), name="drive", daemon=True) for drive in drives]
    end = time.monotonic() + wait
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(max(0.0, end - time.monotonic()))
    return dict(found)


def _desktop_installs(settings: Path) -> list[Path]:
    """The folders in Comfy Desktop's list: an array with an ``installPath`` each, in which ``ComfyUI`` lies."""
    try:
        listed = json.loads((settings / "installations.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    paths = [one.get("installPath") for one in listed if isinstance(one, dict)] if isinstance(listed, list) else []
    return [Path(path) / "ComfyUI" for path in paths if isinstance(path, str) and path]


def _candidate_paths(
    env: Mapping[str, str], home: Path, fixed: tuple[Path, ...], pinokio: tuple[Path, ...], drives: Iterable[Path] = ()
) -> list[tuple[Path, str]]:
    appdata = Path(env["APPDATA"]) if env.get("APPDATA") else home / "AppData" / "Roaming"
    local = Path(env["LOCALAPPDATA"]) if env.get("LOCALAPPDATA") else home / "AppData" / "Local"
    out: list[tuple[Path, str]] = [(default_install_dir(env) / "ComfyUI_windows_portable", "installed by Roodini")]
    if not legacy.env("INSTALL_DIR", env):  # the other managed folder (before or after the rename) too
        for other in legacy.managed_engine_dirs(env)[1:]:
            out.append((other / "ComfyUI_windows_portable", "installed by Roodini"))
    on_drives = _portables_on(drives)
    for drive in on_drives:  # where the setup puts it when it does not fit into the usual place
        out.append((drive / "Roodini" / "ComfyUI" / "ComfyUI_windows_portable", "installed by Roodini"))
    for root in (*fixed, home, home / "ComfyUI"):
        out.append((root / "ComfyUI_windows_portable", "portable folder"))
    for folder in ("Downloads", "Desktop", "Documents"):
        out.append((home / folder / "ComfyUI_windows_portable", "portable folder"))
        out.append((home / folder / "ComfyUI", "portable folder"))
        cloud = [Path(env["OneDrive"])] if env.get("OneDrive") else []  # it takes over the desktop of many new computers
        for root in (home, *cloud):
            out += [(path, "portable folder") for path in _portables_in(root / folder)]
    out += [(path, "portable folder") for listed in on_drives.values() for path in listed]
    # A git checkout with a venv in the home folder (the usual place on macOS and Linux).
    out.append((home / "ComfyUI", "ComfyUI folder"))
    out.append((home / "AI" / "ComfyUI", "ComfyUI folder"))
    xdg_config = Path(env["XDG_CONFIG_HOME"]) if env.get("XDG_CONFIG_HOME") else home / ".config"
    xdg_data = Path(env["XDG_DATA_HOME"]) if env.get("XDG_DATA_HOME") else home / ".local" / "share"
    # Comfy Desktop: from its list, and what lies in its usual places in case the list has another name.
    for settings in (appdata, home / "Library/Application Support", xdg_data):
        for name in DESKTOP_APPS:
            out += [(path, "Comfy Desktop") for path in _desktop_installs(settings / name)]
    for usual in (local / "Comfy-Desktop" / "ComfyUI-Installs", home / "ComfyUI-Installs"):
        try:
            out += [(path / "ComfyUI", "Comfy Desktop") for path in sorted(usual.iterdir())]
        except OSError:
            continue
    # ComfyUI Desktop, the app before it, remembers where the user put its files.
    for desktop in (appdata, home / "Library/Application Support", xdg_config):
        base = _read_json(desktop / "ComfyUI" / "config.json").get("basePath")
        if isinstance(base, str) and base:
            out.append((Path(base), "ComfyUI Desktop"))
    # Stability Matrix: the library may have been moved; its default is %APPDATA%\StabilityMatrix.
    libs = [
        appdata / "StabilityMatrix",
        local / "StabilityMatrix",
        home / "Library/Application Support/StabilityMatrix",
        xdg_data / "StabilityMatrix",
    ]
    for settings in (appdata / "StabilityMatrix" / "library.json", appdata / "StabilityMatrix" / "settings.json"):
        lib = _read_json(settings).get("LibraryPath") or _read_json(settings).get("libraryPath")
        if isinstance(lib, str) and lib:
            libs.insert(0, Path(lib))
    for lib in libs:
        out.append((lib / "Data" / "Packages" / "ComfyUI", "Stability Matrix"))
        out.append((lib / "Packages" / "ComfyUI", "Stability Matrix"))
    # Pinokio keeps ComfyUI in api/comfy.git/app.
    for root in (home / "pinokio", *pinokio):
        out.append((root / "api" / "comfy.git" / "app", "Pinokio"))
    return out


def _runs_here(folder: Path) -> bool:
    """A ComfyUI Roodini can start. One without a Python of its own would run on Roodini's, which has no PyTorch; only on
    Linux is that the system's Python, and may have it."""
    return comfy_layout(folder) is not None and (engine_doctor.own_python(folder) or sys.platform.startswith("linux"))


def detect_comfy(
    env: Mapping[str, str] | None = None,
    home: Path | None = None,
    usable: Callable[[Path], bool] = _runs_here,
    fixed_roots: tuple[Path, ...] | None = None,
    pinokio_roots: tuple[Path, ...] = FIXED_PINOKIO,
) -> list[Candidate]:
    """ComfyUI installs this plug-in can run, best first, without duplicates.

    ``usable`` decides whether a folder is a ComfyUI it can start (default: it has the
    portable or checkout layout and a Python). A portable folder that was unpacked
    into a folder of the same name (``X/ComfyUI_windows_portable/ComfyUI_windows_portable``)
    is found too. ``fixed_roots``: where else to look, by default the usual places and
    the drives in this computer. Never raises.
    """
    env = os.environ if env is None else env
    home = home or Path.home()
    drives: list[Path] = []
    if legacy.env("NO_FIXED_ROOTS", env):  # test hook (ROODINI_ or OPENFILL_), the name install.ps1 reads
        fixed_roots, pinokio_roots = (), ()
    elif fixed_roots is None:
        fixed_roots, drives = FIXED_ROOTS, fixed_drives()
    found: list[Candidate] = []
    seen: set[str] = set()
    for path, source in _candidate_paths(env, home, fixed_roots, pinokio_roots, drives):
        for p in (path, path / "ComfyUI_windows_portable"):
            try:
                key = os.path.normcase(str(p))
                if key in seen:
                    continue
                if p.is_dir() and usable(p):
                    seen.add(key)
                    found.append(Candidate(p, source))
            except OSError:
                continue
    return found


# ----------------------------------------------------------------- preflight ----

# Where to read how to install ComfyUI by hand where Download ComfyUI cannot help.
MANUAL_INSTALL = "https://github.com/Comfy-Org/ComfyUI/blob/master/docs/installation.md"
MANUAL_INSTALL_MAC = MANUAL_INSTALL + "#apple-mac-silicon"
MANUAL_INSTALL_LINUX = MANUAL_INSTALL + "#manual-install-windows-linux"
MANUAL_INSTALL_LINUX_AMD = MANUAL_INSTALL + "#amd-gpus-linux"
# Which cards ComfyUI's build for AMD cards runs on, in plain words.
AMD_BUILD_CARDS = "Radeon RX 7000 and RX 9000 cards and Ryzen AI 300 and Ryzen AI Max chips"


@dataclass(frozen=True)
class Check:
    """One line of the pre-flight report. ``level`` is ok, warn or block."""

    key: str
    level: str
    message: str


@dataclass(frozen=True)
class Preflight:
    """Result of :func:`preflight`; ``gpu`` is nvidia, amd, other (Intel), none or unknown."""

    checks: tuple[Check, ...]
    gpu: str
    gpu_name: str = ""
    older_gpu: bool = False  # an NVIDIA card the main build's PyTorch cannot run: use the build for older cards
    amd_build: bool = False  # an AMD card: download ComfyUI's build for AMD cards (ROCm)

    @property
    def blocked(self) -> bool:
        """A check that stops the install outright (not enough disk space)."""
        return any(c.level == "block" for c in self.checks)

    @property
    def needs_cpu_choice(self) -> bool:
        """No card the download can use: it only makes sense as the very slow CPU route."""
        return self.gpu != "nvidia" and not self.amd_build

    def manifest(self, manifest: SetupManifest) -> SetupManifest:
        """The manifest of the archive these checks picked (AMD, older NVIDIA cards or the main one)."""
        return manifest.chosen(self.older_gpu, self.amd_build)

    def text(self) -> str:
        """All messages, one per line."""
        return "\n".join(c.message for c in self.checks)


def gpu_kind(names: list[str] | None, nvidia_found: bool, vendor: str = "") -> str:
    """``nvidia`` / ``amd`` / ``other`` (Intel) / ``none`` (no card named) / ``unknown`` (could not ask).

    ``vendor`` is what hardware detection found (``Hardware.gpu_vendor``); the adapter
    ``names`` decide when it found nothing."""
    if nvidia_found or vendor == "nvidia" or any("nvidia" in n.lower() for n in names or []):
        return "nvidia"
    if vendor == "amd" or any(("amd" in n.lower() or "radeon" in n.lower()) for n in names or []):
        return "amd"
    if vendor == "intel":
        return "other"
    if names is None:
        return "none" if vendor == "none" else "unknown"
    for n in names:
        low = n.lower()
        if any(v in low for v in ("intel", "arc")) and "microsoft basic" not in low:
            return "other"
    return "none"


def video_controller_names(runner: Callable[..., Any] = subprocess.run) -> list[str] | None:
    """Names of the PC's graphics adapters (Windows, via PowerShell), or None when they cannot be listed."""
    if sys.platform != "win32":
        return None
    try:
        r = runner(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "(Get-CimInstance Win32_VideoController).Name",
            ],
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if getattr(r, "returncode", 1) != 0:
        return None
    return [ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip()]


def preflight(
    manifest: SetupManifest,
    hw: Any,
    adapters: list[str] | None,
    free_bytes: int | None,
    target: Path,
    port: int,
    port_in_use: bool,
    need_bytes: int = NEED_FREE_BYTES,
    platform: str = sys.platform,
) -> Preflight:
    """Plain-words checks before the big download. ``hw`` is a :class:`hardware.Hardware`."""
    if platform != "win32":
        # The pinned download is the Windows portable build (python_embeded\python.exe).
        system = "macOS" if platform == "darwin" else "Linux"
        manual = MANUAL_INSTALL_MAC if platform == "darwin" else MANUAL_INSTALL_LINUX
        return Preflight(
            (
                Check(
                    "platform",
                    "block",
                    f"Download ComfyUI only sets up the Windows build, which does not run on {system}. Install "
                    f"ComfyUI yourself ({manual}) in a folder with a venv, then choose 'I already have ComfyUI'."
                    + (
                        f" For an AMD card, install PyTorch for ROCm as ComfyUI's instructions say "
                        f"({MANUAL_INSTALL_LINUX_AMD})."
                        if system == "Linux" and getattr(hw, "gpu_vendor", "") == "amd"
                        else ""
                    ),
                ),
            ),
            "amd" if getattr(hw, "gpu_vendor", "") == "amd" else "unknown",
        )
    checks: list[Check] = []
    path_problem = windows_path_problem(comfy_dir_for(target, manifest) / "python_embeded" / "python.exe", platform)
    if path_problem:
        checks.append(Check("path", "block", path_problem))
    kind = gpu_kind(
        adapters,
        bool(getattr(hw, "gpu_name", None) and getattr(hw, "gpu_source", "") in ("nvidia-smi", "nvml")),
        getattr(hw, "gpu_vendor", ""),
    )
    name = getattr(hw, "gpu_name", None) or ""
    vram = getattr(hw, "vram_gb", None)
    if kind == "amd" and not name:
        name = next((n for n in adapters or [] if "amd" in n.lower() or "radeon" in n.lower()), "")
    amd_build = False
    if kind == "nvidia":
        if vram is not None and vram < MIN_VRAM_GB:
            checks.append(
                Check(
                    "gpu",
                    "warn",
                    f"{name} has {vram:.0f} GB of graphics memory. That is below the {MIN_VRAM_GB:.0f} GB the "
                    "smallest model needs, so fills will be slow or fail.",
                )
            )
        else:
            mem = f" ({vram:.0f} GB graphics memory)" if vram else ""
            checks.append(Check("gpu", "ok", f"Graphics card: {name or 'NVIDIA'}{mem}."))
        if manifest.needs_older_build(getattr(hw, "compute_capability", None)):
            checks.append(
                Check(
                    "gpu_build",
                    "ok",
                    f"{name or 'This card'} is older than the RTX 20 series, so Roodini downloads ComfyUI's "
                    "build for older NVIDIA cards (CUDA 12.6). The standard build would not run on it.",
                )
            )
    elif kind == "amd":
        support = hardware.amd_build_support(name)
        card = name or "This PC's AMD graphics card"
        if support == "no" or not manifest.amd_asset:
            checks.append(
                Check(
                    "gpu",
                    "warn",
                    f"{card} is older than the cards ComfyUI's build for AMD cards runs on ({AMD_BUILD_CARDS}). "
                    "ComfyUI's own instructions for AMD cards on Windows cover more of them: follow them "
                    f"({manifest.amd_instructions}), then choose 'I already have ComfyUI'. The download below "
                    "would run on the processor only, which is very slow.",
                )
            )
        else:
            amd_build = True
            mem = f" ({vram:.0f} GB graphics memory)" if vram else ""
            if support == "unknown":
                checks.append(
                    Check(
                        "gpu",
                        "warn",
                        f"Graphics card: {card}{mem}. Roodini downloads ComfyUI's build for AMD cards, which runs "
                        f"on {AMD_BUILD_CARDS}. Roodini could not tell which Radeon this is; if it is older, "
                        f"follow ComfyUI's instructions for AMD cards ({manifest.amd_instructions}) instead.",
                    )
                )
            elif vram is not None and vram < MIN_VRAM_GB:
                checks.append(
                    Check(
                        "gpu",
                        "warn",
                        f"{card} has {vram:.0f} GB of graphics memory. That is below the {MIN_VRAM_GB:.0f} GB the "
                        "smallest model needs, so fills will be slow or fail. Roodini downloads ComfyUI's build "
                        "for AMD cards.",
                    )
                )
            else:
                checks.append(
                    Check(
                        "gpu",
                        "ok",
                        f"Graphics card: {card}{mem}. Roodini downloads ComfyUI's build for AMD cards (ROCm).",
                    )
                )
            checks.append(
                Check(
                    "gpu_build",
                    "ok",
                    "AMD support in Roodini is new and has not been tested on an AMD card yet. If something "
                    "does not work, please tell me on the Issues page.",
                )
            )
    elif kind == "other":
        checks.append(
            Check(
                "gpu",
                "warn",
                "This PC has an Intel graphics card. The download below is the NVIDIA build and would run on the "
                "processor only, which is very slow.",
            )
        )
    elif kind == "none":
        checks.append(
            Check(
                "gpu",
                "warn",
                "No dedicated graphics card was found. ComfyUI would run on the processor, which is very slow "
                "(minutes per fill instead of seconds).",
            )
        )
    else:
        checks.append(
            Check(
                "gpu",
                "warn",
                "Could not check the graphics card. The download is the NVIDIA build; without an NVIDIA card "
                "it would run on the processor only, which is very slow.",
            )
        )
    if free_bytes is None:
        checks.append(Check("disk", "warn", f"Could not check the free space on the drive of {target}."))
    elif free_bytes < need_bytes:
        checks.append(
            Check(
                "disk",
                "block",
                f"Not enough free disk space on the drive of {target}: about {human_size(need_bytes)} are needed "
                f"(ComfyUI, its unpacked copy and the first models), {human_size(free_bytes)} are free. Free up "
                "space or choose another folder.",
            )
        )
    else:
        checks.append(
            Check("disk", "ok", f"Free disk space: {human_size(free_bytes)} (needs {human_size(need_bytes)}).")
        )
    if port_in_use:
        checks.append(
            Check(
                "port",
                "warn",
                f"Port {port} is already in use. If a ComfyUI is already running, choose 'I already have ComfyUI'; "
                "otherwise close the program using it before generating.",
            )
        )
    else:
        checks.append(Check("port", "ok", f"Port {port} is free."))
    older = kind == "nvidia" and manifest.needs_older_build(getattr(hw, "compute_capability", None))
    return Preflight(tuple(checks), kind, name, older, amd_build)


# -------------------------------------------------------------------- setup ----


def system_tar() -> str | None:
    """Windows' own ``tar.exe`` (bsdtar, reads .7z). Not the PATH one: Git's GNU tar cannot read .7z."""
    root = os.environ.get("SYSTEMROOT", r"C:\Windows")
    p = Path(root) / "System32" / "tar.exe"
    return str(p) if p.is_file() else None


ProgressSetupFn = Callable[[str, int, int], None]  # state, done, total


def folder_bytes(path: Path) -> int:
    """Total size of the files below ``path`` (0 when it does not exist)."""
    total = 0
    stack = [str(path)]
    while stack:
        try:
            with os.scandir(stack.pop()) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        else:
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def overall_fraction(state: str, done: int, total: int) -> float:
    """0..1 over the whole setup for a task status (``state``, ``done`` of ``total``)."""
    lo, hi = STATE_SPAN.get(state, (0.0, 0.0))
    inner = min(1.0, done / total) if total and state in ("downloading", "unpacking") else 0.0
    return lo + (hi - lo) * inner


# ----------------------------------------------- the programs of the setup ----


@contextlib.contextmanager
def no_error_boxes() -> Iterator[None]:
    """What is started in here inherits that Windows opens no box of its own when a program crashes or a library does not
    load. Behind a hidden program such a box holds everything up until somebody clicks it away."""
    if sys.platform != "win32":
        yield
        return
    kernel, quiet = ctypes.windll.kernel32, 0x8003  # type: ignore[attr-defined]
    before = kernel.SetErrorMode(quiet)
    kernel.SetErrorMode(before | quiet)
    try:
        yield
    finally:
        kernel.SetErrorMode(before)


def threads_env() -> dict[str, str]:
    """What an engine that computes on the processor is started with. PyTorch takes every thread there is, and they wait for
    each other in a tight loop: as soon as another program works too, a second becomes minutes. With half of them it does not."""
    if os.environ.get("OMP_NUM_THREADS"):
        return {}  # the person's own choice
    return {"OMP_NUM_THREADS": str(min(8, max(2, (os.cpu_count() or 4) // 2)))}


STARTS_WITHIN = 10.0  # seconds; a virus scanner looks at a new program before anybody may start it


def _start(cmd: list[str], cwd: Path, popen: Callable[..., Any], cancel: Callable[[], bool],
           more_env: Mapping[str, str] | None = None, **streams: Any) -> Any:
    """Start a program of the setup. The worker's ``popen`` hides it, ties it to the worker and gives it a low priority; the
    plain one has to be told. What Roodini's own Python was started with is none of its business."""
    if popen is subprocess.Popen and sys.platform == "win32":
        streams["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
    env = {name: value for name, value in os.environ.items() if not name.upper().startswith(("PYTHON", "PIP_"))}
    env.update({"PYTHONIOENCODING": "utf-8", "PIP_CONFIG_FILE": os.devnull, **(more_env or {})})
    end = time.monotonic() + STARTS_WITHIN
    while True:
        with no_error_boxes():
            try:
                return popen(cmd, cwd=str(cwd), stdin=subprocess.DEVNULL, env=env, **streams)
            except OSError as err:
                if not isinstance(err, PermissionError) or time.monotonic() >= end:
                    raise StepError(*engine_doctor.from_error(err)) from err
        if cancel():
            raise _cancelled()
        time.sleep(0.25)


def _stop(proc: Any) -> None:
    """End a program and what it has started: the python.exe of a venv is only a starter for the real one."""
    if sys.platform == "win32":
        tool = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "taskkill.exe"
        with contextlib.suppress(OSError, subprocess.SubprocessError, AttributeError):
            subprocess.run([str(tool), "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=20,
                           creationflags=subprocess.CREATE_NO_WINDOW)
    with contextlib.suppress(OSError):
        proc.kill()
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(timeout=20)


def _cancelled() -> downloads.DownloadError:
    return downloads.DownloadError("cancelled", "setup cancelled")


def _listen(cmd: list[str], cwd: Path, popen: Callable[..., Any], cancel: Callable[[], bool],
            hear: Callable[[str], None]) -> int:
    """Run ``cmd``, hand on every line it writes, and return how it ended. ``cancel`` is asked four times a second, also while
    the program is silent: unpacking one large file takes a while."""
    proc = _start(cmd, cwd, popen, cancel, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    lines: queue.SimpleQueue[bytes | None] = queue.SimpleQueue()

    def read() -> None:
        with contextlib.suppress(OSError, ValueError), proc.stdout:
            for raw in proc.stdout:
                lines.put(raw)
        lines.put(None)

    threading.Thread(target=read, name="setup output", daemon=True).start()
    asked, over = 0.0, 0
    try:
        while over < 8:
            try:
                raw = lines.get(timeout=0.25)
            except queue.Empty:
                raw = b""
                over += proc.poll() is not None  # it has ended, but something it started keeps the line open
            if raw is None:
                break
            if raw:
                hear(raw.decode("utf-8", "replace").rstrip("\r\n"))
            if time.monotonic() - asked >= 0.25:
                asked = time.monotonic()
                if cancel():
                    raise _cancelled()
        while True:
            try:
                return proc.wait(timeout=0.25)
            except subprocess.TimeoutExpired:
                if cancel():
                    raise _cancelled() from None
    except BaseException:
        _stop(proc)
        raise


# ---------------------------------------------------------------- five steps ----
# ``fetch(url, dest, size, sha256)`` is the worker's patient download and tells its own progress, ``popen`` starts a program
# tied to the worker, ``say(state, done, total)`` takes the words of STATES, ``cancel()`` is asked often.

Fetch = Callable[[str, Path, "int | None", "str | None"], None]
Say = Callable[[str, int, int], None]

DOWNLOADS = ".download"  # in the engine's folder: the archive, and what else is needed until it has started once
TEST_LOG = "engine-test.log"
ROOM_AGAIN = GB  # what a full drive has to have free before it is tried again, or more than what was not enough
CARD_TROUBLE = engine_doctor.CARD  # what the processor can stand in for
SPOILED = ("damaged", "halfdone", "crash", "scanner", "virus", "unknown")  # what another copy of the engine may help against


Trouble = tuple[str, str, int]  # held, disk or drive ("" when all is well); about which file or drive; the bytes that are missing
_FINE: Trouble = ("", "", 0)


class _Waits:
    """Patience for what passes by itself: a file that another program holds, a full drive, one that was unplugged.
    ``waiting`` is told why, as in ``downloads.patient``. Without it the caller has its own patience: after a moment it gets
    what Windows said, a :class:`PermissionError` for instance, or ``StepError("disk")``."""

    QUIET, BRIEF, PAUSE = 30.0, 2.0, 0.25  # seconds; a virus scanner lets go of a file within the first

    def __init__(self, cancel: Callable[[], bool], waiting: Callable[..., None] | None) -> None:
        self.waiting, self._cancel, self._asked, self._held = waiting, cancel, 0.0, 0.0

    def stop(self) -> None:
        """Raises when somebody asked to stop. May be called for every file."""
        if time.monotonic() - self._asked >= 0.2:
            self._asked = time.monotonic()
            if self._cancel():
                raise _cancelled()

    def until_over(self, trouble: Callable[[], Trouble], began: float = 0.0) -> None:
        """Ask ``trouble()`` until it says that all is well. A held file is a matter of seconds, so nobody is told at first."""
        began, told, at = began or time.monotonic(), "", 0.0
        while True:
            why, detail, need = trouble()
            if not why:
                break
            self.stop()
            now = time.monotonic()
            if self.waiting is None:
                if now - began >= self.BRIEF:
                    raise _as_error(why, detail)
            elif (why != "held" or now - began >= self.QUIET) and (why != told or now - at >= 5):
                self.waiting(why=why, until=time.time() + 5, detail=detail, need=need)
                told, at = why, now
            time.sleep(self.PAUSE)
        if told:
            self.waiting(why="")

    @staticmethod
    def reason(err: OSError, path: str | Path) -> str:
        """Which of the troubles that pass this is, "" for none."""
        if not _root_there(path):
            return "drive"
        if err.errno == errno.ENOSPC or getattr(err, "winerror", None) in (39, 112):
            return "disk"
        return "held" if isinstance(err, PermissionError) else ""

    def do(self, action: Callable[[], Any], path: str | Path) -> Any:
        """``action``, again and again while its file is held or its drive is full or away."""
        done: list[Any] = []

        def trouble() -> Trouble:
            try:
                done.append(action())
                return _FINE
            except OSError as err:
                why = self.reason(err, path)
                if not why:
                    raise
                return why, os.path.basename(str(path)), ROOM_AGAIN if why == "disk" else 0

        self.until_over(trouble)
        return done[0]

    def drive(self, folder: Path) -> None:
        self.until_over(lambda: _FINE if _root_there(folder) else ("drive", folder.anchor, 0))

    def room(self, folder: Path, need: int) -> None:
        """Until the drive of ``folder`` has ``need`` bytes free. Where Windows does not say, it goes on."""

        def trouble() -> Trouble:
            try:
                short = need - shutil.disk_usage(folder).free
            except OSError:
                return _FINE
            return ("disk", human_size(short), short) if short > 0 else _FINE

        self.until_over(trouble)

    def before_the_next_try(self, err: OSError, folder: Path) -> None:
        """A step met ``err`` and is tried again from its beginning."""
        why = self.reason(err, folder)
        if why == "drive":
            self.drive(folder)
        elif why == "disk":
            self.room(folder, ROOM_AGAIN)
        else:
            now = time.monotonic()
            self._held = self._held or now
            name = os.path.basename(str(err.filename or folder))
            self.until_over(lambda: ("held", name, 0) if time.monotonic() < now + 5 else _FINE, began=self._held)


def _root_there(path: str | Path) -> bool:
    return os.path.exists(Path(path).anchor or os.curdir)


def _as_error(why: str, detail: str) -> Exception:
    if why == "disk":
        return StepError("disk", detail)
    if why == "drive":
        return FileNotFoundError(errno.ENOENT, "the drive is not there", detail)
    return PermissionError(errno.EACCES, "another program holds it", detail)


def set_up_engine(
    manifest: SetupManifest,
    install_dir: Path,
    *,
    fetch: Fetch,
    unpack: Callable[[Path, Path, Callable[[int], None]], list[str]],
    parts: Callable[[Path], None],
    try_out: Callable[[Path], dict[str, Any]],
    say: Say,
    fresh: str = "",
    log: Callable[[str], None] = lambda _t: None,
    cancel: Callable[[], bool] = lambda: False,
    waiting: Callable[..., None] | None = None,
    make_way: Callable[[], None] = lambda: None,
) -> Path:
    """Put Roodini's own engine in place, in the five STEPS; each is noted before it begins. Returns the engine's folder.

    A cut leads back to the beginning of its own step. An engine that works stays in use until its successor has arrived;
    ``make_way`` then asks one that runs to end, and comes back when it may be taken away (never during a job). ``fresh`` names
    a press of Repair: the engine is wanted once more although there is one. For an engine that is there, and when nobody wants
    it anew, only what is missing is added and the test runs again.

    The archive stays until the engine has started once, so whatever goes wrong before that needs no second download. Nothing
    the person put into an old engine, or changed in it, is deleted (engine_folder).

    Raises :class:`StepError` or ``downloads.DownloadError``. A held file, a full drive and one that was unplugged are waited
    for, and ``waiting`` is told. Without ``waiting`` they end as what Windows said (``OSError``, or ``StepError("disk")``),
    for a caller that waits itself and then calls again."""
    install_dir, waits = Path(install_dir), _Waits(cancel, waiting)
    comfy, files = comfy_dir_for(install_dir, manifest), manifest.files

    def note(**changes: Any) -> None:
        changes = {"folder": comfy.name, **changes}
        waits.do(lambda: set_engine(install_dir, **changes), install_dir / ENGINE_STATE_FILE)

    def ends() -> None:
        """An engine that runs is asked to end, and waited for."""
        make_way()
        waits.until_over(lambda: ("held", "python.exe", 0) if engine_folder.in_use(comfy) else _FINE)

    def unmark() -> None:
        for mark in UNPACK_MARKERS:
            waits.do(lambda path=install_dir / mark: path.unlink(missing_ok=True), install_dir / mark)

    def new_engine(said: dict[str, Any]) -> None:
        if engine_folder.is_link(comfy):
            raise StepError("exists", str(comfy))  # the person moved it to another drive: what lies there is not taken apart
        works, sha, unpacked = comfy_layout(comfy) is not None, manifest.archive_sha256, manifest.unpacked_bytes
        used = works or (os.path.lexists(comfy) and _was_used(install_dir, said))
        new = {"version": manifest.version, "sha256": sha, "build": manifest.build, "coming": sha, "files": 0, "cpu": False,
               "why": "", "device": "", "memory": 0, "driver": "", "failed": "", "later": []}
        say("downloading", 0, manifest.archive_size)
        if works:
            note(step="done", coming=sha)
        else:  # nobody can use a half one, and its room is needed
            note(step="loading", used=used, **new)
            ends()
            engine_folder.step_aside(comfy, waits, log, used)
            unmark()
        room = max(0, unpacked - (folder_bytes(comfy / engine_folder.PYTHON) if works else 0))
        same = (said.get("coming") or said.get("sha256") or sha) == sha
        archive = _load(manifest, install_dir, same, room, fetch, say, waits)
        say("unpacking", 0, files)
        waits.room(install_dir, room)
        ends()
        # After a cut in this step nobody names the press of Repair any more: it is noted, and this is still the engine it wanted.
        note(step="unpacking", fresh=fresh or said.get("fresh") or "", used=works, **new)
        if works:
            ends()  # from now on nobody starts it, but a moment ago somebody may have
            engine_folder.step_aside(comfy, waits, log, used)
            note(used=False)
        # A Roodini of 0.52 knows only this mark. Without it, it would take a half engine for a whole one, should the person go
        # back to it. The mark never lies beside an engine with the person's files: that version deletes what it marks.
        waits.do(lambda: (install_dir / UNPACK_MARKER).write_text("unpacking\n", encoding="utf-8"), install_dir / UNPACK_MARKER)
        _unpack(archive, comfy, unpacked, files, unpack, say, waits, log)
        note(step="parts", files=waits.do(lambda: engine_folder.note_files(comfy), comfy))

    def prove() -> None:
        say("trying", 0, 0)
        try:
            found = _with_room(lambda: try_out(comfy), install_dir, waits)
        except StepError as err:
            note(failed=err.code)
            raise
        now = engine_state(install_dir)
        version = now.get("version") or "v" + engine_doctor.version_of(comfy / "ComfyUI")
        note(version=version, step="done", coming="", failed="", **found)
        _drop_downloads(install_dir, log, keep_wheel=bool(now.get("later")))

    def five_steps() -> Path:
        waits.drive(install_dir)
        _make_folder(install_dir)
        said = waits.do(lambda: _noted(install_dir), install_dir / ENGINE_STATE_FILE) or engine_state(install_dir)
        if os.path.lexists(comfy) and not _made_here(comfy, said):
            raise StepError("exists", str(comfy))  # somebody's own ComfyUI lies where this one would go
        step = _first_step(comfy, said, fresh)
        cut_off = step in ("parts", "trying") and not said.get("failed")
        if step == "loading":
            new_engine(said)
            step = "parts"
        unmark()  # before the person's files come back into it
        packs = {node.folder for node in manifest.nodes}
        engine_folder.put_back(comfy, {*packs, downloads.BUNDLED_NODE_FOLDER, *LEGACY_BUNDLED_NODES}, waits, log)
        if step in ("parts", "done"):  # "done": it stays in use meanwhile, so its step stays too
            parts(comfy)
        if step == "parts":
            note(step="trying")
        try:
            prove()
        except StepError as err:
            if not cut_off or err.code not in SPOILED or not (install_dir / DOWNLOADS / manifest.archive_name).is_file():
                raise
            # When the power goes, Windows may not have written every file yet. The archive is still here.
            log(f"cut off after it was unpacked, and now it does not start ({err.code}: {err}): it is unpacked once more")
            note(step="unpacking", failed="")
            return five_steps()
        return comfy

    while True:
        try:
            return five_steps()
        except OSError as err:
            why = waits.reason(err, install_dir)
            log(f"the setup of the engine stopped{f' ({why})' if why else ''}: {err!r}")
            if not why:
                raise StepError(*engine_doctor.from_error(err)) from err
            if waiting is None:
                raise
            waits.before_the_next_try(err, install_dir)


def only_mine(place: Path) -> None:
    """A new folder at the root of Windows' drive takes over from it that every account of this computer may change what lies in it,
    and Roodini starts programs from there in this person's name. So it is made for this account alone. Not on another drive:
    there the engine is found again after a new Windows, for which this person is somebody else."""
    windows = (os.environ.get("SYSTEMDRIVE") or "C:").upper() + "\\"
    missing = [p for p in (place, *place.parents) if not os.path.lexists(p)]
    if sys.platform != "win32" or place.anchor.upper() != windows or not missing or place.is_relative_to(Path.home()):
        return
    from .key_store import current_user_sid

    icacls = Path(os.environ.get("SYSTEMROOT") or r"C:\Windows") / "System32" / "icacls.exe"
    try:
        people = [f"*{sid}:(OI)(CI)F" for sid in (current_user_sid(), "S-1-5-18", "S-1-5-32-544")]  # with Windows and administrators
        missing[-1].mkdir()
        subprocess.run([str(icacls), str(missing[-1]), "/inheritance:r", "/grant:r", *people], capture_output=True, check=False,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        pass  # whoever needs the folder next says why


def _make_folder(folder: Path) -> None:
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except PermissionError as err:  # not a file that somebody holds, so waiting would not help
        raise StepError("unknown", f"Windows does not let Roodini write to {folder}") from err


def _first_step(comfy: Path, said: Mapping[str, Any], fresh: str) -> str:
    """Where to begin: at the step a cut fell into, or at the first. A whole engine without a state file is done: a Roodini
    from before that file put it there."""
    step = said.get("step") or ("done" if comfy_layout(comfy) is not None else "loading")
    if step == "unreadable" and engine_folder.noted_files(comfy) and not engine_folder.gone(comfy):
        step = "parts"  # the state file is ruined, the engine is not
    if step == "done" and _marked(comfy.parent):
        step = "loading"  # an older Roodini began to put another one there, and was cut off
    if raw_layout(comfy) is None or step not in STEPS[2:] or (fresh and said.get("fresh") != fresh):
        return "loading"
    return step


def _marked(install_dir: Path) -> bool:
    return any((install_dir / mark).exists() for mark in UNPACK_MARKERS)


def _was_used(install_dir: Path, said: Mapping[str, Any]) -> bool:
    """Somebody has worked with the engine that lies there, although it does not work now. Then a file in it that is not as it
    came was changed by the person; in a half one it is only half written."""
    step = said.get("step", "done")
    return bool(said.get("used")) if step in STEPS[:2] else step in ("done", "unreadable") and not _marked(install_dir)


def _load(manifest: SetupManifest, install_dir: Path, same: bool, room: int, fetch: Fetch, say: Say, waits: _Waits) -> Path:
    """The archive, loaded and checked. ``same``: what lies there of it belongs to this version. ``room``: what the drive needs
    afterwards, so that nobody loads two gigabytes for an engine that does not fit."""
    archive = install_dir / DOWNLOADS / manifest.archive_name
    for old in (install_dir / DOWNLOADS).glob("*.7z*"):  # of another build, or of another version under the same name
        if not same or old.name not in (archive.name, archive.name + ".part"):
            waits.do(lambda path=old: path.unlink(missing_ok=True), old)
    here = next((path.stat().st_size for path in (archive, downloads.part_path(archive)) if path.is_file()), 0)
    waits.room(install_dir, max(0, manifest.archive_size - here) + room)
    say("verifying" if archive.is_file() else "downloading", 0, manifest.archive_size)
    fetch(manifest.archive_url, archive, manifest.archive_size, manifest.archive_sha256)
    say("verifying", 1, 1)
    return archive


def _unpack(archive: Path, comfy: Path, room: int, files: int, unpack: Callable[..., list[str]], say: Say, waits: _Waits,
            log: Callable[[str], None]) -> None:
    """The archive into its folder, whole: every name the unpacker printed must lead to a file afterwards."""
    install_dir, held = comfy.parent, 0
    tick = _twice_a_second(lambda n: say("unpacking", min(n, files) if files else n, files))
    while True:
        try:
            printed = unpack(archive, install_dir, tick)
            break
        except StepError as err:
            held += err.code == "held"
            if err.code not in ("disk", "drive", "held") or held > 3:
                raise
            log(f"unpacking stopped ({err.code}: {err}); it starts again")
        waits.drive(install_dir)
        engine_folder.step_aside(comfy, waits, log, used=False)  # gives the drive its room back
        room += ROOM_AGAIN
        waits.room(install_dir, room)
        waits.do(lambda: archive.open("rb").close(), archive)
        say("unpacking", 0, files)
    say("unpacking", files or len(printed), files)
    gone = engine_folder.not_there(comfy, printed)
    if gone:
        raise StepError("scanner", engine_doctor.taken_away(gone))
    if raw_layout(comfy) is None:
        raise StepError("damaged", f"no engine in {archive.name}")


def _with_room(test: Callable[[], dict[str, Any]], folder: Path, waits: _Waits) -> dict[str, Any]:
    """The engine writes a little when it starts. On a full drive its test waits for room, once."""
    try:
        return test()
    except StepError as err:
        if err.code != "disk":
            raise
    waits.room(folder, ROOM_AGAIN)
    return test()


def _made_here(comfy: Path, said: Mapping[str, Any]) -> bool:
    """Roodini put this engine there, so it may take it away again: it noted that (nobody else writes that file, and one that a
    power cut ruined still tells), or the folder is Roodini's own. Somebody's ComfyUI that lies where the engine would go is
    never touched."""
    if said.get("folder") == comfy.name or engine_folder.noted_files(comfy):
        return True
    if engine_folder.is_link(comfy):
        return False  # to a ComfyUI of the person's own
    if comfy.is_dir() and next(engine_folder.files_in(comfy), None) is None:
        return True  # nothing is in it
    if _marked(comfy.parent):
        return True
    own = (default_install_dir(), *legacy.managed_engine_dirs())
    return any(os.path.normcase(os.path.abspath(folder)) == os.path.normcase(os.path.abspath(comfy.parent)) for folder in own)


def _twice_a_second(tell: Callable[[int], None]) -> Callable[[int], None]:
    """An unpacker names a thousand files a second, and every word to the status is a write that is waited for."""
    last = [0.0]

    def tick(count: int) -> None:
        if time.monotonic() - last[0] >= 0.5:
            last[0] = time.monotonic()
            tell(count)

    return tick


def _drop_downloads(install_dir: Path, log: Callable[[str], None], keep_wheel: bool = False) -> None:
    """The archive and what else was loaded for it have done their work. A file that is held stays for the next time, and so
    does the wheel of a package that is still to come."""
    folder, waits = install_dir / DOWNLOADS, _Waits(lambda: False, None)
    try:
        for kind in ("*.7z", "7zr.exe", TEST_LOG, *(() if keep_wheel else ("*.whl",))):
            for path in (*folder.glob(kind), *folder.glob(kind + ".part")):
                waits.do(lambda path=path: path.unlink(missing_ok=True), path)
        if not (keep_wheel and any(folder.glob("*.whl"))):
            folder.rmdir()
    except FileNotFoundError:
        pass
    except OSError as err:
        log(f"{folder} stays for now: {err}")


# ---------------------------------------------------------- unpacking ----

_TAR_CANNOT = re.compile(r"unsupported|not supported|Unrecognized archive format", re.I)


def unpack_engine(
    manifest: SetupManifest,
    archive: Path,
    install_dir: Path,
    tick: Callable[[int], None],
    *,
    fetch: Fetch,
    cancel: Callable[[], bool],
    popen: Callable[..., Any] = subprocess.Popen,
) -> list[str]:
    """Unpack ``archive`` into ``install_dir`` and return the name of every file, to be looked for afterwards.

    With Windows' own tar.exe; where that cannot read the archive (Windows 10's was built without LZMA), with 7-Zip's small
    unpacker, which is fetched first. Both are started in the target folder and given short names only: tar cannot take every
    letter of a person's name from its command line."""
    install_dir, archive = Path(install_dir), Path(archive)
    short, comfy = os.path.join(DOWNLOADS, archive.name), comfy_dir_for(install_dir, manifest)
    unpacked, tool, tar = manifest.unpacked_bytes, manifest.unpacker, system_tar()
    if tar and _reads_7z(tar, install_dir, popen, cancel):
        code, names, said = _unpack_with([tar, "-xvf", short], "x ", install_dir, tick, cancel, popen)
        if code == 0:
            return names
        if not _TAR_CANNOT.search(" ".join(said)):
            raise _not_unpacked(code, names, said, archive, comfy, unpacked)
    if tool is None:
        raise StepError("unknown", f"nothing on this computer can unpack {archive.name}")
    program = install_dir / DOWNLOADS / tool.name
    fetch(tool.url, program, tool.size, tool.sha256)
    cmd = [str(program), "x", short, "-y", "-bb1", "-bso1", "-bse1", "-bsp0", "-sccUTF-8"]
    try:
        code, names, said = _unpack_with(cmd, "- ", install_dir, tick, cancel, popen)
    except StepError as err:
        if program.is_file():
            raise
        raise StepError("scanner", engine_doctor.taken_away([tool.name])) from err  # it was there a moment ago
    if code:
        raise _not_unpacked(code, names, said, archive, comfy, unpacked)
    return [name.replace("\\", "/") for name in names]


def _reads_7z(tar: str, cwd: Path, popen: Callable[..., Any], cancel: Callable[[], bool]) -> bool:
    said: list[str] = []
    try:
        _listen([tar, "--version"], cwd, popen, cancel, said.append)
    except StepError:
        return False
    return "liblzma" in " ".join(said)


def _unpack_with(cmd, begins, cwd, tick, cancel, popen) -> tuple[int, list[str], list[str]]:
    """(how it ended, the names it printed, everything else it said). Both unpackers print one line for each file and folder;
    tar's folders end with a "/", and only files are counted for the bar."""
    names: list[str] = []
    said: list[str] = []
    folders = 0

    def hear(line: str) -> None:
        nonlocal folders
        if line.startswith(begins):
            names.append(line[len(begins):])
            folders += line.endswith("/")
            tick(len(names) - folders)
        elif line.strip():
            said.append(line.strip())

    return _listen(cmd, cwd, popen, cancel, hear), names, said


def _not_unpacked(code: int, names: list[str], said: list[str], archive: Path, comfy: Path, unpacked: int) -> StepError:
    """Why an unpacker gave up. The archive itself is whole, its SHA-256 says so. 7-Zip repeats what Windows told it, in the
    person's language, so the drive and the archive are looked at instead of read about. tar adds a trouble to the file's
    name: "x folder/file: Can't create ...: Permission denied"."""
    said = [line for line in said if "delayed from previous" not in line]
    files = [name for name in names if re.search(r": .+: ", name)] + [line for line in said if line.startswith("ERROR")]
    other = [line for line in said if re.search(r"error|fail|can.?t|warning", line, re.I)] or said[-1:]
    detail = (files or other or [f"it ended with {code & 0xFFFFFFFF:#x}"])[0][:300]
    text = "\n".join(files + other)
    if not _root_there(comfy):
        return StepError("drive", detail)
    try:
        free = shutil.disk_usage(comfy.parent).free
    except OSError:
        free = unpacked + GB
    if "No space left on device" in text or free < max(200 * 1024**2, unpacked - folder_bytes(comfy)):
        return StepError("disk", detail)
    if code == 8 or re.search(r"allocate|enough memory", text, re.I):  # 8 is 7-Zip's number for that; tar has only 1
        return StepError("pagefile", detail)
    try:
        archive.open("rb").close()
    except PermissionError:
        return StepError("held", archive.name)
    except OSError:
        return StepError("scanner", engine_doctor.taken_away([archive.name]))
    return StepError("scanner" if files else "damaged", detail)


# ---------------------------------------------- the add-ons and OpenCV ----


def add_parts(
    manifest: SetupManifest,
    comfy_dir: Path,
    *,
    fetch: Fetch,
    say: Say,
    cancel: Callable[[], bool],
    log: Callable[[str], None] = lambda _t: None,
    popen: Callable[..., Any] = subprocess.Popen,
    fetch_once: Fetch | None = None,
) -> None:
    """The add-ons Roodini needs in its engine, and OpenCV. What is there already is left as it is.

    LaMa runs in the first add-on, so its failure counts. OpenCV only smooths what a fill starts from: it may fail, is noted
    then, and :func:`later_parts` tries it again. ``fetch_once`` is a download that gives up (by default after a minute that
    brought nothing), because one address that a school or a company blocks must not hold up the whole setup."""
    comfy_dir = Path(comfy_dir)
    install_dir, nodes_dir = comfy_dir.parent, default_custom_nodes_dir(comfy_dir)
    said = engine_state(install_dir)
    ours = _made_here(comfy_dir, said)
    for node in manifest.nodes:
        say("nodes", 0, 0)
        _add_on(node, comfy_dir, nodes_dir, ours, fetch, cancel, log)
    downloads.ensure_bundled_nodes(nodes_dir, log)
    if ours:  # somebody's own ComfyUI gets no Python package from Roodini
        say("packages", 0, 0)
        there = _opencv(manifest, comfy_dir, fetch_once or _for_a_minute(cancel), cancel, log, popen)
        later = [] if there else ["opencv"]
        if said.get("later", []) != later:
            set_engine(install_dir, later=later)
    say("packages", 1, 1)


def later_parts(
    manifest: SetupManifest,
    install_dir: Path,
    *,
    cancel: Callable[[], bool],
    log: Callable[[str], None] = lambda _t: None,
    popen: Callable[..., Any] = subprocess.Popen,
    fetch_once: Fetch | None = None,
) -> bool:
    """Once more what may be missing in an engine that is done (OpenCV); True when nothing is. For a worker with nothing
    else to do: costs one look at a small file when all is there."""
    install_dir = Path(install_dir)
    said = engine_state(install_dir)
    if said.get("step") != "done" or said.get("coming"):
        return True  # none, or its successor loads
    comfy = comfy_dir_for(install_dir, manifest)
    if said.get("later"):
        if not _opencv(manifest, comfy, fetch_once or _for_a_minute(cancel), cancel, log, popen):
            return False
        set_engine(install_dir, later=[])
    if (install_dir / DOWNLOADS).is_dir():
        _drop_downloads(install_dir, log)
    return True


def _add_on(node: NodeSpec, comfy_dir: Path, nodes_dir: Path, ours: bool, fetch: Fetch, cancel: Callable[[], bool],
            log: Callable[[str], None]) -> None:
    """One add-on at its pinned commit. The archive GitHub makes of a commit names it; its contents are compared too once their
    sum is pinned, because GitHub does not promise the same bytes for ever. An older one that Roodini put there works until
    the new one has arrived."""
    target, waits = nodes_dir / node.folder, _Waits(cancel, None)
    packed, half = nodes_dir / f".{node.folder}.zip", nodes_dir / f".{node.folder}.unpack"  # install_custom_node's own names
    marked = any((target / name).is_file() for name in engine_folder.COMMITS)
    if not marked and packed.is_file() and _holds(target, packed, node.commit):
        waits.do(lambda: (target / downloads.NODE_MARKER).write_text(node.commit + "\n", encoding="utf-8"), target)
        marked = True  # Roodini was cut off between moving it there and writing this
    noted = downloads.node_marker_commit(target)
    if os.path.lexists(target) and noted != node.commit:
        if not ours:
            log(f"{node.folder} is there already and stays as it is")
            return
        if not marked or engine_folder.add_on_changed(target):
            engine_folder.put_aside(target, comfy_dir.parent / engine_folder.KEPT_ADD_ONS, waits, log)
    python = (raw_layout(comfy_dir) or {}).get("python") or comfy_dir / engine_folder.PYTHON / "python.exe"
    for left in (1, 0):
        try:
            if noted != node.commit:
                nodes_dir.mkdir(parents=True, exist_ok=True)
                fetch(f"{node.repo.removesuffix('.git')}/archive/{node.commit}.zip", packed, None, None)
                engine_folder.delete_add_on(target, waits)
            downloads.install_custom_node(node.repo, node.folder, node.commit, nodes_dir, python, log, cancel=cancel)
            if node.files_sha256 and noted != node.commit and contents_sha256(target) != node.files_sha256:
                engine_folder.delete_add_on(target, waits)
                raise RuntimeError(f"{node.folder} does not hold the files it should")
            break
        except downloads.DownloadError:
            raise
        except (RuntimeError, EOFError, zipfile.BadZipFile, zlib.error) as err:
            log(f"{node.folder} arrived damaged: {err}")
            if not left:
                raise downloads.DownloadError("hash", f"{node.folder} arrived damaged twice: {err}") from err
    for rest in (packed, half):  # of one that was cut off after its mark was written
        engine_folder.delete(rest, waits)


def _holds(folder: Path, packed: Path, commit: str) -> bool:
    """``folder`` holds just the files of this archive of ``commit``."""
    try:
        with zipfile.ZipFile(packed) as z:
            brought = {one.filename.partition("/")[2]: one.CRC for one in z.infolist() if not one.is_dir()}
            of = z.comment.decode("ascii", "replace").strip()
        there = {name: zlib.crc32((folder / name).read_bytes()) for name in engine_folder.files_in(folder)}
    except (OSError, zipfile.BadZipFile):
        return False
    return of == commit and there == brought


def contents_sha256(folder: Path) -> str:
    """One sum over an add-on's files, however they were packed: over the sorted lines "path NUL SHA-256 of its contents"."""
    marks = (downloads.NODE_MARKER, *downloads.LEGACY_NODE_MARKERS)
    lines = []
    for name in engine_folder.files_in(folder):
        if name not in marks and "__pycache__/" not in name:
            lines.append(f"{name}\0{hashlib.sha256((Path(folder) / name).read_bytes()).hexdigest()}")
    return hashlib.sha256("\n".join(sorted(lines)).encode("utf-8")).hexdigest()


def _for_a_minute(cancel: Callable[[], bool]) -> Fetch:
    """The patient download, until a minute has brought nothing new."""

    def fetch(url: str, dest: Path, size: int | None, sha256: str | None) -> None:
        news = [time.monotonic()]

        def arrived(*_how_far: Any) -> None:
            news[0] = time.monotonic()

        downloads.patient(url, dest, size, sha256, progress=arrived, cancel=lambda: cancel() or time.monotonic() - news[0] > 60)

    return fetch


def _opencv(manifest: SetupManifest, comfy_dir: Path, fetch: Fetch, cancel: Callable[[], bool], log: Callable[[str], None],
            popen: Callable[..., Any]) -> bool:
    """OpenCV from its pinned wheel, without the network's word about anything. False when it is not there afterwards."""
    site = comfy_dir / engine_folder.PYTHON / "Lib" / "site-packages"
    wheel = next((w for w in manifest.wheels if w.name.startswith("opencv")), None)

    def there() -> bool:
        return (site / "cv2").is_dir() and any(site.glob("opencv_python*.dist-info"))

    if wheel is None or there():
        return True
    said: list[str] = []
    try:
        for half in (site / "cv2", *site.glob("opencv_python*")):  # pip was cut off, or a scanner took a part: it would refuse
            engine_folder.delete(half, _Waits(cancel, None))
        fetch(wheel.url, comfy_dir.parent / DOWNLOADS / wheel.name, wheel.size, wheel.sha256)
        code = _listen(
            [str(comfy_dir / engine_folder.PYTHON / "python.exe"), "-s", "-m", "pip", "install", "--isolated", "--no-index",
             "--no-deps", "--no-warn-script-location", "--disable-pip-version-check", os.path.join("..", DOWNLOADS, wheel.name)],
            comfy_dir, popen, cancel, said.append)
        if code == 0 and there():
            log("OpenCV is in place")
            return True
        wrong = next((line for line in said if line.lower().startswith("error")), said[-1] if said else f"it ended with {code}")
        log(f"OpenCV could not be put in place: {wrong}")
    except (downloads.DownloadError, StepError, OSError) as err:
        if cancel():
            raise _cancelled() from err
        log(f"OpenCV could not be put in place: {err}")
    return False


# ------------------------------------------------------ the engine's test ----

# Seconds. The first start reads thousands of files past a virus scanner, and what fails then often works a moment later.
TEST_QUIET, TEST_LIMIT, TEST_AGAIN = 300.0, 900.0, 20.0
TEST_WRITES = 64 * 1024**2  # bytes; one that goes round in circles must not fill the drive with its log
_WORTH_A_SECOND_TRY = ("crash", "unknown", "pagefile", "damaged", "halfdone")


def quick_test(
    comfy_dir: Path,
    *,
    cpu: bool,
    log_path: Path,
    cancel: Callable[[], bool] = lambda: False,
    popen: Callable[..., Any] = subprocess.Popen,
    add_ons: bool = True,
) -> dict[str, Any]:
    """Start the engine once with ComfyUI's own switch, which loads PyTorch, the card and every add-on and ends by itself, without
    a port: ``{"device", "memory", "driver", "seconds"}`` (``memory``: MB of the card, 0 without one). What it wrote stays in
    ``log_path``. ``add_ons=False``: somebody's own ComfyUI, tried without any add-on. The same engine may be at work meanwhile.

    Raises :class:`StepError` with the doctor's reason (engine_doctor.reason). A crash, too little memory, a part that does not
    open and what nobody can explain get a second try; so does a card that is not seen, after Windows was asked to give the
    strong one to this engine."""
    comfy_dir, log_path = Path(comfy_dir), Path(log_path)
    layout = raw_layout(comfy_dir)
    if layout is None:
        raise StepError("damaged", f"no engine in {comfy_dir}")
    own = _made_here(comfy_dir, engine_state(comfy_dir.parent))
    tried, asked = 0, False
    while True:
        tried += 1
        try:
            return _one_test(comfy_dir, layout, cpu, log_path, cancel, popen, add_ons)
        except StepError as err:
            if err.code == "nocard" and own and not asked and prefer_card(layout["python"]):
                asked, tried = True, tried - 1
                continue
            if tried > 1 or err.code not in _WORTH_A_SECOND_TRY:
                raise
        until = time.monotonic() + TEST_AGAIN
        while time.monotonic() < until:
            if cancel():
                raise _cancelled()
            time.sleep(0.25)


def _one_test(comfy_dir, layout, cpu, log_path, cancel, popen, add_ons) -> dict[str, Any]:
    # ComfyUI empties its folder for temporary files at every start, also at this one. The one that is at work has the pictures
    # of its job in there, and somebody's own the previews nobody has saved yet: so this start is given a folder that is not there.
    cmd = [str(layout["python"]), "-s", os.path.relpath(layout["main"], layout["cwd"]), "--quick-test-for-ci",
           "--disable-auto-launch", "--temp-directory", str(log_path.with_suffix("")), *(["--cpu"] if cpu else []),
           *([] if add_ons else ["--disable-all-custom-nodes"])]
    log_path.parent.mkdir(parents=True, exist_ok=True)
    began = time.monotonic()
    with open(log_path, "wb") as log:
        proc = _start(cmd, layout["cwd"], popen, cancel, threads_env() if cpu else None, stdout=log, stderr=subprocess.STDOUT)
        code, quiet = _until_it_ends(proc, lambda: os.fstat(log.fileno()).st_size, cancel)
    text = log_path.read_text(encoding="utf-8", errors="replace")
    why, detail = engine_doctor.reason(text, code, comfy_dir, card=not cpu, add_ons=add_ons)
    if why:
        raise StepError(why, f"it did not end by itself: {detail or quiet}" if code is None else detail)
    card = None if cpu else hardware.nvidia_card()
    return {"device": engine_doctor.device(text), "memory": 0 if cpu else engine_doctor.memory(text)[0],
            "driver": card.driver if card else "", "seconds": round(time.monotonic() - began, 1)}


def _until_it_ends(proc: Any, written: Callable[[], int], cancel: Callable[[], bool]) -> tuple[int | None, str]:
    """(how it ended, ""), or (None, why it was stopped). Time in which the computer slept does not count."""
    size, silent, running, last = -1, 0.0, 0.0, time.monotonic()
    try:
        while True:
            try:
                return proc.wait(timeout=0.25), ""
            except subprocess.TimeoutExpired:
                pass
            now = time.monotonic()
            passed, last = min(now - last, 2.0), now
            grown = written()
            silent, running, size = 0.0 if grown != size else silent + passed, running + passed, grown
            if cancel():
                raise _cancelled()
            if silent >= TEST_QUIET or running >= TEST_LIMIT or grown >= TEST_WRITES:
                _stop(proc)
                return None, f"not through after {running:.0f} seconds and {grown} bytes, the last {silent:.0f} seconds without a word"
    except BaseException:
        _stop(proc)
        raise


def prefer_card(python: Path) -> bool:
    """Ask Windows to give the engine's Python the strong graphics card of a laptop that has two. True when that is new, so that
    another try makes sense. The setting is one line for this program, in the person's own part of the registry."""
    if sys.platform != "win32" or _inside(python, tempfile.gettempdir()):  # an engine in there is a test's
        return False
    import winreg

    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\DirectX\UserGpuPreferences") as key:
            with contextlib.suppress(OSError):
                if "GpuPreference=" in str(winreg.QueryValueEx(key, str(python))[0]):
                    return False  # asked before, or the person's own choice
            winreg.SetValueEx(key, str(python), 0, winreg.REG_SZ, "GpuPreference=2;")
        return True
    except OSError:
        return False


def _inside(path: str | Path, folder: str | Path) -> bool:
    return os.path.realpath(path).lower().startswith(os.path.realpath(folder).lower().rstrip("\\/") + os.sep)


def try_both(comfy_dir: Path, test: Callable[[Path, bool], dict[str, Any]], *, card: bool = True) -> dict[str, Any]:
    """``test(comfy_dir, cpu)`` with the card; when only the card is the trouble, once more without it, so that small things work
    until it is solved. What it found, with ``cpu``, ``why`` ("" or driver, nocard, oldcard) and ``tested`` (when it began: a
    press during the test asks for another one). ``card=False``: there is none the engine can use, or the person goes on
    without it."""
    began, first = time.time(), None
    if card:
        try:
            return {**test(comfy_dir, False), "cpu": False, "why": "", "tested": began}
        except StepError as err:
            if err.code not in CARD_TROUBLE:
                raise
            first = err
    try:
        found = test(comfy_dir, True)
    except StepError as err:
        if first is not None and err.code in ("crash", "unknown"):
            raise first from err  # a reason somebody can act on
        raise
    return {**found, "cpu": True, "why": first.code if first else "", "tested": began}


# --------------------------------------------------------- GIMP's Roodini ----

# What its window says when a step ends badly. The setup in PhotoCraft has a screen for each reason instead.
SENTENCES = {
    "sac": "Windows blocked a part of ComfyUI (Smart App Control). Another computer can run ComfyUI for Roodini instead.",
    "virus": "A virus scanner took a part of ComfyUI away. Download ComfyUI again: Roodini puts it back.",
    "scanner": "A virus scanner took a part of ComfyUI away. Download ComfyUI again: Roodini puts it back.",
    "runtime": "Windows lacks a file ComfyUI needs. Install Microsoft's Visual C++ runtime "
               "(https://aka.ms/vc14/vc_redist.x64.exe), then try again.",
    "driver": "The graphics driver is too old for ComfyUI. Install a newer one from https://www.nvidia.com/drivers, then try "
              "again.",
    "nocard": "ComfyUI does not see your graphics card. Restart the computer, then try again. If the card is still not seen "
              "then, ComfyUI uses the processor, which is very slow.",
    "oldcard": "ComfyUI has no code for your graphics card. Try again to let it use the processor, which is very slow.",
    "pagefile": "There is not enough memory right now. Close other programs, then try again.",
    "disk": "The drive is full. Make some room, then try again; what was downloaded is kept.",
    "drive": "The drive ComfyUI goes to is not there. Connect it, then try again.",
    "held": "Another program holds a file of ComfyUI. Try again in a few minutes.",
    "signin": "This network wants you to sign in first. Open any page in your browser and sign in, then try again; what was "
              "downloaded is kept.",
    "blocked": "The internet is there, but this network does not let ComfyUI through. Try again on another one; what was "
               "downloaded is kept.",
    "exists": "There is a ComfyUI in this folder already, and Roodini leaves it alone. Choose another folder, or choose 'I "
              "already have ComfyUI'.",
}
SENTENCE = "ComfyUI did not start. Press Download ComfyUI again, and Roodini puts it in place once more."


def in_plain_words(err: SetupError, kept: bool = False) -> str:
    """What a window says that has no screen for each reason. ``kept``: the archive is still there."""
    if not isinstance(err, StepError):
        return str(err)
    return SENTENCES.get(err.code) or SENTENCE + (" What was downloaded is kept." if kept else "")


def bytes_of_files(manifest: SetupManifest, state: str, done: int, total: int) -> tuple[int, int]:
    """``done`` and ``total`` for a window that counts bytes: the unpackers count files."""
    if state != "unpacking" or not total or not manifest.unpacked_bytes:
        return done, total
    return manifest.unpacked_bytes * done // total, manifest.unpacked_bytes


def _has_a_card_for(build: str) -> bool:
    """There is a card of the maker ``build`` is for. Whoever has none was told before the download."""
    return hardware.detect().gpu_vendor == (build if build in ("amd", "intel") else "nvidia")


def run_setup(
    manifest: SetupManifest,
    install_dir: Path,
    progress: ProgressSetupFn | None = None,
    cancel: Callable[[], bool] | None = None,
    log: Callable[[str], None] | None = None,
    opener: Callable[..., Any] | None = None,
    popen: Callable[..., Any] = subprocess.Popen,
    *,
    cpu: bool = False,
    make_way: Callable[[], None] = lambda: None,
    waits: Callable[..., None] = lambda **_more: None,
) -> Path:
    """:func:`set_up_engine` for a task of GIMP's Roodini, whose windows count bytes and show whole sentences. Safe to run
    again. ``cpu``: this computer has no card the engine can use. Returns the ComfyUI folder; raises :class:`SetupError` or
    ``downloads.DownloadError`` (code ``cancelled`` included).

    Trouble with the card is told first, although the processor could stand in: these windows would only say "ready", and
    nobody there tries the card again later. An old driver has to be replaced; a card that is not seen may stay unseen."""
    log, cancel = log or (lambda _m: None), cancel or (lambda: False)
    progress = progress or (lambda _s, _d, _t: None)
    install_dir = Path(install_dir)
    said = engine_state(install_dir)
    fresh = str(said.get("fresh") or "")
    if said.get("failed") in SPOILED:
        fresh = f"{time.time():.3f}"  # its window has one button, so it puts the engine in place again

    def say(state: str, done: int, total: int) -> None:
        progress(state, *bytes_of_files(manifest, state, done, total))

    def waiting(why: str = "", detail: str = "", **more: Any) -> None:
        if why in SENTENCES:  # its window cannot say what is waited for. A break in the line is over some time, this may not be
            raise StepError(why, detail)
        waits(why=why, detail=detail, **more)

    def fetch(url: str, dest: Path, size: int | None, sha256: str | None) -> None:
        def arrived(done: int, total: int | None, _speed: float) -> None:
            if dest.name == manifest.archive_name:
                progress("downloading", done, total or size or 0)

        downloads.patient(url, dest, size, sha256, cancel=cancel, progress=arrived, waiting=waiting,
                          **({"opener": opener} if opener else {}))

    def test(comfy: Path, on_cpu: bool) -> dict[str, Any]:
        return quick_test(comfy, cpu=on_cpu, log_path=install_dir / DOWNLOADS / TEST_LOG, cancel=cancel, popen=popen)

    def try_out(comfy: Path) -> dict[str, Any]:
        found = try_both(comfy, test, card=not cpu)
        why = found["why"]
        if why == "driver" or (why and said.get("failed") != why and _has_a_card_for(manifest.build)):
            raise StepError(why, "the engine runs without its card")
        return found

    def unpack(archive: Path, place: Path, tick: Callable[[int], None]) -> list[str]:
        return unpack_engine(manifest, archive, place, tick, fetch=fetch, cancel=cancel, popen=popen)

    def parts(comfy: Path) -> None:
        add_parts(manifest, comfy, fetch=fetch, say=say, cancel=cancel, log=log, popen=popen)

    try:
        return set_up_engine(
            manifest, install_dir, fetch=fetch, unpack=unpack, parts=parts, say=say, fresh=fresh, log=log, cancel=cancel,
            try_out=try_out, waiting=waiting, make_way=make_way)
    except StepError as err:
        log(f"the setup stopped ({err.code}): {err}")
        kept = (install_dir / DOWNLOADS / manifest.archive_name).is_file()
        raise StepError(err.code, in_plain_words(err, kept)) from err
