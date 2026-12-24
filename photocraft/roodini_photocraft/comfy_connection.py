"""Connect the selected FIBO source; never start or stop its ComfyUI process.

What each attempt found is kept for the toolbars (``attempting``, ``outcome``, ``tunnel_alive``): engine_link reads
it to tell a computer being connected from one that does not answer, and why.
"""

from __future__ import annotations

import atexit
import socket
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from roodini.comfy_api import ComfyClient
from roodini.config import Paths, Settings
from roodini.sources import get_source

from .server_discovery import probe as comfy_version

_connection_locks: dict[str, threading.Lock] = {}  # one for each address: a computer that is away holds up no other
_owned = {}  # local port -> ((ssh alias, remote port), the ssh tunnel this process started there)
_state_lock = threading.Lock()
_ATTEMPTS: dict[str, int] = {}  # address -> attempts running or waiting for its lock
_OUTCOMES: dict[str, dict] = {}  # address -> {"started", "ended", "ok", "cause"} of the last attempt that ended
_LISTENERS: list = []  # called with the address whenever an attempt ends (the toolbars look again at once)
# A tunnel that hears nothing for three times ServerAliveInterval ends: after a sleep or a lost network it is opened again
# (bar.Refresher._reopen) well before a waiting job gives up (comfy_api: 90 s).
TUNNEL_WAIT = 15.0  # how long a new tunnel gets before ComfyUI behind it must answer
# What ssh writes when the computer is there and does not let this one in.
NO_LOGIN = (b"Host key verification failed", b"Permission denied")
# What an address that did not answer says about its computer (comfy_api.failure_kind).
_DIRECT_CAUSES = {"refused": "comfyui-off", "closed": "comfyui-off", "unreachable": "unreachable"}
# The same for a port that something listens on, as the tunnel of a second Roodini on this computer.
_SECOND_TUNNEL = {"closed": "comfyui-off", "timeout": "slow"}


def _key(url: str) -> str:
    return str(url).rstrip("/")


def attempting(url: str) -> bool:
    """Whether a connection attempt to ``url`` runs now, or waits for another one to end."""
    with _state_lock:
        return _ATTEMPTS.get(_key(url), 0) > 0


def outcome(url: str) -> dict | None:
    """The last attempt to ``url`` that ended: {"started", "ended" (monotonic), "ok", "cause"}, or None. ``cause``
    is "comfyui-off", "unreachable", "no-login", "port-taken", "slow" or "" (no cause known, or it connected)."""
    with _state_lock:
        found = _OUTCOMES.get(_key(url))
        return dict(found) if found else None


def tunnel_alive(url: str) -> bool:
    """Whether the ssh tunnel this process started for ``url``'s port still runs."""
    try:
        port = urlsplit(_key(url)).port
    except ValueError:
        return False
    owned = _owned.get(port)
    return owned is not None and owned[1].poll() is None


def on_attempt_end(listener) -> None:
    """Call ``listener(address)`` whenever a connection attempt ends."""
    with _state_lock:
        if listener not in _LISTENERS:
            _LISTENERS.append(listener)


def _reset() -> None:
    """Forget every attempt, outcome, tunnel record and listener (tests)."""
    with _state_lock:
        _ATTEMPTS.clear()
        _OUTCOMES.clear()
        _owned.clear()
        _LISTENERS.clear()
        _connection_locks.clear()


def _failure(url: str) -> str:
    """How a request to ``url`` that got no ComfyUI answer failed (comfy_api.failure_kind), or "" when it answers."""
    client = ComfyClient(url, timeout=2)
    if client.is_alive(timeout=2):
        return ""
    return getattr(client, "last_failure", "") or "other"


def _stop(child) -> None:
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()


def _begin(key: str) -> threading.Lock:
    """Note an attempt at this address, and give its lock."""
    with _state_lock:
        _ATTEMPTS[key] = _ATTEMPTS.get(key, 0) + 1
        return _connection_locks.setdefault(key, threading.Lock())


def _end(key: str) -> None:
    with _state_lock:
        left = _ATTEMPTS.get(key, 1) - 1
        if left > 0:
            _ATTEMPTS[key] = left
        else:
            _ATTEMPTS.pop(key, None)
        listeners = list(_LISTENERS)
    for listener in listeners:
        try:
            listener(key)
        except Exception:  # noqa: BLE001 - a listener never changes what the attempt did
            pass


def beside(url: str, attempt) -> None:
    """Make ``attempt``, which calls ``ensure_connection`` for ``url``, in a thread of its own: it may take 15 s.
    ``attempting(url)`` is true from now on, and what it found is kept for the toolbars (``outcome``)."""
    key = _key(url)
    _begin(key)

    def run():
        try:
            attempt()
        except Exception:  # noqa: BLE001 - its outcome is kept
            pass
        finally:
            _end(key)

    threading.Thread(target=run, name="roodini-connection", daemon=True).start()


