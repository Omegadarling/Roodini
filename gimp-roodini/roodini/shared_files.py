# SPDX-License-Identifier: Apache-2.0
"""Small files that two processes share: writes that are whole or not there, patient reads, and a lock that the system
frees when its holder ends.

Windows refuses to replace a file while another process reads it, and a read can meet a replace. Both are over within
milliseconds, so ``write_json``, ``read_json`` and ``move`` try again instead of losing the write or the answer.
"""

from __future__ import annotations

import errno
import glob
import json
import os
import threading
import time
from pathlib import Path
from typing import IO, Any


def write_json(path: Path, data: dict[str, Any], tries: int = 40, *, sync: bool = True, shared: bool = False) -> None:
    """Replace ``path`` with ``data``, whole: a cut leaves the old file, never half a one. One writer for each file, or
    ``shared``. ``sync`` False for what is written twice a second and worth nothing after a power cut."""
    path = Path(path)
    mine = f".{os.getpid()}-{threading.get_ident()}" if shared else ""
    tmp = path.with_name(f"{path.name}{mine}.tmp")
    text = json.dumps(data, indent=1)
    for attempt in range(tries):
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
                f.flush()
                if sync:
                    os.fsync(f.fileno())  # a power cut right after the replace must not leave an empty file
            break
        except PermissionError:  # a virus scanner still looks at the last one
            if attempt == tries - 1:
                raise
            time.sleep(0.025)
    move(tmp, path, tries)


def drop(path: Path, tries: int = 40) -> bool:
    """Delete a file, also one that another program holds for a moment. True when it is gone."""
    for left in range(tries, 0, -1):
        try:
            Path(path).unlink(missing_ok=True)
            return True
        except OSError:
            if left > 1:
                time.sleep(0.025)
    return False


def move(src: Path, dst: Path, tries: int = 40) -> None:
    """``os.replace``, tried again for a second while another process holds one of the two files."""
    for attempt in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(0.025)


def _changes_hands(path: Path) -> bool:
    """Whether ``path``, which was missing a moment ago, is being replaced: Windows takes the old file away a little before
    the new one has its name."""
    # In this order: a file that gets its name between the two questions is there by the second one.
    return any(path.parent.glob(f"{glob.escape(path.name)}*.tmp")) or path.exists()


def read_json(path: Path, tries: int = 20) -> dict[str, Any]:
    """What ``path`` holds; ``{}`` when it is not there or broken."""
    path = Path(path)
    for attempt in range(tries):
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            if not _changes_hands(path):
                return {}
            time.sleep(0.025)
        except PermissionError:
            time.sleep(0.025)  # its writer replaces it right now
        except ValueError:
            if attempt:  # writes are whole, so a broken file stays broken
                return {}
            time.sleep(0.025)
        except OSError:
            return {}
    return {}


# What the systems say when somebody has the lock. Any other word means that this file system knows no locks (some network
# folders): nobody can be asked there, and that must not look like somebody.
_TAKEN = {errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK, errno.EDEADLK, getattr(errno, "EDEADLOCK", errno.EDEADLK)}


def _claim(fd: int, place: int) -> bool | None:
    """True: it is ours now. False: somebody has it. None: this file system knows no locks."""
    try:
        if os.name == "nt":
            import msvcrt

            os.lseek(fd, place, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError as err:
        return False if err.errno in _TAKEN else None


def claim(fd: int, place: int = 1 << 40) -> bool:
    """Lock the open file ``fd`` until it is closed; False when somebody has it. On Windows only the byte at ``place`` is
    locked, by default one far behind the end of any file, so everybody can go on reading and writing the file."""
    return _claim(fd, place) is not False


class _Number:
    """In place of a lock where the file system knows none: the holder's number stands in the file until it is closed."""

    def __init__(self, f: IO[bytes]) -> None:
        self._file = f
        self._write(str(os.getpid()))

    def _write(self, text: str) -> None:
        self._file.seek(0)
        self._file.truncate()
        self._file.write(text.encode("ascii"))
        self._file.flush()

    @property
    def closed(self) -> bool:
        return self._file.closed

    def close(self) -> None:
        if not self._file.closed:
            self._write("")
            self._file.close()

    def __enter__(self) -> _Number:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


def _numbered(f: IO[bytes]) -> bool:
    """A holder's number stands in the file, and that process still runs."""
    from .supervisor import pid_alive  # imported here: supervisor.py imports this module

    f.seek(0)
    text = f.read(20).strip()
    return text.isdigit() and pid_alive(int(text))


def _lock(path: Path, look: bool = False) -> Any:
    """The open lock file while it is ours, else None. ``look``: only to see whether it could be."""
    f = open(path, "a+b")  # noqa: SIM115 - open for as long as the lock is held
    free = _claim(f.fileno(), 0)
    if free is None and not _numbered(f):
        return f if look else _Number(f)
    if free:
        return f
    f.close()
    return None


def hold(path: Path, wait: float = 0.5) -> Any:
    """The open lock file while this process is its only holder, else None. Keep the result: closing it frees the lock,
    and so does the end of the process, however it comes. Patient, because somebody's look (``held``) has the lock for
    a moment, and that must not turn a holder away."""
    path = Path(path)
    end = time.monotonic() + wait
    while True:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            f = _lock(path)
        except OSError:
            f = None
        if f is not None or time.monotonic() >= end:
            return f
        time.sleep(0.01)


def held(path: Path) -> bool:
    """Somebody holds ``path`` now."""
    path = Path(path)
    if not path.exists():
        return False
    try:
        f = _lock(path, look=True)
    except OSError:
        return False
    if f is None:
        return True
    f.close()
    return False
