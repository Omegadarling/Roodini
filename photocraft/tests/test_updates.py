# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""A newer Roodini in the place of the installed one (updates.py): what is asked of GitHub, what is loaded and checked, and the
helper that waits until Roodini has ended, puts the new version in and, when that does not work, the old one back.

The person, the installed copy and GitHub are made up: a home in a temporary folder and a server on 127.0.0.1 that answers as
GitHub does. The new version is this program with another number, and the helper is the real one, a process of its own."""

import contextlib
import dataclasses
import hashlib
import http.server
import io
import json
import os
import re
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import URLError
from urllib.parse import urlsplit

import PIL

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "src" if (ROOT / "src").is_dir() else ROOT
CORE = APP if (APP / "roodini").is_dir() else ROOT.parent / "gimp-roodini"
sys.path[:0] = [str(APP), str(CORE)]

import roodini_photocraft.__main__ as main  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    __version__,
    bridge,
    canvas_update,
    install,
    places,
    profiles,
    service,
    updates,
    versions,
)

from roodini import shared_files  # noqa: E402
from roodini.shared_files import held, hold, read_json, write_json  # noqa: E402

NEW = "99.1.0"
NEWS = """# Changelog

## [Unreleased]

## [99.1.0] - 2030-01-01

### 99.1.0

- **Update now** gets the new version. There is more to say about it here.
- Second.
- Third.
- Fourth.

## [0.1.0] - 2020-01-01

- Old.
"""


def release(folder, version=NEW, change=None):
    """The zip of a release, as tools/make_photocraft_zip.py makes it, of this program with another number."""
    name = f"roodini-photocraft-{version}"
    root = install._gather(Path(folder) / name)
    says = root / "roodini_photocraft" / "__init__.py"
    says.write_text(says.read_text(encoding="utf-8").replace(f'"{__version__}"', f'"{version}"'), encoding="utf-8")
    if change is not None:
        change(root)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as pack:
        for file in sorted(root.rglob("*")):
            if file.is_file():
                info = zipfile.ZipInfo(f"{name}/{file.relative_to(root).as_posix()}")
                info.create_system, info.external_attr = 3, (stat.S_IFREG | (0o755 if file.suffix == ".sh" else 0o644)) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                pack.writestr(info, file.read_bytes())
    shutil.rmtree(root)
    return out.getvalue()


GONE = SimpleNamespace(poll=lambda: 0)  # a program that has ended


class GitHub(http.server.ThreadingHTTPServer):
    """Answers as GitHub does for the newest release."""

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Answers)
        self.daemon_threads = True
        self.pages, self.asked, self.slow = {}, [], 0.0
        self.site = f"http://127.0.0.1:{self.server_address[1]}/Omegadarling/Roodini"

    def has(self, data, version=NEW, *, sums=None, news=NEWS):
        tag, file = f"photocraft-v{version}", f"roodini-photocraft-{version}.zip"
        sums = f"{hashlib.sha256(data).hexdigest()}  {file}\n{'0' * 64}  Roodini-for-PhotoCraft-Windows.zip\n" if sums is None else sums
        path = "/Omegadarling/Roodini"
        self.pages = {
            f"{path}/releases/latest": (302, f"{self.site}/releases/tag/{tag}", b""),
            f"{path}/releases/download/{tag}/SHA256SUMS.txt": (200, "", sums.encode()),
            f"{path}/releases/download/{tag}/{file}": (302, f"http://127.0.0.1:{self.server_address[1]}/objects/{file}", b""),
            f"/objects/{file}": (200, "", data),
            f"{path}/raw/{tag}/photocraft/CHANGELOG.md": (200, "", news.encode()),
        }


class _Answers(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        self.server.asked.append((self.path, dict(self.headers)))
        if self.server.slow:
            time.sleep(self.server.slow)
        code, to, data = self.server.pages.get(self.path, (404, "", b"Not Found"))
        self.send_response(code)
        if to:
            self.send_header("Location", to)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        with contextlib.suppress(OSError):
            self.wfile.write(data)

    def log_message(self, *_args):
        pass


class Case(unittest.TestCase):
    """A made-up person who has Roodini installed."""

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory(prefix="roodini release ") as folder:
            cls.zip = release(folder)

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="roodini Łucja ", ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.user = self.root / "Łucja"
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.enter = stack.enter_context
        self.github = GitHub()
        self.addCleanup(self.github.server_close)
        self.addCleanup(self.github.shutdown)
        threading.Thread(target=self.github.serve_forever, daemon=True).start()
        self.github.has(self.zip)
        self.enter(patch.dict(os.environ, {
            "USERPROFILE": str(self.user), "HOME": str(self.user), "LOCALAPPDATA": str(self.user / "AppData" / "Local"),
            "APPDATA": str(self.user / "AppData" / "Roaming"), "XDG_DATA_HOME": str(self.user / ".local" / "share"),
            "XDG_CONFIG_HOME": str(self.user / ".config"), "ROODINI_RELEASES": self.github.site,
            # The made-up person has no packages of their own; those of the one who runs this are used.
            "PYTHONPATH": str(Path(PIL.__file__).resolve().parents[1]), "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}))
        for name in ("ROODINI_PHOTOCRAFT_PROFILE", "OPENFILL_PHOTOCRAFT_PROFILE", "ROODINI_NO_UPDATES"):
            os.environ.pop(name, None)
        for folder in ("AppData/Local", "AppData/Roaming", ".local/share", ".config", "profile"):
            (self.user / folder).mkdir(parents=True)
        self.profile = self.user / "profile"
        self.enter(contextlib.redirect_stdout(io.StringIO()))

    def installed(self):
        """This version, installed as the installer does it, without the icons."""
        app = install.installed_app()
        app.parent.mkdir(parents=True)
        install.put_in_place(self.root / "nothing was there")
        self.assertEqual(install.installed_version(app), __version__)
        return updates.place(app)

    def updates(self, where="installed"):
        return updates.Updates(self.profile, self.installed() if where == "installed" else where)

    def wait(self, mine, phase="ready", seconds=120.0):
        end = time.monotonic() + seconds
        while mine._thread is not None and mine._thread.is_alive():
            self.assertLess(time.monotonic(), end, mine.state())
            time.sleep(0.02)
        self.assertEqual(mine.phase, phase, mine.state())

    def notes(self):
        """What is written down: in the profile what the person chose and what GitHub said, beside the program the rest."""
        profile, here = read_json(self.profile / updates.NOTES), {}
        for home in (self.root, self.root / "home", install.installed_app().parent):
            here |= read_json(home / install.UPDATED)
        self.assertFalse(set(profile) & set(updates.HERE))
        self.assertLessEqual(set(here), set(updates.HERE))
        return {**profile, **here}


class Looks(Case):
    def test_the_newest_release_and_what_is_new_in_it(self):
        mine = self.updates(updates.Place(self.root / "app"))
        self.assertEqual((mine.newest, mine.state()["newest"], mine.tells), (None, "", ""))
        self.assertTrue(mine.look())
        self.wait(mine, "")
        found = mine.newest
        self.assertEqual((found.version, found.sha256), (NEW, hashlib.sha256(self.zip).hexdigest()))
        st = mine.state()
        self.assertEqual((st["newest"], st["news"][1:], st["why"], st["current"]), (NEW, ["Second.", "Third."], "", False))
        self.assertTrue(st["news"][0].startswith("Update now gets the new version."))
        self.assertEqual(mine.tells, NEW)
        # Nothing about the person or their computer goes along.
        for _path, headers in self.github.asked:
            self.assertEqual(headers["User-Agent"], "Roodini")
            self.assertFalse({"Cookie", "Authorization", "Referer"} & set(headers))
        self.assertFalse(any("/objects/" in path for path, _headers in self.github.asked))  # nothing was loaded

    def test_this_one_is_the_newest(self):
        self.github.has(b"", __version__.partition("-")[0])
        mine = self.updates(updates.Place(self.root / "app"))
        mine.look()
        self.wait(mine, "")
        self.assertEqual((mine.newest, mine.state()["current"], mine.tells), (None, True, ""))
        self.assertEqual(mine.state()["news"], [])

    def test_answers_that_name_no_release(self):
        mine = self.updates(updates.Place(self.root / "app"))
        latest = "/Omegadarling/Roodini/releases/latest"
        for change in ({latest: (404, "", b"")}, {latest: (302, f"{self.github.site}/releases", b"")},
                       {latest: (302, f"{self.github.site}/releases/tag/v2.0.0-beta.9", b"")}, {latest: (200, "", b"<html>Sign in</html>")}):
            with self.subTest(change):
                self.github.has(self.zip)
                self.github.pages.update(change)
                mine.look()
                self.wait(mine, "")
                self.assertEqual((mine.why, mine.newest), (updates.NO_RELEASE, None))
        sums = f"/Omegadarling/Roodini/releases/download/photocraft-v{NEW}/SHA256SUMS.txt"
        listed = self.github.pages[sums][2] if sums in self.github.pages else b""
        for page in ((200, "", b""), (404, "", b"Not Found"), (404, "", listed)):  # a release that is just being published
            self.github.has(self.zip)
            self.github.pages[sums] = page
            mine.look()
            self.wait(mine, "")
            self.assertEqual((mine.why, mine.newest), (updates.NO_RELEASE, None), page)
        with patch.object(updates.pf, "_ask", side_effect=OSError("no route")):
            mine.look()
            self.wait(mine, "")
        self.assertEqual((mine.why, mine.newest), (updates.NOT_ASKED, None))
        self.github.has(self.zip, news="nothing that looks like one")  # no news is no reason to say nothing
        mine.look()
        self.wait(mine, "")
        self.assertEqual((mine.why, mine.newest.version, mine.state()["news"]), ("", NEW, []))

    def test_a_repository_that_has_a_new_name(self):
        """GitHub forwards from the old name to the new one. Only within GitHub is that followed."""
        site = self.github.site.removesuffix("Omegadarling/Roodini")
        moved = {path.replace("/Omegadarling/Roodini/", "/somebody/New-Name/"):
                 (code, to.replace("/Omegadarling/Roodini/", "/somebody/New-Name/"), body) for path, (code, to, body) in self.github.pages.items()}
        self.github.pages = {**moved, "/Omegadarling/Roodini/releases/latest": (301, f"{site}somebody/New-Name/releases/latest", b"")}
        mine = self.updates(updates.Place(self.root / "app"))
        mine.look()
        self.wait(mine, "")
        self.assertEqual((mine.why, mine.newest.version), ("", NEW))
        self.assertTrue(mine.newest.url.startswith(f"{site}somebody/New-Name/releases/download/"), mine.newest.url)
        self.assertEqual(len(mine.state()["news"]), 3)
        self.github.asked.clear()
        for to in ("http://localhost:9/somebody/New-Name/releases/latest", f"http://localhost:9/a/b/releases/tag/photocraft-v{NEW}",
                   f"{site}Omegadarling/Roodini/releases/latest"):  # elsewhere, and round and round
            self.github.pages["/Omegadarling/Roodini/releases/latest"] = (301, to, b"")
            with self.subTest(to), self.assertRaises(updates.NoRelease):
                updates.newest()
        self.assertLess(len(self.github.asked), 10)

    def test_where_the_straight_way_does_not_lead_there(self):
        """A company's certificate, a proxy that only Windows can name, a root certificate that Windows has to fetch first (the lists lie
        on another host than GitHub's pages, and that one hangs on another root), or two of them at once. The download beside it
        would get through, so the question has to as well."""
        mine, site = self.updates(updates.Place(self.root / "app")), "https://github.example/Omegadarling/Roodini"
        loads, strict = updates.downloads, SimpleNamespace(verify_flags=ssl.VERIFY_X509_STRICT)

        def ask(url, **_how):
            tried.append(url)
            way = loads._Way.to(url)
            has = {word for word, there in (("lenient", way.lenient), ("proxy", way.proxy), ("root", "https://github.example/" in fetched)) if there}
            if needs - has - {"others"}:
                raise URLError(TimeoutError("timed out") if "proxy" in needs - has else ssl.SSLCertVerificationError(1, "refused"))
            there = "files.example" if "SHA256SUMS" in url else "raw.example" if "/raw/" in url else ""
            if "others" in needs and there and f"https://{there}/" not in fetched:
                refused = ssl.SSLCertVerificationError(1, "refused")
                refused.host = there  # downloads._Https says so
                raise URLError(refused)
            code, to, data = self.github.pages[urlsplit(url).path]
            return code, {"Location": to.replace(self.github.site, site)}, data

        def windows(root):
            time.sleep(0.3)  # it takes its time
            fetched.append(root)
            return "http://proxy.example:8080" if "proxy" in needs else "", bool(needs & {"root", "others"})

        for needs in ({"lenient"}, {"proxy"}, {"root"}, {"lenient", "root"}, {"lenient", "proxy"}, {"others"}, {"root", "others"}, set()):
            tried, fetched = [], []
            with self.subTest(needs), patch.dict(os.environ, {"ROODINI_RELEASES": site}), patch.dict(loads._WAYS, clear=True), \
                    patch.object(loads, "ask_windows", windows), patch.object(loads.ssl, "create_default_context", lambda: strict), \
                    patch.object(updates.pf, "_ask", ask):
                mine._note(newest=None)
                mine.look()
                self.wait(mine, "")
                self.assertEqual((mine.why, mine.newest.version, len(mine.state()["news"])), ("", NEW, 3))
                self.assertLessEqual(len(tried), 8)  # once found, the way holds for the other questions
        tried, fetched, needs = [], [], {"nothing helps"}  # no internet: Windows is asked once, and the person hears it
        with patch.dict(os.environ, {"ROODINI_RELEASES": site}), patch.dict(loads._WAYS, clear=True), patch.object(loads, "ask_windows", windows), \
                patch.object(updates.pf, "_ask", ask), self.assertRaises(URLError):
            updates.newest()
        self.assertEqual((len(fetched), len(tried) <= 3), (1, True))
        way = loads._Way(f"{site}/")  # a download beside it has heard Windows' answer first
        with patch.object(loads._Way, "to", return_value=way), patch.object(way, "ask", lambda _cert: setattr(way, "proxy", "http://p:1")):
            self.assertEqual([updates._another_way(site, OSError("timed out")) for _ in range(2)], [True, False])

    def test_notes_that_name_something_else(self):
        """They lie among the settings, where others may write too."""
        mine = self.updates()
        mine.look()
        self.wait(mine, "")
        good = mine.notes["newest"]
        for change in ({"url": f"https://example.com/{good['file']}"}, {"file": "../../x.zip"}, {"version": "99.1"}, {"version": 99}, {"url": None},
                       {"url": 5}, {"url": "http://[1/x.zip"}, {"version": "99.1.0/../../x", "file": "roodini-photocraft-99.1.0/../../x.zip"}, {"more": 1}):
            with self.subTest(change):
                mine.notes["newest"] = {**good, **change}
                self.assertEqual((mine.newest, mine.tells, mine.get(), mine.state()["newest"]), (None, "", False, ""))
        mine.notes["newest"] = good
        self.assertEqual(mine.newest.version, NEW)

    def test_one_that_should_come_by_itself_and_never_does(self):
        """PhotoCraft is open whenever the computer is switched off, for example: after a week it is told like any other."""
        mine = self.updates(updates.Place(self.root / "app"))
        mine.look()
        self.wait(mine, "")
        mine.seen()  # the card tells of it, and there they tick the box
        mine._note(since=time.time() - updates.LONG - 60)
        with patch.object(mine, "get"):
            mine.choose(auto=True)
            self.assertEqual(mine.tells, "")  # the week begins now
            mine.choose(auto=False)
            self.assertEqual(mine.tells, "")  # they have just read it there
            mine.choose(auto=True)
        mine._note(since=time.time() - updates.LONG + 60)
        self.assertEqual(mine.tells, "")
        mine._note(since=time.time() - updates.LONG - 60)
        self.assertEqual(mine.tells, NEW)
        mine._note(auto=True)
        for since in (time.time() - updates.LONG - 60, time.time() + 1e6):  # a clock that was wrong for a while
            mine._note(since=since, told=None)
            mine._look()  # it is the same one still
            self.assertEqual((mine.notes["since"], mine.tells), (since, NEW))
            mine.seen()
            self.assertEqual(mine.tells, "")
        self.github.has(b"", __version__.partition("-")[0])
        mine._look()  # it came after all
        self.assertAlmostEqual(mine.notes["since"], time.time(), delta=60)

    def test_what_is_told_and_when(self):
        mine = self.updates(updates.Place(self.root / "app"))
        mine.look()
        self.wait(mine, "")
        self.assertEqual(mine.tells, NEW)
        mine.choose(look=False)
        self.assertEqual(mine.tells, "")  # who does not look is told nothing
        mine.choose(look=True)
        self.assertEqual((mine.tells, mine.by_itself), (NEW, False))
        came = {"what": "update", "from": __version__, "to": NEW, "ok": True, "why": ""}  # it never came up, and they put this one back
        for notes in ({"left": NEW}, {"ran": NEW}, {"ran": "99.2.0"}, {"last": came}):  # they had it, or a newer one, and went back by hand
            with self.subTest(notes):
                again = updates.Updates(self.profile, mine.where)
                again._note(**notes)
                self.assertEqual((again.tells, again.newest.version), ("", NEW))
                again._note(left=None, ran="0.1.0", last={**came, "begun": True})  # the computer went off before it was here
                self.assertEqual(again.tells, NEW)
        mine._note(last={"what": "update", "from": __version__, "to": NEW, "ok": False, "why": "No."})
        self.assertTrue(mine.has_failed())
        mine.seen()
        again = updates.Updates(self.profile, mine.where)
        self.assertEqual((again.tells, again.has_failed(), again.newest.version), ("", False, NEW))
        again._note(last={"what": "update", "from": "0.1.0", "to": "0.2.0", "ok": False, "why": "Long ago."})
        self.assertFalse(again.has_failed())

    def test_two_computers_with_one_settings_folder(self):
        """What the person chose holds for both. What was installed, or went back, is each computer's own."""
        for name in ("one", "two"):
            (self.root / name).mkdir()
        one, two = (lambda name=name: updates.Updates(self.profile, updates.Place(self.root / name / "app")) for name in ("one", "two"))
        mine = one()
        mine.look()
        self.wait(mine, "")
        with patch.object(mine, "get"):
            mine.choose(auto=True)
        mine._note(ran=NEW, left="99.0.0", bars=True, last={"what": "update", "from": __version__, "to": NEW, "ok": True, "why": ""})
        other = two()
        self.assertEqual((other.by_itself, other.newest.version, other._wanted(NEW), other._wanted("99.0.0")), (True, NEW, True, True))
        self.assertFalse(set(other.notes) & set(updates.HERE))
        other.choose(look=False)
        other._note(left=NEW)
        again = one()
        self.assertEqual((again.looks, again.notes["left"], again.notes["ran"], again.notes["bars"], again._wanted(NEW)), (False, "99.0.0", NEW, True, False))

    def test_the_other_computer_has_the_newer_version_already(self):
        """It is used first each day, and to its version nothing is newer. This one asks for itself all the same."""
        mine = self.updates(updates.Place(self.root / "app"))

        def asked():
            self.github.asked.clear()
            with patch.object(updates.threading, "Thread") as thread:
                mine.watch()
            with patch.object(updates.time, "sleep", Mock(side_effect=[None, None, SystemExit])), contextlib.suppress(SystemExit):
                thread.call_args.kwargs["target"]()
            return len([path for path, _headers in self.github.asked if path.endswith("/latest")])

        mine._note(looked=time.time(), newest=None, news=[], by=NEW)
        self.assertEqual((asked(), mine.tells, asked()), (1, NEW, 0))

    def test_nothing_the_person_waits_for_goes_with_it(self):
        def not_now(layers=(), busy=False, **state):
            return updates.not_now(SimpleNamespace(layers=list(layers), busy=lambda: busy, state=SimpleNamespace(snapshot=lambda: state)))

        self.assertEqual([not_now(), not_now(layers=[1]), not_now(held="changed"), not_now(busy=True), not_now(state="running")],
                         ["", updates.RESULTS_FIRST, updates.RESULTS_FIRST, updates.JOB_FIRST, updates.JOB_FIRST])

    def test_nor_what_they_do_in_comfyui_itself(self):
        """Roodini has started it, and it ends with Roodini: with the job they have given it in its own page."""
        said = {"queue_running": [], "queue_pending": []}
        server = SimpleNamespace(read_state=lambda: {"url": "x"}, url=lambda: self.github.site.removesuffix("/Omegadarling/Roodini"))
        mine = SimpleNamespace(app=SimpleNamespace(server=server), tester=None, layers=[], busy=lambda: False,
                               state=SimpleNamespace(snapshot=lambda: {"state": "idle"}))
        mine.engine_has_work = lambda: service.Service.engine_has_work(mine)

        def not_now(**change):
            self.github.pages["/queue"] = (200, "", json.dumps({**said, **change}).encode())
            return updates.not_now(mine)

        self.assertEqual([not_now(), not_now(queue_running=[[1, "x"]]), not_now(queue_pending=[[2, "y"]])], ["", updates.ENGINE_FIRST, updates.ENGINE_FIRST])
        mine.tester = SimpleNamespace(at_work=lambda: True)  # a test of Roodini's own is done again
        self.assertEqual(not_now(queue_running=[[1, "x"]]), "")
        mine.tester = SimpleNamespace(at_work=lambda: False)
        self.assertEqual(not_now(queue_running=[[1, "x"]]), updates.ENGINE_FIRST)
        server.read_state = lambda: {}  # somebody else has started it: it stays when Roodini closes
        self.assertEqual(not_now(queue_running=[[1, "x"]]), "")
        server.read_state = lambda: {"url": "x"}
        self.github.pages["/queue"] = (500, "", b"")
        self.assertEqual(updates.not_now(mine), "")
        self.github.slow = 3.0  # it reads a large model, and answers late
        began = time.monotonic()
        self.assertEqual(not_now(), updates.ENGINE_FIRST)
        self.assertLess(time.monotonic() - began, 2.5)  # the toolbars stand still meanwhile
        server.url = lambda: "http://127.0.0.1:9"  # it has ended, and its note is still there
        self.assertEqual(not_now(), "")

    def test_no_job_begins_while_it_closes(self):
        """It would be cut off, and may cost money."""
        for leaving in ("update", "back"):
            with self.subTest(leaving), self.assertRaisesRegex(RuntimeError, re.escape(updates.CLOSES)):
                service.Service._start(SimpleNamespace(updates=SimpleNamespace(leaving=leaving), state=SimpleNamespace(held="")), "fill", {})
        with self.assertRaisesRegex(RuntimeError, re.escape(service.HELD_FIRST)):  # else it goes on as ever
            service.Service._start(SimpleNamespace(updates=SimpleNamespace(leaving=""), state=SimpleNamespace(held="x")), "fill", {})

    def test_what_the_person_chose_is_kept(self):
        mine = self.updates(updates.Place(self.root / "app"))
        self.assertEqual((mine.looks, mine.by_itself), (True, False))
        mine.look()
        self.wait(mine, "")
        mine.told(NEW)
        again = updates.Updates(self.profile, mine.where)
        self.assertEqual((again.tells, again.newest.version), ("", NEW))  # told once, and still there under Settings
        again.choose(look=False)
        again = updates.Updates(self.profile, mine.where)
        self.assertEqual((again.looks, again.by_itself), (False, False))
        with patch.object(again, "get"):
            again.choose(auto=True)  # whoever wants them installed wants to look for them
        self.assertEqual((again.looks, again.by_itself), (True, True))
        again.choose(look=False)
        self.assertFalse(again.by_itself)
        again.choose(look=True)
        self.assertFalse(again.by_itself)  # nobody has asked for that this time
        again._note(look=False, auto=True)  # written by hand
        self.assertFalse(again.by_itself)

    def test_a_copy_that_nobody_installed_asks_nobody(self):
        self.assertIsNone(updates.place())  # this checkout, or the copy that is tested
        mine = self.updates(None)
        self.assertFalse(mine.look())
        self.assertFalse(mine.state()["can"])
        with patch.object(updates, "FIRST", 0.0):
            mine.watch()
        time.sleep(0.2)
        self.assertEqual(self.github.asked, [])

    def test_once_a_day_and_never_when_the_person_does_not_want_it(self):
        mine = self.updates(updates.Place(self.root / "app"))
        slept = []

        def sleep(seconds):
            slept.append(seconds)
            if len(slept) > 3:
                raise SystemExit

        def watched():
            slept.clear()
            self.github.asked.clear()
            with patch.object(updates.threading, "Thread") as thread:
                mine.watch()
            with patch.object(updates.time, "sleep", sleep), contextlib.suppress(SystemExit):
                thread.call_args.kwargs["target"]()
            return len([path for path, _headers in self.github.asked if path.endswith("/latest")])

        self.assertEqual(watched(), 1)  # it looks every hour whether a day is over
        self.assertEqual(slept[:2], [updates.FIRST, 3600.0])
        self.assertEqual(watched(), 0)
        mine._note(looked=time.time() - updates.EVERY - 1)
        self.assertEqual(watched(), 1)
        mine._note(looked=time.time() + 1e6)  # a clock that was wrong for a while
        self.assertEqual(watched(), 1)
        mine._note(looked=0, look=False)
        self.assertEqual(watched(), 0)
        mine._note(look=True)
        with patch.dict(os.environ, {"ROODINI_NO_UPDATES": "1"}):
            self.assertEqual(watched(), 0)
        self.assertEqual(slept, [updates.FIRST])
        self.assertEqual(watched(), 1)
        came = {"what": "update", "from": __version__, "to": NEW, "ok": True, "why": ""}
        for notes, loaded in (({}, 1), ({"left": NEW}, 0), ({"left": None, "ran": NEW}, 0), ({"ran": None, "last": came}, 0),
                              ({"last": {}, "auto": False}, 0)):
            mine._note(**{"auto": True, **notes})
            with self.subTest(notes), patch.object(mine, "get") as get:
                watched()
                self.assertEqual(min(get.call_count, 1), loaded)  # what they went back from is not loaded again
        mine._note(auto=True, left=None, ran=None, last={})
        mine._tired = True
        with patch.object(mine, "get") as get:
            watched()
        get.assert_not_called()


