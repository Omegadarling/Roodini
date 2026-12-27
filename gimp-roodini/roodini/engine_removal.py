# SPDX-License-Identifier: Apache-2.0
"""Taking Roodini's own engine off this computer again, and nothing else. The setup and the uninstaller use it.

Only an engine that Roodini put in place is ever touched (``ours``). Deleted are the engine and Roodini's own parts. Everything else in
its folder belongs to the person: other models, what lies in ``user``, ``input`` and ``output``, add-ons of somebody else. That goes to
``kept`` and ``kept-add-ons`` beside the engine first, where a later setup finds it. Which files came with the engine is noted when it is
unpacked; for one of an older version, without that note, it is known by the names. Whatever has a name that is not known is kept: a
file too much in ``kept`` harms nobody.

A link is never followed. People keep their models on another drive and link the folder: then only the link goes, and every file behind
it stays, Roodini's parts too, because nobody can tell there who brought them."""

from __future__ import annotations

import errno
import os
import re
import stat
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from . import catalog, comfy_setup, downloads, legacy
from .config import ENGINE_FOLDER, ENGINE_STATE_FILE, UNPACK_MARKERS, engine_state
from .engine_files import OWNED
from .setup_plan import PART_OF
from .shared_files import hold

LOCK = ".roodini.lock"  # whoever changes the engine holds it: Roodini for GIMP may use the same one
KEPT, KEPT_ADD_ONS = "kept", "kept-add-ons"
HERS = ("models", "user", "input", "output")
FILES_NOTE = "python_embeded/roodini-engine-files.txt"  # written when an engine was unpacked: every file that came with it
COMMITS = (downloads.NODE_MARKER, *downloads.LEGACY_NODE_MARKERS)  # written into an add-on last, when Roodini puts it there
MARKS = (*COMMITS, catalog.BUNDLED_VERSION_FILE)  # they tell Roodini's add-ons from the same ones from elsewhere
OUR_ADD_ONS = ("comfyui-inpaint-nodes", *catalog.BUNDLED_NODES, *catalog.LEGACY_BUNDLED_NODES)
# What the archive and ComfyUI themselves put into those places.
SHIPPED_ADD_ONS = ("websocket_image_save.py", "example_node.py.example", "__pycache__")
SHIPPED = ("ComfyUI", "python_embeded", "update", "advanced", "README_VERY_IMPORTANT.txt")
START = re.compile(r"(advanced/)?run_(cpu|(nvidia|amd|intel)_gpu(_fast(_fp16_accumulation)?|_disable_api_nodes)?)\.bat$")
SCRATCH = ("temp", ".git", "custom_nodes", *HERS)  # in ComfyUI's folder: emptied at every start, only for its updater, or looked at by itself
# ComfyUI's own folder, from its version 0.3 to 0.45, in small letters. Anything else there is the person's.
APP = {
    *SCRATCH, ".ci", ".github", "__pycache__", "alembic_db", "api_server", "app", "blueprints", "comfy", "comfy_api", "comfy_api_nodes", "comfy_config",
    "comfy_execution", "comfy_extras", "middleware", "model_filemanager", "notebooks", "script_examples", "tests", "tests-unit", "utils", "web",
    ".coderabbit.yaml", ".comfy_environment", ".gitattributes", ".gitignore", ".pylintrc", ".spectral.yaml", "agent_requirements.txt", "agents.md",
    "alembic.ini", "codeowners", "comfyui_screenshot.png", "comfyui_version.py", "contributing.md", "cuda_malloc.py", "default_workflow.json",
    "execution.py", "extra_model_paths.yaml.example", "fix_torch.py", "folder_paths.py", "hook_breaker_ac10a0.py", "latent_preview.py", "license",
    "main.py", "manager_requirements.txt", "new_updater.py", "node_helpers.py", "nodes.py", "openapi.yaml", "protocol.py", "pyproject.toml", "pytest.ini",
    "quantization.md", "readme.md", "requirements.txt", "ruff.toml", "security.md", "server.py"}
