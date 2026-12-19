# SPDX-License-Identifier: Apache-2.0
"""Names from before the rename to Roodini (OpenFill, and Stable Boy before that), and the one-time copy of the
settings folder they used.

Roodini writes only the new names. It reads the new name first and the old one as a fallback, never the reverse:

- environment variables ``ROODINI_*``, then ``OPENFILL_*`` (:func:`env`);
- the settings folder inside a profile: ``roodini/``, else a copy of ``openfill/`` (or of the earlier
  ``stable-boy/``) made once, the first time this version starts (:func:`migrate_core_folder`). The old folder is
  never changed or deleted, so the version before the rename still finds everything when the artist goes back;
- ComfyUI that Roodini downloaded: ``%LOCALAPPDATA%\\Roodini\\ComfyUI`` for a new download, but an engine already
  downloaded to ``%LOCALAPPDATA%\\OpenFill\\ComfyUI`` keeps working where it is (:func:`managed_engine_dir`);
- names on a ComfyUI engine (node pack folder, node id, pack marker, upload and output folders): see the
  ``LEGACY_*`` constants in ``catalog``, ``downloads``, ``workflow`` and ``engine_files``.

Standard library only; nothing here logs or returns the contents of a settings file (it may hold a token).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import threading
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

ENV_PREFIX = "ROODINI_"
LEGACY_ENV_PREFIXES = ("OPENFILL_",)

CORE_DIRNAME = "roodini"
OPENFILL_DIRNAME = "openfill"
STABLE_BOY_DIRNAME = "stable-boy"
LEGACY_CORE_DIRNAMES = (OPENFILL_DIRNAME, STABLE_BOY_DIRNAME)

# What is carried over from the old settings folder: the settings (with the Hugging Face token, the ComfyUI folder
# and saved computers), the models chosen from the live search, and caches that save a slow first start. Logs stay
# in the old folder as they were. Never carried: the state of a running supervisor or task worker (server-state.json,
# supervisor.lock, tasks/, tasks-*.json, watchers/), one-off markers, tmp/ and the debug dumps.
DURABLE_FILES = ("config.json", "hub-selected.json", "models-cache.json", "hub-cache.json", "local-models.json")
MARKER = ".roodini-migrated.json"  # written into the new folder with the copy: the copy is done, never again
STAGING_PREFIX = ".roodini-staging-"
STAGING_SENTINEL = ".roodini-staging"  # inside a staging folder: this folder is a copy in progress, made here
STALE_STAGING_SECONDS = 3600.0

MANAGED_ENGINE = ("Roodini", ".roodini")  # %LOCALAPPDATA%\Roodini\ComfyUI, else ~/.roodini/ComfyUI
LEGACY_MANAGED_ENGINES = (("OpenFill", ".openfill"),)

_lock = threading.RLock()
_previous: dict[str, tuple[Path, ...]] = {}
_notes: dict[str, str] = {}  # what this process carried over, by profile, for the log


# environment ---------------------------------------------------------------------------------------------------


def env(name: str, environ: Mapping[str, str] | None = None, default: str | None = None) -> str | None:
    """``ROODINI_<name>``, else the old ``OPENFILL_<name>``, else ``default``. An empty value counts as unset."""
    environ = os.environ if environ is None else environ
    for prefix in (ENV_PREFIX, *LEGACY_ENV_PREFIXES):
        value = environ.get(prefix + name)
        if value:
            return value
    return default


# the settings folder inside a profile ------------------------------------------------------------------------------


def _key(path: str | Path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def register_previous_profile(profile: str | Path, previous: str | Path | Iterable[str | Path]) -> None:
    """Tell :func:`migrate_core_folder` that ``profile`` took over from ``previous`` (a profile folder of the version
    before the rename, e.g. the companion's ``OpenFill for PhotoCraft`` folder), so its ``openfill/`` settings folder is
    copied when ``profile`` has none of its own. Call it before the first ``Paths.for_profile(profile)``."""
    items = [previous] if isinstance(previous, (str, Path)) else list(previous)
    folders = tuple(Path(p) for p in items if p and _key(p) != _key(profile))
    with _lock:
        _previous[_key(profile)] = folders


def previous_profiles(profile: str | Path) -> tuple[Path, ...]:
    with _lock:
        return _previous.get(_key(profile), ())


def legacy_sources(profile: str | Path) -> list[Path]:
    """The old settings folders to copy from, best first: this profile's ``openfill/``, then a previous profile's
    ``roodini/`` (written there if its own copy failed) and ``openfill/``, then the earliest ``stable-boy/``."""
    profile = Path(profile)
    previous = previous_profiles(profile)
    out = [profile / OPENFILL_DIRNAME]
    for p in previous:
        out += [p / CORE_DIRNAME, p / OPENFILL_DIRNAME]
    out += [profile / STABLE_BOY_DIRNAME, *(p / STABLE_BOY_DIRNAME for p in previous)]
    return out


def _has(folder: Path, name: str) -> bool:
    try:
        return (folder / name).is_file()
    except OSError:
        return False


def pick_source(profile: str | Path) -> Path | None:
    """The old settings folder whose files are carried over: the first with settings (config.json), else the first
    holding any of :data:`DURABLE_FILES`; None when there is none."""
    sources = [s for s in legacy_sources(profile) if s.is_dir()]
    for source in sources:
        if _has(source, "config.json"):
            return source
    for source in sources:
        if any(_has(source, name) for name in DURABLE_FILES):
            return source
    return None


def legacy_core_folder(profile: str | Path) -> Path | None:
    """The old settings folder in use before the rename (where a supervisor of that version keeps its state), or
    None. Read only."""
    # A copied openfill/ contains settings but no live state. Look in the previous profile as well.
    # ServerManager.state_path still verifies the supervisor PID before using the state.
    first = None
    for source in legacy_sources(profile):
        if source.name == STABLE_BOY_DIRNAME or not source.is_dir():
            continue
        if _has(source, "server-state.json"):
            return source
        if first is None:
            first = source
    return first


def core_config_candidates(profile: str | Path) -> list[Path]:
    """Where a profile's settings file may be, new first: ``<profile>/roodini/config.json``, then the old
    ``<profile>/openfill/config.json``."""
    return [Path(profile) / CORE_DIRNAME / "config.json", Path(profile) / OPENFILL_DIRNAME / "config.json"]


@dataclass(frozen=True)
class Migration:
    """What :func:`migrate_core_folder` did. ``base`` is the folder to use; ``source`` the old one (or None)."""

    base: Path
    source: Path | None = None
    copied: tuple[str, ...] = ()
    state: str = "new"  # "new", "done" (the new folder was already there), "copied", "merged", "failed"
    error: str = ""

    def note(self) -> str:
        """One line for the log, without file contents."""
        if self.state == "copied":
            return f"settings carried over from {self.source} to {self.base}: {', '.join(self.copied) or 'nothing'}"
        if self.state == "merged":
            return f"settings missing in {self.base} carried over from {self.source}: {', '.join(self.copied)}"
        if self.state == "failed":
            return (f"Roodini could not carry over the settings from {self.source} ({self.error}). "
                    "The original files are unchanged. Check disk space and permissions, then restart Roodini.")
        return ""


def _digest(path: Path) -> str:
    sha = hashlib.sha256()
    with open(path, "rb") as file:
        for chunk in iter(lambda: file.read(1 << 20), b""):
            sha.update(chunk)
    return sha.hexdigest()


def _copy_verified(source: Path, target: Path) -> None:
    """Copy ``source`` to ``target`` with its times and permissions; raise OSError unless the bytes match. A file
    that changes while it is copied (the version before the rename still running) is copied again once."""
    for attempt in range(2):
        before = _digest(source)
        shutil.copy2(source, target)
        if _digest(target) == before == _digest(source):
            return
        if attempt:
            raise OSError(f"{source.name} changed while it was copied")


def _write_marker(folder: Path, source: Path, copied: Iterable[str]) -> None:
    data = {"from": str(source), "files": list(copied), "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    (folder / MARKER).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _remove_staging(folder: Path) -> bool:
    """Delete a staging folder made by :func:`migrate_core_folder`: only when it holds the sentinel and nothing but
    the files a copy puts there. Anything else in it, and it stays."""
    allowed = {STAGING_SENTINEL, MARKER, *DURABLE_FILES}
    try:
        if folder.is_symlink() or not (folder / STAGING_SENTINEL).is_file():
            return False
        entries = list(folder.iterdir())
        if any(e.name not in allowed or e.is_symlink() or not e.is_file() for e in entries):
            return False
        for entry in entries:
            entry.unlink()
        folder.rmdir()
        return True
    except OSError:
        return False


def _sweep_staging(profile: Path, now: float) -> None:
    """Remove staging folders a copy cut short (power cut, killed process) left, once they are an hour old."""
    try:
        candidates = [p for p in profile.iterdir() if p.name.startswith(STAGING_PREFIX) and p.is_dir()]
    except OSError:
        return
    for folder in candidates:
        try:
            if now - (folder / STAGING_SENTINEL).stat().st_mtime < STALE_STAGING_SECONDS:
                continue
        except OSError:
            continue
        _remove_staging(folder)


def _done(base: Path) -> bool:
    return _has(base, MARKER) or _has(base, "config.json")


def migrate_core_folder(profile: str | Path, now: float | None = None) -> Migration:
    """Make sure ``<profile>/roodini`` holds the artist's settings, copying them once from the old folder.

    - ``roodini/`` with settings (or the marker of an earlier copy): used as it is; nothing is copied again, so
      nothing deleted since comes back and nothing newer is overwritten.
    - no ``roodini/``: the durable files of the old folder (:func:`pick_source`) are copied into a staging folder
      next to it, each checked byte for byte, the marker written, and the staging folder renamed to ``roodini/``
      in one step. A copy cut short leaves only the staging folder, which the next start removes and starts over.
    - ``roodini/`` without settings (made by something else first): the missing durable files are copied in; files
      already there win.
    - when the copy fails, report the failure with the destination as the base. Paths.for_profile stops before
      opening writable settings and the next start retries the copy.

    The old folder is only read. Never raises for a file problem.
    """
    profile = Path(profile)
    with _lock:
        done = _migrate(profile, time.time() if now is None else now)
        if done.note():
            _notes[_key(profile)] = done.note()
        return done


def note(profile: str | Path) -> str:
    """The log line of the copy this process made for ``profile`` (or tried), "" when it made none."""
    with _lock:
        return _notes.get(_key(profile), "")


def _migrate(profile: Path, now: float) -> Migration:
    base = profile / CORE_DIRNAME
    if _done(base):
        return Migration(base, state="done")
    source = pick_source(profile)
    if source is None:
        return Migration(base, state="new" if not base.exists() else "done")
    names = [n for n in DURABLE_FILES if _has(source, n)]
    _sweep_staging(profile, now)
    try:
        if base.is_dir():
            return _merge(base, source, names)
        return _stage_and_publish(profile, base, source, names)
    except OSError as err:
        reason = type(err).__name__ + (f": {err.strerror}" if err.strerror else "")
        return Migration(base, source, (), "failed", reason)


def _merge(base: Path, source: Path, names: list[str]) -> Migration:
    copied = []
    # _done treats config.json as complete. Publish it only after the other files have been verified.
    for name in sorted(names, key=lambda item: item == "config.json"):
        target = base / name
        if target.exists():
            continue
        with tempfile.NamedTemporaryFile(dir=base, prefix=f".{name}.", suffix=".roodini-copy", delete=False) as part:
            temporary = Path(part.name)
        try:
            _copy_verified(source / name, temporary)
            if target.exists():  # written meanwhile by this version: that one is newer
                continue
            os.replace(temporary, target)
            copied.append(name)
        finally:
            temporary.unlink(missing_ok=True)
    _write_marker(base, source, copied)
    return Migration(base, source, tuple(copied), "merged")


def _stage_and_publish(profile: Path, base: Path, source: Path, names: list[str]) -> Migration:
    profile.mkdir(parents=True, exist_ok=True)
    staging = profile / f"{STAGING_PREFIX}{os.getpid()}-{os.urandom(4).hex()}"
    os.mkdir(staging, 0o700)
    try:
        (staging / STAGING_SENTINEL).write_text("", encoding="utf-8")
        for name in names:
            _copy_verified(source / name, staging / name)
        _write_marker(staging, source, names)
        (staging / STAGING_SENTINEL).unlink()
        if base.exists():  # another start published first: use that one, merging what it lacks
            raise FileExistsError
        os.rename(staging, base)
    except FileExistsError:
        (staging / STAGING_SENTINEL).write_text("", encoding="utf-8")
        _remove_staging(staging)
        return _merge(base, source, names) if not _done(base) else Migration(base, state="done")
    except BaseException:
        if staging.exists():
            (staging / STAGING_SENTINEL).write_text("", encoding="utf-8")
            _remove_staging(staging)
        raise
    return Migration(base, source, tuple(names), "copied")


# ComfyUI downloaded by Roodini ---------------------------------------------------------------------------------------


def _engine_roots(environ: Mapping[str, str], home: Path) -> list[Path]:
    """The managed ComfyUI folder by its new name, then by its old names."""
    local = environ.get("LOCALAPPDATA")
    out = []
    for windows, other in (MANAGED_ENGINE, *LEGACY_MANAGED_ENGINES):
        out.append(Path(local) / windows / "ComfyUI" if local else home / other / "ComfyUI")
    return out


def _started(folder: Path) -> bool:
    """A download, an unpack or an engine was put in ``folder`` (it is a folder with something in it)."""
    try:
        return folder.is_dir() and any(folder.iterdir())
    except OSError:
        return False


def managed_engine_dirs(environ: Mapping[str, str] | None = None, home: Path | None = None) -> list[Path]:
    """Every folder Roodini (or OpenFill before it) downloads ComfyUI to, the one in use first."""
    environ = os.environ if environ is None else environ
    roots = _engine_roots(environ, home or Path.home())
    chosen = managed_engine_dir(environ, home, use_override=False)
    return [chosen, *(r for r in roots if _key(r) != _key(chosen))]


def managed_engine_dir(environ: Mapping[str, str] | None = None, home: Path | None = None,
                       use_override: bool = True) -> Path:
    """Where Roodini downloads ComfyUI: ``ROODINI_INSTALL_DIR`` (or the old ``OPENFILL_INSTALL_DIR``) when set; else
    ``%LOCALAPPDATA%\\Roodini\\ComfyUI`` (``~/.roodini/ComfyUI`` elsewhere), unless that is empty and the old
    ``OpenFill\\ComfyUI`` already holds an engine or a download in progress: that one keeps working in place, it is
    never moved or downloaded again."""
    environ = os.environ if environ is None else environ
    if use_override:
        override = env("INSTALL_DIR", environ)
        if override:
            return Path(override)
    roots = _engine_roots(environ, home or Path.home())
    if _started(roots[0]):
        return roots[0]
    for old in roots[1:]:
        if _started(old):
            return old
    return roots[0]
