# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Network check (not a unit test), by hand before each release: every file that Roodini's setup for PhotoCraft gets has the
size and the SHA-256 in photocraft/pins.json that its publisher lists today, and the starter for Windows has the same ones.

    python tests/check_pins.py

It reads the publishers' lists and asks for each file's size. None of the files themselves is loaded."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import unquote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
PINS = ROOT / "photocraft" / "pins.json"
STARTER = ROOT / "photocraft" / "Install Roodini for PhotoCraft.cmd"
PHOTOCRAFT = "https://github.com/storytold/photocraft/releases"
AT_MOST = 1 << 20  # bytes of a list


def ask(url: str, method: str = "GET") -> Any:
    return urlopen(Request(url, headers={"User-Agent": "Python-urllib"}, method=method), timeout=60)


def listed(url: str) -> bytes:
    with ask(url) as reply:
        data = reply.read(AT_MOST + 1)
    if len(data) > AT_MOST:
        raise OSError(f"{url} is longer than a list")
    return data


def size_of(url: str) -> int:
    with ask(url, "HEAD") as reply:
        return int(reply.headers["Content-Length"])


def publishers(pins: dict) -> dict[str, str]:
    """{address: SHA-256} as python.org, PyPI, python-build-standalone and PhotoCraft list them now."""
    known: dict[str, str] = {}
    python, pillow = pins["windows"]["python"], pins["windows"]["pillow"]
    for row in json.loads(listed(f"https://www.python.org/ftp/python/{python}/windows-{python}.json"))["versions"]:
        known[row["url"]] = row["hash"]["sha256"]
    for version in {pillow, pins["standalone"]["pillow"]}:
        for row in json.loads(listed(f"https://pypi.org/pypi/pillow/{version}/json"))["urls"]:
            known[row["url"]] = row["digests"]["sha256"]
    built = f"https://github.com/astral-sh/python-build-standalone/releases/download/{pins['standalone']['release']}"
    version = pins["photocraft"]["version"]
    for folder in (built, f"{PHOTOCRAFT}/download/v{version}"):
        for digest, name in re.findall(r"^([0-9A-Fa-f]{64}) [ *](\S+)\s*$", listed(f"{folder}/{SUMS[folder == built]}").decode(), re.M):
            known[f"{folder}/{name}"] = digest.lower()
    return known


SUMS = {True: "SHA256SUMS", False: "SHA256SUMS.txt"}


def ours(pins: dict) -> list[tuple[str, dict]]:
    """[(address, {"size", "sha256"})] of every file in the list."""
    out = []
    for part in ("windows", "standalone"):
        for computer in pins[part].values():
            if isinstance(computer, dict):
                out += [(pin["url"], pin) for pin in computer.values()]
    version = pins["photocraft"]["version"]
    return out + [(f"{PHOTOCRAFT}/download/v{version}/{name}", pin) for name, pin in pins["photocraft"]["files"].items()]


def main() -> int:
    pins = json.loads(PINS.read_text(encoding="utf-8"))
    known = {unquote(url): digest for url, digest in publishers(pins).items()}
    starter = STARTER.read_text(encoding="ascii")
    bad = 0
    for url, pin in ours(pins):
        wrong = []
        if known.get(unquote(url)) != pin["sha256"]:
            wrong.append(f"its publisher lists {known.get(unquote(url)) or 'no such file'}")
        size = size_of(url)
        if size != pin["size"]:
            wrong.append(f"it has {size} bytes")
        if "windows" in url and "photocraft" not in url and pin["sha256"] not in starter:
            wrong.append("the starter has another one")
        bad += bool(wrong)
        print("BAD" if wrong else "ok ", url.rsplit("/", 1)[1], size, *wrong)
    print("problems:", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
