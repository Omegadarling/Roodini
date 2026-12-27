# SPDX-License-Identifier: Apache-2.0
"""A made-up internet and a made-up AI engine for the tests of the setup: four small models, an engine of a few lines of
Python in an archive, and a server on 127.0.0.1 whose line breaks. Nothing outside of a temporary folder, no window.

    python -B tests/setup_world.py BASE STOCK PORT        the worker of the tests, in a process of its own
"""

from __future__ import annotations

import hashlib
import http.server
import json
import random
import socket
import struct
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from unittest import mock
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
for _folder in (str(ROOT), str(ROOT / "gimp-roodini")):
    if _folder not in sys.path:
        sys.path.insert(0, _folder)
from roodini import catalog, comfy_setup, downloads, setup_state, supervisor  # noqa: E402
from roodini.catalog import FileSpec, ModelEntry  # noqa: E402
from roodini.config import ENGINE_FOLDER, engine_state  # noqa: E402
from roodini.setup_state import ENGINE, Host, Looks, Wish  # noqa: E402
from roodini.shared_files import hold, read_json, write_json  # noqa: E402

MB = 1024 * 1024
LAMA, SELECT, DREAM, ROREM = "lama-big", "wevisone-vl-2b-int8", "dreamshaper-8-inpainting", "rorem-sdxl"
MODELS = {LAMA: 1, SELECT: 5, DREAM: 4, ROREM: 9}  # MB
ARCHIVE = "engine.7z"
LIB_FILES = 300
# What the made-up engine does when it is started: it says which card it found, or that one of its files is missing.
ENGINE_MAIN = f"""import pathlib, sys
if not (pathlib.Path(__file__).parent / "lib" / "f{LIB_FILES - 1:03d}.txt").exists():
    raise SystemExit("ImportError: DLL load failed while importing x")
print("Device: cpu" if "--cpu" in sys.argv else "Device: cuda:0 NVIDIA GeForce RTX 4060 : cudaMallocAsync")
"""


def make_stock(folder: Path) -> Path:
    """The publishers' side: the archive, the models, and what the shipped lists say about them (``facts.json``)."""
    rnd = random.Random(5)
    folder.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(folder / ARCHIVE, "w") as z:
        z.writestr(f"{ENGINE_FOLDER}/python_embeded/python.exe", b"x" * 2000)
        z.writestr(f"{ENGINE_FOLDER}/ComfyUI/main.py", ENGINE_MAIN)
        z.writestr(f"{ENGINE_FOLDER}/ComfyUI/models/checkpoints/put_checkpoints_here", b"")
        for i in range(LIB_FILES):
            z.writestr(f"{ENGINE_FOLDER}/ComfyUI/lib/f{i:03d}.txt", rnd.randbytes(6000))
    for name, mb in MODELS.items():
        (folder / name).write_bytes(rnd.randbytes(mb * MB + 123))
    facts = {p.name: [p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest()] for p in sorted(folder.iterdir())}
    (folder / "facts.json").write_text(json.dumps(facts), encoding="utf-8")
    return folder