LOG = re.compile(r"comfyui.*\.log(\.\w+)?$")
CONFIGS = "|".join(("anything_v3", "v1-inference(_clip_skip_2)?(_fp16)?", "v1-inpainting-inference", "v2-inference(-v)?(_fp32)?", "v2-inpainting-inference"))
# The last are the small pictures while it computes.
SHIPPED_MODELS = re.compile(rf"(^|/)put_\w+_here$|^configs/({CONFIGS})\.yaml$|^vae_approx/tae(sd|sdxl|sd3|f1)_(en|de)coder\.safetensors$")
CHANGED = 60.0  # seconds: an older archive is packed within them, so what was written later than its first page was changed by somebody
Say = Callable[[int, int], None]


class Busy(OSError):
    """Another program holds the engine or one of its files. Nothing is lost: the same call goes on where this one stopped."""


@dataclass(frozen=True)
class Removed:
    freed: int = 0  # bytes
    kept: str = ""  # the folder with what was not Roodini's, "" when there was nothing


def ours(comfy_dir: str | Path) -> bool:
    """Roodini put this engine in place: it says so beside it or in it, or it lies where Roodini (and OpenFill before it) puts one."""
    folder = Path(comfy_dir)
    if folder.name != ENGINE_FOLDER:
        return False
    if engine_state(folder.parent).get("folder") == folder.name or (folder / FILES_NOTE).is_file():
        return True
    here = os.path.normcase(os.path.abspath(folder.parent))
    return any(os.path.normcase(os.path.abspath(p)) == here for p in legacy.managed_engine_dirs())


def part_files(entries: Iterable, comfy_dir: str | Path | None = None) -> set[str]:
    """The files of every part the setup can fetch, relative to the models folder. A file that another model in ``comfy_dir`` needs as
    well belongs to that one: it is kept with it."""
    entries = list(entries)
    out = {f.dest.replace("\\", "/") for e in entries if e.id in PART_OF for f in e.files}
    if comfy_dir is not None:
        root = catalog.default_models_root(comfy_dir)
        for e in entries:
            if e.id not in PART_OF and catalog.install_status(e, root, None).installed:
                out -= {f.dest.replace("\\", "/") for f in e.files}
    return out


def begin(install_dir: str | Path) -> None:
    """For whoever has something to do before :func:`take_off`, such as reading its files for minutes: from here on it is no engine any
    more. No job starts it, and when this one is cut off, the next start goes on (:func:`begun`). Nothing happens while another Roodini
    works there."""
    lock = hold(Path(install_dir) / LOCK, 0.5) if Path(install_dir).is_dir() else None
    if lock is not None:
        try:
            quietly(lambda: comfy_setup.set_engine(install_dir, folder=ENGINE_FOLDER, step="loading", off=time.time()))
        finally:
            lock.close()


def begun(install_dir: str | Path) -> float:
    """When somebody last worked at taking this engine off, 0 when nobody did or it is over. A computer can be switched off in between.
    Whoever puts an engine there afterwards writes the file anew: then it is over, too."""
    said = engine_state(install_dir)
    off, changed = said.get("off"), said.get("changed")
    fresh = isinstance(off, (int, float)) and isinstance(changed, (int, float)) and abs(changed - off) < 2
    return float(off) if fresh and said.get("step") == "loading" else 0.0


