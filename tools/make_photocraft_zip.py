# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Build the downloads of Roodini for PhotoCraft.

    python tools/make_photocraft_zip.py [--out dist]
    python tools/make_photocraft_zip.py --windows --runtime FOLDER [--download] [--out dist]

``roodini-photocraft-<version>.zip``, the small one for every system, holds one folder with the companion package, the
shared Roodini core, the model catalog and the launchers.

With ``--windows`` also ``Roodini-for-PhotoCraft-Windows.zip``, whose name never changes, so one link always leads to the
newest one. A person who opens it sees one thing to click and a page to read. The program lies in ``files``, with the two
files Roodini's own Python is made of: python.org's plain zip and Pillow's wheel, both exactly as their publishers made
them. They are taken from ``FOLDER`` and compared with photocraft/pins.json. Nothing is ever loaded from the internet, but
with ``--download``, which fetches what is missing there from the addresses in that list.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import runpy
import stat
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_PARTS = {"__pycache__", "e2e", "tests", ".cgcignore", ".gitnexus", ".ruff_cache"}
SKIP_SUFFIXES = {".pyc", ".pyo"}
# GIMP-only modules of the core are left out: the companion never imports them.
GIMP_ONLY = {
    "gimp_io.py",
    "dialogs.py",
    "runner.py",
    "progress_window.py",
    "models_ui.py",
    "ui_setup.py",
    "ui_picker.py",
    "registration.py",
}
EXECUTABLE = {"roodini-photocraft.sh", "install.sh"}
STARTER = "Install Roodini for PhotoCraft.cmd"
VERSION_LINE = b'set "VERSION="\r\n'  # in the starter: it finds its own zip by the version, and Roodini's own release
WINDOWS_ZIP = "Roodini-for-PhotoCraft-Windows.zip"
WINDOWS_FOLDER = "Roodini for PhotoCraft"
# Windows on ARM runs the x64 files too; where it does not, the starter gets the others from their publishers.
IN_THE_ZIP = "amd64"


def version(root: Path = ROOT) -> str:
    text = (root / "photocraft" / "roodini_photocraft" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)


def files(root: Path = ROOT) -> list[tuple[Path, str]]:
    out: list[tuple[Path, str]] = []

    def add_tree(src: Path, dest: str, skip: set[str] = frozenset()) -> None:
        for p in sorted(src.rglob("*")):
            rel = p.relative_to(src)
            if p.is_dir() or SKIP_PARTS & set(rel.parts) or p.suffix in SKIP_SUFFIXES or p.name in skip:
                continue
            out.append((p, f"{dest}/{rel.as_posix()}"))

    add_tree(root / "photocraft" / "roodini_photocraft", "roodini_photocraft")
    add_tree(root / "gimp-roodini" / "roodini", "roodini", GIMP_ONLY)
    for name in ("catalog.json", "comfy_setup.json"):
        out.append((root / "models" / name, f"models/{name}"))
    for src, dest in (
        ("photocraft/roodini-photocraft.sh", "roodini-photocraft.sh"),
        ("photocraft/install.sh", "install.sh"),
        (f"photocraft/{STARTER}", STARTER),
        ("photocraft/Roodini setup.pyw", "Roodini setup.pyw"),
        ("photocraft/pins.json", "pins.json"),
        ("photocraft/README.md", "README.md"),
        ("photocraft/CHANGELOG.md", "CHANGELOG.md"),
    ):
        if (root / src).is_file():
            out.append((root / src, dest))
    for name in ("LICENSE", "NOTICE"):
        if (root / name).is_file():
            out.append((root / name, name))
    return out


def content(src: Path, ver: str) -> bytes:
    """The bytes of a file in the download: the starter learns its version, everything else is as it is."""
    data = src.read_bytes()
    if src.name != STARTER:
        return data
    if data.count(VERSION_LINE) != 1 or data.count(b"\n") != data.count(b"\r\n") or not data.isascii():
        raise ValueError(f"{STARTER} needs its line for the version, and Windows' line ends: cmd loses its place without them")
    return data.replace(VERSION_LINE, f'set "VERSION={ver}"\r\n'.encode("ascii"))


class _Pack:
    """A zip that is written beside its place first: a build that is stopped leaves no half one with a good name."""

    def __init__(self, target: Path) -> None:
        self.target, self.stamp = target, time.localtime()[:6]
        target.parent.mkdir(parents=True, exist_ok=True)
        self.zip = zipfile.ZipFile(target.with_name(target.name + ".new"), "w", zipfile.ZIP_DEFLATED)

    def add(self, name: str, data: bytes, packed: bool = True) -> None:
        info = zipfile.ZipInfo(name, date_time=self.stamp)
        info.compress_type = zipfile.ZIP_DEFLATED if packed else zipfile.ZIP_STORED
        info.create_system = 3  # Unix. A ZIP built on Windows says MS-DOS, and then unzip drops the right to start the scripts
        info.external_attr = (stat.S_IFREG | (0o755 if Path(name).name in EXECUTABLE else 0o644)) << 16
        self.zip.writestr(info, data)

    def done(self) -> Path:
        self.zip.close()
        Path(self.zip.filename).replace(self.target)
        return self.target


