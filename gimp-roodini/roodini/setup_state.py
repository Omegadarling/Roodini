# SPDX-License-Identifier: Apache-2.0
"""What the person wants set up, and where each part of it stands.

Only the wish is stored (``Wish``, ``setup.json``). Where each part stands is worked out at every look from the files on
the drive, the queue and the worker's last word (``standing``), so there is nothing that could be remembered wrongly.

One window at a time shows the setup: it holds ``setup-host.lock`` (``Host``), and only it writes the wish, queues parts
and wakes the worker (``Looks``). The worker (supervisor.py) is told apart by ``tasks.lock``. Both locks are the operating
system's, so a process that is killed frees them. No Tk, no network here.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import IO, Any

from . import catalog, downloads
from .config import ENGINE_FOLDER, UNPACK_MARKERS, comfy_layout, engine_state
from .shared_files import drop, held, hold, move, read_json, write_json

ENGINE = "engine"  # the key of the AI engine; every other key is a catalog id
SMALL = "lama-big"  # the one model that also works without a graphics card
WISH_FILE = "setup.json"
HOST_LOCK, HOST_WANTED = "setup-host.lock", "setup-host.want"
WORKER_LOCK = "tasks.lock"
ENGINE_LOCK = ".roodini.lock"  # in the folder of Roodini's own engine: held while it is set up
STATUS_FILE = "tasks-status.json"
QUIT = "quit"  # in the tasks folder: the worker puts its task back and ends (send_worker_home)
QUIET_FOR = 120.0  # seconds after which such a note is a leftover
RUNNING = ".running.json"  # the end of a task file's name while the worker is at it
PUT_ASIDE = ".aside"  # behind a task file's name while a worker that knows no locks is sent home
IF_MISSING = "if_missing"  # in a task: a look found its part missing, so there is nothing to do when it is there by then
WITHOUT_CARD = ("nocard", "oldcard")  # the engine runs on the processor for good; a "driver" is only a matter of time
# False: downloads for the setup rest while no window of Roodini is open. True: they go on with everything closed; then two
# sentences of the setup have to change as well (setup_words: "still" and ONCE["closed"]).
WORK_WITHOUT_WINDOW = False


@dataclass
class Wish:
    """``<profile>/roodini/setup.json``: what was asked for. Written whole, by the window that shows the setup, at a press."""

    version: int = 1
    made: float = 0.0  # the press on "Set it up"; 0: nobody was asked yet
    way: str = "here"  # here, theirs (a ComfyUI of the person's own), computer, paid, none
    engine_dir: str = ""  # Roodini's own engine goes here; "" with every other way
    build: str = ""  # nvidia, cu126, amd, intel, cpu: only a word, addresses come from the shipped comfy_setup.json
    fresh: str = ""  # names one press of Repair: the engine is wanted once more although one works
    cpu: bool = False  # "Go on without the card"
    models: list[str] = field(default_factory=list)  # catalog ids, in the order they are loaded
    not_planned: dict[str, str] = field(default_factory=dict)  # part: card, memory, slow, room
    first: str = ""  # "Get it first": this one jumps the queue
    paused: bool = False
    got: dict[str, float] = field(default_factory=dict)  # what was there once; it is never loaded again without a press
    left_out: list[str] = field(default_factory=list)  # taken out by the person
    leaving: dict[str, float] = field(default_factory=dict)  # of those the ones that were wanted until their removal was pressed, and when
    asked: dict[str, float] = field(default_factory=dict)  # the last press for a part; an older failure is over
    proven: dict[str, dict[str, Any]] = field(default_factory=dict)  # model: {"ok", "at", "seconds", "why"}
    lesson: dict[str, str] = field(default_factory=dict)  # sky, person, own: "", going, kept (own), done, skipped
    told: list[str] = field(default_factory=list)  # troubles closed with Later
    once: list[str] = field(default_factory=list)  # notices that were shown
    hidden: bool = False  # the calm card was closed
    previous: str = ""  # the ComfyUI folder that was used before
    finished: float = 0.0

    def items(self) -> list[str]:
        """What is wanted, in order: the engine first, then the models that were not taken out."""
        return ([ENGINE] if self.engine_dir else []) + [m for m in self.models if m not in self.left_out]

    def press_for(self, key: str) -> float:
        """The press that wants ``key``. It names the press more than it tells the time: the worker notes it beside what
        came of it, so a clock that is set right in between cannot make an old answer look new, or a new one old."""
        return float(max(self.made, self.asked.get(key, 0.0)))

    @classmethod
    def load(cls, base: Path) -> Wish | None:
        """The stored wish, or None. A file that says something else than expected loses only that field."""
        data = read_json(Path(base) / WISH_FILE)
        if not data:
            return None
        wish, known = cls(), {f.name: f for f in fields(cls)}
        for name, value in data.items():
            if name in known and _same_kind(value, getattr(wish, name)):
                setattr(wish, name, value)
        return wish

    def save(self, base: Path) -> None:
        write_json(Path(base) / WISH_FILE, asdict(self))


def _same_kind(value: Any, like: Any) -> bool:
    if isinstance(like, bool) or isinstance(value, bool):
        return isinstance(like, bool) and isinstance(value, bool)
    return isinstance(value, (int, float)) if isinstance(like, (int, float)) else isinstance(value, type(like))


ASIDE = "aside"  # Item.step of a part that is here, and put aside while the engine is replaced


@dataclass
class Item:
    """Where one part stands."""

    key: str
    # done, running, waiting, queued, held (waits for the engine, or for the person's word about its card), failed, removed,
    # missing
    state: str
    here: int = 0  # bytes of an unfinished part that are on the drive
    done: int = 0
    total: int = 0
    step: str = ""  # what the worker does with it: its own words (comfy_setup.STATES, downloads)
    why: str = ""  # the reason of a wait or a failure
    detail: str = ""
    until: float = 0.0  # when the worker tries again
    host: str = ""  # whom it waits for
    need: int = 0  # the bytes that are missing on a full drive


class Host:
    """The one window that shows the setup. ``take`` asks the holder to let go; the holder looks at ``asked`` twice a second,
    closes its window and lets go."""

    def __init__(self, base: Path) -> None:
        self._path, self._want = Path(base) / HOST_LOCK, Path(base) / HOST_WANTED
        self._lock: IO[bytes] | None = None

    @property
    def ours(self) -> bool:
        return self._lock is not None

    def take(self, wait: float = 5.0) -> bool:
        """This window shows the setup from now on. False: another one keeps it."""
        if self._lock is not None:
            return True
        self._lock = hold(self._path, 0.3)
        if self._lock is not None:
            drop(self._want)  # left by a window that was killed while it asked: this one would close at once, every time
        elif wait > 0:
            try:
                self._want.write_text("", encoding="utf-8")
                self._lock = hold(self._path, wait)
            except OSError:
                pass
            finally:
                drop(self._want)  # else the next holder would close at once
        return self._lock is not None

    def asked(self) -> bool:
        """Another window wants to show it."""
        return self._lock is not None and self._want.exists()

    def leave(self) -> None:
        if self._lock is not None:
            self._lock.close()
            self._lock = None


def size_of(path: Path) -> int:
    """0 when it is not there, also when the worker renames it between listing and measuring."""
    try:
        return path.stat().st_size
    except OSError:
        return 0


def key_of(task: dict[str, Any]) -> str:
    """The part a task or a line of the worker's status is about."""
    return ENGINE if task.get("type") == "setup_comfy" else str(task.get("model_id") or "")