def take_off(install_dir: str | Path, parts: Iterable[str], say: Say = lambda _done, _total: None, wait: float = 30.0, going_on: bool = False) -> Removed | None:
    """Delete the engine in ``install_dir`` with Roodini's ``parts`` (:func:`part_files`), and keep what is the person's. The engine must
    not run any more. ``say(files gone, files in all)``. Raises :class:`Busy` when a file stays held for ``wait`` seconds; whatever is
    cut off, the next call goes on. ``going_on``: nobody asks for it right now, it was cut off (:func:`begun`). Then None, and nothing is
    touched, when somebody has put another engine there since."""
    install_dir = Path(install_dir)
    if not ours(install_dir / ENGINE_FOLDER):
        raise ValueError(f"{install_dir / ENGINE_FOLDER} is not an engine of Roodini's")
    lock = hold(install_dir / LOCK, min(wait, 5.0)) if install_dir.is_dir() else None
    if lock is None and install_dir.is_dir():
        raise Busy(f"another Roodini works on {install_dir}")
    deep = Path(_long(install_dir))
    comfy, elsewhere = deep / ENGINE_FOLDER, ""
    try:
        if going_on and not begun(install_dir):
            return None
        if is_link(comfy):  # the person moved it to another drive: what lies there is not taken apart
            elsewhere = os.path.realpath(install_dir / ENGINE_FOLDER)
        end = time.monotonic() + wait
        if os.path.lexists(comfy):
            # From here on it is no engine any more (config.comfy_layout), and a setup that comes later begins at the beginning.
            note = lambda: comfy_setup.set_engine(install_dir, folder=ENGINE_FOLDER, step="loading", off=time.time())  # noqa: E731
            try:
                patiently(note, install_dir / ENGINE_STATE_FILE, end)
            except OSError as err:
                if elsewhere or not (err.errno == errno.ENOSPC or getattr(err, "winerror", None) in (39, 112)):
                    raise
                _make_room(comfy, end)  # who takes the AI off because the drive is full gets that far, too
                patiently(note, install_dir / ENGINE_STATE_FILE, end)
        # One that was being replaced when the computer went off lies in "kept", with everything but its Python.
        engines = [comfy, *(p for p in _entries(deep / KEPT) if p.name.startswith("engine") and p.is_dir() and not is_link(p))]
        wanted = {p.casefold() for p in parts}
        for engine in engines if not elsewhere else engines[1:]:
            for path, where in list(hers(engine, wanted, _noted(engine))):
                _move(path, deep / where, end)
        doomed = [p for p in (*engines, deep / ".download") if os.path.lexists(p)]
        files = [f for folder in doomed for f in walk(folder)]
        files.sort(key=_tells)  # cut off in between, the rest is still known for what it is
        freed = 0
        for i, path in enumerate(files):
            freed += _delete(path, end)
            if i % 200 == 0:
                say(i, len(files))
        for folder in doomed:
            _delete_folders(folder, end)
        for path in (install_dir / name for name in (*UNPACK_MARKERS, ENGINE_STATE_FILE)):
            patiently(lambda path=path: os.unlink(path), path, end)  # the state last: it is what tells the next call that this one was cut off
        say(len(files), len(files))
    finally:
        if lock is not None:
            lock.close()
    kept = [install_dir / name for name in (KEPT, KEPT_ADD_ONS) if next(walk(deep / name), None) is not None]
    quietly((install_dir / LOCK).unlink)
    for name in (KEPT, KEPT_ADD_ONS):
        if install_dir / name not in kept:
            quietly(lambda name=name: _delete_folders(deep / name, 0))
    if not kept:  # and the folder made for it, as long as nothing else lies there
        for folder in (install_dir, install_dir.parent):
            if folder == install_dir or re.fullmatch(r"roodini(-\d)?", folder.name.lower()):  # computer.own_folder
                quietly(folder.rmdir)
    return Removed(freed, elsewhere or (str(kept[0] if len(kept) == 1 else install_dir) if kept else ""))


# ---- what is hers ----------------------------------------------------------------------------------------------------------------