def build(out_dir: Path, root: Path = ROOT) -> Path:
    """The small zip for every system."""
    ver = version(root)
    folder = f"roodini-photocraft-{ver}"
    pack = _Pack(out_dir / f"{folder}.zip")
    for src, rel in files(root):
        pack.add(f"{folder}/{rel}", content(src, ver))
    return pack.done()


# the download for Windows ---------------------------------------------------------------------------------------------


def pins(root: Path = ROOT) -> dict:
    return json.loads((root / "photocraft" / "pins.json").read_text(encoding="utf-8"))


def runtime_pins(root: Path = ROOT, kind: str = IN_THE_ZIP) -> dict[str, dict]:
    """The two files of Roodini's own Python for Windows, by name: {"url", "size", "sha256"}."""
    return {pin["url"].rsplit("/", 1)[1]: pin for pin in pins(root)["windows"][kind].values()}


def checked(folder: Path, name: str, pin: dict) -> Path:
    """The file ``name`` in ``folder``, when it is the one its publisher lists. ValueError or FileNotFoundError when not."""
    path = Path(folder) / name
    if not path.is_file():
        raise FileNotFoundError(f"{path} is missing. Get it from {pin['url']}, or let --download do it")
    with path.open("rb") as f:
        digest = hashlib.sha256()
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    if path.stat().st_size != pin["size"] or digest.hexdigest() != pin["sha256"]:
        raise ValueError(f"{path} is not the file that photocraft/pins.json names")
    return path


def download(folder: Path, name: str, pin: dict) -> None:
    """Fetch one of these files from its publisher (``--download`` alone gets here)."""
    from urllib.request import Request, urlopen

    folder.mkdir(parents=True, exist_ok=True)
    print(f"loading {pin['url']}")
    part = folder / f"{name}.part"
    with urlopen(Request(pin["url"], headers={"User-Agent": "Roodini"}), timeout=60) as reply, part.open("wb") as f:
        while block := reply.read(1 << 20):
            f.write(block)
    part.replace(folder / name)


def read_me(root: Path = ROOT) -> bytes:
    """For whoever opens this page before the program: the words of the download page (setup_words.PAGE), but for the
    download itself, and who made the other files in it."""
    words = runpy.run_path(str(root / "photocraft" / "roodini_photocraft" / "setup_words.py"))
    lines = [WINDOWS_FOLDER, "", *(f"{number}. {line}" for number, line in enumerate(words["PAGE"][1:], 1)), "", words["PAGE_BLOCKED"], "",
             r"In files\runtime are Python from python.org and Pillow from pypi.org, as they come from there. They have their own "
             "licenses, which are inside them. Roodini's is the file LICENSE in files.", ""]
    return "\r\n".join(lines).encode("utf-8-sig" if not "".join(lines).isascii() else "ascii")


def build_windows(out_dir: Path, runtime: Path, root: Path = ROOT, may_download: bool = False) -> Path:
    """The download for Windows, with Roodini's own Python in it."""
    ver, wanted = version(root), runtime_pins(root)
    for name, pin in wanted.items():
        if may_download and not (runtime / name).is_file():
            download(runtime, name, pin)
        checked(runtime, name, pin)
    pack = _Pack(out_dir / WINDOWS_ZIP)
    everything = {rel: src for src, rel in files(root)}
    pack.add(f"{WINDOWS_FOLDER}/{STARTER}", content(everything.pop(STARTER), ver))
    pack.add(f"{WINDOWS_FOLDER}/Read me.txt", read_me(root))
    pack.add(f"{WINDOWS_FOLDER}/files/version-{ver}.txt", f"{ver}\r\n".encode("ascii"))
    for rel, src in everything.items():
        if rel not in EXECUTABLE:  # for other systems
            pack.add(f"{WINDOWS_FOLDER}/files/{rel}", content(src, ver))
    for name in wanted:  # they are packed already
        pack.add(f"{WINDOWS_FOLDER}/files/runtime/{name}", (runtime / name).read_bytes(), packed=False)
    return pack.done()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", default=str(ROOT / "dist"))
    parser.add_argument("--windows", action="store_true", help=f"also build {WINDOWS_ZIP}; needs --runtime")
    parser.add_argument("--runtime", metavar="FOLDER", help="where the files of Roodini's own Python lie")
    parser.add_argument("--download", action="store_true", help="fetch those that are missing there from the internet")
    args = parser.parse_args(argv)
    if args.windows != bool(args.runtime):
        parser.error("--windows and --runtime FOLDER belong together")
    if args.download and not args.windows:
        parser.error("--download is for --windows")
    made = [build(Path(args.out))]
    if args.windows:
        try:
            made.append(build_windows(Path(args.out), Path(args.runtime), may_download=args.download))
        except (OSError, ValueError) as err:
            print(f"{WINDOWS_ZIP} was not built: {err}")
            return 1
        print("The release needs these files too, unchanged: the starter gets them there when their publishers do not answer.")
        for kind in ("amd64", "arm64"):
            for name, pin in runtime_pins(kind=kind).items():
                print(f"  {name}  {pin['sha256']}")
    for path in made:
        print(f"{path}  {path.stat().st_size:,} bytes  {hashlib.sha256(path.read_bytes()).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
