#!/usr/bin/env python3
# OpenFill - generative fill for GIMP 3
# Copyright (C) 2026 Beckett Harriman
# SPDX-License-Identifier: Apache-2.0
"""Backend supervisor: a tiny detached process that owns the ComfyUI server
and runs long tasks (model downloads, custom node installs) for the plug-in.

GIMP plug-in processes are short-lived, so something else has to keep the
server warm between calls, shut it down when GIMP exits, enforce the idle
timeout and carry on downloading after the dialog closed. This script is that
something. It is started by ``server.py`` with ``pythonw`` (no console).

Modes:
  --mode backend (default): start ComfyUI hidden (CREATE_NO_WINDOW, output to
      a log file, Job Object with KILL_ON_JOB_CLOSE), write server-state.json,
      exit when the watched GIMP pid disappears / idle timeout / stop request.
      It does no tasks: a download in this process would end with it. It starts
      a worker for those that nobody is at.
  --mode tasks: the worker. Processes queued tasks and exits when none that may
      run has been there for a while. One at a time per profile: it holds
      ``tasks.lock``.

Tasks are JSON files in ``<base>/tasks/``; progress goes to
``<base>/tasks-status.json`` which the plug-in polls, and so does the last word
on each part. A ``cancel`` file in the tasks folder cancels the running task, a
``quit`` file sends the worker home (its files are being replaced).

Depends only on the standard library plus the GIMP-free modules next to it
(``downloads``, ``catalog``, ``config``, ``log``).

Trust: task files are re-validated here against the shipped catalog and the
ComfyUI folder named in ``config.json`` (download URL, destination, size and
sha256; node repo, folder and commit; the interpreter that runs pip), so a
tampered task file cannot make the worker fetch or run anything the catalog
does not list. A task of the setup (``"plan": true``, setup_state.py) names only
its part: its folder comes from the wish in ``setup.json``, address, size and
SHA-256 from the shipped lists. Live (hub) entries the user picked are read from
``hub-selected.json`` and pass ``catalog.parse_live_entries`` first: one
safetensors/GGUF file from a Hugging Face or Civitai download URL into
``checkpoints``/``unet``/``diffusion_models``, everything else (companion
files, custom nodes) only as listed in the shipped catalog. Pids read from state files are checked against the process
image name before they are trusted, which guards against pid reuse.
"""

from __future__ import annotations

import argparse
import ctypes
import errno
import http.client
import ipaddress
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from roodini import (  # noqa: E402
    catalog,
    comfy_setup,
    computer,
    downloads,
    hardware,
    key_store,
    local_models,
    setup_state,
    uninstall_plan,
)
from roodini.comfy_api import urlopen  # noqa: E402
from roodini.config import LOG_FILENAME, Settings, comfy_layout, engine_state  # noqa: E402
from roodini.log import redact  # noqa: E402
from roodini.setup_state import ENGINE_LOCK, IF_MISSING, Wish  # noqa: E402
from roodini.shared_files import drop, held, hold, move, read_json, write_json  # noqa: E402

IS_WINDOWS = sys.platform == "win32"
ENGINE_TEST_LOG = "engine-test.log"  # what the engine said in its last test
STDERR_FILENAME = "supervisor-stderr.log"  # errors of this program before its own log is open


# ---------------------------------------------------------------- windows ----


def _job_object_for_child(pid: int) -> Any:
    """Create a Job Object that kills ``pid`` when the handle closes."""
    if not IS_WINDOWS:
        return None
    k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            (n, ctypes.c_uint64)
            for n in (
                "ReadOperationCount",
                "WriteOperationCount",
                "OtherOperationCount",
                "ReadTransferCount",
                "WriteTransferCount",
                "OtherTransferCount",
            )
        ]

    class BASIC(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", ctypes.c_uint32),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", ctypes.c_uint32),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", ctypes.c_uint32),
            ("SchedulingClass", ctypes.c_uint32),
        ]

    class EXTENDED(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", BASIC),
            ("IoInfo", IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    JobObjectExtendedLimitInformation = 9
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
    PROCESS_TERMINATE, PROCESS_SET_QUOTA = 0x0001, 0x0100
    job = k32.CreateJobObjectW(None, None)
    if not job:
        return None
    info = EXTENDED()
    info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not k32.SetInformationJobObject(job, JobObjectExtendedLimitInformation, ctypes.byref(info), ctypes.sizeof(info)):
        return None
    handle = k32.OpenProcess(PROCESS_TERMINATE | PROCESS_SET_QUOTA, False, pid)
    if handle and k32.AssignProcessToJobObject(job, handle):
        k32.CloseHandle(handle)
        return job  # keep the job handle alive for the life of the supervisor
    return None


def pid_alive(pid: int) -> bool:
    """True while a process with ``pid`` exists (says nothing about which program it is)."""
    if pid <= 0:
        return False
    if IS_WINDOWS:
        k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        SYNCHRONIZE = 0x00100000
        handle = k32.OpenProcess(SYNCHRONIZE, False, pid)
        if not handle:
            return False
        try:
            return k32.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT -> still running
        finally:
            k32.CloseHandle(handle)
    # A child of ours that has exited stays a zombie (and answers kill(pid, 0)) until it is
    # reaped, e.g. a task worker that died while the Models tab that started it is still open.
    try:
        reaped, _status = os.waitpid(pid, os.WNOHANG)
        if reaped == pid:
            return False
    except ChildProcessError:
        pass  # not our child: only kill() can tell
    except OSError:
        pass
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _program_of(pid: int) -> Path | None:
    """The program file ``pid`` runs from (Windows)."""
    k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        size = ctypes.c_uint32(32768)
        buf = ctypes.create_unicode_buffer(size.value)
        if not k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return None
        return Path(buf.value)
    finally:
        k32.CloseHandle(handle)


def _listeners() -> list[tuple[int, int, int]]:
    """(address, port, process) of everything that listens on this computer (IPv4, Windows). The address as Windows has it."""
    listeners = ctypes.windll.iphlpapi.GetExtendedTcpTable  # type: ignore[attr-defined]
    size, said, table = ctypes.c_uint32(0), 122, None
    for _ in range(5):  # 122: the table needs more room, and size says how much. It can grow in between
        table = (ctypes.c_uint32 * (size.value // 4 + 1))()
        said = listeners(table, ctypes.byref(size), False, 2, 3, 0)  # AF_INET, those that listen, with their processes
        if said != 122:
            break
    rows = (table[1 + 6 * i : 7 + 6 * i] for i in range(table[0] if said == 0 else 0))
    return [(here, socket.ntohs(port & 0xFFFF), pid) for _state, here, port, _there, _to, pid in rows]


def ports_of(program: str | Path) -> list[int]:
    """The ports of this computer on which a process that runs from the file ``program`` listens (IPv4); [] where nobody can
    tell, which is everywhere but on Windows."""
    if not IS_WINDOWS:
        return []
    out, name = [], Path(program).name.lower()
    for _here, port, pid in _listeners():
        runs = _program_of(pid) if pid else None
        if runs is not None and runs.name.lower() == name and same_path(runs, program):
            out.append(port)
    return sorted(set(out))


LOOPBACK, ANY = int.from_bytes(socket.inet_aton("127.0.0.1"), sys.byteorder), 0  # as the systems' own tables have them


def listener(port: int) -> int:
    """The process that a call to ``port`` on 127.0.0.1 reaches; 0 for nobody, and where nobody can tell (macOS). The system's
    own table says it, so nobody is called for that."""
    if IS_WINDOWS:
        there = {here: pid for here, its, pid in _listeners() if its == port}
        return there.get(LOOPBACK) or there.get(ANY) or 0
    try:
        rows = [line.split() for line in Path("/proc/net/tcp").read_text(encoding="ascii").splitlines()[1:]]
        its = {f"{address:08X}:{port:04X}" for address in (LOOPBACK, ANY)}
        sockets = {f"socket:[{row[9]}]" for row in rows if row[1] in its and row[3] == "0A"}  # 0A: it listens
        pids = sorted(int(folder.name) for folder in Path("/proc").iterdir() if folder.name.isdigit()) if sockets else []
    except (OSError, IndexError):
        return 0
    for pid in pids:
        try:
            if any(os.readlink(file) in sockets for file in Path(f"/proc/{pid}/fd").iterdir()):
                return pid
        except OSError:
            continue  # somebody else's process, or one that has just ended
    return 0


def process_name(pid: int) -> str | None:
    """Lower-case executable base name of ``pid`` (``"pythonw.exe"``), or None if unknown."""
    if pid <= 0:
        return None
    if IS_WINDOWS:
        program = _program_of(pid)
        return program.name.lower() if program else None
    if sys.platform == "darwin":
        # macOS has no /proc; libproc gives the executable path.
        try:
            libproc = ctypes.CDLL("/usr/lib/libproc.dylib")
            buf = ctypes.create_string_buffer(4096)  # PROC_PIDPATHINFO_MAXSIZE
            if libproc.proc_pidpath(pid, buf, ctypes.sizeof(buf)) <= 0:
                return None
            return Path(os.fsdecode(buf.value)).name.lower() or None
        except (OSError, AttributeError):
            return None
    try:
        return Path(os.readlink(f"/proc/{pid}/exe")).name.lower()
    except OSError:
        pass
    try:
        return Path(f"/proc/{pid}/comm").read_text(encoding="utf-8").strip().lower() or None
    except OSError:
        return None


def pid_is_python(pid: int) -> bool:
    """``pid`` is alive and (when the name is readable) a Python interpreter.

    Used for pids read from state files: after a crash the pid may have been
    reused by an unrelated program, which must not be mistaken for a supervisor.
    """
    if not pid_alive(pid):
        return False
    name = process_name(pid)
    return name is None or "python" in name


def process_started(pid: int) -> float | None:
    """When the process ``pid`` began (seconds since 1970), None where that cannot be told."""
    if IS_WINDOWS:
        k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        try:
            began, *others = (ctypes.c_uint64() for _ in range(4))
            if not k32.GetProcessTimes(handle, ctypes.byref(began), *map(ctypes.byref, others)):
                return None
            return began.value / 1e7 - 11644473600  # from Windows' count, 100 ns since 1601
        finally:
            k32.CloseHandle(handle)
    try:  # Linux: in ticks since the computer was started, behind the program's name, which may hold anything
        ticks = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace").rpartition(")")[2].split()[19]
        booted = re.search(r"^btime (\d+)", Path("/proc/stat").read_text(encoding="utf-8"), re.M)
        return int(booted.group(1)) + int(ticks) / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError, AttributeError):
        return None


def is_loopback(host: str) -> bool:
    """True for ``localhost`` and loopback addresses."""
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def same_path(a: str | Path, b: str | Path) -> bool:
    """Path equality after resolving links and normalising case on Windows."""
    return os.path.normcase(str(Path(a).resolve())) == os.path.normcase(str(Path(b).resolve()))


# ------------------------------------------------------------------ state ----


def server_busy(url: str) -> bool | None:
    """True/False from ``/queue``; None if the server did not answer."""
    try:
        with urlopen(url.rstrip("/") + "/queue", timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return bool(data.get("queue_running")) or bool(data.get("queue_pending"))
    except Exception:
        return None


def just_used(state: dict[str, Any]) -> bool:
    """Somebody has asked for this engine a moment ago (ServerManager.touch): a job that is being prepared is not in its queue yet."""
    return time.time() - float(state.get("last_used") or 0) < TaskWorker.IDLE_FOR


class Logger:
    """Append-only log writer with token redaction (no ``logging`` setup needed)."""

    def __init__(self, path: Path, tag: str) -> None:
        self.path = path
        self.tag = tag
        path.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, msg: str, level: str = "INFO") -> None:
        """Append one line; errors are ignored (logging must never stop the supervisor)."""
        msg = redact(msg)
        try:
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {level:5s} [{os.getpid()} {self.tag}] {msg}\n")
        except OSError:
            pass


# ---------------------------------------------------------------- backend ----


class Backend:
    """The ComfyUI child process."""

    def __init__(
        self, cmd: list[str], cwd: str, log_path: str, log: Logger, extra_env: dict[str, str] | None = None
    ) -> None:
        self.cmd = cmd
        self.cwd = cwd
        self.extra_env = dict(extra_env or {})  # set for ComfyUI only (an AMD card's ROCm settings)
        self.log_path = log_path
        self.log = log
        self.child: subprocess.Popen | None = None
        self.job: Any = None
        self.log_file: Any = None
        self.log_from = 0  # where its log began to be about this start of it

    def start(self) -> None:
        """Launch ComfyUI hidden, output to the log file, tied to a kill-on-close Job Object."""
        popen_kwargs: dict[str, Any] = {}
        if IS_WINDOWS:
            popen_kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            popen_kwargs["start_new_session"] = True
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)  # GIMP's interpreter paths must not leak into ComfyUI
        env.pop("PYTHONHOME", None)
        env["PYTHONIOENCODING"] = "utf-8"
        env.update(self.extra_env)
        self.log_from = setup_state.size_of(Path(self.log_path))
        self.log_file = open(self.log_path, "ab", buffering=0)  # noqa: SIM115 - kept open for the child's lifetime
        self.log(f"starting backend: {' '.join(self.cmd)}")
        self.child = subprocess.Popen(
            self.cmd,
            cwd=self.cwd,
            stdin=subprocess.DEVNULL,
            stdout=self.log_file,
            stderr=subprocess.STDOUT,
            env=env,
            **popen_kwargs,
        )
        self.job = _job_object_for_child(self.child.pid)
        self.log(f"backend pid {self.child.pid}, job object {'ok' if self.job else 'unavailable'}")

    @property
    def pid(self) -> int:
        """Pid of the running child, 0 when none."""
        return self.child.pid if self.child else 0

    def alive(self) -> bool:
        """True while the child runs."""
        return self.child is not None and self.child.poll() is None

    def stop(self) -> None:
        """Terminate (then kill) our own child process; never touches other pids."""
        child, self.child = self.child, None
        if child is None:
            return
        if child.poll() is None:
            try:
                child.terminate()
                child.wait(timeout=15)
                self.log("backend terminated")
            except Exception:
                try:
                    child.kill()
                    child.wait(timeout=5)
                    self.log("backend killed")
                except Exception as err:
                    self.log(f"could not stop backend: {err}", "ERROR")
        if self.log_file:
            try:
                self.log_file.close()
            except OSError:
                pass
            self.log_file = None
        self.job = None


# ------------------------------------------------------------------ tasks ----


class Awake:
    """Keeps the computer awake, not its screen, for as long as it is told to. Always told by one thread, because Windows
    keeps the wish with the thread that asked."""

    CONTINUOUS, SYSTEM = 0x80000000, 0x00000001

    def __init__(self) -> None:
        self._on, self._looked, self._helper = False, 0.0, None

    def keep(self, on: bool) -> None:
        """``on``: only while the computer is plugged in, which is looked at every 20 seconds."""
        now = time.monotonic()
        if on and self._on and now - self._looked < 20:
            return
        self._looked = now
        on = on and plugged_in()
        if on == self._on:
            return
        self._on = on
        try:
            if IS_WINDOWS:
                ctypes.windll.kernel32.SetThreadExecutionState(self.CONTINUOUS | (self.SYSTEM if on else 0))  # type: ignore[attr-defined]
            elif not on:
                helper, self._helper = self._helper, None
                if helper is not None:
                    helper.terminate()
                    helper.wait(5)
            elif cmd := self._command():
                self._helper = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, AttributeError, subprocess.SubprocessError):
            pass  # the computer may sleep then; the download goes on when it wakes

    @staticmethod
    def _command() -> list[str]:
        """The system's own tool for it. It ends with this process, also when that is killed."""
        if sys.platform == "darwin":
            return ["caffeinate", "-i", "-w", str(os.getpid())]
        if shutil.which("systemd-inhibit"):
            return ["systemd-inhibit", "--what=idle:sleep", "--who=Roodini", "--why=Setting up the AI", "--mode=block",
                    "tail", f"--pid={os.getpid()}", "-f", "/dev/null"]
        return []


