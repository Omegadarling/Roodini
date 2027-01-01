# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Start PhotoCraft with Roodini: launch PhotoCraft with its control channel (or attach to
one this launcher started earlier), add Roodini to its Filter > Plug-ins menu and show the
Roodini bar. Run again while it is running, it opens the given images in that PhotoCraft
and brings the bar back.

    python -m roodini_photocraft [IMAGE ...] [--photocraft PATH] [--port 7878] [--page] [--no-bar]
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any

HERE = Path(__file__).resolve().parent
# The shared Roodini core: next to this package in a release, in gimp-roodini/ (gimp-openfill/ before) in the repo.
for candidate in (HERE.parent, HERE.parent.parent / "gimp-roodini", HERE.parent.parent / "gimp-openfill"):
    if (candidate / "roodini" / "app.py").is_file() and str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from roodini_photocraft import __version__, brand, photocraft_files, profiles  # noqa: E402
from roodini_photocraft.bridge import PhotoCraftBridge, default_profile  # noqa: E402
from roodini_photocraft.control import ControlClient, ControlError, NotReached  # noqa: E402
from roodini_photocraft.profiles import legacy_profile  # noqa: E402

FLATPAK_ID = "ai.storyteller.photocraft"
COMPANION_FILE = "companion.json"
A_MOMENT = 15.0  # seconds a Roodini that is closing gets, before a new one starts beside it
# How the last start of PhotoCraft went. The setup's window (first_window.py) reads it: it has the words for what can be wrong.
START_FILE = "start.json"
STARTING_LOCK = "starting.lock"  # held by the one that is just starting: an impatient second double-click waits for it
SLOW = 60.0  # seconds without an answer from PhotoCraft
# When its graphics cannot start, PhotoCraft ends with 0 and starts itself again with --safe-gpu, at the same port. It listens
# there before its window is up; its log has this line when the window is there.
RESTARTS_ITSELF = 15.0
WINDOW_IS_UP = "control server listening on"
AT_ITS_START = 300.0  # seconds, for a slow computer: later than that whoever closed it has closed it
QUICK, PATIENT = 0.5, 10.0  # seconds for an answer on a port of this computer: for who asks again in a moment, and for who does not
JOIN = "--join"  # a start for an update (updates.py): into the PhotoCraft that is open, and it never opens one
BEGAN = time.time()  # this program


def find_photocraft(explicit: str | None) -> list[str] | None:
    """The command that starts PhotoCraft, or None."""
    if explicit:
        return [explicit]
    env = os.environ.get("PHOTOCRAFT_BIN")
    if env:
        return [env]
    found = photocraft_files.find()
    if found is not None:
        return [str(found.path)]
    if shutil.which("flatpak"):
        r = subprocess.run(["flatpak", "info", FLATPAK_ID], capture_output=True, text=True)
        if r.returncode == 0:
            return ["flatpak", "run", FLATPAK_ID]
    return None


def open_panel(url: str) -> bool:
    """Use the user's default browser when the native panel is unavailable."""
    return webbrowser.open(url, new=2)


def photocraft_settings_dir() -> Path | None:
    """PhotoCraft's per-user settings folder (where its single-instance lock lives)."""
    if os.environ.get("PHOTOCRAFT_CONFIG_DIR"):
        return None  # a custom folder never takes the lock
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        return Path(appdata) / "Photocraft" if appdata else None
    if sys.platform == "darwin":
        return None  # macOS hands files to the running app itself
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "photocraft"


def plain_photocraft_running() -> bool:
    """True when a PhotoCraft opened the usual way (without Roodini) is running: it holds
    the lock on ``instance.lock`` in its settings folder. On a Mac there is no such lock, and a second one
    simply opened beside the first, which has the pictures: there its process counts."""
    if sys.platform == "darwin":
        from roodini_photocraft.mac_shortcut import editor_open

        return editor_open()
    folder = photocraft_settings_dir()
    lock = folder / "instance.lock" if folder else None
    if lock is None or not lock.is_file():
        return False
    try:
        with open(lock, "r+b") as f:
            if sys.platform == "win32":
                import msvcrt

                try:
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError:
                    return True
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
                return False
            import fcntl

            try:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return True
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
            return False
    except OSError:
        return False


def port_open(port: int, patience: float = PATIENT) -> bool:
    """Somebody listens on this port. A new program's first call can take its time: where a firewall looks at each program, a busy
    computer needs over half a second for it. Roodini then took the port of the open PhotoCraft for one where nobody answers, and
    opened a second PhotoCraft. So a port that somebody has counts, unless a call there is refused; a free one is known at once.
    Windows refuses a call too when 128 of them wait at a program that hangs, but then its table still has that one. The table is
    only asked where that is loaded already: a start that waited for an update may load nothing (``start_anew``).
    ``patience``: QUICK for who asks again in a moment."""
    taken = patience > QUICK and _bound(port) == errno.EADDRINUSE  # not one that Windows keeps for itself
    with socket.socket() as s:
        s.settimeout(patience if taken else QUICK)
        said = s.connect_ex(("127.0.0.1", port))
    if taken and said == errno.ECONNREFUSED:
        table = sys.modules.get("roodini.supervisor")
        return table is not None and table.listener(port) != 0
    return said == 0 or taken


def _bound(port: int) -> int:
    """0 when this program could listen on the port, else the system's number for why not."""
    with socket.socket() as s:
        try:
            if sys.platform != "win32":  # as PhotoCraft does it: a port it left a moment ago is free
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", port))
            return 0
        except OSError as err:
            return err.errno or -1


def can_listen(port: int) -> bool:
    """PhotoCraft may listen on this port. Windows keeps some for itself."""
    return _bound(port) == 0


def free_port(first: int, count: int = 40) -> int:
    """The first port from ``first`` on that PhotoCraft may listen on and nobody answers at. On Windows both can be true for
    one that another program has. When none of ``count`` is free, one that the system picks: Windows can keep hundreds in a
    row for its virtual machines."""
    for port in range(first, min(first + count, 65536)):
        with socket.socket() as probe:
            probe.settimeout(QUICK)
            if can_listen(port) and probe.connect_ex(("127.0.0.1", port)) != 0:
                return port
    with socket.socket() as picked:
        picked.bind(("127.0.0.1", 0))
        return picked.getsockname()[1]


