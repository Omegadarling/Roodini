# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""A newer Roodini in the place of this one, from Roodini's own window. The card "Update" (canvas_update.py) and the page in
the browser ask ``Updates`` here, which has no window of its own.

look    Once a day: which release is the newest? GitHub's forward from releases/latest names it, and that release's list of
        checksums names its file. Nothing is sent but the question.
get     The small zip is loaded beside the program, its SHA-256 compared with that list, unpacked, and loaded once by the
        Python that runs this. Until here nothing of the installed version is touched.
leave   This Roodini ends. A helper, the new version's own code (``main``), waits for that, puts the new version in its place
        (install.put_in_place, or versions.switch_to where several versions are kept), loads it once to see that all of it is
        there, and opens it. PhotoCraft stays open: the new Roodini joins it, and is told never to open another one
        (__main__.JOIN). The helper stays until the new one has been up for a while, for a program that ends without a word cannot
        say so itself: it is opened once more then, and after that the version before comes back (``watch_over``).

The installed version is never a mixture: whole folders change places, or nothing does. Whatever goes wrong, the version that
was there stays or comes back and says why, also when the new one does not come up at its first start (``Updates.undo``) or its
first ones end without a word (``begins``). It is kept, too, for "Go back" in Help and shortcuts. What the person wants, to be
asked, to have it done when PhotoCraft closes, or to hear nothing, is theirs to choose (``choose``). A copy that this installer did
not put in its place (a checkout, a package of the system) is never changed, and asks nobody.

One half of an update is always the old version's, and no release can repair that any more. So whatever 0.55.0 and a newer version
have in common stays as it is: the name and the inside of the zip (``unpack``), ``loads``, what ``main`` understands, the names of
the folders, the locks and the list of files (``CONTENTS``), and what the helper writes down for the old one
(``install.UPDATED``). So do the line that names the version (``install.installed_version``), what starts an installed copy
(``versions.LAUNCHER``), and what the two leave each other in the profile (``NOTES``, canvas_update.DRAFTS). And the Python stays:
a new version has to run on the one that the first installation brought. test_updates.py has all of that written out."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import signal
import ssl
import stat
import subprocess
import sys
import threading
import time
import traceback
import zipfile
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urljoin, urlsplit

from roodini import downloads
from roodini.shared_files import held, hold, read_json, write_json
from roodini.supervisor import pid_alive

from . import __version__, brand, install, own_engine, places, starting, versions
from . import photocraft_files as pf

RELEASES = "https://github.com/Omegadarling/Roodini"
TAG = re.compile(r"(https?://[^/]+/[^/]+/[^/]+)/releases/tag/(photocraft-v(\d+\.\d+\.\d+))")
NOTES = "updates.json"  # in the profile: what the person chose, what they were told, and the last look
# In install.UPDATED, beside the program, because one profile may serve several computers: how the last update went, the version
# that the person went back from, the newest that has run here, and whether the toolbars were there before the last update.
HERE = ("last", "left", "ran", "bars")
LOG = "update.log"  # in the profile: what the helper wrote
HELPS = places.HELPER_LOCK  # beside it: held by the helper from its first moment on
LEAVING = places.UPDATE_LOCK  # beside it: held by the Roodini that ends for an update until it is gone, then by the helper
FOLDER = install.UPDATE  # beside app/: what is loaded, and the version before this one
PREVIOUS, BEFORE, BROKEN = "previous", "before", "broken"  # in there: kept for going back; while they change places; for a moment
HELPER = "helper"  # in there: a copy of this version, for the way back
READY = "ready.txt"  # in an unpacked version that this Python can load: the SHA-256 of its zip
CONTENTS = "contents.json"  # beside it: the SHA-256 of each file, as they were in the zip
EVERY = 20 * 3600.0  # seconds between two looks, so that it is one each day for whoever opens PhotoCraft at the same time
SURE = 600.0  # seconds for which the answer to a look is good enough to load what it names
LONG = 7 * 86400.0  # seconds after which a version that was to come by itself, and has not, is told of like any other
FIRST = 20.0  # seconds after the start: PhotoCraft and the toolbars come first
LARGEST = 400 * 1024 * 1024  # bytes of an unpacked release (today's has 12 MB): nothing that calls itself one fills a drive
NEEDED = ("roodini_photocraft/__init__.py", "roodini_photocraft/updates.py")
MAC_OPEN = "/usr/bin/open"
LOOK, LOOKS = 0.25, 1200  # the helper looks every quarter of a second whether the new version stays, for five minutes at most
OPEN_LATER = 1.0, 3.0, 10.0  # seconds until it is tried again to open it: memory can be short for a moment
# Not taken out of a zip: the starter of the download, which loads programs, so that a virus scanner may well take it away and leave
# a version that is never whole; and whatever a later zip may call like the two notes in here.
LEFT_OUT = ("Install Roodini for PhotoCraft.cmd", CONTENTS, READY)

NOT_ASKED = "GitHub did not answer. Check the internet connection, then try again."
NO_RELEASE = "GitHub does not say which version is the newest. Try again later."
NOT_LOADED = "The new version could not be downloaded: {why}"
DOES_NOT_START = "The new version does not start on this computer: {why}"
NOT_WHOLE = "A file of the new version is missing. Perhaps a virus scanner took it away."
IN_USE = "Another program holds Roodini's files. Start the computer anew, then try again."
SLOW = "It took longer than three minutes to try it on this computer."
ENDED, ENDED_TRIALS = "the system ended it", 4  # times it is tried then (``starts``)
NO_HELPER = "The program that puts it in place did not start ({why})."
NOT_UP = "The new version closed again while it was starting: {why}"
TWICE = "it did so twice, and gave no reason."
NOT_BACK = ("The new version of Roodini does not start on this computer, and the one before it could not be brought back.\n\n{why}"
            "\n\nOpen Roodini once more: it tries again to bring back the version you had. If that does not help, install Roodini again from "
            "github.com/Omegadarling/Roodini. Your settings stay.")
