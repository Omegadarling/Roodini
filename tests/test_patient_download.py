# SPDX-License-Identifier: Apache-2.0
"""The patient download (downloads.patient) on a line that breaks in every way: it goes on at the same byte, says what it
waits for, and ends only for what a person has to do. A server on 127.0.0.1, small files, no internet."""

import hashlib
import http.client
import io
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections import namedtuple
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from roodini import downloads
from roodini.downloads import DownloadError, part_path, patient
from tests.setup_world import MB, Line

DATA = bytes(range(256)) * 12 * 1024  # 3 MB
SIZE, SHA = len(DATA), hashlib.sha256(DATA).hexdigest()
USAGE = namedtuple("usage", "total used free")


class PatientCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "stock").mkdir()
        (self.root / "stock" / "model").write_bytes(DATA)
        self.line = Line(self.root / "stock")
        self.addCleanup(self.line.close)
        self.dest = self.root / "models" / "model.safetensors"
        self.told, self.nudge, self.stopped = [], 0.0, False
        for name, value in (("CONNECT_TEST", (self.line.url + "connecttest.txt", downloads.CONNECT_TEST[1])),
                            ("LOOK_AGAIN", dict.fromkeys(downloads.LOOK_AGAIN, 0.1)), ("HELD_FOR", 0.4)):
            patch = mock.patch.object(downloads, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def go(self, *script, sha=SHA, size=SIZE, pauses=(0.05, 0.1), **more):
        self.line.script[:] = script
        more = {"opener": urlopen, "silence": 20.0, "cancel": lambda: self.stopped, "nudged": lambda: self.nudge, **more}
        return patient(self.line.url + "model", self.dest, size, sha, pauses=pauses, waiting=self.hear, **more)

    def hear(self, **said):
        self.told.append({**said, "in": said.get("until", 0) - time.time()})

    def whys(self):
        """What it waited for, in order, each once in a row."""
        out = []
        for said in self.told:
            if not out or out[-1] != said["why"]:
                out.append(said["why"])
        return out

    def assertThere(self):
        self.assertEqual(self.dest.read_bytes(), DATA)
        self.assertFalse(part_path(self.dest).exists())


class TheLine(PatientCase):
    def test_a_cut_a_reset_silence_and_an_error_go_on_at_the_same_byte(self):
        self.go("cut", "reset", "error", "silence", "", silence=1.0)
        self.assertThere()
        starts = [start for kind, start in self.line.seen if kind != "error"]
        self.assertEqual(starts, sorted(starts))
        self.assertGreater(starts[-1], 0)
        # A reset takes along what was still on its way; nothing else is loaded twice.
        self.assertLess(self.line.sent, len(DATA) * 1.5)

    def test_no_line_at_all_is_told_and_no_end(self):
        self.line.down = True
        threading.Timer(0.5, lambda: setattr(self.line, "down", False)).start()
        with mock.patch.object(downloads, "NOT_TOLD", 0.1):
            self.go()
        self.assertThere()
        self.assertEqual(self.whys(), ["network", ""])
        self.assertEqual((self.told[0]["host"], self.told[0]["have"]), ("127.0.0.1", 0))
        self.assertGreater(self.told[0]["in"], 0)

    def test_a_break_that_is_over_at_once_is_no_news(self):
        self.go("cut", "")
        self.assertThere()
        self.assertEqual(self.told, [])

    def test_the_pauses_grow_and_are_short_again_when_bytes_arrive(self):
        slept = []
        real = time.monotonic
        with mock.patch.object(downloads.time, "sleep", side_effect=lambda s: slept.append(s)), \
                mock.patch.object(downloads, "NOT_TOLD", 0.0), \
                mock.patch.object(downloads.time, "monotonic", side_effect=lambda: real() + sum(slept)):
            self.go("error", "error", "error", "error", "cut", "error", "", pauses=(2, 5, 10, 30), silence=60.0)
        self.assertThere()
        pauses = [round(said["in"]) for said in self.told if said["why"]]
        self.assertEqual(pauses, [2, 5, 10, 30, 2, 5])

    def test_a_trickle_is_left_alone_and_taken_up_again(self):
        with mock.patch.object(downloads, "SLOW_FOR", 0.4), mock.patch.object(downloads, "SLOWEST", 40 * 1024):
            self.go("trickle", "")
        self.assertThere()
        self.assertGreater(self.line.seen[1][1], 0)

    def test_the_bar_moves_on_a_slow_line(self):
        self.line.rate = 1.5 * MB
        moved = []
        self.go(progress=lambda done, total, speed: moved.append((done, total)))
        self.assertThere()
        self.assertGreaterEqual(len(moved), 4)  # every half second, not once in a while
        self.assertEqual(moved[-1], (len(DATA), len(DATA)))

    def test_a_server_that_is_busy_is_asked_when_it_wants_to_be(self):
        began = time.monotonic()
        with mock.patch.object(downloads, "NOT_TOLD", 0.5):
            self.go("wait 1", "")
        self.assertThere()
        self.assertGreaterEqual(time.monotonic() - began, 0.9)
        self.assertEqual(self.whys(), ["busy", ""])
        self.assertAlmostEqual(self.told[0]["in"], 1, delta=0.9)

    def test_when_a_server_wants_to_be_asked_again(self):
        def after(text):
            return downloads._busy_for(SimpleNamespace(headers={"Retry-After": text} if text is not None else {}))

        self.assertEqual([after("120"), after(None), after("soon"), after("-5")], [120.0, 0.0, 0.0, 0.0])
        self.assertAlmostEqual(after(time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime(time.time() + 300))), 300, delta=3)

    def test_try_now_ends_a_long_wait(self):
        began = time.monotonic()
        threading.Timer(0.4, lambda: setattr(self, "nudge", 1.0)).start()
        self.go("error", "", pauses=(30.0,))
        self.assertThere()
        self.assertLess(time.monotonic() - began, 15)

    def test_a_cut_line_without_a_list_that_names_the_size(self):
        self.go("cut", "", size=None, sha=None)  # the server's own word finds it
        self.assertThere()


