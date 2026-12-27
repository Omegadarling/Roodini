# SPDX-License-Identifier: Apache-2.0
"""What goes when a model is uninstalled, what stays, and the question before it.

A model needs files that other programs know under the same names: text encoders, a VAE, the decoder of the preview. In a ComfyUI of
the person's own they may lie there since long before Roodini, whose downloads leave a file alone that is there. So with its model goes
only what Roodini has loaded itself. The worker notes that (``note``) in ``loaded-files.json``. Who brought a file that is not noted
nobody can tell: it stays, in Roodini's own engine too, but for those of the setup's parts that have a name only Roodini gives. Where no
question names such a file it is read first, and goes only when it is the listed one (``is_the_listed``). And the person may use what
Roodini has loaded, with a model that is not on the list.

Nothing else goes that lies behind a link inside the models folder: people share their models that way, and other programs use them. A
models folder that is a link itself is named in the question."""

from __future__ import annotations

import os
import stat
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from . import catalog, downloads, engine_removal, local_models, setup_state
from .catalog import ITSELF
from .setup_plan import PART_OF
from .shared_files import read_json, write_json
from .workflow import model_display_name

NOTES = "loaded-files.json"  # in the profile: the files Roodini has loaded itself
LOADED = (".safetensors", ".gguf", ".sft", ".ckpt", ".pt", ".pt2", ".pth", ".bin", ".pkl")  # what ComfyUI takes for a model
ENCODERS = ("cond_stage_model.", "conditioner.", "text_encoder")  # how the tensors of a checkpoint's own text encoders are called
MORE_FOLDERS = "extra_model_paths.yaml"  # beside ComfyUI's main.py: the folders of other programs in which it finds models as well


@dataclass(frozen=True)
class Plan:
    """``goes``: what is deleted, each file under its name in the list (``dest``) with its unfinished half, and with a :func:`look` at it,
    so that no other one is deleted later on. None: it is not here, or only half of it. Empty when nothing of this model may go.
    ``ask`` and ``says``: the question about it. When nothing goes, ``says`` tells why, and there is nothing to ask."""

    goes: dict[str, list | None] = field(default_factory=dict)
    ask: str = ""
    says: str = ""
    away: bool = False  # something of it lies on a drive that is not connected right now


def plan(entry: catalog.ModelEntry, entries: Iterable[catalog.ModelEntry], models_root: Path, base: Path, comfy_dir: str,
         leaving: Iterable[str] = (), coming: Iterable[str] = ()) -> Plan:
    """What uninstalling ``entry`` does now. ``base``: the profile with the notes. ``leaving``: the models whose own removal waits for
    its turn. No file stays for their sake. ``coming``: those whose download does; they count as if they were here."""
    root, entries, leaving = Path(models_root), list(entries), {entry.id, *leaving}
    if gone := next((at for f in entry.files if f.role in ITSELF and (at := _out_of_reach(root, place(root, f)))), None):
        return _away(entry, gone)
    others, coming = [e for e in entries if e.id not in leaving], set(coming)
    here = lambda e: e.id in coming or _lies_here(root, e)  # noqa: E731
    own, noted = _own_engine(root, comfy_dir), _notes(base)
    known = [e for e in entries if e.id in leaving or not _of_gimps_search(e)]
    # It looks at every model here: only when something hangs on it.
    stranger = lru_cache(None)(lambda: _finds_more(root, base) or _stranger(root, known))
    parts = {dest for dest in engine_removal.part_files(entries) if _name(root / dest) not in noted} if own else set()
    parts -= {f.dest for f in entry.files if _common(f)}
    goes, stays = [], []
    for f in entry.files:
        path = place(root, f)
        if any(_same_place(root, f, g) and here(e) for e in others for g in e.files):
            stays.append(f)
        elif not path.is_file():
            if f.role != catalog.PREVIEW_ROLE and _name(path) in noted and (gone := _out_of_reach(root, path)):
                return _away(entry, gone)  # else the rest would go, and later no list offers what Roodini has loaded there
            goes.append(f)
        elif same(path, noted.get(_name(path))):
            (stays if f.role not in ITSELF and _common(f) and stranger() else goes).append(f)
        elif _within(path, root) and catalog.file_installed(root, f) and (f.role in ITSELF or f.dest in parts):
            goes.append(f)
        else:
            stays.append(f)
    kept = next((p for f in stays if f.role in ITSELF and (p := place(root, f)).is_file()), None)
    if kept:  # and what it needs stays with it
        why = f"has changed. It is {kept}" if _within(kept, root) else f"is {os.path.realpath(kept)}, and other programs may use it"
        return Plan(says=(
            f"Roodini does not delete {_title(entry)}. Its file {why}. If nothing else needs it, delete it there yourself."))
    ask = f"{'Delete' if entry.source == 'local' else 'Uninstall'} {_title(entry)}?"
    seen = {f.dest: look(place(root, f)) for f in goes}
    # A models folder that is a link leads to a collection, which other programs may use as well.
    where = "" if own else "your ComfyUI" if _within(root, Path(comfy_dir)) else os.path.realpath(root)
    if not any(seen.values()) and not any(downloads.part_path(place(root, f)).is_file() for f in goes):
        return Plan(says=f"There is nothing of {_title(entry)} that can go right now: another model needs what is left of it.")
    # Those that lie on a drive that is away need this one again when it is back.
    return Plan(seen, ask, _says(entry, others, goes, stays, root, where, here, coming | on_another_drive(others, root, base)))


