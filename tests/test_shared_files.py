# SPDX-License-Identifier: Apache-2.0
"""Small files that two processes share (roodini.shared_files): whole writes, patient reads, and the lock."""

import errno
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from roodini import shared_files
from roodini.shared_files import claim, drop, held, hold, move, read_json, write_json

CORE = str(Path(shared_files.__file__).resolve().parents[1])
HOLDER = "import sys, time; sys.path.insert(0, sys.argv[1]); from roodini.shared_files import hold; f = hold(sys.argv[2]); print('has' if f else 'no', flush=True); time.sleep(60)"


class Files(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "setup.json"

    def test_what_is_written_is_read(self):
        write_json(self.path, {"a": 1, "way": "Jörg"})
        self.assertEqual(read_json(self.path), {"a": 1, "way": "Jörg"})
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ["setup.json"])

    def test_missing_broken_or_no_object_is_empty(self):
        self.assertEqual(read_json(self.path), {})
        for text in ("", "{", "[1]", "null"):
            self.path.write_text(text, encoding="utf-8")
            began = time.monotonic()
            self.assertEqual(read_json(self.path), {}, text)
            self.assertLess(time.monotonic() - began, 0.3, "a broken file stays broken: no long wait on the screen's thread")

    def test_a_write_that_windows_refuses_is_tried_again(self):
        real, refused = shared_files.os.replace, []

        def replace(a, b):
            if len(refused) < 3:
                refused.append(b)
                raise PermissionError(5, "in use")
            real(a, b)

        with mock.patch.object(shared_files.os, "replace", side_effect=replace):
            write_json(self.path, {"a": 2})
        self.assertEqual((len(refused), read_json(self.path)), (3, {"a": 2}))

    def test_one_that_stays_refused_is_told_and_leaves_the_old_file(self):
        write_json(self.path, {"a": 1})
        with (mock.patch.object(shared_files.os, "replace", side_effect=PermissionError(5, "in use")),
              mock.patch.object(shared_files.time, "sleep"), self.assertRaises(PermissionError)):
            write_json(self.path, {"a": 2})
        self.assertEqual(read_json(self.path), {"a": 1})

    def test_the_file_beside_it_may_be_looked_at_too(self):
        real, refused = open, []

        def scanned(path, mode="r", *a, **k):
            if str(path).endswith(".tmp") and len(refused) < 3:
                refused.append(path)
                raise PermissionError(13, "in use")
            return real(path, mode, *a, **k)

        with mock.patch("builtins.open", scanned):
            write_json(self.path, {"a": 3})
        self.assertEqual((len(refused), read_json(self.path)), (3, {"a": 3}))

    def test_what_must_outlive_a_power_cut_is_on_the_drive_before_it_gets_its_name(self):
        steps, sync, replace = [], os.fsync, os.replace
        with mock.patch.object(os, "fsync", lambda fd: steps.append("written") or sync(fd)), \
                mock.patch.object(os, "replace", lambda a, b: steps.append("named") or replace(a, b)):
            write_json(self.path, {"a": 1})
            write_json(self.path, {"a": 2}, sync=False)
        self.assertEqual(steps, ["written", "named", "named"])

    def test_two_writers_of_one_file_do_not_share_the_one_beside_it(self):
        with mock.patch.object(shared_files, "move") as moved:
            write_json(self.path, {}, shared=True)
            other = threading.Thread(target=write_json, args=(self.path, {}), kwargs={"shared": True})
            other.start()
            other.join(10)
        names = [call.args[0].name for call in moved.call_args_list]
        self.assertTrue(all(str(os.getpid()) in name for name in names))
        self.assertEqual(len(set(names)), 2, "two threads of one process are two writers")

    def test_what_is_held_for_a_moment_is_moved_and_deleted_all_the_same(self):
        for action in (lambda: move(self.path, self.path.with_name("b")), lambda: drop(self.path)):
            self.path.write_text("x", encoding="utf-8")
            refused, real = [], {"replace": shared_files.os.replace, "unlink": Path.unlink}

            def held_for_now(*args, _name, _refused=refused, _real=real, **kw):
                if len(_refused) < 3:
                    _refused.append(_name)
                    raise PermissionError(5, "in use")
                return _real[_name](*args, **kw)

            with mock.patch.object(shared_files.os, "replace", lambda *a, _h=held_for_now: _h(*a, _name="replace")), \
                    mock.patch.object(Path, "unlink", lambda *a, _h=held_for_now, **k: _h(*a, _name="unlink", **k)):
                action()
            self.assertEqual(len(refused), 3)
            self.assertFalse(self.path.exists())

    def test_what_stays_held(self):
        self.path.write_text("x", encoding="utf-8")
        with mock.patch.object(Path, "unlink", side_effect=PermissionError(5, "in use")), \
                mock.patch.object(shared_files.time, "sleep"):
            self.assertFalse(drop(self.path))
        self.assertTrue(drop(self.path))
        self.assertTrue(drop(self.path))  # what is not there is gone

    def test_a_claimed_file_can_still_be_read_and_written_by_everybody(self):
        self.path.write_bytes(b"12")
        with open(self.path, "rb+") as mine, open(self.path, "rb+") as other:
            self.assertTrue(claim(mine.fileno()))
            self.assertFalse(claim(other.fileno()))
            with open(self.path, "ab") as writer:
                writer.write(b"345")
            self.assertEqual(self.path.read_bytes(), b"12345")
        with open(self.path, "rb+") as next_one:
            self.assertTrue(claim(next_one.fileno()))

    def test_a_folder_that_knows_no_locks(self):
        """The holder's number stands in the file then. What ``hold`` gives is used in the same way."""
        with mock.patch.object(shared_files, "_claim", return_value=None):
            mine = shared_files.hold(self.path, 0)
            self.assertEqual((mine.closed, shared_files.held(self.path)), (False, True))
            self.assertIsNone(shared_files.hold(self.path, 0))
            mine.close()
            self.assertEqual((mine.closed, shared_files.held(self.path)), (True, False))

    def test_a_file_that_is_being_replaced_is_not_taken_for_none(self):
        """Windows takes the old file away a little before the new one has its name: 4 of 160 runs of the test below, under
        load. Whoever took that for "nothing there" forgot what was being loaded."""
        for name in ("status.json.tmp", "status.json.4711-12.tmp"):
            with self.subTest(name):
                path, new = self.path.with_name("status.json"), self.path.with_name(name)
                path.unlink(missing_ok=True)
                new.write_text('{"n": 7}', encoding="utf-8")
                comes = threading.Timer(0.06, os.replace, (new, path))
                comes.start()
                self.assertEqual(read_json(path), {"n": 7})
                comes.join()

    def test_a_file_that_is_not_there_is_said_at_once(self):
        since = time.monotonic()
        self.assertEqual(read_json(self.path.with_name("nobody.json")), {})
        self.assertLess(time.monotonic() - since, 0.3)
        self.path.with_name("left.json.tmp").write_text("{", encoding="utf-8")  # its writer was killed
        self.assertEqual(read_json(self.path.with_name("left.json"), tries=3), {})

    def test_reader_and_writer_at_the_same_time(self):
        write_json(self.path, {"n": 0})
        wrong, stop = [], threading.Event()

        def read():
            last = 0
            while not stop.is_set():
                n = read_json(self.path).get("n")
                if n is None or n < last:
                    wrong.append(n)
                last = n or last
                time.sleep(0.002)  # nobody looks without a pause; that would keep every writer out

        readers = [threading.Thread(target=read, daemon=True) for _ in range(3)]
        for r in readers:
            r.start()
        try:
            for n in range(1, 120):
                write_json(self.path, {"n": n, "more": "x" * 5000})
        finally:
            stop.set()
            for r in readers:
                r.join(10)
        self.assertEqual(wrong, [])
        self.assertEqual(json.loads(self.path.read_text("utf-8"))["n"], 119)


