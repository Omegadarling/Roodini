# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The version Roodini runs, what is new in it (from CHANGELOG.md) and going back to the previous version.

No Tk here. Going back uses a versioned layout, where each staged release keeps its own folder::

    <home>/app/Roodini for PhotoCraft.pyw         the launcher: runtime = app / ".versions" / "<version>"
    <home>/app/.versions/<version>/               one folder per installed version
    <home>/backups/before-<version>-<stamp>/      the launcher and installation.json before <version> was staged
    <home>/installation.json                      the receipt of the staged release

Going back changes only which version the launcher starts, from the next start. Where the release left a backup of
the previous launcher, that exact file comes back, with the receipt beside it when the receipt names that backup.
Elsewhere a launcher of the same form is written. What it replaced is kept under ``backups/before-going-back-...``,
and ``stay`` puts it back.

The installer in this repository (install.py, which "Install Roodini for PhotoCraft.cmd" and install.sh run, on
Windows, macOS and Linux alike) copies one version straight into ``app/`` (copy_app) and starts it from there,
without ``.versions``; it keeps no earlier version. For such a copy, as for a development checkout, ``layout`` returns
None, and the Help card says that there is none, unless Roodini has updated itself: then updates.py keeps the one before
and brings it back. That stays so across the rename (0.49): the
copy installed as OpenFill for PhotoCraft stays in its own folder (places.legacy_windows_homes), untouched, and is
not offered as a version to go back to.

In a versioned layout, across the rename: the versions before it may live in the folder used before the rename,
beside this one, with their own launcher (``OpenFill for PhotoCraft.pyw``), packages (``openfill_photocraft``,
``openfill``) and profile. When no earlier version is kept in this folder, going back writes a launcher that runs that
old launcher, untouched, so the old version starts exactly as it did; ``stay`` puts this launcher back. The old folder
is never changed here. A launcher whose new runtime is missing falls back to the folder it names, whichever package
names that folder has (``launcher_text``).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, places

LAUNCHER = "Roodini for PhotoCraft.pyw"
LEGACY_LAUNCHERS = ("OpenFill for PhotoCraft.pyw",)   # the launcher of the versions before the rename
RECEIPT = "installation.json"
VERSIONS = places.KEPT
GOING_BACK = "before-going-back-"
PACKAGES = ("roodini_photocraft", "roodini")
LEGACY_PACKAGES = ("openfill_photocraft", "openfill")
_RUNTIME = re.compile(r'^runtime = app / "\.versions" / "([^"\\/]+)"[ \t]*$', re.M)
_BEFORE = re.compile(r'^before = Path\(.+\)  # starts "([^"\\/]+)" with its own packages and profile[ \t]*$', re.M)
# The launcher the release scripts and going back write. It starts ``runtime``, else ``previous`` when that folder is
# gone; each with the package names it has (roodini_photocraft, or openfill_photocraft before the rename).
_START = '''import sys
from pathlib import Path

app = Path(__file__).resolve().parent
runtime = app / ".versions" / "{version}"
previous = {previous}
names = ("roodini_photocraft", "openfill_photocraft")
folder = runtime if any((runtime / name / "__init__.py").is_file() for name in names) else previous
sys.path.insert(0, str(folder))
name = next((name for name in names if (folder / name / "__init__.py").is_file()), names[0])
main = __import__(name + ".__main__", fromlist=["main"]).main
raise SystemExit(main(sys.argv[1:]))
'''
_LAUNCH = _START.replace("{previous}", "app / {fallback!r}")         # previous: a folder beside runtime
_LAUNCH_ELSEWHERE = _START.replace("{previous}", "Path({fallback!r})")  # previous: a folder elsewhere (the old home)
# Going back across the rename: run the old launcher itself, so the old version starts as it always did. If the old
# folder is gone meanwhile, this version starts instead.
_BEFORE_RENAME = '''import runpy
import sys
from pathlib import Path

app = Path(__file__).resolve().parent
before = Path({launcher!r})  # starts "{version}" with its own packages and profile
if (before.parent / ".versions" / "{version}" / "openfill_photocraft" / "__init__.py").is_file():
    sys.argv[0] = str(before)
    runpy.run_path(str(before), run_name="__main__")
    raise SystemExit(0)
sys.path.insert(0, str(app / ".versions" / "{running}"))
from roodini_photocraft.__main__ import main
raise SystemExit(main(sys.argv[1:]))
'''


