# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What Roodini keeps in ComfyUI's folders: the words of the Computer card and the browser page, and Delete them.

Only this computer's own disk is measured or emptied, and only inside ComfyUI's ``roodini`` (and older
``openfill``) folders (``engine_files``). An engine on another computer is named, never measured or touched:
Roodini cannot reach its disk, and this computer's sizes must never read as if they were that computer's.

A ComfyUI on this computer counts only once its folders are proven: its command line (``/system_stats``) names them,
a tiny picture uploaded to its temp folder turns up there on this disk, and its input and output folders serve one of
their files back byte for byte. One that does not answer counts only when Roodini starts it itself (the managed
engine, Local WeVisOne): then its own launch settings name the folders.
"""

from __future__ import annotations

import ipaddress
import json
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from roodini import engine_files
from roodini.engine_files import Folders

CHECKING = "Checking what Roodini keeps on {computer}…"
# "Old pictures" and a button "Delete them": somebody took them for their own photos, and kept their fingers off.
KEEPS = "Roodini keeps {size} of its own working copies on {computer}. Your photos are not among them."
# Select's masks are the one thing that stays, outside the folders counted here: ComfyUI empties that one itself when it starts. An
# administrator had read of them in the guide, and here that nothing is kept.
KEEPS_NONE = "No copies of your pictures are left on {computer}. Only masks that Select made stay, until the AI engine starts again."
CONFIRM = "Delete {count} ({size}) on {computer}? {they} cannot be brought back. Your photos stay."
DELETING = "Deleting the working copies…"
DELETED = "Deleted {count} ({size})."
STAYED = "{count} {verb} in use and stayed."
DELETE_FAILED = "Could not delete the working copies on {computer}. Try again later."
BUSY = "Finish the current job first."
WAITING = "Start ComfyUI on {computer} to see what Roodini keeps there."
CHECK_FAILED = "Could not check what Roodini keeps on {computer}."
SENT = "Pictures sent to {names} stay there until ComfyUI restarts there."
EARLIER = "Earlier versions left them in input/openfill and output/openfill. Delete those on {where}."
UNITS = ("bytes", "KB", "MB", "GB", "TB")


# words -----------------------------------------------------------------------------------------------------------


def size_text(size: int) -> str:
    """A size in binary units, as the file manager shows it: 820 MB, 3.4 GB, 21 GB."""
    if size < 1024:
        return "1 byte" if size == 1 else f"{size} bytes"
    value, unit = float(size), 0
    while value >= 1024 and unit < len(UNITS) - 1:
        value, unit = value / 1024, unit + 1
    if round(value) >= 1024 and unit < len(UNITS) - 1:
        value, unit = value / 1024, unit + 1
    text = f"{value:.1f}" if value < 9.95 else f"{value:.0f}"
    return f"{text.removesuffix('.0')} {UNITS[unit]}"


def count_text(count: int) -> str:
    return f"{count:,} working {'copy' if count == 1 else 'copies'}"


def names_text(names: list[str]) -> str:
    """Studio; Studio and Lab; Studio, Lab and Den."""
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _sources():
    """The built-in sources. The only one is the local ComfyUI: a computer reached through an SSH forward is a saved
    server with an ssh_alias (``known_sources``)."""
    from roodini.sources import SOURCES

    return SOURCES


def known_sources(service=None) -> tuple:
    """The built-in sources and the servers saved in ``service``'s settings and engine routes."""
    from roodini.sources import sources

    saved = getattr(getattr(getattr(service, "app", None), "settings", None), "comfy_servers", None)
    found = list(sources(saved if isinstance(saved, (list, tuple)) else ()))
    routed = getattr(getattr(service, "routes", None), "sources", None)
    for source in routed.values() if isinstance(routed, dict) else ():
        if source not in found:
            found.append(source)
    return tuple(found)


def _url_key(url: str) -> tuple:
    parts = urlsplit(str(url))
    host = (parts.hostname or "").lower()
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        port = None
    return parts.scheme, "127.0.0.1" if host == "localhost" else host, port


def on_this_computer(url, sources=None) -> bool:
    """Whether ``url`` is a ComfyUI on this computer: its host is this computer (loopback), and it is not one of the
    known computers reached through an SSH forward (a saved server with an ssh_alias, or a tunnel this process
    opened), whose port on this computer leads to another one."""
    try:
        host = urlsplit(str(url)).hostname or ""
    except ValueError:
        return False
    if host.lower() != "localhost":
        try:
            if not ipaddress.ip_address(host).is_loopback:
                return False
        except ValueError:
            return False
    key = _url_key(url)
    from . import comfy_connection

    if key[2] in comfy_connection._owned:
        return False
    return not any(getattr(source, "ssh_alias", None) and _url_key(source.url) == key
                   for source in (_sources() if sources is None else sources))