def plugged_in() -> bool:
    """False only when Windows says that the computer runs on its battery."""
    if not IS_WINDOWS:
        return True

    class POWER(ctypes.Structure):
        _fields_ = [("line", ctypes.c_byte), ("flag", ctypes.c_byte), ("percent", ctypes.c_byte), ("saver", ctypes.c_byte),
                    ("left", ctypes.c_uint32), ("full", ctypes.c_uint32)]

    said = POWER()
    return not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(said)) or said.line != 0  # type: ignore[attr-defined]


class TaskWorker:
    """Processes ``<base>/tasks/*.json`` one at a time in a thread.

    First what belongs to no wish (Manage models, everything GIMP asks for), then the part of the setup that is wanted
    first ("Get it first"), then the rest of it in its order. No part of the setup runs while it is paused or while no window
    shows it, and no model before Roodini's own engine has proven itself. A task that has to give way goes back into the
    queue under its old name and keeps its bytes. The worker's last word on each part (``results``) outlives it.
    """

    HOST_GONE = 30.0  # seconds without a window that shows the setup before its downloads rest
    PAUSES, SILENCE = downloads.PAUSES, 30.0
    OPENER: Any = None  # how an address is opened (tests)
    ROOM = 1024**3  # what a download for the setup leaves free on the drive
    IDLE_FOR = 10.0  # seconds without a job before the engine is asked to end because it holds a file that goes
    # Kept in memory and written at most twice a second; everything else is written at once.
    QUICK = frozenset(("done", "total", "speed", "file_done", "file_total", "checked", "fraction"))

    def __init__(
        self, base: Path, config_path: Path, log: Logger, on_restart_backend: Callable[[], None] | None = None
    ) -> None:
        self.base = base
        self.tasks_dir = base / "tasks"
        self.status_path = base / setup_state.STATUS_FILE
        self.config_path = config_path
        self.log = log
        self.on_restart_backend = on_restart_backend
        self.tasks_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self.last_activity = time.monotonic()
        old = setup_state.worker_said(base)
        self.status: dict[str, Any] = {
            "current": None,
            "queue": [],
            "history": old["history"][:30],
            "results": old["results"],  # the last word on each part, also of workers before this one
            "runs": old["runs"],  # a window tells from it that a worker has come and gone (setup_state.Looks)
        }
        self._written = 0.0
        self._wish: Wish | None = None
        self._wish_seen, self._wish_looked = 0, float("-inf")
        self._host_seen = self._host_looked = float("-inf")
        self._read: dict[str, dict[str, Any]] = {}
        self._task: dict[str, Any] = {}
        self._name = ""
        self._press: float | None = None  # the press the running task answers
        self._for: tuple[str, str] = ("", "")  # the engine's folder and build the running task was begun for
        self._back = self._stopped = False  # why the running task ends: to go on later, or because the person said Stop
        self._looked = float("-inf")
        self._children: list[tuple[subprocess.Popen, Any]] = []
        self._tried_later = False
        self._awake = Awake()
        self._thread = threading.Thread(target=self._run, name="tasks", daemon=True)

    # the wish, and who shows it ------------------------------------------

    def wish(self) -> Wish | None:
        """What is stored in setup.json now, looked at five times a second at most."""
        now = time.monotonic()
        if now - self._wish_looked < 0.2:
            return self._wish
        self._wish_looked = now
        try:
            seen = (self.base / setup_state.WISH_FILE).stat().st_mtime_ns
        except FileNotFoundError:
            self._wish, self._wish_seen = None, 0
            return None
        except OSError:
            return self._wish
        if seen != self._wish_seen and (found := Wish.load(self.base)) is not None:
            self._wish, self._wish_seen = found, seen
        return self._wish

    def _nudge(self) -> int:
        """Changes with every write of setup.json: "Try now" ends a wait by writing it."""
        self.wish()
        return self._wish_seen

    def host(self) -> bool:
        """A window shows the setup, or did a moment ago: one hands over to the next."""
        if setup_state.WORK_WITHOUT_WINDOW:
            return True
        now = time.monotonic()
        if now - self._host_looked >= 0.5:
            self._host_looked = now
            if held(self.base / setup_state.HOST_LOCK):
                self._host_seen = now
        return now - self._host_seen < self.HOST_GONE

    # queue helpers -----------------------------------------------------

    def _queued(self) -> list[tuple[Path, dict[str, Any]]]:
        """The queue. What a task is about does not change under its name, so each file is read once for these looks."""
        paths = [p for p in self.tasks_dir.glob("*.json") if not p.name.endswith(setup_state.RUNNING)]
        rows = [(p, self._read.get(p.name) or read_json(p)) for p in sorted(paths)]
        self._read = {p.name: task for p, task in rows if task}
        return rows

    def pending(self) -> list[Path]:
        """Queued task files that may run now, the next one first."""
        if self.sent_home():
            return []
        wish, rows = self.wish(), []
        for path, task in self._queued():
            if task.get("plan"):
                if (wish is None or not self._wanted(task) or not wish.made or wish.paused or not self.host()
                        or setup_state.blocked(wish, setup_state.key_of(task))):
                    continue
            elif self._overtaken(task) or (task.get("type") == "download" and not setup_state.may_run(task, self._comfy_dir())):
                continue
            rows.append((self._rank(task, path.name), path))
        return [path for _rank, path in sorted(rows)]

    def _rank(self, task: dict[str, Any], name: str) -> tuple[bool, bool, str]:
        """What goes before what: the smaller one."""
        plan, wish = bool(task.get("plan")), self.wish()
        return plan, plan and (wish is None or setup_state.key_of(task) != wish.first), name

    def _wanted(self, task: dict[str, Any]) -> bool:
        """A task of the setup that names a part of the wish."""
        wish, key = self.wish(), setup_state.key_of(task)
        kind = "setup_comfy" if key == setup_state.ENGINE else "download"
        return wish is not None and key in wish.items() and task.get("type") == kind

    def _overtaken(self, task: dict[str, Any]) -> bool:
        """An engine that a Roodini before 0.54 has queued, and the setup has been answered since: it has a task of its own, with the
        build for this card, or the person wants no engine here. (GIMP's Roodini has no wish, and queues its engine like that.)"""
        wish = self.wish()
        return task.get("type") == "setup_comfy" and not task.get("plan") and wish is not None and wish.made > 0

    def _refuse(self) -> None:
        """Take out what says it belongs to the setup and names nothing that is wanted: left out since, or forged."""
        for path, task in self._queued():
            if self._overtaken(task):
                drop(path)
                continue
            if not task.get("plan") or self._wanted(task):
                continue
            self._wish_looked = float("-inf")  # the wish may be older than the task: read it once more
            if not self._wanted(task) and drop(path):
                self._note(task, "cancelled", "not a part of the setup")

    def sent_home(self) -> bool:
        """An update or the uninstaller needs the files this process runs from (setup_state.send_worker_home)."""
        return (self.tasks_dir / setup_state.QUIT).exists()

    def cancel_requested(self) -> bool:
        """The running download has to end: the person's Stop (a ``cancel`` file), or something that lets it go on later."""
        return self._ends(loading=True)

    def _step_cancelled(self) -> bool:
        """The same for a step that is no download: a closed window or a part that goes before does not cut it off."""
        return self._ends(loading=False)

    def _ends(self, loading: bool) -> bool:
        now = time.monotonic()
        if not self._back and not self._stopped and now - self._looked >= 0.2:
            self._looked = now
            if (self.tasks_dir / "cancel").exists():
                self._stopped = True
            elif self.sent_home():
                self._back = True
            elif self._task.get("plan"):
                self._ends_for_setup(loading)
            elif self._overtaken(self._task):
                self._back = True
            elif loading and not setup_state.may_run(self._task, self._comfy_dir()):
                self._back = True  # another Roodini replaces the engine it loads for, and cannot while this file is open
        return self._back or self._stopped

    def _ends_for_setup(self, loading: bool) -> None:
        wish, key = self.wish(), setup_state.key_of(self._task)
        if wish is not None and key not in wish.items():
            self._stopped = True  # taken out: its task goes, its bytes stay
        elif wish is None or wish.paused or (loading and not self.host()):
            self._back = True
        elif (wish.engine_dir, wish.build) != self._for:
            self._back = True  # another folder or another engine was chosen since: it begins anew, for that one
        elif loading and setup_state.blocked(wish, key):
            self._back = True  # the engine is being replaced by another Roodini
        elif loading and (ahead := self.pending()[:1]):
            first = ahead[0].name
            self._back = self._rank(self._read.get(first) or {}, first) < self._rank(self._task, self._name)
        if threading.current_thread() is self._thread:
            waits = ((self.status["current"] or {}).get("waiting") or {}).get("why")
            # Nobody but the person ends these waits, so the computer may sleep until she is back.
            self._awake.keep(not (self._back or self._stopped) and waits not in ("signin", "disk", "drive", "other"))

    def _clear_cancel(self) -> None:
        drop(self.tasks_dir / "cancel")

    def _write_status(self, sync: bool = False) -> None:
        """Only the worker's own thread changes and writes the status; the lock is not held while a write waits."""
        queue = sorted(p.stem for p in self.tasks_dir.glob("*.json") if not p.name.endswith(setup_state.RUNNING))
        with self._lock:
            self._written = time.monotonic()
            self.status.update(updated=time.time(), queue=queue)
            said = dict(self.status)
        try:
            write_json(self.status_path, said, sync=sync)
        except OSError:
            pass

    def _set_current(self, **fields: Any) -> None:
        with self._lock:
            if self.status["current"] is None:
                self.status["current"] = {}
            current = self.status["current"]
            news = any(name not in self.QUICK and current.get(name) != value for name, value in fields.items())
            current.update(fields)
        if news or time.monotonic() - self._written >= 0.5:
            self._write_status()

    def _wait(self, why: str = "", **more: Any) -> None:
        """Tell what the running task waits for (``why``, ``until``, ``host``, ``detail``, ``need``); nothing: it goes on."""
        before = ((self.status["current"] or {}).get("waiting") or {}).get("why", "")
        if why != before:
            self.log(f"task {self._task.get('id')} " + (f"waits: {why} {more.get('detail', '')}" if why else "goes on"))
        elif not why:
            return
        self._set_current(waiting={"why": why, **more} if why else {})

    def _rest(self, why: str, detail: str, *, told: bool = True, need: int = 0, seconds: float | None = None) -> None:
        """Wait for something that is over by itself, or that the person ends, before the same is tried again."""
        seconds = downloads.LOOK_AGAIN.get(why, 5.0) if seconds is None else seconds
        if told:
            self._wait(why, until=time.time() + seconds, detail=detail, need=need)
        mark, end = self._nudge(), time.monotonic() + seconds
        while time.monotonic() < end and self._nudge() == mark:
            if self.cancel_requested():
                raise downloads.DownloadError("cancelled", "paused")
            time.sleep(min(0.25, seconds))

    def _note(self, task: dict[str, Any], state: str, message: str, **extra: Any) -> None:
        with self._lock:
            entry = {
                "task_id": task.get("id"),
                "type": task.get("type"),
                "model_id": task.get("model_id"),
                "state": state,
                "message": message,
                "finished": time.time(),
                "models_root": self._models_root_of(task),  # what is said of another ComfyUI is not true of this one
                **extra,
            }
            self.status["history"] = ([entry] + self.status["history"])[:30]
        self._write_status(sync=True)
        self.log(f"task {task.get('id')} {state}: {message}")

    def _models_root_of(self, task: dict[str, Any]) -> str:
        """The models folder a task is about, "" for one that is about none."""
        if task.get("custom_nodes_dir"):
            return str(Path(task["custom_nodes_dir"]).with_name("models"))
        if task.get("plan") and task.get("type") == "download":
            return str(self._root_of_the_wish())
        return str(task.get("models_root") or "")

    def _for_the_wish(self, task: dict[str, Any]) -> bool:
        """How it ended answers the wish too. A download of hers may be for another ComfyUI: the one in use until the setup's
        own has started."""
        wish = self.wish()
        folder = setup_state.engine_folder(wish) if wish is not None else None
        if task.get("plan") or folder is None or task.get("type") != "download":
            return True
        try:
            return same_path(str(task.get("models_root") or ""), catalog.default_models_root(folder))
        except (OSError, ValueError):  # no path at all
            return False

    def _finish(self, task: dict[str, Any], state: str, message: str = "", **extra: Any) -> None:
        ours = self._for_the_wish(task)
        with self._lock:
            key = setup_state.key_of(task)
            if key and ours and task.get("type") in ("download", "setup_comfy"):
                said = {"state": state, "message": message, "code": str(extra.get("code") or ""), "finished": time.time()}
                self.status["results"][key] = said if self._press is None else {**said, "asked": self._press}
            self.status["current"] = None
        self.last_activity = time.monotonic()
        self._note(task, state, message, **extra)

    # lifecycle ---------------------------------------------------------

    def start(self) -> None:
        """Start the worker thread, after re-queueing the tasks a stopped worker left half done."""
        setup_state.fetch_back(self.base)
        self.requeue_orphans()
        self.status["runs"] += 1
        self._write_status(sync=True)
        self._thread.start()

    def requeue_orphans(self) -> list[str]:
        """Put ``*.running.json`` tasks back in the queue and return their names.

        Only one worker runs per profile, so a running task found at start belongs to a
        worker that was killed or shut down with GIMP mid-download. Downloads resume from
        their ``.part`` file.
        """
        names = []
        for running in sorted(self.tasks_dir.glob("*" + setup_state.RUNNING)):
            queued = running.with_name(running.name[: -len(setup_state.RUNNING)] + ".json")
            try:
                move(running, queued)
            except OSError:
                continue
            names.append(queued.name)
            self.log(f"re-queued {queued.name}: its worker stopped before it finished")
        return names

    def stop(self) -> None:
        """Ask the worker thread to finish after the current task."""
        self._stop.set()

    def go_home(self) -> None:
        """Nothing is left to do: end the thread. A task that began in the last moment is done first, unless the worker's files
        are needed."""
        self._stop.set()
        end = float("inf")
        while self._thread.is_alive() and time.monotonic() < end:
            self._thread.join(0.5)
            if self.sent_home() and end == float("inf"):
                end = time.monotonic() + 30

    def alive(self) -> bool:
        """The worker's thread runs."""
        return self._thread.is_alive()

    def idle_for(self) -> float:
        """Seconds since the last task finished or started."""
        return time.monotonic() - self.last_activity

    def busy(self) -> bool:
        """A task is running, or one is queued that may run."""
        with self._lock:
            if self.status["current"] is not None:
                return True
        return bool(self.pending())

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                worked = self._next()
            except Exception as err:  # noqa: BLE001 - must never kill the worker
                self.log(f"the queue: {type(err).__name__}: {err}", "ERROR")
                worked = False
            if not worked:
                self._awake.keep(False)
                self._stop.wait(0.5)
        self._awake.keep(False)

    def _next(self) -> bool:
        """Do the next task. False when there is none that may run."""
        tasks = self.pending()
        if not tasks:
            if self.sent_home():
                return False
            self._refuse()
            if self.requeue_orphans():  # one that could not be put back at once
                return True
            self._later()
            return False
        path = tasks[0]
        running = path.with_name(path.stem + setup_state.RUNNING)
        try:
            os.replace(path, running)  # atomic claim
        except OSError:
            return False
        task, wish = read_json(running) or self._read.get(path.name) or {}, self.wish()
        if task.get("plan") and task.get(IF_MISSING) and wish is not None and self._is_there(wish, setup_state.key_of(task)):
            self.log(f"task {task.get('id')} finds its part there")  # by another way, or a worker was killed right after it
            drop(running)
            return True
        self._task, self._name, self._back, self._stopped = task, path.name, False, False
        self._press = wish.press_for(setup_state.key_of(task)) if wish is not None else None
        self._for = (wish.engine_dir, wish.build) if wish is not None else ("", "")
        self._looked = float("-inf")
        self._clear_cancel()
        self.last_activity = time.monotonic()
        if not task.get("plan"):
            self._awake.keep(False)
        try:
            self._do(task)
        except Exception as err:  # noqa: BLE001 - must never kill the worker
            if self._back:  # whatever a step that was cut off says about it
                self._put_back(task, running, path)
            else:
                self._tell(task, err)
        finally:
            self._end_children()
            self._task = {}
        drop(running)
        self._clear_cancel()
        return True

    def _put_back(self, task: dict[str, Any], running: Path, path: Path) -> None:
        """The task lies in the queue again, under its old name, so that nothing overtakes it."""
        with self._lock:
            self.status["current"] = None
        self.last_activity = time.monotonic()
        self.log(f"task {task.get('id')} goes back into the queue")
        try:
            move(running, path)
        finally:
            self._write_status()

    def _do(self, task: dict[str, Any]) -> None:
        kinds = {
            "download": self._download,
            "install_nodes": self._install_nodes,
            "install_pip": self._install_pip,
            "setup_comfy": self._setup_comfy,
            "remove": self._remove,
        }
        if task.get("type") in kinds:
            kinds[task["type"]](task)
        else:
            self._finish(task, "error", f"unknown task type {task.get('type')}")

    def _tell(self, task: dict[str, Any], err: Exception) -> None:
        """The task's last word when it did not come to its end."""
        code = getattr(err, "code", "")
        if self._stopped or code == "cancelled":
            self._finish(task, "cancelled", str(err), code="cancelled")
        elif isinstance(err, comfy_setup.SetupError):
            self._finish(task, "error", str(err), code=code or "setup")
        elif isinstance(err, downloads.DownloadError):
            self._finish(task, "error", str(err), code=code)
        elif isinstance(err, (PermissionError, http.client.HTTPException)):
            code = "held" if isinstance(err, PermissionError) else "network"
            self._finish(task, "error", downloads.plain_os_message(err), code=code)
        else:
            self._finish(task, "error", f"{type(err).__name__}: {err}")

    # programs ------------------------------------------------------------

    def _popen(self, cmd: list[str], **kw: Any) -> subprocess.Popen:
        """Start a program that ends with this worker, however that ends; without a window, and slower than whatever the
        person does meanwhile."""
        if IS_WINDOWS:
            flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
            kw["creationflags"] = kw.get("creationflags", 0) | flags
        child = subprocess.Popen(cmd, **kw)
        self._children.append((child, _job_object_for_child(child.pid)))
        return child

    def _runner(self, cmd: list[str], *, capture_output: bool = False, timeout: float | None = None, **kw: Any) -> Any:
        """``subprocess.run`` for :meth:`_popen`."""
        if capture_output:
            kw["stdout"] = kw["stderr"] = subprocess.PIPE
        child = self._popen(cmd, **kw)
        try:
            out, err = child.communicate(timeout=timeout)
        except BaseException:
            child.kill()
            child.communicate()
            raise
        return subprocess.CompletedProcess(cmd, child.returncode, out, err)

    def _end_children(self) -> None:
        """At the end of a task nothing of it runs on, also not what its programs started."""
        children, self._children = self._children, []
        for child, job in children:
            if child.poll() is None:
                try:
                    child.kill()
                    child.wait(10)
                except (OSError, subprocess.SubprocessError):
                    pass
            if job:
                ctypes.windll.kernel32.CloseHandle(job)  # type: ignore[attr-defined]

    # task types --------------------------------------------------------

    def _token(self) -> str:
        """The Hugging Face key, read fresh from the key store (roodini.key_store): this process runs as the same user
        as the companion that saved it. A key an older version left in config.json is moved into the store first."""
        folder = self.config_path.parent
        note = key_store.first_start(folder)
        if note:
            self.log(note)
        return key_store.KeyStore(folder).get(key_store.HUGGING_FACE)

    # task validation ---------------------------------------------------

    def _settings(self) -> Settings:
        """config.json. Its writer may be replacing it right now, and then Windows refuses to read it."""
        for _ in range(20):
            settings = Settings.load(self.config_path, backup=False)
            if not settings.load_problem:
                break
            time.sleep(0.025)
        return settings

    def _comfy_dir(self) -> str:
        return self._settings().comfy_dir

    def _catalog(self) -> list[catalog.ModelEntry]:
        """The shipped catalog plus the live (hub) entries the user chose in the
        Models tab (``hub-selected.json``), each re-validated by the strict live rules,
        plus the user's own model files, recognised again here from their headers."""
        entries = catalog.load_merged(base=self.base)
        comfy_dir = self._comfy_dir()
        if not comfy_dir:
            return entries
        return local_models.with_local(entries, catalog.default_models_root(comfy_dir), self.base)

    def _catalog_files(self, task: dict[str, Any]) -> dict[str, catalog.FileSpec]:
        """Files of the task's catalog entry, keyed by ``dest``. What is loaded has a plain name; a file of the person's own
        (no address) has the name a look into the folder has found."""
        entry = catalog.by_id(self._catalog(), str(task.get("model_id") or ""))
        return {downloads.safe_relative_path(f.dest) if f.url else f.dest: f for f in entry.files}

    def _checked_models_root(self, task: dict[str, Any]) -> Path:
        root, comfy_dir = Path(task["models_root"]), self._comfy_dir()
        expected = catalog.default_models_root(comfy_dir)
        if not same_path(root, expected):
            if comfy_dir and not Path(comfy_dir).exists() and root.is_relative_to(comfy_dir):  # its drive is away, and so nobody knows its layout
                raise downloads.DownloadError("drive", f"Nothing was changed: {comfy_dir} cannot be reached. If it is on another drive, "
                                              "connect that drive, then try again.")
            raise self._another_folder(root, expected)
        return root

    def _another_folder(self, named: Path, expected: Path) -> downloads.DownloadError:
        self.log(f"the task's folder {named} is not the configured {expected}", "WARNING")
        return downloads.DownloadError("other", "Another ComfyUI folder was chosen before its turn came. If you still want it, try again.")

    def checked_download_files(self, task: dict[str, Any]) -> list[tuple[catalog.FileSpec, Path]]:
        """The task's files as catalog entries with their destination paths.

        Raises ``DownloadError`` when the models folder is not the configured one, and ``ValueError`` when
        a file (URL plus destination) is not one of the catalog entry named by
        ``model_id``. Size, sha256, the optional flag
        and the gated flag always come from the catalog, never from the task.
        """
        root = self._checked_models_root(task)
        known = self._catalog_files(task)
        out = []
        for f in task["files"]:
            spec = known.get(catalog.slashes(str(f["dest"])))
            if spec is None or spec.url != f.get("url"):
                raise ValueError(f"{f.get('dest')!r} from {f.get('url')!r} is not a catalog download")
            out.append((spec, uninstall_plan.place(root, spec)))
        return out

    def checked_node_install(self, task: dict[str, Any]) -> tuple[Path, Path, list[catalog.NodeSpec]]:
        """``(custom_nodes_dir, python, nodes)`` of an install task, validated.

        The folder and the interpreter must be the ones of the ComfyUI install
        named in config.json, and every node must match a catalog entry exactly
        (repo, folder and pinned commit). Raises ``ValueError`` otherwise.
        """
        comfy_dir = self._comfy_dir()
        nodes_dir = Path(task["custom_nodes_dir"])
        expected_dir = catalog.default_custom_nodes_dir(comfy_dir)
        if not same_path(nodes_dir, expected_dir):
            raise self._another_folder(nodes_dir, expected_dir)
        layout = comfy_layout(comfy_dir)
        python = Path(task["python"])
        if layout is None or not same_path(python, layout["python"]):
            raise ValueError(f"task interpreter {python} is not the ComfyUI interpreter of {comfy_dir}")
        known = {(n.repo, n.folder, n.commit): n for e in self._catalog() for n in e.requires_nodes}
        nodes = []
        for n in task["nodes"]:
            spec = known.get((n.get("repo"), n.get("folder"), n.get("commit")))
            if spec is None:
                raise ValueError(f"custom node {n.get('folder')!r} at {n.get('commit')!r} is not in the catalog")
            nodes.append(spec)
        return nodes_dir, python, nodes

    def _is_there(self, wish: Wish, key: str) -> bool:
        return setup_state.there(wish, key, catalog.load_catalog(), str(setup_state.engine_folder(wish) or self._comfy_dir()))

    def _root_of_the_wish(self) -> Path | str:
        wish = self.wish()
        folder = (setup_state.engine_folder(wish) if wish is not None else None) or self._comfy_dir()
        return catalog.default_models_root(folder) if folder else ""

    def _files_of_part(self, key: str) -> list[tuple[catalog.FileSpec, Path]]:
        """The files of a part of the setup, with their places. The task named only the part: what belongs to it says the
        shipped catalog, where it goes the wish."""
        root = self._root_of_the_wish()
        if not str(root):
            raise ValueError("no ComfyUI folder is set")
        return [(f, uninstall_plan.place(root, f)) for f in catalog.by_id(catalog.load_catalog(), key).files]  # the shipped names

    # loading -----------------------------------------------------------

    def _load(self, url: str, dest: Path, size: int | None = None, sha256: str | None = None, *, token: str | None = None,
              progress: downloads.ProgressFn | None = None, checking: downloads.CheckFn | None = None, public: bool = True,
              keep_existing: bool = False, room: int = ROOM, patient: bool = True) -> downloads.DownloadResult:
        """The patient download with this worker's stops, waits and nudges. ``patient`` False: the first wait ends it."""

        def waiting(why: str = "", **more: Any) -> None:
            if why and not patient:
                raise downloads.DownloadError(why if why in downloads.LOOK_AGAIN else "network", str(more.get("detail") or why))
            self._wait(why, **more)

        return downloads.patient(
            url, dest, size, sha256, token=token, opener=self.OPENER, cancel=self.cancel_requested, progress=progress,
            waiting=waiting, nudged=self._nudge, pauses=self.PAUSES, silence=self.SILENCE, checking=checking, public=public,
            keep_existing=keep_existing, min_free_bytes=room,
        )

    def _load_once(self, url: str, dest: Path, size: int | None = None, sha256: str | None = None) -> None:
        """For a part that is not worth a wait: its address may be blocked here."""
        self._load(url, dest, size, sha256, patient=False)

    # task types --------------------------------------------------------

    def _download(self, task: dict[str, Any]) -> None:
        plan = bool(task.get("plan"))
        if plan:
            files, live, room = self._files_of_part(str(task.get("model_id") or "")), False, self.ROOM
        else:
            files, room = self.checked_download_files(task), 256 * 1024 * 1024
            live = catalog.by_id(self._catalog(), str(task.get("model_id") or "")).source != "bundled"
        files.sort(key=lambda f: f[0].role == catalog.PREVIEW_ROLE)  # the model first, then its live preview
        for spec, dest in files:  # what is in the way is said at once, not after gigabytes
            if not spec.url or not spec.size or spec.role == catalog.PREVIEW_ROLE:
                continue
            if away := downloads.leads_nowhere(dest):
                raise downloads.in_the_way(away)  # a link of the person's, for the file or its folder, to a drive that is not there
            if dest.is_file() and setup_state.size_of(dest) != spec.size:
                raise downloads.in_the_way(dest)
        total_all = sum(int(spec.size or 0) for spec, _ in files)
        done_before = 0
        results, missed = [], ""
        for index, (spec, dest) in enumerate(files):
            preview = spec.role == catalog.PREVIEW_ROLE
            if not spec.url or (spec.optional and dest.is_file()):  # without an address: the person's own file
                done_before += int(spec.size or 0)
                continue
            self._set_current(
                task_id=task.get("id"),
                type="download",
                model_id=task.get("model_id"),
                plan=plan,
                file=spec.dest,
                file_index=index,
                file_count=len(files),
                done=done_before,
                total=total_all,
                speed=0.0,
                state="downloading",
                started=time.time(),
            )

            def progress(done: int, total: int | None, speed: float, _base: int = done_before) -> None:
                self._set_current(
                    state="downloading", done=_base + done, total=total_all or (total or 0), speed=speed, file_done=done,
                    file_total=total,
                )

            def checking(done: int, total: int, _all: int = done_before + int(spec.size or 0)) -> None:
                # The bar stays where it is: what is counted now is the reading for the checksum.
                self._set_current(state="verifying", done=_all, checked=done, check_total=total, speed=0.0)

            # The token is only attached for gated files; download_file further restricts it to
            # https Hugging Face hosts and never forwards it on a redirect.
            gated = spec.gated or bool(task.get("use_token"))
            token = self._token() if gated and not plan else None
            self.log(f"download {spec.url} -> {dest}")
            try:
                result = self._load(
                    spec.url, dest, spec.size, spec.sha256, token=token or None, progress=progress, checking=checking,
                    public=not (gated or live), keep_existing=True, room=room, patient=not preview,
                )
            except (downloads.DownloadError, OSError) as err:
                if not preview or self._back or self._stopped:
                    raise
                # Only the picture while it draws needs this file, and the next job asks for it again: no reason to keep
                # the model waiting.
                missed = str(err)
                self.log(f"{spec.dest} is left for later: {err}", "WARNING")
                continue
            recorded = False
            if not spec.sha256 and result.sha256:
                # a live file without a published checksum: pin what was downloaded
                try:
                    recorded = catalog.record_live_checksum(
                        self.base, str(task.get("model_id") or ""), spec.dest, result.sha256
                    )
                except OSError as err:
                    self.log(f"could not record the checksum of {spec.dest}: {err}", "WARNING")
                self.log(f"{spec.dest}: no published checksum; downloaded sha256 {result.sha256}")
            results.append(
                {
                    "dest": spec.dest,
                    "sha256": result.sha256,
                    "verified": bool(spec.sha256),
                    "sha256_recorded": recorded,
                    "skipped": result.skipped,
                    "resumed_from": result.resumed_from,
                }
            )
            if not result.skipped:
                try:
                    uninstall_plan.note(self.base, dest)
                except OSError as err:  # it stays then when its model is uninstalled
                    self.log(f"could not note that {spec.dest} was loaded: {err}", "WARNING")
            done_before += int(spec.size or result.bytes_written or 0)
        if missed and not results:
            raise downloads.DownloadError("network", missed)
        self._finish(task, "done", f"{len(results)} file(s) ready", files=results)

    def _install_nodes(self, task: dict[str, Any]) -> None:
        nodes_dir, python, nodes = self.checked_node_install(task)
        wish = self.wish()
        for n in nodes:
            self._set_current(
                task_id=task.get("id"),
                type="install_nodes",
                model_id=task.get("model_id"),
                file=n.folder,
                state="installing",
                done=0,
                total=0,
                started=time.time(),
            )
            if not n.bundled and not (nodes_dir / n.folder).exists():
                # Its archive first, over a line that may break. Only the setup can say what a task waits for so long.
                nodes_dir.mkdir(parents=True, exist_ok=True)
                self._load(*downloads.node_archive(n.repo, n.folder, n.commit, nodes_dir), room=256 * 1024 * 1024,
                           patient=wish is not None and wish.made > 0)
            try:
                downloads.install_custom_node(
                    n.repo, n.folder, n.commit, nodes_dir, python, self.log, self._runner, self._step_cancelled
                )
            except downloads.PipError as err:
                self.log(f"{n.folder}: {err}", "ERROR")
                raise downloads.DownloadError("packages", (
                    f"{n.folder} needs Python packages from pypi.org, and they could not be installed. "
                    "Check the internet connection, then try again. If that does not help, the log says why.")) from err
        if task.get("opencv", True):
            self._ensure_opencv(python, task)
        if self.on_restart_backend and task.get("restart_backend", True):
            self._set_current(state="restarting backend")
            self.on_restart_backend()
        self._finish(
            task, "done", "custom nodes installed" + (" and backend restarted" if self.on_restart_backend else "")
        )

    def _ensure_opencv(self, python: Path, task: dict[str, Any]) -> None:
        """Install the pinned OpenCV next to the inpaint nodes when ComfyUI cannot import it.

        The nodes' border pre-fill (navier-stokes / telea) needs it; without it fills and
        Generative Expand start from a flat colour. A ComfyUI set up by hand on macOS or
        Linux usually lacks it. Best effort: the nodes work without it.
        """
        packages = comfy_setup.load_manifest().pip
        if not packages or downloads.has_module(python, "cv2", self._runner):
            return
        self._set_current(task_id=task.get("id"), type=task.get("type"), file="OpenCV", state="installing")
        try:
            downloads.install_pip_packages(python, packages, self.log, self._runner)
        except RuntimeError as err:
            self.log(f"could not install OpenCV: {err}", "WARNING")

    def checked_pip_install(self, task: dict[str, Any]) -> Path:
        """The ComfyUI interpreter of a pip task, validated: only the configured ComfyUI's
        interpreter and only the pinned packages of comfy_setup.json. Raises ``ValueError``."""
        comfy_dir = self._comfy_dir()
        layout = comfy_layout(comfy_dir)
        python = Path(str(task.get("python") or ""))
        if layout is None or not same_path(python, layout["python"]):
            raise ValueError(f"task interpreter {python} is not the ComfyUI interpreter of {comfy_dir}")
        if list(task.get("packages") or []) != list(comfy_setup.load_manifest().pip):
            raise ValueError("only the pinned packages of comfy_setup.json can be installed")
        return python

    def _install_pip(self, task: dict[str, Any]) -> None:
        python = self.checked_pip_install(task)
        self._set_current(
            task_id=task.get("id"), type="install_pip", file="OpenCV", state="installing", started=time.time()
        )
        if downloads.has_module(python, "cv2", self._runner):
            self._finish(task, "done", "OpenCV is already installed")
            return
        downloads.install_pip_packages(python, task["packages"], self.log, self._runner)
        self._finish(task, "done", "OpenCV installed")

    def _setup_comfy(self, task: dict[str, Any]) -> None:
        """Put Roodini's own engine in place, or test the one that is there once more. Where it goes and which one it is says
        the wish. A task of GIMP's says so itself, and its folder is then saved as the ComfyUI folder; for a part of a setup
        its window does that, the only writer of config.json there."""
        wish = self.wish() if task.get("plan") else None
        if wish is not None:
            place, build, cpu = Path(wish.engine_dir), wish.build or "nvidia", wish.cpu
        else:
            place, cpu = Path(str(task.get("install_dir") or "")), bool(task.get("cpu"))
            # ROCm runs Radeon RX 7000 and 9000 cards, CUDA 12.6 GTX 10 and older ones
            build = "amd" if task.get("amd") else "cu126" if task.get("older_gpu") else "nvidia"
        if not place.is_absolute():
            raise comfy_setup.SetupError(f"the install folder {str(place)!r} is not an absolute path")
        if build not in comfy_setup.BUILDS:
            raise comfy_setup.SetupError(f"there is no build {build!r} of the AI engine")
        manifest = comfy_setup.load_manifest().for_build(build)
        started = time.time()

        def say(state: str, done: int, total: int) -> None:
            self._set_current(
                task_id=task.get("id"),
                type="setup_comfy",
                plan=wish is not None,
                state=state,
                done=done,
                total=total,
                started=started,
                step=comfy_setup.STATES.index(state) + 1,
                steps=len(comfy_setup.STATES),
                fraction=comfy_setup.overall_fraction(state, done, total),
            )

        with self._engine_alone(place, say, patient=wish is not None):
            before = bool(engine_state(place).get("cpu"))
            if wish is None:
                comfy = comfy_setup.run_setup(manifest, place, say, self.cancel_requested, self.log, popen=self._popen,
                                              cpu=cpu or build == "cpu", make_way=lambda: self._end_engine(place / manifest.folder), waits=self._wait)
            else:
                comfy = self._put_engine_in_place(manifest, place, wish, cpu or build == "cpu", say)
                comfy_setup.set_engine(place, asked=wish.asked.get(setup_state.ENGINE, 0.0))
            if self.on_restart_backend and bool(engine_state(place).get("cpu")) != before and self._runs_from(comfy):
                self.on_restart_backend()  # it goes on with its card, or without it
        if wish is None:
            settings = self._settings()
            settings.comfy_dir = str(comfy)
            if cpu and "--cpu" not in settings.extra_server_args.split():
                settings.extra_server_args = (settings.extra_server_args + " --cpu").strip()
            if cpu:
                settings.cpu_comfy_dir = str(comfy)
            settings.save(self.config_path)
        self._finish(task, "done", f"ComfyUI is ready in {comfy}", comfy_dir=str(comfy))

    @contextmanager
    def _engine_alone(self, place: Path, say: comfy_setup.Say, patient: bool) -> Iterator[None]:
        """Hold the engine's folder: GIMP's and PhotoCraft's Roodini share one engine, and only one of them sets it up. GIMP's
        window cannot say that a drive is missing, so there (not ``patient``) it is an error."""
        while True:
            if downloads.drive_gone(place):
                if not patient:
                    raise comfy_setup.StepError("drive", f"The drive {place.anchor} is not there. Connect it, then try again.")
                say("downloading", 0, 0)
                self._rest("drive", f"{place.anchor} is not there")
                continue
            comfy_setup.only_mine(place)
            if (lock := hold(place / ENGINE_LOCK)) is not None:
                break
            why, detail = self._not_ours(place)
            say("downloading", 0, 0)
            self._rest(why, detail)
        self._wait()
        try:
            yield
        finally:
            lock.close()

    def _not_ours(self, place: Path) -> tuple[str, str]:
        """Why the engine's folder cannot be held: another Roodini is at work there, or no file can be made in it at all."""
        try:
            place.mkdir(parents=True, exist_ok=True)
            with open(place / ENGINE_LOCK, "a+b"):  # this works also while another Roodini has it locked
                return "other", f"another Roodini is at work in {place}"
        except PermissionError as err:
            if not computer._can_write(place):  # not a file that somebody holds, so waiting would not help
                raise comfy_setup.StepError("unknown", f"Windows does not let Roodini write to {place}") from err
            return "held", str(err)
        except OSError as err:
            return self._passes(err, place) or "held", str(err)

    def _put_engine_in_place(self, manifest: comfy_setup.SetupManifest, place: Path, wish: Wish, only_cpu: bool,
                             say: comfy_setup.Say) -> Path:
        """comfy_setup's five steps with this worker's loads, programs and stops. What they do not wait for themselves is
        waited for here, and then they go on: each step begins where it was cut off. ``only_cpu``: this computer has no card
        for it, or the person goes on without one, so the processor is no trouble here."""
        folder, fresh = place / manifest.folder, "" if setup_state.renewed(wish) else wish.fresh

        def archive(url: str, dest: Path, size: int | None = None, sha256: str | None = None) -> None:
            self._load(
                url, dest, size, sha256,
                progress=lambda done, _total, _speed: say("downloading", done, manifest.archive_size),
                checking=lambda done, total: say("verifying", done, total),
            )

        def small(url: str, dest: Path, size: int | None = None, sha256: str | None = None) -> None:
            self._load(url, dest, size, sha256)

        def unpack(packed: Path, into: Path, tick: Callable[[int], None]) -> list[str]:
            return comfy_setup.unpack_engine(
                manifest, packed, into, tick, fetch=small, cancel=self._step_cancelled, popen=self._popen
            )

        def parts(comfy: Path) -> None:
            comfy_setup.add_parts(
                manifest, comfy, fetch=small, fetch_once=self._load_once, say=say, cancel=self._step_cancelled, log=self.log,
                popen=self._popen,
            )

        def test(comfy: Path, cpu: bool) -> dict[str, Any]:
            return comfy_setup.quick_test(
                comfy, cpu=cpu, log_path=self.base / ENGINE_TEST_LOG, cancel=self._step_cancelled, popen=self._popen
            )

        def try_out(comfy: Path) -> dict[str, Any]:
            if only_cpu:
                began = time.time()  # a press while it is tested asks for another one
                return {**test(comfy, True), "cpu": True, "why": "", "tested": began}
            return comfy_setup.try_both(comfy, test)

        began = time.monotonic()
        while True:
            try:
                return comfy_setup.set_up_engine(
                    manifest, place, fetch=archive, unpack=unpack, parts=parts, try_out=try_out, say=say, fresh=fresh,
                    log=self.log, cancel=self._step_cancelled, waiting=self._wait, make_way=lambda: self._end_engine(folder),
                )
            except (OSError, comfy_setup.StepError) as err:
                why = self._passes(err, place)
                if not why:
                    raise
                self.log(f"the engine's setup meets a pause ({why}): {err}", "WARNING")
                need = manifest.unpacked_bytes - (hardware.disk_free(place) or 0) if why == "disk" else 0
                self._rest(why, str(err), told=why != "held" or time.monotonic() - began >= downloads.HELD_FOR,
                           need=max(0, need))
                self._wait()

    @staticmethod
    def _passes(err: Exception, place: Path) -> str:
        """Which trouble that is over by itself, or with the person's help, ``err`` is; "" for none."""
        code = getattr(err, "code", "")
        if code in downloads.LOOK_AGAIN:
            return code
        if not isinstance(err, OSError):
            return ""
        if downloads.drive_gone(place):
            return "drive"
        return "disk" if downloads.is_disk_full(err) else "held" if isinstance(err, PermissionError) else ""

    def _later(self) -> None:
        """What Roodini's own engine may lack although it works (OpenCV): each worker that has nothing else to do tries it
        once more. Nothing waits for it, so nobody is told."""
        wish = self.wish()
        if self._tried_later or wish is None or not wish.engine_dir or wish.paused or not self.host():
            return
        self._tried_later, place = True, Path(wish.engine_dir)
        lock = hold(place / ENGINE_LOCK, 0) if engine_state(place).get("step") == "done" else None
        if lock is None:
            return
        self._task, self._for = {"id": "later", "type": "setup_comfy", "plan": True}, (wish.engine_dir, wish.build)
        self._name, self._back, self._stopped = "~", False, False  # whatever comes goes before it
        try:
            manifest = comfy_setup.load_manifest().for_build(wish.build or "nvidia")
            comfy_setup.later_parts(manifest, place, fetch_once=self._load_once, cancel=self.cancel_requested, log=self.log,
                                    popen=self._popen)
        except Exception as err:  # noqa: BLE001 - the engine works without it
            self.log(f"what the AI engine still lacks waits for another time: {err}", "WARNING")
        finally:
            lock.close()
            self._end_children()
            self._task = {}

    def _runs_from(self, folder: Path) -> dict[str, Any]:
        """What server-state.json says when the engine this profile runs now is the one in ``folder``, else {}."""
        state, inside = read_json(self.base / "server-state.json"), os.path.normcase(str(folder)) + os.sep
        there = any(os.path.normcase(str(word)).startswith(inside) for word in state.get("command") or ())
        return state if there and pid_is_python(int(state.get("supervisor_pid") or 0)) else {}

    def _end_engine(self, folder: Path) -> None:
        """An engine that runs from ``folder`` is asked to end, never during a job, and given the time for it."""
        began = time.monotonic()
        while True:
            state = self._runs_from(folder)
            if not state:
                return
            if not state.get("stop") and not server_busy(str(state.get("url") or "")):
                self.log("asked the AI engine to end: its files are replaced")
                write_json(self.base / "server-state.json", {**state, "stop": True}, sync=False, shared=True)
            self._rest("held", "the AI engine is at work", told=time.monotonic() - began > downloads.HELD_FOR, seconds=0.5)

    def _remove(self, task: dict[str, Any]) -> None:
        """Delete the files the task names, as far as they still go with their model: another one that needs them may have come
        since, or wait for its download, and a task of an older version names more (uninstall_plan). All of them or none: nothing
        would show what is left of half a model. ``unasked`` in the task: no question has named the files. A task of an older
        version does not tell."""
        root, entries = self._checked_models_root(task), self._catalog()
        try:
            entry = catalog.by_id(entries, str(task.get("model_id") or ""))
        except catalog.CatalogError as err:  # a file of the person's own is on the list for as long as it is found
            raise downloads.DownloadError("kept", (
                f"Nothing was deleted: the file of this model is not in {root} right now. If that folder, or one in it, leads to another "
                "drive, connect that drive, then uninstall the model again.")) from err
        coming = [t.get("model_id") for _path, t in self._queued() if t.get("type") == "download"]
        plan = uninstall_plan.plan(entry, entries, root, self.base, self._comfy_dir(), coming=coming)
        if not plan.goes:
            raise downloads.DownloadError("drive" if plan.away else "kept", plan.says)
        named, seen = {catalog.slashes(str(rel)) for rel in task["files"]}, task.get("seen") or {}
        paths = {f: uninstall_plan.place(root, f) for f in entry.files}
        removed = [p for f, path in paths.items() if f.dest in plan.goes and f.dest in named
                   for p in (path, downloads.part_path(path)) if p.is_file()]
        self._set_current(task_id=task.get("id"), type="remove", model_id=entry.id, state="removing", started=time.time())
        for path in (p for f, p in paths.items() if task.get("unasked", True) and p in removed and not uninstall_plan.loaded(self.base, p)
                     and not uninstall_plan.is_the_listed(p, f, self.cancel_requested)):
            raise downloads.DownloadError("kept", (
                f"Nothing was deleted: {path} has the name and the size of a file that Roodini loads, but not its contents, so it may be "
                "yours. If you do not need it, delete it there yourself."))
        self._wait_until_free(removed)
        removed = [p for p in removed if p.is_file()]  # somebody may have deleted one by hand meanwhile
        for f, path in paths.items():  # the question may have been open for long, and the task may have waited for days
            if f.dest in seen and path in removed and not uninstall_plan.same(path, seen[f.dest]):
                raise downloads.DownloadError("kept", (
                    f"{f.filename} has changed in the meantime, so nothing was deleted. If you still want to delete it, uninstall it again."))
        if os.name == "nt":  # a write-protected file would stay there, and half a model with it. The person has said yes to it
            for path in removed:
                os.chmod(path, stat.S_IWRITE)
        for path in removed:
            if not drop(path):
                path.unlink()  # says what holds it
        try:
            uninstall_plan.forget(self.base, removed)
        except OSError as err:
            self.log(f"could not note that files are gone: {err}", "WARNING")
        self._finish(task, "done", f"removed {len(removed)} file(s)", removed=[str(p) for p in removed])

    def _wait_until_free(self, paths: list[Path]) -> None:
        """Until each of these files can be deleted, for half a minute. An engine may hold the file of a model for as long as it
        runs: one of Roodini's that has had nothing to do for some seconds (an Expand pauses between its rounds) is asked to end,
        and the next job starts it again."""
        began = quiet = time.monotonic()
        while held := next((p for p in paths if self._is_held(p)), None):
            state = self._runs_from(Path(self._comfy_dir()))
            if not state or server_busy(str(state.get("url") or "")) is not False:
                quiet = time.monotonic()
            elif time.monotonic() - quiet >= self.IDLE_FOR and not state.get("stop"):
                now = self._runs_from(Path(self._comfy_dir()))  # once more: a job may have come while the engine was asked
                if now and not just_used(now):
                    self.log(f"asked the AI engine to end: it holds {held.name}")
                    write_json(self.base / "server-state.json", {**now, "stop": "idle"}, sync=False, shared=True)
            if self.cancel_requested():
                raise downloads.DownloadError("cancelled", "stopped")
            if time.monotonic() - began >= downloads.HELD_FOR:
                raise PermissionError(errno.EACCES, "in use", str(held))
            time.sleep(0.25)

    @staticmethod
    def _is_held(path: Path) -> bool:
        """Another program has the file open. Windows wants the same for a new name as for a deletion, be it the old name. Elsewhere
        an open file can go, and the folder says who may delete in it."""
        if os.name != "nt":
            return path.exists() and not os.access(path.parent, os.W_OK)
        try:
            os.rename(path, path)
        except FileNotFoundError:
            pass
        except OSError:
            return True
        return False


