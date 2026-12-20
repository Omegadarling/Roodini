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
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The shared Roodini core: next to this package in a release, in gimp-roodini/ (gimp-openfill/ before) in the repo.
for candidate in (HERE.parent, HERE.parent.parent / "gimp-roodini", HERE.parent.parent / "gimp-openfill"):
    if (candidate / "roodini" / "app.py").is_file() and str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from roodini_photocraft import brand, profiles  # noqa: E402
from roodini_photocraft.bridge import PhotoCraftBridge, default_profile  # noqa: E402
from roodini_photocraft.control import ControlClient, ControlError  # noqa: E402
from roodini_photocraft.profiles import legacy_profile  # noqa: E402

FLATPAK_ID = "ai.storyteller.photocraft"
COMPANION_FILE = "companion.json"


def find_photocraft(explicit: str | None) -> list[str] | None:
    """The command that starts PhotoCraft, or None."""
    if explicit:
        return [explicit]
    env = os.environ.get("PHOTOCRAFT_BIN")
    if env:
        return [env]
    found = shutil.which("photocraft")
    if found:
        return [found]
    home = Path.home()
    if sys.platform == "darwin":
        # Finder-launched apps should not search protected Desktop/Downloads folders.
        for folder in (Path("/Applications"), home / "Applications"):
            for name in ("PhotoCraft", "photocraft"):
                binary = folder / "PhotoCraft.app/Contents/MacOS" / name
                if binary.is_file() and os.access(binary, os.X_OK):
                    return [str(binary)]
        return None
    candidates = [
        Path("/usr/bin/photocraft"),
        Path("/opt/photocraft/bin/photocraft"),
        home / ".local" / "bin" / "photocraft",
    ]
    folders = (
        *(home / ".local" / "share" / name for name in (profiles.DATA_DIRNAME, *profiles.LEGACY_DATA_DIRNAMES)),
        home / "Applications",
        home / "Downloads",
        home / ".local" / "bin",
        home / "Desktop",
    )
    for folder in folders:
        if folder.is_dir():
            candidates += sorted(folder.glob("photocraft-*/bin/photocraft"), reverse=True)
            candidates += sorted(folder.glob("photocraft-*.AppImage"), reverse=True)
    if sys.platform == "win32":
        local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
        installed = _registry_install_dir()
        if installed:
            candidates.append(Path(installed) / "photocraft.exe")
        candidates += [
            Path(os.environ.get("PROGRAMFILES") or r"C:\Program Files") / "PhotoCraft" / "photocraft.exe",
            local / "Programs" / "PhotoCraft" / "photocraft.exe",
        ]
        for folder in (home / "Downloads", home / "Desktop", home / "Documents", home, Path("C:/"), Path("C:/AI")):
            if folder.is_dir():  # the portable zip, unpacked
                candidates += sorted(folder.glob("photocraft*/photocraft.exe"), reverse=True)
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return [str(path)]
    if shutil.which("flatpak"):
        r = subprocess.run(["flatpak", "info", FLATPAK_ID], capture_output=True, text=True)
        if r.returncode == 0:
            return ["flatpak", "run", FLATPAK_ID]
    return None