def launcher_text(version: str, fallback: str | Path) -> str:
    """The launcher that starts ``version`` from ``app/.versions``, falling back to ``fallback`` when that folder is
    missing: a relative ``".versions/<version>"`` beside it, or an absolute folder elsewhere, such as the 0.48 runtime
    in the folder used before the rename. For the release scripts and going back."""
    if Path(fallback).is_absolute():
        return _LAUNCH_ELSEWHERE.format(version=version, fallback=str(fallback))
    return _LAUNCH.format(version=version, fallback=str(fallback).replace("\\", "/"))


def version_key(version: str) -> tuple[int, ...]:
    """Order versions such as 0.47.0-fibo.1 by their numbers: 0.46.1-fibo.1 < 0.47.0-fibo.1 < 0.47.0-fibo.2."""
    return tuple(int(n) for n in re.findall(r"\d+", str(version)))


def _complete(folder: Path) -> bool:
    """A version folder with both packages, under their new names or under the names they had before the rename."""
    return any(all((folder / package / "__init__.py").is_file() for package in names)
               for names in (PACKAGES, LEGACY_PACKAGES))


def _starts(launcher: Path) -> str | None:
    """The version a launcher starts, or None for a launcher of another form (then nothing is changed)."""
    try:
        text = launcher.read_text(encoding="utf-8-sig")
    except (OSError, ValueError):
        return None
    match = _RUNTIME.search(text) or _BEFORE.search(text)
    return match.group(1) if match else None


def _load(path: Path) -> dict:
    try:
        data = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


@dataclass(frozen=True)
class Layout:
    app: Path             # the folder with the launcher and .versions
    running: str          # the version this process runs (its folder's name)
    starts: str           # the version the launcher starts next time
    previous: str | None  # the version going back starts, or None
    backup: Path | None   # the release's backup that holds the previous launcher, if any
    name: str = LAUNCHER  # the launcher's file name (the old one where this version was staged in the old folder)
    before_rename: Path | None = None  # the old launcher that starts ``previous``, when that is from before the rename

    @property
    def launcher(self) -> Path:
        return self.app / self.name

    @property
    def home(self) -> Path:
        return self.app.parent

    @property
    def gone_back(self) -> bool:
        """Going back is already chosen: the launcher starts an older version than this one."""
        return version_key(self.starts) < version_key(self.running)

    def leads_elsewhere(self, script: str) -> bool:
        """The launcher, which has started this process (``script``), starts another version by now. Not where that one's folder is
        missing: then the launcher has led here itself, and would do so again. Nor for a launcher of another home that has led here."""
        try:
            if not os.path.samefile(script, self.launcher):
                return False
        except OSError:
            return False
        return self.starts != self.running and _complete(self.app / VERSIONS / self.starts)


def _release_backup(home: Path, running: str, name: str = LAUNCHER) -> tuple[Path | None, str | None]:
    """The newest backups/before-<running>-* that holds a launcher and the receipt of the version before."""
    folder = home / "backups"
    if not folder.is_dir():
        return None, None
    for backup in sorted(folder.glob(f"before-{running}-*"), reverse=True):
        previous = _load(backup / RECEIPT).get("version")
        if (isinstance(previous, str) and (backup / name).is_file()
                and _starts(backup / name) == previous):
            return backup, previous
    return None, None


def _before_rename(home: Path, running: str) -> tuple[Path | None, str | None]:
    """The launcher in the folder used before the rename (beside ``home``) and the version it starts, when that version
    is complete there and older than ``running``; else (None, None). Only read, never changed."""
    for old_home in places.legacy_windows_homes(home):
        if old_home.name.casefold() == home.name.casefold():
            continue  # this version was staged in the old folder itself: its .versions hold the earlier ones
        for name in LEGACY_LAUNCHERS:
            launcher = old_home / "app" / name
            version = _starts(launcher)
            if (version is not None and _complete(launcher.parent / VERSIONS / version)
                    and version_key(version) < version_key(running)):
                return launcher, version
    return None, None


