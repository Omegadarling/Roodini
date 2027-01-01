# OpenFill - generative fill for GIMP 3
# Copyright (C) 2026 Beckett Harriman
# SPDX-License-Identifier: Apache-2.0
"""ServerManager: find a healthy backend or start one, hidden.

The plug-in process is short-lived, so the long-running work is delegated to
``supervisor.py`` (a detached process). This module only knows how to read
the supervisor's state file, health-check the URL and launch the supervisor.

Roodini's own engine is told apart from a ComfyUI of the person's own (:meth:`ServerManager.own_engine`): it gets
another port when its usual one is taken, a first start may take its time, and a ComfyUI that somebody else runs on
that port is not taken for it. Every other engine is used, started and waited for as it is set up.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from . import engine_doctor, legacy, setup_state
from .backend import BackendUnavailable, GenerationCancelled
from .comfy_api import ComfyClient
from .config import (
    ENGINE_FOLDER,
    Paths,
    Settings,
    comfy_layout,
    comfy_problem,
    engine_state,
    in_app_bundle,
    windows_path_problem,
)
from .setup_state import refused, tail_of
from .shared_files import drop, held, read_json, write_json
from .supervisor import (
    EXIT_FILE,
    STDERR_FILENAME,
    WATCHERS_DIRNAME,
    WorkerCaller,
    pid_is_python,
    popen_detached,
    ports_of,
    same_path,
)

ProgressCallback = Callable[[float, str], None]
IS_WINDOWS = sys.platform == "win32"
SUPERVISOR_STDERR_FILENAME = STDERR_FILENAME
MORE_PORTS = 10  # how many after the usual one are tried for Roodini's own engine
FIRST_START = 15 * 60.0  # seconds a start of it may take in all, while its log still grows
QUIET_START = 20.0  # a start that takes longer is a first one: say that this is normal
# ComfyUI's own words, and Python's, for a port that went to somebody else (or that Windows keeps for itself).
_PORT_LOST_RE = re.compile(r"is already in use on address|attempting to bind on address", re.I)
_ANSI_RE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])")


def strip_ansi(text: str) -> str:
    """``text`` without ANSI escape sequences (colors, cursor moves) as ComfyUI writes them to its log."""
    return _ANSI_RE.sub("", text)


def port_in_use_message(host: str, port: int) -> str:
    """Plain-words error for a port that another program already holds."""
    free = 8190 if port != 8190 else 8191
    return (
        f"Port {port} is used by another program (it is not ComfyUI). Close that program, or set a free "
        f"port in the ComfyUI URL in Filters > Roodini > Generative Fill Settings (for example http://{host}:{free})."
    )


class EngineDidNotStart(BackendUnavailable):
    """Roodini's own engine did not start. ``reason`` is the start doctor's word for it (engine_doctor.reason), ``detail``
    what it goes by."""

    def __init__(self, message: str, reason: str = "unknown", detail: str = "") -> None:
        super().__init__(message)
        self.reason, self.detail = reason, detail


def port_free(host: str, port: int) -> bool:
    """ComfyUI could listen on ``host:port`` now, asked in the way it asks itself: nobody does, and Windows does not keep the
    port for itself."""
    try:
        with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM) as s:
            if not IS_WINDOWS:  # there an address that was used a moment ago would count as taken
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((host, port))
        return True
    except (OSError, OverflowError):
        return False


def port_answers(host: str, port: int, timeout: float = 1.0) -> bool:
    """True when something accepts a TCP connection on ``host:port``."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _hidden_python() -> str:
    """Interpreter for the supervisor: the console-less twin of ours if any."""
    exe = Path(sys.executable)
    if IS_WINDOWS:
        for name in ("pythonw.exe", "pythonw3.exe"):
            candidate = exe.with_name(name)
            if candidate.exists():
                return str(candidate)
    return str(exe)