def engine_folder(wish: Wish) -> Path | None:
    """The folder of Roodini's own engine (``.../ComfyUI_windows_portable``), None when another one is used."""
    if not wish.engine_dir:
        return None
    return Path(wish.engine_dir) / str(engine_state(Path(wish.engine_dir)).get("folder") or ENGINE_FOLDER)


def engine_works(wish: Wish) -> bool:
    """There is an engine to load models for and to run jobs on, be it one that is being replaced."""
    folder = engine_folder(wish)
    return folder is None or comfy_layout(folder) is not None


def renewed(wish: Wish) -> bool:
    """The last press of Repair, if there was one, was followed: here, or since then by GIMP's Roodini, which shares the
    engine."""
    said = engine_state(Path(wish.engine_dir)) if wish.engine_dir else {}
    try:
        return float(said.get("fresh") or 0) >= float(wish.fresh or 0)
    except (TypeError, ValueError):
        return said.get("fresh") == wish.fresh


def blocked(wish: Wish, key: str) -> str:
    """Why a model is not loaded yet although it is wanted: "engine", which has to prove itself first, or "card": the engine
    runs without its card, and the person has not said yet how to go on. "" for whatever may be loaded."""
    if key == ENGINE or not wish.engine_dir:
        return ""
    if not engine_works(wish):
        return "engine"
    said = engine_state(Path(wish.engine_dir))
    return "card" if said.get("cpu") and said.get("why") in WITHOUT_CARD and key != SMALL else ""