class Line:
    """The server and its line. ``script``: what goes wrong with the next answers, one after the other; ``faults``: the share
    of answers that go wrong by chance, by kind; ``down``: no line at all; ``portal``: the network wants a sign-in."""

    def __init__(self, folder: Path, faults: dict[str, float] | None = None, rate: float = 200 * MB, seed: int = 1) -> None:
        self.folder, self.faults, self.rate, self.rnd = Path(folder), dict(faults or {}), rate, random.Random(seed)
        self.script: list[str] = []
        self.down = self.portal = False
        self.sent, self.seen, self.met = 0, [], {}
        self.crawls_from = float("inf")  # once so many bytes were sent, the rest comes slowly: also a busy computer catches it on the way
        line = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args):
                pass

            def do_GET(self):
                try:
                    line.serve(self)
                except OSError:
                    self.close_connection = True

        class Server(http.server.ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, *_args):
                pass  # a client that was killed

        self.server = Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def _kind(self) -> str:
        if self.script:
            return self.script.pop(0)
        x = self.rnd.random()
        for kind, share in self.faults.items():
            if x < share:
                return kind
            x -= share
        return ""

    @staticmethod
    def _say(h, status: int, body: bytes = b"", **headers: str) -> None:
        h.send_response(status)
        for name, value in headers.items():
            h.send_header(name.replace("_", "-"), value)
        h.send_header("Content-Length", str(len(body)))
        h.end_headers()
        h.wfile.write(body)

    def _drop(self, h) -> None:
        h.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh", 1, 0))
        h.connection.close()
        h.close_connection = True

    def serve(self, h) -> None:
        if self.down:
            self._drop(h)
            return
        if h.path == "/connecttest.txt":
            self._say(h, 200, b"<html>welcome</html>" if self.portal else downloads.CONNECT_TEST[1])
            return
        kind = "page" if self.portal else self._kind()
        asked = h.headers.get("Range")
        start = int(asked.split("=")[1].rstrip("-")) if asked else 0
        self.seen.append((kind, start))
        if kind:
            self.met[kind] = self.met.get(kind, 0) + 1
        if kind == "page":  # a sign-in page or a filter: 200, HTML, no length
            h.send_response(200)
            h.send_header("Content-Type", "text/html; charset=utf-8")
            h.send_header("Connection", "close")
            h.end_headers()
            h.wfile.write(b"<html>please sign in</html>")
            h.close_connection = True
            return
        plain = {"busy": 503, "error": 500, "missing": 404, "gone": 410, "refused": 403, "proxy": 407}
        if kind in plain:
            self._say(h, plain[kind])
            return
        if kind.startswith("wait "):
            self._say(h, 429, Retry_After=kind[5:])
            return
        if kind == "other":  # the publisher has put another file there
            self._say(h, 200, b"x" * 1000, Content_Type="application/octet-stream")
            return
        data = (self.folder / h.path.strip("/")).read_bytes()
        if kind == "damaged":
            data = b"?" * len(data)
        if kind == "nolength":
            h.send_response(200)
            h.send_header("Content-Type", "application/octet-stream")
            h.send_header("Connection", "close")
            h.end_headers()
            h.wfile.write(data)
            h.close_connection = True
            return
        if start >= len(data):
            self._say(h, 416)
            return
        h.send_response(206 if asked else 200)
        if asked:
            h.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
        h.send_header("Content-Type", "application/octet-stream")
        h.send_header("Content-Length", str(len(data) - start))
        h.end_headers()
        end = len(data)
        if kind in ("cut", "reset", "silence"):
            end = min(end, start + self.rnd.randrange(1, max(2, end - start)))
        at, ahead = start, 0.0
        while at < end:
            if self.down:
                self._drop(h)
                return
            piece = data[at : min(end, at + (500 if kind == "trickle" else 32 * 1024))]
            h.wfile.write(piece)
            at += len(piece)
            self.sent += len(piece)
            ahead += 0.05 if kind == "trickle" else len(piece) / (self.rate if self.sent < self.crawls_from else MB / 8)
            if ahead > 0.005:  # shorter sleeps take longer than they say
                time.sleep(ahead)
                ahead = 0.0
        if kind == "silence":
            time.sleep(3.0)
        if kind in ("cut", "silence"):
            h.connection.close()
            h.close_connection = True
        elif kind == "reset":
            self._drop(h)