def _away(entry: catalog.ModelEntry, gone: Path) -> Plan:
    return Plan(away=True, says=(f"Roodini cannot delete {_title(entry)} right now: {gone} cannot be reached. If it leads to another drive, "
                                 "connect that drive, then uninstall the model again."))


def on_another_drive(entries: Iterable[catalog.ModelEntry], models_root: Path, base: Path) -> set[str]:
    """The models that Roodini has loaded to a drive that is not connected right now."""
    root, noted = Path(models_root), _notes(base)
    return {e.id for e in entries if any(downloads.leads_nowhere(p) and _name(p) in noted for p in (place(root, f) for f in e.files if f.role in ITSELF))}


def brought(entry: catalog.ModelEntry, models_root: Path, base: Path, comfy_dir: str) -> bool:
    """Roodini has put this model here itself, so it may take it off without a question. An older version noted nothing: what lies in
    Roodini's own engine without a note is taken for that one's."""
    root, noted = Path(models_root), _notes(base)
    own = _own_engine(root, comfy_dir)
    return all(same(p, noted[_name(p)]) if _name(p) in noted else own and _within(p, root)
               for p in (place(root, f) for f in entry.files if f.role in ITSELF))


def with_the_engine(entries: Iterable[catalog.ModelEntry], comfy_dir: str | Path, base: Path) -> set[str]:
    """The models' files that go when Roodini's own engine is taken off this computer: those of the setup's parts, without what another
    model there needs (engine_removal.part_files), and without what may be the person's although it has such a name: a file that is not
    the one Roodini has noted, or lists; and a helper with a commonly known name that is not noted. An engine that stands aside because it
    is being replaced (engine_folder.step_aside) goes as well: its files are noted under the place they came from."""
    entries, root, noted = list(entries), catalog.default_models_root(str(comfy_dir)), _notes(base)
    engines = _engines(comfy_dir)
    out = set.intersection(*(engine_removal.part_files(entries, engine) for engine in engines))
    for models in map(catalog.default_models_root, engines):
        for f in (f for e in entries if e.id in PART_OF for f in e.files):
            path, name = place(models, f), _name(place(root, f))
            listed = catalog.file_installed(models, f) and (f.role in ITSELF or not _common(f))
            if path.is_file() and not (same(path, noted[name]) if name in noted else listed):
                out.discard(f.dest)
    return out