class Pause(PatientCase):
    def stops_at_once(self, *script, after=0.4, **more):
        """Pause works within half a second. A test computer may be busy for a moment, so the best of three counts."""
        took = []
        while not took or (took[-1] >= 0.5 and len(took) < 3):
            self.stopped, pressed = False, []

            def press(_pressed=pressed):
                self.stopped = True
                _pressed.append(time.monotonic())

            threading.Timer(after, press).start()
            with self.assertRaises(DownloadError) as told:
                self.go(*script, **more)
            took.append(time.monotonic() - pressed[0])
            self.assertEqual(told.exception.code, "cancelled")
        self.assertLess(min(took), 0.5)

    def test_it_works_within_half_a_second_on_a_slow_line(self):
        self.line.rate = 0.5 * MB
        self.stops_at_once()
        kept = part_path(self.dest).stat().st_size
        self.assertGreater(kept, 0)
        self.stopped, self.line.rate = False, 200 * MB
        self.go()
        self.assertThere()
        self.assertEqual(self.line.seen[-1], ("", kept))

    def test_and_on_a_line_that_says_nothing(self):
        self.stops_at_once("silence", silence=30.0)

    def test_and_while_a_name_is_looked_up(self):
        self.stops_at_once(opener=lambda req, timeout: time.sleep(3), silence=30.0)

    def test_and_in_the_middle_of_a_wait(self):
        self.stops_at_once("error", pauses=(30.0,))


class TheWords(unittest.TestCase):
    def test_every_wait_has_a_few(self):
        self.assertEqual(set(downloads.WAITS_FOR), {"network", "blocked", "busy", *downloads.LOOK_AGAIN})
        self.assertLess(max(map(len, downloads.WAITS_FOR.values())), 32)