class Loads(Case):
    def test_it_is_checked_and_tried_before_anything_is_replaced(self):
        mine = self.updates()
        before = {file: file.read_bytes() for file in mine.where.app.rglob("*") if file.is_file() and file.suffix != ".pyc"}
        mine.look()
        self.wait(mine, "")
        ready = threading.Event()
        self.assertTrue(mine.get(then=ready.set))
        self.assertFalse(mine.get())  # one at a time
        self.wait(mine)
        self.assertTrue(ready.is_set())
        fresh = mine._fresh(mine.newest)
        self.assertEqual(install.installed_version(fresh), NEW)
        self.assertEqual(sorted(p.name for p in mine.where.folder.iterdir()), [fresh.name])  # the zip has gone
        if os.name != "nt":
            self.assertTrue(os.access(fresh / "roodini-photocraft.sh", os.X_OK))
        self.assertEqual({file: file.read_bytes() for file in before}, before)
        again = updates.Updates(self.profile, mine.where)  # Roodini was closed meanwhile: nothing is loaded twice
        self.assertEqual(again.phase, "ready")
        self.github.asked.clear()
        again.get()
        self.wait(again)
        self.assertFalse([path for path, _headers in self.github.asked if "/objects/" in path])

    def test_a_loaded_version_that_is_not_the_newest_any_more(self):
        mine = self.updates()
        mine.look()
        self.wait(mine, "")
        mine.choose(auto=True)
        self.wait(mine)
        self.assertEqual(mine.at_the_end(), "update")
        with tempfile.TemporaryDirectory() as folder:  # the daily look finds one that is newer still
            self.github.has(release(folder, version="99.2.0"), version="99.2.0")
        mine._look()
        self.assertEqual((mine.newest.version, mine.phase, mine.at_the_end(), mine.leave()), ("99.2.0", "", "", False))
        mine.get()
        self.wait(mine)
        self.assertEqual([p.name for p in mine.where.folder.iterdir()], ["roodini-photocraft-99.2.0"])
        shutil.rmtree(mine._fresh(mine.newest))  # somebody tidied up
        self.assertEqual((mine.at_the_end(), mine.leave(), mine.phase, mine.leaving), ("", False, "", ""))

    def test_it_asks_once_more_before_it_loads(self):
        """What the last look found may have been withdrawn since, or followed by a better one."""
        mine = self.updates()
        latest = "/Omegadarling/Roodini/releases/latest"

        def asked():
            return len([path for path, _headers in self.github.asked if path == latest])

        mine.look()
        self.wait(mine, "")
        first = self.github.pages[latest]
        self.github.pages[latest] = (404, "", b"")
        mine._looked -= updates.SURE + 1
        mine.get()
        self.wait(mine, "")
        self.assertEqual((mine.why, mine.newest.version, mine.leave()), (updates.NO_RELEASE, NEW, False))
        with patch.object(updates.pf, "_ask", side_effect=OSError("no route")):
            mine._looked = None  # an earlier run has found it
            mine.get()
            self.wait(mine, "")
        self.assertEqual((mine.why, mine.newest.version), (updates.NOT_ASKED, NEW))
        self.assertFalse([path for path, _headers in self.github.asked if "/objects/" in path])  # nothing was loaded
        self.github.has(b"", __version__.partition("-")[0])  # it was withdrawn
        mine.get()
        self.wait(mine, "")
        self.assertEqual((mine.why, mine.newest, mine.state()["current"]), ("", None, True))
        with tempfile.TemporaryDirectory() as folder:
            data = release(folder, version="99.2.0")
        self.github.has(data, version="99.2.0")
        self.github.pages[latest] = first
        self.github.has(self.zip)
        mine._look()
        self.github.has(data, version="99.2.0")  # another one has come
        mine._looked -= updates.SURE + 1
        before = asked()
        mine.get()
        self.wait(mine)
        self.assertEqual((mine.newest.version, install.installed_version(mine._fresh(mine.newest)), asked()), ("99.2.0", "99.2.0", before + 1))
        # It lies here now. Without an answer it goes on all the same, and at once, but not when it was withdrawn.
        mine._looked, then = None, []
        with patch.object(updates.pf, "_ask", side_effect=OSError("no route")), patch.object(updates, "_another_way", side_effect=AssertionError):
            mine.get(then=lambda: then.append(1))
            self.wait(mine)
        self.assertEqual((then, mine.why), ([1], ""))
        self.github.has(b"", __version__.partition("-")[0])
        mine._looked = None
        mine.get(then=lambda: then.append(2))
        self.wait(mine, "")
        self.assertEqual((then, mine.newest, mine.leave()), ([1], None, False))

    def test_what_is_not_taken_out_of_the_zip(self):
        """A virus scanner may well take away the starter of the download, which loads programs. The version would never be whole."""
        starter = "Install Roodini for PhotoCraft.cmd"

        def more(root):
            for name in (starter, "install.sh", "contents.json", "ready.txt"):  # the last two as a later version might call a file
                (root / name).write_text("x", encoding="utf-8")

        with tempfile.TemporaryDirectory() as folder:
            self.github.has(release(folder, change=more))
        mine = self.updates()
        mine.look()
        self.wait(mine, "")
        mine.get()
        self.wait(mine)
        fresh = mine._fresh(mine.newest)
        self.assertEqual([(fresh / name).is_file() for name in (starter, "install.sh")], [False, True])
        self.assertTrue(updates.whole(fresh))
        self.assertEqual((updates.Updates(self.profile, mine.where).phase, mine.leave()), ("ready", True))
        mine._held.close()

    def test_a_computer_that_is_too_slow_to_try_it(self):
        """That says nothing about the new version: it is said, and tried again another day."""
        with patch.object(updates.subprocess, "run", side_effect=subprocess.TimeoutExpired("python", 180)):
            self.assertEqual(updates.starts(self.root, NEW), updates.SLOW)
            mine = self.fails(updates.SLOW)
        self.assertEqual((mine.why, self.notes().get("left"), mine.has_failed(), mine._wanted(NEW)), (updates.SLOW, None, False, True))
        self.assertTrue(mine._tired)  # by itself not again before the next start: it keeps such a computer busy for minutes
        mine.get()
        self.wait(mine)  # and nothing is loaded twice
        self.assertEqual(len([path for path, _headers in self.github.asked if "/objects/" in path]), 1)

    def test_macos_ends_the_trial_together_with_the_old_one(self):
        """It ends what belongs to an app a second after that has quit. The update said that the new version does not start here."""
        ended, well = (SimpleNamespace(returncode=code, stdout=words, stderr=b"") for code, words in ((-15, b""), (0, NEW.encode())))
        with patch.object(updates.time, "sleep"), patch.object(updates.sys, "platform", "darwin"):
            with patch.object(updates.subprocess, "run", side_effect=[ended, ended, well]) as run:
                self.assertEqual((updates.starts(self.root, NEW), run.call_count), ("", 3))
            with patch.object(updates.subprocess, "run", return_value=ended) as run:
                self.assertEqual((updates.starts(self.root, NEW), run.call_count), (updates.ENDED, updates.ENDED_TRIALS))
            broken = SimpleNamespace(returncode=1, stdout=b"", stderr=b"ImportError: no")
            with patch.object(updates.subprocess, "run", return_value=broken) as run:
                self.assertEqual((updates.starts(self.root, NEW), run.call_count), ("ImportError: no", 1))

    def test_a_file_that_is_gone_since(self):
        """A virus scanner looked through the folder between "Later" and "Update now"."""
        mine = self.updates()
        mine.look()
        self.wait(mine, "")
        mine.get()
        self.wait(mine)
        fresh = mine._fresh(mine.newest)
        self.assertTrue(updates.whole(fresh))
        self.assertEqual(updates.starts(fresh, NEW), "")
        self.assertNotEqual(updates.starts(fresh, "98.0.0"), "")  # it loads, but it is another one than it says
        for file, content in (("roodini_photocraft/static/index.html", None), ("roodini/app.py", b"")):
            with self.subTest(file):
                (fresh / file).unlink()
                if content is not None:
                    (fresh / file).write_bytes(content)
                self.assertFalse(updates.whole(fresh))
                self.assertFalse(mine.leave())
                self.assertEqual((mine.phase, mine.why), ("", updates.NOT_WHOLE))
                done = threading.Event()
                mine.get(then=done.set)  # as the card does it then
                self.wait(mine)
                self.assertTrue(done.is_set() and updates.whole(fresh))
        (fresh / updates.CONTENTS).unlink()
        self.assertFalse(updates.whole(fresh))
        self.assertTrue(updates.Updates(self.profile, mine.where).phase == "ready")
        (fresh / updates.READY).write_text("0" * 64, encoding="utf-8")  # of another release with the same number
        self.assertEqual(updates.Updates(self.profile, mine.where).phase, "")

    def test_a_newer_one_comes_while_it_leaves(self):
        mine = self.updates()
        mine.look()
        self.wait(mine, "")
        mine.get()
        self.wait(mine)
        self.assertEqual(mine.at_the_end(), "")  # nobody asked for it
        self.assertTrue(mine.leave())
        mine._note(newest={**mine.notes["newest"], "version": "99.2.0", "file": "roodini-photocraft-99.2.0.zip"})
        with patch.object(updates.subprocess, "Popen", return_value=GONE) as popen:
            self.assertTrue(mine.hand_over(bars=True))
        mine._held.close()
        code = Path(popen.call_args.args[0][popen.call_args.args[0].index("update") - 1])
        self.assertEqual((code.name, code.is_dir()), (f"roodini-photocraft-{NEW}", True))
        self.assertIs(self.notes()["bars"], True)

    def fails(self, why, seconds=120.0):
        mine = self.updates()
        mine.look()
        self.wait(mine, "")
        then = []
        mine.get(then=lambda: then.append(1))
        self.wait(mine, "", seconds)
        self.assertIn(why, mine.why)
        self.assertEqual((then, mine.leave(), mine.at_the_end()), ([], False, ""))
        self.assertEqual(install.installed_version(mine.where.app), __version__)
        self.assertFalse([p for p in mine.where.folder.iterdir() if p.is_dir()])
        return mine

    def test_a_file_that_is_not_the_listed_one(self):
        self.github.has(self.zip)
        self.github.pages[f"/objects/roodini-photocraft-{NEW}.zip"] = (200, "", bytes(len(self.zip)))
        mine = self.fails("could not be downloaded")
        self.assertEqual(list(mine.where.folder.glob("*.zip")), [])

    def test_a_version_that_does_not_start_here(self):
        with tempfile.TemporaryDirectory() as folder:
            def broken(root):
                (root / "roodini_photocraft" / "service.py").write_text("import a_module_that_nobody_has\n", encoding="utf-8")

            self.github.has(release(folder, change=broken))
        mine = self.updates()
        mine.look()
        self.wait(mine, "")
        mine.choose(auto=True)
        self.wait(mine, "")
        # It is said once, and not tried again by itself.
        last = self.notes()["last"]
        self.assertEqual((last["what"], last["from"], last["to"], last["ok"], mine.why), ("update", __version__, NEW, False, ""))
        self.assertIn("does not start on this computer: ModuleNotFoundError: No module named 'a_module_that_nobody_has'", last["why"])
        self.assertTrue(mine.has_failed())
        self.assertEqual((mine._wanted(NEW), mine.leave(), mine.at_the_end()), (False, False, ""))
        self.assertEqual(install.installed_version(mine.where.app), __version__)
        self.assertFalse([p for p in mine.where.folder.iterdir() if p.is_dir()])
        self.github.has(self.zip)  # by hand it can be tried again, and what was wrong before is no news then
        mine.look()
        self.wait(mine, "")
        mine.get()
        self.wait(mine)
        self.assertEqual(self.notes()["last"], {})

    def test_zips_that_are_no_release(self):
        folder = self.root / "zips"
        folder.mkdir()

        def pack(*files, link=""):
            path = folder / f"roodini-photocraft-{NEW}.zip"
            with zipfile.ZipFile(path, "w") as z:
                for name in files:
                    info = zipfile.ZipInfo(name)
                    if name == link:
                        info.create_system, info.external_attr = 3, (stat.S_IFLNK | 0o777) << 16
                    z.writestr(info, "x")
            return path

        top = f"roodini-photocraft-{NEW}/"
        for files, link in ((("../out.txt",), ""), ((top + "../../out.txt",), ""), (("/out.txt",), ""), ((top + "a:b.txt",), ""),
                            (("other/file.txt",), ""), ((top + "link",), top + "link"), ((top + "README.md",), ""), ((), "")):
            wrong = "is not Roodini" if files in ((), (top + "README.md",)) else "holds a link" if link else "holds a file that may not be there"
            with self.subTest(files), self.assertRaisesRegex(OSError, wrong):
                updates.unpack(pack(*files, link=link), folder, NEW)
            self.assertEqual([p.name for p in folder.iterdir()], [f"roodini-photocraft-{NEW}.zip"])
        self.assertFalse((self.root / "out.txt").exists())
        with patch.object(updates, "LARGEST", 0), self.assertRaisesRegex(OSError, "far too large"):
            updates.unpack(pack(top + "README.md"), folder, NEW)
        (folder / f"roodini-photocraft-{NEW}.zip").write_bytes(b"no zip")
        with self.assertRaisesRegex(OSError, "could not be unpacked"):
            updates.unpack(folder / f"roodini-photocraft-{NEW}.zip", folder, NEW)
        (folder / f"roodini-photocraft-{NEW}.zip").write_bytes(self.zip)
        self.assertEqual(install.installed_version(updates.unpack(folder / f"roodini-photocraft-{NEW}.zip", folder, NEW)), NEW)
        with zipfile.ZipFile(io.BytesIO(self.zip)) as z, zipfile.ZipFile(folder / f"roodini-photocraft-{NEW}.zip", "w") as less:
            for info in z.infolist():
                if info.filename != top + "roodini_photocraft/updates.py":
                    less.writestr(info, z.read(info))
        with self.assertRaisesRegex(OSError, "is not Roodini"):  # it could not go on from there
            updates.unpack(folder / f"roodini-photocraft-{NEW}.zip", folder, NEW)
        for inside, wrong in ((top, "holds a file that may not be there"), ("roodini-photocraft-98.0.0/", "is not Roodini 98.0.0")):
            with zipfile.ZipFile(io.BytesIO(self.zip)) as z, zipfile.ZipFile(folder / "roodini-photocraft-98.0.0.zip", "w") as other:
                for name in z.namelist():
                    other.writestr(inside + name.removeprefix(top), z.read(name))
            with self.subTest(inside), self.assertRaisesRegex(OSError, wrong):  # it calls itself another version
                updates.unpack(folder / "roodini-photocraft-98.0.0.zip", folder, "98.0.0")

    def test_stop_keeps_what_is_here(self):
        mine = self.updates()
        mine.look()
        self.wait(mine, "")

        def patient(_url, _file, _size, _sha, *, cancel, **_more):
            while not cancel():
                time.sleep(0.01)
            raise updates.downloads.DownloadError("cancelled", "paused")

        with patch.object(updates.downloads, "patient", patient):
            mine.get()
            mine.stop()
            self.wait(mine, "")
        self.assertEqual(mine.why, "")

        def starts(_folder, _version):
            mine.stop()  # pressed when it was loaded already: it stays here, and nothing goes on by itself
            return ""

        then = []
        with patch.object(updates, "starts", starts):
            mine.get(then=lambda: then.append(1))
            self.wait(mine)
        self.assertEqual(then, [])


