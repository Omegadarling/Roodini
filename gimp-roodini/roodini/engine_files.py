# SPDX-License-Identifier: Apache-2.0
"""The copies of pictures Roodini leaves in ComfyUI's folders, and their clean-up on this computer.

Roodini sends ComfyUI the part of a picture it works on, its mask and any reference pictures, and fetches the
results. While a job runs (``begin`` and ``end``), ``ComfyClient`` notes each of those files here (``note``). When
the job ends, ``clean_up`` deletes the ones on this computer's own disk: only inside ComfyUI's ``roodini`` folders
(``openfill`` before the rename), only a regular file whose bytes are exactly the ones Roodini sent or fetched,
and only one no prompt in ComfyUI's queue still uses. Nothing on another computer is ever deleted, and ComfyUI's own
job history is left alone.

``delete_old`` empties the ``roodini`` folders, and the ``openfill`` folders of the version before the rename, of
files earlier versions left, for the Computer card's Delete them. Only those two names inside ComfyUI's input,
output and temp folders count as Roodini's: no other folder is ever emptied.

Standard library only. ``comfy_api`` imports this module, so ``comfy_api`` is imported only inside functions here.
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import stat
import threading
import time
from collections.abc import Callable, Iterable
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from pathlib import Path

OWN = "roodini"  # the subfolder of ComfyUI's input, output and temp folders that Roodini writes
LEGACY_OWN = ("openfill",)  # the same subfolder before the rename: read, cleaned up, never written
OWNED = (OWN, *LEGACY_OWN)
KINDS = ("input", "output", "temp")
YOUNG = 15 * 60.0  # Delete them keeps files younger than this: a job somewhere may still need them
LIMIT = 1024  # files noted per job; later ones stay until ComfyUI restarts or Delete them
_TAG = re.compile(r"^(.*?)\s*\[(input|output|temp)\]$")
# ComfyUI's command-line options that move its folders (comfy/cli_args.py), and which folder each one sets.
_OPTIONS = {"--base-directory": "base", "--input-directory": "input", "--output-directory": "output",
            "--temp-directory": "temp"}


@dataclass(frozen=True)
class Folders:
    """ComfyUI's input, output and temp folders on this computer, each None where it is not known."""

    input: Path | None = None
    output: Path | None = None
    temp: Path | None = None

    def of(self, kind: str) -> Path | None:
        return getattr(self, kind) if kind in KINDS else None

    def own(self, kind: str) -> Path | None:
        """The ``roodini`` folder inside the folder of ``kind`` (where new files go)."""
        folder = self.of(kind)
        return None if folder is None else folder / OWN

    def owned(self, kind: str) -> tuple[Path, ...]:
        """Every folder of Roodini's inside the folder of ``kind``: ``roodini``, then ``openfill`` from before the
        rename. Empty where the folder of ``kind`` is not known."""
        folder = self.of(kind)
        return () if folder is None else tuple(folder / name for name in OWNED)


@dataclass(frozen=True)
class Usage:
    files: int = 0
    bytes: int = 0


@dataclass(frozen=True)
class Deleted:
    files: int = 0
    bytes: int = 0
    left: int = 0  # files kept: in use, younger than YOUNG, or locked


@dataclass(frozen=True)
class Noted:
    url: str
    kind: str
    subfolder: str
    name: str
    size: int
    digest: str  # sha256 of the bytes Roodini sent or fetched


@dataclass
class Job:
    """What one job left on ComfyUI engines. ``here(url)`` says whether the engine at ``url`` is on this computer."""

    here: Callable[[str], bool] | None = None
    entries: dict[tuple[str, str, str, str], Noted] = field(default_factory=dict)
    full: bool = False


_job: ContextVar[Job | None] = ContextVar("roodini_engine_files", default=None)
_argv: dict[str, tuple[str, ...]] = {}  # /system_stats argv by engine URL, so a job's clean-up asks once
_argv_lock = threading.Lock()


def begin(here: Callable[[str], bool] | None = None) -> tuple[Job, Token]:
    """Start noting the files of the job running in this thread. Call ``end`` with the token when it ends."""
    job = Job(here)
    return job, _job.set(job)


def end(token: Token) -> None:
    _job.reset(token)