class WhatAnswers(PatientCase):
    def part(self, size=1_000_000):
        path = part_path(self.dest)
        path.parent.mkdir(parents=True)
        path.write_bytes(DATA[:size])
        return path

    def test_a_sign_in_page_never_touches_what_is_there(self):
        part, seen = self.part(), []
        self.line.portal = True

        def waiting(**said):
            self.hear(**said)
            seen.append(part.stat().st_size if part.exists() else -1)
            if len(seen) == 3:
                self.line.portal = False

        self.line.script[:] = []
        patient(self.line.url + "model", self.dest, len(DATA), SHA, opener=urlopen, pauses=(0.05,), waiting=waiting)
        self.assertThere()
        self.assertEqual(self.whys(), ["signin", ""])
        self.assertEqual(set(seen[:3]), {1_000_000})
        self.assertEqual(self.line.seen[-1], ("", 1_000_000))

    def test_a_page_while_the_internet_is_there_is_a_filter(self):
        with mock.patch.object(downloads, "NOT_TOLD", 0.0):
            self.go("page", "page", "")
        self.assertThere()
        self.assertEqual(self.whys(), ["blocked", ""])

    def test_a_refusal_on_the_way_is_a_filter_too(self):
        for kind in ("refused", "proxy"):
            self.dest.unlink(missing_ok=True)
            self.told.clear()
            with self.subTest(kind), mock.patch.object(downloads, "NOT_TOLD", 0.0):
                self.go(kind, "")
                self.assertEqual(self.whys(), ["blocked", ""])

    def test_but_a_file_that_needs_a_login_says_so(self):
        for kind in ("refused", "page"):
            with self.subTest(kind), self.assertRaises(DownloadError) as told:
                self.go(kind, public=False)
            self.assertEqual(told.exception.code, "auth")

    def test_a_model_its_publisher_took_away_is_not_blocked(self):
        def gone(req, timeout):
            raise downloads.HTTPError(req.full_url, 401, "Unauthorized", {"X-Error-Code": "RepoNotFound"}, None)

        with self.assertRaises(DownloadError) as told:
            self.go(opener=gone)
        self.assertEqual(told.exception.code, "notfound")

    def test_a_file_that_came_there_while_roodini_loaded_stays(self):
        self.dest.parent.mkdir(parents=True)

        def checking(_done, _total):
            self.dest.write_bytes(b"her own")

        with self.assertRaises(DownloadError) as told:
            self.go(keep_existing=True, checking=checking)
        self.assertEqual((told.exception.code, self.dest.read_bytes()), ("exists", b"her own"))
        self.dest.write_bytes(DATA)  # she found the right one herself
        self.go(keep_existing=True)
        self.assertThere()  # and the one Roodini had begun is gone
        self.assertEqual(len(self.line.seen), 1)

    def test_an_answer_without_a_length_to_a_question_for_the_rest(self):
        part = self.part()
        self.go("nolength", "")
        self.assertThere()
        self.assertFalse(part.exists())
        self.assertEqual(self.line.seen, [("nolength", 1_000_000), ("", 1_000_000)])

    def test_where_no_list_names_the_size_that_starts_over(self):
        self.part()  # a zip GitHub makes on the spot: it has no length, and never goes on in the middle
        self.go("nolength", size=None, sha=None)
        self.assertThere()
        self.assertEqual(self.whys(), [])
        self.assertEqual(self.line.seen, [("nolength", 1_000_000)])

    def test_one_without_a_length_from_the_start_is_fine(self):
        self.go("nolength")
        self.assertThere()

    def test_a_length_that_makes_no_sense(self):
        for said, length in (("12", 12), (None, None), ("many", None), ("-3", 0), ("1, 1", None)):
            self.assertEqual(downloads._length(SimpleNamespace(headers={"Content-Length": said})), length, said)

    def test_404_is_asked_twice_before_it_is_believed(self):
        self.go("missing", "")
        self.assertThere()
        self.dest.unlink()
        for kind in ("missing", "gone"):
            with self.subTest(kind), self.assertRaises(DownloadError) as told:
                self.go(kind, kind)
            self.assertEqual(told.exception.code, "notfound")

    def test_another_file_at_the_address_has_moved(self):
        with self.assertRaises(DownloadError) as told:
            self.go(*["other"] * 3)
        self.assertEqual(told.exception.code, "notfound")
        self.assertFalse(self.dest.exists())

    def test_and_so_has_one_that_is_shorter_than_what_is_here(self):
        self.part()
        (self.root / "stock" / "model").write_bytes(DATA[:1000])
        with self.assertRaises(DownloadError) as told:
            self.go()
        self.assertEqual((told.exception.code, len(self.line.seen)), ("notfound", 3))

    def test_a_wrong_checksum_once_and_twice(self):
        self.go("damaged", "")
        self.assertThere()
        self.assertEqual(self.told, [])  # the first time in silence
        self.dest.unlink()
        with self.assertRaises(DownloadError) as told:
            self.go("damaged", "damaged")
        self.assertEqual(told.exception.code, "hash")
        self.assertFalse(part_path(self.dest).exists())