class Installs(Case):
    """The helper, as Roodini starts it when it ends."""

    def ready(self, where="installed", data=None):
        if data is not None:
            self.github.has(data)
        mine = self.updates(where)
        mine.look()
        self.wait(mine, "")
        mine.get()
        self.wait(mine)
        return mine

    def hand_over(self, mine, *, ends=True, seconds=180.0):
        """This process is the Roodini that ends. Returns what the helper ended with."""
        started = []
        real = subprocess.Popen

        def popen(*args, **kwargs):
            started.append(real(*args, **kwargs))
            return started[-1]

        with patch.object(updates.subprocess, "Popen", popen):
            self.assertTrue(mine.hand_over())
        self.assertTrue(held(self.profile / updates.HELPS) or started[0].poll() is not None)  # it says so before this one ends
        if ends:
            mine._held.close()
        code = started[0].wait(seconds)
        mine._held.close()
        return code

    @contextlib.contextmanager
    def as_the_new_one(self):
        """What the new version's own code sees."""
        with patch.object(updates, "__version__", NEW), patch.object(updates.newer, "__defaults__", (NEW,)):
            yield

    def log(self):
        return (self.profile / updates.LOG).read_text(encoding="utf-8", errors="replace")

    def test_one_installed_version_and_the_way_back(self):
        mine = self.ready()
        app, folder = mine.where.app, mine.where.folder
        self.assertFalse(held(self.profile / updates.LEAVING))
        self.assertTrue(mine.leave())
        self.assertTrue(held(self.profile / updates.LEAVING))  # whoever opens Roodini from now on waits for the update
        self.assertFalse(mine.get())  # nothing else is begun now
        self.assertEqual(self.hand_over(mine), 0, self.log())
        self.assertEqual(install.installed_version(app), NEW)
        last = self.notes()["last"]
        self.assertEqual((last["what"], last["from"], last["to"], last["ok"], last["why"]), ("update", __version__, NEW, True, ""))
        self.assertEqual([p.name for p in folder.iterdir()], [updates.PREVIOUS])
        self.assertEqual(install.installed_version(folder / updates.PREVIOUS), __version__)
        self.assertFalse(app.with_name("app.old").exists() or app.with_name("app.new").exists())
        if sys.platform == "win32":
            self.assertEqual((app / install.BOOT).read_text(encoding="utf-8"), install.BOOT_TEXT)
            self.assertEqual((app / install.LAID_DOWN).read_text(encoding="utf-8"), install.LAID_DOWN_TEXT)
            self.assertEqual((app / install.UNINSTALL_BOOT).read_text(encoding="utf-8"), install.UNINSTALL_TEXT)
        self.assertNotIn("Traceback", self.log())

        # The new one runs, and the person wants the old one back.
        with self.as_the_new_one():
            new = updates.Updates(self.profile, updates.place(app))
            self.assertEqual((new.newest, new.previous(), new.phase), (None, __version__, ""))
            self.assertTrue(new.go_back())
            self.assertEqual(self.hand_over(new), 0, self.log())
        self.assertEqual(install.installed_version(app), __version__)
        notes = self.notes()
        self.assertEqual((notes["last"]["what"], notes["last"]["to"], notes["left"]), ("back", __version__, NEW))
        self.assertEqual(list(folder.iterdir()), [])
        back = updates.Updates(self.profile, updates.place(app))
        back.look()
        self.wait(back, "")
        self.assertEqual((back.newest.version, back.tells, back.previous()), (NEW, "", ""))  # it is there, and nobody is asked again

    def test_a_version_that_does_not_come_up(self):
        """It can be loaded, but closes while it starts. The one before it comes back, opens, and says so."""
        mine = self.ready()
        app = mine.where.app
        self.assertFalse(mine.first_run)
        self.assertFalse(mine.undo("no update brought it"))
        mine.leave()
        self.assertEqual(self.hand_over(mine), 0, self.log())
        with self.as_the_new_one():
            for clicked, opens in ((False, "again"), (True, "always")):  # nobody opens what the person has closed
                new = updates.Updates(self.profile, updates.place(app))
                self.assertTrue(new.first_run)
                begun = []
                with patch.object(updates.subprocess, "Popen", lambda args, begun=begun, **_more: begun.append(args) or GONE):
                    self.assertTrue(new.undo("Łucja's screen is odd", clicked=clicked))
                new._held.close()
                self.assertEqual(begun[0][begun[0].index("--open") + 1], opens)
            words = begun[0][begun[0].index("back"):]
            with patch.object(updates, "open_again") as opened, patch.object(updates.starting, "show") as shown:
                self.assertEqual(updates.main(words), 0)
            opened.assert_called_once_with(app, self.profile, always=True, join=False)  # whoever opened Roodini waits for it
            shown.assert_called_once()
        self.assertEqual(install.installed_version(app), __version__)
        old = updates.Updates(self.profile, updates.place(app))
        last = self.notes()["last"]
        self.assertEqual((last["what"], last["from"], last["to"], last["ok"]), ("update", __version__, NEW, False))
        self.assertEqual(last["why"], "The new version closed again while it was starting: Łucja's screen is odd")
        self.assertTrue(old.has_failed())
        self.assertFalse(old.first_run)
        old.choose(auto=True)
        self.wait(old)
        self.assertEqual((old.newest.version, old.tells, old.at_the_end()), (NEW, "", ""))  # it is not tried again by itself

    def starts_like_this(self, root, code):
        """The program in ``root`` only notes that it was started, and ends with ``code``."""
        main = root / "roodini_photocraft" / "__main__.py"
        main.write_text(main.read_text(encoding="utf-8").replace('\nif __name__ == "__main__":', f"""

def main(argv=None):
    with open({str(self.root / "starts.jsonl")!r}, "a", encoding="utf-8") as f:
        f.write(json.dumps([__version__, sys.argv[1:]]) + "\\n")
    os._exit({code})  # nobody hears why


if __name__ == "__main__":"""), encoding="utf-8")

    def test_a_version_that_ends_without_a_word(self):
        """As when Windows ends a program that has crashed. Nobody clicks for anything: it is opened once more, and then the one
        before comes back into the PhotoCraft that is still open."""
        file = self.root / "starts.jsonl"
        broken = release(self.root, change=lambda root: self.starts_like_this(root, 9))
        write_json(self.profile / "start.json", {"state": "there", "port": self.github.server_address[1], "at": 1.0, "pid": 1})
        _home, live = self.kept()
        for where in (self.installed(), updates.place(live)):
            with self.subTest(kept=where.layout is not None):
                old = where.app if where.layout is None else live
                self.starts_like_this(old, 0)
                mine = self.ready(where, data=broken)
                self.assertTrue(mine.leave())
                self.assertEqual(self.hand_over(mine), 0, self.log())
                end = time.monotonic() + 60
                while (not file.exists() or len(file.read_text().splitlines()) < 3) and time.monotonic() < end:
                    time.sleep(0.05)
                *new, (back, words) = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]
                self.assertEqual((new, back, words[:-1]), ([[NEW, ["--join"]]] * 2, __version__, ["--port"]), self.log())
                self.assertNotEqual(int(words[-1]), self.github.server_address[1])
                notes = read_json(where.home / install.UPDATED)
                self.assertEqual((notes["last"]["ok"], notes["last"]["to"], notes["left"]), (False, NEW, NEW))
                self.assertEqual(notes["last"]["why"], "The new version closed again while it was starting: it did so twice, and gave no reason.")
                if where.layout is None:
                    self.assertEqual(install.installed_version(where.app), __version__)
                else:
                    self.assertEqual(versions.layout(live).starts, __version__)
                while [p.name for p in where.folder.iterdir()] and time.monotonic() < end:
                    time.sleep(0.05)
                self.assertEqual([p.name for p in where.folder.iterdir()], [])  # whoever is the last tidies up
                self.assertNotIn("Traceback", self.log())
                file.unlink()
                (self.profile / updates.LOG).unlink()
                (self.profile / updates.NOTES).unlink()

    def test_a_version_that_does_not_come_up_and_no_helper_either(self):
        """Opened again, it would go round in a circle."""
        mine = self.ready()
        mine.leave()
        self.assertEqual(self.hand_over(mine), 0, self.log())
        with self.as_the_new_one():
            new = updates.Updates(self.profile, updates.place(mine.where.app))
            with patch.object(updates.subprocess, "Popen", side_effect=OSError(12, "Cannot allocate memory")), patch.object(updates, "_open") as opened:
                self.assertFalse(new.undo("no toolbars"))
            opened.assert_not_called()
            self.assertFalse(held(self.profile / updates.LEAVING))

    def test_a_computer_that_is_too_slow_for_the_last_look(self):
        """Loaded once more in its place, the new one takes more than three minutes. Nothing is wrong with it: another day."""
        app = self.installed().app
        kept = self.root / "home" / "app"
        live = kept / versions.VERSIONS / __version__
        live.parent.mkdir(parents=True)
        install.copy_version(live)
        (kept / versions.LAUNCHER).write_text(versions.launcher_text(__version__, ".versions/0.1.0"), encoding="utf-8")
        for folder in (app, kept):
            (folder.parent / updates.FOLDER).mkdir()  # where the new one was loaded
            before = self.files(folder)
            with self.subTest(folder.parent.name), self.as_the_new_one(), patch.object(updates, "starts", return_value=updates.SLOW), \
                    patch.object(updates, "whole", return_value=True), patch.object(install, "_all_there", return_value=True):
                self.assertEqual(updates.main(["update", "--app", str(folder), "--old", __version__, "--profile", str(self.profile)]), 1)
                notes = read_json(folder.parent / install.UPDATED)
                self.assertEqual((notes["last"]["ok"], notes["last"]["why"], notes.get("left")), (False, updates.SLOW, None))
                self.assertEqual(self.files(folder), before)

    def test_a_version_that_has_been_up_stays(self):
        mine = self.ready()
        mine.leave()
        self.assertEqual(self.hand_over(mine), 0, self.log())
        with self.as_the_new_one():
            new = updates.Updates(self.profile, updates.place(mine.where.app))
            with patch.object(updates, "FIRST", 0.01), patch.dict(os.environ, ROODINI_NO_UPDATES="1"):
                new.watch()
                end = time.monotonic() + 30
                while "ran" not in self.notes() and time.monotonic() < end:
                    time.sleep(0.01)
            again = updates.Updates(self.profile, updates.place(mine.where.app))
            self.assertFalse(again.first_run)
            self.assertEqual((self.notes()["ran"], again._wanted(NEW), again._wanted("99.1.1")), (NEW, False, True))
            self.assertFalse(again.undo("something else"))
            self.assertEqual((again.leaving, again.previous()), ("", __version__))

    def test_a_kept_version_that_does_not_come_up(self):
        write_json(self.profile / "start.json", {"state": "joins", "port": 4711})
        self.enter(patch.object(main, "free_port", lambda first: first))
        home, live = self.kept()
        launcher = live.parents[1] / versions.LAUNCHER
        before = launcher.read_bytes()
        mine = self.ready(updates.place(live))
        mine.leave()
        self.assertEqual(self.hand_over(mine), 0, self.log())
        self.assertNotEqual(launcher.read_bytes(), before)
        with self.as_the_new_one():
            new = updates.Updates(self.profile, updates.place(live.with_name(NEW)))
            begun = []
            with patch.object(updates.versions, "go_back", side_effect=PermissionError(13, "somebody has it")), self.assertRaises(PermissionError):
                new.undo("no such thing")  # a message says so then, and the next start does not wait behind it
            self.assertFalse(held(self.profile / updates.LEAVING))
            self.assertEqual((launcher.read_bytes() == before, new.first_run), (False, True))
            notes, icon = self.notes(), [sys.executable, str(launcher)]
            for clicked, is_open, opens in ((False, False, []),  # PhotoCraft was closed, and nobody waits for it
                                            (True, False, [icon]), (False, True, [[*icon, "--port", "4712"]])):
                if launcher.read_bytes() == before:  # it is there again
                    time.sleep(1.1)  # what is kept for going back is named after the second
                    versions.switch_to(versions.layout(live), NEW)
                    time.sleep(1.1)
                    write_json(home / install.UPDATED, notes)
                    begun.clear()
                new = updates.Updates(self.profile, updates.place(live.with_name(NEW)))
                def starts(args, **_more):
                    self.assertFalse(held(self.profile / updates.LEAVING))  # should it not start, a message says so, and stands there
                    begun.append(args)
                    return GONE

                with patch.object(updates.subprocess, "Popen", starts), \
                        patch.object(main, "port_open", lambda port, is_open=is_open: is_open and port == 4711):
                    self.assertTrue(new.undo("no such thing", clicked=clicked))
                self.assertEqual((begun, launcher.read_bytes() == before), (opens, True))
        self.assertFalse(held(self.profile / updates.LEAVING))  # the one before is not kept waiting
        notes = self.notes()
        self.assertEqual((notes["last"]["what"], notes["last"]["from"], notes["last"]["to"], notes["last"]["ok"], notes["left"]),
                         ("update", __version__, NEW, False, NEW))
        self.assertTrue(updates.Updates(self.profile, updates.place(live)).has_failed())
        self.assertEqual(json.loads((home / versions.RECEIPT).read_text(encoding="utf-8"))["version"], __version__)

    def notes_of(self, where):
        return json.loads((where.home / install.UPDATED).read_text(encoding="utf-8"))

    def test_two_bring_the_one_before_back(self):
        """The helper that looks on, and the person's own click. One of them did it, and the other ran the bad version on."""
        _home, live = self.kept()
        launcher = live.parents[1] / versions.LAUNCHER
        before = launcher.read_bytes()
        for where in (updates.place(live), self.installed()):
            with self.subTest(kept=where.layout is not None):
                mine = self.ready(where)
                mine.leave()
                self.assertEqual(self.hand_over(mine), 0, self.log())
                with self.as_the_new_one():
                    place = updates.Place(where.app, versions.layout(live.with_name(NEW)) if where.layout else None)
                    one, other = updates.Updates(self.profile, place), updates.Updates(self.profile, place)
                    self.assertTrue(one.first_run and other.first_run)
                    lock = hold(self.profile / updates.LEAVING, 0)
                    with patch.object(updates.subprocess, "Popen") as popen:
                        self.assertTrue(other.undo("while the first is at it"))
                        lock.close()
                        lock = hold(self.profile / updates.HELPS, 0)
                        self.assertTrue(other.undo("the first has ended, and its helper has just begun"))
                        self.assertFalse(held(self.profile / updates.LEAVING))
                        lock.close()
                        popen.assert_not_called()
                        self.assertTrue(one.first_run and not one.undone(0.0))
                        last = {**one.notes["last"], "ok": False, "at": time.time()}
                        write_json(where.home / install.UPDATED, {"last": last})  # and now it is done
                        self.assertTrue(other.undo("a moment later"))
                        popen.assert_not_called()
                    self.assertFalse(held(self.profile / updates.LEAVING))
                    again = updates.Updates(self.profile, place)
                    self.assertEqual((again.undone(last["at"] - 1), again.undone(last["at"] + 1)), (True, False))
                    again.notes["last"] = {**last, "at": time.time() + 900}  # the clock was wrong then: one start opened the next for ever
                    self.assertFalse(again.undone(0.0))
                    one.notes["last"] = {**last, "ok": True}
                    one.is_up()  # it was up all the time, and knows nothing of it
                    self.assertEqual(self.notes_of(where)["last"], last)
                    write_json(where.home / install.UPDATED, {"last": {**last, "ok": True}})
                    one = updates.Updates(self.profile, updates.Place(where.app, dataclasses.replace(place.layout, previous=None) if place.layout else None))
                    if place.layout is None:
                        for begins in (False, True):  # the helper: it waits for the end of this one, whose files it moves
                            with patch.object(one, "hand_over", return_value=begins):
                                self.assertEqual(one.undo("it does not come up"), begins)
                            self.assertEqual(held(self.profile / updates.LEAVING), begins)
                        one._held.close()
                        shutil.rmtree(where.folder / updates.PREVIOUS)
                    self.assertFalse(one.undo("nothing is kept"))  # and nobody waits for it
                    self.assertFalse(held(self.profile / updates.LEAVING))
        self.assertNotEqual(launcher.read_bytes(), before)

    def test_a_helper_that_does_not_start(self):
        """The toolbars are gone by then: this version opens again, and says why. No memory left, or a virus scanner."""
        mine = self.ready()
        for start, why in ((Mock(side_effect=OSError(12, "Cannot allocate memory")), "Cannot allocate memory"),
                           (Mock(return_value=SimpleNamespace(poll=lambda: 1)), "it ended with 1")):
            with self.subTest(why):
                mine._note(last={})
                self.assertTrue(mine.leave())
                with patch.object(updates.subprocess, "Popen", start), patch.object(updates, "_open") as opened:
                    self.assertFalse(mine.hand_over(bars=True))
                opened.assert_called_once()
                self.assertEqual(opened.call_args.args, (mine.where.app,))
                for is_open, running in ((True, None), (False, None), (True, {"pid": 7})):  # closed, or opened by hand, between two tries
                    with patch.object(updates, "_still_open", return_value=is_open), patch.object(main, "running_companion", return_value=running):
                        self.assertEqual(opened.call_args.kwargs["still"](), is_open and running is None)
                self.assertFalse(held(self.profile / updates.LEAVING))  # the one that opens does not wait for ever
                old = updates.Updates(self.profile, mine.where)
                self.assertEqual((old.has_failed(), old.notes["last"]["to"], old.phase, old.notes.get("left")), (True, NEW, "ready", None))
                self.assertIn(why, old.notes["last"]["why"])
                mine.leaving = ""
        with patch.object(updates.subprocess, "Popen", side_effect=OSError(12, "Cannot allocate memory")), patch.object(updates, "_open") as opened, \
                patch.object(mine, "get"):
            mine._note(last={})
            mine.choose(auto=True)  # by itself, when PhotoCraft closes: nobody waits for it, and it is tried again the next time
            self.assertFalse(mine.hand_over())
        opened.assert_not_called()
        self.assertEqual(self.notes()["last"], {})

    @unittest.skipUnless(sys.platform == "win32", "elsewhere a folder moves whoever works in it")
    def test_another_program_works_in_the_folder(self):
        """A window that somebody opened there, for example. File by file it would go, and a computer that goes off in the middle of
        that would leave a mixture. So nothing is changed, and the next time it is tried again."""
        mine = self.ready()
        app = mine.where.app
        before = self.files(app)
        other = subprocess.Popen([sys.executable, "-c", "input()"], cwd=app, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 creationflags=install.NO_WINDOW)
        self.addCleanup(other.wait, 60)
        self.addCleanup(other.stdin.close)
        mine.leave()
        self.assertEqual(self.hand_over(mine), 1, self.log())
        self.assertEqual(self.files(app), before)
        self.assertEqual(sorted(p.name for p in app.parent.iterdir()), ["app", updates.FOLDER, install.UPDATED])
        notes = self.notes()
        self.assertEqual((notes["last"]["why"], notes.get("left")), (updates.IN_USE, None))

    @staticmethod
    def files(app):
        return {file.relative_to(app).as_posix(): file.read_bytes() for file in app.rglob("*") if file.is_file() and file.suffix != ".pyc"}

    def test_folders_that_change_places(self):
        fresh, dest, aside = (self.root / name for name in ("fresh", "dest", "aside"))
        real, refused = Path.rename, []

        def rename(path, to):
            if path in refused:
                refused.remove(path)
                raise PermissionError(13, "somebody looks at it")
            return real(path, to)

        def lay():
            for folder in (fresh, dest, aside):
                shutil.rmtree(folder, ignore_errors=True)
            for folder in (fresh, dest):
                folder.mkdir()
                (folder / "it").write_text(folder.name)

        with patch.object(Path, "rename", rename), patch.object(sys, "platform", "win32"):
            for refuses in ([], [dest], [dest, dest], [fresh], [fresh, dest, fresh]):
                with self.subTest(refuses):
                    lay()
                    refused[:] = refuses
                    install.trade(fresh, dest, aside)
                    self.assertEqual(((dest / "it").read_text(), (aside / "it").read_text(), fresh.exists()), ("fresh", "dest", False))
            for refuses in ([dest] * 99, [fresh] * 99, [fresh] * 99 + [aside] * 99):  # it does not end
                with self.subTest(refuses[0].name, times=len(refuses)):
                    lay()
                    refused[:] = refuses
                    with self.assertRaises(PermissionError):
                        install.trade(fresh, dest, aside, patience=0.6)
                    self.assertEqual(((dest / "it").read_text(), (fresh / "it").read_text()), ("dest", "fresh"))
            there = []
            with patch.object(install.time, "sleep", lambda _s: there.append(dest.is_dir())):
                lay()
                refused[:] = [fresh] * 5
                install.trade(fresh, dest, aside)
            self.assertEqual(there, [True] * 5)  # while it waits the program is where it was: a computer may go off
        lay()
        shutil.rmtree(dest)
        install.trade(fresh, dest, aside)  # nothing was there
        self.assertEqual(((dest / "it").read_text(), aside.exists()), ("fresh", False))

    def test_a_computer_that_went_off_meanwhile(self):
        """The new version is in its place, and the helper has not come to an end."""
        mine = self.ready()
        app, folder = mine.where.app, mine.where.folder
        mine.leave()
        self.assertEqual(self.hand_over(mine), 0, self.log())
        for off in (True, False):
            (folder / updates.PREVIOUS).rename(folder / updates.BEFORE)
            with self.subTest(off=off), self.as_the_new_one():
                held = hold(self.profile / updates.LEAVING, 0) if not off else None
                new = updates.Updates(self.profile, updates.place(app))
                if off:
                    self.assertEqual((new.previous(), new.first_run), (__version__, True))  # it can still go back
                    self.assertFalse((folder / updates.BEFORE).exists())
                else:
                    self.assertEqual(new.previous(), "")  # a helper is just at work: nobody touches its folders
                    self.assertTrue((folder / updates.BEFORE).exists())
                    held.close()
        (folder / updates.BEFORE / "roodini_photocraft" / "__init__.py").write_text(f'__version__ = "{NEW}"\n', encoding="utf-8")
        with self.as_the_new_one():
            self.assertEqual(updates.Updates(self.profile, updates.place(app)).previous(), "")
        self.assertEqual(list(folder.iterdir()), [])

    def test_one_that_starts_only_beside_the_program(self):
        """It is loaded once more where it belongs."""
        def broken(root):
            file = root / "roodini_photocraft" / "updates.py"
            text = file.read_text(encoding="utf-8")
            old = "    import importlib.util\n\n    import PIL._imaging"
            self.assertEqual(text.count(old), 1)
            file.write_text(text.replace(old, "    if Path(__file__).parents[2].name != FOLDER:\n        raise OSError('not in here')\n" + old),
                            encoding="utf-8")

        with tempfile.TemporaryDirectory() as folder:
            data = release(folder, change=broken)
        home, live = self.kept()
        for where, app in ((updates.place(live), home / "app"), (None, None)):
            with self.subTest(kept=where is not None):
                (self.profile / updates.NOTES).unlink(missing_ok=True)
                mine = self.ready(where or "installed", data)
                app = app or mine.where.app
                before = self.files(app)
                mine.leave()
                self.assertEqual(self.hand_over(mine), 1, self.log())
                self.assertEqual(self.files(app), before)
                notes = self.notes()
                self.assertEqual((notes["last"]["why"], notes["left"]), ("The new version does not start on this computer: OSError: not in here", NEW))
                self.assertEqual(list(mine.where.folder.iterdir()), [])

    def test_a_version_before_that_does_not_start_any_more(self):
        mine = self.ready()
        app, kept = mine.where.app, mine.where.folder / updates.PREVIOUS
        mine.leave()
        self.assertEqual(self.hand_over(mine), 0, self.log())
        (kept / "roodini" / "app.py").rename(kept / "roodini" / "elsewhere.py")
        with self.as_the_new_one():
            self.assertEqual(updates.Updates(self.profile, updates.place(app)).previous(), "")  # half of it is no version
        (kept / "roodini" / "elsewhere.py").rename(kept / "roodini" / "app.py")
        (kept / "roodini" / "config.py").unlink()
        before = self.files(app)
        with self.as_the_new_one():
            new = updates.Updates(self.profile, updates.place(app))
            self.assertFalse(new.undo("going back is not undone") if new.notes["last"].update(what="back") else False)
            self.assertTrue(new.go_back())
            self.assertEqual(self.hand_over(new), 1, self.log())
            self.assertEqual(self.files(app), before)
            last = self.notes()["last"]
            self.assertEqual((last["what"], last["from"], last["ok"]), ("back", NEW, False))
            self.assertIn(f"Roodini {__version__} does not start any more", last["why"])
            again = updates.Updates(self.profile, updates.place(app))
            self.assertEqual((again.previous(), again.has_failed()), (__version__, True))

    def test_going_back_that_is_refused(self):
        """The new version does not come up, and somebody works in its folder. Opened again it would only go round in a circle. Its
        next start tries it once more."""
        mine = self.ready()
        app = mine.where.app
        mine.leave()
        self.assertEqual(self.hand_over(mine), 0, self.log())
        words = ["back", "--app", str(app), "--old", NEW, "--profile", str(self.profile), "--open", "always", "--why", "It is broken."]
        with self.as_the_new_one(), patch.object(updates.starting, "show"), patch.object(updates, "open_again") as opened, \
                patch("roodini_photocraft.__main__.tell") as tell, contextlib.redirect_stderr(io.StringIO()):
            before = self.notes()
            for wrong, said in ((RuntimeError(updates.IN_USE), updates.IN_USE), (OSError(28, "No space left on device"), "No space left on device")):
                with patch.object(updates, "put_back", side_effect=wrong):
                    self.assertEqual(updates.main(words), 1)
                self.assertIn(said, tell.call_args.args[1])
            with patch.object(updates, "change", side_effect=ZeroDivisionError("nobody thought of that")):
                self.assertEqual(updates.main(words), 1)
            self.assertIn(updates.LOG, tell.call_args.args[1])
            opened.assert_not_called()
            self.assertEqual(self.notes(), before)
            self.assertTrue(updates.Updates(self.profile, updates.place(app)).first_run)
            tell.reset_mock()
            self.assertEqual(updates.main(words), 0)
            tell.assert_not_called()
            opened.assert_called_once_with(app, self.profile, always=True, join=False)
        self.assertEqual(install.installed_version(app), __version__)

    def test_a_folder_that_knows_no_locks(self):
        mine = self.ready()
        with patch.object(shared_files, "_claim", return_value=None), patch.object(updates.subprocess, "Popen", return_value=GONE) as popen:
            self.assertTrue(mine.leave())
            self.assertTrue(held(self.profile / updates.LEAVING))
            self.assertTrue(mine.hand_over())
            popen.assert_called_once()
            mine._held.close()

    def test_files_that_go_after_the_last_look(self):
        mine = self.ready()
        app = mine.where.app
        before = self.files(app)
        self.assertTrue(mine.leave())
        (mine._fresh(mine.newest) / "roodini_photocraft" / "static" / "index.html").unlink()
        self.assertEqual(self.hand_over(mine), 1, self.log())
        self.assertEqual((self.notes()["last"]["why"], self.files(app) == before), (updates.NOT_WHOLE, True))

    def test_a_starter_that_is_not_the_one_that_was_looked_at(self):
        _home, live = self.kept()
        where = versions.layout(live)
        with self.assertRaisesRegex(ValueError, "is not complete"):
            versions.switch_to(where, NEW)
        shutil.copytree(live, live.with_name(NEW))
        before = where.launcher.read_bytes()
        where.launcher.write_text(versions.launcher_text("0.2.0", f"{versions.VERSIONS}/0.1.0"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "starter changed meanwhile"):
            versions.switch_to(where, NEW)
        where.launcher.write_bytes(before)
        versions.switch_to(where, NEW)
        self.assertNotEqual(where.launcher.read_bytes(), before)

    def test_going_back_is_not_undone(self):
        mine = self.updates()
        mine._note(last={"what": "back", "from": NEW, "to": __version__, "ok": True, "why": ""})
        kept = mine.where.folder / updates.PREVIOUS
        (kept / "roodini").mkdir(parents=True)
        (kept / "roodini" / "app.py").write_text("")
        (kept / "roodini_photocraft").mkdir()
        (kept / "roodini_photocraft" / "__init__.py").write_text('__version__ = "0.1.0"\n')
        self.assertEqual((mine.previous(), mine.first_run, mine.undo("it does not come up")), ("0.1.0", True, False))
        (kept / "roodini_photocraft" / "__init__.py").write_text(f'__version__ = "{NEW}"\n')
        self.assertEqual(mine.previous(), "")  # a newer one is not the one before
        (kept / "roodini_photocraft" / "__init__.py").write_text('__version__ = "0.1.0"\n')
        with patch.object(updates.shutil, "copytree", side_effect=shutil.Error([("a", "b", "[Errno 28] No space left on device")])), \
                self.assertRaisesRegex(OSError, r"^\[Errno 28\] No space left on device$"):
            mine.go_back()
        self.assertEqual((mine.leaving, held(self.profile / updates.LEAVING)), ("", False))
        lock = hold(self.profile / updates.LEAVING, 0)
        with self.assertRaisesRegex(OSError, "Another update of Roodini is at work"):
            mine.go_back()
        lock.close()

    def kept(self):
        """(home, the running version's folder), as the release scripts lay them out."""
        home = self.root / "home"
        live = home / "app" / versions.VERSIONS / __version__
        live.parent.mkdir(parents=True)
        install.copy_version(live)
        (home / "app" / versions.LAUNCHER).write_text(versions.launcher_text(__version__, f"{versions.VERSIONS}/0.1.0"), encoding="utf-8")
        (home / versions.RECEIPT).write_text(json.dumps({"version": __version__, "shortcuts": ["a.lnk"]}), encoding="utf-8")
        return home, live

    def test_several_kept_versions(self):
        """As the release scripts lay them out: the new one lies beside the others, and the launcher starts it."""
        home = self.root / "home"
        app = home / "app"
        live = app / versions.VERSIONS / __version__
        live.parent.mkdir(parents=True)
        install.copy_version(live)
        self.assertFalse((live / install.SETUP_BOOT).exists())  # beside it, trouble would open the installer's window
        launcher = app / versions.LAUNCHER
        launcher.write_text(versions.launcher_text(__version__, f"{versions.VERSIONS}/0.1.0"), encoding="utf-8")
        (home / places.PROFILE_NOTE).write_text(f"{self.profile}\n", encoding="utf-8")
        receipt = {"version": __version__, "shortcuts": ["a.lnk"], "backup": "elsewhere"}
        (home / versions.RECEIPT).write_text(json.dumps(receipt), encoding="utf-8")
        before = launcher.read_bytes()
        mine = self.ready(updates.place(live))
        self.assertIsNotNone(mine.where.layout)
        self.assertTrue(mine.leave())
        self.assertEqual(self.hand_over(mine), 0, self.log())
        where = versions.layout(app / versions.VERSIONS / NEW)
        self.assertEqual((where.starts, where.previous, where.running), (NEW, __version__, NEW))
        self.assertEqual((where.backup / versions.LAUNCHER).read_bytes(), before)
        record = json.loads((home / versions.RECEIPT).read_text(encoding="utf-8"))
        self.assertEqual((record["version"], record["previous_version"], record["shortcuts"]), (NEW, __version__, ["a.lnk"]))
        self.assertEqual(record["launcher_sha256"], hashlib.sha256(launcher.read_bytes()).hexdigest())
        for name, digest in record["sha256"].items():
            self.assertEqual(hashlib.sha256((app / versions.VERSIONS / NEW / name).read_bytes()).hexdigest(), digest)
        self.assertTrue(live.is_dir())
        self.assertEqual(list((home / updates.FOLDER).iterdir()), [])
        # Whatever runs from there knows its home and its settings, wherever they are.
        code = ("import sys; sys.path.insert(0, sys.argv[1]); from roodini_photocraft import install, places, profiles; "
                "sys.stdout.reconfigure(encoding='utf-8'); print(profiles.default_profile(), places.kept_home(), sep='|')")
        said = subprocess.run([sys.executable, "-B", "-c", code, str(app / versions.VERSIONS / NEW)], capture_output=True, timeout=120)
        self.assertEqual(said.stdout.decode("utf-8").strip().split("|"), [str(self.profile), str(home)], said.stderr[-600:])
        # The launcher starts the new one's own code.
        said = subprocess.run([sys.executable, "-B", str(launcher), "--help"], capture_output=True, timeout=120, cwd=self.root)
        self.assertEqual(said.returncode, 0, said.stderr.decode("utf-8", "replace")[-600:])
        kept = versions.go_back(where)  # Help and shortcuts > Go back
        self.assertEqual(launcher.read_bytes(), before)
        self.assertEqual(json.loads((home / versions.RECEIPT).read_text(encoding="utf-8")), receipt)
        versions.stay(versions.layout(app / versions.VERSIONS / NEW), kept)
        self.assertEqual(versions.layout(app / versions.VERSIONS / NEW).starts, NEW)

    def test_when_it_fails_the_old_version_is_back(self):
        """A virus scanner took a file as soon as it was where it belongs."""
        mine, notes = self.fails_with("        trade(staging, app, aside)\n", "    return app\n\n\ndef _all_to_disk",
                                      "    (app / 'roodini' / 'app.py').unlink()\n    return app\n\n\ndef _all_to_disk")
        self.assertEqual(notes["last"]["why"], updates.NOT_WHOLE)
        old = updates.Updates(self.profile, mine.where)
        self.assertTrue(old.has_failed())
        self.assertEqual((old.phase, old.at_the_end(), old.tells), ("", "", ""))
        old.failure_told()
        self.assertFalse(updates.Updates(self.profile, mine.where).has_failed())
        old.choose(auto=True)  # by itself it is not tried once more
        self.wait(old, "ready")
        self.assertEqual(old.at_the_end(), "")
        self.assertEqual(old.newest.version, NEW)  # by hand it is

    def fails_with(self, there, old, new):
        """An update to a version whose installer has ``new`` for ``old``. What was installed is the same afterwards, byte for
        byte."""
        def broken(root):
            file = root / "roodini_photocraft" / "install.py"
            text = file.read_text(encoding="utf-8")
            self.assertEqual((text.count(there), text.count(old)), (1, 1))
            file.write_text(text.replace(old, new), encoding="utf-8")

        with tempfile.TemporaryDirectory() as folder:
            mine = self.ready(data=release(folder, change=broken))
        app = mine.where.app
        before = {file.relative_to(app): file.read_bytes() for file in app.rglob("*") if file.is_file() and file.suffix != ".pyc"}
        mine.leave()
        self.assertEqual(self.hand_over(mine), 1, self.log())
        after = {file.relative_to(app): file.read_bytes() for file in app.rglob("*") if file.is_file() and file.suffix != ".pyc"}
        self.assertEqual(after, before)
        self.assertEqual(sorted(p.name for p in app.parent.iterdir()), ["app", updates.FOLDER, install.UPDATED])
        self.assertEqual(list(mine.where.folder.iterdir()), [])
        notes = self.notes()
        self.assertEqual((notes["last"]["ok"], notes["left"]), (False, NEW))
        return mine, notes

    def test_a_full_drive_changes_nothing(self):
        _mine, notes = self.fails_with(
            "def _gather(", "            shutil.copy2(file, staging / \"models\" / file.name)\n",
            "            raise OSError(28, \"No space left on device\")\n")
        self.assertIn("No space left on device", notes["last"]["why"])
        self.assertNotIn("The new version does not start", notes["last"]["why"])

    def test_the_computer_is_switched_off(self):
        mine = self.ready()
        mine.leave()
        with patch.object(updates, "_session_ends", return_value=True), patch.object(updates.subprocess, "Popen") as popen:
            self.assertFalse(mine.hand_over())
        popen.assert_not_called()
        mine._held.close()
        # It began to while the helper was at work.
        app = mine.where.app
        before = {file: file.read_bytes() for file in app.rglob("*") if file.is_file()}
        with self.as_the_new_one(), patch.object(updates, "_session_ends", return_value=True), patch.object(install, "put_in_place") as put:
            self.assertEqual(updates.main(["update", "--app", str(app), "--old", __version__, "--profile", str(self.profile)]), 1)
        put.assert_not_called()
        self.assertEqual({file: file.read_bytes() for file in app.rglob("*") if file.is_file()}, before)
        notes = self.notes()
        self.assertEqual((notes["last"]["ok"], notes["last"]["why"], notes.get("left")), (False, updates.SHUTS_DOWN, None))
        mine = updates.Updates(self.profile, mine.where)
        self.assertFalse(mine.has_failed())
        mine.choose(auto=True)
        self.wait(mine)
        self.assertEqual(mine.at_the_end(), "update")  # the next time

    def test_by_itself_when_photocraft_closes(self):
        mine = self.updates()
        mine.choose(auto=True)
        mine.look()
        self.wait(mine, "")
        self.assertEqual((mine.tells, mine.at_the_end()), ("", ""))  # nobody is asked, and it is not here yet
        self.assertFalse(mine.hand_over())
        mine.get()
        self.wait(mine)
        self.assertEqual((mine.leaving, mine.at_the_end()), ("", "update"))
        self.assertEqual(self.hand_over(mine), 0, self.log())
        self.assertEqual(install.installed_version(mine.where.app), NEW)
        self.assertNotIn("PhotoCraft was closed", self.log())  # and nothing is opened

    def test_a_roodini_that_is_open_again_is_left_alone(self):
        mine = self.ready()
        mine.leave()
        from roodini_photocraft import brand

        class Ping(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = b'{"ok": true, "closing": false}'
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Ping)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        write_json(self.profile / "companion.json", {"pid": 1, "base": f"http://127.0.0.1:{server.server_address[1]}", "key": "k",
                                                     "header": brand.KEY_HEADER})
        self.assertEqual(self.hand_over(mine), 3, self.log())
        self.assertEqual(install.installed_version(mine.where.app), __version__)
        self.assertEqual(self.notes()["last"]["why"], updates.OPENED_AGAIN)
        self.assertEqual(updates.Updates(self.profile, mine.where).phase, "ready")  # the next time

    def test_it_waits_for_the_end_of_the_old_one_and_for_one_that_starts(self):
        mine = self.ready()
        mine.leave()
        with contextlib.ExitStack() as stack:
            started = []
            real = subprocess.Popen
            with patch.object(updates.subprocess, "Popen", lambda *a, **k: started.append(real(*a, **k)) or started[-1]):
                self.assertTrue(mine.hand_over())
            second = updates.Updates(self.profile, mine.where)
            self.assertEqual((second.leave(), second.why, second.leaving), (False, updates.ANOTHER, ""))  # one at a time
            time.sleep(3.0)
            self.assertIsNone(started[0].poll())
            self.assertEqual(install.installed_version(mine.where.app), __version__)  # it has not ended yet
            turn = hold(self.profile / "starting.lock", 5)
            self.assertIsNotNone(turn)
            stack.callback(turn.close)
            mine._held.close()
            time.sleep(3.0)
            self.assertIsNone(started[0].poll())
            self.assertEqual(install.installed_version(mine.where.app), __version__)  # and another one is just starting
        self.assertEqual(started[0].wait(120), 0, self.log())
        self.assertEqual(install.installed_version(mine.where.app), NEW)

    def test_an_installed_version_that_is_not_the_one_that_asked(self):
        """Somebody ran the installer meanwhile."""
        mine = self.ready()
        mine.leave()
        says = mine.where.app / "roodini_photocraft" / "__init__.py"
        says.write_text('__version__ = "98.0.0"\n', encoding="utf-8")
        self.assertEqual(self.hand_over(mine), 2, self.log())
        self.assertEqual(install.installed_version(mine.where.app), "98.0.0")
        self.assertIn("is not installed", self.notes()["last"]["why"])


class TheOtherHalf(Case):
    """An installed 0.55.0 does its half of every later update like this, and no release can change that any more. So all of it is
    written out here, and nothing is taken from updates.py. If one of these fails, an installed 0.55.0 cannot be updated."""

    FROM = "import sys; sys.path[:] = [p for p in sys.path if p]; sys.path.insert(0, sys.argv.pop(1)); "

    def laid_out(self):
        self.app = self.installed().app
        self.home = self.app.parent
        with zipfile.ZipFile(io.BytesIO(self.zip)) as pack:
            pack.extractall(self.home / "update")
            names = {name.removeprefix("roodini-photocraft-99.1.0/"): hashlib.sha256(pack.read(name)).hexdigest() for name in pack.namelist()}
        self.fresh = self.home / "update" / "roodini-photocraft-99.1.0"
        (self.fresh / "contents.json").write_text(json.dumps(names), encoding="utf-8")
        (self.fresh / "ready.txt").write_text("0" * 64, encoding="utf-8")

    def helper(self):
        flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {"start_new_session": True}
        helper = subprocess.Popen(
            [sys.executable, "-B", "-c", self.FROM + "from roodini_photocraft.updates import main; raise SystemExit(main(sys.argv[1:]))",
             str(self.fresh), "update", "--app", str(self.app), "--old", __version__, "--profile", str(self.profile), "--open", "again"],
            cwd=self.home, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)
        self.addCleanup(helper.wait, 60)
        self.addCleanup(helper.kill)
        return helper

    def written(self):
        found = json.loads((self.home / "updated.json").read_text(encoding="utf-8"))
        return found["last"], found.get("left")

    def test_the_line_that_names_the_version(self):
        """0.55.0 reads it out of the file, with this. Written in another way, every later version is "not Roodini 0.56.0" there."""
        line = re.search(r'''__version__\s*=\s*"([^"]+)"''', (APP / "roodini_photocraft" / "__init__.py").read_text(encoding="utf-8"))
        self.assertIsNotNone(line)
        self.assertRegex(line[1].partition("-")[0], r"^\d+\.\d+\.\d+$")
        self.assertEqual(line[1], __version__)
        for text in ('__version__: str = "1.2.3"', "__version__ = '1.2.3'", '__version__="1.2.3"'):  # from 0.55.1 on these count too
            (self.root / "roodini_photocraft").mkdir(exist_ok=True)
            (self.root / "roodini_photocraft" / "__init__.py").write_text(f'"""{updates.RELEASES}"""\n{text}\n', encoding="utf-8")
            self.assertEqual(install.installed_version(self.root), "1.2.3", text)

    def test_the_zip_as_it_is_really_built(self):
        builder = ROOT.parent / "tools" / "make_photocraft_zip.py"
        if not builder.is_file():
            self.assertFalse((ROOT.parent / ".git").exists(), "the repository has its builder")
            return  # an installed copy, or a download
        done = subprocess.run([sys.executable, "-X", "utf8", "-B", str(builder), "--out", str(self.root / "dist")], capture_output=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-600:])
        version = __version__.partition("-")[0]
        (file,) = (self.root / "dist").glob("*.zip")
        self.assertEqual(file.name, f"roodini-photocraft-{version}.zip")
        with zipfile.ZipFile(file) as pack:
            names = pack.namelist()
        self.assertEqual({name.partition("/")[0] for name in names}, {f"roodini-photocraft-{version}"})  # else it is refused
        inside = {name.partition("/")[2] for name in names}
        self.assertLessEqual({"roodini_photocraft/__init__.py", "roodini_photocraft/updates.py", "roodini/app.py"}, inside)
        self.assertFalse({"contents.json", "ready.txt"} & inside)  # 0.55.0 writes its own notes under these names: it would load for ever
        self.assertEqual(install.installed_version(updates.unpack(file, self.root / "dist", version)), version)

    def test_the_names_both_versions_use(self):
        """What starts an installed copy, and what the two leave each other. Under another name the icon leads nowhere, what was
        typed is lost, or "do not look" is forgotten."""
        self.assertEqual((install.BOOT, install.UNINSTALL_BOOT, versions.LAUNCHER),
                         ("Roodini for PhotoCraft.pyw", "Uninstall Roodini for PhotoCraft.pyw", "Roodini for PhotoCraft.pyw"))
        self.assertEqual((updates.NOTES, install.UPDATED, canvas_update.DRAFTS, bridge.PHOTO_ROOM and "exchange"),
                         ("updates.json", "updated.json", "draftsForUpdate", "exchange"))
        (self.profile / "updates.json").write_text(json.dumps({"look": False, "auto": True, "told": "1.0.0"}), encoding="utf-8")
        mine = self.updates()
        self.assertEqual((mine.looks, mine.by_itself, mine.notes["told"]), (False, False, "1.0.0"))
        self.assertIn('exchange = profile / "exchange"', (APP / "roodini_photocraft" / "__main__.py").read_text(encoding="utf-8"))  # PhotoCraft stays open and uses it

    def test_the_python_that_stays(self):
        """An update brings no other Python, and no other Pillow: whoever had the Windows download of 0.55.1 keeps these. If this
        fails because pins.json has newer ones, try the new version on those of 0.55.1 first, and then add the newer ones here."""
        pins = json.loads((ROOT / "pins.json").read_text(encoding="utf-8"))
        self.assertIn((pins["windows"]["python"], pins["windows"]["pillow"]), {("3.13.17", "13.0.0")})
        self.assertIn((pins["standalone"]["python"], pins["standalone"]["pillow"]), {("3.13.18", "13.0.0")})

    def test_it_goes_on_when_photocraft_closes(self):
        """By itself: 0.55.0 starts the helper without --open then, and waits for nothing."""
        self.laid_out()
        helper = subprocess.run(
            [sys.executable, "-B", "-c", self.FROM + "from roodini_photocraft.updates import main; raise SystemExit(main(sys.argv[1:]))",
             str(self.fresh), "update", "--app", str(self.app), "--old", __version__, "--profile", str(self.profile)],
            cwd=self.home, stdin=subprocess.DEVNULL, capture_output=True, timeout=180)
        self.assertEqual(helper.returncode, 0, helper.stdout.decode("utf-8", "replace")[-900:])
        self.assertEqual(install.installed_version(self.app), "99.1.0")
        if sys.platform == "win32":  # what the icons and the start menu open is there again
            self.assertTrue(all((self.app / name).is_file() for name in ("Roodini for PhotoCraft.pyw", "Uninstall Roodini for PhotoCraft.pyw")))

    def test_it_loads_the_new_one_once(self):
        self.laid_out()
        said = subprocess.run([sys.executable, "-B", "-c", self.FROM + "from roodini_photocraft.updates import loads; loads()", str(self.fresh)],
                              cwd=self.home / "update", capture_output=True, stdin=subprocess.DEVNULL, timeout=180)
        self.assertEqual((said.returncode, said.stdout.decode().split()[-1:]), (0, ["99.1.0"]), said.stderr.decode("utf-8", "replace")[-600:])

    def test_it_ends_and_the_new_one_goes_on(self):
        self.laid_out()
        leaving, starting = hold(self.profile / "update.lock", 0), hold(self.profile / "starting.lock", 0)
        helper = self.helper()
        end = time.monotonic() + 60
        while not held(self.profile / "update-helper.lock"):  # 0.55.0 ends when it sees this
            self.assertIsNone(helper.poll())
            self.assertLess(time.monotonic(), end)
            time.sleep(0.05)

        def it_waits():
            time.sleep(1.0)
            self.assertIsNone(helper.poll())
            self.assertEqual(install.installed_version(self.app), __version__)

        starting.close()
        it_waits()  # for the old one's end
        starting = hold(self.profile / "starting.lock", 5)
        self.assertIsNotNone(starting)
        leaving.close()
        it_waits()  # for one that is just starting
        starting.close()
        self.assertEqual(helper.wait(120), 0)
        self.assertEqual((install.installed_version(self.app), install.installed_version(self.home / "update" / "previous")), ("99.1.0", __version__))
        last, _left = self.written()
        self.assertEqual((last["what"], last["from"], last["to"], last["ok"]), ("update", __version__, "99.1.0", True))

    def test_what_it_reads_when_that_did_not_work(self):
        self.laid_out()
        (self.fresh / "roodini" / "app.py").unlink()
        self.assertEqual(self.helper().wait(120), 1)
        self.assertEqual(install.installed_version(self.app), __version__)
        last, left = self.written()
        self.assertEqual((last["what"], last["from"], last["to"], last["ok"], left), ("update", __version__, "99.1.0", False, "99.1.0"))
        self.assertIn("missing", last["why"])