def here_label(sources=None) -> str:
    """This computer, by the name of the server that is saved for it (sources.sources), as the lists show it. Else "this computer": its
    name in the network says nothing to somebody who never gave it one."""
    from roodini.sources import this_computer

    here = this_computer()
    for source in _sources() if sources is None else sources:
        if here and getattr(source, "id", "") == here:
            return source.label
    return "this computer"


# the engines ---------------------------------------------------------------------------------------------------------


@dataclass
class Engine:
    name: str
    url: str | None = None
    launch: list[str] | None = None  # Roodini's own command line for it, when Roodini starts it
    used: bool = True  # a tool runs on it now
    local: bool = True


@dataclass
class Seen:
    engine: Engine
    state: str  # local, remote, waiting, failed or skip
    folders: Folders | None = None
    kinds: tuple[str, ...] = ()  # the folders whose roodini (and openfill) folders count
    client: object | None = None  # the answering engine, for its queue


def _client(url: str):
    from roodini.comfy_api import ComfyClient

    return ComfyClient(url, timeout=3)


def _managed_launch(settings) -> list[str] | None:
    """The command line Roodini starts its own ComfyUI with (supervisor), as ComfyUI reports it: main.py first."""
    from roodini.config import comfy_layout

    try:
        layout = comfy_layout(settings.comfy_dir) if settings.comfy_dir else None
    except (OSError, TypeError, ValueError):
        return None
    return None if layout is None else [str(layout["main"]), *str(settings.extra_server_args or "").split()]


def _helper(routes, here: str) -> Engine | None:
    """Local WeVisOne, from the profile file its installer wrote (wevisone.WeVisOne._client starts it so)."""
    config = getattr(routes, "helper_config", None)
    try:
        if config is None or not Path(config).is_file():
            return None
        cfg = json.loads(Path(config).read_text(encoding="utf-8-sig"))
        port = int(cfg["port"])
        launch = [str(Path(cfg["comfy_dir"]) / "main.py"), "--base-directory", str(cfg["data_dir"])]
    except (OSError, KeyError, TypeError, ValueError):
        return None
    if not 1 <= port <= 65535:
        return None
    used = bool(getattr(routes, "enabled", False)) and (getattr(routes, "routes", {}) or {}).get("select") == \
        "selection-helper"
    return Engine(here, f"http://127.0.0.1:{port}", launch, used)


def engines(service) -> list[Engine]:
    """Each engine Roodini knows, once: those its tools use, Roodini's own ComfyUI, Local WeVisOne, and the other
    ComfyUIs on this computer it knows by name (only counted when they answer)."""
    from .engine_routes import MODES

    app, known = service.app, known_sources(service)
    here = here_label(known)
    found: dict[tuple, Engine] = {}

    def add(engine: Engine) -> None:
        key = _url_key(engine.url) if engine.url else ("launch", tuple(engine.launch or ()))
        known = found.get(key)
        if known is None:
            found[key] = engine
        else:
            known.used = known.used or engine.used
            known.launch = known.launch or engine.launch

    settings = app.settings
    managed = _managed_launch(settings)
    if settings.remote_fibo:
        add(Engine(app.source_label(), settings.url, local=on_this_computer(settings.url, known)))
        if managed:
            add(Engine(here, None, managed, used=False))
    else:
        url = app.server.url()
        if on_this_computer(url, known):
            add(Engine(here, url, managed))
        elif managed:  # an address on another computer is never asked; Roodini's own folder counts by its settings
            add(Engine(here, None, managed))
    routes = getattr(service, "routes", None)
    if routes is None:
        return list(found.values())
    if routes.enabled:
        for mode in MODES:
            try:
                routed = routes.app_for(mode)
            except (OSError, ValueError):  # an assignment that no longer reads: the Computer card says so itself
                continue
            if routed is app or getattr(routed, "selection_helper", False):
                continue
            url = routed.settings.url
            add(Engine(routed.source.label, url, local=on_this_computer(url, known)))
    helper = _helper(routes, here)
    if helper is not None:
        add(helper)
    for source in routes.sources.values():
        if not source.ssh_alias and on_this_computer(source.url, known):
            add(Engine(source.label, source.url, used=False))
    return list(found.values())


def _inspect(engine: Engine, client_for) -> Seen:
    if not engine.local:
        return Seen(engine, "remote")
    if engine.url:
        client = client_for(engine.url)
        try:
            alive = client.is_alive(timeout=3)
        except Exception:  # noqa: BLE001 - not answering
            alive = False
        if alive:
            try:
                folders = engine_files.engine_folders(engine.url, client, fresh=True)
                if folders is not None and engine_files.prove_local(client, folders):
                    kinds = ("temp", *(k for k in ("input", "output") if engine_files.read_back(client, folders, k)))
                    return Seen(engine, "local", folders, kinds, client)
            except Exception:  # noqa: BLE001 - not proven
                if engine.launch is None:
                    return Seen(engine, "failed" if engine.used else "skip")
            if engine.launch is None:
                # A loopback address that leads elsewhere (someone's own tunnel): another computer.
                return Seen(engine, "remote" if engine.used else "skip")
    if engine.launch:
        folders = engine_files.folders_from_argv(engine.launch)
        return Seen(engine, "local", folders, engine_files.KINDS) if folders else Seen(engine, "skip")
    return Seen(engine, "waiting" if engine.used else "skip")