def left_overs(entries: Iterable[catalog.ModelEntry], models_root: Path, base: Path, comfy_dir: str) -> set[str]:
    """The models that are gone themselves, while files that Roodini has loaded for them are still here, up to 9 GB, or half of one:
    somebody has deleted the large file by hand. Nothing else would name them."""
    root, entries, noted, ours = Path(models_root), list(entries), _notes(base), {}
    out = set()
    for e in entries:
        helpers = [f for f in e.files if f.role not in (*ITSELF, catalog.PREVIEW_ROLE)]
        for f in helpers:
            if f.dest not in ours:  # None: it is not here
                ours[f.dest] = same(p, noted.get(_name(p))) if (p := place(root, f)).is_file() else None
        said = [ours[f.dest] for f in helpers]  # all of them: clip_l alone may be what is left of another model
        half = {f.dest for f in helpers if downloads.part_path(place(root, f)).is_file()}
        if (half or (any(said) and None not in said)) and not _lies_here(root, e):
            goes = plan(e, entries, root, base, comfy_dir).goes
            if any(goes.get(f.dest) or f.dest in half & goes.keys() for f in helpers):
                out.add(e.id)
    return out


def not_the_listed(entries: Iterable[catalog.ModelEntry], comfy_dir: str | Path, base: Path, parts: Iterable[str],
                   cancel: downloads.CancelFn | None = None, reading: downloads.CheckFn | None = None) -> set[str]:
    """Of ``parts`` (:func:`with_the_engine`) those that are the person's after all: nobody has noted them, and what is in them is not
    what the list names, or cannot be read. Somebody may have copied a file of the same name and size there, such as a model trained
    further. Whoever deletes without a question about each file asks this first. It reads such files whole, up to 13 GB; only an engine
    from before 0.54.2 has any. ``reading(bytes read, bytes in all)``."""
    root, noted, parts = catalog.default_models_root(str(comfy_dir)), _notes(base), set(parts)
    files = {f.dest: f for e in entries if e.id in PART_OF for f in e.files if f.dest in parts and _name(place(root, f)) not in noted}
    found = [(f, path) for engine in _engines(comfy_dir) for f in files.values()
             if (path := place(catalog.default_models_root(engine), f)).is_file()]
    total, before, out = sum(setup_state.size_of(path) for _f, path in found), 0, set()
    for f, path in found:
        try:
            listed = is_the_listed(path, f, cancel, lambda done, _all, before=before: reading and reading(before + done, total))
        except OSError:
            listed = False
        if not listed:
            out.add(f.dest)
        before += setup_state.size_of(path)
    return out


def is_the_listed(path: Path, spec: catalog.FileSpec, cancel: downloads.CancelFn | None = None,
                  reading: downloads.CheckFn | None = None) -> bool:
    """What is in this file is what the list names. Reads all of it; raises OSError."""
    return spec.sha256 is not None and downloads._sha256_of(path, cancel, reading) == spec.sha256


def _engines(comfy_dir: str | Path) -> list[Path]:
    """Roodini's engine, and what stands aside while it is replaced (engine_folder.step_aside)."""
    return [Path(comfy_dir), *(Path(comfy_dir).parent / engine_removal.KEPT).glob("engine*")]


def place(root: Path, spec: catalog.FileSpec) -> Path:
    """Where a file of a catalog entry lies. A folder in there may lead to another drive: a download goes through it."""
    return Path(root).joinpath(*catalog.slashes(spec.dest).split("/"))


def _out_of_reach(root: Path, path: Path) -> Path | None:
    """What on the way to ``path`` leads nowhere right now, None when nothing does: most likely a drive that is not connected."""
    return downloads.leads_nowhere(path) or (None if root.is_dir() else root)


def _common(spec: catalog.FileSpec) -> bool:
    """Other programs know the file under this name too. Else it is one that only Roodini gives, such as RORem-clip-g.safetensors."""
    return spec.url.endswith("/" + spec.filename)


def _of_gimps_search(entry: catalog.ModelEntry) -> bool:
    """Roodini in GIMP has found it on the internet, and put it into a folder of its own (catalog.live_folder). PhotoCraft takes it for a
    file of the person's own, and does not know with which text encoder it runs."""
    return entry.source == local_models.SOURCE and entry.files[0].loader_name.startswith(("hf-", "civitai-"))


def _lies_here(root: Path, entry: catalog.ModelEntry) -> bool:
    """The model itself is here, or half of it: it needs its helpers, now or when the rest has come. Behind a link that leads nowhere
    right now it may be."""
    return any(p.is_file() or downloads.part_path(p).is_file() or downloads.leads_nowhere(p)
               for p in (place(root, f) for f in entry.files if f.role in ITSELF))


