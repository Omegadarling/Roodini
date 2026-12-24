# SPDX-License-Identifier: Apache-2.0
"""The folder of Roodini's own engine: what in it came with the engine, what the person put there, and how it is moved and
deleted without losing one of the person's files.

ComfyUI keeps models, pictures, workflows and add-ons inside its own folder, so an old engine cannot simply be deleted for a
new one. It steps aside as it is, to ``kept/engine`` (``step_aside``), and there its Python goes: nearly all of its files, and
nobody keeps anything in it. When the new engine is there, ``put_back`` sorts the rest: models, pictures, workflows and the
list of other model folders return to their places, other people's add-ons wait in ``kept-add-ons``, because one of them may
be the reason for the repair, and what the archive itself brings is deleted, unless somebody has changed it. Whatever is left
is the person's and stays in ``kept/other``.

Everything moves by renaming within one drive. A cut at any moment leaves each file in exactly one place, and the next call
goes on with what is left. A link (people point their model folders to another drive with one) moves or goes as a link:
nothing behind it is ever touched.

``waits`` is the patience of comfy_setup: ``stop()`` raises when somebody asked to stop, ``do(action, path)`` tries ``action``
again as long as another program, often a virus scanner, holds the file.
"""

from __future__ import annotations

import errno
import filecmp
import os
import stat
import sys
import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any, Protocol

KEPT, KEPT_ADD_ONS = "kept", "kept-add-ons"
PYTHON = "python_embeded"  # the archive's own spelling
FILES_NOTE = f"{PYTHON}/roodini-engine-files.txt"  # every file that came out of the archive; it goes when the engine goes
UNSORTED, SORTED = "engine", "other"  # in KEPT: an engine that stepped aside, and what the person had put into one
PERSONS = ("models", "user", "input", "output")  # the folders of ComfyUI for the person's files
SETTINGS = ("extra_model_paths.yaml",)  # beside them: where ComfyUI finds the person's other model folders
COMMITS = (".roodini-commit", ".openfill-commit")  # written into an add-on last, when Roodini puts it there
MARKS = (*COMMITS, "VERSION")  # what tells Roodini's own add-ons from the same ones from elsewhere
SCRATCH = ("temp", ".git")  # ComfyUI empties the first at every start, and only its updater uses the second
_VERSION = "comfyui_version.py"
_JUNCTION = 0xA0000003  # stat.IO_REPARSE_TAG_MOUNT_POINT, which only Windows' Python knows


class Waits(Protocol):
    def stop(self) -> None: ...

    def do(self, action: Callable[[], Any], path: str | Path) -> Any: ...


# ---- files and folders -----------------------------------------------------------------------------------------------


def long(path: str | Path) -> str:
    """The way to ``path`` that also works beyond 260 characters: add-ons and models may lie deeper than the engine itself."""
    text = os.path.abspath(path)
    return "\\\\?\\" + text if sys.platform == "win32" and not text.startswith("\\\\") else text


def is_link(path: str | Path) -> bool:
    """A symbolic link or a junction. ``os.path.islink`` does not know junctions."""
    try:
        found = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISLNK(found.st_mode) or getattr(found, "st_reparse_tag", 0) == _JUNCTION


def _entries(folder: str) -> list[os.DirEntry]:
    with os.scandir(folder) as found:
        return list(found)


def _is_folder(path: str | os.DirEntry) -> bool:
    """A real folder, no link to one."""
    if isinstance(path, os.DirEntry):
        return path.is_dir(follow_symlinks=False) and not is_link(path.path)
    return os.path.isdir(path) and not is_link(path)


def files_in(folder: str | Path) -> Iterator[str]:
    """Every file below ``folder``, as a path with "/". A link is one file and is not entered."""
    todo = [(long(folder), "")]
    while todo:
        here, rel = todo.pop()
        for entry in _entries(here):
            if _is_folder(entry):
                todo.append((entry.path, f"{rel}{entry.name}/"))
            else:
                yield rel + entry.name


def _unlink(path: str) -> None:
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass  # somebody was faster
    except PermissionError:
        if is_link(path) or os.stat(path).st_mode & stat.S_IWRITE:
            raise  # not a matter of the read-only mark: somebody holds it
        os.chmod(path, stat.S_IWRITE)  # git marks its files read-only, and Windows does not delete those
        os.unlink(path)


