# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What the installer and the uninstaller need to know of the rest of Roodini on this computer: the worker that loads the
AI's parts, which runs from the program's folder, and the AI engine that Roodini itself put here. How that is taken off
without losing a file of the person's is known by the core (roodini.engine_removal); a ComfyUI of the person's own is
never meant here, wherever it is.

This is apart from install.py, which knows no settings: an installation changes none. A damaged Roodini, whose core cannot
be loaded any more, is removed as well: the AI engine then stays, and the uninstaller says where."""

from __future__ import annotations

import contextlib
import os
import shutil
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from . import places, profiles

BUSY = "The AI engine is still at work. Close the programs that use it, then try again."
# setup_state.QUIT and config.ENGINE_FOLDER, said here too: for the end of an uninstallation, when there is nothing left to
# load them from, and for a damaged Roodini.
QUIT = "quit"
ENGINE_INSIDE = "ComfyUI_windows_portable"
TURN = "setup-work.lock"  # in the profile, held by the one window of the setup that changes something on this computer
AT_WORK = "Roodini is still being set up or removed. Close its window, or wait a few minutes, then open this again."
# A file of the core is gone, cut off, or full of zeros after a power cut. One that ends between two functions, or is empty, is still
# Python: then something is missing only when it is used.
DAMAGED = (ImportError, SyntaxError, ValueError, AttributeError, NameError, TypeError)


def settings() -> Path:
    """The core's settings of this user."""
    return profiles.default_profile() / "roodini"


def photocraft_is_open() -> bool:
    """PhotoCraft with Roodini is open: its program and its Python cannot be replaced or removed under it."""
    try:
        from .__main__ import running_companion
    except DAMAGED:  # or no Pillow for this Python, so it is not running either
        return False
    return running_companion(profiles.default_profile()) is not None


def _find_core() -> None:
    """In a checkout the core is not beside this package. The companion's start finds it."""
    if not (Path(__file__).resolve().parent.parent / "roodini").is_dir():
        from . import __main__  # noqa: F401


def stop_setup(wait: float = 8.0) -> list[Callable[[], None]] | None:
    """The window of the setup closes itself when somebody else wants to show it (setup_state.Host). It would load on, and put
    back what is removed now. No other one works here until what this returns is called (``let_setup_in``). None: it does not
    let go."""
    base = settings()
    if not base.is_dir():
        return []
    try:
        _find_core()
        from roodini.setup_state import Host
        from roodini.shared_files import hold
    except DAMAGED:
        return []
    host = Host(base)
    if not host.take(wait):
        return None
    turn = hold(base.parent / TURN, wait)  # it may still copy files, or wait for Windows Installer
    if turn is None:
        host.leave()
        return None
    return [host.leave, turn.close]


def let_setup_in(held: list[Callable[[], None]]) -> None:
    """The end of ``stop_setup``. Not left to Python, which would keep the locks while a message about a fault is open."""
    for let_go in held:
        let_go()


# the worker -----------------------------------------------------------------------------------------------------------


def _worker_base(app: Path) -> Path | None:
    """The settings folder of the task worker that runs from ``app``; None when nobody can: this user's worker only runs
    from this user's own copy."""
    own = (places.windows_home() if sys.platform == "win32" else places.mac_support() if sys.platform == "darwin" else
           places.data_home() / places.XDG)
    mine = os.path.normcase(os.path.abspath(app)) == os.path.normcase(os.path.abspath(own / "app"))
    return settings() if mine and settings().is_dir() else None


def send_worker_home(app: Path, wait: float = 40.0) -> bool:
    """The task worker loads with the Python and the files that are about to be replaced or removed. It puts its task
    back into the queue, keeps every byte and ends. True when none runs any more."""
    base = _worker_base(app)
    if base is None or not (base / "tasks").is_dir():
        return True
    try:
        _find_core()
        from roodini.config import Paths, Settings
        from roodini.server import ServerManager
        return ServerManager(Settings(), Paths(base)).send_worker_home(wait)
    except DAMAGED:  # nobody can say whether one runs; if so, it finds the note within a moment
        try:
            (base / "tasks" / QUIT).write_text("", encoding="utf-8")
        except OSError:
            return False
        time.sleep(3.0)
        return False