def ensure_connection(url: str, profile: Path, *, port: int = 8188, source_id: str | None = None):
    """Use a direct URL or a loopback forward owned by this companion for this exact SSH target.

    The attempt counts from the moment it is asked for, also while it waits for another one, and what it found is
    kept (``outcome``)."""
    key = _key(url)
    found: dict = {"cause": ""}
    lock = _begin(key)
    started, ok = time.monotonic(), False
    try:
        with lock:
            child = _ensure_connection(url, profile, port=port, source_id=source_id, found=found)
        ok = True
        return child
    finally:
        with _state_lock:
            _OUTCOMES[key] = {
                "started": started,
                "ended": time.monotonic(),
                "ok": ok,
                "cause": "" if ok else found.get("cause", ""),
            }
        _end(key)


def _ensure_connection(url: str, profile: Path, *, port: int, source_id: str | None, found: dict | None = None):
    found = {} if found is None else found
    saved = Settings.load(Paths.for_profile(profile).config, backup=False).comfy_servers
    source = get_source(source_id or "local", saved)
    parsed = urlsplit(url)
    if source_id is not None:
        if url.rstrip("/") != source.url:
            raise RuntimeError(f"{source.label}'s connection must use {source.url}, not {url}.")
        port = parsed.port
    if source.ssh_alias is None:
        if comfy_version(url, timeout=3) is not None:
            return None
        found["cause"] = _DIRECT_CAUSES.get(_failure(url), "slow")
        raise RuntimeError(f"ComfyUI on {source.label} is not answering at {url}. Start its ComfyUI.")
    target = (source.ssh_alias, source.remote_port)
    existing = _owned.get(port)
    if existing and existing[1].poll() is None and existing[0] == target:
        if comfy_version(url, timeout=3) is not None:
            return existing[1]
        # Our own tunnel, and ssh still runs. A closed connection means ComfyUI is off behind it: keep the tunnel, so
        # a later look finds ComfyUI once it starts. Anything else (a sleep or a VPN left it stale): start a new one.
        if _failure(url) in ("closed", ""):
            found["cause"] = "comfyui-off"
            raise RuntimeError(
                f"ComfyUI is not running on {source.label}. Start it there, and Roodini connects by itself."
            )
        _stop(existing[1])
        _owned.pop(port, None)
    if parsed.hostname not in ("127.0.0.1", "localhost") or parsed.port != port:
        raise RuntimeError(f"ComfyUI on {source.label} is not answering at {url}; check its server connection.")
    with socket.socket() as probe:
        probe.settimeout(0.5)
        occupied = probe.connect_ex(("127.0.0.1", port)) == 0
    if occupied:
        # Never touched here. Every saved computer has a port of its own, so a ComfyUI that answers there is this one,
        # through the tunnel of another Roodini on this computer. One that closes each call, or takes it and says nothing,
        # does what that tunnel does while ComfyUI is off behind it, or busy. Anything else there is another program.
        if comfy_version(url, timeout=3) is not None:
            return None
        found["cause"] = _SECOND_TUNNEL.get(_failure(url), "port-taken")
        raise RuntimeError(
            f"Port {port} is already in use. Close the conflicting forward or add its local HTTP address explicitly."
        )
    profile.mkdir(parents=True, exist_ok=True)
    log_name = f"{source.id}-ssh.log"
    with (profile / log_name).open("ab") as log:
        said = log.tell()  # what ssh writes now comes after this
        child = subprocess.Popen(
            [
                "ssh",
                "-N",
                "-o",
                "BatchMode=yes",
                "-o",
                "ConnectTimeout=8",
                "-o",
                "StrictHostKeyChecking=yes",
                "-o",
                "ExitOnForwardFailure=yes",
                "-o",
                "ServerAliveInterval=10",
                "-o",
                "ServerAliveCountMax=3",
                "-L",
                f"127.0.0.1:{port}:127.0.0.1:{source.remote_port}",
                source.ssh_alias,
            ],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    def stop_owned_tunnel():
        _stop(child)

    atexit.register(stop_owned_tunnel)
    _owned[port] = (target, child)
    until = time.monotonic() + TUNNEL_WAIT
    while time.monotonic() < until and child.poll() is None:
        if comfy_version(url, timeout=2) is not None and child.poll() is None:
            return child
        time.sleep(0.25)
    if child.poll() is None:
        # ssh connected, ComfyUI did not answer: keep the tunnel (closed at exit), so the periodic looks, which never
        # start ssh themselves, find ComfyUI as soon as it starts there.
        found["cause"] = "comfyui-off"
    else:
        _owned.pop(port, None)
        atexit.unregister(stop_owned_tunnel)
        if comfy_version(url, timeout=2) is not None:
            return None  # another Roodini here, which lost the same tunnel, was quicker: its own serves both
        # ssh gave up: the computer, or the way to it, is not there, or it is and does not let this one in
        found["cause"] = "no-login" if _refused_login(profile / log_name, said) else "unreachable"
    raise RuntimeError(
        f"Cannot connect to {source.label}. Check that {source.label} and its ComfyUI service are running; see {log_name}."
    )


def _refused_login(log: Path, start: int) -> bool:
    """Whether ssh, by what it wrote to ``log`` from ``start`` on, reached the computer and was not let in."""
    try:
        with open(log, "rb") as file:
            file.seek(start)
            text = file.read(4000)
    except OSError:
        return False
    return any(words in text for words in NO_LOGIN)