class World:
    """What the worker meets instead of the shipped lists, Windows' tar, pip and the engine. ``card``: what the engine's test
    says when it may use the card ("" when all is well, else one of StepError's words)."""

    def __init__(self, stock: Path, url: str, card: str = "") -> None:
        self.stock, self.url, self.card = Path(stock), url, card
        self.facts = json.loads((self.stock / "facts.json").read_text(encoding="utf-8"))
        size, sha = self.facts[ARCHIVE]
        self.manifest = comfy_setup.SetupManifest(
            version="v0.45.0", release_page="", folder=ENGINE_FOLDER, archive_name=ARCHIVE, archive_url=url + ARCHIVE,
            archive_size=size, archive_sha256=sha, unpacked_bytes=2 * MB, amd_instructions="", nodes=(), pip=(),
            files=LIB_FILES + 3,
        )
        self.entries = [
            ModelEntry(
                id=name, name=name, tier="fast", capabilities=("fill",), arch="sd15", template="sd15_inpaint", page="",
                license_name="", license_url="", gated=False, source_type="first-party", uploader="", min_vram_gb=4,
                requires_nodes=(), requires_models=(),
                files=(FileSpec("checkpoint", url + name, f"checkpoints/{name}.safetensors", *self.facts[name]),),
            )
            for name in MODELS
        ]
        self.tests: list[bool] = []  # with ``cpu`` or without, one for each test of the engine
        self.after_unpacking = lambda _folder: None
        self.unpack_pause = 0.0

    def entry(self, name: str) -> ModelEntry:
        return catalog.by_id(self.entries, name)

    def download_task(self, name: str, root: Path, task_id: str = "") -> dict:
        """What App.queue_download puts into the queue for Manage models."""
        return {
            "id": task_id or f"{int(time.time() * 1000)}-download", "type": "download", "model_id": name,
            "models_root": str(root), "use_token": False,
            "files": [{"url": f.url, "dest": f.dest} for f in self.entry(name).files],
        }

    # the engine's steps ----------------------------------------------------

    def unpack_engine(self, manifest, archive, install_dir, tick, *, fetch, cancel, popen=subprocess.Popen) -> list[str]:
        names = []
        with zipfile.ZipFile(archive) as z:
            for name in z.namelist():
                if cancel():
                    raise downloads.DownloadError("cancelled", "setup cancelled")
                z.extract(name, install_dir)
                names.append(name)
                if len(names) % 10 == 0:
                    tick(len(names))
                    time.sleep(self.unpack_pause)
        self.after_unpacking(Path(install_dir) / manifest.folder)
        return names

    def add_parts(self, manifest, comfy_dir, *, fetch, fetch_once, say, cancel, log=None, popen=subprocess.Popen) -> None:
        say("nodes", 0, 0)
        (Path(comfy_dir) / "ComfyUI" / "custom_nodes" / "comfyui-inpaint-nodes").mkdir(parents=True, exist_ok=True)

    def quick_test(self, comfy_dir, *, cpu, log_path, cancel=lambda: False, popen=subprocess.Popen) -> dict:
        self.tests.append(cpu)
        if self.card and not cpu:
            raise comfy_setup.StepError(self.card, "made up")
        with open(log_path, "wb") as log:
            words = [sys.executable, "-B", str(Path(comfy_dir) / "ComfyUI" / "main.py"), *(["--cpu"] if cpu else [])]
            code = popen(words, stdout=log, stderr=subprocess.STDOUT).wait(60)
        text = Path(log_path).read_text(encoding="utf-8", errors="replace")
        if code:
            raise comfy_setup.StepError("damaged", text.strip().splitlines()[-1])
        return {"device": text.split("Device: ", 1)[1].strip(), "memory": 0 if cpu else 8188, "driver": "", "seconds": 0.1}

    # in place of the real ones -----------------------------------------------

    def stand_ins(self) -> list:
        """The patches that put this world in place, for a test or for a whole worker process."""
        out = [
            mock.patch.object(comfy_setup, "load_manifest", lambda path=None: self.manifest),
            mock.patch.object(catalog, "load_catalog", lambda *a, **k: list(self.entries)),
            mock.patch.object(catalog, "load_merged", lambda *a, **k: list(self.entries)),
            mock.patch.object(comfy_setup, "unpack_engine", self.unpack_engine),
            mock.patch.object(comfy_setup, "add_parts", self.add_parts),
            mock.patch.object(comfy_setup, "quick_test", self.quick_test),
            mock.patch.object(downloads, "CONNECT_TEST", (self.url + "connecttest.txt", downloads.CONNECT_TEST[1])),
            mock.patch.object(downloads, "LOOK_AGAIN", dict.fromkeys(downloads.LOOK_AGAIN, 0.2)),
            mock.patch.object(downloads, "HELD_FOR", 1.0),
            mock.patch.object(supervisor.TaskWorker, "OPENER", staticmethod(urlopen)),
            mock.patch.object(supervisor.TaskWorker, "PAUSES", (0.1, 0.2, 0.3, 0.5)),
            mock.patch.object(supervisor.TaskWorker, "SILENCE", 1.0),
            mock.patch.object(supervisor.TaskWorker, "ROOM", 0),
            mock.patch.object(comfy_setup._Waits, "QUIET", 1.0),
        ]
        return out


# ---- one evening in a test's own process --------------------------------------------------------------------------------