def layout(runtime: Path | None = None) -> Layout | None:
    """Where this copy of Roodini keeps its versions, or None when it keeps none (or the launcher is not one the
    release scripts write)."""
    runtime = Path(runtime) if runtime is not None else Path(__file__).resolve().parents[1]
    if runtime.parent.name != VERSIONS:
        return None
    app = runtime.parent.parent
    name = next((n for n in (LAUNCHER, *LEGACY_LAUNCHERS) if (app / n).is_file()), None)
    starts = _starts(app / name) if name else None
    if starts is None:
        return None
    running = runtime.name
    backup, previous = _release_backup(app.parent, running, name)
    if previous is None or not _complete(runtime.parent / previous) or version_key(previous) >= version_key(running):
        backup = None
        older = [p.name for p in runtime.parent.iterdir()
                 if p.is_dir() and _complete(p) and version_key(p.name) < version_key(running)]
        previous = max(older, key=version_key, default=None)
    before = None
    if previous is None:
        before, previous = _before_rename(app.parent, running)
    return Layout(app, running, starts, previous, backup, name, before)


def _replace(path: Path, raw: bytes) -> None:
    """Write ``raw`` to ``path`` in one step, as readback.replace does."""
    tmp = path.with_name(path.name + ".going-back")
    tmp.unlink(missing_ok=True)
    with tmp.open("xb") as f:
        f.write(raw)
    tmp.replace(path)


def go_back(where: Layout) -> Path:
    """Make the launcher start ``where.previous`` from the next start. Returns the folder that keeps what it
    replaced (``stay`` puts it back). Raises ValueError when there is nothing to go back to."""
    if not where.previous:
        raise ValueError("No earlier version is kept on this computer.")
    launcher = where.launcher
    if _starts(launcher) != where.starts:
        raise ValueError("Roodini's starter changed meanwhile. Close this card and open it again.")
    receipt = where.home / RECEIPT
    record = _load(receipt)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    keep = where.home / "backups" / f"{GOING_BACK}{where.running}-{stamp}"
    keep.mkdir(parents=True, exist_ok=False)
    (keep / where.name).write_bytes(launcher.read_bytes())
    if where.before_rename is not None:
        # The old launcher stays as it is, in its own folder: this one runs it.
        raw = _BEFORE_RENAME.format(launcher=str(where.before_rename), version=where.previous,
                                    running=where.running).encode("utf-8")
    elif where.backup is not None:
        raw = (where.backup / where.name).read_bytes()
    else:
        raw = launcher_text(where.previous, f"{VERSIONS}/{where.running}").encode("utf-8")
    # The receipt follows only where it names that same backup, as readback.py's rollback has it.
    restore = (where.backup is not None and where.before_rename is None and record.get("version") == where.running
               and Path(str(record.get("backup", ""))) == where.backup)
    if restore:
        (keep / RECEIPT).write_bytes(receipt.read_bytes())
    note = {"from": where.running, "to": where.previous, "launcher_written": raw.decode("utf-8"),
            "receipt_restored": restore, "when_utc": stamp}
    if where.before_rename is not None:
        note["before_rename"] = str(where.before_rename)
    (keep / "going-back.json").write_text(json.dumps(note, indent=1), encoding="utf-8")
    old = launcher.read_bytes()
    _replace(launcher, raw)
    if restore:
        try:
            _replace(receipt, (where.backup / RECEIPT).read_bytes())
        except BaseException:
            _replace(launcher, old)
            raise
    return keep


def stay(where: Layout, kept: Path) -> None:
    """Undo ``go_back``: put back the launcher (and receipt) it replaced, if nobody changed them since."""
    note = _load(kept / "going-back.json")
    launcher = where.launcher
    if not note or launcher.read_bytes().decode("utf-8", "replace") != note.get("launcher_written"):
        raise ValueError("Roodini's starter changed meanwhile, so it was left as it is.")
    _replace(launcher, (kept / where.name).read_bytes())
    if note.get("receipt_restored") and (kept / RECEIPT).is_file():
        _replace(where.home / RECEIPT, (kept / RECEIPT).read_bytes())
    (kept / "going-back.json").replace(kept / "stayed.json")