def _rmdir(path: str) -> None:
    try:
        os.rmdir(path)
    except PermissionError:
        if is_link(path) or os.stat(path).st_mode & stat.S_IWRITE:
            raise
        os.chmod(path, stat.S_IWRITE)
        os.rmdir(path)


def delete(path: str | Path, waits: Waits) -> None:
    """Delete a file or a folder that is Roodini's own."""
    path = long(path)
    waits.stop()
    if not os.path.lexists(path):
        return
    if not _is_folder(path):
        waits.do(lambda: _unlink(path), path)
        return
    for left in range(5, 0, -1):
        for entry in waits.do(lambda: _entries(path), path):
            if _is_folder(entry):
                delete(entry.path, waits)
            else:
                waits.stop()
                waits.do(lambda file=entry.path: _unlink(file), entry.path)
        try:
            waits.do(lambda: _rmdir(path), path)
            return
        except OSError as err:  # Windows is not through with a file yet, or a program put a new one in
            if err.errno != errno.ENOTEMPTY or left == 1:
                raise
            time.sleep(0.2)


def delete_add_on(folder: str | Path, waits: Waits) -> None:
    """Delete an add-on that Roodini put there. Its mark goes last: cut off in between, the rest is still known as Roodini's."""
    path = long(folder)
    for entry in waits.do(lambda: _entries(path), path) if _is_folder(path) else ():
        if entry.name not in MARKS:
            delete(entry.path, waits)
    delete(path, waits)


def add_on_changed(folder: str | Path) -> bool:
    """Somebody has written into this add-on since Roodini put it there. What Python makes of it does not count, and neither
    does Roodini's own pack, whose files are as old as the ones they were copied from."""
    path = long(folder)
    marks = [os.stat(mark).st_mtime for name in COMMITS if os.path.isfile(mark := os.path.join(path, name))]
    names = files_in(path) if marks else ()
    return any(_written_after(os.path.join(path, *name.split("/")), min(marks)) for name in names if "__pycache__/" not in name)


def move(src: str | Path, dst: str | Path, waits: Waits) -> None:
    """Rename ``src`` to ``dst``, which must not be there. Windows does not rename a folder in which one file is open; then it
    moves piece by piece, and only that one file is waited for."""
    src, dst = long(src), long(dst)
    waits.stop()
    if os.path.lexists(dst):
        raise FileExistsError(dst)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if _is_folder(src):
        try:
            os.rename(src, dst)
            return
        except PermissionError:
            os.makedirs(dst, exist_ok=True)
        for entry in waits.do(lambda: _entries(src), src):
            move(entry.path, os.path.join(dst, entry.name), waits)
        waits.do(lambda: _rmdir(src), src)
    else:
        waits.do(lambda: os.rename(src, dst), src)


def free_name(folder: Path, name: str) -> Path:
    """``folder/name``, or ``name-2``, ``name-3`` ... when that is taken."""
    path, n = folder / name, 1
    while os.path.lexists(long(path)):
        n += 1
        path = folder / f"{name}-{n}"
    return path


def _drop_empty(path: str) -> None:
    """A folder that holds nothing any more."""
    try:
        os.rmdir(path)
    except OSError:
        pass  # something of the person's is still in it


def _drop_empties(folder: str) -> None:
    """The same for every folder in it, from the inside out."""
    for entry in _entries(folder) if _is_folder(folder) else ():
        if _is_folder(entry):
            _drop_empties(entry.path)
    _drop_empty(folder)


def _same(a: str, b: str) -> bool:
    try:
        return os.path.isfile(a) and os.path.isfile(b) and filecmp.cmp(a, b, shallow=False)
    except OSError:
        return False  # nobody can say, so neither is thrown away


def _written_after(path: str, moment: float) -> bool:
    """Somebody has written into this file since ``moment``, the one in which it came. Unpackers give a file the date it was
    packed with, so one that nobody has touched is older than that."""
    try:
        return os.stat(path).st_mtime > moment + 60
    except OSError:
        return True  # nobody can say


# ---- what came out of the archive ------------------------------------------------------------------------------------


def note_files(comfy: Path) -> int:
    """Remember every file of a freshly unpacked engine, before anything else is put into it. How many there are."""
    note = comfy / FILES_NOTE
    names = sorted(name for name in files_in(comfy) if name != FILES_NOTE)
    part = note.with_name(note.name + ".tmp")
    with open(part, "w", encoding="utf-8") as f:
        f.write("\n".join(names) + "\n")
        f.flush()
        os.fsync(f.fileno())  # a power cut soon afterwards must not leave a list of nothing: whose file would be whose?
    os.replace(part, note)
    return len(names)