NOT_CLOSED = "Roodini did not close, so nothing was changed."
NOT_OPENED = "Roodini could not open again by itself ({why}).\n\nPhotoCraft and your pictures are as they were. Open Roodini the way you always do."
SHUTS_DOWN = "Windows was shutting down, so the update waits for the next time."
OPENED_AGAIN = "Roodini was opened again meanwhile, so nothing was changed."
LATER = (NOT_CLOSED, SHUTS_DOWN, OPENED_AGAIN, IN_USE, SLOW)  # nothing is wrong with the new version
CLOSES = "Roodini closes for its update. Try again in a few seconds."
ANOTHER = "Another update of Roodini is at work. Try again in a minute."
JOB_FIRST = "Wait until the current job is finished, then try again."
ENGINE_FIRST = "ComfyUI is still at work. Wait until it has finished, then try again."
RESULTS_FIRST = "Keep or discard the results first, then try again."
SAVE_FIRST = "Wait until your picture is saved, then try again."
WAITS_FIRST = "Something still waits for its part of the AI. Let it finish, or press Stop waiting."
# This Python's own folder is not looked at first, and neither is the current one: a json.py that lies there would run.
_FROM = "import sys; sys.path[:] = [p for p in sys.path if p]; sys.path.insert(0, sys.argv.pop(1)); "
_HELPER = _FROM + "from roodini_photocraft.updates import main; raise SystemExit(main(sys.argv[1:]))"
_TRY = _FROM + "from roodini_photocraft.updates import loads; loads()"


# where it is installed ------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Place:
    """The installed copy that can be replaced: ``app``, the folder with what starts it. ``layout``: several versions are kept
    in there side by side (versions.py); None: one lies straight in it."""

    app: Path
    layout: versions.Layout | None = None

    @property
    def home(self) -> Path:
        return self.app.parent

    @property
    def folder(self) -> Path:
        return self.home / FOLDER


def place(runtime: Path | None = None) -> Place | None:
    """Where the Roodini in ``runtime`` (by default the one that runs) is installed, None when nobody installed it there."""
    runtime = Path(__file__).resolve().parents[1] if runtime is None else Path(runtime)
    layout = versions.layout(runtime)
    if layout is not None:
        return Place(layout.app, layout)
    app = install.installed_app()
    return Place(app) if _is(runtime, app) and not (app / versions.VERSIONS).exists() else None


