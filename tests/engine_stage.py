# SPDX-License-Identifier: Apache-2.0
"""A small AI engine, the archive it comes in and a publisher, for the tests of comfy_setup. Only files in a temporary folder:
where the engine's own Python would start, the one that runs the tests does (``Stage.popen``)."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from unittest import mock

from roodini import comfy_setup, downloads, engine_folder
from roodini.catalog import NodeSpec
from roodini.config import ENGINE_FOLDER, engine_state
from roodini.engine_folder import FILES_NOTE
from tests import engine_logs as logs

PYTHON = getattr(sys, "_base_executable", "") or sys.executable  # not the starter that a venv puts in front of it
COMMIT = "5b7681746fe19e563113d27366ba85236bc1ba5b"
INPAINT = "comfyui-inpaint-nodes"
WHEEL = "opencv_python_headless-5.0.0.93-cp37-abi3-win_amd64.whl"
HOST = "https://example.invalid/"

# The small engine writes what says.json tells it to, for the card or for the processor, and ends the way it says. Like the
# real one it first empties its folder for temporary files.
MAIN = '''import json, os, pathlib, shutil, sys, time
here = pathlib.Path(__file__).parent
shutil.rmtree(pathlib.Path(sys.argv[sys.argv.index("--temp-directory") + 1] if "--temp-directory" in sys.argv else here, "temp"), True)
one = json.loads((here / "says.json").read_text(encoding="utf-8"))["cpu" if "--cpu" in sys.argv else "card"]
with open(here / "starts.txt", "a", encoding="utf-8") as f:
    f.write(json.dumps({"argv": sys.argv, "cwd": os.getcwd(), "threads": os.environ.get("OMP_NUM_THREADS")}) + "\\n")
for part in one["text"]:
    sys.stderr.buffer.write(part.encode("utf-8"))
    sys.stderr.buffer.flush()
    time.sleep(one.get("pause", 0))
os._exit(one["code"])
'''


def says(card: str = "", cpu: str = "", card_code: int = 0, cpu_code: int = 0) -> str:
    return json.dumps({"card": {"text": [card or logs.healthy()], "code": card_code},
                       "cpu": {"text": [cpu or logs.on_processor()], "code": cpu_code}})


# What the archive holds, below its one folder.
NEW = {
    "python_embeded/python.exe": "the new program",
    "python_embeded/python313._pth": "python313.zip",
    "python_embeded/Lib/site-packages/torch/version.py": "__version__ = '2.14.1+cu130'",
    "ComfyUI/main.py": MAIN,
    "ComfyUI/says.json": says(),
    "ComfyUI/comfyui_version.py": '__version__ = "0.45.0"',
    "ComfyUI/folder_paths.py": "new",
    "ComfyUI/comfy/samplers.py": "new",
    "ComfyUI/custom_nodes/websocket_image_save.py": "as it came",
    "ComfyUI/models/checkpoints/put_checkpoints_here": "",
    "ComfyUI/models/configs/v1-inference.yaml": "as it came",
    "ComfyUI/input/example.png": "as it came",
    "ComfyUI/.git/config": "as it came",
    "advanced/run_nvidia_gpu_fast.bat": "as it came",
    "run_nvidia_gpu.bat": "as it came",
}
PACKED = 1_790_000_000.0  # when somebody packed it: unpackers give every file its old date back
# An engine that was put in place earlier, without anything of the person's.
OLD = {
    **NEW,
    "python_embeded/python.exe": "the old program",
    "ComfyUI/comfyui_version.py": '__version__ = "0.44.0"',
    "ComfyUI/folder_paths.py": "old",
    "ComfyUI/comfy/samplers.py": "old",
    "ComfyUI/comfy/__pycache__/samplers.cpython-313.pyc": "made by Python",
    "ComfyUI/temp/preview.png": "made by ComfyUI",
    f"ComfyUI/custom_nodes/{INPAINT}/__init__.py": "an older one",
    f"ComfyUI/custom_nodes/{INPAINT}/.roodini-commit": "0" * 40,
    "ComfyUI/custom_nodes/roodini-nodes/__init__.py": "an older one",
    "ComfyUI/custom_nodes/roodini-nodes/VERSION": "0.1",
}
# The person's files, and where a repair leaves them (below the folder the engine lies in).
HERS = {
    "ComfyUI/models/checkpoints/my model.safetensors": f"{ENGINE_FOLDER}/ComfyUI/models/checkpoints/my model.safetensors",
    "ComfyUI/models/loras/Jörg/style.safetensors": f"{ENGINE_FOLDER}/ComfyUI/models/loras/Jörg/style.safetensors",
    "ComfyUI/user/default/workflows/mine.json": f"{ENGINE_FOLDER}/ComfyUI/user/default/workflows/mine.json",
    "ComfyUI/input/photo.png": f"{ENGINE_FOLDER}/ComfyUI/input/photo.png",
    "ComfyUI/output/2026/picture_00001_.png": f"{ENGINE_FOLDER}/ComfyUI/output/2026/picture_00001_.png",
    "ComfyUI/input/example.png": "kept/other/ComfyUI/input/example.png",  # hers, under the name of one that came along
    "ComfyUI/custom_nodes/her-add-on/__init__.py": "kept-add-ons/her-add-on/__init__.py",
    "ComfyUI/custom_nodes/her-add-on/.git/objects/aa": "kept-add-ons/her-add-on/.git/objects/aa",
    "ComfyUI/custom_nodes/one_file_node.py": "kept-add-ons/one_file_node.py",
    "ComfyUI/extra_model_paths.yaml": f"{ENGINE_FOLDER}/ComfyUI/extra_model_paths.yaml",
    "ComfyUI/custom_nodes/websocket_image_save.py": "kept/other/ComfyUI/custom_nodes/websocket_image_save.py",  # changed by her
    "advanced/run_nvidia_gpu_fast.bat": "kept/other/advanced/run_nvidia_gpu_fast.bat",
    "run_nvidia_gpu.bat": "kept/other/run_nvidia_gpu.bat",  # with options of her own
    "notes.txt": "kept/other/notes.txt",
}


class Cut(BaseException):
    """The computer goes off."""


def write(path: Path, text: str | bytes = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)
    return path


def packed(files: dict[str, str], top: str = ENGINE_FOLDER, comment: str = "") -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.comment = comment.encode("ascii")
        for name, text in files.items():
            z.writestr(f"{top}/{name}", text)
    return out.getvalue()


@contextlib.contextmanager
def held(path: Path):
    """Another program holds this file, and nobody else may read, move or replace it (only Windows knows that)."""
    import _winapi

    handle = _winapi.CreateFile(str(path), _winapi.GENERIC_READ, 0, 0, _winapi.OPEN_EXISTING, 0, 0)
    try:
        yield
    finally:
        _winapi.CloseHandle(handle)


def files_below(folder: Path) -> dict[str, str]:
    """Every file below ``folder`` with its text; links are not entered."""
    if not folder.is_dir():
        return {}
    return {name: (folder / name).read_text(encoding="utf-8", errors="replace") for name in engine_folder.files_in(folder)
            if not engine_folder.is_link(folder / name)}


class Stage:
    """One folder for an engine, and everything ``set_up_engine`` is handed. ``cut_at``: at which step the computer goes off;
    every write, move and deletion counts as one, every file that is unpacked too."""

    def __init__(self, case, folder: str = "Roodini") -> None:
        tmp = tempfile.TemporaryDirectory()
        case.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.place = self.root / folder
        self.comfy = self.place / ENGINE_FOLDER
        self.new = dict(NEW)
        self.node = packed({"__init__.py": "the new one", "nodes.py": "inpaint"}, f"{INPAINT}-{COMMIT}", COMMIT)
        self.wheel = b"a wheel"
        self.loads: list[tuple[str, int]] = []  # name, bytes that were there already
        self.said: list[tuple[str, int, int]] = []
        self.log: list[str] = []
        self.tests = 0
        self.steps, self.cut_at = 0, 0
        self.on_file = lambda _name: None  # called for each file that is unpacked
        self.started: list[list[str]] = []
        self.pip_works = True
        self.publish()

    def publish(self, build: str = "nvidia", version: str = "v0.45.0") -> None:
        self.archive = packed(self.new)
        self.manifest = comfy_setup.SetupManifest(
            version=version, release_page="", folder=ENGINE_FOLDER, archive_name=f"engine_{build}.7z",
            archive_url=f"{HOST}engine_{build}.7z", archive_size=len(self.archive),
            archive_sha256=hashlib.sha256(self.archive).hexdigest(), unpacked_bytes=5000, amd_instructions="",
            nodes=(NodeSpec("https://github.com/Acly/" + INPAINT, INPAINT, COMMIT, "GPL-3.0"),), pip=(), files=len(self.new),
            build=build, unpacker=comfy_setup.Pinned("7zr.exe", HOST + "7zr.exe", 5, hashlib.sha256(b"small").hexdigest()),
            wheels=(comfy_setup.Pinned(WHEEL, HOST + WHEEL, len(self.wheel), hashlib.sha256(self.wheel).hexdigest()),))

    # an engine that is there already ------------------------------------------

    def old_engine(self, hers: bool = True, state: dict | None = None) -> None:
        for name, text in OLD.items():
            os.utime(write(self.comfy / name, text), (PACKED, PACKED))
        for name in HERS if hers else ():
            later = time.time() + 3600  # an hour after the engine was unpacked
            os.utime(write(self.comfy / name, f"hers: {name}"), (later, later))
        if hers:
            os.chmod(self.comfy / "ComfyUI/custom_nodes/her-add-on/.git/objects/aa", 0o444)  # as git does
        if state is not None:
            comfy_setup.set_engine(self.place, folder=ENGINE_FOLDER, sha256="0" * 64, **state)

    def where_hers_are(self, there: dict[str, str] | None = None) -> dict[str, str]:
        """The person's files below the place: their first name, and where they are now. One that is there twice is an error."""
        found = {}
        for name, text in (files_below(self.place) if there is None else there).items():
            if text.startswith("hers: "):
                assert text not in found, f"{text} is there twice"
                found[text] = name
        return {text.removeprefix("hers: "): name for text, name in found.items()}

    # what set_up_engine is handed ----------------------------------------------

    def step(self) -> None:
        self.steps += 1
        if self.steps == self.cut_at:
            raise Cut

    def published(self, url: str) -> bytes:
        name = url.rsplit("/", 1)[-1]
        return {self.manifest.archive_name: self.archive, f"{COMMIT}.zip": self.node, WHEEL: self.wheel, "7zr.exe": b"small"}[name]

    def fetch(self, url: str, dest: Path, size: int | None = None, sha256: str | None = None) -> None:
        """What downloads.patient does: goes on with a ``.part`` file, and loads nothing that is there and right."""
        data, dest = self.published(url), Path(dest)
        part = downloads.part_path(dest)
        if dest.is_file() and dest.read_bytes() == data:
            return
        have = part.read_bytes() if part.is_file() else b""
        have = have if data.startswith(have) else b""
        self.loads.append((dest.name, len(have)))
        self.step()
        write(part, data[: max(len(have), len(data) // 2)])
        self.step()
        write(part, data)
        self.step()
        os.replace(part, dest)

    def unpack(self, archive: Path, place: Path, tick) -> list[str]:
        names = []
        with zipfile.ZipFile(archive) as z:
            for name in z.namelist():
                self.step()
                z.extract(name, place)
                names.append(name)
                tick(len(names))
                self.on_file(name)
        return names

    def parts(self, comfy: Path) -> None:
        self.step()
        write(comfy / "ComfyUI/custom_nodes" / INPAINT / ".roodini-commit", COMMIT)
        write(comfy / "ComfyUI/custom_nodes" / INPAINT / "__init__.py", "the new one")

    def try_out(self, _comfy: Path) -> dict:
        self.step()
        self.tests += 1
        return {"device": "cuda:0 card", "memory": 8188, "driver": "591.44", "cpu": False, "why": "", "tested": 5.0}

    def say(self, state: str, done: int, total: int) -> None:
        assert state in comfy_setup.STATES, state
        self.said.append((state, done, total))

    def go(self, fresh: str = "", **more) -> Path:
        end = time.monotonic() + 60  # whatever would wait for ever fails instead
        steps = {"fetch": self.fetch, "unpack": self.unpack, "parts": self.parts, "try_out": self.try_out, "say": self.say,
                 "log": self.log.append, "cancel": lambda: time.monotonic() > end, **more}
        waits = comfy_setup._Waits
        do, stop = waits.do, waits.stop

        def counted(this, action, path):
            self.step()
            return do(this, action, path)

        def asked(this):
            self.step()
            stop(this)

        with mock.patch.object(waits, "do", counted), mock.patch.object(waits, "stop", asked), mock.patch("os.fsync"):
            return comfy_setup.set_up_engine(self.manifest, self.place, fresh=fresh, **steps)

    def cut_while_it_loads(self, fresh: str = "", **more) -> None:
        """The computer goes off in the middle of the archive."""
        def fetch(url: str, dest: Path, *_pins) -> None:
            self.loads.append((Path(dest).name, 0))
            write(downloads.part_path(Path(dest)), self.published(url)[:100])
            raise Cut

        with contextlib.suppress(Cut):
            self.go(fresh, fetch=fetch, **more)

    # programs -----------------------------------------------------------------

    def popen(self, cmd, **kw):
        """The engine's Python, pip and the unpackers, played by the Python of the tests."""
        self.started.append([str(part) for part in cmd])
        program, words = os.path.basename(cmd[0]).lower(), [str(part) for part in cmd[1:]]
        if words[1:3] == ["-m", "pip"]:
            words = ["-c", PIP if self.pip_works else "print('ERROR: no room for a wheel\\nhint: x'); raise SystemExit(1)", words[-1]]
        elif program.startswith("tar"):
            words = ["-c", TAR, *words]
        elif program == "7zr.exe":
            words = ["-c", SEVEN_ZIP, *words]
        return subprocess.Popen([PYTHON, "-B", *words], **kw)

    def starts(self) -> list[dict]:
        note = self.comfy / "ComfyUI" / "starts.txt"
        return [json.loads(line) for line in note.read_text(encoding="utf-8").splitlines()] if note.is_file() else []

    # the end --------------------------------------------------------------------

    def finished(self, case, hers: bool = False) -> None:
        """The new engine is there, whole and proven, the person's files are where they belong, and nothing is left over."""
        said = engine_state(self.place)
        case.assertEqual((said["step"], said["folder"], said["sha256"], said["files"], said["coming"], said["failed"]),
                         ("done", ENGINE_FOLDER, self.manifest.archive_sha256, len(self.new), "", ""))
        case.assertEqual(comfy_setup.comfy_layout(self.comfy)["python"], self.comfy / "python_embeded" / "python.exe")
        there = files_below(self.place)
        case.assertEqual(self.where_hers_are(there) if hers else {}, HERS if hers else {})
        for name, text in self.new.items():
            case.assertEqual(there.pop(f"{ENGINE_FOLDER}/{name}"), text, name)
        for name in ("__init__.py", ".roodini-commit"):
            there.pop(f"{ENGINE_FOLDER}/ComfyUI/custom_nodes/{INPAINT}/{name}")
        there.pop(f"{ENGINE_FOLDER}/{FILES_NOTE}")
        there.pop("roodini-engine.json")
        for name in HERS.values() if hers else ():
            there.pop(name)
        case.assertEqual(there, {})


PIP = '''import pathlib, sys
wheel = pathlib.Path(sys.argv[1])
if not wheel.is_file():
    raise SystemExit(f"ERROR: {wheel} is not there")
site = pathlib.Path("python_embeded/Lib/site-packages")
for name in ("cv2/__init__.py", "opencv_python_headless-5.0.0.93.dist-info/METADATA"):
    (site / name).parent.mkdir(parents=True, exist_ok=True)
    (site / name).write_text("")
print("Successfully installed opencv-python-headless-5.0.0.93")
'''
# bsdtar writes its lines to stderr, a folder's with a "/" at its end.
TAR = '''import sys, zipfile
if sys.argv[1] == "--version":
    print("bsdtar 3.8.4 - libarchive 3.8.4 zlib/1.2.13.1-motley liblzma/5.8.1 bz2lib/1.0.8 libzstd/1.5.7")
    raise SystemExit
with zipfile.ZipFile(sys.argv[2]) as z:
    print("x " + z.namelist()[0].split("/")[0] + "/", file=sys.stderr)
    for name in z.namelist():
        z.extract(name)
        print("x " + name, file=sys.stderr)
'''
# 7-Zip's small unpacker, from its documentation: -bb1 names each file after "- ", with Windows' own slashes.
SEVEN_ZIP = '''import sys, zipfile
print("\\n7-Zip (r) 26.06 (x86) : Copyright (c) 1999-2026 Igor Pavlov\\n\\nScanning the drive for archives:\\n1 file, 123 bytes\\n")
print("Extracting archive: " + sys.argv[2] + "\\n--\\nPath = " + sys.argv[2] + "\\nType = 7z\\nMethod = LZMA2:768m BCJ2\\n")
with zipfile.ZipFile(sys.argv[2]) as z:
    for name in z.namelist():
        z.extract(name)
        print("- " + name.replace("/", "\\\\"))
print("Everything is Ok\\n\\nFolders: 3\\nFiles: 14")
'''