def note(url: str, kind: str, subfolder: str, name: str, data: bytes) -> None:
    """Remember a file a job left on an engine, with a digest of its bytes. Outside a job this does nothing."""
    job = _job.get()
    if job is None or not isinstance(url, str) or kind not in KINDS or not isinstance(data, (bytes, bytearray)):
        return
    key = (url.rstrip("/"), kind, str(subfolder or ""), str(name or ""))
    if key not in job.entries and len(job.entries) >= LIMIT:
        job.full = True
        return
    job.entries[key] = Noted(*key, len(data), hashlib.sha256(data).hexdigest())


def here(url: str) -> bool:
    """Whether the running job says the engine at ``url`` is on this computer. False outside a job."""
    job = _job.get()
    if job is None or job.here is None or not isinstance(url, str):
        return False
    try:
        return bool(job.here(url))
    except Exception:  # noqa: BLE001 - unknown means another computer, where nothing is deleted
        return False


# ComfyUI's folders -----------------------------------------------------------------------------------------------


def _option(token: str) -> tuple[str | None, str | None]:
    """The folder a command-line word sets and the value it carries (``--name=value``), as argparse reads it: an
    option can be shortened while the start is unambiguous. A start shorter than four letters is not taken, as
    ComfyUI has many more options than these. (None, None) for any other word."""
    if not token.startswith("--"):
        return None, None
    name, equals, value = token.partition("=")
    if name in _OPTIONS:
        found = [name]
    else:
        found = [option for option in _OPTIONS if option.startswith(name)] if len(name) >= 6 else []
    if len(found) != 1:
        return None, None
    return _OPTIONS[found[0]], value if equals else None


def _absolute(value: str | None) -> Path | None:
    """An absolute folder as ComfyUI would make it (``os.path.abspath``); None for a relative or empty value, whose
    meaning depends on ComfyUI's working folder, which is not known here."""
    if not value or not isinstance(value, str) or "\x00" in value or not Path(value).is_absolute():
        return None
    return Path(os.path.abspath(value))


def folders_from_argv(argv: Iterable[str] | None) -> Folders | None:
    """ComfyUI's folders from its command line (``/system_stats``' argv), following its own rules (folder_paths.py
    and main.py): the base folder is ``--base-directory`` or the folder of main.py; input and output are
    ``--input-directory`` and ``--output-directory`` or inside the base; temp is ``<--temp-directory>/temp`` or
    ``<base>/temp``. None when no folder can be told."""
    words = [str(word) for word in argv or ()]
    if not words:
        return None
    values: dict[str, Path | None] = {}
    index = 1
    while index < len(words):
        word = words[index]
        if word == "--":
            break
        which, value = _option(word)
        if which is not None and value is None and index + 1 < len(words) and not words[index + 1].startswith("-"):
            index += 1
            value = words[index]
        if which is not None:
            values[which] = _absolute(value)
        index += 1
    base = values.get("base")
    if "base" not in values and _absolute(words[0]) is not None:
        try:
            base = Path(os.path.dirname(os.path.realpath(words[0])))
        except OSError:
            base = None
    temp = values.get("temp")
    folders = Folders(
        input=values["input"] if "input" in values else (base / "input" if base else None),
        output=values["output"] if "output" in values else (base / "output" if base else None),
        temp=temp / "temp" if temp is not None else (base / "temp" if base and "temp" not in values else None),
    )
    return folders if any((folders.input, folders.output, folders.temp)) else None


# files ---------------------------------------------------------------------------------------------------------------


def _real(path) -> str:
    return os.path.normcase(os.path.realpath(path))


def _inside(path, top: str) -> bool:
    """``path`` lies inside the folder whose real path is ``top``, also after links and junctions are followed."""
    try:
        return _real(path).startswith(top.rstrip(os.sep) + os.sep)
    except (OSError, ValueError):
        return False


def _walk(root: Path):
    """(path, lstat) of every regular file under ``root``, never following a link or a junction out of it."""
    try:
        top = _real(root)
        if not os.path.isdir(root) or os.path.islink(root):
            return
    except (OSError, ValueError):
        return
    for current, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(current, d))
                   and _inside(os.path.join(current, d), top)]
        for name in names:
            path = os.path.join(current, name)
            try:
                info = os.lstat(path)
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode):
                yield path, info


