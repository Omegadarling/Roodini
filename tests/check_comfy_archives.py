# SPDX-License-Identifier: Apache-2.0
"""Check by hand (not a unit test) of what models/comfy_setup.json pins.

    python tests/check_comfy_archives.py                      every pinned address answers with its pinned size, and the
                                                              SHA-256 is the one its publisher lists (nothing is downloaded)
    python tests/check_comfy_archives.py ARCHIVE.7z ...       what a downloaded archive holds: the number of its files and
                                                              their size, for ``files`` and ``unpacked_bytes``
    python tests/check_comfy_archives.py ADD-ON.zip ...       the sum over an add-on's own files, for ``files_sha256``; the
                                                              zip is https://github.com/<owner>/<add-on>/archive/<commit>.zip
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "gimp-roodini"))
from roodini.comfy_setup import BUILDS, SetupManifest, contents_sha256, load_manifest, system_tar  # noqa: E402

AGENT = {"User-Agent": "archive check"}


def head(url: str) -> tuple[int | None, int | None]:
    """HEAD ``url`` (following redirects); ``(status, Content-Length)``."""
    try:
        with urlopen(Request(url, headers=AGENT, method="HEAD"), timeout=60) as r:
            length = r.headers.get("Content-Length")
            return r.status, int(length) if length else None
    except HTTPError as e:
        return e.code, None
    except URLError:
        return None, None


def page(url: str) -> dict:
    try:
        with urlopen(Request(url, headers=AGENT), timeout=60) as r:
            return json.loads(r.read(4_000_000))
    except (URLError, ValueError):
        return {}


def listed_sha256(url: str, pip: tuple[str, ...]) -> str:
    """The SHA-256 the publisher itself lists for the file at ``url``: GitHub for a release, PyPI for a wheel. "" for none."""
    name = url.rsplit("/", 1)[-1]
    if url.startswith("https://github.com/"):
        owner, repo, _releases, _download, tag = url.removeprefix("https://github.com/").split("/")[:5]
        assets = page(f"https://api.github.com/repos/{owner}/{repo}/releases/tags/{tag}").get("assets", [])
        return next((str(a.get("digest") or "").removeprefix("sha256:") for a in assets if a.get("name") == name), "")
    for package, _, version in (one.partition("==") for one in pip):
        files = page(f"https://pypi.org/pypi/{package}/{version}/json").get("urls", [])
        found = next((f["digests"]["sha256"] for f in files if f.get("url") == url), "")
        if found:
            return found
    return ""


def pinned(m: SetupManifest) -> list[tuple[str, str, int, str]]:
    """(label, address, size, SHA-256) of everything the setup can fetch by size and sum. "cpu" takes the nvidia archive."""
    builds = [(build, m.for_build(build)) for build in BUILDS if build != "cpu"]
    out = [(build, one.archive_url, one.archive_size, one.archive_sha256) for build, one in builds]
    more = (*((m.unpacker,) if m.unpacker else ()), *m.wheels)
    return out + [(one.name.split("-")[0], one.url, one.size, one.sha256) for one in more]


def check_addresses(m: SetupManifest) -> int:
    bad = 0
    for label, url, want, sha in pinned(m):
        status, size = head(url)
        listed = listed_sha256(url, m.pip)
        ok = status == 200 and size == want and listed == sha
        bad += not ok
        print(f"{'ok ' if ok else 'BAD'} {label:24s} {status} size={size} (pinned {want}) sha256 "
              f"{'as listed' if listed == sha else f'listed as {listed or None}, pinned {sha}'} {url}")
    for node in m.nodes:
        status, _size = head(f"{node.repo}/archive/{node.commit}.zip")
        bad += status != 200
        print(f"{'ok ' if status == 200 else 'BAD'} {node.folder:24s} {status} commit {node.commit}")
        if not node.files_sha256:
            print(f"open: files_sha256 of {node.folder} is not pinned yet")
    print("problems:", bad)
    return 1 if bad else 0


def count(archive: Path) -> tuple[int, int]:
    """(files, bytes) in a downloaded archive, as Windows' own tar.exe lists them; folders do not count."""
    listing = subprocess.run([system_tar() or "tar", "-tvf", archive.name], cwd=archive.parent, capture_output=True, check=True)
    rows = [line.split(None, 8) for line in (listing.stdout + listing.stderr).decode("utf-8", "replace").splitlines()]
    files = [row for row in rows if len(row) == 9 and row[0].startswith(("-", "l", "h"))]
    return len(files), sum(int(row[4]) for row in files)


def add_on_sum(packed: Path) -> tuple[str, str]:
    """(commit, sum over the files) of an add-on as GitHub packs it."""
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(packed) as z:
        z.extractall(tmp)
        top = next(Path(tmp).iterdir())
        return z.comment.decode("ascii", "replace"), contents_sha256(top)


def look_into(m: SetupManifest, path: Path) -> int:
    if path.suffix.lower() == ".zip":
        commit, total = add_on_sum(path)
        node = next((n for n in m.nodes if n.commit == commit), None)
        print(f"{path.name}: commit {commit} ({node.folder if node else 'not a pinned one'}), \"files_sha256\": \"{total}\"")
        return 0 if node and node.files_sha256 in ("", total) else 1
    total = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            total.update(block)
    build = next((b for b in BUILDS if m.for_build(b).archive_sha256 == total.hexdigest()), "")
    files, size = count(path)
    print(f"{path.name}: {build or 'NOT a pinned archive'}, \"files\": {files}, \"unpacked_bytes\": {size} (add a reserve)")
    return 0 if build else 1


def main(paths: list[str]) -> int:
    m = load_manifest(Path(__file__).resolve().parent.parent / "models" / "comfy_setup.json")
    if paths:
        return max(look_into(m, Path(path).resolve()) for path in paths)
    return check_addresses(m)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
