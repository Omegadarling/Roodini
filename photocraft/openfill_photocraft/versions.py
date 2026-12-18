# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The version OpenFill runs, what is new in it (from CHANGELOG.md) and going back to the previous version.

No Tk here. Going back uses a versioned layout, where each staged release keeps its own folder::

    <home>/app/OpenFill for PhotoCraft.pyw        the launcher: runtime = app / ".versions" / "<version>"
    <home>/app/.versions/<version>/               one folder per installed version
    <home>/backups/before-<version>-<stamp>/      the launcher and installation.json before <version> was staged
    <home>/installation.json                      the receipt of the staged release

Going back changes only which version the launcher starts, from the next start. Where the release left a backup of
the previous launcher, that exact file comes back, with the receipt beside it when the receipt names that backup.
Elsewhere a launcher of the same form is written. What it replaced is kept under ``backups/before-going-back-...``,
and ``stay`` puts it back.

The installer in this repository (install.py, which "Install OpenFill for PhotoCraft.cmd" and install.sh run, on
Windows, macOS and Linux alike) copies one version straight into ``app/`` (copy_app) and starts it from there,
without ``.versions``; it keeps no earlier version. Such a copy, like a development checkout, cannot go back:
``layout`` returns None, the Help card says so and nothing is changed.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import __version__

LAUNCHER = "OpenFill for PhotoCraft.pyw"
RECEIPT = "installation.json"
VERSIONS = ".versions"
GOING_BACK = "before-going-back-"
_RUNTIME = re.compile(r'^runtime = app / "\.versions" / "([^"\\/]+)"[ \t]*$', re.M)
_LAUNCH = '''import sys
from pathlib import Path

app = Path(__file__).resolve().parent
runtime = app / ".versions" / "{version}"
previous = app / {fallback!r}
sys.path.insert(0, str(runtime if (runtime / "openfill_photocraft" / "__init__.py").is_file() else previous))
from openfill_photocraft.__main__ import main
raise SystemExit(main(sys.argv[1:]))
'''


def version_key(version: str) -> tuple[int, ...]:
    """Order versions such as 0.47.0-fibo.1 by their numbers: 0.46.1-fibo.1 < 0.47.0-fibo.1 < 0.47.0-fibo.2."""
    return tuple(int(n) for n in re.findall(r"\d+", str(version)))


def _complete(folder: Path) -> bool:
    return all((folder / package / "__init__.py").is_file() for package in ("openfill_photocraft", "openfill"))


def _starts(launcher: Path) -> str | None:
    """The version a launcher starts, or None for a launcher of another form (then nothing is changed)."""
    try:
        match = _RUNTIME.search(launcher.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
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

    @property
    def launcher(self) -> Path:
        return self.app / LAUNCHER

    @property
    def home(self) -> Path:
        return self.app.parent

    @property
    def gone_back(self) -> bool:
        """Going back is already chosen: the launcher starts an older version than this one."""
        return version_key(self.starts) < version_key(self.running)


def _release_backup(home: Path, running: str) -> tuple[Path | None, str | None]:
    """The newest backups/before-<running>-* that holds a launcher and the receipt of the version before."""
    folder = home / "backups"
    if not folder.is_dir():
        return None, None
    for backup in sorted(folder.glob(f"before-{running}-*"), reverse=True):
        previous = _load(backup / RECEIPT).get("version")
        if (isinstance(previous, str) and (backup / LAUNCHER).is_file()
                and _starts(backup / LAUNCHER) == previous):
            return backup, previous
    return None, None


def layout(runtime: Path | None = None) -> Layout | None:
    """Where this copy of OpenFill keeps its versions, or None when it keeps none (or the launcher is not one the
    release scripts write)."""
    runtime = Path(runtime) if runtime is not None else Path(__file__).resolve().parents[1]
    if runtime.parent.name != VERSIONS:
        return None
    app = runtime.parent.parent
    starts = _starts(app / LAUNCHER)
    if starts is None:
        return None
    running = runtime.name
    backup, previous = _release_backup(app.parent, running)
    if previous is None or not _complete(runtime.parent / previous) or version_key(previous) >= version_key(running):
        backup = None
        older = [p.name for p in runtime.parent.iterdir()
                 if p.is_dir() and _complete(p) and version_key(p.name) < version_key(running)]
        previous = max(older, key=version_key, default=None)
    return Layout(app, running, starts, previous, backup)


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
        raise ValueError("OpenFill's starter changed meanwhile. Close this card and open it again.")
    receipt = where.home / RECEIPT
    record = _load(receipt)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    keep = where.home / "backups" / f"{GOING_BACK}{where.running}-{stamp}"
    keep.mkdir(parents=True, exist_ok=False)
    (keep / LAUNCHER).write_bytes(launcher.read_bytes())
    if where.backup is not None:
        raw = (where.backup / LAUNCHER).read_bytes()
    else:
        fallback = f"{VERSIONS}/{where.running}"
        raw = _LAUNCH.format(version=where.previous, fallback=fallback).encode("utf-8")
    # The receipt follows only where it names that same backup, as readback.py's rollback has it.
    restore = (where.backup is not None and record.get("version") == where.running
               and Path(str(record.get("backup", ""))) == where.backup)
    if restore:
        (keep / RECEIPT).write_bytes(receipt.read_bytes())
    (keep / "going-back.json").write_text(json.dumps({
        "from": where.running, "to": where.previous, "launcher_written": raw.decode("utf-8"),
        "receipt_restored": restore, "when_utc": stamp,
    }, indent=1), encoding="utf-8")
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
        raise ValueError("OpenFill's starter changed meanwhile, so it was left as it is.")
    _replace(launcher, (kept / LAUNCHER).read_bytes())
    if note.get("receipt_restored") and (kept / RECEIPT).is_file():
        _replace(where.home / RECEIPT, (kept / RECEIPT).read_bytes())
    (kept / "going-back.json").replace(kept / "stayed.json")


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


def news_due(prefs: dict, version: str = __version__) -> bool:
    """Whether this start should show what is new, recording the version where nothing needs showing.

    A first start (none of USED) and a start of an older version than the one seen record ``version`` and show
    nothing. A start after an update shows it; the caller records SEEN once it is shown."""
    seen = prefs.get(SEEN)
    if seen == version:
        return False
    if (seen is None and not any(key in prefs for key in USED)) or (
            isinstance(seen, str) and version_key(seen) > version_key(version)):
        prefs[SEEN] = version
        return False
    return True