def _finds_more(root: Path, base: Path) -> bool:
    """This ComfyUI finds models in the folders of other programs as well. Nobody looks into those here, and one of them may need a
    helper that lies in this one."""
    options = read_json(Path(base) / "config.json").get("extra_server_args")
    return os.path.lexists(root.parent / MORE_FOLDERS) or "--extra-model" in str(options)


def _stranger(root: Path, entries: list) -> bool:
    """A diffusion model lies here that is not on the list, such as FLUX.1 dev. Those come without their helpers; a checkpoint has them, but
    for a few such as Stable Diffusion 3.5. ComfyUI follows links in these folders, so this does too. Behind one that leads nowhere right
    now there may be such a model."""
    known, seen = {_name(place(root, f)) for e in entries for f in e.files if f.role in ITSELF}, set()
    for top in (root / "unet", root / "diffusion_models", root / "checkpoints"):
        whole = top.name == "checkpoints"
        if os.path.lexists(top) and not top.exists():
            return True
        for here, folders, files in os.walk(top, followlinks=True):
            if _name(here) in seen:
                folders.clear()
                continue
            seen.add(_name(here))
            if any(not os.path.exists(path := os.path.join(here, name)) and _name(path) not in known for name in (*folders, *files)):
                return True
            if any(f.lower().endswith(LOADED) and not f.startswith(".") and _name(path := os.path.join(here, f)) not in known
                   and not (whole and _has_encoders(path, *(look(Path(path)) or (0, 0)))) for f in files):
                return True
    return False


@lru_cache(maxsize=4096)
def _has_encoders(path: str, _size: int, _written: float) -> bool:
    """A checkpoint brings its text encoders along. The header of the file says so; one without a header is of the old kind, which always
    does, or nothing that ComfyUI can load. Read once: ``_size`` and ``_written`` tell a new file under the same name."""
    try:
        names = local_models.safetensors_shapes(Path(path))
    except (OSError, ValueError, RecursionError):
        return True
    return not names or any(name.startswith(ENCODERS) for name in names)


def _own_engine(root: Path, comfy_dir: str) -> bool:
    """The models lie in the engine that Roodini has put in place. A models folder that is a link leads to a collection of the person's,
    and an engine's folder that is one to a ComfyUI of the person's, unless Roodini's engine was moved there with its list of files."""
    folder = Path(comfy_dir)
    here = not engine_removal.is_link(folder) or (folder / engine_removal.FILES_NOTE).is_file()
    return engine_removal.ours(folder) and here and _within(root, folder)


def _within(path: Path, folder: Path) -> bool:
    """``path`` really lies in ``folder``, and no link leads there."""
    return _name(path).startswith(os.path.join(_name(folder), ""))


def _same_place(root: Path, one: catalog.FileSpec, other: catalog.FileSpec) -> bool:
    return one.filename.casefold() == other.filename.casefold() and _name(place(root, one)) == _name(place(root, other))


# ---- who loaded a file -----------------------------------------------------------------------------------------------------------


def _name(path: str | Path) -> str:
    """One name for a file, whichever drive letter or link leads to it."""
    return os.path.normcase(os.path.realpath(path))


def _notes(base: Path) -> dict[str, list]:
    said = read_json(Path(base) / NOTES).get("files")
    return said if isinstance(said, dict) else {}


def look(path: Path) -> list | None:
    """What tells a file from another one under its name. None: there is no file."""
    try:
        now = path.stat()
    except OSError:
        return None
    return [now.st_size, now.st_mtime] if stat.S_ISREG(now.st_mode) else None


def same(path: Path, seen: list | None) -> bool:
    """``path`` is still the file that :func:`look` saw: nobody has put another one in its place, or written to it, since."""
    try:
        (size, written), (then, before) = look(path), seen
        return size == then and abs(written - before) <= 2  # some drives keep only every second one
    except (TypeError, ValueError):
        return False


def loaded(base: Path, path: Path) -> bool:
    """Roodini has loaded this very file."""
    return same(path, _notes(base).get(_name(path)))


