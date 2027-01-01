# OpenFill - generative fill for GIMP 3
# Copyright (C) 2026 Beckett Harriman
# SPDX-License-Identifier: Apache-2.0
"""urllib-only client for the ComfyUI HTTP and WebSocket API."""

from __future__ import annotations

import copy
import errno
import json
import socket
import sys
import threading
import time
import uuid
from collections.abc import Callable
from http.client import IncompleteRead, RemoteDisconnected
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener
from urllib.request import urlopen as open_as_set

from . import engine_files
from .websocket import OP_BINARY, OP_TEXT, WebSocket, WebSocketError, ws_url

ProgressCallback = Callable[[float, str], None]

# A server on this machine accepts a TCP connection within milliseconds even while it is busy (the
# kernel completes the handshake). On Windows a refused loopback connection is only reported after
# about 2 s of SYN retries, so the health check first probes the port with this short timeout. A
# firewall that looks at each connection can take longer than that on a busy computer: then it counts
# whether somebody has the port (``somebody_has``).
LOOPBACK_PROBE_TIMEOUT = 0.5
_LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")
_straight: Any = None  # made at its first use: it reads Windows' certificates, which takes longer than the rest of this file
# A /history poll while a job runs gets this long. One that gets no answer counts as "no entry yet" until the
# server has been unreachable for ComfyClient.HISTORY_GRACE_S, so a short limit only makes a silence show sooner.
POLL_TIMEOUT_S = 5.0
# Cancel removes our prompt from the queue with this limit: a computer that does not answer must not hold the job.
CANCEL_TIMEOUT_S = 3.0
# Rests before a finished picture is asked for once more after its connection was closed: what broke one connection
# (a tunnel, a WLAN) often breaks the next one, made at once, as well. Half a minute in all: a tunnel was away for more than seven
# seconds, and the finished picture was lost. Cancel ends it at any time.
VIEW_RESTS = (0.3, 1.0, 2.0, 4.0, 8.0, 15.0)
# The same before a picture or a job whose connection was closed is sent once more. A job is looked up first.
SEND_RESTS = (1.0, 2.0, 4.0)
# ComfyUI stops one prompt by its id (POST /interrupt {"prompt_id": ...}) from this version on. Older or unknown
# versions only get the queue delete: a bare /interrupt stops whatever runs, also another person's job.
INTERRUPT_BY_ID = (0, 3, 57)

# Who hears about the requests to each server: the PhotoCraft companion's engine_link.EngineLink. A watcher has
# seen(ok, kind, started), told after every request, and given_up(), asked while a job waits for its result. Without
# a watcher, which is how the GIMP plug-in runs, nothing here changes what a request does, and a watcher that fails
# is ignored.
_WATCHERS: dict[str, object] = {}
_VERSIONS: dict[str, str] = {}  # base URL -> the ComfyUI version /system_stats reported
_CANCELLED: dict[str, list[str]] = {}  # base URL -> the prompts this process cancelled there, newest last
_REGISTRY_LOCK = threading.Lock()


def urlopen(request: Request | str, timeout: float | None = 60.0) -> Any:
    """urllib's ``urlopen``, but straight to an engine on this computer: with a fixed proxy in Windows' settings urllib
    sends even 127.0.0.1 there. Other computers are reached as the settings say."""
    global _straight
    if urlsplit(request if isinstance(request, str) else request.full_url).hostname not in _LOOPBACK_HOSTS:
        return open_as_set(request, timeout=timeout)
    if _straight is None:
        _straight = build_opener(ProxyHandler({}))
    return _straight.open(request, timeout=timeout)


def watch(base_url: str, watcher: object | None) -> None:
    """Tell ``watcher`` about every request to ``base_url`` (None stops it)."""
    key = base_url.rstrip("/")
    with _REGISTRY_LOCK:
        if watcher is None:
            _WATCHERS.pop(key, None)
        else:
            _WATCHERS[key] = watcher


def _seen(base_url: str, ok: bool, kind: str = "", started: float | None = None) -> None:
    watcher = _WATCHERS.get(base_url)
    if watcher is None:
        return
    try:
        watcher.seen(ok, kind, time.monotonic() if started is None else started)
    except Exception:  # noqa: BLE001 - a watcher never changes what a request does
        pass


def _given_up(base_url: str) -> bool:
    """Whether the watcher of ``base_url`` says the server has clearly stopped (never without a watcher)."""
    watcher = _WATCHERS.get(base_url)
    if watcher is None:
        return False
    try:
        return bool(watcher.given_up())
    except Exception:  # noqa: BLE001
        return False