def _is(a: Path, b: Path) -> bool:
    """One folder, whatever way leads to it."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def newer(version: str, than: str = __version__) -> bool:
    return versions.version_key(version) > versions.version_key(than)


# the newest release ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Newest:
    version: str
    file: str
    url: str
    sha256: str


class NoRelease(OSError):
    """GitHub answered, and there is no release to be found in it."""


class NotAsked(OSError):
    """Nobody can say now which version is the newest. The words are for the person."""


def _site() -> str:
    return (brand.env("RELEASES") or RELEASES).rstrip("/")


def _asked(url: str, quick: bool = False, **how: Any) -> tuple[int, Any, bytes]:
    """An answer of GitHub's. Where the straight way does not lead there, it is asked again on each one that a patient download
    would find: past a company's certificate, through the proxy that only Windows can name, or with a root certificate that
    Windows fetches when it needs it (the files lie on another host than GitHub's pages, and that one hangs on another root).
    ``quick``: it is asked once, for a few seconds."""
    if quick:
        return pf._ask(url, timeout=8.0, **how)
    for _ in range(4):
        try:
            return pf._ask(url, **how)
        except OSError as err:
            if not _another_way(url, err):
                raise
    return pf._ask(url, **how)


def _another_way(url: str, err: OSError) -> bool:
    """Whether to ask once more after ``err``. Windows takes up to 40 seconds to say so, and mostly one or two."""
    way, cert = downloads._Way.to(url), downloads._cause(err, ssl.SSLCertVerificationError)
    if cert is not None and way.less_strict():
        return True
    before = way.proxy
    way.ask(cert)
    end = time.monotonic() + 45.0
    while way._answer is not None and time.monotonic() < end:
        if way.news():
            return True
        time.sleep(0.25)
    return way.proxy != before  # a download that ran beside this has heard the answer


def newest(quick: bool = False) -> tuple[Newest, str]:
    """The newest release, and the address of its files as they are in the repository. OSError when nobody could be asked,
    ``NoRelease`` when the answer names none (one that is just being published has no list of checksums yet). GitHub forwards
    from a repository's old name to its new one."""
    address = f"{_site()}/releases/latest"
    here, target, tag = urlsplit(address)[:2], "", None
    for _ in range(5):
        status, headers, _body = _asked(address, quick, follow=False)
        target = urljoin(address, str((headers.get("Location") if headers else "") or ""))
        if status not in (301, 302, 303, 307, 308) or urlsplit(target)[:2] != here:
            break
        tag = TAG.fullmatch(target.rstrip("/"))
        if tag is not None:
            break
        address = target
    if tag is None:
        raise NoRelease(f"no release of Roodini for PhotoCraft was named ({status}, {target})")
    site, name, version = tag.groups()
    file = f"roodini-photocraft-{version}.zip"
    status, _headers, body = _asked(f"{site}/releases/download/{name}/SHA256SUMS.txt", quick)
    listed = re.search(rf"^([0-9A-Fa-f]{{64}}) [ *]{re.escape(file)}\s*$", body.decode("ascii", "replace"), re.M)
    if status != 200 or listed is None:
        raise NoRelease(f"release {name} has no checksum for {file} ({status})")
    return Newest(version, file, f"{site}/releases/download/{name}/{file}", listed[1].lower()), f"{site}/raw/{name}"


def _news(files: str, version: str, quick: bool = False) -> list[str]:
    """What is new since this version, as the newest one's own changelog says it. Nothing when it cannot be read: the card
    then does without."""
    try:
        status, _headers, body = _asked(f"{files}/photocraft/CHANGELOG.md", quick)
        return versions.news(body.decode("utf-8", "replace"), version, __version__) if status == 200 else []
    except OSError:
        return []


# loading it -----------------------------------------------------------------------------------------------------------


def unpack(archive: Path, folder: Path, version: str) -> Path:
    """The release in ``archive`` as a folder in ``folder``, whole or not at all. OSError when it is not that version."""
    name = f"roodini-photocraft-{version}"
    fresh, to = folder / name, folder / f"{name}.new"
    for left in (to, fresh):
        if left.exists():
            own_engine.remove_tree(left)
    try:
        with zipfile.ZipFile(archive) as pack:
            members = pack.infolist()
            if sum(member.file_size for member in members) > LARGEST:
                raise OSError(f"{archive.name} is far too large")
            for member in members:
                path = PurePosixPath(member.filename)
                if path.is_absolute() or ".." in path.parts or path.parts[0] != name or re.search(r'[\\:*?"<>|\0]', member.filename):
                    raise OSError(f"{archive.name} holds a file that may not be there: {member.filename!r}")
                if stat.S_ISLNK(member.external_attr >> 16):
                    raise OSError(f"{archive.name} holds a link: {member.filename!r}")
            members = [member for member in members if member.filename.partition("/")[2] not in LEFT_OUT]
            pack.extractall(to, members)
            contents = {member.filename.partition("/")[2]: _sha256(pack.read(member)) for member in members if not member.is_dir()}
            for member in members:  # zipfile forgets that a script may be started
                if os.name != "nt" and (member.external_attr >> 16) & 0o111 and not member.is_dir():
                    (to / member.filename).chmod(0o755)
        root = to / name
        missing = [file for file in NEEDED if not (root / file).is_file()]
        if missing or install.installed_version(root) != version:
            raise OSError(f"{archive.name} is not Roodini {version}")
        write_json(root / CONTENTS, contents)
        pf._rename(root, fresh)  # patiently, for a virus scanner looks at new files
    except (zipfile.BadZipFile, RuntimeError, ValueError, IndexError) as err:
        raise OSError(f"{archive.name} could not be unpacked: {err}") from err
    finally:
        shutil.rmtree(to, ignore_errors=True)
    return fresh


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def whole(folder: Path) -> bool:
    """Every file of the version that ``unpack`` put into ``folder`` is as it was in the zip."""
    contents = read_json(folder / CONTENTS)
    try:
        return bool(contents) and all(_sha256((folder / name).read_bytes()) == digest for name, digest in contents.items())
    except OSError:
        return False


def loads() -> None:
    """The version before this one runs this with its own Python, to see whether that can load this version: everything a start
    needs sooner or later. Without Tk Roodini opens in the browser, so the toolbars are only tried with it."""
    import importlib.util

    import PIL._imaging  # noqa: F401

    import roodini.app
    import roodini.supervisor  # noqa: F401

    from . import __main__, service, web  # noqa: F401

    if importlib.util.find_spec("_tkinter") is not None:
        from . import bar  # noqa: F401
    print(__version__)


def starts(folder: Path, version: str) -> str:
    """"" when the version in ``folder`` can be loaded by the Python that runs this, else what that Python said.
    macOS ends what still belongs to an app about 1.1 s after that has quit (loginwindow, SIGTERM). The Roodini before has just quit
    then, and this trial was ended with it: that says nothing of the new version, so it is tried again."""
    for _turn in range(ENDED_TRIALS if sys.platform == "darwin" else 1):
        said = _starts(folder, version)
        if said != ENDED:
            break
        time.sleep(1.0)
    return said


def _starts(folder: Path, version: str) -> str:
    python = Path(sys.executable)
    with_words = python.with_name("python.exe") if python.name.lower() == "pythonw.exe" else python
    try:
        done = subprocess.run([str(with_words if with_words.is_file() else python), "-B", "-c", _TRY, str(folder)], cwd=folder.parent,
                              capture_output=True, stdin=subprocess.DEVNULL, timeout=180, creationflags=install.NO_WINDOW)
    except subprocess.TimeoutExpired:
        return SLOW
    except (OSError, subprocess.SubprocessError) as err:
        return str(err)
    said = done.stdout.decode("utf-8", "replace").split()
    if done.returncode == -signal.SIGTERM:
        return ENDED
    if done.returncode == 0 and said[-1:] == [version]:
        return ""
    return (done.stderr.decode("utf-8", "replace").strip().splitlines() or [f"it ended with {done.returncode}"])[-1]


def _words(err: BaseException) -> str:
    """What went wrong, for the person. shutil gathers a list of its own, of which the first is enough."""
    if isinstance(err, shutil.Error) and err.args and isinstance(err.args[0], list) and err.args[0]:
        return str(err.args[0][0][-1])
    return str(err) or repr(err)


def not_now(service: Any) -> str:
    """Why Roodini cannot close for its update at this moment, or "": nothing the person waits for, or has not decided on, may
    go with it."""
    st = service.state.snapshot()
    if service.layers or st.get("held"):
        return RESULTS_FIRST
    if service.busy() or st.get("state") == "running":
        return JOB_FIRST
    saves = getattr(service, "saves", None)  # Save a picture's cards (canvas_save.build)
    if isinstance(saves, list) and any(save.goes_on for save in saves):
        return SAVE_FIRST
    has_work = getattr(service, "engine_has_work", None)
    return ENGINE_FIRST if has_work is not None and has_work() is True else ""


# what the card and the page ask ---------------------------------------------------------------------------------------


class Updates:
    """Whether there is a newer Roodini, how far loading it is, and the way to it. One for each running Roodini. Whatever
    takes time runs on a thread of its own; ``state`` only tells."""

    def __init__(self, profile: Path, where: Place | None = None) -> None:
        self.profile = Path(profile)
        self.where = where
        self.lock = threading.RLock()
        self.notes = read_json(self.profile / NOTES)
        if where is not None:
            self.notes |= read_json(where.home / install.UPDATED)
        self.phase = ""  # looking, loading, trying, ready; "" while nothing goes on
        self.done = self.size = 0
        self.waits = ""  # what the download waits for, in words
        self.why = ""  # why the last thing the person asked for did not work
        self.current = False  # a look in this run found nothing newer
        self.leaving = ""  # "update" or "back": this Roodini ends for it (__main__)
        self._goes: Newest | None = None  # what is put in place when it has ended
        self._undone = ""  # why this version, which an update has just put here, goes again
        self._clicked = False  # and the person has just opened it, and waits for one
        self._looked: float | None = None  # when this run has last asked GitHub
        self._tired = False  # this computer was too slow to try the new version: not again by itself in this run
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._held: Any = None
        if where is not None:
            self._mend()
            if self.newest is not None and self._is_ready(self.newest):
                self.phase = "ready"

    def _mend(self) -> None:
        """The computer went off while the helper was at work: the version before still lies where it waits meanwhile."""
        before = self.where.folder / BEFORE
        if self.where.layout is None and before.is_dir():
            lock = hold(self.profile / LEAVING, 0.0)
            if lock is not None:
                version = install.installed_version(before)
                if version and newer(__version__, version):
                    _keep(before, self.where.folder / PREVIOUS)
                shutil.rmtree(before, ignore_errors=True)
                lock.close()

    # what is known --------------------------------------------------------------------------------

    @property
    def newest(self) -> Newest | None:
        """The newer version there is, None for none. The notes lie among the settings, where others may write too: what they name
        has to be a file of Roodini's own releases."""
        try:
            found = Newest(**self.notes["newest"])
            own = (re.fullmatch(r"\d+\.\d+\.\d+", found.version) and found.file == f"roodini-photocraft-{found.version}.zip"
                   and urlsplit(found.url)[:2] == urlsplit(_site())[:2])
            return found if own and newer(found.version) else None
        except (KeyError, TypeError, ValueError, AttributeError):
            return None

    @property
    def looks(self) -> bool:
        return self.notes.get("look") is not False

    @property
    def by_itself(self) -> bool:
        """It is put in place without a question, when PhotoCraft closes."""
        return self.looks and self.notes.get("auto") is True

    def _wanted(self, version: str) -> bool:
        """It is offered, or put in place, without being asked for. Not one that the person went back from, or that did not work
        here. Nor one no newer than what has been here before: then somebody installed an earlier version by hand, and wants that."""
        last = self.notes.get("last") or {}
        came = last.get("to") if last.get("ok") is True and not last.get("begun") else None
        return version != self.notes.get("left") and all(newer(version, str(v or "0.0.0")) for v in (self.notes.get("ran"), came))

    @property
    def tells(self) -> str:
        """The version that the person has not been told of yet, "" for none."""
        found = self.newest
        silent = found is None or self.where is None or not self.looks or (self.by_itself and not self._waits_long())
        return "" if silent or found.version == self.notes.get("told") or not self._wanted(found.version) else found.version

    def _waits_long(self) -> bool:
        """It was to come by itself, and could not for a week: PhotoCraft is always open when the computer is switched off, for
        example, or something else is still at work whenever it closes."""
        since = self.notes.get("since")
        return isinstance(since, (int, float)) and not 0 <= time.time() - since < LONG

    def seen(self) -> None:
        """The card shows it: it does not open by itself for that any more."""
        if self.tells:
            self.told(self.tells)
        if self.has_failed():
            self.failure_told()

    def told(self, version: str) -> None:
        self._note(told=version)

    def has_failed(self) -> bool:
        """The last update did not work, and nobody has said so yet."""
        last = self.notes.get("last") or {}
        return last.get("ok") is False and last.get("from") == __version__ and not last.get("told")

    def failure_told(self) -> None:
        self._note(last={**(self.notes.get("last") or {}), "told": True})

    @property
    def first_run(self) -> bool:
        """An update, or going back, has put this version here, and it has not been up since."""
        last = self.notes.get("last") or {}
        return last.get("ok") is True and last.get("to") == __version__ and not last.get("ran")

    def undone(self, since: float) -> bool:
        """An update has put this version here, and after ``since`` the one before it came back."""
        last = self.notes.get("last") or {}
        at = last.get("at") if isinstance(last.get("at"), (int, float)) else 0.0
        return last.get("what") == "update" and last.get("to") == __version__ and last.get("ok") is False and since <= at <= time.time()

    def begins(self) -> bool:
        """A start begins. True when it is a first run and two before it have ended without a word: they crashed, or hung until
        somebody ended them. Nothing of that can be caught, so it is counted."""
        if not self.first_run:
            return False
        last = self.notes["last"]
        tries = last.get("tries") if isinstance(last.get("tries"), int) else 0
        self._note(last={**last, "tries": tries + 1})
        return tries >= 2

    def ends(self) -> None:
        """It ended in good order before anything came up: the person did not want it, or there is no PhotoCraft."""
        if self.first_run:
            self._note(last={**self.notes["last"], "tries": 0})

    def is_up(self) -> None:
        """This version has started and stayed: from now on whatever goes wrong is no matter of the update."""
        with self.lock:  # as they are by now: whoever has undone the update meanwhile is right
            self.notes |= read_json(self.where.home / install.UPDATED) if self.where is not None else {}
        change: dict[str, Any] = {"last": {**self.notes["last"], "ran": True}} if self.first_run else {}
        if newer(__version__, str(self.notes.get("ran") or "0.0.0")):
            change["ran"] = __version__
        if change:
            self._note(**change)

    def state(self) -> dict[str, Any]:
        with self.lock:
            found = self.newest
            return {
                "version": __version__, "can": self.where is not None, "newest": found.version if found else "",
                "news": list(self.notes.get("news") or []) if found else [], "phase": self.phase, "done": self.done,
                "size": self.size, "waits": self.waits, "why": self.why, "look": self.looks, "auto": self.by_itself,
                "current": self.current and found is None, "previous": self.previous(), "last": self.notes.get("last") or {},
                "atEnd": self.phase == "ready" and self.by_itself and found is not None and self._wanted(found.version),
            }

    def _fresh(self, found: Newest) -> Path:
        return self.where.folder / found.file.removesuffix(".zip")

    def _is_ready(self, found: Newest) -> bool:
        return install._read(self._fresh(found) / READY).strip() == found.sha256

    def _note(self, **change: Any) -> None:
        with self.lock:
            self.notes.update(change)
            files = {False: self.profile / NOTES, True: self.where and self.where.home / install.UPDATED}
            for here in {key in HERE for key in change}:
                if files[here] is not None:
                    try:
                        write_json(files[here], {key: value for key, value in self.notes.items() if (key in HERE) is here})
                    except OSError as err:  # it still holds until Roodini closes
                        print(f"{files[here].name}:", err)

    def choose(self, look: bool | None = None, auto: bool | None = None) -> None:
        """What the person wants: to be told of new versions, and to have them put in place when PhotoCraft closes."""
        change: dict[str, Any] = {key: bool(value) for key, value in (("look", look), ("auto", auto)) if value is not None}
        if change.get("auto"):
            change |= {"look": True, "since": time.time(), "told": None}  # it comes by itself now, and is told of if it does not
        elif change.get("look") is False:
            change["auto"] = False  # who does not look finds nothing, also when they look again one day
        if change.get("auto") is False and self.by_itself and self.newest is not None:
            change["told"] = self.newest.version  # they are where it is shown
        self._note(**change)
        if self.by_itself and self.newest is not None and self.phase == "":
            self.get()

    # what takes time ------------------------------------------------------------------------------

    def _do(self, phase: str, work: Callable[[], None]) -> bool:
        """``work`` on a thread of its own. False: something is under way."""
        with self.lock:
            if self.where is None or self.leaving or (self._thread is not None and self._thread.is_alive()):
                return False
            self.phase, self.why, self.waits = phase, "", ""
            self._stop.clear()
            self._thread = threading.Thread(target=work, name="Roodini update", daemon=True)
            self._thread.start()
            return True

    def _rest(self, why: str = "") -> None:
        with self.lock:
            found = self.newest
            self.why, self.waits = why, ""
            self.phase = "ready" if found is not None and self._is_ready(found) else ""

    def look(self) -> bool:
        """"Look for a new version" was pressed."""
        def work() -> None:
            try:
                self._look()
                self._rest()
            except OSError as err:
                print("updates:", err)
                self._rest(NO_RELEASE if isinstance(err, NoRelease) else NOT_ASKED)

        return self._do("looking", work)

    def _look(self, quick: bool = False) -> None:
        found, files = newest(quick)
        self._looked = time.monotonic()
        is_new = newer(found.version)
        news = _news(files, found.version, quick) if is_new else []
        with self.lock:
            since = self.notes.get("since") if is_new and self.newest is not None else None  # since when there has been a newer one
            self.current = not is_new
            self._note(looked=time.time(), by=__version__, newest=asdict(found) if is_new else None, news=news, since=since or time.time())
            if self.phase == "ready" and not (is_new and self._is_ready(found)):
                self.phase = ""  # what was loaded is not the newest any more

    def is_sure(self) -> bool:
        """GitHub has just named the newest version. The last look may have been yesterday, and what it found withdrawn since, or
        followed by another one: then ``get`` asks once more, also for a version that is loaded already."""
        return self._looked is not None and time.monotonic() - self._looked <= SURE

    def _sure(self) -> Newest | None:
        """The newer version there is, as GitHub says it now. One that lies here, loaded and tried, does without an answer."""
        if not self.is_sure():
            ready = self.newest is not None and self._is_ready(self.newest)
            try:
                self._look(quick=ready)
            except OSError as err:
                print("updates:", err)
                if not ready:
                    raise NotAsked(NO_RELEASE if isinstance(err, NoRelease) else NOT_ASKED) from err
        return self.newest

    def get(self, then: Callable[[], None] | None = None) -> bool:
        """Load the newer version and try it. ``then`` is called on this thread once it is ready."""
        if self.newest is None:
            return False

        def work() -> None:
            why, found = "", None
            if (self.notes.get("last") or {}).get("ok") is False:
                self._note(last={})  # what went wrong before is no news any more
            try:
                found = self._sure()
                if found is not None and not self._is_ready(found):
                    self._load(found)
            except downloads.DownloadError as err:
                why = "" if err.code == "cancelled" else NOT_LOADED.format(why=err)
            except (NotAsked, TimeoutError) as err:
                why, self._tired = str(err), self._tired or str(err) == SLOW
            except OSError as err:
                why = NOT_LOADED.format(why=_words(err))
            except RuntimeError as err:  # as after an update that did not work: said once, and not tried again by itself
                self._note(left=found.version, last={"what": "update", "from": __version__, "to": found.version, "ok": False,
                                                     "why": DOES_NOT_START.format(why=err), "at": time.time()})
                print("updates:", err)
            if why:
                print("updates:", why)
            self._rest(why)
            if self.phase == "ready" and then is not None and not self._stop.is_set():
                then()

        return self._do("loading", work)

    def _load(self, found: Newest) -> None:
        folder = self.where.folder
        folder.mkdir(parents=True, exist_ok=True)
        for left in folder.glob("roodini-photocraft-*"):  # of an older version, or cut off
            if left.is_dir():
                own_engine.remove_tree(left)
            elif not left.name.startswith(found.file):
                left.unlink(missing_ok=True)

        def progress(done: int, total: int | None, _speed: float) -> None:
            self.done, self.size, self.waits = done, total or 0, ""

        def waiting(why: str = "", **_more: Any) -> None:
            self.waits = downloads.WAITS_FOR.get(why, "It waits") if why else ""

        archive = folder / found.file
        downloads.patient(found.url, archive, None, found.sha256, progress=progress, waiting=waiting, cancel=self._stop.is_set)
        self.phase = "trying"
        fresh = unpack(archive, folder, found.version)
        why = starts(fresh, found.version)
        if why:
            shutil.rmtree(fresh, ignore_errors=True)
            raise TimeoutError(SLOW) if why == SLOW else RuntimeError(why)
        archive.unlink(missing_ok=True)
        (fresh / READY).write_text(found.sha256, encoding="utf-8")

    def stop(self) -> None:
        """Stop loading. What is here is kept for the next time."""
        self._stop.set()

    def watch(self) -> None:
        """Roodini is up. Look now and then while it is open. A new version is loaded at once where the person wants that."""
        if self.where is None:
            return

        def look_now_and_then() -> None:
            time.sleep(FIRST)
            self.is_up()
            while not self.leaving and not brand.env("NO_UPDATES"):
                looked = self.notes.get("looked")
                looked = looked if isinstance(looked, (int, float)) and looked <= time.time() else 0.0
                if self.notes.get("by") != __version__:
                    looked = 0.0  # another computer with these settings has looked, and to its version nothing was newer
                if self.looks and time.time() - looked >= EVERY:
                    try:
                        self._look()
                    except OSError as err:  # no internet, for example. Nobody asked, so nobody hears of it
                        print("updates:", err)
                wanted = self.newest
                if self.by_itself and wanted is not None and self._wanted(wanted.version) and self.phase == "" and not self._tired:
                    self.get()
                time.sleep(3600.0)

        threading.Thread(target=look_now_and_then, name="Roodini updates", daemon=True).start()

    # the way to it --------------------------------------------------------------------------------

    def leave(self) -> bool:
        """The new version is ready, and this Roodini ends for it now (__main__ asks ``leaving``). False: ``get`` it first."""
        with self.lock:
            self._goes = self._loaded()
            if self._goes is None or not self._alone():
                return False
            self.leaving = "update"
            return True

    def _alone(self) -> bool:
        """From now on whoever opens Roodini waits until the update is done (__main__.wait_for_turn). The system lets go of this
        when this process has ended, however that is; then the helper has it."""
        if self._held is None or self._held.closed:
            self._held = hold(self.profile / LEAVING, 0.5)
        if self._held is None:
            self.why = ANOTHER
        return self._held is not None

    def _loaded(self) -> Newest | None:
        """The newest version, when it lies here, loaded, tried and whole. Somebody may have tidied it away since."""
        found = self.newest
        if self.where is None or self.phase != "ready" or found is None:
            return None
        fresh = self._fresh(found)
        if self._is_ready(found) and whole(fresh):
            return found
        self.phase, self.why = "", NOT_WHOLE
        (fresh / READY).unlink(missing_ok=True)  # it is loaded once more
        return None

    def at_the_end(self) -> str:
        """What there is to do when this Roodini has ended: "update", "back" or ""."""
        with self.lock:
            if not self.leaving and self.by_itself and self.newest is not None and self._wanted(self.newest.version):
                self._goes = self._loaded()
                return "update" if self._goes is not None else ""
            return self.leaving

    def hand_over(self, bars: bool | None = None) -> bool:
        """The last thing this Roodini does: the helper takes over. ``bars``: whether it had its toolbars. False when the helper
        could not be started, or has nothing to do."""
        what = self.at_the_end()
        if not what or self.where is None:
            return False
        if _session_ends():
            print(SHUTS_DOWN)
            return False
        if bars is not None:
            self._note(bars=bars)
        code = self._fresh(self._goes) if what == "update" else self.where.folder / HELPER
        args = [str(Path(sys.executable)), "-B", "-c", _HELPER, str(code), what, "--app", str(self.where.app), "--old", __version__,
                "--profile", str(self.profile)]
        if self.leaving:
            args += ["--open", "always" if self._clicked else "again"]
        if self._undone:
            args += ["--why", self._undone]
        if not self._alone():
            print(ANOTHER)
            return False
        flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | install.NO_WINDOW} if sys.platform == "win32" else {
            "start_new_session": True}
        try:
            with open(self.profile / LOG, "ab") as log:
                helper = subprocess.Popen(args, cwd=self.where.home, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                          close_fds=True, **flags)
            end = time.monotonic() + 20.0  # until then this process stays, and with it its lock: nobody opens the old version meanwhile
            while helper.poll() is None and not held(self.profile / HELPS) and time.monotonic() < end:
                time.sleep(0.05)
            if not helper.poll():
                return True
            why = NO_HELPER.format(why=f"it ended with {helper.poll()}")
        except OSError as err:
            why = NO_HELPER.format(why=_words(err))
        print("the update did not begin:", why)
        self._held.close()
        if self.leaving and not self._undone:  # the toolbars are gone already: this version opens again, and says why
            to = self._goes.version if what == "update" else self.previous()
            self._note(last={"what": what, "from": __version__, "to": to, "ok": False, "why": why, "at": time.time()})
            _open(self.where.app, still=lambda: _wanted_yet(self.profile))
        return False

    # and back -------------------------------------------------------------------------------------

    def previous(self) -> str:
        """The version before this one that is kept for going back, "" for none. Where several versions lie side by side, that
        is versions.py's."""
        if self.where is None or self.where.layout is not None:
            return ""
        kept = self.where.folder / PREVIOUS
        version = install.installed_version(kept)
        return version if version and newer(__version__, version) and (kept / "roodini" / "app.py").is_file() else ""

    def go_back(self) -> bool:
        """Leave for the version before this one. Takes a second or two. OSError when the drive is full, for example."""
        if not self.previous():
            return False
        if not self._alone():
            raise OSError(ANOTHER)
        code = self.where.folder / HELPER  # this version's own code does it, and its folder has to be free for that
        shutil.rmtree(code, ignore_errors=True)
        try:
            shutil.copytree(self.where.app, code, ignore=shutil.ignore_patterns("__pycache__"))
        except OSError as err:
            self._held.close()
            raise OSError(_words(err)) from err
        with self.lock:
            self.leaving = "back"
        return True

    def undo(self, why: str, clicked: bool = True) -> bool:
        """An update has put this version here, and it does not come up: the one before it comes back, opens, and says so.
        ``clicked``: the person has just opened Roodini, and waits for it; else it opens only while PhotoCraft is still open.
        False: it has been up before, no update brought it, or nothing is kept to go back to."""
        if self.where is None or not self.first_run or self.notes["last"].get("what") != "update":
            return False
        if not self._alone():
            return True  # the helper, or another start, is at it already
        goes = False  # whether the helper is to have what this one holds
        try:
            self.notes |= read_json(self.where.home / install.UPDATED)
            if not self.first_run or held(self.profile / HELPS):
                return True  # it was done a moment ago, or somebody's helper has begun with it and waits for this one
            self._undone, self._clicked, layout = NOT_UP.format(why=why), clicked, self.where.layout
            if layout is None:
                goes = self.go_back() and self.hand_over()
                return goes
            if not layout.previous:
                return False
            versions.go_back(layout)
            self._note(last={"what": "update", "from": layout.previous, "to": __version__, "ok": False, "why": self._undone, "at": time.time()},
                       left=__version__)
            self._held.close()  # nobody waits behind a message
            open_again(self.where.app, self.profile, always=clicked)  # it waits until this one has ended (__main__.wait_for_turn)
            return True
        finally:
            if not goes:
                self._held.close()  # nobody waits for this one any more

    def left(self, version: str = __version__) -> None:
        """The person goes back from ``version`` ("": they stay after all): it is not offered again, nor put in place by itself.
        "Update" on its card still gets it."""
        self._note(left=version)