class Stage:
    """A profile, a folder for the engine, a window that shows the setup and a worker, all in this process."""

    def __init__(self, case, stock: Path, folder: Path, *, own=True, models=tuple(MODELS), rate=200, card="", faults=None):
        self.case, self.stock, self.base, self.place = case, stock, folder / "profile" / "roodini", folder / "engine"
        (self.base / "tasks").mkdir(parents=True)
        self.comfy = self.place / ENGINE_FOLDER
        self.models = self.comfy / "ComfyUI" / "models"
        self.line = Line(stock, faults, rate=rate * MB)
        case.addCleanup(self.line.close)
        self.world = World(stock, self.line.url, card)
        for patch in self.world.stand_ins():
            patch.start()
            case.addCleanup(patch.stop)
        write_json(self.base / "config.json", {"comfy_dir": str(self.comfy)})
        self.wish = Wish(made=time.time(), engine_dir=str(self.place) if own else "", build="nvidia", models=list(models))
        self.wish.save(self.base)
        self.host, self.looks, self.worker, self.lock = Host(self.base), Looks(), None, None
        assert self.host.take()
        case.addCleanup(self.close)
        if not own:
            self.engine_there()

    def engine_there(self, lib: int = LIB_FILES) -> None:
        """An engine that is not from this setup: whole, or with only ``lib`` of its files."""
        for name in ("python_embeded/python.exe", "ComfyUI/main.py", *(f"ComfyUI/lib/f{i:03d}.txt" for i in range(lib))):
            path = self.comfy / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(ENGINE_MAIN if name.endswith("main.py") else "x", encoding="utf-8")

    def queue(self, task: dict) -> None:
        write_json(self.base / "tasks" / f"{task['id']}.json", task)

    def look(self) -> dict:
        items = self.looks.go_on(self.wish, self.base, self.world.entries, str(self.comfy), self.queue, lambda: None)
        return {i.key: i for i in items}

    def start(self, host_gone: float = 30.0) -> None:
        self.lock = hold(self.base / setup_state.WORKER_LOCK)
        self.worker = supervisor.TaskWorker(
            self.base, self.base / "config.json", supervisor.Logger(self.base / "roodini.log", "worker")
        )
        self.worker.HOST_GONE = host_gone
        self.worker.start()

    def until(self, reached, limit: float = 90.0) -> dict:
        """Look again and again, as a window does, until ``reached(items)``."""
        if self.worker is None:
            self.start()
        end, items = time.monotonic() + limit, {}
        while time.monotonic() < end:
            items = self.look()
            if reached(items):
                while finished(items) and self.busy() and time.monotonic() < end:
                    time.sleep(0.02)  # the file is there a moment before the worker has said so
                return items
            time.sleep(0.04)
        self.case.fail(f"never got there: { {k: (i.state, i.why, i.detail) for k, i in items.items()} }\n{self.log()}")

    def log(self) -> str:
        """The last words of the worker."""
        return (self.base / "roodini.log").read_text(encoding="utf-8")[-3000:]

    def engine_ready(self, limit: float = 150.0) -> None:
        """Until GIMP's engine, which no wish names, is in its place. A busy computer can stand still for more than a minute, and every
        test that runs just then takes so much longer."""
        end = time.monotonic() + limit
        while (step := engine_state(self.place).get("step")) != "done":
            if time.monotonic() > end:
                self.case.fail(f"the engine is still at {step!r}: {self.current()}\n{self.log()}")
            time.sleep(0.05)

    def busy(self) -> bool:
        return bool(self.current() or list((self.base / "tasks").glob("*" + setup_state.RUNNING)))

    def status(self) -> dict:
        return read_json(self.base / setup_state.STATUS_FILE)

    def current(self) -> dict:
        return self.status().get("current") or {}

    def order(self) -> list[str]:
        """The parts in the order in which they were finished."""
        done = [h for h in self.status().get("history") or [] if h["state"] == "done"]
        return [setup_state.key_of(h) for h in done][::-1]

    def leave(self) -> None:
        """The worker ends; what it is at goes back into the queue."""
        if self.worker is not None:
            self.worker.stop()
            end = time.monotonic() + 60
            while self.worker.alive() and time.monotonic() < end:
                self.worker._back = True
                time.sleep(0.02)
            self.worker = None
            self.lock.close()

    def close(self) -> None:
        self.leave()
        self.host.leave()


def finished(items: dict) -> bool:
    return all(i.state in ("done", "removed") for i in items.values())


__all__ = ["DREAM", "ENGINE", "LAMA", "MB", "MODELS", "ROREM", "SELECT", "Line", "Stage", "World", "finished", "make_stock"]


if __name__ == "__main__":
    base_, stock_, port_ = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
    world_ = World(stock_, f"http://127.0.0.1:{port_}/")
    world_.unpack_pause = 0.03  # about a second for the whole engine, so that a cut can fall into it
    for patch_ in world_.stand_ins():
        patch_.start()
    supervisor.WORKER_IDLE = 2.0
    supervisor.TaskWorker.HOST_GONE = 1.0
    raise SystemExit(supervisor.run_tasks_only(
        base_, base_ / "tasks-worker.json", base_ / "server-state.json", base_ / "config.json",
        supervisor.Logger(base_ / "roodini.log", "worker"),
    ))