def hers(engine: Path, parts: set[str], came: set[str]) -> Iterator[tuple[Path, str]]:
    """(what the person put into this engine or changed in it, where it is kept beside it). ``came``: what came with it (:func:`_noted`),
    empty where nobody has noted that. ``parts`` in small letters, as Windows compares them."""
    app = engine / "ComfyUI"
    linked = is_link(app)  # it leads to a ComfyUI somewhere else, and nothing in that one is touched
    since = _written(engine / FILES_NOTE) + 2 if came else _written(engine / "README_VERY_IMPORTANT.txt") + CHANGED
    changed = lambda path: _written(path) > since  # noqa: E731 - what came with it is as old as the archive
    for name in HERS:
        folder = app / name
        for path in walk(folder) if not linked and not is_link(folder) else ():
            rel = path.relative_to(folder).as_posix()
            if name == "models" and rel.removesuffix(".part").casefold() in parts:
                continue
            if f"comfyui/{name}/{rel}".casefold() in came or (name, rel) == ("input", "example.png"):
                if changed(path):  # she has drawn into it
                    yield path, f"{KEPT}/{name}/{rel}"
            elif not _made_by_itself(name, rel):
                yield path, f"{KEPT}/{name}/{rel}"
    for add_on in _entries(app / "custom_nodes") if not linked and not is_link(app / "custom_nodes") else ():
        shipped = f"comfyui/custom_nodes/{add_on.name}".casefold() in came or add_on.name in SHIPPED_ADD_ONS
        if not _came_with_us(add_on) and (not shipped or (add_on.is_file() and changed(add_on))):
            yield add_on, f"{KEPT_ADD_ONS}/{add_on.name}"
    if came:  # then whatever else did not come with it is hers
        for top in _entries(engine):
            if top.name in ("python_embeded", "update"):  # nobody keeps anything in there
                continue
            for path in walk(top):
                rel = path.relative_to(engine).as_posix()
                inside = rel.split("/")
                scratch = "__pycache__" in inside or (len(inside) > 1 and inside[0] == "ComfyUI" and (inside[1] in SCRATCH or LOG.match(inside[1])))
                # People change the start files.
                if not scratch and (rel.casefold() not in came or ((len(inside) == 1 or START.match(rel)) and changed(path))):
                    yield path, f"{KEPT}/other/{rel}"
        return
    for thing in _entries(app) if not linked else ():
        if thing.name.lower() not in APP and not LOG.match(thing.name):
            yield thing, f"{KEPT}/other/ComfyUI/{thing.name}"
    for thing in (*_entries(engine), *(_entries(engine / "advanced") if not is_link(engine / "advanced") else ())):
        rel = thing.relative_to(engine).as_posix()
        if changed(thing) if START.match(rel) else rel not in SHIPPED:
            yield thing, f"{KEPT}/other/{rel}"


def _came_with_us(add_on: Path) -> bool:
    """One of Roodini's own add-ons, as Roodini put it there. The person may have the same one from elsewhere, or have changed it since:
    then it is hers. (Roodini's own pack keeps the dates of the files it was copied from; nobody can tell there.)"""
    if add_on.name not in OUR_ADD_ONS or is_link(add_on) or not any((add_on / mark).is_file() for mark in MARKS):
        return False
    marks = [_written(add_on / mark) for mark in COMMITS if (add_on / mark).is_file()]
    return not marks or all(_written(path) <= min(marks) + 2 for path in walk(add_on) if "__pycache__" not in path.parts)


def _make_room(comfy: Path, end: float) -> None:
    """On a drive that is full to the last byte there is no room for a note either. The largest file of the engine's Python goes first:
    nobody keeps anything of their own in there."""
    files = [p for p in walk(comfy / "python_embeded") if not _tells(p) and not is_link(p)]
    if files:
        _delete(max(files, key=lambda p: p.stat().st_size), end)


def _written(path: Path) -> float:
    """When a file was written last. One that came with the engine is older than the note about it, unless the person changed it."""
    try:
        return os.lstat(path).st_mtime
    except OSError:
        return float("inf") if path.name == FILES_NOTE.rpartition("/")[2] else 0.0  # nobody can say what was changed


def _noted(comfy: Path) -> set[str]:
    """Every file that came with this engine, in small letters; empty for one of an older version."""
    try:
        return {line.strip().casefold() for line in (comfy / FILES_NOTE).read_text(encoding="utf-8").split("\n") if line.strip()}
    except (OSError, ValueError):
        return set()