# ------------------------------------------------------------------- main ----


def build_parser() -> argparse.ArgumentParser:
    """The supervisor's command line. ``server.py`` passes ``--extra-args=<value>`` as one
    item so a value that starts with ``-`` (``--cpu``) is not read as an option."""
    parser = argparse.ArgumentParser(description="Roodini backend supervisor")
    parser.add_argument("--mode", choices=("backend", "tasks"), default="backend")
    parser.add_argument("--python", default="", help="interpreter that runs ComfyUI")
    parser.add_argument("--main", default="", help="path to ComfyUI main.py")
    parser.add_argument("--cwd", default="")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8188)
    parser.add_argument("--base", required=True, help="the plug-in's folder in the GIMP profile")
    parser.add_argument("--config", default="", help="config.json (for the Hugging Face token)")
    parser.add_argument("--watch-pid", type=int, default=0, help="exit when this pid ends")
    parser.add_argument("--idle-minutes", type=float, default=20.0, help="0 disables")
    parser.add_argument("--extra-args", default="", help="extra ComfyUI arguments (pass as --extra-args=VALUE)")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point (see the module docstring for the modes)."""
    args = build_parser().parse_args(argv)

    base = Path(args.base)
    base.mkdir(parents=True, exist_ok=True)
    state_path = base / "server-state.json"
    worker_path = base / "tasks-worker.json"
    config_path = Path(args.config) if args.config else base / "config.json"
    log = Logger(base / LOG_FILENAME, "supervisor")

    if args.mode == "tasks":
        return run_tasks_only(base, worker_path, state_path, config_path, log)
    return run_backend(args, base, state_path, config_path, log)


WORKER_IDLE = 30.0  # seconds without anything to do before the worker goes home


def run_tasks_only(base: Path, worker_path: Path, state_path: Path, config_path: Path, log: Logger) -> int:
    """Be the worker: do the queued tasks, and end when none that may run has been there for half a minute.

    One at a time per profile, told by a lock that the system frees when its holder ends; another one ends at once."""
    while True:
        if setup_state.sent_home(base):
            log("the files are being replaced: no task worker now")
            return 0
        lock = hold(base / setup_state.WORKER_LOCK)
        if lock is None:
            log("another task worker is at work; exiting")
            return 0
        try:
            old = setup_state.old_worker(base)
            if old:
                log(f"a task worker of an older version ({old}) is alive; exiting")
                return 0
            if not setup_state.sent_home(base):
                setup_state.let_worker_back(base)  # a note as old as that was left behind
            worker = _serve(base, worker_path, state_path, config_path, log)
        finally:
            lock.close()
        # Whoever queued a task while this one was leaving saw a worker and started none.
        if worker.alive() or not worker.pending():
            log("task worker exiting")
            return 0


def _serve(base: Path, worker_path: Path, state_path: Path, config_path: Path, log: Logger) -> TaskWorker:
    worker = TaskWorker(base, config_path, log, on_restart_backend=lambda: ask_backend_restart(state_path, log))
    try:  # its pid is only for a Roodini of 0.52 that is still open; everybody else looks at the lock
        write_json(worker_path, {"pid": os.getpid(), "started": time.time(), "mode": "tasks", "lock": True})
    except OSError as err:
        log(f"could not note the task worker's number: {err}", "WARNING")
    worker.start()
    log("task worker started")
    quiet = time.monotonic()
    try:
        while worker.alive():
            time.sleep(0.25)
            if worker.busy():
                quiet = time.monotonic()
            elif worker.sent_home() or time.monotonic() - quiet > WORKER_IDLE:
                break
    finally:
        if worker.alive():
            worker.go_home()
        try:
            worker_path.unlink()
        except OSError:
            pass
    return worker


def ask_backend_restart(state_path: Path, log: Logger, wait: float = 10.0) -> None:
    """Ask the process that owns ComfyUI, if there is one, to start it anew. Its state file has several writers, and one of
    them can take the request away again, so it is repeated until it was followed."""
    first, end = read_json(state_path), time.monotonic() + wait
    if not first.get("supervisor_pid") or not pid_is_python(int(first["supervisor_pid"])):
        return
    log("asked the backend supervisor to restart ComfyUI")
    while time.monotonic() < end:
        state = read_json(state_path)
        if state.get("server_pid") != first.get("server_pid") or state.get("supervisor_pid") != first["supervisor_pid"]:
            return
        if not state.get("restart_backend"):
            write_json(state_path, {**state, "restart_backend": True}, sync=False, shared=True)
        time.sleep(1.0)


def popen_detached(cmd: list[str], *, stderr: Any, env: dict[str, str], log: Callable[[str], None] | None = None) -> None:
    """Start ``cmd`` so that it outlives this process, without a window. It works in the home folder, not in the one this program
    was started in: Windows moves no folder that somebody works in, and an update has to replace the program's."""
    home = os.path.expanduser("~")
    kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": stderr, "close_fds": True, "env": env,
        "cwd": home if os.path.isdir(home) else None,
    }
    if not IS_WINDOWS:
        subprocess.Popen(cmd, start_new_session=True, **kwargs)
        return
    # No DETACHED_PROCESS: Windows ignores CREATE_NO_WINDOW next to it, and a
    # child without a (hidden) console opens a window for every console program it starts.
    flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        subprocess.Popen(cmd, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **kwargs)
    except OSError as err:
        if log:
            log(f"breakaway spawn refused ({err}); retrying without it")
        subprocess.Popen(cmd, creationflags=flags, **kwargs)