def there(wish: Wish, key: str, entries: list, comfy_dir: str) -> bool:
    """The files of this part are complete. An engine that runs without its card counts as there, until somebody asks for
    another test (a press on the engine)."""
    if key == ENGINE:
        # In this order: a repair writes its step and that it is a new one in one go, and each question reads for itself.
        # The old "done" beside the new mark looked like a repair that had ended.
        if not renewed(wish) or not engine_works(wish):
            return False
        said = engine_state(Path(wish.engine_dir)) if wish.engine_dir else {}
        asked = wish.asked.get(ENGINE, 0.0)
        return not said.get("why") or (said["asked"] == asked if "asked" in said else said.get("tested", 0) >= asked)
    try:
        entry = catalog.by_id(entries, key)
    except catalog.CatalogError:
        return False
    root = catalog.default_models_root(comfy_dir)
    return all(catalog.file_installed(root, f) for f in entry.files if f.role != catalog.PREVIEW_ROLE)


def bytes_there(wish: Wish, key: str, entries: list, comfy_dir: str) -> int:
    """What of an unfinished part is on the drive already: its files and their ``.part`` files."""
    if key == ENGINE:
        return max((size_of(p) for p in (Path(wish.engine_dir) / ".download").glob("*")), default=0)
    root = catalog.default_models_root(comfy_dir)
    try:
        files = catalog.by_id(entries, key).files
    except catalog.CatalogError:
        return 0
    return sum(size_of(root / f.dest) + size_of(downloads.part_path(root / f.dest)) for f in files)


def worker_said(base: Path) -> dict[str, Any]:
    """``tasks-status.json``: ``current`` (what the worker is at), ``history``, ``results`` (its last word on each part) and
    ``runs`` (how many workers have begun). What makes no sense in it is left out."""
    said = read_json(Path(base) / STATUS_FILE)
    history, results = said.get("history"), said.get("results")
    return {
        "current": said["current"] if isinstance(said.get("current"), dict) else {},
        "history": [h for h in history if isinstance(h, dict)] if isinstance(history, list) else [],
        "results": {k: r for k, r in results.items() if isinstance(r, dict)} if isinstance(results, dict) else {},
        "runs": said["runs"] if isinstance(said.get("runs"), int) else 0,
    }


def _queued(base: Path) -> set[str]:
    """The parts that have a task. The worker renames a task's file when it begins it and when it puts it back, so one that is
    gone before it could be read is looked for once more, under its other name."""
    out: set[str] = set()
    for _ in range(5):
        paths = list((Path(base) / "tasks").glob("*.json"))
        tasks = [read_json(path) for path in paths]
        out |= {key_of(task) for task in tasks}
        if all(task or path.exists() for path, task in zip(paths, tasks, strict=True)):
            break
    return out


def _taken_away(wish: Wish) -> str:
    """What is missing of an engine that was whole once and still lies there: somebody took it, most likely a virus scanner.
    "" when nothing is, and for one that is gone altogether."""
    folder = engine_folder(wish)
    if folder is None or engine_state(folder.parent).get("step", "done") != "done" or not folder.is_dir():
        return ""
    return next((name for name in ("python_embeded/python.exe", "ComfyUI/main.py") if not (folder / name).exists()), "")


def _last_word(wish: Wish, key: str, last: dict[str, Any]) -> str:
    """How the worker's last try ended (error, cancelled, done), "" when somebody has asked for the part again since."""
    pressed = wish.press_for(key)
    holds = last["asked"] == pressed if "asked" in last else last.get("finished", 0) > pressed
    return str(last.get("state") or "") if holds else ""