def _made_by_itself(place: str, rel: str) -> bool:
    """The archive's own files in her places, what ComfyUI writes there by itself, and what Roodini sent there for a job."""
    name = rel.rsplit("/", 1)[-1]
    if "__pycache__" in rel.split("/"):
        return True
    if place == "models":
        return SHIPPED_MODELS.search(rel) is not None
    if place == "user":
        return "/" not in rel and (name == "used_headlessly" or (name.startswith("comfyui") and (".db" in name or ".log" in name)))
    return rel.split("/")[0] in OWNED or name.startswith("_output_images_will_be_put_here")


def _tells(path: Path) -> bool:
    """What says that the rest is Roodini's goes last."""
    return path.name in (*MARKS, FILES_NOTE.rpartition("/")[2], "README_VERY_IMPORTANT.txt")  # the last: when an older one was packed


# ---- files ---------------------------------------------------------------------------------------------------------------------------


def is_link(path: str | Path) -> bool:
    """A symbolic link, or a junction, which Python calls a folder up to 3.12."""
    try:
        said = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISLNK(said.st_mode) or getattr(said, "st_reparse_tag", 0) == 0xA0000003  # IO_REPARSE_TAG_MOUNT_POINT


def _entries(folder: Path) -> list[Path]:
    try:
        return sorted(folder.iterdir())
    except OSError:
        return []


def walk(folder: Path) -> Iterator[Path]:
    """Every file below ``folder``, or ``folder`` itself when it is one; a link counts as a file, and nothing behind it is touched."""
    if folder.is_dir() and not is_link(folder):
        for path in _entries(folder):
            yield from walk(path)
    elif os.path.lexists(folder):
        yield folder


def patiently(do: Callable[[], None], path: Path, end: float) -> None:
    """A virus scanner or a program that ends just now holds a file for a moment. Its folder is not empty until it lets go, although the
    file was deleted; neither is one into which somebody writes meanwhile."""
    while True:
        try:
            do()
            return
        except FileNotFoundError:
            return
        except OSError as err:
            if not isinstance(err, PermissionError) and err.errno not in (errno.ENOTEMPTY, errno.EEXIST, errno.EBUSY):
                raise
            if os.name == "nt":
                quietly(lambda: os.chmod(path, stat.S_IWRITE))  # read-only files are no reason
            if time.monotonic() >= end:
                raise Busy(f"another program holds {path}") from err
            time.sleep(0.1)


def _delete(path: Path, end: float) -> int:
    """Delete a file, or a link itself. Returns the bytes that are free now."""
    link = is_link(path)
    try:
        size = 0 if link else path.stat().st_size
    except OSError:
        size = 0
    patiently((lambda: os.rmdir(path)) if link and path.is_dir() and os.name == "nt" else (lambda: os.unlink(path)), path, end)
    return size


def _delete_folders(folder: Path, end: float) -> None:
    """The folders that are empty now, from the inside out."""
    if not folder.is_dir() or is_link(folder):
        return
    for path in _entries(folder):
        if path.is_dir():
            _delete_folders(path, end)
    patiently(lambda: os.rmdir(folder), folder, end)


def _move(path: Path, to: Path, end: float) -> None:
    """Move within the drive. What was kept earlier under the same name stays: the later one gets a number."""
    n, spot = 1, to
    while os.path.lexists(spot):
        n += 1
        spot = to.with_name(f"{to.stem} ({n}){to.suffix}")
    spot.parent.mkdir(parents=True, exist_ok=True)
    patiently(lambda: os.replace(path, spot), path, end)
    if os.path.lexists(path) and not os.path.lexists(spot):  # whatever stays behind is deleted next
        raise Busy(f"{path} could not be put aside")


def _long(path: Path) -> str:
    """Windows' own spelling, with which paths may be of any length: somebody's own files may lie deeper than the engine's."""
    text = os.path.abspath(path)
    return "\\\\?\\" + text if os.name == "nt" and not text.startswith("\\\\") else text


def quietly(do: Callable[[], object]) -> None:
    try:
        do()
    except OSError:
        pass