class KeptHome(unittest.TestCase):
    """A home with several versions side by side may lie anywhere, and name its own folder for the settings."""

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="roodini Łucja "))).resolve()

    def test_where_it_is(self):
        self.assertEqual(places.kept_home(self.home / "app" / places.KEPT / "1.0.0"), self.home)
        for other in (self.home / "app", self.home / "other" / places.KEPT / "1.0.0", self.home / "app" / "versions" / "1.0.0"):
            self.assertIsNone(places.kept_home(other), other)
        with patch.object(places, "kept_home", return_value=self.home), patch.dict(os.environ, LOCALAPPDATA=str(self.home / "Local")):
            self.assertEqual(places.windows_home(), self.home)
            self.assertEqual(install.windows_home(), self.home)
            # OpenFill's own folder is looked for beside it, and where that always was: its AI engine may still be in use.
            self.assertEqual(places.legacy_windows_homes(), [self.home.with_name("OpenFill for PhotoCraft"), self.home / "Local" / "OpenFill for PhotoCraft"])
            self.assertEqual(len(places.legacy_windows_homes(self.home)), 1)

    def test_its_settings(self):
        note, settings = self.home / places.PROFILE_NOTE, self.home / "settings"
        self.assertIsNone(places.noted_profile(self.home))
        for text, found in ((f"\ufeff{settings}\r\n", settings), ("settings", None), ("", None), (" \n", None)):
            note.write_text(text, encoding="utf-8")
            self.assertEqual(places.noted_profile(self.home), found, text)
        note.write_bytes(b"\xff\xfe\x00")
        self.assertIsNone(places.noted_profile(self.home))
        note.write_text(str(settings), encoding="utf-8")
        with patch.object(places, "kept_home", return_value=self.home), patch.dict(os.environ):
            for name in ("ROODINI_PHOTOCRAFT_PROFILE", "OPENFILL_PHOTOCRAFT_PROFILE"):
                os.environ.pop(name, None)
            self.assertEqual((profiles.default_profile(), places.windows_profile()), (settings, settings))
            self.assertIsNone(profiles.legacy_profile(settings))  # what was copied once is not copied again
            os.environ["ROODINI_PHOTOCRAFT_PROFILE"] = str(self.home / "chosen")
            self.assertEqual(profiles.default_profile(), self.home / "chosen")
        with patch.object(places, "kept_home", return_value=None):
            self.assertNotEqual(profiles.default_profile(), settings)


