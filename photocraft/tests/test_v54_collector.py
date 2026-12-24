# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.54, what a closed card leaves behind.

1. Python's garbage collection in the running program (Bar.run, Bar._tidy) is on Tk's thread alone. A closed card leaves
   cycles with variables and pictures of Tk's in them, and each of those that another thread frees asks Tk's thread to
   delete it and waits there for the answer.
2. Nothing of a closed card stays in memory: what watched its variables goes with it (ui.follow).

Windows of Tk's own, no PhotoCraft."""

import gc
import queue
import sys
import threading
import time
import unittest
import weakref
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT.parent / "gimp-roodini")]

import test_canvas_expand  # noqa: E402
import test_canvas_results  # noqa: E402
from roodini_photocraft import bar as bar_module  # noqa: E402
from roodini_photocraft import canvas_expand, canvas_results, canvas_select, canvas_tools, menu, ui  # noqa: E402

MANY = 20 * gc.get_threshold()[0]  # new objects: the collector starts among them where it is on


class OnTksThread(unittest.TestCase):
    def setUp(self):
        gc.collect()  # what earlier tests left, here on its own thread
        if gc.isenabled():
            self.addCleanup(gc.enable)
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"no display: {exc}")
        root.withdraw()
        self.bar = bar = bar_module.Bar.__new__(bar_module.Bar)
        bar.root, bar.calls, bar.canvas_bars, bar.tether = root, queue.Queue(), Mock(), Mock()
        bar._mac_shortcut = None
        for name in ("_mind_the_front", "_follow", "_update", "_save_prefs"):
            setattr(bar, name, Mock())
        self.addCleanup(self.close)

    def close(self):
        root, self.bar = self.bar.root, None
        for job in root.tk.splitlist(root.tk.call("after", "info")):
            root.after_cancel(job)
        root.destroy()
        del root
        gc.collect()

    def run_until(self, done):
        """The program's own loop and its tick, until ``done()`` or for ten seconds."""
        bar, end = self.bar, time.monotonic() + 10

        def look():
            if done() or time.monotonic() > end:
                bar.root.quit()
            else:
                bar.root.after(20, look)

        bar.root.after(1, bar._tick)
        bar.root.after(20, look)
        with patch.object(bar_module, "sys", SimpleNamespace(platform="here")):  # nothing of a Mac's menu
            bar.run(lambda: True)
        self.assertTrue(done(), "not within ten seconds")

    def test_no_other_thread_collects(self):
        started, kept = [], []

        def told(phase, _info):
            if phase == "start":
                started.append(threading.current_thread())

        def work():  # as every look at PhotoCraft does, and every job
            kept.extend([] for _ in range(MANY))

        gc.callbacks.append(told)
        self.addCleanup(gc.callbacks.remove, told)
        worker = threading.Thread(target=work)
        self.bar.root.after(5, worker.start)
        self.run_until(lambda: len(kept) == MANY and started)
        worker.join()
        self.assertEqual(set(started), {threading.main_thread()})  # it goes on, and only there

    def test_a_closed_card_never_makes_the_bars_and_the_watch_wait_for_each_other(self):
        # The watch keeps each look under its lock, and Tk's thread takes that lock several times in every tick.
        watcher, tick = menu.Watcher(Mock(), Mock()), threading.Event()
        freed, kept, stuck = [], [], []

        class Variable(tk.StringVar):
            def __del__(self):
                freed.append(threading.current_thread())
                super().__del__()

        class Info(menu.DocInfo):
            def snapshot(self):
                if threading.current_thread() is not threading.main_thread():
                    tick.wait(5)  # Tk's thread is in the middle of a tick
                    kept.extend([] for _ in range(MANY))  # what many looks make: in one of them it is collected
                return super().snapshot()

        def look():
            try:
                watcher._keep(0.0)
            except RuntimeError:  # ``let_go`` took the lock from it
                pass

        def let_go():
            stuck.append("Tk's thread waits for the watch's lock, and the watch for Tk's thread")
            watcher.lock.release()

        watcher.info = Info()
        watch, rescue = threading.Thread(target=look), threading.Timer(3, let_go)

        def update():
            if watch.ident is None:  # the first tick
                card = [Variable(self.bar.root)]
                card.append(card)
                del card  # closed
                watch.start()
                rescue.start()
                tick.set()
                time.sleep(0.2)
                watcher.snapshot()
                rescue.cancel()

        self.bar._update.side_effect = update
        self.run_until(lambda: freed)
        watch.join(5)
        self.assertEqual(stuck, [])
        self.assertEqual(freed, [threading.main_thread()])


class Closed(unittest.TestCase):
    def let_go(self, rig, make):
        """``make`` builds a part on the body of the ``rig``'s card; after that is closed nothing holds the part."""
        rig.setUp()
        try:
            part = weakref.ref(make(rig.card))
            rig.root.update_idletasks()
            vars(rig).pop("card").body.destroy()
            gc.collect()
            self.assertIsNone(part())
        finally:
            rig.doCleanups()

    def test_the_expand_card(self):
        def make(card):
            panel = canvas_expand._Expand(card)
            rig.load.reset_mock()  # it keeps what it was called with
            return panel

        rig = test_canvas_expand.CardTests("test_controls_and_dispatch")
        self.let_go(rig, make)

    def test_the_results_card(self):
        def make(card):
            card.closed = False
            return canvas_results._Results(card)

        self.let_go(test_canvas_results.ReviewTests("setUp"), make)

    def test_a_check_box(self):
        self.let_go(test_canvas_expand.CardTests("test_controls_and_dispatch"),
                    lambda card: ui.Checkbox(card.body, "Global"))

    def test_the_number_of_grow(self):
        def make(card):
            card.ws.pixels, card.ws._amount, card.close = 4, Mock(), Mock()
            canvas_tools.pixels(card)
            return card.body.winfo_children()[-1]

        self.let_go(test_canvas_expand.CardTests("test_controls_and_dispatch"), make)

    def test_the_sliders_of_refine(self):
        def make(card):
            panel = SimpleNamespace(saving=False, loading=False, base=None)
            return canvas_select._slider(card.body, "Expand", 40, 1, panel)

        self.let_go(test_canvas_expand.CardTests("test_controls_and_dispatch"), make)


if __name__ == "__main__":
    unittest.main()