class TheDrive(PatientCase):
    def test_a_full_drive_is_a_pause(self):
        free = [1000]
        with mock.patch.object(downloads.shutil, "disk_usage", side_effect=lambda _p: USAGE(0, 0, free[0])):
            threading.Timer(0.4, lambda: free.__setitem__(0, 10**12)).start()
            self.go(min_free_bytes=5000)
        self.assertThere()
        self.assertEqual(self.whys(), ["disk", ""])
        self.assertEqual(self.told[0]["need"], len(DATA) + 5000 - 1000)
        self.assertEqual(len(self.line.seen), 2)  # the drive is asked again, not the server

    def test_what_is_there_already_counts(self):
        part = part_path(self.dest)
        part.parent.mkdir(parents=True)
        part.write_bytes(DATA[:-1000])
        with mock.patch.object(downloads.shutil, "disk_usage", return_value=USAGE(0, 0, 7000)):
            self.go(min_free_bytes=5000)
        self.assertThere()

    def test_a_drive_that_is_gone_comes_back(self):
        gone = [True] * 3
        with mock.patch.object(downloads, "drive_gone", side_effect=lambda _p: gone.pop() if gone else False):
            self.go()
        self.assertThere()
        self.assertEqual(self.whys(), ["drive", ""])

    def test_whether_a_drive_is_there(self):
        self.assertFalse(downloads.drive_gone(self.dest))
        letters = [c for c in "QWXYZ" if not os.path.exists(c + ":\\")]
        if os.name == "nt" and letters:
            self.assertTrue(downloads.drive_gone(Path(letters[0] + ":\\Roodini\\ComfyUI")))

    @unittest.skipUnless(sys.platform == "win32", "only Windows holds files")
    def test_a_finished_file_that_a_scanner_holds(self):
        part, holder = part_path(self.dest), []

        def checking(done, total):
            if not holder:  # it opens the file while Roodini reads it for the checksum
                holder.append(hold_without_delete(part))
                threading.Timer(seconds, close_handle, holder[:]).start()  # from here on: a busy computer loads slowly

        for seconds, whys in ((0.2, []), (1.2, ["held", ""])):  # the first half minute in silence
            with self.subTest(seconds):
                holder.clear()
                self.told.clear()
                self.dest.unlink(missing_ok=True)
                asked = len(self.line.seen)
                self.go(checking=checking)
                self.assertThere()
                self.assertEqual(self.whys(), whys)
                self.assertEqual(len(self.line.seen), asked + 1)  # nothing is loaded for it, and nothing read again

    def test_what_a_power_cut_left_is_not_built_upon(self):
        # Windows kept the file's new length, but its last bytes never reached the drive: they read as zeros.
        part = part_path(self.dest)
        part.parent.mkdir(parents=True)
        for zeros in (300_000, 5_000, SIZE - 1_000_000):  # a part of them, little of them, all of the rest
            with self.subTest(zeros):
                part.write_bytes(DATA[:1_000_000] + bytes(zeros))
                self.go()
                self.assertThere()
                start = self.line.seen[-1][1]
                self.assertTrue(999_999 <= start <= 1_000_000, start)
                self.dest.unlink()
        part.write_bytes(bytes(100_000))
        self.go()
        self.assertThere()
        self.assertEqual(self.line.seen[-1], ("", 0))
        self.assertEqual(len(self.line.seen), 4)  # the checksum was right each time

    def test_it_is_on_the_drive_before_it_gets_its_name(self):
        steps, sync, replace = [], os.fsync, os.replace
        with mock.patch.object(os, "fsync", lambda fd: steps.append("written") or sync(fd)), \
                mock.patch.object(os, "replace", lambda a, b: steps.append("named") or replace(a, b)):
            self.go()
        self.assertThere()
        self.assertEqual(steps, ["written", "named"])

    def test_a_few_zeros_at_its_end_are_nothing_unusual(self):
        part = part_path(self.dest)
        part.parent.mkdir(parents=True)
        for length in (0, 1, 4095, 4096, 3 * MB):
            part.write_bytes(b"x" * 10 + bytes(length))
            sound = downloads._sound_length(part, 10 + length)
            self.assertEqual(sound, 10 if length >= 4096 else 10 + length)

    def test_a_file_that_is_taken_away_each_time_is_not_loaded_for_ever(self):
        # A virus scanner takes it as soon as it is closed.
        part, taken = part_path(self.dest), []

        def take(name, *a, **k):
            if Path(name) == part and self.go_on(taken):
                part.unlink()
            return real(name, *a, **k)

        real = downloads._sha256_of
        self.go_on = lambda seen: seen.append(1) or len(seen) < 2
        with mock.patch.object(downloads, "_sha256_of", take):
            self.go()  # once can be a mistake
        self.assertThere()
        self.dest.unlink()
        self.go_on = lambda seen: True
        with mock.patch.object(downloads, "_sha256_of", take), self.assertRaises(DownloadError) as told:
            self.go()
        self.assertEqual(told.exception.code, "scanner")
        self.assertEqual(len(self.line.seen), 4)

    def test_or_a_moment_later_or_earlier(self):
        part = part_path(self.dest)
        with self.assertRaises(DownloadError) as told:
            downloads._put_in_place(part, downloads.DownloadResult(self.dest, 1, None, 0))
        self.assertEqual(told.exception.code, "scanner")
        real = Path.is_file

        with mock.patch.object(Path, "is_file", lambda path: path != part and real(path)), \
                self.assertRaises(DownloadError) as told:
            self.go()
        self.assertEqual(told.exception.code, "scanner")
        with mock.patch.object(downloads, "drive_gone", side_effect=[False, True, False, False, False, False]), \
                mock.patch.object(downloads, "_put_in_place", side_effect=[downloads._taken_error(part), None]):
            self.told.clear()
            self.go()
        self.assertEqual(self.whys(), ["drive", ""])  # the whole drive went, and came back

    def test_a_file_that_is_whole_needs_no_line(self):
        part = part_path(self.dest)
        part.parent.mkdir(parents=True)
        part.write_bytes(DATA)
        self.line.down = True
        self.go()
        self.assertThere()
        self.assertEqual(self.line.seen, [])

    def test_only_one_of_two_roodinis_writes_a_file(self):
        part = part_path(self.dest)
        part.parent.mkdir(parents=True)
        part.write_bytes(DATA[:500_000])
        code = ("import sys, time, os; sys.path.insert(0, sys.argv[1]); from roodini.shared_files import claim; "
                "fd = os.open(sys.argv[2], os.O_RDWR); print(claim(fd), flush=True); time.sleep(30)")
        other = subprocess.Popen([sys.executable, "-B", "-c", code, str(Path(downloads.__file__).parents[1]), str(part)],
                                 stdout=subprocess.PIPE, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.addCleanup(other.stdout.close)
        self.addCleanup(other.wait, 10)
        self.addCleanup(other.kill)
        self.assertEqual(other.stdout.readline().strip(), "True")
        threading.Timer(0.8, other.kill).start()
        self.go()
        self.assertThere()
        self.assertEqual(self.whys(), ["other", ""])

    def test_a_drive_that_refuses_the_file_is_not_the_line(self):
        real = open

        class Broken:
            def __init__(self, fh):
                self.fh = fh

            def __enter__(self):
                return self

            def __exit__(self, *_exc):
                self.fh.close()

            def write(self, _block):
                raise OSError(5, "I/O device error")

        def fake(path, mode="r", *a, **k):
            fh = real(path, mode, *a, **k)
            return Broken(fh) if str(path).endswith(".part") and mode in ("ab", "wb") else fh

        with mock.patch("builtins.open", fake), self.assertRaises(DownloadError) as told:
            self.go()
        self.assertEqual(told.exception.code, "write")
        self.assertNotIn("network", self.whys())


class TheWay(unittest.TestCase):
    """How a host is reached when the straight way fails. Nothing here leaves the test."""

    def setUp(self):
        patch = mock.patch.dict(downloads._WAYS, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def test_windows_is_asked_once_and_its_proxy_used(self):
        way = downloads._Way.to("https://huggingface.co/a/b")
        with mock.patch.object(downloads, "ask_windows", return_value=("http://proxy.test:8080/", True)) as ask:
            self.assertFalse(way.news())
            way.ask(cert=None)
            way.ask(cert=None)
            end = time.monotonic() + 5
            while not way.news() and time.monotonic() < end:
                time.sleep(0.01)
        ask.assert_called_once_with("https://huggingface.co/")
        self.assertEqual(way.proxy, "http://proxy.test:8080/")
        self.assertIs(downloads._Way.to("https://huggingface.co/other"), way)  # and it holds for the next file
        with mock.patch.object(downloads, "build_opener") as build:
            way.open(Request("https://huggingface.co/a/b"), timeout=3)
        self.assertEqual(build.call_args.args[1].proxies["https"], "http://proxy.test:8080/")

    def test_a_kind_of_address_that_leads_nowhere_does_not_keep_the_other_waiting(self):
        tried, six, four = [], socket.AF_INET6, socket.AF_INET

        class Line:
            def __init__(self, family, *_a):
                self.family, self.limits = family, []

            def settimeout(self, seconds):
                self.limits.append(seconds)

            def connect(self, where):
                tried.append((where, self.limits[-1]))
                if self.family == six:
                    raise TimeoutError("timed out")

            def close(self):
                pass

        found = [(six, 1, 6, "", ("::a", 443)), (six, 1, 6, "", ("::b", 443)), (four, 1, 6, "", ("1.1.1.1", 443))]
        with mock.patch.object(downloads.socket, "getaddrinfo", return_value=found), \
                mock.patch.object(downloads.socket, "socket", Line):
            line = downloads._connect(("huggingface.co", 443), 30.0)
        self.assertEqual(tried, [(("::a", 443), 10.0), (("1.1.1.1", 443), 10.0)])
        self.assertEqual(line.limits, [10.0, 30.0])
        with mock.patch.object(downloads.socket, "getaddrinfo", return_value=found[:2]), \
                mock.patch.object(downloads.socket, "socket", Line), self.assertRaises(TimeoutError):
            downloads._connect(("huggingface.co", 443), 30.0)

    def test_https_goes_that_way(self):
        with mock.patch.object(downloads, "_connect", side_effect=OSError("far enough")) as connect, \
                mock.patch("urllib.request.getproxies", return_value={}), self.assertRaises(URLError):
            downloads._Way("https://huggingface.co/").open(Request("https://huggingface.co/x"), timeout=3)
        self.assertEqual(connect.call_args.args[:2], (("huggingface.co", 443), 3))

    def test_a_plain_address_is_no_question_for_windows(self):
        way = downloads._Way.to("http://127.0.0.1:1/model")
        with mock.patch.object(downloads, "ask_windows") as ask:
            way.ask(cert=None)
        ask.assert_not_called()

    def test_what_windows_answers(self):
        def ran(out, **_kw):
            return lambda *a, **k: SimpleNamespace(stdout=out, returncode=0)

        root = "https://huggingface.co/"
        with mock.patch.object(downloads.sys, "platform", "win32"):
            self.assertEqual(downloads.ask_windows(root, ran("https://huggingface.co/ yes\r\n")), ("", True))
            self.assertEqual(downloads.ask_windows(root, ran("http://proxy.test:8080/ no\r\n")), ("http://proxy.test:8080/", False))
            self.assertEqual(downloads.ask_windows(root, ran("")), ("", False))
            self.assertEqual(downloads.ask_windows("https://x.test/'; bad", ran("x yes")), ("", False))
            refused = mock.Mock(side_effect=OSError("no PowerShell here"))
            self.assertEqual(downloads.ask_windows(root, refused), ("", False))
        with mock.patch.object(downloads.sys, "platform", "linux"):
            self.assertEqual(downloads.ask_windows(root, ran("x yes")), ("", False))

    def test_a_certificate_is_asked_about_less_strictly_once_and_always_checked(self):
        way = downloads._Way.to("https://huggingface.co/")
        strict = ssl.create_default_context()
        strict.verify_flags |= ssl.VERIFY_X509_STRICT
        with mock.patch.object(downloads.ssl, "create_default_context", return_value=strict), \
                mock.patch.object(downloads, "_Https") as https, mock.patch.object(downloads, "build_opener"):
            self.assertTrue(way.less_strict())
            self.assertFalse(way.less_strict())
            way.open(Request("https://huggingface.co/x"))
        context = https.call_args.args[0]
        self.assertFalse(context.verify_flags & ssl.VERIFY_X509_STRICT)
        self.assertEqual((context.verify_mode, context.check_hostname), (ssl.CERT_REQUIRED, True))

    def test_a_refused_certificate_and_a_lost_line_in_a_whole_download(self):
        answers = [URLError(ssl.SSLCertVerificationError(1, "unable to get local issuer certificate")),
                   URLError(socket.gaierror(11001, "getaddrinfo failed")), URLError(socket.gaierror(11001, "getaddrinfo failed"))]
        told = []

        def opens(_way, req, timeout=0):
            if "connecttest" in req.full_url:
                raise URLError(socket.gaierror(11001, "getaddrinfo failed"))
            if answers:
                raise answers.pop(0)
            raise downloads.HTTPError(req.full_url, 404, "x", {}, None)

        with tempfile.TemporaryDirectory() as folder, mock.patch.object(downloads._Way, "open", opens), \
                mock.patch.object(downloads, "ask_windows", return_value=("", True)) as ask, \
                mock.patch.object(downloads, "NOT_TOLD", 0.0), self.assertRaises(DownloadError) as ended:
            patient("https://huggingface.co/x", Path(folder) / "x", 10, SHA, pauses=(0.05,), silence=1.0,
                    waiting=lambda **said: told.append(said["why"]))
        self.assertEqual(ended.exception.code, "notfound")
        ask.assert_called_once()  # by the refused certificate: Windows may only have to fetch the root it is made from
        self.assertEqual(set(told), {"network"})

    def test_a_root_is_missing_for_the_host_it_was_forwarded_to(self):
        """The files of GitHub and Hugging Face lie on another host than their pages, and that one hangs on another root. A new
        Windows has neither, and fetches each when it is asked about the very host that needs it."""
        pages = {"pages.test": b"HTTP/1.1 302 Found\r\nLocation: https://files.test/x\r\nContent-Length: 0\r\n\r\n",
                 "files.test": b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % SIZE + DATA}
        has, asked = set(), []

        class Connection:
            sock, debuglevel = None, 0

            def __init__(self, host, **_more):
                self.host = host

            def set_debuglevel(self, _level):
                pass

            def request(self, *_a, **_k):
                if self.host not in has:
                    raise ssl.SSLCertVerificationError(1, "unable to get local issuer certificate")

            def getresponse(self):
                answer = http.client.HTTPResponse(SimpleNamespace(makefile=lambda *_a: io.BytesIO(pages[self.host])))
                answer.begin()
                return answer

            def close(self):
                pass

        def windows(root):
            asked.append(root)
            has.add(urlparse(root).netloc)
            return "", True

        with tempfile.TemporaryDirectory() as folder, mock.patch.object(downloads.http.client, "HTTPSConnection", Connection), \
                mock.patch("urllib.request.getproxies", return_value={}), mock.patch.object(downloads, "_internet", return_value="yes"), \
                mock.patch.object(downloads, "ask_windows", windows):
            stop = time.monotonic() + 30
            patient("https://pages.test/x", Path(folder) / "x", SIZE, SHA, pauses=(0.05,), cancel=lambda: time.monotonic() > stop)
            self.assertEqual((Path(folder) / "x").read_bytes(), DATA)
        self.assertEqual(asked, ["https://pages.test/", "https://files.test/"])
        way, refused = downloads._Way.to("https://pages.test/"), ssl.SSLCertVerificationError(1, "again")
        refused.host = "files.test"
        with mock.patch.object(downloads, "ask_windows") as ask:
            way.ask(cert=refused)  # each of them at most every ten minutes
            way.ask(cert=None)
        ask.assert_not_called()


def hold_without_delete(path):
    """Open a file as a virus scanner does: others may read and write it, but not rename it."""
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32")
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                wintypes.DWORD, wintypes.HANDLE]
    return k32.CreateFileW(str(path), 0x80000000, 1 | 2, None, 3, 0, None)


def close_handle(handle):
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32")
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle(handle)


if __name__ == "__main__":
    unittest.main()