# the helper -----------------------------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    """After Roodini has ended: put the version this code belongs to in its place, or the one before it back. Nobody sees what
    is printed here; it goes to update.log."""
    parser = argparse.ArgumentParser(prog="roodini-update", description=__doc__.split("\n\n")[0])
    parser.add_argument("what", choices=("update", "back"))
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--old", required=True, help="the version that is installed")
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--open", choices=("again", "always"),
                        help="open Roodini afterwards: again, if its PhotoCraft is still open, or always")
    parser.add_argument("--why", default="", help="an update is undone, and this is the reason")
    args = parser.parse_args(argv)
    args.said = ""  # what change() ended with, in words
    for stream in (sys.stdout, sys.stderr):  # the name of somebody's folder must not end this half way
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    print(time.strftime("%Y-%m-%d %H:%M:%S"), args.what, "from", args.old, "with", __version__, flush=True)
    here = hold(args.profile / HELPS, 5.0)
    if args.open:
        starting.show("Updating Roodini…" if args.what == "update" else "Going back to the version before…",
                      "PhotoCraft and your pictures stay open. The toolbars are back in a few seconds.")
    try:
        code = starting.meanwhile(change, args)
    except Exception:  # noqa: BLE001 - whatever it was, Roodini opens again
        traceback.print_exc()
        code = 1
    finally:
        starting.close(alone=True)
        if here is not None:
            here.close()  # now a start has its turn, the one below too
    print("done" if code == 0 else f"ended with {code}", flush=True)
    left = list((args.app.parent / FOLDER).glob("*"))  # nothing that comes from now on is this helper's
    if args.why and code in (1, 2):  # the one that does not come up is still there: opened again, it would go round in a circle
        _say(NOT_BACK.format(why=args.said or f"What happened is in {args.profile / LOG}."))
    elif args.open and code != 3:
        since, is_new = time.time(), code == 0 and args.what == "update"
        begun = open_again(args.app, args.profile, always=args.open == "always", join=is_new)
        if is_new and begun is not None:
            starting.leave_the_dock()  # it shows nothing from now on
            try:
                watch_over(args.app, args.profile, begun, since)
            except Exception:  # noqa: BLE001 - it is opened, and that was the update
                traceback.print_exc()
    if code != 3 and not _others_at_work(args.profile):  # the next helper runs from there, and tidies up itself
        tidy(left)
    return code


def _say(text: str) -> None:
    from .__main__ import tell

    tell(brand.NAME, text)


def _others_at_work(profile: Path) -> bool:
    """A Roodini leaves for an update, or for the version before, or another helper is at it."""
    return held(profile / LEAVING) or held(profile / HELPS)


def change(args: argparse.Namespace) -> int:
    """What the helper ends with: 0, another version is installed now; 1 or 2, the old one still is; 3, one is open, and nothing
    was tried."""
    from .__main__ import STARTING_LOCK, running_companion

    file = args.app.parent / install.UPDATED

    def note(ok: bool, why: str = "", to: str = __version__, **more: Any) -> None:
        if args.why and not ok:
            return  # an update that could not be undone is still the last one: the next start tries to undo it again
        notes = read_json(file)
        notes["last"] = {"what": args.what, "from": args.old, "to": to, "ok": ok, "why": why, "at": time.time(), **more}
        if ok and args.why:  # for the person it is the update that did not work
            notes["last"] |= {"what": "update", "from": to, "to": args.old, "ok": False, "why": args.why}
        if args.what == "back" and ok:
            notes["left"] = args.old
        elif args.what == "update" and not ok and why not in LATER:
            notes["left"] = to  # by itself it would only fail again, every evening
        elif why in LATER and not args.open:
            notes["last"]["told"] = True  # nobody asked for it, and nobody has to hear that it waits
        write_json(file, notes)

    def ended(ok: bool, why: str = "", to: str = __version__) -> None:
        note(ok, why, to)
        args.said = why
        print(why or f"{args.old} -> {to}", flush=True)

    mine = hold(args.profile / LEAVING, 60.0)
    if mine is None:
        ended(False, NOT_CLOSED)
        return 3
    turn = hold(args.profile / STARTING_LOCK, 60.0)  # whoever opens Roodini now waits until this is done (__main__.wait_for_turn)
    try:
        if turn is None or running_companion(args.profile) is not None:
            ended(False, OPENED_AGAIN)
            return 3
        where = Place(args.app, versions.layout(args.app / versions.VERSIONS / args.old))
        if where.layout is None and not (_is(args.app, install.installed_app()) and install.installed_version(args.app) == args.old):
            ended(False, f"Roodini {args.old} is not installed in {args.app} any more.")
            return 2
        to = __version__
        try:
            if args.what == "update":
                note(True, begun=True)  # should the computer go off in the middle of it, the new one knows what it is (``first_run``)
                put_in(where)
            else:
                to = put_back(where)
        except Exception as err:  # noqa: BLE001 - the old version is there, and says it
            traceback.print_exc()
            ended(False, _words(err))
            return 1
        ended(True, to=to)
        return 0
    finally:
        for lock in (turn, mine):
            if lock is not None:
                lock.close()


def put_in(where: Place) -> None:
    """The version this code belongs to becomes the installed one. When that fails, the one that was is installed as before, and
    the error says why."""
    if _session_ends():
        raise RuntimeError(SHUTS_DOWN)
    if not whole(install.source_root()):
        raise RuntimeError(NOT_WHOLE)
    if where.layout is not None:
        live = where.app / versions.VERSIONS / __version__
        install.copy_version(live)
        why = starts(live, __version__)
        if why:
            shutil.rmtree(live, ignore_errors=True)
            raise RuntimeError(why if why == SLOW else DOES_NOT_START.format(why=why))
        versions.switch_to(where.layout, __version__)
        return
    before = where.folder / BEFORE
    own_engine.remove_tree(before)
    try:
        install.put_in_place(before)
    except PermissionError as err:
        raise _in_use(err) from err
    why = "" if install._all_there(where.app) else NOT_WHOLE
    why = why or starts(where.app, __version__)
    if why:
        broken = where.folder / BROKEN
        shutil.rmtree(broken, ignore_errors=True)
        try:
            install.trade(before, where.app, broken)
        except OSError:  # somebody works in there by now
            install.swap(before, where.app)
        raise RuntimeError(why if why in (NOT_WHOLE, SLOW) else DOES_NOT_START.format(why=why))
    _keep(before, where.folder / PREVIOUS)


def _in_use(err: PermissionError) -> Exception:
    """Windows moves no folder that somebody works in. Elsewhere this person may not write there."""
    return RuntimeError(IN_USE) if sys.platform == "win32" else err


def _session_ends() -> bool:
    """Windows shuts down or signs off: whatever is begun now is cut off at any moment."""
    if sys.platform != "win32":
        return False
    import ctypes

    return bool(ctypes.windll.user32.GetSystemMetrics(0x2000))  # SM_SHUTTINGDOWN


def put_back(where: Place) -> str:
    """The version before the installed one becomes that again. Returns which one it is. When it does not start any more, all is
    as it was, and the error says so."""
    kept, before = where.folder / PREVIOUS, where.folder / BEFORE
    version = install.installed_version(kept)
    if not version:
        raise RuntimeError("The version before this one is not there any more.")
    own_engine.remove_tree(before)
    try:
        install.trade(kept, where.app, before)
    except PermissionError as err:
        raise _in_use(err) from err
    why = starts(where.app, version)
    if why:
        try:
            install.trade(before, where.app, kept)
        except OSError:
            install.swap(before, where.app)
        raise RuntimeError(f"Roodini {version} does not start any more: {why}")
    shutil.rmtree(before, ignore_errors=True)
    return version


def _keep(folder: Path, as_: Path) -> None:
    """``folder`` under another name, in place of what has it now. It is only for going back, so a failure is no failure."""
    try:
        if as_.exists():
            own_engine.remove_tree(as_)
        pf._rename(folder, as_, 5.0)
    except OSError as err:
        print("the version before is not kept:", err)


def open_again(app: Path, profile: Path, always: bool = False, join: bool = False) -> subprocess.Popen | None:
    """Open the installed Roodini as its icon does, when its PhotoCraft is still open. Whoever closed that meanwhile did not
    want to see it again. ``always``: the person has just opened Roodini, and waits for it. ``join``: it is this very version, and
    goes into the PhotoCraft that is open, or nowhere. An earlier one may not know that word."""
    from .__main__ import JOIN, for_an_earlier_one

    if not always and not _still_open(profile):
        return None
    return _open(app, *([JOIN] if join else for_an_earlier_one(profile)), still=lambda: _wanted_yet(profile, always))


def _wanted_yet(profile: Path, always: bool = False) -> bool:
    """Nobody has opened Roodini by hand meanwhile, and its PhotoCraft is still open."""
    from .__main__ import running_companion

    return running_companion(profile) is None and (always or _still_open(profile))


def _still_open(profile: Path) -> bool:
    """The PhotoCraft that Roodini has left open is there."""
    from .__main__ import _last_port, port_open

    port = _last_port(profile)
    if port and port_open(port):
        return True
    print("PhotoCraft was closed meanwhile", flush=True)
    return False


def _open(app: Path, *words: str, still: Callable[[], bool] = lambda: True) -> subprocess.Popen | None:
    """``still``: whether it is wanted yet, asked before each further try and before the message."""
    # On Windows an output that goes nowhere looks like a terminal: this start would keep no companion.log and show no message.
    nowhere: dict[str, Any] = {} if sys.platform == "win32" else dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.DEVNULL)
    for later in (*OPEN_LATER, None):
        try:
            return subprocess.Popen(start_command(app, *words), cwd=Path.home(), close_fds=True, start_new_session=sys.platform != "win32",
                                    creationflags=install.NO_WINDOW, **nowhere)
        except OSError as err:
            print("Roodini was not opened again:", err, flush=True)
            if later is None:
                if still():
                    _say(NOT_OPENED.format(why=_words(err)))
                break
            time.sleep(later)
        if not still():
            break
    return None


def watch_over(app: Path, profile: Path, begun: Any, since: float) -> None:
    """The new version is open (``begun``, ``since`` then), and the update is done when it has stayed. One that ends without a word is
    opened once more, and when it does so again, the version before comes back, as after an error that it can catch itself. The
    person need not find out that anything is wrong, nor click for any of it."""
    if _stays(app, profile, begun, since):
        return
    since, begun = time.time(), open_again(app, profile, join=True)
    if begun is None or _stays(app, profile, begun, since) or not _still_open(profile):
        return  # where PhotoCraft is closed by now, the next start brings the version before back (``Updates.begins``)
    mine = Updates(profile, Place(app, versions.layout(app / versions.VERSIONS / __version__)))
    try:
        back = mine.undo(TWICE, clicked=False)
    except OSError as err:  # a full drive, for example
        print("the version before does not come back:", err, flush=True)
        back = False
    if not back and mine.first_run:
        _say(NOT_BACK.format(why=NOT_UP.format(why=TWICE)))


def _stays(app: Path, profile: Path, begun: Any, since: float) -> bool:
    """False: the version that was opened has ended without a word. True: it has been up for a while (``Updates.is_up``), has ended in
    good order, or said itself what is wrong."""
    from .__main__ import START_FILE, running_companion

    port, by_macos = None, begun.args[0] == MAC_OPEN  # then Roodini is not the process that was started here
    for looks in range(LOOKS):  # counted, not timed: while the computer sleeps nothing starts either
        time.sleep(LOOK)
        said = read_json(profile / START_FILE)
        if isinstance(said.get("at"), (int, float)) and said["at"] >= since and isinstance(said.get("pid"), int):
            alive = pid_alive(said["pid"])
        else:  # it has not come as far as to say so
            alive, said = begun.poll() is None or (by_macos and looks * LOOK < 60.0), {}
        if port is None and said.get("state") == "there":
            port = said.get("port")
            print(f"{__version__} is in the PhotoCraft on port {port}, after {said['at'] - since:.1f} s", flush=True)
        last = read_json(app.parent / install.UPDATED).get("last")  # read after that look: whoever has ended by then has written it
        if not isinstance(last, dict) or not last:
            continue  # nobody can read it at this moment
        if last.get("ok") is not True or last.get("to") != __version__ or _others_at_work(profile):
            print("it leaves again", flush=True)
            return True
        if last.get("ran") or last.get("tries") == 0:  # 0: ``ends``
            print("it stays" if last.get("ran") else "it ended in good order", flush=True)
            return True
        if not alive and _session_ends():  # Windows shuts down, and ends every program
            return True
        if not alive and running_companion(profile) is None:  # else another start was quicker, and that one is looked at
            state = read_json(profile / START_FILE).get("state") if said else None
            print(f"it ended ({state or 'it had not begun yet'})", flush=True)
            return state == "failed"
    print("it is still starting", flush=True)
    return True


def start_command(app: Path, *words: str) -> list[str]:
    """What the icon or the menu entry of the installed Roodini starts, with ``words`` for it."""
    layout = next((name for name in (versions.LAUNCHER, *versions.LEGACY_LAUNCHERS) if (app / name).is_file()), None)
    if layout is not None:  # Windows, and wherever several versions are kept
        return [sys.executable, str(app / layout), *words]
    if sys.platform == "darwin" and install.owns_mac_app(install.mac_app()):
        # macOS gives the app, not Python, the leave to use the network. A new one (-n): the Roodini that ends may still count as open,
        # and would only come to the front.
        return [MAC_OPEN, "-n", str(install.mac_app()), *(("--args", *words) if words else ())]
    command = install.bin_dir() / install.COMMAND
    if sys.platform != "darwin" and install._our_command(command):
        return [str(command), *words]
    return [sys.executable, "-c", _FROM + "from roodini_photocraft.__main__ import main; raise SystemExit(main(sys.argv[1:]))", str(app), *words]


def tidy(there: list[Path]) -> None:
    """Of what lies in ``FOLDER`` only the version for going back stays."""
    for left in there:
        if left.name != PREVIOUS:
            if left.is_dir():
                shutil.rmtree(left, ignore_errors=True)
            else:
                left.unlink(missing_ok=True)