@contextlib.contextmanager
def no_update_meanwhile() -> Iterator[None]:
    """An update that begins when PhotoCraft closes (updates.py), and somebody who installs or uninstalls by hand at that moment,
    wait for each other."""
    lock = None
    try:
        _find_core()
        from roodini.shared_files import hold

        profile = profiles.default_profile()
        lock = hold(profile / places.UPDATE_LOCK, 60.0) if profile.is_dir() else None
    except (OSError, *DAMAGED):  # this must also repair, and remove, a Roodini that is damaged
        pass
    try:
        yield
    finally:
        if lock is not None:
            lock.close()


def let_worker_in(app: Path) -> None:
    """The files are in their place again: the request to stay away (``send_worker_home``) is over."""
    base = _worker_base(app)
    if base is not None:
        try:
            (base / "tasks" / QUIT).unlink(missing_ok=True)
        except OSError:
            pass  # it is no longer minded after two minutes


def forget_unfinished_setup(app: Path) -> None:
    """Roodini is taken off in the middle of its setup: installed again, it asks its one question again and loads nothing
    because of an earlier answer. A setup that is finished stays among the settings."""
    base = _worker_base(app)
    if base is None:
        return
    try:
        _find_core()
        from roodini.setup_state import WISH_FILE, Wish, clear_queue

        wish = Wish.load(base)
        if wish is None or not wish.made or wish.finished:
            return
        clear_queue(base)
        (base / WISH_FILE).unlink(missing_ok=True)
    except (*DAMAGED, OSError):
        pass


# the engine -----------------------------------------------------------------------------------------------------------


def folder() -> Path | None:
    """The folder of the AI engine that Roodini itself put on this computer (``...\\Roodini\\ComfyUI``), or None. Never
    one that a copy installed as OpenFill may still use."""
    try:
        return _folder()
    except DAMAGED:  # without the core nobody knows what in it is the person's: it stays (``usual_folder``)
        return None


def usual_folder() -> Path | None:
    """Where an AI engine lies when nobody chose another place, looked up without the core."""
    place = places.local_appdata() / "Roodini" / "ComfyUI"
    return place if (place / ENGINE_INSIDE).is_dir() else None


def _folder() -> Path | None:
    _find_core()
    from roodini import (  # noqa: F401 - remove() needs that one: when a file of the core is gone, the engine stays
        legacy,
        server,
    )
    from roodini.config import ENGINE_FOLDER, ENGINE_STATE_FILE
    from roodini.setup_state import Wish

    wish = Wish.load(settings())
    for engine in ([Path(wish.engine_dir)] if wish and wish.engine_dir else []) + legacy.managed_engine_dirs():
        if not any((engine / name).exists() for name in (ENGINE_STATE_FILE, ENGINE_FOLDER, ".download")):
            continue
        if engine.parent.name == "OpenFill" and any(old.is_dir() for old in places.legacy_windows_homes()):
            continue
        from roodini import engine_removal

        if engine_removal.ours(engine / ENGINE_FOLDER):
            return engine
    return None


def _parts(engine: Path, app: Path, certain: bool = False) -> set[str]:
    """The files of the parts Roodini loads for its tools, as they are named in the engine's models folder, without those
    that another model in there needs as well, or that are the person's own. ``app``: the program, which has their list; without
    it, or with a damaged one, no model is taken for one of them, and all stay. ``certain``: before they go. Then a file that
    nobody has noted is read, whether it is the listed one, which can take a minute."""
    try:
        from roodini import catalog, uninstall_plan
        from roodini.config import ENGINE_FOLDER

        entries, comfy_dir = catalog.load_merged(plugin_dir=app, base=settings()), engine / ENGINE_FOLDER
        parts = uninstall_plan.with_the_engine(entries, comfy_dir, settings())
        return parts - uninstall_plan.not_the_listed(entries, comfy_dir, settings(), parts) if certain else parts
    except (*DAMAGED, OSError):
        return set()