def _registry_install_dir() -> str | None:
    """Where PhotoCraft's Windows installer put it (HKLM\\Software\\PhotoCraft InstallDir)."""
    try:
        import winreg

        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(
                    winreg.HKEY_LOCAL_MACHINE, r"Software\PhotoCraft", 0, winreg.KEY_READ | view
                ) as key:
                    return str(winreg.QueryValueEx(key, "InstallDir")[0])
            except OSError:
                continue
    except ImportError:
        pass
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
    the lock on ``instance.lock`` in its settings folder."""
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


def port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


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


def running_companion(profile: Path) -> dict | None:
    """The companion already running for this profile (its page address), if it answers: Roodini's, or OpenFill's
    0.48 in its own folder (its companion.json names no header, so the old one is used, ``_req``)."""
    try:
        info = json.loads((profile / COMPANION_FILE).read_text(encoding="utf-8"))
        with urllib.request.urlopen(_req(info, "/api/ping"), timeout=3) as r:
            if json.loads(r.read()).get("ok"):
                return info
    except (OSError, ValueError, KeyError):
        pass
    return None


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
            with urllib.request.urlopen(_req(info, "/api/open", {"path": str(Path(name).resolve())}), timeout=60):
                pass
        except OSError:
            left.append(name)
    if left and command:
        # Outside the folder Roodini's PhotoCraft may read: open them in a PhotoCraft of their own.
        subprocess.Popen([*command, "--new-instance", "--", *left], start_new_session=sys.platform != "win32")
    try:
        with urllib.request.urlopen(_req(info, "/api/show", {"action": "panel"}), timeout=5):
            pass
    except OSError:
        pass
    return 0


# messages ---------------------------------------------------------------------------------


def tell(title: str, text: str, ask: bool = False) -> bool:
    """A message box when there is no terminal to print to (started from the app menu)."""
    from roodini_photocraft import starting

    starting.close()  # the start's own window never stands beside a message
    print(f"{title}: {text}", file=sys.stderr)
    if sys.stderr and sys.stderr.isatty() and not ask:
        return False
    try:
        import tkinter as tk

        from roodini_photocraft import ui

        root = tk.Tk(className=brand.NAME)
        root.withdraw()
        try:
            if ask:
                return ui.ask(root, text, "OK", "warn")
            ui.message(root, text, "info")
        finally:
            root.destroy()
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
            print("Filter > Plug-ins:", ", ".join(labels) or "(this PhotoCraft has no plug-ins)")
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
    args = parser.parse_args(argv)

    profile = default_profile()
    # OpenFill's folder (0.48 and earlier) while this is Roodini's default one: its companion may still run, and the
    # artist's settings in it are copied over once (profiles.prepare). Nothing is made in either folder before that.
    legacy = legacy_profile(profile)
    if profile.is_dir():
        _keep_output(profile)
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "Roodini for PhotoCraft starting", sys.argv[1:])

    from roodini_photocraft import starting

    if not args.no_bar:
        starting.show()  # at once: PhotoCraft and the toolbars take some seconds
    try:
        command = find_photocraft(args.photocraft)
        # Never a second companion: Roodini's, or OpenFill's still running from its own folder, takes the files.
        running = running_companion(profile) or (running_companion(legacy) if legacy is not None else None)
        if running:
            starting.close()  # the running Roodini comes to the front instead
            print("Roodini is already running; handing over.")
            return hand_over(running, args.files, command)
        try:
            profile, moved = profiles.prepare(profile, legacy)
            core_settings(profile)
        except OSError as err:
            return settings_not_copied(err)
        exchange = profile / "exchange"
        exchange.mkdir(parents=True, exist_ok=True)
        _keep_output(profile)
        if moved.line():
            print(moved.line())
        return _start(args, profile, exchange, command, legacy=legacy if legacy != profile else None)
    finally:
        starting.close()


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
    from roodini.config import Paths, Settings
    from roodini_photocraft import starting

    startup_settings = Settings.load(Paths.for_profile(profile).config)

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

    token = profile / "control.token"
    read_root = read_root_for(exchange)
    client = ControlClient(args.port, token)
    process = None
    if port_open(args.port):
        try:
            client.call("ui.inspect")
            print(f"Attached to the PhotoCraft on port {args.port}.")
            connect_in_background()
        except ControlError:
            attached = attach_legacy(args.port, legacy)
            if attached is None:
                tell(
                    "Roodini",
                    f"Something else is using port {args.port}. Close it, or start Roodini with --port and a free one.",
                )
                return 2
            # A PhotoCraft OpenFill (0.48) started: its token and the exchange folder it may write to are OpenFill's.
            client, exchange = attached
            read_root = read_root_for(exchange)
            print(f"Attached to the PhotoCraft on port {args.port}, which OpenFill 0.48 started.")
            connect_in_background()
        for name in args.files:
            try:
                client.call("app.open", path=os.path.relpath(Path(name).resolve(), read_root).replace(os.sep, "/"))
            except (ControlError, ValueError) as err:
                print(f"could not open {name}: {err}")
    else:
        if command is None:
            tell(
                "Roodini",
                "PhotoCraft was not found. Install it from https://github.com/storytold/photocraft/releases "
                "and open Roodini again.",
            )
            return 2
        while plain_photocraft_running():
            if not tell(
                "Roodini",
                "PhotoCraft is already open without Roodini.\n\nSave your work and close PhotoCraft, then press OK "
                "to open it again with Roodini.",
                ask=True,
            ):
                return 1
        print("Starting PhotoCraft:", " ".join(command))
        process = launch(command, args.port, token, read_root, exchange, args.files, profile / "photocraft.log")
        connect_in_background()
        for _ in range(240):
            if port_open(args.port) and token.is_file():
                break
            if process.poll() is not None:
                tell(
                    "Roodini",
                    f"PhotoCraft closed right away (code {process.returncode}). See {profile / 'photocraft.log'}.",
                )
                return 2
            starting.wait(0.25)  # the start's window keeps drawing
        else:
            tell("Roodini", "PhotoCraft did not start its control channel within a minute.")
            return 2

    from roodini_photocraft import menu
    from roodini_photocraft.service import Service
    from roodini_photocraft.web import Api, serve

    bridge = PhotoCraftBridge(client, exchange, profile, read_root=read_root)
    service = Service(client, bridge)
    api = Api(service)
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
    watcher.on_ui = service.uncover.watch  # the artist's own outline, tool and selection win over Roodini's hiding
    client.on_wait = watcher.set_waiting
    watcher.result_groups = service.bridge.result_groups  # a layer chosen in Roodini's folder counts as the folder
    api.on_show = picked
    bar = None
    if not args.no_bar:
        try:
            from roodini_photocraft.bar import Bar

            editor_pid = process.pid if process is not None else None
            if editor_pid is None and sys.platform == "darwin":
                from roodini_photocraft.mac_shortcut import attached_editor_pid

                editor_pid = attached_editor_pid(args.port, command)
            starting.close()  # the toolbars' own window comes now
            bar = holder["bar"] = Bar(service, watcher, url, profile, api=api, editor_pid=editor_pid)
            service.ui_call = bar.call_soon  # a garbage collection after a large run runs on the Tk thread
        except Exception as err:  # noqa: BLE001 - no Tk or no display: use the page
            import traceback

            traceback.print_exc()
            print("no Roodini window (", err, "); using the page")
            bar = None
    _start_editor_watch(client, watcher, background=sys.platform == "win32" and bar is not None)
    session = {"pid": os.getpid(), "base": base, "key": key}
    (profile / COMPANION_FILE).write_text(json.dumps({**session, "header": brand.KEY_HEADER}), encoding="utf-8")
    told_legacy = _tell_legacy(legacy, session)
    print(f"Roodini for PhotoCraft is running: {url}")
    service.warm_up()
    if brand.env("NO_BROWSER"):
        pass  # tests and headless use: the address is in page-url.txt
    elif args.page or bar is None:
        open_panel(url + "#fill")

    def alive() -> bool:
        if process is not None:
            return process.poll() is None
        return client.alive()

    try:
        if bar is not None:
            bar.run(alive, editor_pid=editor_pid)
        else:
            while alive():
                time.sleep(1.0)
        print("PhotoCraft was closed; Roodini stops too.")
    except KeyboardInterrupt:
        pass
    finally:
        service.restore_view()  # closing while results wait puts the selection outline back
        watcher.stop()
        server.shutdown()
        try:
            (profile / COMPANION_FILE).unlink()
        except OSError:
            pass
        if told_legacy:
            _untell_legacy(legacy)
    return 0


def attach_legacy(port: int, legacy: Path | None) -> tuple[ControlClient, Path] | None:
    """A PhotoCraft that OpenFill (0.48) started and still runs holds OpenFill's control token, and may read and write
    only in OpenFill's exchange folder: the client for it and that folder, when its token answers; else None. The
    token is read where it is, never copied."""
    if legacy is None or not (legacy / "control.token").is_file():
        return None
    client = ControlClient(port, legacy / "control.token")
    try:
        client.call("ui.inspect")
    except ControlError:
        return None
    return client, legacy / "exchange"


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