def switch_to(where: Layout, version: str) -> Path:
    """Let the launcher start ``version`` from the next start, which lies complete beside the running one (updates.py put it
    there). As the release scripts do it: the launcher and the receipt it replaces are kept in the returned folder,
    ``backups/before-<version>-<time>``, so the new version's Help card goes back to exactly them. Raises ValueError when the
    launcher is not the one that was looked at."""
    launcher, receipt, live = where.launcher, where.home / RECEIPT, where.app / VERSIONS / version
    if not _complete(live):
        raise ValueError(f"{live} is not complete.")
    if _starts(launcher) != where.starts:
        raise ValueError("Roodini's starter changed meanwhile.")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    backup = where.home / "backups" / f"before-{version}-{stamp}"
    backup.mkdir(parents=True, exist_ok=False)
    old, record = launcher.read_bytes(), _load(receipt)
    (backup / where.name).write_bytes(old)
    new = launcher_text(version, f"{VERSIONS}/{where.running}").encode("utf-8")
    if record:
        (backup / RECEIPT).write_bytes(receipt.read_bytes())
    _replace(launcher, new)
    if record:
        files = {file.relative_to(live).as_posix(): _sha256(file.read_bytes()) for package in (*PACKAGES, "models")
                 for file in sorted((live / package).rglob("*")) if file.is_file() and "__pycache__" not in file.parts}
        record.update(
            version=version, installed=str(live), sha256=files, files_verified=len(files), launcher=str(launcher),
            launcher_sha256=_sha256(new), previous_version=where.starts,
            previous_runtime=str(where.app / VERSIONS / where.starts), previous_launcher=str(launcher),
            previous_launcher_sha256=_sha256(old), backup=str(backup), updated_utc=datetime.now(timezone.utc).isoformat(),
            validation="installed by Roodini itself (updates.py)")
        try:
            _replace(receipt, json.dumps(record, indent=2).encode("utf-8"))
        except BaseException:
            _replace(launcher, old)
            raise
    return backup


def switch_back(where: Layout, backup: Path) -> None:
    """The version that ``switch_to`` let in does not start: what it replaced comes back."""
    _replace(where.launcher, (backup / where.name).read_bytes())
    if (backup / RECEIPT).is_file():
        _replace(where.home / RECEIPT, (backup / RECEIPT).read_bytes())


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def last_going_back(where: Layout) -> Path | None:
    """The folder of this version's latest going back that ``stay`` can still undo, or None."""
    folder = where.home / "backups"
    if not folder.is_dir():
        return None
    for kept in sorted(folder.glob(f"{GOING_BACK}{where.running}-*"), reverse=True):
        if (kept / "going-back.json").is_file():
            return kept
    return None


# what is new ---------------------------------------------------------------------------------------------------

SEEN = "seenVersion"   # bar.json: the version whose news the artist has seen
# bar.json keys that only an artist's own use writes: without any of them (and without SEEN) this is a first start.
USED = ("canvasTool", "prompts", "canvasPins", "canvasGrow", "canvasRemember", "canvasCompact", "editModel",
        "generateModel")
# Files in the profile that every Keep in a photo of one's own writes a line into (Service._log_choice).
CHOICES = ("removal-choices.jsonl", "edit-choices.jsonl")
WRITES = ("prompts", "generateModel")  # bar.json keys that a picture made with Generate leaves: it writes no line there
BEFORE, HANDED = "canvasFromBefore", "0.57.0"  # bar.json: they knew a version older than the one that hands them the brush
NEWS_LINES = 3
SHORT = 50  # a first sentence shorter than this takes the next one along


def changelog() -> str:
    """CHANGELOG.md beside the package, as the release copies it into each version's folder, or ""."""
    for folder in Path(__file__).resolve().parents[1:3]:
        path = folder / "CHANGELOG.md"
        if path.is_file():
            try:
                return path.read_text(encoding="utf-8")
            except (OSError, ValueError):
                return ""
    return ""