def _real(path: Path) -> str:
    return os.path.normcase(os.path.realpath(path))


def _roots(seen: list[Seen]) -> dict[tuple[str, str], Path]:
    """The roodini folders (and the openfill ones from before the rename) that count, each once, by kind and real
    path."""
    roots = {}
    for item in seen:
        if item.state != "local" or item.folders is None:
            continue
        for kind in item.kinds:
            for own in item.folders.owned(kind):  # core group: both namespaces (engine_files.OWNED)
                roots.setdefault((kind, _real(own)), own)
    return roots


def _look(service, client_for) -> list[Seen]:
    return [_inspect(engine, client_for or _client) for engine in engines(service)]


# what the card and the page show -----------------------------------------------------------------------------------


def report(service, client_for=None) -> dict:
    """What Roodini keeps on this computer and where else it sent pictures:
    {computer, files, bytes, deletable, lines: [[text, tone]], confirm}, tone one of text, dim, warn."""
    computer = here_label(known_sources(service))
    try:
        seen = _look(service, client_for)
        usage = engine_files.measure(_roots(seen).values())
    except Exception:  # noqa: BLE001 - say so; the log and the artist need no traceback here
        return {"computer": computer, "files": 0, "bytes": 0, "deletable": False, "confirm": "",
                "lines": [[CHECK_FAILED.format(computer=computer), "warn"]]}
    lines = []
    if any(item.state == "local" for item in seen):
        if usage.files:
            lines.append([KEEPS.format(size=size_text(usage.bytes), computer=computer), "text"])
        else:
            lines.append([KEEPS_NONE.format(computer=computer), "dim"])
    if any(item.state == "waiting" for item in seen):
        lines.append([WAITING.format(computer=computer), "warn"])
    if any(item.state == "failed" for item in seen):
        lines.append([CHECK_FAILED.format(computer=computer), "warn"])
    remote = list(dict.fromkeys(item.engine.name for item in seen if item.state == "remote"))
    if remote:
        lines.append([SENT.format(names=names_text(remote)), "dim"])
        where = f"{remote[0]} itself" if len(remote) == 1 else "each of those computers"
        lines.append([EARLIER.format(where=where), "dim"])
    confirm = CONFIRM.format(count=count_text(usage.files), size=size_text(usage.bytes), computer=computer,
                             they="It" if usage.files == 1 else "They") if usage.files else ""
    return {"computer": computer, "files": usage.files, "bytes": usage.bytes, "deletable": bool(usage.files),
            "lines": lines, "confirm": confirm}


def delete(service, client_for=None) -> dict:
    """Delete the old pictures in the roodini and openfill folders on this computer, found again now. Files a prompt
    in an engine's queue reads, files younger than 15 minutes and locked files stay. {deleted, bytes, left, line,
    tone}."""
    computer = here_label(known_sources(service))
    try:
        plan: dict[tuple[str, str], list] = {}
        for item in _look(service, client_for):
            if item.state != "local" or item.folders is None:
                continue
            used, readable = set(), True
            if item.client is not None:
                try:
                    used = engine_files.in_use(item.client.queue())
                except Exception:  # noqa: BLE001 - its files stay: a prompt may still read them
                    readable = False
            for kind in item.kinds:
                own = item.folders.own(kind)
                if own is None:
                    continue
                # keyed by the folder of its kind: delete_old empties roodini/ and openfill/ in it (core group)
                entry = plan.setdefault((kind, _real(own.parent)), [kind, own, set(), True])
                entry[2] |= used
                entry[3] = entry[3] and readable
        files = size = left = 0
        for kind, own, used, readable in plan.values():
            if not readable:
                left += engine_files.measure(Folders(**{kind: own.parent}).owned(kind)).files
                continue
            done = engine_files.delete_old(Folders(**{kind: own.parent}), used)
            files, size, left = files + done.files, size + done.bytes, left + done.left
    except Exception:  # noqa: BLE001
        return {"deleted": 0, "bytes": 0, "left": 0, "line": DELETE_FAILED.format(computer=computer), "tone": "warn"}
    stayed = STAYED.format(count=count_text(left) if not files else f"{left:,}", verb="is" if left == 1 else "are")
    if files:
        line = DELETED.format(count=count_text(files), size=size_text(size)) + (" " + stayed if left else "")
    else:
        line = stayed if left else KEEPS_NONE.format(computer=computer)
    return {"deleted": files, "bytes": size, "left": left, "line": line, "tone": "warn" if left else "ok"}