def _note_nothing(note: str, moment: float) -> None:
    """A list without a name in it, which only tells when the engine was unpacked."""
    part = Path(note + ".tmp")
    part.touch()
    os.utime(part, (moment, moment))
    os.replace(part, note)


def _note_in(folder: str) -> str:
    return os.path.join(folder, *FILES_NOTE.split("/"))


def noted_files(comfy: Path) -> list[str]:
    """What :func:`note_files` remembered; [] for an engine that an older version put in place."""
    try:
        return [name for name in (comfy / FILES_NOTE).read_text(encoding="utf-8").split("\n") if name]
    except (OSError, ValueError):
        return []


def not_there(comfy: Path, printed: Iterable[str]) -> list[str]:
    """The names an unpacker printed that lead to no file: something took them away again. ``printed`` begins with the
    engine's folder. An unpacker writes a letter the computer's alphabet does not have as another one ("Łuk" as "Luk"), so a
    name does not count when a file with such a letter lies in its folder."""
    there = {f"{comfy.name}/{name}".lower() for name in files_in(comfy)} if comfy.is_dir() else set()
    gone = []
    for name in printed:
        if name.lower() in there or not name.isascii() or "\\" in name:
            continue
        path = long(comfy.parent / name)
        if os.path.lexists(path):  # a folder
            continue
        try:
            unsure = any(not other.isascii() for other in os.listdir(os.path.dirname(path)))
        except OSError:
            unsure = False
        if not unsure:
            gone.append(name)
    return gone


_NOT_NEEDED = {*PERSONS, *SCRATCH, "custom_nodes", ".github", ".ci", "tests", "tests-unit", "script_examples", "notebooks"}


def _needed(name: str) -> bool:
    """The engine does not start without this file, or not with everything."""
    top, _, rest = name.partition("/")
    if top == PYTHON:
        return rest.endswith((".py", ".pyd", ".dll", ".zip", "._pth")) or rest == "python.exe"
    return top == "ComfyUI" and rest.endswith(".py") and rest.split("/")[0] not in _NOT_NEEDED


def gone(comfy: Path) -> list[str]:
    """Files the engine needs that were there when it was unpacked and are not any more. Virus scanners take them also days
    later."""
    noted = [name for name in noted_files(comfy) if _needed(name)]
    there = {name.lower() for name in files_in(comfy)} if noted else set()
    return [name for name in noted if name.lower() not in there]


# ---- an old engine makes place, and what was the person's comes back ---------------------------------------------------


def in_use(comfy: Path) -> bool:
    """The engine runs: Windows does not open a program for writing while it does."""
    python = comfy / PYTHON / "python.exe"
    try:
        if not python.stat().st_mode & stat.S_IWRITE:
            python.chmod(stat.S_IWRITE)
        with open(python, "r+b"):
            return False
    except PermissionError:
        return True
    except OSError:
        return False


def step_aside(comfy: Path, waits: Waits, log: Callable[[str], None], used: bool) -> None:
    """Take an engine away: a half one, or one whose successor is here. It lies in ``kept``, without its Python, until
    :func:`put_back` sorts it. The renaming comes first: a Roodini of 0.52 deletes a folder without a Python completely, so
    the person's files must never lie in such a one, not even when the computer goes off in between.

    ``used``: the engine was at work, so somebody may have changed files that came with it. Then the list of these files
    stays, for its names and its date, the moment in which the engine was unpacked. One from before the list gets an empty
    one, as old as its folder."""
    here, kept = long(comfy), long(comfy.parent / KEPT)
    python, note = os.path.join(here, PYTHON), _note_in(here)

    def others() -> list[os.DirEntry]:
        return [entry for entry in waits.do(lambda: _entries(here), here) if entry.name.lower() != PYTHON]

    if _is_folder(here) and any(not _is_folder(entry) or next(files_in(entry.path), None) for entry in others()):
        if used and not (_is_folder(python) and os.path.isfile(note)):
            if is_link(python):
                delete(python, waits)
            os.makedirs(python, exist_ok=True)
            folder = os.stat(here)
            waits.do(lambda: _note_nothing(note, getattr(folder, "st_birthtime", folder.st_ctime)), note)
        elif not used and _is_folder(python):
            delete(note, waits)
        os.makedirs(kept, exist_ok=True)
        place = free_name(comfy.parent / KEPT, UNSORTED)
        try:
            os.rename(here, long(place))
        except PermissionError:  # somebody has a file in it open: piece by piece, and first what tells that it was used
            if used:
                move(note, _note_in(long(place)), waits)
            for entry in others():
                move(entry.path, os.path.join(long(place), entry.name), waits)
        log(f"the old engine lies in {place} until it is sorted")
    if _is_folder(here):
        delete(python, waits)
        _drop_empties(here)  # one may stay: the black window in which somebody started ComfyUI holds its folder
    for old in [entry.path for entry in (_entries(kept) if _is_folder(kept) else ()) if entry.name.startswith(UNSORTED)]:
        if _is_folder(old):
            _empty_python(old, waits)
            if all(name == FILES_NOTE for name in files_in(old)):
                _drop_list(old, waits)
                _drop_empties(old)  # nothing of the person's was in it