class Lock(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "sub" / "tasks.lock"

    def other(self):
        """Another process that asks for the lock and keeps it."""
        p = subprocess.Popen([sys.executable, "-B", "-c", HOLDER, CORE, str(self.path)], stdout=subprocess.PIPE, text=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait, 10)
        self.addCleanup(p.kill)
        return p, p.stdout.readline().strip()

    def test_nobody_holds_it_and_a_look_makes_no_file(self):
        self.assertFalse(held(self.path))
        self.assertFalse(self.path.exists())

    def test_one_holder_until_it_closes(self):
        mine = hold(self.path)
        self.assertIsNotNone(mine)
        self.assertTrue(held(self.path))
        self.assertEqual(self.other()[1], "no")
        mine.close()
        self.assertFalse(held(self.path))

    def test_a_killed_holder_frees_it(self):
        p, said = self.other()
        self.assertEqual(said, "has")
        self.assertTrue(held(self.path))
        self.assertIsNone(hold(self.path, wait=0.05))
        p.kill()
        p.wait(10)
        mine = hold(self.path, wait=2)
        self.assertIsNotNone(mine)
        mine.close()

    def test_a_look_never_turns_a_holder_away(self):
        self.path.parent.mkdir(parents=True)
        self.path.touch()
        stop = threading.Event()

        def look():
            while not stop.is_set():
                held(self.path)
                time.sleep(0.001)

        lookers = [threading.Thread(target=look, daemon=True) for _ in range(3)]
        for t in lookers:
            t.start()
        try:
            for _ in range(60):
                mine = hold(self.path)
                self.assertIsNotNone(mine)
                mine.close()
        finally:
            stop.set()
            for t in lookers:
                t.join(10)


class WithoutLocks(unittest.TestCase):
    """A file system that knows no locks, as some network folders: nobody can be asked there, and that is not somebody."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "tasks.lock"
        if os.name == "nt":
            import msvcrt as system

            name, error = "locking", OSError(errno.EINVAL, "Invalid argument")
        else:
            import fcntl as system

            name, error = "flock", OSError(errno.ENOLCK, "No locks available")
        patch = mock.patch.object(system, name, side_effect=error)
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_holders_number_does_it_there(self):
        mine = hold(self.path)
        self.assertEqual(self.path.read_text("ascii"), str(os.getpid()))
        self.assertTrue(held(self.path))
        self.assertTrue(held(self.path), "a look does not take the number away")
        self.assertIsNone(hold(self.path, wait=0.05))
        mine.close()
        self.assertFalse(held(self.path))
        with hold(self.path):
            self.assertTrue(held(self.path))
        self.assertFalse(held(self.path))

    def test_the_number_of_a_process_that_is_gone_counts_for_nothing(self):
        for text in ("999999", "", "x", "-5"):
            self.path.write_text(text, "ascii")
            self.assertFalse(held(self.path), text)
            hold(self.path).close()

    def test_a_download_there_is_not_taken_for_somebody_elses(self):
        with open(self.path, "wb") as f:
            self.assertTrue(claim(f.fileno()))


if __name__ == "__main__":
    unittest.main()