class WatchesOver(Case):
    """The helper, once it has opened the new version: the update is done when that one has stayed."""

    def setUp(self):
        super().setUp()
        self.app, self.since, self.opened_at = self.root / "home" / "app", time.time(), []
        self.app.mkdir(parents=True)
        self.updated()
        self.assertGreaterEqual(updates.LOOK * updates.LOOKS, 180)  # seconds: a slow computer, and PhotoCraft may be busy
        self.enter(patch.object(updates, "LOOK", 0.005))
        self.enter(patch.object(updates, "LOOKS", 400))
        self.running = self.enter(patch("roodini_photocraft.__main__.running_companion", return_value=None))
        self.said = self.enter(contextlib.redirect_stdout(io.StringIO()))

    def updated(self, **more):
        write_json(self.app.parent / install.UPDATED, {"last": {"what": "update", "from": "0.1.0", "to": __version__, "ok": True, "why": "", **more}})

    def says(self, state, pid=None, at=None):
        write_json(self.profile / "start.json", {"state": state, "at": at or time.time() + 5, "pid": pid or os.getpid(), "port": 4711})

    def process(self, code, *more, args=("python",)):
        """One that has ended with ``code``, or runs still (None). ``more``: what happens at each look before that."""
        todo = list(more)

        def poll():
            if todo:
                todo.pop(0)()
                return None
            return code

        return SimpleNamespace(poll=poll, args=args)

    def stays(self, process):
        return updates._stays(self.app, self.profile, process, self.since)

    def gone(self):
        """The number of a process that has ended."""
        process = subprocess.Popen([sys.executable, "-c", ""])
        process.wait(60)
        return process.pid

    def test_one_that_is_up(self):
        self.says("there", self.gone(), at=self.since - 60)  # the old one's, which has ended for this
        self.assertTrue(self.stays(self.process(None, lambda: None, lambda: None, lambda: self.says("joins"))))  # it runs, and that is all
        self.assertIn("still starting", self.said.getvalue())
        self.says("there", at=self.since + 3)
        looks = iter(range(20))
        with patch.object(updates.time, "sleep", lambda _seconds: next(looks, None) is None and self.updated(ran=True)):
            self.assertTrue(self.stays(self.process(None)))
        self.assertIsNone(next(looks, None))  # not before that
        self.assertIn(f"{__version__} is in the PhotoCraft on port 4711, after 3.0 s", self.said.getvalue())
        self.assertIn("it stays", self.said.getvalue())

    def test_one_that_ends_without_a_word(self):
        self.assertFalse(self.stays(self.process(9)))
        self.assertFalse(self.stays(self.process(9, lambda: None, lambda: self.updated(tries=1))))
        for state in ("joins", "there"):  # by then its process is known, and Windows' starter of a virtual environment does not count
            self.says(state, self.gone())
            self.assertFalse(self.stays(self.process(None)), state)

    def test_one_that_ends_in_good_order(self):
        """The person has closed PhotoCraft again, or pressed Cancel."""
        self.assertTrue(self.stays(self.process(0, lambda: self.updated(tries=0))))
        self.says("there", self.gone())
        self.updated(ran=True)
        self.assertTrue(self.stays(self.process(0)))

    def test_what_it_wrote_down_before_it_ended_counts(self):
        """It ends between two looks of the helper."""
        self.says("there", 4242)

        def ends(_pid):
            self.updated(ran=True)
            return False

        with patch.object(updates, "pid_alive", ends):
            self.assertTrue(self.stays(self.process(None)))

    def test_one_that_says_itself_what_is_wrong(self):
        self.updated(tries=1)
        self.says("failed", self.gone())
        self.assertTrue(self.stays(self.process(2)))

    def test_one_that_goes_again(self):
        """It has brought the version before back, or the person went back at once: another helper is at work, or was."""
        for more in ({"ok": False}, {"to": "0.1.0"}):
            self.updated(**more)
            self.assertTrue(self.stays(self.process(1)), more)
        self.updated()
        for name in (updates.LEAVING, updates.HELPS):
            lock = hold(self.profile / name, 0)
            self.assertTrue(self.stays(self.process(1)), name)
            lock.close()
        self.assertFalse(self.stays(self.process(1)))

    def test_a_moment_in_which_nobody_can_read_its_notes(self):
        looks = iter([{}, {}, {"last": None}])
        real = updates.read_json
        with patch.object(updates, "read_json", lambda path: next(looks, None) or real(path) if path.name == install.UPDATED else real(path)):
            self.assertFalse(self.stays(self.process(9)))
        self.assertNotIn("leaves", self.said.getvalue())

    def test_another_start_was_quicker(self):
        """The person has clicked the icon meanwhile. That one is up, and this one has only handed over to it."""
        looks = iter(range(5))

        def there(_profile):
            if next(looks, None) is None:
                self.updated(ran=True)
            return {"pid": 1}

        self.running.side_effect = there
        self.assertTrue(self.stays(self.process(0)))
        self.assertIn("it stays", self.said.getvalue())

    def test_macos_starts_it_itself(self):
        """What was started here has only asked macOS for it, and ends at once."""
        asked = self.process(0, args=(updates.MAC_OPEN, "-n"))
        self.assertTrue(self.stays(asked))
        self.assertIn("still starting", self.said.getvalue())
        with patch.object(updates, "LOOK", 0.2), patch.object(updates.time, "sleep"):
            self.assertFalse(self.stays(asked))  # a minute, and nothing has come
        self.says("joins", self.gone())
        self.assertFalse(self.stays(asked))

    def test_windows_shuts_down(self):
        with patch.object(updates, "_session_ends", return_value=True):
            self.assertTrue(self.stays(self.process(1)))

    def watch(self, *stay, opens=True, undone=True, first_run=True, still_open=True):
        """(how often it was opened again, why it was undone, what the person was told)."""
        self.enter(patch.object(updates, "_still_open", return_value=still_open))
        again = SimpleNamespace(args=["again"]) if opens else None
        with patch.object(updates, "_stays", side_effect=stay) as looked, patch.object(updates, "open_again", return_value=again) as opened, \
                patch.object(updates.Updates, "undo", **({"side_effect": undone} if isinstance(undone, OSError) else {"return_value": undone})) as undo, \
                patch.object(updates.Updates, "first_run", first_run), patch("roodini_photocraft.__main__.tell") as tell:
            updates.watch_over(self.app, self.profile, self.process(None), self.since)
        for call in opened.call_args_list:
            self.assertEqual((call.args, call.kwargs), ((self.app, self.profile), {"join": True}))
        if len(stay) == 2 and opens:
            self.assertGreaterEqual(looked.call_args.args[3], self.since)
            self.assertIs(looked.call_args.args[2], again)
        self.assertEqual([call.kwargs for call in undo.call_args_list], [{"clicked": False}] * undo.call_count)  # nobody waits for it
        return opened.call_count, [call.args[0] for call in undo.call_args_list], [call.args[1] for call in tell.call_args_list]

    def test_what_it_does_about_it(self):
        self.assertEqual(self.watch(True), (0, [], []))
        self.assertEqual(self.watch(False, True), (1, [], []))
        self.assertEqual(self.watch(False, opens=False), (1, [], []))  # PhotoCraft is closed by now: at the next start it goes on
        self.assertEqual(self.watch(False, False, still_open=False), (1, [], []))  # else the one before would open it again
        self.assertEqual(self.watch(False, False), (1, [updates.TWICE], []))
        for undone in (False, OSError(28, "No space left on device")):  # there is none to go back to, or no room for that
            count, why, (told,) = self.watch(False, False, undone=undone)
            self.assertEqual((count, why), (1, [updates.TWICE]))
            self.assertIn("could not be brought back", told)
            self.assertIn(updates.TWICE, told)
        self.assertEqual(self.watch(False, False, undone=False, first_run=False), (1, [updates.TWICE], []))  # it is up after all

    def main(self, what="update", code=0, watch=None, begun=GONE):
        words = [what, "--app", str(self.app), "--old", "0.1.0", "--profile", str(self.profile), "--open", "again"]
        with patch.object(updates, "change", return_value=code) as changed, patch.object(updates, "open_again", return_value=begun) as opened, \
                patch.object(updates, "watch_over", side_effect=watch) as watched, patch.object(updates.starting, "show"), \
                patch.object(updates.starting, "meanwhile", side_effect=updates.starting.meanwhile) as drawn, \
                patch.object(updates.starting, "close") as closed, \
                patch.object(updates.starting, "leave_the_dock") as leaves, contextlib.redirect_stderr(io.StringIO()):
            order = Mock()
            for name, one in (("closed", closed), ("opened", opened), ("leaves", leaves), ("watched", watched)):
                order.attach_mock(one, name)
            opened.side_effect = lambda *_a, **_k: self.opened_at.append(time.time()) or time.sleep(0.05) or begun
            self.assertEqual(updates.main(words), code)
        self.assertIs(drawn.call_args.args[0], changed)  # its window goes on drawing meanwhile
        self.assertIn([call[0] for call in order.mock_calls], (["closed", "opened"], ["closed", "opened", "leaves", "watched"]))
        closed.assert_called_once_with(alone=True)
        return opened.call_args.kwargs["join"], watched.call_args

    def test_only_a_new_version_is_told_to_join(self):
        """The one that was there before may be older than that word, and would not start."""
        join, watched = self.main()
        self.assertTrue(join)
        self.assertEqual(watched.args[:3], (self.app, self.profile, GONE))
        self.assertLessEqual(watched.args[3], self.opened_at[-1])  # whatever the new one notes from its first moment on counts
        self.assertGreater(watched.args[3], self.since - 1)
        for more in ({"code": 1}, {"what": "back"}):
            self.assertEqual(self.main(**more), (False, None), more)
        self.assertEqual(self.main(begun=None), (True, None))  # PhotoCraft was closed

    def test_what_it_leaves_behind(self):
        folder = self.app.parent / updates.FOLDER
        for name in (updates.PREVIOUS, "roodini-photocraft-99.1.0"):
            (folder / name).mkdir(parents=True)
        (folder / "cut.zip.part").write_text("", encoding="utf-8")

        def loads_one(*_args):
            (folder / "roodini-photocraft-99.2.0").mkdir()  # the new version has found a newer one meanwhile
            raise ZeroDivisionError("nobody thought of that")

        self.main(watch=loads_one)
        self.assertEqual({p.name for p in folder.iterdir()}, {updates.PREVIOUS, "roodini-photocraft-99.2.0"})
        lock = hold(self.profile / updates.LEAVING, 0)  # the next helper runs from there
        self.main()
        self.assertEqual({p.name for p in folder.iterdir()}, {updates.PREVIOUS, "roodini-photocraft-99.2.0"})
        lock.close()
        self.main()
        self.assertEqual({p.name for p in folder.iterdir()}, {updates.PREVIOUS})