def _empty_python(old: str, waits: Waits) -> None:
    """Only the list stays of an old engine's Python, where there is one."""
    python, note = os.path.join(old, PYTHON), _note_in(old)
    if not _is_folder(python) or not os.path.isfile(note):
        delete(python, waits)
        return
    for entry in waits.do(lambda: _entries(python), python):
        if entry.path != note:
            delete(entry.path, waits)


def put_back(comfy: Path, own_packs: Iterable[str], waits: Waits, log: Callable[[str], None]) -> None:
    """Sort what lies in ``kept`` now that the new engine is there. ``own_packs`` names the add-ons Roodini puts in anew."""
    kept, new = long(comfy.parent / KEPT), long(comfy)
    if not _is_folder(kept) or not (comfy / "ComfyUI").is_dir():
        return
    own, packs = {name.lower() for name in noted_files(comfy)}, {name.lower() for name in own_packs}
    folders = [entry for entry in _entries(kept) if _is_folder(entry)]
    for entry in folders:
        if entry.name.startswith(UNSORTED):
            _sort(entry.path, comfy, own, packs, waits, log)
    # Taking the engine off (engine_removal) leaves the person's folders themselves in "kept", and the settings in "other".
    _bring_back(kept, new, own, waits)
    for entry in folders:
        if entry.name.startswith(SORTED) and not is_link(os.path.join(entry.path, "ComfyUI")):
            _bring_back(os.path.join(entry.path, "ComfyUI"), new, own, waits, SETTINGS)
            _drop_empty(os.path.join(entry.path, "ComfyUI"))
            _drop_empty(entry.path)
    _drop_empty(kept)


def _sort(old: str, comfy: Path, own: set[str], packs: set[str], waits: Waits, log: Callable[[str], None]) -> None:
    """One engine that stepped aside: every file of it goes back, away, or to "other". Then nobody sorts it again."""
    engine, new = _OldEngine(old, long(comfy), own), long(comfy)
    if not is_link(os.path.join(old, "ComfyUI")):  # else it leads to a ComfyUI of the person's own: the link goes to "other" as it is
        _bring_back(os.path.join(old, "ComfyUI"), new, own, waits)
        _sort_add_ons(engine, comfy.parent / KEPT_ADD_ONS, packs, waits, log)
    _weed(engine, old, new, "", waits)
    _drop_empties(old)
    for entry in _entries(old) if _is_folder(old) else ():
        if entry.name != PYTHON:
            place = comfy.parent / KEPT / SORTED
            while os.path.lexists(long(place / entry.name)):
                place = free_name(place.parent, SORTED)
            move(entry.path, place / entry.name, waits)
            log(f"{entry.name} was put into the old engine, or changed in it, by somebody; it lies in {place}")
    _drop_list(old, waits)  # after that nobody could tell any more what was changed
    _drop_empty(old)


class _OldEngine:
    """An engine that stepped aside, and how to tell what in it is the person's."""

    def __init__(self, folder: str, new: str, own: set[str]) -> None:
        names, version = {name.lower() for name in noted_files(Path(folder))}, os.path.join(folder, "ComfyUI", _VERSION)
        self.folder, self.came = folder, names or own  # in small letters: what came with it, else with the new one
        self._used = os.path.isfile(_note_in(folder))
        self._unpacked = os.stat(_note_in(folder)).st_mtime if self._used else 0.0
        self._other_version = os.path.isfile(version) and not _same(version, os.path.join(new, "ComfyUI", _VERSION))

    def changed(self, path: str, new: str, loose: bool) -> bool:
        """Somebody has changed this file, which came with the engine. ``new``: the same one in the new engine. Whatever
        differs from that was changed, unless the two are of different versions: then the date tells. Not for a file in the
        first folder (``loose``): there lie the start files, and people put their own in the place of one."""
        if not self._used or _same(path, new):
            return False
        return (os.path.isfile(new) and (loose or not self._other_version)) or _written_after(path, self._unpacked)