def standing(wish: Wish, base: Path, entries: list, comfy_dir: str) -> list[Item]:
    """Where every part stands, in the wish's order."""
    base, place = Path(base), wish.engine_dir or comfy_dir
    status = worker_said(base)
    current = status["current"] if held(base / WORKER_LOCK) else {}
    results = status["results"]
    queued = _queued(base)
    away = bool(place) and downloads.drive_gone(Path(place))
    out: list[Item] = []
    for key in wish.items():
        last = results.get(key) or {}
        word = _last_word(wish, key, last)
        was = key in wish.got or word == "done"  # it was there, and nobody has asked for it again since
        if there(wish, key, entries, comfy_dir):
            item = Item(key, "done")
        elif current and key_of(current) == key:
            wait = current.get("waiting") or {}
            item = Item(key, "waiting" if wait.get("why") else "running", done=int(current.get("done") or 0),
                        total=int(current.get("total") or 0), step=str(current.get("state") or ""),
                        why=str(wait.get("why") or ""), detail=str(wait.get("detail") or ""),
                        until=float(wait.get("until") or 0), host=str(wait.get("host") or ""), need=int(wait.get("need") or 0))
        elif away:  # nothing can be said about any part, and nothing done; one of them says why
            told = any(i.state == "waiting" for i in out) or (bool(current) and key_of(current) in wish.items())
            item = Item(key, "held") if told else Item(key, "waiting", why="drive", detail=Path(place).anchor)
        elif key in wish.got and blocked(wish, key) == "engine":  # whatever was said of it since
            item = Item(key, "held", step=ASIDE)
        elif word == "error":
            item = Item(key, "failed", why=str(last.get("code") or "unknown"), detail=str(last.get("message") or ""))
        elif key in queued:
            item = Item(key, "held" if blocked(wish, key) else "queued")
        elif was and key == ENGINE and held(Path(wish.engine_dir) / ENGINE_LOCK):  # GIMP's Roodini, which shares it
            item = Item(key, "waiting", why="other", detail=wish.engine_dir)
        elif was and key == ENGINE and (gone := _taken_away(wish)):
            item = Item(key, "failed", why="scanner", detail=gone)
        elif was and blocked(wish, key) == "engine":
            item = Item(key, "held", step=ASIDE)
        elif key in wish.got or word == "cancelled":  # nobody loads it behind the person's back
            item = Item(key, "removed")
        elif word == "done":  # it was here, and gone before anybody could look: loading it again would go on for ever
            item = Item(key, "failed", why="scanner", detail="its files were taken away as soon as they were here")
        else:
            item = Item(key, "missing")
        if item.state != "done":
            item.here = bytes_there(wish, key, entries, comfy_dir)
        out.append(item)
    return out


def press(wish: Wish, base: Path, *keys: str, fresh: bool = False) -> None:
    """Every button that wants something goes through here (Set it up, Try again, Get it, Repair): the wish for ``keys`` is
    new again, whatever was there, failed or was taken out before. ``fresh``: the engine once more, although there is one."""
    now = time.time()
    for key in keys:
        # Later than the press before, also when the clock was set back since.
        wish.asked[key] = max(now, wish.press_for(key) + 0.001)
        wish.got.pop(key, None)
        if key != ENGINE and key not in wish.models:
            wish.models.append(key)
        if key in wish.left_out:
            wish.left_out.remove(key)
        wish.leaving.pop(key, None)
    if fresh:
        wish.fresh = f"{max(now, float(wish.fresh or 0) + 0.001):.3f}"
    wish.paused, wish.finished = False, 0.0
    wish.save(base)


def go_without_card(wish: Wish, base: Path) -> None:
    """Go on without the card: only what also works on the processor stays wanted."""
    wish.cpu = True
    wish.left_out += [m for m in wish.models if m != SMALL and m not in wish.left_out]
    wish.leaving.clear()  # whatever becomes of their files, they stay out
    wish.save(base)


# ---- the queue and the worker's coming and going ------------------------------------------------------------------------