def measure(roots: Iterable[Path | None]) -> Usage:
    """How many regular files, and how many bytes, lie under ``roots`` (Roodini's own folders)."""
    files = size = 0
    for root in roots:
        if root is None:
            continue
        for _path, info in _walk(root):
            files += 1
            size += info.st_size
    return Usage(files, size)


def smallest(root: Path | None) -> Path | None:
    """The smallest file under ``root`` whose name ComfyUI's /view serves, to read one back cheaply."""
    best = None
    for path, info in _walk(root) if root is not None else ():
        name = os.path.basename(path)
        if ".." not in name and not name.startswith("/") and (best is None or info.st_size < best[1]):
            best = path, info.st_size
    return Path(best[0]) if best else None


def _reference(value: str) -> tuple[str, str]:
    """(folder kind, path inside that folder) of a LoadImage-style name such as ``roodini/x.png [temp]``."""
    match = _TAG.match(value.strip())
    name, kind = (match.group(1), match.group(2)) if match else (value.strip(), "input")
    return kind, name.replace("\\", "/").lstrip("/")


def in_use(queue: dict | None) -> set[tuple[str, str]]:
    """The files under ``roodini/`` (or ``openfill/``) that the running and waiting prompts in ComfyUI's ``/queue``
    read: a prompt of the version before the rename, still queued, keeps its files too."""
    used = set()
    for key in ("queue_running", "queue_pending"):
        for item in (queue or {}).get(key) or ():
            graph = item[2] if isinstance(item, (list, tuple)) and len(item) > 2 else None
            for node in graph.values() if isinstance(graph, dict) else ():
                inputs = node.get("inputs") if isinstance(node, dict) else None
                for value in inputs.values() if isinstance(inputs, dict) else ():
                    if isinstance(value, str):
                        kind, path = _reference(value)
                        if any(path.startswith(name + "/") for name in OWNED):
                            used.add((kind, path))
    return used


def delete_old(folders: Folders, keep: set[tuple[str, str]] | frozenset = frozenset(), younger_than: float = YOUNG,
               now: float | None = None) -> Deleted:
    """Delete the regular files in the ``roodini`` and ``openfill`` folders of ``folders``, except those in ``keep``
    (kind, path), those younger than ``younger_than`` seconds and those that cannot be deleted (a locked file).
    Emptied folders inside go too; the ``roodini`` and ``openfill`` folders themselves stay."""
    now = time.time() if now is None else now
    files = size = left = 0
    for kind, name, root in ((k, n, r) for k in KINDS for n, r in zip(OWNED, folders.owned(k), strict=False)):
        try:
            top = _real(root)
        except (OSError, ValueError):
            continue
        emptied = set()
        for path, info in _walk(root):
            relative = name + "/" + os.path.relpath(path, root).replace(os.sep, "/")
            if (kind, relative) in keep or info.st_mtime > now - younger_than or not _inside(path, top):
                left += 1
                continue
            try:
                os.unlink(path)
            except OSError:  # Windows: open in another program
                left += 1
                continue
            files += 1
            size += info.st_size
            emptied.add(os.path.dirname(path))
        for folder in sorted(emptied, key=len, reverse=True):
            while _inside(folder, top):
                try:
                    os.rmdir(folder)  # only an empty one
                except OSError:
                    break
                folder = os.path.dirname(folder)
    return Deleted(files, size, left)


def _same(path, size: int, digest: str) -> bool:
    """``path`` is a regular file holding exactly the bytes with this size and sha256."""
    try:
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size != size:
            return False
        with open(path, "rb") as file:
            return hashlib.sha256(file.read()).hexdigest() == digest
    except OSError:
        return False


def _path(folders: Folders, entry: Noted) -> Path | None:
    """Where a noted file lies on this computer if ``folders`` are its engine's, or None when that place is not
    inside the ``roodini`` (or ``openfill``) folder of its kind."""
    folder = folders.of(entry.kind)
    parts = [*entry.subfolder.replace("\\", "/").split("/"), entry.name]
    own = folder / parts[0] if folder is not None and parts[0] in OWNED else None
    if own is None or any(p in ("", ".", "..") or "\x00" in p or ":" in p for p in parts):
        return None
    path = folder.joinpath(*parts)
    try:
        return path if _inside(path, _real(own)) else None
    except (OSError, ValueError):
        return None