def failure_kind(error: BaseException | None) -> str:
    """How a request that got no HTTP answer failed: "refused" (nothing listens), "closed" (the connection was
    dropped), "timeout", "unreachable" (no route or no such name) or "other". Told by the exception's class, so it
    reads the same on Windows, macOS and Linux."""
    for _ in range(4):  # a ComfyApiError wraps a URLError, which wraps the socket's own error
        if isinstance(error, ComfyApiError):
            error = error.__cause__
        elif (isinstance(error, URLError) and not isinstance(error, HTTPError)
              and isinstance(error.reason, BaseException)):
            error = error.reason
        else:
            break
    if isinstance(error, ConnectionRefusedError):
        return "refused"
    if isinstance(error, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, RemoteDisconnected,
                          IncompleteRead)):
        return "closed"
    if isinstance(error, (socket.timeout, TimeoutError)) or getattr(error, "winerror", None) == 10060:
        return "timeout"
    if isinstance(error, socket.gaierror) or getattr(error, "errno", None) in (errno.EHOSTUNREACH, errno.ENETUNREACH) \
            or getattr(error, "winerror", None) in (10051, 10065):
        return "unreachable"
    return "other"


def note_version(base_url: str, text: object) -> None:
    """Remember the ComfyUI version a server reported (``system_stats()["system"]["comfyui_version"]``)."""
    if isinstance(text, str) and text.strip():
        with _REGISTRY_LOCK:
            _VERSIONS[base_url.rstrip("/")] = text.strip()


def _version(text: str) -> tuple[int, ...] | None:
    """(0, 44, 0) for "0.44.0" or "v0.44.0-12-gabc"; None for "", "nightly" and the like."""
    head = text.strip().lstrip("vV").split("-")[0].split("+")[0]
    parts = head.split(".")
    if len(parts) < 2 or not all(part.isdigit() for part in parts):
        return None
    return tuple(int(part) for part in parts)


def prompt_interrupt_supported(client: ComfyClient, lookup: bool = False) -> bool:
    """Whether ``client``'s server can stop one prompt by its id. Unknown or odd versions say no. ``lookup`` may ask
    /system_stats once (within ``CANCEL_TIMEOUT_S``) when the version is not known yet."""
    with _REGISTRY_LOCK:
        text = _VERSIONS.get(client.base_url)
    if text is None and lookup:
        try:
            stats = client._json("GET", "/system_stats", timeout=CANCEL_TIMEOUT_S)
            note_version(client.base_url, ((stats or {}).get("system") or {}).get("comfyui_version"))
        except (ComfyApiError, AttributeError, TypeError, ValueError):
            return False
        with _REGISTRY_LOCK:
            text = _VERSIONS.get(client.base_url)
    version = _version(text) if text else None
    return version is not None and version >= INTERRUPT_BY_ID


def cancelled_here(base_url: str) -> tuple[str, ...]:
    """The prompts this process cancelled on ``base_url`` (the last 20)."""
    with _REGISTRY_LOCK:
        return tuple(_CANCELLED.get(base_url.rstrip("/"), ()))