def _drop_list(old: str, waits: Waits) -> None:
    """The list has done its work, and it was all that was left of the old engine's Python."""
    if os.path.lexists(_note_in(old)):
        delete(os.path.dirname(_note_in(old)), waits)


def _bring_back(folder: str, new: str, own: set[str], waits: Waits, names: tuple[str, ...] = (*PERSONS, *SETTINGS)) -> None:
    for name in names:
        _merge(os.path.join(folder, name), os.path.join(new, "ComfyUI", name), f"comfyui/{name}", own, waits)


def _merge(src: str, dst: str, rel: str, own: set[str], waits: Waits) -> None:
    """``src`` to ``dst``, each piece as high up as possible. Where the new engine has something of that name, two folders
    are merged, the same file is not kept twice, and a different one stays where it is, in ``kept``."""
    if not os.path.lexists(src):
        return
    if not os.path.lexists(dst):
        move(src, dst, waits)
    elif is_link(src):
        # The person's models lie behind this link. In its place the new engine has only a folder with the publisher's notes.
        if _is_folder(dst) and all(f"{rel}/{name}".lower() in own for name in files_in(dst)):
            delete(dst, waits)
            move(src, dst, waits)
    elif _is_folder(src) and _is_folder(dst):
        for entry in waits.do(lambda: _entries(src), src):
            _merge(entry.path, os.path.join(dst, entry.name), f"{rel}/{entry.name}", own, waits)
        _drop_empty(src)
    elif _same(src, dst):
        waits.do(lambda: _unlink(src), src)


def _sort_add_ons(engine: _OldEngine, place: Path, packs: set[str], waits: Waits, log: Callable[[str], None]) -> None:
    """Roodini's own add-ons go, they are put in anew. What the archive brings is weeded later. Everybody else's wait in
    ``place``, and so does one of Roodini's that somebody has changed."""
    folder = os.path.join(engine.folder, "ComfyUI", "custom_nodes")
    for entry in waits.do(lambda: _entries(folder), folder) if _is_folder(folder) else ():
        marked = any(os.path.isfile(os.path.join(entry.path, mark)) for mark in MARKS)
        ours = marked and entry.name.lower() in packs and not add_on_changed(entry.path)
        if _is_folder(entry) and (ours or not _entries(entry.path)):
            delete_add_on(entry.path, waits)
        elif f"comfyui/custom_nodes/{entry.name}".lower() not in engine.came and entry.name != "__pycache__":
            put_aside(entry.path, place, waits, log)


def put_aside(add_on: str | Path, place: Path, waits: Waits, log: Callable[[str], None]) -> None:
    """An add-on of somebody else's, or one of Roodini's that somebody has changed, goes to ``place``."""
    name = os.path.basename(add_on)
    to = free_name(place, name)
    move(add_on, to, waits)
    log(f"the add-on {name} was not Roodini's, or somebody had changed it; it lies in {to}")


def _weed(engine: _OldEngine, folder: str, new: str, rel: str, waits: Waits) -> None:
    """Delete from an engine that stepped aside what the archive brings, as long as nobody has changed it, and what Python
    made of it. ``new``: the same folder of the new engine. The file with its version goes last: cut off in between, the next
    call still judges the rest by it."""
    for entry in sorted(waits.do(lambda: _entries(folder), folder), key=lambda e: e.name.lower() in ("comfyui", _VERSION)):
        name = f"{rel}{entry.name}".lower()
        if name == PYTHON or (rel == "comfyui/" and entry.name.lower() in PERSONS):
            continue  # only its list is in the first, and what _merge left in the others is not what the new engine has
        if _is_folder(entry):
            if entry.name == "__pycache__" or name in {f"comfyui/{scratch}" for scratch in SCRATCH}:
                delete(entry.path, waits)
            else:
                _weed(engine, entry.path, os.path.join(new, entry.name), name + "/", waits)
        elif name in engine.came and not engine.changed(entry.path, os.path.join(new, entry.name), loose=not rel):
            waits.do(lambda file=entry.path: _unlink(file), entry.path)
    _drop_empty(folder)