class OpensAgain(Case):
    def test_with_a_word_for_it(self):
        app, port = self.installed().app, self.github.server_address[1]
        write_json(self.profile / "start.json", {"state": "there", "port": port})
        with patch.object(updates.subprocess, "Popen") as popen:
            self.assertIs(updates.open_again(app, self.profile, join=True), popen.return_value)
            self.assertEqual(popen.call_args.args[0], [*updates.start_command(app), main.JOIN])
            with patch.object(updates, "_say") as said, patch.object(updates, "OPEN_LATER", (0.01, 0.01)):
                popen.reset_mock()
                popen.side_effect = [OSError(12, "Cannot allocate memory"), GONE]  # a virus scanner was in the way for a moment
                self.assertIs(updates.open_again(app, self.profile, join=True), GONE)
                said.assert_not_called()
                popen.side_effect = OSError(12, "Cannot allocate memory")
                self.assertIsNone(updates.open_again(app, self.profile, join=True))
                self.assertEqual(popen.call_count, 5)
                self.assertIn("Cannot allocate memory", said.call_args.args[0])  # the toolbars are gone, and nothing said why
                with patch.object(updates, "_still_open", side_effect=[True, False]):
                    self.assertIsNone(updates.open_again(app, self.profile, join=True))  # PhotoCraft is closed meanwhile
                self.assertEqual(popen.call_count, 6)
                for by_hand, tries in ((1, 1), (3, 3)):  # the person has opened Roodini after the first try, or after the last one
                    with patch.object(main, "running_companion", side_effect=[None] * (by_hand - 1) + [{"pid": 7}]):
                        popen.reset_mock()
                        self.assertIsNone(updates.open_again(app, self.profile, join=True))
                    self.assertEqual(popen.call_count, tries)
                said.assert_called_once()
        with patch.object(sys, "platform", "darwin"), patch.object(install, "owns_mac_app", return_value=True):
            self.assertEqual(updates.start_command(self.root, main.JOIN), [updates.MAC_OPEN, "-n", str(install.mac_app()), "--args", main.JOIN])
        if sys.platform == "linux":
            command = install.write_command(app, sys.executable)
            self.assertEqual(updates.start_command(app, main.JOIN), [str(command), main.JOIN])
            command.unlink()

    def test_only_while_its_photocraft_is_open(self):
        app = self.installed().app
        started = []
        with patch.object(updates.subprocess, "Popen", lambda *a, **_k: started.append(a[0])):
            updates.open_again(app, self.profile)  # it has never been open
            port = self.github.server_address[1]
            write_json(self.profile / "start.json", {"state": "there", "port": port})
            updates.open_again(app, self.profile)
            self.github.shutdown()
            self.github.server_close()
            updates.open_again(app, self.profile)
            self.assertEqual(len(started), 1)
            updates.open_again(app, self.profile, always=True)  # it opens PhotoCraft itself, on the usual port
            write_json(self.profile / "start.json", {"state": "none"})
            updates.open_again(app, self.profile, always=True)
        self.assertEqual(started[1:], [updates.start_command(app)] * 2)
        # Up to 0.56.0 the first call of a start has half a second. On a busy computer that was not enough for the one to PhotoCraft.
        *command, word, other = started[0]
        self.assertEqual((command, word), (updates.start_command(app), "--port"))
        self.assertGreater(int(other), port)
        if sys.platform == "win32":
            self.assertEqual(command, [sys.executable, str(app / install.BOOT)])
        with patch.object(updates.subprocess, "Popen") as popen:
            updates._open(app)
        with patch.object(sys, "platform", "darwin"), patch.object(install, "owns_mac_app", return_value=True):
            self.assertEqual(updates.start_command(self.root), ["/usr/bin/open", "-n", str(install.mac_app())])  # also while this one still ends
        # Windows takes an output that goes nowhere for a terminal: this start would keep no companion.log and show no message.
        self.assertEqual({popen.call_args.kwargs.get(name) for name in ("stdin", "stdout", "stderr")},
                         {None} if sys.platform == "win32" else {subprocess.DEVNULL})

    def test_as_the_menu_entry_does(self):
        app = self.installed().app
        if sys.platform == "linux":
            command = install.write_command(app, sys.executable)
            self.assertEqual(updates.start_command(app), [str(command)])
            command.unlink()
        command = updates.start_command(app)
        said = subprocess.run([*command, "--help"], capture_output=True, timeout=120, cwd=self.root)
        self.assertEqual(said.returncode, 0, said.stderr.decode("utf-8", "replace")[-600:])
        self.assertIn(b"--photocraft", said.stdout)

    def test_whatever_goes_wrong_roodini_opens(self):
        app = self.installed().app
        words = ["update", "--app", str(app), "--old", __version__, "--profile", str(self.profile), "--open", "again"]
        with patch.object(updates, "change", side_effect=ZeroDivisionError("nobody thought of that")), patch.object(updates, "open_again") as opened, \
                patch.object(updates.starting, "show"), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(updates.main(words), 1)
        opened.assert_called_once_with(app, self.profile, always=False, join=False)  # the old version, which may not know that word

    def test_the_new_version_knows_what_it_is_when_the_computer_goes_off(self):
        app, seen = self.installed().app, []
        with patch.object(updates, "__version__", NEW), patch.object(updates, "put_in", lambda _where: seen.append(self.notes()["last"])), \
                patch.object(updates.starting, "show"):
            self.assertEqual(updates.main(["update", "--app", str(app), "--old", __version__, "--profile", str(self.profile)]), 0)
        self.assertEqual([(last["what"], last["to"], last["ok"]) for last in seen], [("update", NEW, True)])

    def test_somebody_installs_by_hand_meanwhile(self):
        """An update by itself begins when PhotoCraft closes, and so does the installer that waited for that."""
        inside = threading.Event()

        def install_it():
            with install.own_engine.no_update_meanwhile():
                inside.set()

        with patch.dict(os.environ, ROODINI_PHOTOCRAFT_PROFILE=str(self.profile)):
            lock = hold(self.profile / updates.LEAVING, 0)
            thread = threading.Thread(target=install_it)
            thread.start()
            self.assertFalse(inside.wait(0.7))
            lock.close()
            self.assertTrue(inside.wait(30))
            thread.join(30)
            with install.own_engine.no_update_meanwhile():
                self.assertIsNone(hold(self.profile / updates.LEAVING, 0))  # and the update waits for it
        for change in ({"ROODINI_PHOTOCRAFT_PROFILE": str(self.root / "not made yet")}, {}):
            with patch.dict(os.environ, change), patch.object(install.own_engine, "_find_core", side_effect=None if change else ImportError("damaged")):
                inside.clear()
                install_it()
                self.assertTrue(inside.is_set())
        self.assertFalse((self.root / "not made yet").exists())

    def test_a_start_that_waited_while_the_version_was_replaced(self):
        self.assertFalse(main.replaced())
        here = self.root / "replaced" / "roodini_photocraft"
        here.mkdir(parents=True)
        (here / "__init__.py").write_text(f'__version__ = "{NEW}"\n', encoding="utf-8")
        with patch.object(main, "HERE", here):
            self.assertTrue(main.replaced())
            turn = SimpleNamespace(close=lambda: None)
            with patch.object(main, "wait_for_turn", return_value=(turn, None)), patch.object(main, "running_companion", return_value=None), \
                    patch.object(main, "find_photocraft", return_value=None), patch.object(main, "_start") as start, \
                    patch.object(main.subprocess, "Popen") as popen, patch.object(sys, "orig_argv", ["python", "Roodini.pyw", "a.png"]), \
                    patch.object(main, "_keep_output"), patch.object(main, "default_profile", return_value=self.profile), \
                    patch.object(main, "legacy_profile", return_value=None):
                self.assertEqual(main.main(["--no-bar", "--join"]), 0)
                popen.assert_not_called()  # whoever has replaced it opens it, and the other one may not know that word
                self.assertEqual(main.main(["--no-bar", "a.png"]), 0)
                self.assertEqual(popen.call_args.args[0], [sys.executable, "Roodini.pyw", "a.png"])
                # Somebody went back to 0.56.0 and clicked while it was at it: that one opened a second PhotoCraft (for_an_earlier_one).
                port = self.github.server_address[1]
                write_json(self.profile / "start.json", {"state": "there", "port": port})
                self.assertEqual(main.main(["--no-bar", "a.png"]), 0)
                *words, word, other = popen.call_args.args[0]
                self.assertEqual((words, word), ([sys.executable, "Roodini.pyw", "a.png"], "--port"))
                self.assertGreater(int(other), port)
            start.assert_not_called()
        (here / "__init__.py").unlink()
        with patch.object(main, "HERE", here):
            self.assertFalse(main.replaced())

    def test_it_loads_nothing_to_find_that_out(self):
        """The files are the new version's by then, and what is loaded already is this one's: together they need not fit. And a start
        with a damaged file has to get as far as the window that says so."""
        app = self.installed().app
        code = """if True:
            import errno, sys; from pathlib import Path; from types import SimpleNamespace; from unittest.mock import patch
            sys.path[:0] = [sys.argv[1]]; import roodini_photocraft.__main__ as main
            turn, _running = main.wait_for_turn(Path(sys.argv[2]))
            others = [file for name in ("roodini_photocraft", "roodini") for file in Path(sys.argv[1], name).glob("*.py")
                      if file.stem not in ("__init__", "__main__") and f"{name}.{file.stem}" not in sys.modules]
            for file in others:
                file.write_bytes(bytes(200))
            said = [main.replaced()]
            init = Path(sys.argv[1], "roodini_photocraft", "__init__.py")
            init.write_text(init.read_text(encoding="utf-8").replace(main.__version__, "99.1.0"), encoding="utf-8")
            with patch.object(main.socket.socket, "connect_ex", return_value=errno.ECONNREFUSED):
                said.append(main.port_open(int(sys.argv[3])))
            words = []; main.subprocess.Popen = lambda args, **_more: words.append(args[-2])
            print(len(others) > 40, *said, main.replaced(), main.start_anew(SimpleNamespace(turn=turn), Path(sys.argv[2])), *words)"""
        port = self.github.server_address[1]
        write_json(self.profile / "start.json", {"state": "there", "port": port})
        said = subprocess.run([sys.executable, "-B", "-c", code, str(app), str(self.profile), str(port)], capture_output=True, timeout=120, cwd=self.root)
        self.assertEqual(said.stdout.decode().splitlines()[-1].split(), ["True", "False", "False", "True", "0", "--port"],
                         said.stderr.decode("utf-8", "replace")[-900:])

    def test_the_same_where_several_versions_are_kept(self):
        """The waiting one's own files are as they were. It would run, although the new version is the installed one, and its Go back
        would lead to the version before both."""
        app = self.root / "home" / "app"
        kept = {version: app / versions.VERSIONS / version for version in ("0.1.0", __version__, NEW)}
        for version, folder in kept.items():
            for package in versions.PACKAGES:
                (folder / package).mkdir(parents=True)
                (folder / package / "__init__.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")
        launcher = app / versions.LAUNCHER
        launcher.write_text(versions.launcher_text(__version__, ".versions/0.1.0"), encoding="utf-8")
        with patch.object(main, "HERE", kept[__version__] / "roodini_photocraft"), patch.object(sys, "argv", [str(launcher)]):
            self.assertFalse(main.replaced())
            versions.switch_to(versions.layout(kept[__version__]), NEW)
            self.assertTrue(main.replaced())
            other = self.root / "another home" / launcher.name  # it leads to this folder because its own is missing
            other.parent.mkdir()
            other.write_text(versions.launcher_text("9.9.9", str(kept[__version__])), encoding="utf-8")
            for script in ("-m", str(other)):  # or somebody has started this very version: it would start itself for ever
                with patch.object(sys, "argv", [script]):
                    self.assertFalse(main.replaced(), script)
            shutil.rmtree(kept[NEW])  # then the launcher leads to this one itself
            self.assertFalse(main.replaced())


if __name__ == "__main__":
    unittest.main()