def _remove(entries: list[Noted], folders: Folders, used: set[tuple[str, str]]) -> int:
    count = 0
    for entry in entries:
        path = _path(folders, entry)
        if path is None or (entry.kind, "/".join((entry.subfolder.strip("/"), entry.name))) in used:
            continue
        if _same(path, entry.size, entry.digest):
            try:
                os.unlink(path)
                count += 1
            except OSError:
                pass
    return count


def _client(url: str):
    from .comfy_api import ComfyClient

    return ComfyClient(url, timeout=3)


def engine_folders(url: str, client, fresh: bool = False) -> Folders | None:
    """The folders of the engine at ``url`` from its /system_stats command line, asked once per engine."""
    with _argv_lock:
        argv = None if fresh else _argv.get(url)
    if argv is None:
        system = (client.system_stats() or {}).get("system") or {}
        argv = tuple(str(word) for word in system.get("argv") or ())
        with _argv_lock:
            _argv[url] = argv
    return folders_from_argv(argv)


def clean_up(job: Job | None, client_for: Callable[[str], object] | None = None, log=None) -> int:
    """Delete the temp and output files ``job`` left on engines on this computer (``job.here``). Each file is checked
    against the bytes Roodini sent or fetched, so only Roodini's own copies go. An engine whose queue cannot be
    read keeps its files, and the input folder is never touched. Returns how many were deleted; never raises."""
    if job is None or job.here is None or not job.entries:
        return 0
    by_url: dict[str, list[Noted]] = {}
    for entry in job.entries.values():
        if entry.kind in ("temp", "output"):
            by_url.setdefault(entry.url, []).append(entry)
    deleted = kept = 0
    for url, entries in by_url.items():
        try:
            local = bool(job.here(url))
        except Exception:  # noqa: BLE001 - unknown means another computer
            local = False
        if not local:
            continue
        done = 0
        try:
            client = (client_for or _client)(url)
            used = in_use(client.queue())
            for fresh in (False, True):  # a ComfyUI started again may have other folders: ask once more
                folders = engine_folders(url, client, fresh)
                done = _remove(entries, folders, used) if folders else 0
                if done:
                    break
        except Exception as err:  # noqa: BLE001 - files that stay go when ComfyUI starts again
            if log:
                log.info("engine files: not cleaned up (%s)", type(err).__name__)
        deleted += done
        kept += len(entries) - done
    if log and (deleted or kept):
        log.info("engine files: deleted %d of the job's files on this computer, %d stayed", deleted, kept)
    return deleted


def prove_local(client, folders: Folders | None) -> bool:
    """True when ``client``'s ComfyUI keeps its temp folder at ``folders.temp`` on this computer: a tiny picture
    uploaded there turns up there. It is deleted again here. One that does not turn up (another computer behind a
    tunnel) stays in that computer's temp folder, which its ComfyUI empties when it starts."""
    if folders is None or folders.temp is None:
        return False
    from . import png

    name = f".roodini-probe-{secrets.token_hex(6)}.png"
    data = png.encode(1, 1, b"\x00\x00\x00", 3)
    reference = client.upload_image(name, data, subfolder=OWN, folder_type="temp")
    digest = hashlib.sha256(data).hexdigest()
    # An older ComfyUI that ignores the type keeps the probe in its input folder instead.
    for kind in ("temp", "input") if reference.endswith(" [temp]") else ("input",):
        root = folders.own(kind)
        path = root / name if root is not None else None
        if path is not None and _same(path, len(data), digest):
            try:
                os.unlink(path)
            except OSError:
                pass
            return kind == "temp" or not reference.endswith(" [temp]")
    return False


def read_back(client, folders: Folders, kind: str) -> bool:
    """True when ComfyUI serves the smallest file of Roodini's ``kind`` folders (``roodini``, else ``openfill``)
    back byte for byte through /view: then those folders are the engine's own. Folders with no files have nothing
    to prove, and nothing to delete."""
    sample = next((s for s in (smallest(root) for root in folders.owned(kind)) if s is not None), None)
    if sample is None:
        return False
    relative = os.path.relpath(sample.parent, folders.of(kind)).replace(os.sep, "/")
    try:
        served = client.view(sample.name, relative, kind)
        return served == sample.read_bytes()
    except Exception:  # noqa: BLE001 - not proven
        return False