def helper_python(
    executable: str,
    platform: str,
    comfy_python: str | Path | None,
    which: Callable[..., str | None] = shutil.which,
    path_env: str | None = None,
) -> str:
    """Interpreter for the supervisor and task worker.

    On macOS, GIMP signs the Python in GIMP.app with a launch constraint: only
    GIMP may start it, and the kernel kills it when a plug-in does
    ("Launch Constraint Violation"). There the helpers run on ComfyUI's own
    Python (the supervisor needs only the standard library), else on the first
    python3 on PATH outside an app bundle. Everywhere else: ``executable``.
    """
    if platform != "darwin" or not in_app_bundle(executable):
        return executable
    if comfy_python and Path(comfy_python).exists() and not in_app_bundle(comfy_python):
        return str(comfy_python)
    path_env = os.environ.get("PATH", "") if path_env is None else path_env
    outside = os.pathsep.join(d for d in path_env.split(os.pathsep) if d and not in_app_bundle(d))
    return which("python3", path=outside) or executable


class ServerManager:
    """Reads the supervisor's state, health-checks the backend and starts it hidden when needed."""

    def __init__(self, settings: Settings, paths: Paths, logger: logging.Logger | None = None) -> None:
        self.settings = settings
        self.paths = paths
        self.log = logger
        # The process the backend serves; it stops when this one ends. GIMP plug-ins are
        # children of GIMP (the default, the parent pid); the PhotoCraft companion sets its own.
        self.watch_pid: int | None = None
        self.watch_name = ""  # the watched process's executable name, set with watch_pid
        # What runs as the task worker and the supervisor. The setup's first window starts from an unzipped folder and names
        # the installed copy here, so nothing runs from a folder the person may delete.
        self.helper_script = Path(__file__).with_name("supervisor.py")
        self._caller: WorkerCaller | None = None
        self._woke = (float("-inf"), 0)  # when this process started a task worker, and how many had begun by then
        self._log_from = 0  # where the engine's log began to be about its last start
        self._elsewhere = ""  # where Roodini's own engine was found running, although this profile did not start it
        self._last_task = 0  # the number of the last task
        self.asked = False  # somebody has pressed Start: see ``may_start``

    # state ---------------------------------------------------------------

    def state_path(self) -> Path:
        """The ``server-state.json`` of the supervisor serving this profile: our own, or, while a supervisor that the
        version before the rename started still runs from the old ``openfill`` folder (and ours has none), that
        one, so its ComfyUI is used, kept alive and stopped like our own instead of a second one being started."""
        own = self.paths.state
        old = getattr(self.paths, "legacy", None)
        if old is None or own.exists():
            return own
        try:
            state = json.loads((Path(old) / own.name).read_text(encoding="utf-8"))
            pid = int(state.get("supervisor_pid") or 0) if isinstance(state, dict) else 0
        except (OSError, ValueError, TypeError):
            return own
        return Path(old) / own.name if pid and pid_is_python(pid) else own

    def read_state(self) -> dict[str, Any]:
        """``server-state.json`` as written by the supervisor; ``{}`` when absent or broken."""
        if self.settings.remote_fibo:
            return {}
        return read_json(self.state_path(), tries=8)

    def _write_state(self, state: dict[str, Any]) -> None:
        write_json(self.state_path(), state, tries=8, sync=False, shared=True)

    def touch(self) -> None:
        """Record activity so the idle timeout restarts."""
        if self.settings.remote_fibo:
            return
        state = self.read_state()
        if state:
            self.register_watcher()
            state["last_used"] = time.time()
            try:
                self._write_state(state)
            except OSError:
                pass

    def register_watcher(self, gimp_pid: int | None = None) -> None:
        """Tell the supervisor that this GIMP uses the managed backend too, so it is not shut down
        when the GIMP that started it exits while this one still needs it."""
        if self.settings.remote_fibo:
            return
        try:
            folder = self.state_path().parent / WATCHERS_DIRNAME  # the supervisor in use reads its own folder
            folder.mkdir(parents=True, exist_ok=True)
            pid = gimp_pid or self.watch_pid or os.getppid()
            # A companion (not a GIMP) records its own process name, so the supervisor can tell
            # it apart from an unrelated program that later gets the same pid.
            (folder / str(pid)).write_text(self.watch_name if self.watch_pid else "", encoding="utf-8")
        except OSError:
            pass

    def request_stop(self) -> bool:
        """Ask the supervisor to shut the backend down. Returns True if asked."""
        if self.settings.remote_fibo:
            return False
        state = self.read_state()
        if not state:
            return False
        state["stop"] = True
        try:
            self._write_state(state)
        except OSError:
            return False
        if self.log:
            self.log.info("stop requested for backend pid %s", state.get("server_pid"))
        return True

    @property
    def may_start(self) -> bool:
        """Roodini starts the engine on this computer whenever it is needed: the setting says so, or somebody has pressed Start in
        this session, which leaves the setting alone."""
        return bool(self.settings.autostart) or self.asked

    # health --------------------------------------------------------------

    def url(self) -> str:
        """URL of the running managed backend, else the configured one."""
        if self.settings.remote_fibo:
            return self.settings.active_url
        elsewhere = self._elsewhere if self._elsewhere and self.own_engine() else ""  # another one may have been chosen since
        return self.read_state().get("url") or elsewhere or self.settings.active_url

    def is_healthy(self, url: str | None = None) -> bool:
        """True when the selected backend answers at ``url``."""
        if self.settings.backend == "a1111":
            from .backends.a1111 import A1111Backend

            return A1111Backend(url or self.settings.a1111_url).health().ok
        return self.answers(url)

    def own_engine(self) -> dict[str, Path] | None:
        """The layout of Roodini's own engine when that is the one in use here, None for every other: a ComfyUI of the
        person's own, one on another computer, or none."""
        if self.settings.remote_fibo or self.settings.backend != "comfyui" or not self.settings.comfy_dir:
            return None
        root = Path(self.settings.comfy_dir)
        if root.name != ENGINE_FOLDER:
            return None
        if engine_state(root.parent).get("folder") != root.name:  # one that a version before that file put in place
            managed = [legacy.managed_engine_dir(), *legacy.managed_engine_dirs()]
            if not any(os.path.normcase(str(root.parent)) == os.path.normcase(str(folder)) for folder in managed):
                return None
        return comfy_layout(root)

    def answers(self, url: str | None = None, timeout: float = 3.0) -> bool:
        """The ComfyUI in use answers at ``url``. Where Roodini starts its own engine, or still puts it in place, a ComfyUI
        that somebody else runs on that port is not it, and knows nothing of Roodini's models."""
        client = ComfyClient(url or self.url())
        ours = self.may_start and not self.settings.remote_fibo
        if ours and setup_state.under_construction(self.settings.comfy_dir):
            return False
        own = self.own_engine() if ours else None
        if own is None:
            return client.is_alive(timeout=timeout)
        main = client.runs_from(timeout=timeout)
        if main is None:
            return False
        if os.path.isabs(main):  # GIMP's Roodini may have started it, for both share it
            return main in (self.read_state().get("command") or ()) or same_path(main, own["main"])
        # Started by hand, from its own folder: its command line names no folder then, but Windows knows whose port that is.
        return _split_host_port(client.base_url)[1] in ports_of(own["python"])

    def _runs_already(self, python: Path) -> str:
        """The address of Roodini's own engine when it runs although no supervisor of this profile started it: GIMP's Roodini
        did, or the person, by hand. A second one beside it would only take the card's memory away from it."""
        for port in ports_of(python):
            url = f"http://127.0.0.1:{port}"
            if ComfyClient(url).runs_from(timeout=10.0) is not None:
                return url
        return ""

    def _supervised(self) -> str:
        """The address of the engine that a supervisor of this profile looks after now, "" when there is none."""
        state = self.read_state()
        try:
            alive = pid_is_python(int(state.get("supervisor_pid") or 0))
        except (TypeError, ValueError):
            return ""
        return str(state.get("url") or "").rstrip("/") if alive else ""

    # start ---------------------------------------------------------------

    def ensure_running(self, progress: ProgressCallback | None = None, cancel: Callable[[], bool] | None = None) -> str:
        """Return a healthy base URL, starting the backend if allowed."""
        url = self.url()
        if self.settings.remote_fibo:
            from .sources import get_source

            source = get_source(self.settings.fibo_source, self.settings.comfy_servers)
            if source.ssh_alias:
                from roodini_photocraft.comfy_connection import ensure_connection, tunnel_alive

                if progress and not tunnel_alive(url):
                    progress(0.0, f"Connecting to {source.label}…")
                try:
                    ensure_connection(url, self.paths.base.parent, source_id=source.id)
                except (OSError, RuntimeError) as err:
                    raise BackendUnavailable(str(err)) from err
                return url
        healthy = self.is_healthy(url)
        if not healthy and self.settings.remote_fibo:
            from . import job_inputs

            if job_inputs.retry_after_disconnect(url):
                # A busy engine can miss one probe between two successful passes.
                # Recheck availability only. Never replay a submitted prompt.
                if cancel and cancel():
                    raise GenerationCancelled("cancelled while checking the AI backend")
                healthy = self.is_healthy(url)
                if cancel and cancel():
                    raise GenerationCancelled("cancelled while checking the AI backend")
        if healthy:
            self.touch()
            return url
        if self.settings.remote_fibo:
            label = source.label
            raise BackendUnavailable(
                f"{label} is not answering at {url}. Start ComfyUI on {label}, then use Engine > Check."
            )
        if self.settings.backend == "a1111":
            raise BackendUnavailable(
                f"AUTOMATIC1111 WebUI is not answering at {self.settings.a1111_url}. "
                "Start it with --api, or switch the backend to ComfyUI in the settings."
            )
        if not self.may_start:
            raise BackendUnavailable(
                f"ComfyUI is not running at {url}. Start ComfyUI yourself, or turn on 'Start backend "
                "automatically' in Filters > Roodini > Generative Fill Settings, then press Check backend."
            )
        return self.start(progress, cancel)

    def start(self, progress: ProgressCallback | None = None, cancel: Callable[[], bool] | None = None) -> str:
        """Launch the backend supervisor detached and wait until ComfyUI answers."""
        if self.settings.remote_fibo:
            from .sources import get_source

            raise BackendUnavailable(
                f"ComfyUI is managed separately on {get_source(self.settings.fibo_source, self.settings.comfy_servers).label}."
            )
        layout = comfy_layout(self.settings.comfy_dir)
        if layout is None:
            problem = comfy_problem(self.settings.comfy_dir)
            if setup_state.under_construction(self.settings.comfy_dir):  # nothing to install or to choose: it comes by itself
                raise BackendUnavailable(problem)
            raise BackendUnavailable(
                f"{problem} Install ComfyUI there or set the ComfyUI folder in Filters > Roodini > Generative Fill Settings."
            )
        problem = windows_path_problem(layout["python"])
        if problem:
            raise BackendUnavailable(problem)
        self.paths.ensure()
        self._drop_stale_cpu_flag()
        if self.own_engine() is not None:
            return self._start_own(layout, progress, cancel)
        url = self.settings.url
        host, port = _split_host_port(url)
        # Something already listening here is not a healthy ComfyUI (ensure_running checked), so launching
        # would only make ComfyUI load for half a minute and then fail to bind the port.
        if port_answers(host, port, timeout=1.0):
            if ComfyClient(url).is_alive(timeout=10.0):  # a busy ComfyUI that was slow to answer the first check
                self.touch()
                return url
            if self.log:
                self.log.warning("port %s on %s is taken by a program that is not ComfyUI", port, host)
            raise BackendUnavailable(port_in_use_message(host, port))
        self._launch(layout, host, port)
        return self._wait_ready(url, progress, cancel)

    def _start_own(self, layout: dict[str, Path], progress: ProgressCallback | None, cancel: Callable[[], bool] | None) -> str:
        """Start Roodini's own engine. Its usual port may belong to somebody else, and may be lost between the look and the
        moment in which the engine takes it, half a minute later: then it gets the next one."""
        host, first = _split_host_port(self.settings.url)
        tried: set[int] = set()
        self._elsewhere = ""
        for attempt in range(4):
            url = self._supervised()  # starting, or too busy to answer: a second one would only leave again
            if not url:
                usual = f"http://{host}:{first}"
                if first not in tried and port_answers(host, first, timeout=1.0) and self.answers(usual, timeout=10.0):
                    self.touch()
                    return usual
                self._elsewhere = self._runs_already(layout["python"])
                if self._elsewhere:
                    return self._elsewhere
                port = next((p for p in range(first, first + MORE_PORTS + 1)
                             if p not in tried and not port_answers(host, p, timeout=0.5) and port_free(host, p)), None)
                if port is None:
                    raise BackendUnavailable(port_in_use_message(host, first))
                if port != first and self.log:
                    self.log.info("port %s is not free: the AI engine gets %s", first, port)
                url = f"http://{host}:{port}"
                drop(self.paths.base / EXIT_FILE)
                try:
                    self._launch(layout, host, port)
                except OSError as err:  # Windows did not let Roodini's own helper program start
                    raise EngineDidNotStart(f"ComfyUI did not start at {url}: {err}", refused(err), str(err)) from err
            try:
                return self._wait_own(url, layout, progress, cancel)
            except EngineDidNotStart as err:
                if err.reason not in ("port", "ended") or attempt == 3:
                    raise
                if err.reason == "port":
                    tried.add(_split_host_port(url)[1])
        raise AssertionError("unreachable")

    def _launch(self, layout: dict[str, Path], host: str, port: int) -> None:
        gimp_pid = self.watch_pid or os.getppid()
        cmd = [
            self._helper_python(),
            str(self.helper_script),
            "--mode",
            "backend",
            "--python",
            str(layout["python"]),
            "--main",
            str(layout["main"]),
            "--cwd",
            str(layout["cwd"]),
            "--host",
            host,
            "--port",
            str(port),
            "--base",
            str(self.paths.base),
            "--config",
            str(self.paths.config),
            "--watch-pid",
            str(gimp_pid),
            "--idle-minutes",
            str(self.settings.idle_timeout_minutes),
        ]
        if self.settings.extra_server_args.strip():
            # one argv item: a separate value starting with "-" (--cpu) would be read as an option
            cmd.append(f"--extra-args={self.settings.extra_server_args.strip()}")
        if self.log:
            self.log.info("launching supervisor (gimp pid %s): %s", gimp_pid, " ".join(cmd))
        self._log_from = _size(self._server_log)
        self._spawn_detached(cmd)

    # tasks (downloads, node installs) -------------------------------------

    @property
    def tasks_dir(self) -> Path:
        """Queue folder the supervisor's task worker polls."""
        return self.paths.base / "tasks"

    def task_worker_alive(self) -> bool:
        """Somebody works on the queue: the holder of the worker's lock, or, right after an update, a worker of 0.52 or
        older, which is told by its pid (a reused pid does not count)."""
        return held(self.paths.base / setup_state.WORKER_LOCK) or bool(setup_state.old_worker(self.paths.base))

    def send_worker_home(self, wait: float = 40.0) -> bool:
        """Before the files the worker runs from are replaced (an update, the uninstaller): it puts its task back into the
        queue, keeps what it loaded, and ends. True when no worker runs any more. For two minutes nobody starts another
        one, or until :meth:`let_worker_back`."""
        return setup_state.send_worker_home(self.paths.base, wait)

    def let_worker_back(self) -> None:
        """The new files are in place: the worker may start again."""
        setup_state.let_worker_back(self.paths.base)

    def resume_tasks(self) -> None:
        """Whoever shows the queue makes sure that somebody is at it: tasks that an earlier session or a worker that was
        killed left go on. The parts of a setup do not, their window looks after them (setup_state.Looks)."""
        if not self.settings.remote_fibo:
            self._caller = self._caller or WorkerCaller(self.paths.base, self.ensure_task_worker)
            self._caller.look(self.settings.comfy_dir)

    def ensure_task_worker(self) -> None:
        """Make sure something will process queued tasks. One that was started a moment ago does so in a moment: five parts of a
        setup are queued at once. Unless it has come and gone since: then the next one is needed now."""
        now, begun = time.monotonic(), setup_state.worker_said(self.paths.base)["runs"]
        if (now - self._woke[0] < 3 and begun == self._woke[1]) or self.task_worker_alive() \
                or setup_state.sent_home(self.paths.base):
            return
        cmd = [
            self._helper_python(),
            str(self.helper_script),
            "--mode",
            "tasks",
            "--base",
            str(self.paths.base),
            "--config",
            str(self.paths.config),
        ]
        if self.log:
            self.log.info("launching task worker: %s", " ".join(cmd))
        self._spawn_detached(cmd)
        self._woke = now, begun

    def queue_task(self, task: dict[str, Any]) -> str:
        """Write ``task`` to the queue (atomically) and make sure a worker runs; returns its id."""
        self.tasks_dir.mkdir(parents=True, exist_ok=True)
        # The numbers are the order. Two tasks can come within a millisecond, and a clock can be set back.
        self._last_task = max(self._last_task + 1, int(time.time() * 1000))
        task_id = task.get("id") or f"{self._last_task}-{task.get('type', 'task')}"
        task["id"] = task_id
        task.setdefault("queued", time.time())
        write_json(self.tasks_dir / f"{task_id}.json", task)
        self.ensure_task_worker()
        if self.log:
            self.log.info("queued task %s (%s)", task_id, task.get("type"))
        return task_id

    def task_status(self) -> dict[str, Any]:
        """The worker's ``tasks-status.json`` (current task, queue, history).

        A "current" task whose worker is gone (killed, or shut down with GIMP mid-download)
        is dropped, so the Models tab does not show a download that nobody is doing."""
        status = read_json(self.paths.base / setup_state.STATUS_FILE)
        if status.get("current") and not self.task_worker_alive():
            status["current"] = None
        return status

    def request_cancel(self) -> None:
        """Cancel the running task and drop everything still queued."""
        if self.settings.remote_fibo:
            return
        self.tasks_dir.mkdir(parents=True, exist_ok=True)
        (self.tasks_dir / "cancel").write_text(str(time.time()), encoding="utf-8")
        # also drop anything still waiting in the queue, and what a worker that is gone was at
        gone = not self.task_worker_alive()
        for p in self.tasks_dir.glob("*.json"):
            if gone or not p.name.endswith(".running.json"):
                try:
                    p.unlink()
                except OSError:
                    pass

    def pending_tasks(self) -> list[dict[str, Any]]:
        """Decoded queued tasks, oldest first."""
        out = []
        worker = None
        for p in sorted(self.tasks_dir.glob("*.json")) if self.tasks_dir.is_dir() else []:
            if p.name.endswith(".running.json"):
                worker = self.task_worker_alive() if worker is None else worker
                if not worker:
                    continue  # left by a worker that is gone; the next worker re-queues it
            task = read_json(p, tries=4)
            if task:
                out.append(task)
        return out

    @property
    def supervisor_stderr_log(self) -> Path:
        """Where the supervisor's stderr goes (argument errors, crashes before its own log is open)."""
        return self.paths.base / SUPERVISOR_STDERR_FILENAME

    def _drop_stale_cpu_flag(self) -> None:
        """Download ComfyUI adds --cpu for its own folder on a PC without an NVIDIA card; once the
        user points Roodini at another ComfyUI, that flag would keep it on the processor."""
        from .comfy_setup import default_install_dir  # imported here: comfy_setup is not needed otherwise

        if not self.settings.drop_stale_cpu_flag(default_install_dir() / "ComfyUI_windows_portable"):
            return
        try:
            self.settings.save(self.paths.config)
        except OSError as err:
            if self.log:
                self.log.warning("could not save the settings without --cpu: %s", err)
        if self.log:
            self.log.info("removed --cpu: it was added for another ComfyUI folder than %s", self.settings.comfy_dir)

    def _helper_python(self) -> str:
        """See :func:`helper_python`; ComfyUI's interpreter comes from the configured folder."""
        layout = comfy_layout(self.settings.comfy_dir) if self.settings.comfy_dir else None
        return helper_python(_hidden_python(), sys.platform, layout["python"] if layout else None)

    def _spawn_detached(self, cmd: list[str]) -> None:
        """Start ``cmd`` detached and hidden; its stderr is appended to :attr:`supervisor_stderr_log`."""
        try:
            self.paths.base.mkdir(parents=True, exist_ok=True)
            stderr: Any = open(self.supervisor_stderr_log, "ab")  # noqa: SIM115 - the child gets its own handle
        except OSError:
            stderr = subprocess.DEVNULL
        try:
            self._popen_detached(cmd, stderr)
        finally:
            if stderr is not subprocess.DEVNULL:
                stderr.close()

    def _popen_detached(self, cmd: list[str], stderr: Any) -> None:
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        if cmd and cmd[0] != _hidden_python():
            env.pop("PYTHONHOME", None)  # GIMP's Python home breaks any other interpreter
        popen_detached(cmd, stderr=stderr, env=env, log=self.log.info if self.log else None)

    def _wait_ready(self, url: str, progress: ProgressCallback | None, cancel: Callable[[], bool] | None = None) -> str:
        client = ComfyClient(url)
        timeout = max(30, int(self.settings.startup_timeout))
        started = time.monotonic()
        while time.monotonic() - started < timeout:
            elapsed = time.monotonic() - started
            if cancel and cancel():
                # stop waiting at once; the backend keeps starting and serves the next run
                if self.log:
                    self.log.info("cancelled while the backend was starting (%.0f s)", elapsed)
                raise GenerationCancelled("cancelled while the AI backend was starting")
            if progress:
                progress(min(0.95, elapsed / timeout), f"Starting the AI backend... {int(elapsed)} s")
            if client.is_alive(timeout=2.0):
                self.touch()
                if self.log:
                    self.log.info("backend ready at %s after %.0f s", url, elapsed)
                return url
            state = self.read_state()
            if state.get("status") == "failed" or (elapsed > 15 and not state):
                break
            time.sleep(1.5)
        elapsed = time.monotonic() - started
        tail = self.server_log_tail()
        if "already in use" in tail.lower():
            host, port = _split_host_port(url)
            raise BackendUnavailable(port_in_use_message(host, port))
        if self.log:
            self.log.warning("backend did not come up at %s after %.0f s; log tail:\n%s", url, elapsed, tail)
        raise BackendUnavailable(
            f"ComfyUI did not start at {url} (gave up after {elapsed:.0f} s). Check the ComfyUI folder and "
            "the extra server arguments in Filters > Roodini > Generative Fill Settings, then try again. "
            f"Last lines of the ComfyUI log ({self.paths.server_log}):\n{tail}"
        )

    def _wait_own(self, url: str, layout: dict[str, Path], progress: ProgressCallback | None,
                  cancel: Callable[[], bool] | None) -> str:
        """Wait until Roodini's own engine answers and return its address. A first start reads some thousand files past a
        virus scanner: it may take a quarter of an hour, as long as its log grows."""
        silence = max(30.0, float(self.settings.startup_timeout))
        whole = max(FIRST_START, silence)
        started = sign = time.monotonic()
        size, pid, over = _size(self._server_log), 0, self.paths.base / EXIT_FILE
        while True:
            now = time.monotonic()
            elapsed = now - started
            if cancel and cancel():
                # stop waiting at once; the backend keeps starting and serves the next run
                if self.log:
                    self.log.info("cancelled while the backend was starting (%.0f s)", elapsed)
                raise GenerationCancelled("cancelled while the AI backend was starting")
            if progress:
                words = ("Starting the AI backend..." if elapsed < QUIET_START
                         else "Starting the AI backend. The first time takes some minutes.")
                progress(min(0.95, elapsed / silence), f"{words} {int(elapsed)} s")
            url = self._supervised() or url
            if self.answers(url, timeout=2.0):
                self.touch()
                if self.log:
                    self.log.info("backend ready at %s after %.0f s", url, elapsed)
                return url
            state, grown = self.read_state(), _size(self._server_log)
            if grown != size:
                size, sign = grown, now
            pid = state.get("supervisor_pid") or pid
            self._log_from = state.get("log_from", self._log_from)
            if not state and (pid or elapsed > 45 or over.exists()) and not self.read_state():
                break  # the process that looks after it is gone, never came, or could not start it
            if state.get("status") == "failed" or now - sign > silence or elapsed > whole:
                self.request_stop()  # it says nothing any more: the next try gets a new one
                break
            time.sleep(1.0)
        raise self._start_failed(url, layout, elapsed, pid)

    def _start_failed(self, url: str, layout: dict[str, Path], elapsed: float, pid: Any) -> EngineDidNotStart:
        """Why Roodini's own engine did not start: the doctor reads what it wrote since."""
        said = read_json(self.paths.base / EXIT_FILE, tries=4)
        said = said if not pid or said.get("supervisor_pid") == pid else {}
        self._log_from = said.get("log_from", self._log_from)
        text, code = self._log_since_start(), said.get("code")
        if said.get("refused"):  # Windows did not let it start
            reason, detail = str(said["refused"]), str(said.get("reason") or "")
        elif _PORT_LOST_RE.search(text):
            reason, detail = "port", ""
        elif said and code is None:
            reason, detail = "ended", str(said.get("reason") or "")  # a request from before, not the engine
        elif not pid:
            reason, detail = "unknown", tail_of(self.supervisor_stderr_log)  # the helper program never came
        else:
            card = not engine_state(layout["cwd"].parent).get("cpu")
            reason, detail = engine_doctor.reason(text, code, layout["cwd"], card=card)
            reason = reason or "unknown"
        if self.log:
            self.log.warning("the AI engine did not start at %s after %.0f s (%s, code %s); its log:\n%s", url, elapsed,
                             reason, code, "\n".join(text.strip().splitlines()[-40:]))
        tail = "\n".join(text.strip().splitlines()[-8:]) or "(no backend log yet)"
        return EngineDidNotStart(
            f"ComfyUI did not start at {url} (gave up after {elapsed:.0f} s). Check the ComfyUI folder and "
            "the extra server arguments in Filters > Roodini > Generative Fill Settings, then try again. "
            f"Last lines of the ComfyUI log ({self._server_log}):\n{tail}", reason, detail,
        )

    @property
    def _server_log(self) -> Path:
        # the ComfyUI in use: of a supervisor running from the folder before the rename, its log is there
        return self.state_path().parent / self.paths.server_log.name

    def _log_since_start(self) -> str:
        """What ComfyUI wrote since this start of it, without colours."""
        try:
            with open(self._server_log, "rb") as f:
                f.seek(min(self._log_from, _size(self._server_log)))
                return strip_ansi(f.read(4 * 1024 * 1024).decode("utf-8", "replace")).replace("\r\n", "\n")
        except OSError:
            return ""

    def server_log_tail(self, lines: int = 8) -> str:
        """Last ``lines`` lines of the ComfyUI log, for error messages."""
        try:
            text = self._server_log.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return "(no backend log yet)"
        return "\n".join(strip_ansi(text).strip().splitlines()[-lines:])


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _split_host_port(url: str) -> tuple[str, int]:
    parsed = urlparse(url)
    return parsed.hostname or "127.0.0.1", parsed.port or 8188