# PhotoCraft's own variables for what Roodini passes as flags. A flag wins over its variable,
# but an exported PHOTOCRAFT_CONTROL_TOKEN next to our --control-token-file is a usage error
# (exit status 2, PhotoCraft 0.12 to 0.16) that stops the launch, so PhotoCraft gets none of them.
CONTROL_ENV = (
    "PHOTOCRAFT_CONTROL_PORT",
    "PHOTOCRAFT_CONTROL_TOKEN",
    "PHOTOCRAFT_CONTROL_TOKEN_FILE",
    "PHOTOCRAFT_AUTOMATION_READ_ROOT",
    "PHOTOCRAFT_AUTOMATION_WRITE_ROOT",
)


def launch_env() -> dict[str, str]:
    """The environment PhotoCraft starts with: ours, without its control and automation variables."""
    return {k: v for k, v in os.environ.items() if k not in CONTROL_ENV}


def launch(
    command: list[str], port: int, token: Path, read_root: Path, write_root: Path, files: list[str], log: Path
) -> subprocess.Popen:
    args = list(command)
    if args[:2] == ["flatpak", "run"]:
        # The sandbox must see the images it may open and the exchange folder.
        args.insert(2, "--filesystem=home")
    args += [
        "--control",
        str(port),
        "--control-token-file",
        str(token),
        "--automation-read-root",
        str(read_root),
        "--automation-write-root",
        str(write_root),
    ]
    if files:
        args += ["--", *files]  # a file whose name starts with "-" is not read as an option
    kwargs: dict = {"stdout": open(log, "ab"), "stderr": subprocess.STDOUT, "env": launch_env()}  # noqa: SIM115
    if Path(args[0]).is_file():
        kwargs["cwd"] = str(Path(args[0]).resolve().parent)  # not Roodini's folder: an update must replace it
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | getattr(subprocess, "DETACHED_PROCESS", 0)
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(args, **kwargs)


def read_root_for(exchange: Path) -> Path:
    """What PhotoCraft may open for Roodini: the home folder (so images double-clicked while
    it runs can be opened in it), as long as the exchange folder is inside it."""
    home = Path.home().resolve()
    try:
        exchange.resolve().relative_to(home)
        return home
    except ValueError:
        return exchange


# a running companion ----------------------------------------------------------------------


# Straight to this computer: a company's proxy would answer in its place.
_local = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def running_companion(profile: Path, patience: float = 0.0) -> dict | None:
    """The companion already running for this profile (its page address), if it answers: Roodini's, or OpenFill's
    0.48 in its own folder (its companion.json names no header, so the old one is used, ``_req``).

    One whose PhotoCraft was just closed does not count: whatever it is handed is lost. A new start gives it ``patience``
    seconds to go, for until then it could take the next PhotoCraft for its own."""
    from roodini_photocraft import starting

    end = time.monotonic() + patience
    while True:
        try:
            info = json.loads((profile / COMPANION_FILE).read_text(encoding="utf-8"))
            with _local.open(_req(info, "/api/ping"), timeout=3) as r:
                said = json.loads(r.read())
        except (OSError, ValueError, KeyError):
            return None
        if not said.get("closing"):
            return info if said.get("ok") else None
        if time.monotonic() >= end:
            return None
        starting.wait(0.2)


def closing(editor: Editor | None, port: int) -> bool:
    """PhotoCraft was closed. Only looks, because the page's threads ask (``Editor.ended`` also finds the one that a
    PhotoCraft started in its own place)."""
    process = editor.process if editor is not None else None
    if process is None:
        return not port_open(port)
    return process.poll() is not None and (process.returncode != 0 or WINDOW_IS_UP in editor.said())


def _req(info: dict, path: str, body: dict | None = None) -> urllib.request.Request:
    header = brand.KEY_HEADER if info.get("header") == brand.KEY_HEADER else brand.LEGACY_KEY_HEADER
    return urllib.request.Request(
        info["base"] + path,
        data=None if body is None else json.dumps(body).encode("utf-8"),
        headers={header: info["key"], "Content-Type": "application/json"},
        method="GET" if body is None else "POST",
    )


def hand_over(info: dict, files: list[str], command: list[str] | None) -> int:
    """Open ``files`` in the running companion's PhotoCraft and bring its bar up."""
    left = []
    for name in files:
        try:
            with _local.open(_req(info, "/api/open", {"path": str(Path(name).resolve())}), timeout=60):
                pass
        except OSError:
            left.append(name)
    if left and command:
        # Outside the folder Roodini's PhotoCraft may read: open them in a PhotoCraft of their own.
        subprocess.Popen([*command, "--new-instance", "--", *left], start_new_session=sys.platform != "win32")
    try:
        with _local.open(_req(info, "/api/show", {"action": "panel"}), timeout=5):
            pass
    except OSError:
        pass
    return 0


# the setup's window -----------------------------------------------------------------------


def setup_script() -> Path | None:
    """What opens the setup's window (first_window.py): in an installed or unzipped Roodini on Windows. None elsewhere, also
    in a checkout and in a build that is installed in another way; there messages say what is wrong."""
    script = HERE.parent / "Roodini setup.pyw"
    there = sys.platform == "win32" and script.is_file() and (HERE.parent / "roodini").is_dir()
    return script if there else None


def open_setup(*args: str) -> bool:
    """Open the setup's window beside this program. False when there is none, or Windows did not start it."""
    script = setup_script()
    if script is None:
        return False
    python = Path(sys.executable).with_name("pythonw.exe")
    try:
        subprocess.Popen([str(python if python.is_file() else sys.executable), str(script), *args], cwd=str(Path.home()),
                         close_fds=True)  # not in Roodini's folder: an update must be able to replace it
        return True
    except OSError as err:
        print("the setup's window did not open:", err)
        return False