def note(base: Path, path: Path) -> None:
    """Roodini has just loaded this file. Only the worker writes the notes. Raises OSError."""
    file, noted = Path(base) / NOTES, _notes(base)
    if not noted and file.exists():
        file.read_bytes()  # another program holds it? Then this one note is lost, and not all the others
        noted = _notes(base)
    write_json(file, {"files": {**noted, _name(path): look(path)}})


def forget(base: Path, paths: Iterable[Path]) -> None:
    """These files are gone. Raises OSError."""
    gone, noted = {_name(path) for path in paths}, _notes(base)
    if gone & noted.keys():
        write_json(Path(base) / NOTES, {"files": {k: v for k, v in noted.items() if k not in gone}})


# ---- the question ----------------------------------------------------------------------------------------------------------------


def _title(entry: catalog.ModelEntry) -> str:
    return _shown(entry.files[0]) if entry.source == "local" else model_display_name(entry.name)


def _shown(spec: catalog.FileSpec) -> str:
    """A file of the person's own with its folder below ComfyUI's: two of them can have the same name."""
    return spec.filename if spec.url else spec.loader_name


def _says(entry: catalog.ModelEntry, others: list, goes: list, stays: list, root: Path, where: str, here: Callable[[catalog.ModelEntry], bool],
          coming: set[str]) -> str:
    whole = [f for f in goes if place(root, f).is_file()]
    halves = [p for f in goes if (p := downloads.part_path(place(root, f))).is_file()]
    names = [_shown(f) for f in whole if f.role != catalog.PREVIEW_ROLE]  # 5 MB for the preview are not worth a name
    names += ["an unfinished download"] * bool(halves)
    size, it = sum(map(setup_state.size_of, [*(place(root, f) for f in whole), *halves])), "them" if len(names) > 1 else "it"
    first = f"This deletes {_and(names)}" if names else "This deletes what is left of it"
    first += f" ({catalog.human_size(size)})" if names and size else ""
    first += f" from {where}" if where else ""
    first += f", where other programs may use {it} too." if where not in ("", "your ComfyUI") else "."
    if entry.source == "local":
        first = f"It is your own file, and Roodini cannot get it back. {first}"
    else:
        first += f" You can download {it} again later."
    lines = [first]
    if lost := [model_display_name(e.name) for e in others if _only_with(entry, e, others, root, coming)]:
        if len(lost) > 3:
            lost = [*lost[:2], f"{len(lost) - 2} other models"]
        lines.append(f"{_and(lost)} {'needs' if len(lost) == 1 else 'need'} this model, and will not work without it.")
    for helper in (e for e in others if e.id in entry.requires_models and not e.runnable
                   and catalog.removable(e, catalog.install_status(e, root, None))):
        if not any(helper.id in e.requires_models and here(e) for e in others):
            lines.append(f"Its helper file, {model_display_name(helper.name)} ({catalog.human_size(helper.total_size)}), stays in the list. "
                         "No other model here needs it, so you can uninstall it next.")
    if left := [f for f in stays if f.role != catalog.PREVIEW_ROLE and place(root, f).is_file()]:
        size, one = catalog.human_size(sum(setup_state.size_of(place(root, f)) for f in left)), len(left) == 1
        lines.append(f"{_and([_shown(f) for f in left])} ({size}) {'stays' if one else 'stay'}, "
                     f"because other models or programs may use {'it' if one else 'them'}.")
    return "\n\n".join(lines)


def _only_with(entry: catalog.ModelEntry, other: catalog.ModelEntry, others: list, root: Path, coming: set[str]) -> bool:
    """``other`` is here or on its way, and runs with ``entry`` beside it, but with no other model that is."""
    return any(entry.id in [e.id for e in catalog.stand_ins(other, dep, [*others, entry])]
               and catalog.installed_stand_in(other, dep, others, root) is None
               and not any(e.id in coming for e in catalog.stand_ins(other, dep, others)) for dep in other.requires_models
               ) and (other.id in coming or catalog.install_status(other, root, None).installed)


def _and(names: list[str]) -> str:
    return " and ".join([", ".join(names[:-1]), names[-1]]) if len(names) > 1 else names[0]