def clear_queue(base: Path) -> None:
    """At the start of the window: the wish is the truth, its queue files are not. After an update they may name addresses of
    the version before. A note that sent the worker home for that update is over as well. Nothing happens while a worker
    runs."""
    base = Path(base)
    if held(base / WORKER_LOCK):
        return
    drop(base / "tasks" / QUIT)
    for path in (base / "tasks").glob("*.json"):
        if read_json(path).get("plan"):
            drop(path)


def old_worker(base: Path) -> int:
    """The pid of a worker of 0.52 or older that still runs, else 0. It knows neither the lock nor a wish, and a task of a
    wish would end there as an error. Right after an update it may still be at a download."""
    from .supervisor import pid_is_python, process_started  # imported here: supervisor.py imports this module

    for name, key in (("tasks-worker.json", "pid"), (STATUS_FILE, "worker_pid")):
        path = Path(base) / name
        said = read_json(path, tries=4)
        try:
            pid = 0 if said.get("lock") else int(said.get(key) or 0)
        except (TypeError, ValueError):
            pid = 0
        if not pid or not pid_is_python(pid):
            continue
        try:
            # A program that began after the note was written only has the same number.
            if (process_started(pid) or 0) <= path.stat().st_mtime + 60:
                return pid
        except OSError:
            continue
    return 0


def sent_home(base: Path) -> bool:
    """The files the worker runs from are being replaced: nobody starts one now."""
    try:
        age = time.time() - (Path(base) / "tasks" / QUIT).stat().st_mtime
    except OSError:
        return False
    return -5 <= age < QUIET_FOR


def ask_old_home(base: Path, pid: int) -> None:
    """Ask a worker that knows no such note (:func:`old_worker`) to end: without tasks it does so by itself after half a
    minute. Its tasks are put aside, the running one too, which it is told to cancel; what it loaded stays. In 0.52 the
    process that owns the engine is a worker as well: that one is told to stop, unless a job runs. Harmless to call again
    and again."""
    from .supervisor import server_busy  # imported here: supervisor.py imports this module

    folder, state = Path(base) / "tasks", read_json(Path(base) / "server-state.json", tries=4)
    if state.get("supervisor_pid") == pid and not state.get("stop") and not server_busy(str(state.get("url") or "")):
        try:
            write_json(Path(base) / "server-state.json", {**state, "stop": True}, tries=4, sync=False, shared=True)
        except OSError:
            pass  # it is asked again at the next look
    for path in folder.glob("*.json"):
        name = path.name
        try:
            if name.endswith(RUNNING):
                aside = folder / (name[: -len(RUNNING)] + ".json" + PUT_ASIDE)
                if not aside.exists():
                    write_json(aside, read_json(path))
                (folder / "cancel").write_text(str(time.time()), encoding="utf-8")
            else:
                move(path, folder / (name + PUT_ASIDE))
        except OSError:
            continue


def fetch_back(base: Path) -> None:
    """The tasks :func:`ask_old_home` put aside lie in the queue again."""
    for path in (Path(base) / "tasks").glob("*" + PUT_ASIDE):
        try:
            move(path, path.with_name(path.name[: -len(PUT_ASIDE)]))
        except OSError:
            continue


def send_worker_home(base: Path, wait: float = 40.0) -> bool:
    """Before the files the worker runs from are replaced (an update, the uninstaller): it puts its task back into the queue,
    keeps what it loaded, and ends. True when no worker runs any more. For two minutes nobody starts another one, or until
    :func:`let_worker_back`."""
    base, end = Path(base), time.monotonic() + wait
    try:
        (base / "tasks").mkdir(parents=True, exist_ok=True)
        (base / "tasks" / QUIT).write_text("", encoding="utf-8")
    except OSError:
        pass
    while True:
        old = old_worker(base)
        if old:
            ask_old_home(base, old)
        gone = not old and not held(base / WORKER_LOCK)
        if gone or time.monotonic() >= end:
            fetch_back(base)
            return gone
        time.sleep(0.5 if old else 0.1)


def let_worker_back(base: Path) -> None:
    """The new files are in place: the worker may start again."""
    drop(Path(base) / "tasks" / QUIT)