def _plain(text: str) -> str:
    return " ".join(text.replace("**", "").replace("`", "").split())


def _short(text: str) -> str:
    """The first sentence, or the first two when the first is very short."""
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"“])", _plain(text))
    out = parts[0]
    for part in parts[1:]:
        if len(out) >= SHORT:
            break
        out += " " + part
    return out


_HEADING = re.compile(r"^#{2,4}\s")
_VERSION = re.compile(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.]*[0-9A-Za-z])?")


def _section(raw: str) -> str | None:
    """The version a changelog heading names, or None for a heading without one. Both forms are read: one section
    per version ("## 0.48.0-fibo.1 · 2026-12-18") and Keep a Changelog's, with the versions as "### 0.48.0" under
    "## [Unreleased]" and released ones as "## [0.43.1] - 2026-12-16" (only the version counts, never the date)."""
    if not _HEADING.match(raw):
        return None
    match = _VERSION.search(raw)
    return match.group(0) if match else None


def news(text: str, version: str, seen: str | None = None, count: int = NEWS_LINES) -> list[str]:
    """Up to ``count`` short lines of what is new: the first points of ``version``'s section of the changelog,
    then of older sections still newer than ``seen``. A heading without a version ("## [Unreleased]",
    "### Fixed") neither starts nor ends a section."""
    lines: list[str] = []
    section = None
    for raw in text.splitlines():
        name = _section(raw)
        if name is not None:
            keep = version_key(name) <= version_key(version) and (seen is None or version_key(name) > version_key(seen))
            section = name if keep else None
            if seen is not None and version_key(name) <= version_key(seen):
                break
        elif section and raw.startswith("- "):
            lines.append(_short(raw[2:]))
            if len(lines) >= count:
                break
    return lines


def _keeps(row: str) -> bool:
    """Whether this line of CHOICES tells of a result that was kept. One that was cut off, when the computer went out while it was
    written, tells nothing, and the lines after it still do."""
    try:
        kept = json.loads(row).get("kept") if '"kept"' in row else None
    except (ValueError, AttributeError):
        return False
    return isinstance(kept, str) and kept != "discard"


def has_kept(profile: Path) -> bool:
    """Whether somebody has kept a result with Roodini in this ``profile``, or given one stars: they know it as it was."""
    for name in CHOICES:
        try:
            with (Path(profile) / name).open(encoding="utf-8", errors="replace") as rows:
                if any(_keeps(row) for row in rows):
                    return True
        except OSError:
            continue  # not there: the other file may tell
    try:
        return any((Path(profile) / "canvas-reviews").glob("*.json"))
    except OSError:
        return False


def knows(prefs: dict, profile: Path) -> bool:
    """Whether they know Roodini: they have kept a result, or have only ever used Generate."""
    return any(prefs.get(key) for key in WRITES) or has_kept(profile)


def from_before(prefs: dict, known: bool) -> bool:
    """Whether they knew (``known``) Roodini before HANDED, when the brush came only with a press on its button. Noted once: SEEN
    tells of the newest version as soon as its news was shown."""
    seen = prefs.get(SEEN)
    if known and (not isinstance(seen, str) or version_key(seen) < version_key(HANDED)):
        prefs[BEFORE] = True
    return prefs.get(BEFORE) is True


def news_due(prefs: dict, version: str = __version__, *, knows: bool = True) -> bool:
    """Whether this start should show what is new, recording the version where nothing needs showing.

    A first start (none of USED), a start of an older version than the one seen and somebody who has never used Roodini for
    a picture of their own (not ``knows``) record ``version`` and show nothing. A start after an update shows it; the caller records
    SEEN once it is shown."""
    seen = prefs.get(SEEN)
    if seen == version:
        return False
    if not knows or (seen is None and not any(key in prefs for key in USED)) or (
            isinstance(seen, str) and version_key(seen) > version_key(version)):
        prefs[SEEN] = version
        return False
    return True