def report(profile: Path, state: str, **more: Any) -> None:
    """Note how this start stands (``START_FILE``): joins (after an update), starting, slow, there, silent (PhotoCraft is open and
    does not answer), or why it ended: quits, none (there is no PhotoCraft), open (without Roodini), failed (Roodini itself)."""
    from roodini.shared_files import write_json

    try:
        write_json(profile / START_FILE, {"state": state, "at": time.time(), "pid": os.getpid(), **more})
    except OSError as err:
        print("start.json:", err)


def let_go(args: argparse.Namespace) -> None:
    """A message stands until somebody answers it. Whoever opens Roodini once more meanwhile does not wait for that."""
    turn = getattr(args, "turn", None)
    if turn:
        turn.close()


def not_started(profile: Path, args: argparse.Namespace, state: str, text: str, **more: Any) -> int:
    """This start ends without PhotoCraft. The setup's window says why and has the button that helps; where there is no such
    window, ``text`` does."""
    from roodini_photocraft import starting

    report(profile, state, **more)
    starting.close()
    let_go(args)
    if not args.from_setup and not open_setup("--trouble"):
        tell(brand.NAME, text)
    return 2


def still_to_do(service: Any) -> bool:
    """The setup has parts to load and nobody paused it: the small window goes on with it while PhotoCraft is closed."""
    setup = getattr(service, "setup", None)
    if setup is not None:
        missing = setup.missing()
        setup.leave()
        return missing is True
    from roodini.setup_state import Wish, standing

    app = service.app
    wish = Wish.load(app.paths.base)
    if wish is None or not wish.made or wish.paused or wish.finished:
        return False
    items = standing(wish, app.paths.base, app.catalog, app.settings.comfy_dir)
    return any(item.state not in ("done", "removed") for item in items)


# messages ---------------------------------------------------------------------------------


def tell(title: str, text: str, ask: bool = False) -> bool:
    """A message box when there is no terminal to print to (started from the app menu)."""
    from roodini_photocraft import starting

    starting.close(alone=True)  # the start's own window never stands beside a message
    print(f"{title}: {text}", file=sys.stderr)
    if sys.stderr and sys.stderr.isatty() and not ask:
        return False
    try:
        import tkinter as tk

        from roodini_photocraft import scale, ui

        ui.forget()  # the toolbars' own, when they were here before (updates.hand_over)
        root = tk.Tk(className=brand.NAME)
        root.withdraw()
        scale.setup(root, {})
        try:
            if ask:
                return ui.ask(root, text, "OK", "warn")
            ui.message(root, text, "info")
        finally:
            root.destroy()
            del root
            ui.forget()
    except Exception:  # noqa: BLE001 - no Tk (ComfyUI's embedded Python on Windows)
        if sys.platform == "win32":
            import ctypes

            flags = 0x1 | 0x30 if ask else 0x40  # OK/Cancel with a warning icon, or OK with info
            return ctypes.windll.user32.MessageBoxW(None, text, title, flags | 0x10000) == 1
    return False