def left_over(base: Path, comfy_dir: str) -> set[str]:
    """The tasks in the queue that belong to no wish, could run now, and that nobody is at: an earlier session or a worker
    that was killed left them. (A wish looks after its own, :class:`Looks`.)"""
    base = Path(base)
    paths = [*(base / "tasks").glob("*.json"), *(base / "tasks").glob("*" + PUT_ASIDE)]
    names = {
        path.name.partition(".")[0] for path in paths
        if (task := read_json(path, tries=4)) and not task.get("plan") and may_run(task, comfy_dir)
    }
    return set() if not names or held(base / WORKER_LOCK) or old_worker(base) else names


def under_construction(comfy_dir: str) -> bool:
    """Roodini's own engine is being put into ``comfy_dir``, or was until it was cut off. Not one that was whole and has lost
    a file since: nobody is at work there."""
    if not comfy_dir or comfy_layout(comfy_dir) is not None:
        return False
    root = Path(comfy_dir)
    cut = root.name == ENGINE_FOLDER and any((root.parent / name).exists() for name in UNPACK_MARKERS)
    said = engine_state(root.parent)
    return cut or (said.get("folder") == root.name and said.get("step") != "done")


def may_run(task: dict[str, Any], comfy_dir: str) -> bool:
    """A task that belongs to no wish: only a model for an engine that Roodini is still putting in place has to wait."""
    return task.get("type") != "download" or not under_construction(comfy_dir)


def task_for(wish: Wish, key: str) -> dict[str, Any]:
    """The worker's task for a part. It names only the part: folder, address, size and SHA-256 the worker takes from the wish,
    the shipped manifest and the shipped catalog. The id keeps the wish's order, also after a pause or a second try."""
    task: dict[str, Any] = {"id": f"{int(wish.made * 1000)}-{wish.items().index(key):02d}-{key}", "plan": True}
    if key == ENGINE:
        return {**task, "type": "setup_comfy", "fresh": wish.fresh}
    return {**task, "type": "download", "model_id": key}