class ComfyApiError(RuntimeError):
    """An HTTP or protocol error from ComfyUI (``status`` 0 when the server was not reached)."""

    def __init__(
        self, message: str, status: int = 0, node_errors: dict | None = None, payload: dict | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.node_errors = node_errors or {}
        self.payload = payload or {}


# What PyTorch says when it was built without the graphics card's architecture.
UNSUPPORTED_GPU_SIGNS = (
    "no kernel image is available",
    "cudaerrornokernelimagefordevice",
    "is not compatible with the current pytorch installation",
    "hip error: invalid device function",  # ROCm: PyTorch has no code for this AMD card
    "hiperrornobinaryforgpu",
)


def unsupported_gpu_line(log_text: str) -> str:
    """PyTorch's 'not compatible with the current PyTorch installation' warning from ComfyUI's log, or ""."""
    for line in (log_text or "").splitlines():
        if any(sign in line.lower() for sign in UNSUPPORTED_GPU_SIGNS):
            return " ".join(line.split())[:300]
    return ""


# What ComfyUI's image loader says once it has no address space left (see ``is_loader_exhausted``).
LOADER_EXHAUSTED_SIGNS = ("cannot reshape array of size", "buffer size must be a multiple of element size")


class ComfyExecutionError(ComfyApiError):
    """``execution_error`` event from the server (includes the exception type)."""

    def __init__(self, message: str, exception_type: str = "", node_type: str = "", traceback: str = "") -> None:
        super().__init__(message)
        self.exception_type = exception_type
        self.node_type = node_type
        self.traceback = traceback

    @property
    def is_out_of_memory(self) -> bool:
        """True when the server ran out of GPU (or CUDA) memory. Other CUDA errors are not: a
        PyTorch built without the card's architecture fails with 'CUDA error: no kernel image is
        available for execution on the device', which no smaller selection fixes."""
        text = f"{self.exception_type} {self!s}".lower()
        return "outofmemory" in text or "out of memory" in text

    @property
    def is_loader_exhausted(self) -> bool:
        """True when ComfyUI's image loader has run out of address space. ComfyUI 0.46 reserves
        memory-plus-swap of address space twice for each picture it loads and keeps it while the
        picture stays in its cache. After some 160 pictures in one run a 64-bit Windows process has
        none left, and every new picture fails in LoadImage until the cache is cleared (measured
        2026-11-25 on a 192 GB machine: 127 TB reserved, 0.3 TB after ``clear_cache``)."""
        text = f"{self!s} {self.traceback}".lower()
        return (not self.node_type or self.node_type.startswith("LoadImage")) and any(
            sign in text for sign in LOADER_EXHAUSTED_SIGNS)

    @property
    def is_unsupported_gpu(self) -> bool:
        """True when ComfyUI's PyTorch has no code for this graphics card (too old or too new)."""
        text = f"{self.exception_type} {self!s} {self.traceback}".lower()
        return any(s in text for s in UNSUPPORTED_GPU_SIGNS)


def _with_the_other_separator(graph: dict, node_errors: dict) -> dict | None:
    """``graph`` with "/" and "\\\\" changed over in the names that this ComfyUI does not have. None: that is not what is wrong."""
    again, changed = copy.deepcopy(graph), False
    for node, said in (node_errors if isinstance(node_errors, dict) else {}).items():
        for error in (said.get("errors") if isinstance(said, dict) else None) or ():
            name = (error.get("extra_info") or {}).get("input_name")
            inputs = again.get(node, {}).get("inputs", {})
            value = inputs.get(name)
            if error.get("type") == "value_not_in_list" and isinstance(value, str) and ("/" in value or "\\" in value):
                inputs[name], changed = value.replace("/", "\\") if "/" in value else value.replace("\\", "/"), True
    return again if changed else None


def somebody_has(port: int) -> bool:
    """Somebody listens on this port of this computer, for itself or for others too. Known at once, without a call. On macOS and
    Linux it may also be a port that somebody has just left, or a call's; then whoever asks there hears it."""
    if sys.platform == "win32":  # its own table knows. Trying it does not tell who listens for others too
        from .supervisor import listener

        return listener(port) != 0
    with socket.socket() as probe:
        try:
            if sys.platform != "darwin":  # there it would hide who listens for others too
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("127.0.0.1", port))
            return False
        except OSError:
            return True


