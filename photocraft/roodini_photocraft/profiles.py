# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Where the companion keeps the artist's settings, and the one-time copy of OpenFill's folder into Roodini's.

The folder names are kept here, in one place, for the companion and its installer alike. Up to 0.48 the companion was
OpenFill for PhotoCraft and kept its settings in OpenFill's folder; from 0.49 it uses Roodini's. On the first start
with Roodini's default folder, everything an artist made in OpenFill's (settings, cloud keys, saved computers, prompts,
ratings and comments, kept-results order, model choices, and the core's ``openfill/`` folder) is copied over:

- copied, never moved: OpenFill's folder stays exactly as it was, for going back to 0.48;
- into a staging folder beside the new one, each file checked byte for byte, then published with one rename, so an
  interrupted copy is never taken for a finished one (the next start removes the stale staging folder and copies
  again);
- once: a marker in the new folder says it was done, so a second start copies nothing, never brings back what the
  artist deleted since, and never puts an older file over a newer one;
- when Roodini's folder is already there without the marker, only what it lacks is copied: what is there wins;
- never the files of a running session (``companion.json``, ``control.token``, ``page-url.txt``, ``exchange/``,
  ``server-state.json``, locks, task queues, watchers, temporary files) and never logs: they stay where they are;
- never for a folder chosen with ``ROODINI_PHOTOCRAFT_PROFILE`` (or the older ``OPENFILL_PHOTOCRAFT_PROFILE``): it
  stays where the artist put it.

If the first copy fails before Roodini's folder exists, use OpenFill's folder for this start. If a merge fails,
stop and retry on the next start. The existing Roodini folder may have more restrictive cloud permissions.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import brand, places

PROFILE_ENV = "PHOTOCRAFT_PROFILE"  # ROODINI_PHOTOCRAFT_PROFILE, else OPENFILL_PHOTOCRAFT_PROFILE (brand.env)

# The folder names themselves live in places.py (one source for the installer, versions.py and this module).
# Settings (the profile). Windows: %APPDATA%\\<name> (~/AppData/Roaming/<name> when APPDATA is not set).
WINDOWS_DIRNAME = places.TITLE
LEGACY_WINDOWS_DIRNAMES = places.LEGACY_TITLES
# macOS: ~/Library/Application Support/<name>.
MAC_DIRNAME = places.TITLE
LEGACY_MAC_DIRNAMES = places.LEGACY_TITLES
# Linux and the rest: $XDG_CONFIG_HOME/<name>, ~/.config by default.
XDG_DIRNAME = places.XDG
LEGACY_XDG_DIRNAMES = places.LEGACY_XDG
# The installed program (~/.local/share/<name>; the installer owns it). Where a Linux installer put PhotoCraft too.
DATA_DIRNAME = places.XDG
LEGACY_DATA_DIRNAMES = places.LEGACY_XDG

MARKER = ".roodini-migrated.json"  # in the new profile: the copy from OpenFill's folder is done
STAGING = ".roodini-staging"  # a staging folder's own mark, so only a folder of ours is ever removed
PART = ".roodini-part"  # a file being copied into an existing profile, until it is checked
STALE_S = 600  # a staging folder or part file older than this was left by a start that ended meanwhile

# What a running session uses: never copied (each start makes its own), and never logs (they stay in the old folder).
LIVE_FILES = frozenset({
    "companion.json", "control.token", "page-url.txt", "server-state.json", "supervisor.lock",
})
LIVE_FOLDERS = frozenset({"exchange", "watchers", "tasks", "tmp", "__pycache__"})
LIVE_SUFFIXES = (".lock", ".pid", ".tmp", ".log", PART)
# On macOS the installed program shares the profile folder (install.copy_app: app/, and app.new/ or app.old/ while it
# is replaced): OpenFill's program is never copied into Roodini's, at the top level only.
PROGRAM_FOLDERS = frozenset({"app", "app.new", "app.old"})
CLOUD_FILES = (Path("cloud-services.json"), Path("cloud-automatic.json"))


def _platform(platform: str | None) -> str:
    return sys.platform if platform is None else platform


def custom_profile(environ=None) -> Path | None:
    """The folder an artist or a test chose with ROODINI_PHOTOCRAFT_PROFILE (or OPENFILL_PHOTOCRAFT_PROFILE)."""
    if environ is None:
        value = brand.env(PROFILE_ENV)
    else:
        value = environ.get(brand.ENV_PREFIX + PROFILE_ENV) or environ.get(brand.LEGACY_ENV_PREFIX + PROFILE_ENV)
    return Path(value).expanduser().resolve() if value else None


def _config_root(home: Path | None, platform: str, environ) -> tuple[Path, str, tuple[str, ...]]:
    if platform == "win32":
        # %APPDATA% of this computer; for a home folder given by a test, its AppData/Roaming (unless ``environ`` says)
        environ = (os.environ if home is None else {}) if environ is None else environ
        roaming = environ.get("APPDATA") or (Path.home() if home is None else Path(home)) / "AppData" / "Roaming"
        return Path(roaming), WINDOWS_DIRNAME, LEGACY_WINDOWS_DIRNAMES
    home = Path.home() if home is None else Path(home)
    if platform == "darwin":
        return home / "Library" / "Application Support", MAC_DIRNAME, LEGACY_MAC_DIRNAMES
    environ = os.environ if environ is None else environ
    return Path(environ.get("XDG_CONFIG_HOME") or home / ".config"), XDG_DIRNAME, LEGACY_XDG_DIRNAMES


def default_location(home: Path | None = None, platform: str | None = None, environ=None) -> Path:
    """Roodini's own settings folder on this computer (no folder chosen by a variable)."""
    root, name, _old = _config_root(home, _platform(platform), environ)
    return root / name


def legacy_locations(home: Path | None = None, platform: str | None = None, environ=None) -> list[Path]:
    """OpenFill's settings folders on this computer, newest name first (whether they exist or not)."""
    root, _name, old = _config_root(home, _platform(platform), environ)
    return [root / name for name in old]


def default_profile(environ=None) -> Path:
    """Where the companion keeps settings, logs and the exchange folder. Creates and copies nothing."""
    return custom_profile(environ) or places.noted_profile() or default_location(environ=environ)


def legacy_profile(profile: Path, home: Path | None = None, platform: str | None = None, environ=None) -> Path | None:
    """OpenFill's folder whose contents belong in ``profile``: only when ``profile`` is Roodini's default folder (never
    for a folder chosen by a variable, or a test's), and only when it is there."""
    if custom_profile(environ) is not None:
        return None
    if _same(profile, default_location(home, platform, environ)):
        for old in legacy_locations(home, platform, environ):
            if old.is_dir() and not old.is_symlink():
                return old
    return None


def _same(a: Path, b: Path) -> bool:
    try:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
    except (TypeError, ValueError):
        return False


# the copy ------------------------------------------------------------------------------------------------------------


@dataclass
class Moved:
    """What ``migrate`` did. ``status``: "done before", "none" (no old folder), "copied", "added" (into a folder that
    was there), or "failed". ``files``: how many files were copied; ``kept``: how many were left out because the new
    folder already had them; ``problem``: why it failed (file names only, never their contents)."""

    status: str
    files: int = 0
    kept: int = 0
    problem: str = ""
    skipped: list[str] = field(default_factory=list)

    def line(self) -> str:
        """For companion.log."""
        if self.status == "failed":
            return f"Settings not copied from OpenFill's folder yet ({self.problem}); using it for now."
        if self.status == "copied":
            return f"Settings copied from OpenFill's folder: {self.files} files."
        if self.status == "added":
            return (f"Settings copied from OpenFill's folder: {self.files} files; "
                    f"{self.kept} newer ones kept as they were.")
        return ""


def _live(rel: Path) -> bool:
    """Whether a file (``rel``, inside the old profile) belongs to a running session, or is a log."""
    if any(part in LIVE_FOLDERS for part in rel.parts[:-1]):
        return True
    name = rel.name
    return name in LIVE_FILES or name.endswith(LIVE_SUFFIXES) or (len(rel.parts) == 1 and name in LIVE_FOLDERS)


def durable_files(old: Path) -> tuple[list[Path], list[str]]:
    """The files of ``old`` that are the artist's (relative paths, sorted), and what was left out as not regular (links,
    junctions): never followed out of the folder."""
    found, odd = [], []
    stack = [old]
    while stack:
        folder = stack.pop()
        try:
            entries = sorted(os.scandir(folder), key=lambda e: e.name)
        except OSError as err:
            raise OSError(f"cannot list {_name(folder, old)}") from err
        for entry in entries:
            path = Path(entry.path)
            rel = path.relative_to(old)
            if rel.parts[0] in LIVE_FOLDERS or (len(rel.parts) > 1 and rel.parts[-1] in LIVE_FOLDERS):
                continue
            if len(rel.parts) == 1 and rel.name in PROGRAM_FOLDERS and entry.is_dir(follow_symlinks=False):
                continue
            if entry.is_symlink() or _junction(path):
                odd.append(rel.as_posix())
            elif entry.is_dir(follow_symlinks=False):
                stack.append(path)
            elif entry.is_file(follow_symlinks=False):
                if not _live(rel) and rel.name != MARKER:
                    found.append(rel)
            else:
                odd.append(rel.as_posix())
    return sorted(found), sorted(odd)


def _junction(path: Path) -> bool:
    is_junction = getattr(os.path, "isjunction", None)  # Python 3.12
    if is_junction is not None:
        return bool(is_junction(path))
    try:
        return bool(os.lstat(path).st_file_attributes & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT
    except (AttributeError, OSError):
        return False


def _name(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix() or "."
    except ValueError:
        return path.name


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _copy_checked(src: Path, dst: Path) -> None:
    """Copy ``src`` to ``dst`` with its times and permissions, and check it byte for byte."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    if src.stat().st_size != dst.stat().st_size or _digest(src) != _digest(dst):
        raise OSError("copy differs")


def _private_folder(path: Path) -> None:
    path.mkdir(mode=0o700, parents=False, exist_ok=False)


def _mark(new: Path, old: Path, moved: Moved) -> None:
    record = {"from": str(old), "at": time.strftime("%Y-%m-%d %H:%M:%S"), "status": moved.status,
              "files": moved.files, "kept": moved.kept, "skipped": moved.skipped}
    (new / MARKER).write_text(json.dumps(record, indent=2), encoding="utf-8")


def _stale(path: Path) -> bool:
    try:
        return time.time() - path.stat().st_mtime > STALE_S
    except OSError:
        return False


def clear_leftovers(new: Path) -> None:
    """Remove what an interrupted copy left: staging folders beside ``new`` that carry our mark, and part files
    inside it, once they are older than ``STALE_S`` (a start that is copying right now keeps its own)."""
    parent = new.parent
    try:
        stagings = list(parent.glob(f".{new.name}.staging-*"))
    except OSError:
        stagings = []
    for folder in stagings:
        if folder.is_dir() and not folder.is_symlink() and (folder / STAGING).is_file() and _stale(folder / STAGING):
            shutil.rmtree(folder, ignore_errors=True)
    if new.is_dir():
        try:
            parts = list(new.rglob(f"*{PART}"))
        except OSError:
            parts = []
        for part in parts:
            if part.is_file() and not part.is_symlink() and _stale(part):
                try:
                    part.unlink()
                except OSError:
                    pass


def migrate(old: Path, new: Path) -> Moved:
    """Copy the artist's files of OpenFill's folder ``old`` into Roodini's ``new``, once (see the module's notes).
    Never changes ``old``. A failed merge can leave verified files in ``new`` for the next attempt."""
    old, new = Path(old), Path(new)
    if (new / MARKER).is_file():
        return Moved("done before")
    if not old.is_dir():
        return Moved("none")
    try:
        clear_leftovers(new)
        files, odd = durable_files(old)
        if new.exists():
            return _add(old, new, files, odd)
        return _fresh(old, new, files, odd)
    except OSError as err:
        return Moved("failed", problem=str(err) or type(err).__name__)


def _fresh(old: Path, new: Path, files: list[Path], odd: list[str]) -> Moved:
    """No new folder yet: copy into a staging folder beside it, check, then publish it with one rename."""
    new.parent.mkdir(parents=True, exist_ok=True)
    staging = new.parent / f".{new.name}.staging-{os.getpid()}"
    if staging.exists():
        if not (staging / STAGING).is_file():
            raise OSError(f"{staging.name} is in the way")
        shutil.rmtree(staging)  # this process's own, from an earlier try in it
    _private_folder(staging)
    try:
        (staging / STAGING).write_text(str(old), encoding="utf-8")
        for rel in files:
            try:
                _copy_checked(old / rel, staging / rel)
            except OSError as err:
                raise OSError(f"{rel.as_posix()}: {type(err).__name__}") from err
        moved = Moved("copied", files=len(files), skipped=odd)
        _mark(staging, old, moved)
        (staging / STAGING).unlink()
        try:
            os.replace(staging, new)
        except OSError:
            if not new.exists():
                raise
            # Another start published first: add only what it lacks, as for a folder that was there.
            shutil.rmtree(staging, ignore_errors=True)
            return _add(old, new, files, odd)
        return moved
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _present(path: Path) -> bool:
    """Count even broken links. An access error must not be mistaken for absence."""
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _add_cloud(old: Path, new: Path, cloud: list[Path]) -> int:
    """CloudSettings represents Automatic OFF by an absent file. Never combine two profiles' choices."""
    if not cloud or any(_present(new / rel) for rel in CLOUD_FILES):
        return 0
    # Verify the entire pair before publishing either. Publish the opt-in last so an interruption defaults to OFF.
    with tempfile.TemporaryDirectory(dir=new.parent, prefix=f".{new.name}.staging-") as folder:
        staging = Path(folder)
        (staging / STAGING).touch()
        for rel in cloud:
            _copy_checked(old / rel, staging / rel)
        if any(_present(new / rel) for rel in CLOUD_FILES):
            return 0
        for rel in cloud:
            os.replace(staging / rel, new / rel)
    return len(cloud)


def _add(old: Path, new: Path, files: list[Path], odd: list[str]) -> Moved:
    """A new folder is there without the marker (made before the copy, or the copy was interrupted): copy only the
    files it lacks, each checked under a part name first; what is there is newer and stays."""
    copied = kept = 0
    for rel in files:
        if rel in CLOUD_FILES:
            continue
        target = new / rel
        if target.exists() or target.is_symlink() or _blocked(new, rel):
            kept += 1  # there already, or a file stands where its folder would go: what is there stays
            continue
        part = target.with_name(target.name + PART)
        try:
            _copy_checked(old / rel, part)
            if target.exists():  # written meanwhile: that one is newer
                part.unlink()
                kept += 1
                continue
            os.replace(part, target)
        except OSError as err:
            try:
                part.unlink()
            except OSError:
                pass
            raise OSError(f"{rel.as_posix()}: {type(err).__name__}") from err
        copied += 1
    cloud = [rel for rel in CLOUD_FILES if rel in files]
    added = _add_cloud(old, new, cloud)
    kept += len(cloud) - added
    moved = Moved("added", files=copied + added, kept=kept, skipped=odd)
    _mark(new, old, moved)
    return moved


def _blocked(new: Path, rel: Path) -> bool:
    """Whether something that is not a folder stands where one of ``rel``'s folders would go inside ``new``."""
    folder = new
    for part in rel.parts[:-1]:
        folder = folder / part
        if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            return True
    return False


def prepare(profile: Path, legacy: Path | None) -> tuple[Path, Moved]:
    """Use the old folder after a failed first copy only if there is no existing Roodini profile."""
    if legacy is None or _same(profile, legacy):
        return profile, Moved("none")
    moved = migrate(legacy, profile)
    if moved.status == "failed":
        if _present(profile):
            raise OSError(f"Could not merge Roodini settings ({moved.problem}). Fix the problem and start again.")
        return legacy, moved
    # The core's own settings folder (``openfill/`` -> ``roodini/``, with the Hugging Face token and the ComfyUI
    # folder) is copied by the core itself, on the first Paths.for_profile: it may also read OpenFill's profile.
    from roodini.legacy import register_previous_profile

    register_previous_profile(profile, legacy)
    return profile, moved


def ready_profile() -> tuple[Path, Moved]:
    """``default_profile`` with OpenFill's folder copied in first when due (``prepare``): for anything that is about to
    write into the profile outside the launcher, such as an installer writing default settings. Call it before
    ``Paths.for_profile``, so defaults never stand in front of the artist's own settings."""
    profile = default_profile()
    return prepare(profile, legacy_profile(profile))