class WorkerCaller:
    """Starts a worker for tasks that belong to no setup and that nobody is at: left by an earlier session, or by a worker
    that was killed. At most once a minute, and three times for the same ones: a task that kills its worker each time must
    not go on for ever."""

    EVERY, TIMES = 60.0, 3

    def __init__(self, base: Path, start: Callable[[], None]) -> None:
        self.base, self.start = Path(base), start
        self._last, self._names, self._times = float("-inf"), set(), 0

    def look(self, comfy_dir: str) -> None:
        now = time.monotonic()
        if now - self._last < self.EVERY or setup_state.sent_home(self.base):
            return
        names = setup_state.left_over(self.base, comfy_dir)
        if not names:
            return
        self._last = now
        self._times = self._times + 1 if names == self._names else 1
        self._names = names
        if self._times <= self.TIMES:
            self.start()


START_LOCK_FILENAME = "supervisor.lock"
WATCHERS_DIRNAME = "watchers"


def acquire_start_lock(path: Path) -> bool:
    """One backend supervisor per profile: create ``path`` exclusively with our pid inside.

    Two plug-ins that start at the same moment both find no state file; without this lock both
    launch ComfyUI. A lock whose pid is dead or not a Python process is stale and taken over.
    """
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                holder = int(path.read_text(encoding="utf-8").strip() or 0)
            except (OSError, ValueError):
                holder = 0
            if holder and holder != os.getpid() and pid_is_python(holder):
                return False
            try:
                path.unlink()
            except OSError:
                return False
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(str(os.getpid()))
        return True
    return False