def question(engine: Path, app: Path) -> str:
    text = (f"Delete the AI engine and its parts too? That frees {gigabytes(size(engine, _parts(engine, app)))}. "
            "It can take a few minutes, and a message says when it is done.")
    if _gimp_uses(engine):
        text += "\n\nRoodini in GIMP uses them too, and could no longer work."
    return text


def _gimp_uses(engine: Path) -> bool:
    from .gimp_side import gimp_comfy_dirs

    try:
        whole = os.path.realpath(engine)
        return any(Path(os.path.realpath(used)).is_relative_to(whole) for used in gimp_comfy_dirs())
    except (OSError, ValueError):
        return False


def size(engine: Path, parts: set[str], seconds: float = 6.0) -> int:
    """The bytes that go with the engine: not those of other models, workflows and pictures, which stay. At least so many
    when there was no time to count them all."""
    from roodini.config import ENGINE_FOLDER

    inner, wanted = engine / ENGINE_FOLDER / "ComfyUI", {part.casefold() for part in parts}
    models, stays = inner / "models", {str(inner / name) for name in ("user", "input", "output", "models")}
    # The last one first: the models are most of it, in a few files. The engine's many small ones take a slow drive longer.
    end, total, todo = time.monotonic() + seconds, 0, [str(engine / ENGINE_FOLDER), str(engine / ".download"), str(models)]
    while todo and time.monotonic() < end:
        place = todo.pop()
        among_models = Path(place).is_relative_to(models)
        try:
            with os.scandir(place) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        todo += [] if entry.path in stays else [entry.path]
                    elif not among_models or Path(entry.path).relative_to(models).as_posix().casefold() in wanted:
                        total += entry.stat(follow_symlinks=False).st_size
        except OSError:
            continue
    return total


def gigabytes(number: int) -> str:
    return f"{number / 1024**3:.1f} GB" if number >= 1024**3 else f"{max(1, round(number / 1024**2))} MB"


def remove(engine: Path, app: Path) -> str | None:
    """Delete the AI engine in ``engine`` with its parts. What is the person's goes into a folder beside it first, which
    this returns ("": there was nothing). None: a part of the core that knows how is damaged, and the engine stays. OSError while
    another program uses the engine; the next try goes on where this one stopped. ``app``: the program, which has to be there still."""
    try:
        return _remove(engine, app)
    except DAMAGED:
        return None


def _remove(engine: Path, app: Path) -> str:
    from roodini import engine_removal
    from roodini.config import Paths, Settings
    from roodini.server import ServerManager
    from roodini.setup_state import WISH_FILE

    send_worker_home(app)
    ServerManager(Settings(), Paths(settings())).request_stop()  # it stays on for a while after PhotoCraft was closed
    engine_removal.begin(engine)  # Roodini in GIMP starts it no more, while its files are read
    try:
        kept = engine_removal.take_off(engine, _parts(engine, app, certain=True)).kept
    except engine_removal.Busy as err:
        raise OSError(f"{BUSY}\n\n({err})") from err
    try:
        (settings() / WISH_FILE).unlink(missing_ok=True)  # installed again, Roodini asks its one question again
    except OSError:
        pass
    return kept


# files Windows holds ----------------------------------------------------------------------------------------------------


def runs(program: Path) -> bool:
    """Windows opens a running program for nobody who wants to write (nothing is written)."""
    try:
        with open(program, "r+b"):
            return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def remove_tree(place: Path, seconds: float = 5.0) -> None:
    """Remove a folder, patiently: a virus scanner may look at one of its files for a moment."""
    end = time.monotonic() + seconds
    while True:
        try:
            return shutil.rmtree(place)
        except FileNotFoundError:
            return None
        except OSError:
            if time.monotonic() > end:
                raise
            time.sleep(0.25)