class ComfyClient:
    """Minimal ComfyUI HTTP and websocket client (standard library only)."""

    def __init__(
        self, base_url: str = "http://127.0.0.1:8188", timeout: float = 30.0, client_id: str | None = None
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.client_id = client_id or uuid.uuid4().hex
        self.last_failure = ""  # how the last request without an HTTP answer failed (failure_kind)
        # Asked while the client rests before it tries a closed connection once more: after Cancel it does not try again.
        self.given_up: Callable[[], bool] | None = None

    def _rest(self, seconds: float) -> None:
        if self.given_up is None:
            return time.sleep(seconds)
        end = time.monotonic() + seconds
        while True:
            if self.given_up():
                raise ComfyApiError("cancelled while the connection was closed")
            left = end - time.monotonic()
            if left <= 0:
                return None
            time.sleep(min(left, 0.1))

    # low level -----------------------------------------------------------

    def _request(
        self,
        method: str,
        path: str,
        body: bytes | None = None,
        content_type: str | None = None,
        timeout: float | None = None,
    ) -> bytes:
        headers = {"Accept": "application/json"}
        if content_type:
            headers["Content-Type"] = content_type
        req = Request(self.base_url + path, data=body, headers=headers, method=method)
        started = time.monotonic() if self.base_url in _WATCHERS else None  # no clock read without a watcher
        try:
            with urlopen(req, timeout=timeout or self.timeout) as resp:
                data = resp.read()
            _seen(self.base_url, True, "", started)
            return data
        except IncompleteRead:
            self.last_failure = "closed"
            _seen(self.base_url, False, "closed", started)
            raise
        except HTTPError as err:
            _seen(self.base_url, True, "", started)  # the server answered, with an error of its own
            try:
                raw = err.read()
            finally:
                err.close()  # the error response holds the socket open otherwise (ResourceWarning)
            payload = {}
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception:
                pass
            message = (
                payload.get("error", {}).get("message")
                if isinstance(payload.get("error"), dict)
                else payload.get("error") or raw[:300].decode("utf-8", "replace")
            )
            raise ComfyApiError(
                f"{method} {path} -> HTTP {err.code}: {message}", err.code, payload.get("node_errors"), payload
            ) from err
        except (URLError, TimeoutError, ConnectionError, OSError) as err:
            self.last_failure = failure_kind(err)
            _seen(self.base_url, False, self.last_failure, started)
            raise ComfyApiError(f"{method} {path} failed: {err}") from err

    def _json(self, method: str, path: str, body: dict | None = None, timeout: float | None = None) -> dict:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        raw = self._request(method, path, data, "application/json" if data else None, timeout)
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except ValueError as err:
            raise ComfyApiError(f"{method} {path}: invalid JSON response") from err

    # endpoints -----------------------------------------------------------

    def is_alive(self, timeout: float = 3.0) -> bool:
        """True when /system_stats answers within ``timeout`` seconds."""
        if not self._loopback_port_open():
            return False
        try:
            self._request("GET", "/system_stats", timeout=timeout)
            return True
        except ComfyApiError:
            return False

    def _loopback_port_open(self) -> bool:
        """False only when the server is on this machine and nothing accepts on its port."""
        parts = urlsplit(self.base_url)
        host = parts.hostname or ""
        if host not in _LOOPBACK_HOSTS:
            return True
        try:
            port = parts.port or (443 if parts.scheme == "https" else 80)
        except ValueError:
            return True
        started = time.monotonic() if self.base_url in _WATCHERS else None
        try:
            with socket.create_connection((host, port), timeout=LOOPBACK_PROBE_TIMEOUT):
                return True
        except OSError as err:
            if isinstance(err, TimeoutError) and somebody_has(port):
                return True  # whoever asks next gives the answer its own time
            self.last_failure = "refused"  # nothing listens there (Windows reports a refusal only after ~2 s)
            _seen(self.base_url, False, "refused", started)
            return False

    def runs_from(self, timeout: float = 3.0) -> str | None:
        """The main.py the ComfyUI that answers was started with, as its command line names it ("" when it does not say),
        None when none answers."""
        if not self._loopback_port_open():
            return None
        try:
            system = self._json("GET", "/system_stats", timeout=timeout).get("system")
        except (ComfyApiError, AttributeError):
            return None
        argv = system.get("argv") if isinstance(system, dict) else None
        return str(argv[0]) if isinstance(argv, list) and argv else ""

    def system_stats(self) -> dict:
        """GET /system_stats (versions, devices, VRAM)."""
        return self._json("GET", "/system_stats")

    def object_info(self, node_class: str | None = None) -> dict:
        """GET /object_info, or one node class ({} when that class is not installed)."""
        path = "/object_info" if node_class is None else f"/object_info/{node_class}"
        try:
            return self._json("GET", path)
        except ComfyApiError as err:
            if node_class is not None and err.status == 404:
                return {}
            raise

    def combo_options(self, node_class: str, input_name: str) -> list[str]:
        """Enumerated options for ``input_name`` of ``node_class`` (or [])."""
        info = self.object_info(node_class).get(node_class)
        try:
            required = info["input"]["required"]
            options = required[input_name][0]
            return [str(o) for o in options] if isinstance(options, list) else []
        except (KeyError, TypeError, IndexError):
            return []

    def upload_image(self, filename: str, data: bytes, subfolder: str = engine_files.OWN, overwrite: bool = True,
                     folder_type: str = "temp") -> str:
        """POST multipart to ``/upload/image``; returns the name LoadImage takes: ``subfolder/filename``, followed
        by `` [temp]`` or `` [output]`` when the server kept the file in that folder.

        Uploads go to ComfyUI's temp folder, which ComfyUI empties each time it starts. A server that ignores the
        type keeps them in its input folder, where the plain name finds them. The file is noted for the clean-up at
        the end of the job (``engine_files``)."""
        boundary = "----Roodini" + uuid.uuid4().hex
        filename, subfolder = _header_safe(filename), _header_safe(subfolder)
        folder_type = folder_type if folder_type in engine_files.KINDS else "temp"
        fields = {"type": folder_type, "subfolder": subfolder, "overwrite": "true" if overwrite else "false"}
        body = bytearray()
        for key, value in fields.items():
            body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n').encode()
        body += (
            f'--{boundary}\r\nContent-Disposition: form-data; name="image"; '
            f'filename="{filename}"\r\nContent-Type: image/png\r\n\r\n'
        ).encode()
        body += data
        body += f"\r\n--{boundary}--\r\n".encode()
        rests = list(SEND_RESTS) if overwrite else []  # the same picture under the same name can go there twice
        while True:
            try:
                raw = self._request("POST", "/upload/image", bytes(body), f"multipart/form-data; boundary={boundary}")
                break
            except (ComfyApiError, IncompleteRead) as err:
                if getattr(err, "status", None) or failure_kind(err) != "closed" or not rests:
                    raise
                self._rest(rests.pop(0))
        info = json.loads(raw.decode("utf-8"))
        name = info.get("name", filename)
        sub = info.get("subfolder", subfolder)
        kind = info.get("type") if info.get("type") in ("temp", "output") else "input"
        engine_files.note(self.base_url, kind, sub, name, data)
        path = f"{sub}/{name}" if sub else name
        return f"{path} [{kind}]" if kind != "input" else path

    def queue_prompt(self, graph: dict) -> str:
        """POST a workflow graph to /prompt; returns its prompt id. A model in a folder of its own is "older/mine.safetensors"
        in the graph. ComfyUI on Windows lists it with a backslash, and takes nothing that is not in its list: then the graph is
        sent once more, with the name as that ComfyUI writes it."""
        payload = {"prompt": graph, "client_id": self.client_id}
        try:
            info = self._hand_over(payload)
        except ComfyApiError as err:
            again = _with_the_other_separator(graph, err.node_errors)
            if again is None:
                raise
            try:
                info = self._hand_over({**payload, "prompt": again})
            except ComfyApiError:
                raise err from None  # it is not there under that name either
        if "prompt_id" not in info:
            raise ComfyApiError(
                f"/prompt did not return a prompt_id: {info}", payload=info, node_errors=info.get("node_errors")
            )
        return info["prompt_id"]

    def _hand_over(self, payload: dict) -> dict:
        """POST /prompt. A connection that was closed before the server had answered (a tunnel, a WLAN) says nothing about the
        job: the server is asked for it, and only one that it does not have is sent once more."""
        rests = list(SEND_RESTS)
        while True:
            try:
                return self._json("POST", "/prompt", payload)
            except (ComfyApiError, IncompleteRead) as err:
                if getattr(err, "status", None) or failure_kind(err) != "closed":
                    raise
                known = None
                while known is None and rests:
                    self._rest(rests.pop(0))
                    known = self._job_of(payload["prompt"])
                if known is None:
                    raise  # the server does not say: a job is never sent twice blindly
                if known:
                    return {"prompt_id": known}
                self._rest(0)  # Cancel was pressed while the server was asked: not sent again

    def _job_of(self, graph: dict) -> str | None:
        """The prompt id under which the server has this client's ``graph``, waiting, running or done: "" where it has none, None
        where it does not answer."""
        sent = json.loads(json.dumps(graph))
        try:
            waiting = self.queue(timeout=POLL_TIMEOUT_S)
            done = self._json("GET", "/history?max_items=16", timeout=POLL_TIMEOUT_S)  # after the queue: a job goes from there to here
        except (ComfyApiError, IncompleteRead):
            return None
        rows = [*(waiting.get("queue_running") or ()), *(waiting.get("queue_pending") or ()),
                *(entry.get("prompt") for entry in (done or {}).values() if isinstance(entry, dict))]
        for row in rows:
            if isinstance(row, list) and len(row) > 3 and row[2] == sent and (row[3] or {}).get("client_id") == self.client_id:
                return str(row[1])
        return ""

    # How long the server may stay unreachable while Roodini waits for a result before the job
    # fails. A busy ComfyUI on Windows (a model loading, a large file being written) sometimes
    # lets a loopback connection time out once although it is still running the job.
    HISTORY_GRACE_S = 90.0

    def _history_patiently(self, prompt_id: str, unreachable: dict[str, float]) -> dict | None:
        """:meth:`history`, but a server that is not reached (no HTTP answer at all) counts as
        "no entry yet" until it has been unreachable for ``HISTORY_GRACE_S``, or until its watcher says it
        has clearly stopped (refused or closed connections, see ``watch``). Each poll waits at most
        ``POLL_TIMEOUT_S``."""
        try:
            entry = self.history(prompt_id, timeout=min(self.timeout, POLL_TIMEOUT_S))
        except ComfyApiError as err:
            if err.status:
                raise
            since = unreachable.setdefault("since", time.monotonic())
            if time.monotonic() - since > self.HISTORY_GRACE_S or _given_up(self.base_url):
                raise
            return None
        unreachable.clear()
        return entry

    def history(self, prompt_id: str, timeout: float | None = None) -> dict | None:
        """The /history entry of ``prompt_id``, or None while it has none."""
        info = self._json("GET", f"/history/{prompt_id}", timeout=timeout)
        return info.get(prompt_id)

    def last_model_files(self) -> set[str]:
        """Model file names used by the most recent prompt in the server's
        history (empty when it has none, e.g. right after a start)."""
        info = self._json("GET", "/history?max_items=1")
        names: set[str] = set()
        for entry in (info or {}).values():
            prompt = entry.get("prompt") if isinstance(entry, dict) else None
            graph = prompt[2] if isinstance(prompt, list) and len(prompt) > 2 else {}
            for node in (graph or {}).values():
                for key, value in ((node or {}).get("inputs") or {}).items():
                    if key in MODEL_INPUTS and isinstance(value, str):
                        names.add(value)
        return names

    def queue(self, timeout: float | None = None) -> dict:
        """GET /queue (running and pending prompts)."""
        return self._json("GET", "/queue", timeout=timeout)

    def interrupt(self) -> None:
        """POST /interrupt: stop the prompt that is running now."""
        self._json("POST", "/interrupt", {})

    def view(self, filename: str, subfolder: str = "", folder_type: str = "output") -> bytes:
        """Download an output (or input/temp) image through /view."""
        query = urlencode({"filename": filename, "subfolder": subfolder, "type": folder_type})
        # Fetching a finished file is safe to repeat. A dropped LAN connection
        # here should not force the artist to run the entire graph again.
        # A silent server is asked once more; a closed connection is made a few times more, also while nobody
        # answers at the other end for a moment (a tunnel that is being opened again).
        timeout = limit = max(self.timeout, 120)
        start = time.monotonic()
        rests, dropped, silent = list(VIEW_RESTS), False, False
        while True:
            try:
                return self._request("GET", f"/view?{query}", timeout=limit)
            except (ComfyApiError, IncompleteRead) as error:
                kind = "" if getattr(error, "status", None) else failure_kind(error)
                dropped = dropped or kind == "closed"
                if kind == "timeout" and not silent:
                    silent, rest = True, 0.0
                elif rests and dropped and kind in ("closed", "refused", "unreachable"):
                    rest = rests.pop(0)
                else:
                    raise
                remaining = timeout - (time.monotonic() - start) - rest
                if remaining < 1:
                    raise
            if rest:
                self._rest(rest)
            limit = min(remaining, max(10, self.timeout))

    def free(self, unload_models: bool = True, free_memory: bool = True) -> None:
        """Ask the server to release models and VRAM."""
        self._json("POST", "/free", {"unload_models": unload_models, "free_memory": free_memory})

    def clear_cache(self, settle: float = 1.0) -> None:
        """Drop the server's cached node outputs and keep its models loaded. The server does this
        between prompts, so wait ``settle`` seconds before queueing the next one."""
        self.free(unload_models=False, free_memory=True)
        time.sleep(settle)

    # job tracking --------------------------------------------------------

    def clear_queue(self) -> None:
        """Remove every pending prompt from the queue."""
        self._json("POST", "/queue", {"clear": True})

    def cancel_prompt(self, prompt_id: str, timeout: float | None = None) -> None:
        """Delete only our pending prompt; a running job may finish on the server.

        ComfyUI's bare interrupt endpoint targets whichever job is currently running.
        A queue-read followed by interrupt has a race, so shared backends must
        never use it for cancellation (see :meth:`interrupt_prompt`). The caller
        discards a late result. The prompt is remembered as cancelled here, so a
        later run can say it waits for it (``cancelled_here``).
        """
        if prompt_id:
            with _REGISTRY_LOCK:
                ids = _CANCELLED.setdefault(self.base_url, [])
                if prompt_id not in ids:
                    ids.append(prompt_id)
                    del ids[:-20]
            self._json("POST", "/queue", {"delete": [prompt_id]}, **({"timeout": timeout} if timeout else {}))

    def interrupt_prompt(self, prompt_id: str, timeout: float | None = None) -> None:
        """Stop ``prompt_id`` if it is the one running, and nothing else: POST /interrupt with its id, which ComfyUI
        honours from 0.3.57 on (``prompt_interrupt_supported``). Never a bare interrupt."""
        if prompt_id:
            self._json("POST", "/interrupt", {"prompt_id": prompt_id}, timeout=timeout)

    def _queued_text(self, prompt_id: str) -> str:
        """What our queued prompt waits for, from /queue: a run this process cancelled that still runs there, or the
        jobs ahead of it. "" when that cannot be told (no answer, or our prompt is not waiting)."""
        try:
            info = self.queue(timeout=POLL_TIMEOUT_S)
        except ComfyApiError:
            return ""
        running = [i for i in (info or {}).get("queue_running") or () if isinstance(i, (list, tuple)) and len(i) > 1]
        pending = [i for i in (info or {}).get("queue_pending") or () if isinstance(i, (list, tuple)) and len(i) > 1]
        ours = next((item for item in pending if item[1] == prompt_id), None)
        if ours is None:
            return ""
        mine = set(cancelled_here(self.base_url))
        if any(item[1] in mine for item in running):
            return "Waiting for your cancelled run to finish…"
        try:  # the pending list is the server's heap, not in order: what runs first has the lower number
            ahead = len(running) + sum(1 for item in pending if item[1] != prompt_id and item[0] < ours[0])
        except TypeError:
            ahead = len(running) + len(pending) - 1
        if ahead < 1:
            return ""
        return "1 job ahead of yours…" if ahead == 1 else f"{ahead} jobs ahead of yours…"

    def cancel_generation(
        self,
        prompt_id: str | None,
        *,
        shared_queue: bool,
        timeout: float | None = None,
        stop_running: bool = False,
    ) -> None:
        """Cancel according to whether Roodini manages the server's queue. On a shared server only our prompt is
        deleted from the queue, each request within ``timeout``; ``stop_running`` also stops it if it is the one
        running, where the server can stop one prompt by its id (``prompt_interrupt_supported``): never another
        job."""
        if shared_queue:
            if prompt_id:
                try:
                    self.cancel_prompt(prompt_id, timeout=timeout)
                except ComfyApiError:
                    pass
                if stop_running and prompt_interrupt_supported(self):
                    try:
                        self.interrupt_prompt(prompt_id, timeout=timeout)
                    except ComfyApiError:
                        pass
            return
        for action in (self.interrupt, self.clear_queue):
            try:
                action()
            except ComfyApiError:
                pass

    def wait_for(
        self,
        prompt_id: str,
        total_steps: int,
        deadline: float,
        progress: ProgressCallback | None = None,
        poll_interval: float = 1.0,
        preview: Callable[[bytes], None] | None = None,
        cancel: Callable[[], bool] | None = None,
        activity_extension: float = 0.0,
        wait_for_queue: bool = False,
        shared_queue: bool = False,
    ) -> dict:
        """Block until ``prompt_id`` finishes; return ``history[prompt_id]``.

        With ``activity_extension`` the deadline moves to at least that many
        seconds after every websocket message (progress, node or preview), so
        a job that keeps reporting progress is never cut off by the estimate.

        Uses the websocket for step-level progress (and binary preview frames,
        handed raw to ``preview``) and falls back to polling ``/history`` when
        it is not available. ``cancel()`` is polled every loop; when it
        returns True, a managed server is interrupted and its queue cleared.
        On a shared server only this pending prompt is removed and a running
        job is left to finish, unless the server can stop this one prompt by
        its id (see ``prompt_interrupt_supported``). Either way its result is
        discarded and :class:`ComfyApiError` ("cancelled") is raised. Raises
        :class:`ComfyApiError` on timeout and :class:`ComfyExecutionError`
        on failure.

        With a watcher on the server (``watch``), every websocket message counts
        as an answer, and while our prompt waits in the queue the progress line
        says what it waits for (``_queued_text``).
        """
        ws: WebSocket | None = None
        try:
            ws = WebSocket(ws_url(self.base_url, self.client_id), timeout=5.0)
            ws.connect()
            ws.settimeout(poll_interval)
        except (WebSocketError, OSError):
            ws = None
        done_steps = 0
        unreachable: dict[str, float] = {}  # since when /history has not answered
        queued_text = "Waiting for the AI backend..."
        if progress:
            progress(0.0, queued_text)
        last_poll = 0.0
        begun = last_queue = time.monotonic() if self.base_url in _WATCHERS else 0.0  # the queue line needs a watcher
        moving = False  # our prompt has sent progress or a node event
        try:
            while True:
                now = time.monotonic()
                if now > deadline:
                    # Waiting behind someone else's render is not an inference
                    # timeout. Only extend while our exact prompt remains queued.
                    pending = self.queue(timeout=POLL_TIMEOUT_S).get("queue_pending", []) if wait_for_queue else []
                    if any(len(item) > 1 and item[1] == prompt_id for item in pending):
                        deadline = now + max(60.0, activity_extension)
                        if progress:
                            progress(0.0, "Waiting for earlier jobs on the selected backend...")
                    else:
                        raise ComfyApiError("timed out waiting for the backend")
                if cancel and cancel():
                    self.cancel_generation(
                        prompt_id, shared_queue=shared_queue, timeout=CANCEL_TIMEOUT_S, stop_running=True
                    )
                    raise ComfyApiError("cancelled by the user")
                if (progress and not moving and not unreachable and self.base_url in _WATCHERS
                        and now - begun >= 3.0 and now - last_queue >= 3.0):
                    last_queue = now
                    text = self._queued_text(prompt_id)
                    if text:
                        progress(0.0, text)
                if ws is not None:
                    try:
                        opcode, payload = ws.recv()
                    except TimeoutError:
                        opcode, payload = None, b""
                    except (WebSocketError, OSError):
                        ws = None
                        opcode, payload = None, b""
                    if opcode is not None:
                        _seen(self.base_url, True)  # the server is there
                    if opcode is not None and activity_extension > 0:
                        deadline = max(deadline, time.monotonic() + activity_extension)
                    if opcode == OP_BINARY and preview is not None:
                        try:
                            preview(payload)
                        except Exception:  # noqa: BLE001 - previews are best effort
                            pass
                    if opcode == OP_TEXT:
                        msg = json.loads(payload.decode("utf-8"))
                        kind, data = msg.get("type"), msg.get("data") or {}
                        if data.get("prompt_id") not in (None, prompt_id) and kind != "status":
                            continue
                        if kind in ("progress", "executing") and data.get("prompt_id") == prompt_id:
                            moving = True
                        if kind == "progress":
                            value, maximum = data.get("value", 0), max(1, data.get("max", 1))
                            frac = (done_steps + value) / max(total_steps, maximum)
                            if progress:
                                progress(min(0.99, frac), f"Generating... step {value}/{maximum}")
                            if value >= maximum:
                                done_steps += maximum
                        elif kind == "executing":
                            node = data.get("node")
                            if node is None and data.get("prompt_id") == prompt_id:
                                break  # finished
                            if progress and node is not None:
                                progress(min(0.99, done_steps / max(1, total_steps)), f"Running node {node}...")
                        elif kind == "execution_error" and data.get("prompt_id") == prompt_id:
                            raise ComfyExecutionError(
                                data.get("exception_message", "execution error"),
                                data.get("exception_type", ""),
                                data.get("node_type", ""),
                                "\n".join(data.get("traceback", []) or []),
                            )
                        elif kind == "execution_interrupted" and data.get("prompt_id") == prompt_id:
                            raise ComfyApiError("generation was interrupted")
                # Poll the history as a safety net (and as the only signal
                # when the websocket is unavailable).
                if now - last_poll >= poll_interval:
                    last_poll = now
                    if ws is None:
                        time.sleep(poll_interval)
                    entry = self._history_patiently(prompt_id, unreachable)
                    if entry:
                        status = entry.get("status", {})
                        if status.get("status_str") == "error":
                            raise ComfyExecutionError(_status_message(status))
                        break
        finally:
            if ws is not None:
                ws.close()
        entry = None
        for _ in range(30):
            entry = self._history_patiently(prompt_id, unreachable)
            if entry:
                break
            time.sleep(0.5)
        if not entry:
            raise ComfyApiError("the backend finished but produced no history entry")
        status = entry.get("status", {})
        if status.get("status_str") == "error":
            raise ComfyExecutionError(_status_message(status))
        if progress:
            progress(1.0, "Done")
        return entry

    def output_images(self, history_entry: dict, node_id: str | None = None) -> list[bytes]:
        """Download the images ``node_id`` produced: its saved ("output") images, or when it saved none its previews
        ("temp", PreviewImage); without a node, every saved image. Each download is noted for the clean-up at the end
        of the job (``engine_files``)."""
        outputs = history_entry.get("outputs", {})
        images: list[bytes] = []
        for nid, out in outputs.items():
            if node_id is not None and nid != node_id:
                continue
            found = [img for img in out.get("images", []) if img.get("type") in ("output", "temp")]
            saved = [img for img in found if img.get("type") == "output"]
            for img in saved if saved or node_id is None else found:
                kind, subfolder = img["type"], img.get("subfolder", "")
                data = self.view(img["filename"], subfolder, kind)
                engine_files.note(self.base_url, kind, subfolder, img["filename"], data)
                images.append(data)
        return images


# Node inputs that name a model file (used to tell a warm model from a cold one).
MODEL_INPUTS = frozenset(
    ("ckpt_name", "unet_name", "clip_name", "clip_name1", "clip_name2", "vae_name", "model_name", "head", "patch")
)


def _status_message(status: dict) -> str:
    for msg in status.get("messages", []):
        if isinstance(msg, list) and len(msg) == 2 and msg[0] == "execution_error":
            data = msg[1] or {}
            return f"{data.get('exception_type', '')}: {data.get('exception_message', 'error')}"
    return "execution failed"


def _header_safe(value: str) -> str:
    """Make a value safe inside a quoted multipart header parameter: no quotes,
    backslashes, CR/LF or other control characters, ASCII only."""
    out = "".join(c if 32 <= ord(c) < 127 and c not in '"\\' else "_" for c in str(value))
    return out or "_"