def release_start_lock(path: Path) -> None:
    """Remove ``path`` if it is ours."""
    try:
        if int(path.read_text(encoding="utf-8").strip() or 0) == os.getpid():
            path.unlink()
    except (OSError, ValueError):
        pass


def live_watchers(base: Path, names: tuple[str, ...] = ("gimp",)) -> list[int]:
    """Pids registered in ``<base>/watchers`` (one file per pid, written by the plug-in of every
    GIMP, or by a companion app, that uses the backend). A file may hold the process name its
    writer expects (the companion runs as Python); otherwise the process must be a GIMP. Entries
    whose process is gone or is another program (a reused pid) are removed."""
    folder = base / WATCHERS_DIRNAME
    alive = []
    for entry in folder.glob("*") if folder.is_dir() else []:
        try:
            pid = int(entry.name)
        except ValueError:
            continue
        name = process_name(pid) if pid_alive(pid) else None
        try:
            expected = entry.read_text(encoding="utf-8").strip().lower()
        except OSError:
            expected = ""
        wanted = (expected,) if expected else names
        if pid_alive(pid) and (name is None or any(n in name for n in wanted)):
            alive.append(pid)
        else:
            try:
                entry.unlink()
            except OSError:
                pass
    return sorted(alive)


def run_backend(args: argparse.Namespace, base: Path, state_path: Path, config_path: Path, log: Logger) -> int:
    """Hold the per-profile start lock for the supervisor's lifetime, then run the backend."""
    lock = base / START_LOCK_FILENAME
    if not acquire_start_lock(lock):
        log("another supervisor is starting or running (start lock held); exiting")
        return 0
    try:
        return _run_backend(args, base, state_path, config_path, log)
    finally:
        release_start_lock(lock)