def _start_editor_watch(client, watcher, *, background: bool) -> None:
    """Keep the Windows message loop responsive while PhotoCraft starts drawing."""
    from roodini_photocraft import menu

    def prepare():
        # Both operations wait for the editor's frame loop. The optional menu
        # should never prevent the first document status from reaching Canvas.
        try:
            watcher.poll()
        except ControlError:
            pass
        try:
            labels = menu.install(client)
            print("Filter > Plug-ins:", ", ".join(labels) or menu.NONE_ADDED)
        except ControlError as err:  # menu.MenuNotReady: refused for now, as while a PhotoCraft dialog is open
            print("Filter > Plug-ins: not added yet:", err, "- trying again in the background")
            # Never in the way of the first look or the shortcut thread: the watch starts as before.
            threading.Thread(target=menu.keep_installing, args=(client, watcher.stopping), name="Roodini menu",
                             daemon=True).start()

    def setup():
        try:
            prepare()
        finally:
            watcher.start()

    if background:
        threading.Thread(target=setup, name="Roodini editor setup", daemon=True).start()
    else:
        setup()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="roodini-photocraft", description=__doc__.split("\n\n")[0])
    parser.add_argument("files", nargs="*", help="images to open in PhotoCraft")
    parser.add_argument("--photocraft", help="path of the photocraft program (found automatically otherwise)")
    parser.add_argument("--port", type=int, default=7878, help="PhotoCraft control port (default 7878)")
    parser.add_argument("--web-port", type=int, default=0, help="port of the Roodini page (default: any free one)")
    parser.add_argument("--page", action="store_true", help="also open the Roodini page in the browser")
    parser.add_argument("--no-bar", action="store_true", help="no Roodini window; use the page instead")
    parser.add_argument("--no-browser", action="store_true", help=argparse.SUPPRESS)  # older name, no effect
    # The setup's window started this and says itself what happens.
    parser.add_argument("--from-setup", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(JOIN, action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    leave_the_program(args)

    profile = default_profile()
    try:
        return _come_up(args, profile)
    except Exception as err:
        if _undo_update(args, profile, err):
            return 1
        raise


def _come_up(args: argparse.Namespace, profile: Path) -> int:
    """The whole start, up to the end of Roodini: hand the files to one that runs, or be the one."""
    # OpenFill's folder (0.48 and earlier) while this is Roodini's default one: its companion may still run, and the
    # artist's settings in it are copied over once (profiles.prepare). Nothing is made in either folder before that.
    legacy = legacy_profile(profile)
    if profile.is_dir():
        _keep_output(profile)
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "Roodini for PhotoCraft starting", sys.argv[1:])

    from roodini_photocraft import starting

    if _joins(args):  # the update looks on (updates.watch_over), and knows this start by its process from here on
        report(profile, "joins", port=_last_port(profile) or args.port)
    if not args.no_bar and not args.from_setup:
        starting.show(*(starting.AGAIN if _joins(args) else ()))  # at once: PhotoCraft and the toolbars take some seconds
    try:
        command = find_photocraft(args.photocraft)
        # Never a second companion: Roodini's, or OpenFill's still running from its own folder, takes the files.
        running = running_companion(profile, A_MOMENT) or (running_companion(legacy) if legacy is not None else None)
        if running:
            starting.close()  # the running Roodini comes to the front instead
            print("Roodini is already running; handing over.")
            return hand_over(running, args.files, command)
        try:
            profile, moved = profiles.prepare(profile, legacy)
            core_settings(profile)
        except OSError as err:
            return 1 if _undo_update(args, profile, err) else settings_not_copied(err)
        exchange = profile / "exchange"
        exchange.mkdir(parents=True, exist_ok=True)
        _keep_output(profile)
        if moved.line():
            print(moved.line())
        args.turn, running = wait_for_turn(profile)
        if running:
            starting.close()
            return hand_over(running, args.files, command)
        if replaced():
            return start_anew(args, profile)
        try:
            if _updates(profile).undone(BEGAN):  # at this moment: kept versions change places without waiting for anybody's turn
                return start_anew(args, profile)
            if args.turn and _in_vain(args, profile):  # without its turn it does not know whether the one before has ended
                return 1
            code = _start(args, profile, exchange, command, legacy=legacy if legacy != profile else None)
            if not getattr(args, "up", False):
                _updates(profile).ends()
            return code
        except Exception as err:
            if _undo_update(args, profile, err):
                return 1
            if setup_script() is None:
                raise
            import traceback

            traceback.print_exc()  # into companion.log, whose end the setup's window shows
            return not_started(profile, args, "failed", f"Roodini did not start: {err}")
        finally:
            if args.turn:
                args.turn.close()
    finally:
        starting.close()


def _updates(profile: Path) -> Any:
    from roodini_photocraft import updates

    return updates.Updates(profile, updates.place())


def _in_vain(args: argparse.Namespace, profile: Path) -> bool:
    """The first starts of a new version ended without a word, so nobody could undo the update there. It is done here."""
    from roodini_photocraft.updates import TWICE

    return _updates(profile).begins() and _undo_update(args, profile, RuntimeError(TWICE))


def _undo_update(args: argparse.Namespace, profile: Path, err: Exception) -> bool:
    """An update has just put this version in the place of another (updates.py), and it does not come up: that one comes back."""
    import traceback

    from roodini_photocraft import starting

    try:
        mine = _updates(profile)
        if mine.undone(BEGAN):  # the update's helper, or another start, was quicker
            start_anew(args, profile)
        else:
            if not mine.first_run or (running_companion(profile) or {}).get("pid", os.getpid()) != os.getpid():
                return False  # nothing new, or it is up: only this start, a second one, went wrong
            traceback.print_exception(err)
            starting.close()
            with contextlib.suppress(OSError):
                (profile / COMPANION_FILE).unlink()  # it may take a moment to end, and nobody is to hand over to it meanwhile
            if not mine.undo(str(err) or repr(err), clicked=not _joins(args)):
                return False
    except Exception:  # noqa: BLE001 - then what is wrong is said as at any other start
        traceback.print_exc()
        return False
    threading.Thread(target=_end_soon, args=(2.0, mine), name="Roodini ends", daemon=True).start()
    return True


def wait_for_turn(profile: Path, patience: float = 120.0) -> tuple[IO[bytes] | None, dict | None]:
    """(the lock of the one that is starting, None), or (None, the companion of another start that came first)."""
    from roodini.shared_files import held, hold
    from roodini_photocraft import places, starting

    end, works = time.monotonic() + patience, None
    while True:
        try:
            lock = hold(profile / STARTING_LOCK, 0.05)
            if lock is None and works is None:
                works = _locks_work(profile)
        except OSError:
            return None, None
        if lock is not None or works is False or time.monotonic() > end:
            running = running_companion(profile)  # the one before had the turn until it was up, and is up now
            updating = (lock is not None and time.monotonic() < end
                        and (held(profile / places.UPDATE_LOCK) or held(profile / places.HELPER_LOCK)))
            if lock is not None and (running or updating):
                lock.close()
            if not updating or running:
                return (None, running) if running else (lock, None)
            starting.wait(0.3)  # an update is at work (updates.py). It needs the turn, and opens Roodini when it is done
            continue
        running = running_companion(profile)
        if running:
            return None, running
        starting.wait(0.5)


def leave_the_program(args: argparse.Namespace) -> None:
    """The icon on Windows starts this in the program's own folder, and whatever this starts (the AI engine, ssh) would work in
    there as well. Windows moves no folder that somebody works in, and an update has to (install.trade)."""
    try:
        args.here = os.getcwd()
    except OSError:  # somebody has deleted the folder their terminal is in
        args.here = None
        return
    program = HERE.parent
    if program.name == "app" and Path(args.here).resolve().is_relative_to(program):
        args.files = [os.path.abspath(name) for name in args.files]
        os.chdir(Path.home())


def start_anew(args: argparse.Namespace, profile: Path) -> int:
    """Another version has come here while this start waited (``replaced``): that one goes on. Whoever has put it here opens it for
    a start that nobody has clicked for. Nothing is loaded here, for it would be the other one's."""
    let_go(args)
    print("Another version of Roodini is installed by now", "and opened from there." if _joins(args) else "and goes on.")
    if not _joins(args):
        subprocess.Popen([sys.executable, *sys.orig_argv[1:], *for_an_earlier_one(profile)], cwd=getattr(args, "here", None),
                         close_fds=True, start_new_session=sys.platform != "win32")
    return 0


def for_an_earlier_one(profile: Path) -> list[str]:
    """Up to 0.56.0 a start gives up its first call after half a second, and on a busy computer that one takes longer. So it gets
    another port to look at first: its second call is the one to the PhotoCraft that is open (``START_FILE``), and a quick one."""
    port = _last_port(profile)
    return ["--port", str(free_port(port + 1))] if port and port_open(port) else []


def replaced() -> bool:
    """An update has put another version in the place of this one while this start waited for its turn (updates.py). What is
    loaded from now on would not fit what is loaded already, so nothing is loaded here to find that out. Nor would a start with a
    damaged file get as far as the window that says so. Where several versions are kept, this one's own files are as they were,
    but what has started it starts another one by now."""
    from roodini_photocraft import places  # it is loaded already

    try:
        here = re.search(r"""__version__[^=\n]*=\s*["']([^"'\n]+)["']""", (HERE / "__init__.py").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if here is None or here[1] != __version__:
        return here is not None
    if HERE.parent.parent.name != places.KEPT:
        return False
    from roodini_photocraft import versions

    where = versions.layout(HERE.parent)
    return where is not None and where.leads_elsewhere(sys.argv[0])


def _locks_work(folder: Path) -> bool:
    """A home folder on another computer may know no locks. Then nobody can be waited for."""
    from roodini.shared_files import hold

    probe = folder / f"starting-{os.getpid()}.lock"
    lock = hold(probe, 0)
    if lock is not None:
        lock.close()
    probe.unlink(missing_ok=True)
    return lock is not None


def core_settings(profile: Path) -> None:
    """The core's settings folder in ``profile`` (roodini/), copied from OpenFill's on the first start of this version
    (roodini.legacy). Raises OSError when that copy failed, before anything could load or save settings. Then a
    Hugging Face key an older version kept in config.json moves into the key store (roodini.key_store), before any
    settings load."""
    from roodini import key_store
    from roodini.config import Paths

    key_store.first_start(Paths.for_profile(profile).base)


# Shown when the artist's settings could not be copied: Roodini then starts nothing, so it never runs with blank
# defaults in place of their settings.
NOT_COPIED = (
    "{name} could not copy your {old} settings, so it did not start.\n\n"
    "Nothing was changed: your {old} settings, keys, saved computers and ratings are as they were.\n\n"
    "Make sure the disk has free space and that no other program (a backup or sync tool, say) is using your "
    "settings folder, then start {name} again.\n\n"
    "Details: {details}"
)


def settings_not_copied(err: OSError) -> int:
    """Tell the artist that their settings could not be copied (NOT_COPIED) and stop: exit code 1, no traceback."""
    text = NOT_COPIED.format(name=brand.NAME, old=brand.LEGACY_NAME, details=str(err) or type(err).__name__)
    tell(f"{brand.NAME} did not start", text)
    return 1


SETTINGS_BACK = "Roodini could not read your settings, so it uses the ones of your last start."
SETTINGS_NEW = "Roodini could not read your settings and starts with new ones."


def settings_to_start_with(config: Path) -> tuple[Any, str]:
    """The settings, and what to tell the artist when their file could not be read (Settings.load moves it aside). The
    copy of the last start then takes its place. Without it Roodini would take this computer for a new one: their own
    computers gone, and a card that offers to set up the AI on this one."""
    from roodini.config import Settings

    last, settings = config.with_name(config.name + ".last-start"), Settings.load(config)
    try:
        if not getattr(settings, "load_problem", None):
            if config.is_file():
                kept = json.loads(config.read_text(encoding="utf-8"))
                kept.pop("hf_token", None)  # an old file can still hold it: it belongs in the key store and nowhere else
                last.touch(mode=0o600)  # nobody else on this computer reads it, as with the settings themselves
                last.write_text(json.dumps(kept, indent=2), encoding="utf-8")
            return settings, ""
        if config.exists():
            return settings, ""  # it could not be opened, or not be moved: nothing is saved over it (the log has why)
        if last.is_file():
            config.touch(mode=0o600)
            shutil.copyfile(last, config)
            settings = Settings.load(config)
            if not settings.load_problem:
                return settings, SETTINGS_BACK
    except (OSError, ValueError) as err:
        print("The settings could not be put back, or no copy be made:", err)
        if not getattr(settings, "load_problem", None):
            return settings, ""  # they were read: only the copy for another day is missing
    return settings, SETTINGS_NEW


def _tell_on_the_bar(bar, text: str) -> None:
    """A notice as soon as the toolbars show. On Tk's thread, also before its loop runs."""
    if bar.canvas_bars.active and not bar.canvas_waiting:
        bar.canvas_bars.notice(text)
    else:
        bar.root.after(1000, _tell_on_the_bar, bar, text)


def _keep_output(profile: Path) -> None:
    """Started from the app menu: keep what would go to a terminal in the profile's companion.log (once)."""
    if sys.stdout and sys.stdout.isatty():
        return
    current = getattr(sys.stdout, "name", None)
    path = profile / "companion.log"
    if current is not None and str(current) == str(path):
        return
    try:
        log = open(path, "a", buffering=1, encoding="utf-8")  # noqa: SIM115
    except OSError:
        return
    sys.stdout = sys.stderr = log


def _start(args: argparse.Namespace, profile: Path, exchange: Path, command: list[str] | None,
           legacy: Path | None = None) -> int:
    """The start after ``main`` found no running Roodini: PhotoCraft, the companion, the toolbars."""
    from roodini.config import Paths
    from roodini_photocraft import starting

    startup_settings, settings_told = settings_to_start_with(Paths.for_profile(profile).config)

    def first_connection() -> None:
        # Still open the companion so the user can select an available
        # source or retry Check. Never silently route to another computer.
        from roodini_photocraft.comfy_connection import ensure_connection

        try:
            ensure_connection(startup_settings.active_url, profile, source_id=startup_settings.fibo_source)
        except Exception as err:  # noqa: BLE001 - the toolbars say what it found
            print("Selected FIBO source is unavailable:", err)

    def connect_in_background() -> None:
        """The selected computer's first connection, off the start-up path: PhotoCraft opens at once, and the bars
        say "connecting…" until the attempt ends (comfy_connection.attempting)."""
        if startup_settings.remote_fibo:
            threading.Thread(target=first_connection, name="Roodini first connection", daemon=True).start()

    def has_its_turn() -> int | None:
        """None: nobody else has come first, and this start goes on. Otherwise its exit code."""
        args.turn, running = wait_for_turn(profile)
        if running:
            return hand_over(running, args.files, command)
        return start_anew(args, profile) if replaced() else None

    def asked(text: str) -> int | None:
        """The person reads ``text`` and presses OK: None, and this start goes on. Otherwise its exit code."""
        let_go(args)
        _updates(profile).ends()  # it stands there and asks, and that is no end without a word (Updates.begins)
        return has_its_turn() if tell(brand.NAME, text, ask=True) else 1

    token = profile / "control.token"
    found = _open_already(args, profile, token, exchange, legacy, command, asked)
    if isinstance(found, int):
        return found
    attached, taken = found
    if not getattr(args, "turn", None):  # it did not wait for ever (wait_for_turn). Whoever had the turn may be up by now
        code = has_its_turn()
        if code is not None:
            return code
    editor = None
    if attached is not None:
        client, exchange, whose = attached
        read_root = read_root_for(exchange)
        its = _photocraft_at(client.port, command)
        print(f"Attached to the PhotoCraft on port {client.port}{whose}{f', process {its}' if its else ''}.")
        if its:  # from here on it is watched like one that was launched here, without a word to it
            editor = Editor(Running(its), client.port, profile / "photocraft.log", 0)
        connect_in_background()
        for name in args.files:
            try:
                client.call("app.open", path=os.path.relpath(Path(name).resolve(), read_root).replace(os.sep, "/"))
            except (ControlError, ValueError) as err:
                print(f"could not open {name}: {err}")
    elif _joins(args):
        print("There is no PhotoCraft to join any more.")
        return 0  # whoever closed it meanwhile did not want to see it again
    else:
        if command is None:
            return not_started(profile, args, "none", "PhotoCraft was not found. Install it from "
                               "https://github.com/storytold/photocraft/releases and open Roodini again.")
        if args.from_setup and plain_photocraft_running():
            return not_started(profile, args, "open", "")  # that window waits until it is closed
        while plain_photocraft_running():
            code = asked("PhotoCraft is already open without Roodini.\n\nSave your work and close PhotoCraft, then press OK "
                         "to open it again with Roodini.")
            if code is not None:
                return code
        read_root = read_root_for(exchange)
        editor = start_photocraft(args, profile, command, token, read_root, exchange, connect_in_background, taken)
        if isinstance(editor, int):
            return editor
        client = ControlClient(editor.port, token)
    process = editor.process if editor is not None else None

    from roodini_photocraft import menu, updates
    from roodini_photocraft.service import Service
    from roodini_photocraft.web import Api, serve

    bridge = PhotoCraftBridge(client, exchange, profile, read_root=read_root)
    service = Service(client, bridge)
    service.updates = updates.Updates(profile, updates.place())
    args.up = True
    api = Api(service)
    over = threading.Event()
    api.closing = lambda: over.is_set() or closing(editor, client.port)
    server, url = serve(api, args.web_port)
    base, key = url.split("/?key=")
    (profile / "page-url.txt").write_text(url + "\n", encoding="utf-8")

    holder: dict = {}

    def picked(action: str) -> None:
        bar = holder.get("bar")
        if bar is not None:
            bar.call_soon(bar.show, action)
        else:
            api.pick(action)  # the page switches to it on its next look

    watcher = menu.Watcher(client, picked)
    service.watcher = watcher
    watcher.on_view = service.follow_results  # the results card follows Undo, Redo, Save As and a closed picture
    watcher.on_ui = service.follow_view  # the artist's own outline, tool and selection win over Roodini's
    client.on_wait = watcher.set_waiting
    watcher.result_groups = service.bridge.result_groups  # a layer chosen in Roodini's folder counts as the folder
    service.bridge.lies = lambda: watcher.snapshot().get("view")  # a helper copy is shown where the picture lies
    api.on_show = picked
    bar = None
    if not args.no_bar:
        try:
            from roodini_photocraft.bar import Bar

            editor_pid = process.pid if process is not None else None
            starting.close()  # the toolbars' own window comes now
            bar = holder["bar"] = Bar(service, watcher, url, profile, api=api, editor_pid=editor_pid)
            service.ui_call = bar.call_soon  # a garbage collection after a large run runs on the Tk thread
            if settings_told:
                bar.root.after(1000, _tell_on_the_bar, bar, settings_told)
        except Exception as err:  # noqa: BLE001 - no Tk or no display: use the page
            import traceback

            if service.updates.first_run and service.updates.notes.get("bars"):
                raise  # the version before this update had its toolbars here
            traceback.print_exc()
            print("no Roodini window (", err, "); using the page")
            bar = None
    _start_editor_watch(client, watcher, background=sys.platform == "win32" and bar is not None)
    session = {"pid": os.getpid(), "base": base, "key": key}
    (profile / COMPANION_FILE).write_text(json.dumps({**session, "header": brand.KEY_HEADER}), encoding="utf-8")
    told_legacy = _tell_legacy(legacy, session)
    print(f"Roodini for PhotoCraft is running: {url}")
    service.warm_up(anew=service.updates.first_run)
    service.updates.watch()
    # It may wait some seconds for the small window to let go.
    threading.Thread(target=service.setup.start, name="Roodini setup start", daemon=True).start()
    if brand.env("NO_BROWSER"):
        pass  # tests and headless use: the address is in page-url.txt
    elif args.page or bar is None:
        open_panel(url + "#fill")

    report(profile, "there", port=client.port if isinstance(client.port, int) else args.port)
    if getattr(args, "turn", None):
        args.turn.close()  # from here on a second start finds this one and hands its pictures over

    def alive() -> bool:
        if service.updates.leaving:
            return False  # PhotoCraft stays open, and the new version attaches to it
        if editor is not None and editor.process is not None:
            if editor.ended():
                return False
            if editor.process is None and bar is not None:  # it started itself again: its window is found by its name
                bar.tether.editor_pid = None
            return True
        return client.alive()

    quits = False
    try:
        if bar is not None:
            quits = bar.run(alive, editor_pid=editor_pid)
        else:
            while alive():
                time.sleep(1.0)
        service.updates.is_up()  # also when that was only a moment: it came to an end in good order
        print("Roodini ends for its update." if service.updates.leaving
              else "Roodini was closed; PhotoCraft stays open." if quits else "PhotoCraft was closed; Roodini stops too.")
    except KeyboardInterrupt:
        pass
    finally:
        over.set()
        service.leave_view()  # closing while results wait puts the selection outline back, and the artist's tool
        watcher.stop()
        server.shutdown()
        try:  # its own note, not that of a Roodini that was opened meanwhile, while a large picture was still being saved
            if json.loads((profile / COMPANION_FILE).read_text(encoding="utf-8")).get("pid") == os.getpid():
                (profile / COMPANION_FILE).unlink()
        except (OSError, ValueError, AttributeError):
            pass
        if told_legacy:
            _untell_legacy(legacy)
    if getattr(bar, "not_saved", ""):
        tell(brand.NAME, bar.not_saved)  # the toolbars are gone, and nobody else says it
    goes_on = not service.updates.leaving and _still_loads(service)
    if bar is not None and setup_script() is not None and not service.updates.leaving:
        try:
            goes_on = (still_to_do(service) and open_setup("--still")) or goes_on
        except Exception as err:  # noqa: BLE001 - PhotoCraft is closed; the setup goes on at the next start
            print("the small window was not opened:", err)
    # The setup's window, and whoever loads a model on, run from the files that would be replaced: then it waits for another day.
    if not goes_on and service.updates.hand_over(bars=bar is not None):
        threading.Thread(target=_end_soon, name="Roodini ends", daemon=True).start()
    return 0


def _still_loads(service: Any) -> bool:
    """A model is on its way. It comes to its end without PhotoCraft (the task worker)."""
    try:
        return bool(service.app.server.task_worker_alive())
    except Exception as err:  # noqa: BLE001 - nothing that would keep Roodini from ending
        print("nobody knows whether something still loads:", err)
        return False


def _end_soon(seconds: float = 10.0, _holds: Any = None) -> None:
    """An update waits for the end of this process, and no thread that is still busy with something may hold it up. ``_holds``: what
    holds a lock until then."""
    time.sleep(seconds)
    os._exit(0)


def _joins(args: argparse.Namespace) -> bool:
    return getattr(args, "join", False)


SILENT = ("PhotoCraft is open, but it does not answer Roodini.\n\nYour pictures are still in it. If PhotoCraft asks you something, "
          "answer that first. Then press OK to try again.\n\nIf PhotoCraft does not react to a click either, give it a few more minutes: "
          "the computer may be very busy. If it still does nothing, end it and open Roodini again. What you have not saved is lost then.")
NOT_OURS = ("Roodini could not connect to the PhotoCraft that is open.\n\nSave your work and close PhotoCraft, then open Roodini "
            "again.")


def _open_already(args: argparse.Namespace, profile: Path, token: Path, exchange: Path, legacy: Path | None, command: list[str] | None,
                  asked: Callable[[str], int | None]) -> tuple[tuple[ControlClient, Path, str] | None, bool] | int:
    """(the PhotoCraft of ours that is open, as ``attach`` has it, or None; whether another program has PhotoCraft's usual port), or
    the exit code when this start ends here. A PhotoCraft that is there and says nothing is busy, and waited for: a second one beside
    it would have none of its pictures."""
    from roodini_photocraft import starting

    end, heard = time.monotonic() + SLOW, ""
    while True:
        left = _last_port(profile) or args.port
        its, silent, taken, other = 0, False, False, False
        for port in (left,) if _joins(args) else dict.fromkeys((left, args.port)):
            began = time.monotonic()
            if not starting.meanwhile(port_open, port):
                continue
            try:
                found = starting.meanwhile(attach, port, token, exchange, legacy)
                if found is not None:
                    print(f"Port {port}: PhotoCraft answered after {time.monotonic() - began:.1f} s.")
                    return found, False
                other = True
            except NoWord as err:
                its = _photocraft_at(port, command)
                if not heard:  # once, for the log: it is asked again every half second
                    heard = f"PhotoCraft (process {its})" if its else "somebody"
                    print(f"Port {port}: {heard} is there and said nothing for {time.monotonic() - began:.1f} s: {err}")
                silent = bool(its) or _joins(args)
                if silent:
                    if not args.no_bar and not args.from_setup:
                        starting.show(*starting.WAITS)
                    break
            taken = taken or port == args.port
        if not silent:
            if other and _joins(args):
                report(profile, "silent", port=left)
                let_go(args)
                tell(brand.NAME, NOT_OURS)
                return 2
            return None, taken
        if time.monotonic() > end:
            report(profile, "slow" if args.from_setup else "silent", port=left, photocraft=its)
            end = float("inf")
            if not args.from_setup:  # that window says it itself, and this start goes on waiting
                code = asked(SILENT)
                if code is not None:
                    return code
                end = time.monotonic() + SLOW
                if not args.no_bar:
                    starting.show(*starting.WAITS)
        starting.wait(0.5)


def _photocraft_at(port: int, command: list[str] | None) -> int:
    """The process of the PhotoCraft that listens on ``port``; 0 when it is another program, or nobody can tell."""
    from roodini.supervisor import listener, pid_alive, process_name

    if sys.platform == "darwin":
        from roodini_photocraft.mac_shortcut import attached_editor_pid

        pid = attached_editor_pid(port, command) or 0
    else:
        pid = listener(port)
        if "photocraft" not in (process_name(pid) or ""):
            return 0
    return pid if pid_alive(pid) else 0


class Running:
    """A PhotoCraft that this start has not launched, by its process: as much of a Popen as ``Editor`` asks for."""

    def __init__(self, pid: int) -> None:
        self.pid, self.returncode = pid, None

    def poll(self) -> int | None:
        from roodini.supervisor import pid_alive

        if self.returncode is None and not pid_alive(self.pid):
            self.returncode = 1  # nobody can say with what it ended, and it does not start itself again by now
        return self.returncode


class NoWord(Exception):
    """Somebody has the port and says nothing: a PhotoCraft that is busy, or another program."""


def attach(port: int, token: Path, exchange: Path, legacy: Path | None) -> tuple[ControlClient, Path, str] | None:
    """A PhotoCraft of ours that listens on ``port`` already: its client, the folder it may write to, and whose it is for the
    log. None when another program does, ``NoWord`` when nobody says anything."""
    client = _known(port, token)
    if client is not None:
        return client, exchange, ""
    # A PhotoCraft OpenFill (0.48) started: its token and the exchange folder it may write to are OpenFill's.
    theirs = attach_legacy(port, legacy)
    return None if theirs is None else (*theirs, ", which OpenFill 0.48 started")


def _known(port: int, token: Path) -> ControlClient | None:
    """The client of a PhotoCraft that listens on ``port`` and accepts ``token``, None when another program answers there, whatever
    it says. ``NoWord`` when nobody takes the call, or takes it and never says a word. PhotoCraft accepts the token also while it is
    busy with something else, and whoever does that is ours."""
    client = ControlClient(port, token)
    patience, client.timeout = client.timeout, PATIENT
    try:
        client._connect()
        return client
    except (NotReached, OSError) as err:
        raise NoWord(str(err) or type(err).__name__) from err
    except (ControlError, ValueError, AttributeError):
        return None
    finally:
        client.close()
        client.timeout = patience  # for its later answers


class Editor:
    """The PhotoCraft this start launched, or joined. ``process`` is None once it has started itself again (``RESTARTS_ITSELF``):
    from then on it is known by its port."""

    def __init__(self, process: subprocess.Popen | Running, port: int, log: Path, since: int) -> None:
        self.process: subprocess.Popen | Running | None = process
        self.port, self.log, self.since = port, log, since
        self._began, self._over = time.monotonic(), 0.0

    def said(self) -> str:
        """What it wrote to its log since it was started."""
        try:
            with open(self.log, "rb") as f:
                f.seek(self.since)
                return f.read(1 << 20).decode("utf-8", "replace")
        except OSError:
            return ""

    def ended(self) -> bool:
        """It is over, and it has not started itself again."""
        if self.process is None or self.process.poll() is None:
            return False
        if self.process.returncode != 0:
            return True
        was_up = WINDOW_IS_UP in self.said()  # read first: the other one may write it while the port is looked at
        if port_open(self.port, QUICK):
            self.process = None
            return False
        if was_up or time.monotonic() - self._began > AT_ITS_START:
            return True  # its window was there, and the person closed it
        self._over = self._over or time.monotonic()
        return time.monotonic() - self._over > RESTARTS_ITSELF


def start_photocraft(args: argparse.Namespace, profile: Path, command: list[str], token: Path, read_root: Path,
                     exchange: Path, launched: Callable[[], None], taken: bool) -> Editor | int:
    """PhotoCraft with its control channel open, or the exit code when it cannot be started. One that ends at once is started
    once more: after a crash of the graphics driver it picks a safer way by itself. ``taken``: another program has the usual
    port."""
    log = profile / "photocraft.log"
    port = free_port(args.port + 1) if taken or not can_listen(args.port) else args.port
    if port != args.port:
        print(f"Port {args.port} belongs to another program; PhotoCraft listens on {port}.")
    first = _size(log)
    editor = None
    for again in (False, True):
        print("Starting PhotoCraft:", " ".join(command))
        since = _size(log)
        editor = Editor(launch(command, port, token, read_root, exchange, args.files, log), port, log, since)
        report(profile, "starting", photocraft=_pid(editor.process), log=first, port=port)
        if not again:
            launched()
        there = _wait_for(editor, token, profile, args, first)
        if there is not False:
            return editor if there else 2
        said = editor.said()
        print(f"PhotoCraft closed right away (code {editor.process.returncode}){'' if again else '; once more'}.")
        if "failed to bind" in said:
            port = free_port(port + 1)
        if "cannot configure control authentication" in said:
            token.unlink(missing_ok=True)  # a damaged one; PhotoCraft writes a new one
    return not_started(profile, args, "quits", f"PhotoCraft closed right away (code {editor.process.returncode}). See {log}.",
                       code=editor.process.returncode, log=first)


def _wait_for(editor: Editor, token: Path, profile: Path, args: argparse.Namespace, first: int) -> bool | None:
    """True when PhotoCraft listens, False when it ended, None when nobody waits any longer (without the setup's window)."""
    from roodini_photocraft import starting

    end, told = time.monotonic() + SLOW, False
    while True:
        if editor.ended():
            return False
        # On a busy computer a call may take longer than anybody waits here. Then PhotoCraft's own word for it does.
        if token.is_file() and (port_open(editor.port, QUICK) or WINDOW_IS_UP in editor.said()):
            return True
        if not told and time.monotonic() > end:
            told = True
            report(profile, "slow", photocraft=_pid(editor.process), log=first, port=editor.port)
            starting.close()
            if not args.from_setup and not open_setup("--trouble"):
                let_go(args)
                tell("Roodini", "PhotoCraft did not start its control channel within a minute.")
                return None
        starting.wait(0.25)  # the start's window keeps drawing


def _last_port(profile: Path) -> int:
    """Where the last start reached PhotoCraft: that one may still be open, with a Roodini that ended before it."""
    from roodini.shared_files import read_json

    port = read_json(profile / START_FILE).get("port")
    return port if isinstance(port, int) and 0 < port < 65536 else 0


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _pid(process: Any) -> int:
    pid = getattr(process, "pid", 0)
    return pid if isinstance(pid, int) else 0


def attach_legacy(port: int, legacy: Path | None) -> tuple[ControlClient, Path] | None:
    """A PhotoCraft that OpenFill (0.48) started and still runs holds OpenFill's control token, and may read and write
    only in OpenFill's exchange folder: the client for it and that folder, when its token answers; else None. The
    token is read where it is, never copied."""
    if legacy is None or not (legacy / "control.token").is_file():
        return None
    client = _known(port, legacy / "control.token")
    return None if client is None else (client, legacy / "exchange")


def _tell_legacy(legacy: Path | None, session: dict) -> bool:
    """Say in OpenFill's folder too that this companion runs, as 0.48 wrote it (no header: 0.48 sends its own, which
    the page accepts): a launcher of 0.48, started after going back, then hands its files over instead of starting a
    second companion. Only into a folder that is there; only this session's file, removed again at the end."""
    if legacy is None or not legacy.is_dir():
        return False
    try:
        (legacy / COMPANION_FILE).write_text(json.dumps(session), encoding="utf-8")
        return True
    except OSError:
        return False


def _untell_legacy(legacy: Path | None) -> None:
    """Remove ``_tell_legacy``'s file, unless a companion of 0.48 wrote its own there since."""
    if legacy is None:
        return
    path = legacy / COMPANION_FILE
    try:
        if json.loads(path.read_text(encoding="utf-8")).get("pid") == os.getpid():
            path.unlink()
    except (OSError, ValueError, AttributeError):
        pass


if __name__ == "__main__":
    raise SystemExit(main())