class Looks:
    """One look after the other: note what has arrived, queue what is wanted and nobody has, and make sure a worker runs.

    A part is queued when two looks in a row found it missing. A look can fall into the moment in which the worker renames a
    task file, and then the part stands under neither name. Should it be queued twice all the same, the second task finds its
    part there and does nothing (IF_MISSING).

    A worker that is gone is replaced at once, as long as each one brings something. When three in a row have brought nothing,
    not a byte and not a part, the one they were at is ``failed`` for no known reason, and nobody is woken again before the
    next press."""

    IN_VAIN, WITHIN = 3, 600.0
    STARTS_IN = 30.0  # seconds a new worker is given until it has begun

    def __init__(self) -> None:
        self._missing: set[str] = set()
        self._woken: float | None = None  # when a worker was woken that has not begun yet, as far as anybody knows
        self._runs: int | None = None  # how many had begun at the last look (each counts itself)
        self._have: tuple[int, int] = (0, 0)  # what was there when the last one was woken: bytes, parts
        self._in_vain: list[float] = []
        self._presses: tuple | None = None
        self._last_words = ("unknown", "")  # why, detail

    def go_on(self, wish: Wish, base: Path, entries: list, comfy_dir: str, queue: Callable[[dict[str, Any]], Any],
              wake: Callable[[], Any]) -> list[Item]:
        base = Path(base)
        items = standing(wish, base, entries, comfy_dir)
        changed = False
        for item in items:
            if item.state == "done" and item.key not in wish.got:
                wish.got[item.key], changed = time.time(), True
        if items and not wish.finished and all(i.state in ("done", "removed") for i in items):
            wish.finished, changed = time.time(), True
        if changed:
            try:
                wish.save(base)
            except OSError:  # a full drive, say: it is noted at a later look
                wish.finished = 0.0
        missing = {i.key for i in items if i.state == "missing"}
        twice = missing & self._missing
        self._missing = missing - twice  # what is queued now has to be missed twice again
        there_now = {i.key for i in items if i.state == "done"}
        if wish.paused or wish.finished or not wish.made:
            self._presses = None
            if wish.finished:
                self._tidy(base, wish, there_now)  # nobody will be woken for what is left
            return items
        if old := old_worker(base):  # after an update: it would take the wish's tasks for errors
            ask_old_home(base, old)
            if (first := next((i for i in items if i.state in ("missing", "queued")), None)) is not None:
                first.state, first.why = "waiting", "other"
            return items
        fetch_back(base)
        if sent_home(base):
            return items
        self._tidy(base, wish, there_now)
        for item in items:
            if item.key in twice:
                task = {**task_for(wish, item.key), IF_MISSING: True}
                try:
                    queue(task)
                except OSError as err:
                    if (base / "tasks" / f"{task['id']}.json").exists():
                        item.state = "queued"  # only its worker did not start: _wake tells why
                        continue
                    self._missing.add(item.key)  # tried again at the next look
                    item.state, item.detail = "waiting", str(err)
                    item.why = "disk" if downloads.is_disk_full(err) else "held"
        # While the drive is away or another Roodini is at the engine there is nothing for a worker to do.
        todo = [i for i in items if i.state in ("missing", "queued", "running", "waiting") and i.why not in ("drive", "other")
                and not blocked(wish, i.key)]
        if todo and not self._wake(wish, base, items, wake):
            todo[0].state, (todo[0].why, todo[0].detail) = "failed", self._last_words
        return items

    @staticmethod
    def _tidy(base: Path, wish: Wish, done: set[str]) -> None:
        """What was taken out of the wish since (Go on without it) leaves the queue too, and so does what has come by another way,
        unless somebody asked for it all the same (Check everything). A worker clears up after itself, but not one that was
        killed between its last byte and its last word."""
        at_work = held(base / WORKER_LOCK)
        for path in (base / "tasks").glob("*.json"):
            if (at_work and path.name.endswith(RUNNING)) or not (task := read_json(path, tries=4)).get("plan"):
                continue
            key = key_of(task)
            if key not in wish.items() or (key in done and task.get(IF_MISSING)):
                drop(path)

    def _wake(self, wish: Wish, base: Path, items: list[Item], wake: Callable[[], Any]) -> bool:
        """False: there is no use in it any more."""
        presses = (wish.made, wish.fresh, tuple(sorted(wish.asked.items())))
        if presses != self._presses:
            self._presses, self._in_vain, self._woken = presses, [], None
        if held(base / WORKER_LOCK):
            self._woken = None
            return True
        now, runs = time.monotonic(), worker_said(base)["runs"]
        have = sum(i.here for i in items), sum(i.state == "done" for i in items)
        if self._runs is not None and (runs != self._runs or self._woken is not None):
            if runs == self._runs and now - self._woken < self.STARTS_IN:
                return True  # it is just starting
            self._came_to_nothing(now, have, "unknown", tail_of(base / "supervisor-stderr.log"))
        self._runs, self._have, self._woken = runs, have, None
        if len(self._in_vain) >= self.IN_VAIN:
            return False
        self._woken = now
        try:
            wake()
        except OSError as err:  # Windows did not let it start
            self._woken = None
            self._came_to_nothing(now, have, refused(err), str(err))
        return len(self._in_vain) < self.IN_VAIN

    def _came_to_nothing(self, now: float, have: tuple[int, int], why: str, detail: str) -> None:
        """A worker is gone, or never came. If it has brought something, the ones before it are forgotten."""
        self._in_vain = [*(t for t in self._in_vain if now - t < self.WITHIN), now] if have == self._have else []
        self._last_words = (why, detail or "Roodini's helper program ended three times without having done anything.")


def refused(err: OSError) -> str:
    """Why Windows did not start one of Roodini's own programs: Smart App Control, a virus scanner, or nobody knows."""
    number = getattr(err, "winerror", None) or 0
    return "sac" if number // 10 == 455 else "virus" if number in (225, 226) else "unknown"


def tail_of(path: Path, lines: int = 3) -> str:
    """The last lines of a log, "" when it is not there."""
    try:
        with open(path, "rb") as f:
            f.seek(max(0, f.seek(0, 2) - 2000))
            return "\n".join(f.read().decode("utf-8", "replace").strip().splitlines()[-lines:])
    except OSError:
        return ""