EXIT_FILE = "server-exit.json"  # how the last engine ended, for whoever waits for it to answer


def engine_command(args: argparse.Namespace) -> list[str]:
    """ComfyUI's command line. Roodini's own engine gets ``--cpu`` when its test said that it works, but without its card."""
    cmd = [
        args.python,
        "-s",
        args.main,
        "--listen",
        args.host,
        "--port",
        str(args.port),
        "--disable-auto-launch",
        "--dont-print-server",
        "--preview-method",
        "taesd",
        *args.extra_args.split(),
    ]
    folder = Path(args.cwd)
    said = engine_state(folder.parent)
    if said.get("cpu") and said.get("folder") == folder.name and "--cpu" not in cmd:
        cmd.append("--cpu")
    return cmd


def threads_env(cmd: list[str]) -> dict[str, str]:
    """What this engine is started with beside its command: one that computes on the processor gets half of the threads."""
    return comfy_setup.threads_env() if "--cpu" in cmd else {}


def _run_backend(args: argparse.Namespace, base: Path, state_path: Path, config_path: Path, log: Logger) -> int:
    """Own the ComfyUI process until every GIMP using it exits, the idle timeout passes or a stop is requested."""
    existing = read_json(state_path)
    if (
        existing.get("supervisor_pid")
        and pid_is_python(int(existing["supervisor_pid"]))
        and existing.get("supervisor_pid") != os.getpid()
    ):
        log(f"another supervisor ({existing['supervisor_pid']}) is alive; exiting")
        return 0

    cmd = engine_command(args)
    url = f"http://{args.host}:{args.port}"
    if not is_loopback(args.host):
        log(
            f"ComfyUI will listen on {args.host}, reachable from other machines; "
            "use 127.0.0.1 in the settings unless that is intended",
            "WARN",
        )

    # Roodini's own node pack (native-resolution LaMa) is copied in before ComfyUI loads its nodes.
    downloads.ensure_bundled_nodes(Path(args.main).resolve().parent / "custom_nodes", log)
    try:
        extra_env = hardware.rocm_env()  # Linux, an AMD card PyTorch's ROCm build has no code for
    except Exception as err:  # noqa: BLE001 - ComfyUI starts without it
        log(f"could not check the AMD card: {err}", "WARN")
        extra_env = {}
    for key, value in extra_env.items():
        log(f"AMD card: starting ComfyUI with {key}={value} (as ComfyUI's README says for this card)")
    backend = Backend(cmd, args.cwd, str(base / "comfyui.log"), log, {**extra_env, **threads_env(cmd)})

    def note_end(why: str, code: int | None, **more: Any) -> None:
        """For whoever waits for the engine to answer."""
        said = {"reason": why, "code": code, "supervisor_pid": os.getpid(), "ended": time.time(), "log_from": backend.log_from}
        try:
            write_json(base / EXIT_FILE, {**said, **more})
        except OSError:
            pass

    try:
        backend.start()
    except OSError as err:  # Windows refuses it, or somebody took its python.exe
        log(f"ComfyUI could not be started: {err}", "ERROR")
        note_end(str(err), None, refused=setup_state.refused(err))
        return 1
    watch_name = process_name(args.watch_pid) if args.watch_pid else None
    log(f"watching gimp pid {args.watch_pid} ({watch_name or 'name unknown'})")

    handed_over: list[int] = []

    def watched_alive() -> bool:
        # A reused pid (another program after GIMP exited) counts as gone.
        if pid_alive(args.watch_pid) and (watch_name is None or process_name(args.watch_pid) in (None, watch_name)):
            return True
        # Other GIMPs that use this backend (same profile) keep it alive.
        others = [p for p in live_watchers(base) if p != args.watch_pid]
        if others and others != handed_over:
            log(f"GIMP (pid {args.watch_pid}) is gone; still serving GIMP pid(s) {others}")
            handed_over[:] = others
        return bool(others)

    now = time.time()
    state = {
        "supervisor_pid": os.getpid(),
        "server_pid": backend.pid,
        "url": url,
        "port": args.port,
        "host": args.host,
        "started": now,
        "last_used": now,
        "watch_pid": args.watch_pid,
        "idle_minutes": args.idle_minutes,
        "command": cmd,
        "status": "starting",
        "log_from": backend.log_from,
    }
    write_json(state_path, state, sync=False)

    def note(**changes: Any) -> bool:
        """Others write this file too (stop, last_used): it is read right before, so that what they ask for is not lost.
        None takes a word out. A drive that is full is no reason to end the engine."""
        said = {**read_json(state_path), **changes}
        try:
            write_json(state_path, {k: v for k, v in said.items() if v is not None}, sync=False)
        except OSError:
            return False
        return True

    restart_lock = threading.Lock()

    def restart_backend() -> None:
        with restart_lock:
            log("restarting backend")
            backend.stop()
            backend.cmd = engine_command(args)  # its test may have found the card since
            backend.extra_env = {**extra_env, **threads_env(backend.cmd)}
            backend.start()
            note(server_pid=backend.pid, status="starting", started=time.time(), log_from=backend.log_from)

    def start_worker() -> None:
        log("starting a task worker for the tasks that wait")
        cmd = [sys.executable, str(Path(__file__).resolve()), "--mode", "tasks", "--base", str(base), "--config", str(config_path)]
        with open(base / STDERR_FILENAME, "ab") as err:
            popen_detached(cmd, stderr=err, env=dict(os.environ), log=log)

    caller = WorkerCaller(base, start_worker)
    comfy_dir = str(Path(args.cwd))
    reason = "unknown"
    code: int | None = None
    asked_since = 0.0
    idle_limit = args.idle_minutes * 60.0 if args.idle_minutes > 0 else 0.0
    last_busy = now
    try:
        while True:
            time.sleep(2.0)
            if not backend.alive() and not restart_lock.locked():
                code = backend.child.returncode if backend.child else None
                reason = f"backend exited with code {'?' if code is None else code}"
                break
            if args.watch_pid and not watched_alive():
                reason = f"GIMP (pid {args.watch_pid}) is gone" + (f" and so are {handed_over}" if handed_over else "")
                break
            current = read_json(state_path)
            if current.get("stop") == "idle" and (just_used(current) or server_busy(url) is not False):
                note(stop=None)  # a job has come since the worker asked (TaskWorker._wait_until_free)
                continue
            if current.get("stop"):
                reason = "stop requested"
                break
            if current.get("supervisor_pid") not in (None, os.getpid()):
                reason = "state file taken over by another supervisor"
                backend.child = None  # do not kill the other supervisor's server
                break
            busy = server_busy(url)
            if current.get("restart_backend"):
                asked_since = asked_since or time.monotonic()
                if (not busy or time.monotonic() - asked_since > 600) and note(restart_backend=None):  # a job is not cut off
                    asked_since = 0.0
                    restart_backend()
                    continue
            try:
                caller.look(comfy_dir)
            except Exception as err:  # noqa: BLE001 - the engine goes on
                log(f"could not start a task worker: {err}", "WARN")
            last_used = float(current.get("last_used", state["last_used"]))
            if busy:
                last_busy = time.time()
            if busy is not None and current.get("status") != "ready":
                note(status="ready")
            if idle_limit and busy is False:
                idle_for = time.time() - max(last_used, last_busy)
                if idle_for > idle_limit:
                    reason = f"idle for {idle_for / 60:.1f} min (limit {args.idle_minutes:g})"
                    break
    finally:
        log(f"shutting down: {reason}")
        backend.stop()
        note_end(reason, code)
        if backend.child is None and reason != "state file taken over by another supervisor":
            try:
                state_path.unlink()
            except OSError:
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
