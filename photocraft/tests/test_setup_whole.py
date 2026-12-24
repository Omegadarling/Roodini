# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""One whole setup with everything that is real about it: the buttons of ``Setup``, the worker in a process of its own, the steps that
put an engine in place. Made up are the computer, a small engine, four small models and their publisher on 127.0.0.1. Everything lies
in a temporary folder, and no window opens.

The suite plays it once, on a good line. Evenings on which the worker is killed, the line goes, and PhotoCraft is closed and opened
again, before a release:

    python photocraft/tests/test_setup_whole.py 1 9
"""

import hashlib
import importlib.util
import os
import random
import subprocess
import sys
import tempfile
import time
import unittest
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
WORLD = ROOT / "tests" / "setup_world.py"  # the worker's own tests are played in it too
sys.path[:0] = [p for p in (str(ROOT / "photocraft"), str(Path(__file__).parent)) if p not in sys.path]
import test_setup_run as run  # noqa: E402
from roodini_photocraft import setup_run  # noqa: E402

from roodini import app as app_module  # noqa: E402
from roodini import setup_state  # noqa: E402
from roodini.config import engine_state  # noqa: E402
from roodini.setup_state import Wish  # noqa: E402
from roodini.shared_files import held, read_json  # noqa: E402

BAD_LINE = {"cut": 0.12, "reset": 0.1, "silence": 0.04, "page": 0.04, "busy": 0.04}
SMALL, PEOPLE, SELECT, CHANGE = "lama-big", "rorem-sdxl", "wevisone-vl-2b-int8", "dreamshaper-8-inpainting"
EVENTS = ("kill", "line", "pause", "away", "first", "open", "close", "details", "again")


def the_world():
    spec = importlib.util.spec_from_file_location("roodini_setup_world", WORLD)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


sw = the_world() if WORLD.is_file() else None


@unittest.skipUnless(sw, "tests/setup_world.py comes with the worker's part")
class Whole(run.World):
    seed, stock = 0, None  # seed 0: a good line, and nobody disturbs it

    def setUp(self):
        if self.stock is None:
            folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
            self.addCleanup(folder.cleanup)
            self.stock = sw.make_stock(Path(folder.name) / "stock")
        self.rnd, self.workers, self.seen = random.Random(self.seed), [], []
        self.line = sw.Line(self.stock, BAD_LINE if self.seed else {}, rate=(4 if self.seed else 40) * sw.MB, seed=self.seed)
        self.addCleanup(self.line.close)
        self.small = sw.World(self.stock, self.line.url)
        super().setUp()
        for patcher in self.small.stand_ins():
            self.patch(patcher)
        for name, value in (("SHOWN", 0.2), ("RESTING", 0.3), ("TICK", 0.05)):
            self.patch(patch.object(setup_run, name, value))
        self.addCleanup(self.kill)

    def make_app(self):
        app = app_module.App(interactive=False, io=SimpleNamespace(profile_dir=lambda: str(self.profile), message=lambda *_: None), runner_cls=object)
        larger = self.small.entry(SELECT)  # for Select too, but this computer's card is too small for it
        larger = replace(larger, id="wevisone-vl-2b-bf16", min_vram_gb=99, files=tuple(replace(f, dest="checkpoints/larger.safetensors") for f in larger.files))
        app.catalog = [*self.small.entries, larger]
        app.server._spawn_detached = self.spawn
        self.addCleanup(self.close_log, app.log)
        return app

    def spawn(self, _cmd):
        with open(self.root / "errors.txt", "ab") as errors:
            self.workers.append(subprocess.Popen([sys.executable, "-B", str(WORLD), str(self.base), str(self.stock), str(self.line.port)], stdin=subprocess.DEVNULL,
                                                 stdout=subprocess.DEVNULL, stderr=errors, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))

    def kill(self):
        for p in self.workers:
            if p.poll() is None:
                p.kill()
                p.wait()

    # ---- what is to be seen

    def told(self):
        """What a failure has to say: the screens, the queue, and the end of both logs."""
        ends = [f"seen: {self.seen[-25:]}", f"tasks: {[p.name for p in (self.base / 'tasks').glob('*')]}",
                f"status: { {k: x for k, x in read_json(self.base / 'tasks-status.json').items() if k != 'history'} }"]
        for path in (self.root / "errors.txt", self.base / "roodini.log"):
            ends.append(path.read_text(encoding="utf-8", errors="replace")[-5000:] if path.exists() else "")
        return "\n".join(ends)

    def note(self, setup):
        view = setup.view()
        now = view.key if view else "", setup.bar_line()
        if self.seen[-1:] != [now]:
            self.seen.append(now)
        self.assertNotIn(now[0], ("fault", "unknown", "damaged", "taken"), self.told())

    def until(self, setup, reached, what, limit=90.0, each=lambda: None):
        end = time.monotonic() + limit
        while not reached():
            self.note(setup)
            each()
            if time.monotonic() > end:
                self.fail(f"never: {what}\n{self.told()}")
            time.sleep(0.05)

    def screen(self, setup, key):
        return lambda: setup.view() is not None and setup.view().key == key

    def file(self, model):
        return self.comfy / "ComfyUI" / "models" / "checkpoints" / f"{model}.safetensors"

    def right(self, *models):
        try:
            return all(hashlib.sha256(self.file(m).read_bytes()).hexdigest() == self.small.facts[m][1] for m in models or sw.MODELS)
        except OSError:  # it is not there, or is being replaced just now
            return False

    def finished(self):
        wish = Wish.load(self.base)
        return bool(wish and wish.finished)

    def idle(self):
        return not list((self.base / "tasks").glob("*.json")) and not self.current()

    def current(self):
        return read_json(self.base / "tasks-status.json").get("current") or {}

    def history(self, kind):
        return [h for h in read_json(self.base / "tasks-status.json").get("history") or [] if h["type"] == kind and h["state"] == "done"]

    # ---- the evening

    def test_from_the_press_to_taking_it_off(self):
        setup = self.make()
        self.assertTrue(setup.start(0))
        self.until(setup, self.screen(setup, "plan"), "the question", 20)
        self.assertEqual((self.line.seen, self.workers), ([], []), "nothing is loaded before the press")
        setup.act("start")
        for task in ("sky", "person", "own"):
            setup.lesson(task, "done")
        setup = self.disturbed(setup) if self.seed else setup
        self.until(setup, lambda: self.finished() and self.idle(), "everything is here", 150)
        self.assertTrue(self.right())
        self.assertEqual(engine_state(self.place).get("step"), "done")
        self.twice = self.line.sent / sum(size for size, _sha in self.small.facts.values()) - 1
        self.check(setup)
        self.repair(setup)
        self.one_part_off_and_on(setup)
        self.take_off(setup)

    def disturbed(self, setup):
        """Until all is here, something happens every second. The Setup that is there in the end."""
        self.count, now = Counter(), time.monotonic()
        event, line, pause, away, end = now + self.rnd.uniform(0.4, 1.5), 0.0, 0.0, 0.0, now + 150
        while not self.finished():
            self.note(setup)
            time.sleep(0.05)
            now = time.monotonic()
            self.assertLess(now, end, self.told())
            if line and now > line:
                self.line.down, line = False, 0.0
            if pause and now > pause and not away:
                setup.act("go_on")
                pause = 0.0
            if away and now > away:  # PhotoCraft is opened again
                away, setup = 0.0, self.make(self.make_app())
                self.assertTrue(setup.start(3.0), "the lock is still held")
            if now < event or away:
                continue
            event, what, view = now + self.rnd.uniform(0.2, 1.4), self.rnd.choice(EVENTS), setup.view()
            if what == "kill" and any(p.poll() is None for p in self.workers):
                self.kill()
            elif what == "line" and not line:
                self.line.down, line = True, now + self.rnd.uniform(0.3, 1.2)
            elif what == "pause" and not pause:
                setup.act("pause")
                pause = now + self.rnd.uniform(0.3, 1.2)
            elif what == "away" and self.count[what] < 3:
                setup.leave()
                away = now + self.rnd.uniform(0.2, 2.0)
            elif what == "first":
                setup.act("first", self.rnd.choice(("small", "people", "select", "change")))
            elif what == "open":
                setup.open(self.rnd.choice(("", "what", "ways")))
            elif what in ("close", "details") and view:
                setup.act(what)
            elif what == "again" and view and view.main and view.main[0] in ("again", "now", "redo"):
                setup.act(view.main[0])
            else:
                continue
            self.count[what] += 1
        self.line.down, self.line.faults = False, {}
        if away:
            setup = self.make(self.make_app())
            self.assertTrue(setup.start(3.0))
        setup.act("go_on")
        return setup

    def check(self, setup):
        """"Check everything" finds a damaged file, which is loaded again. The second time all is well."""
        self.file(CHANGE).write_bytes(b"?" * self.file(CHANGE).stat().st_size)
        setup.act("check")
        self.until(setup, lambda: self.right(CHANGE) and self.idle(), "the damaged file is whole again")
        self.assertTrue(setup.settle(10))
        tests = len(self.history("setup_comfy"))
        setup.act("check")
        self.until(setup, self.screen(setup, "check"), "its page", 10)

        def every_tool_works():
            for model in setup.untested():
                setup.tried(model, {"ok": True, "seconds": 1.0, "why": ""})

        self.until(setup, self.screen(setup, "checked"), "all is well", 40, every_tool_works)
        self.assertGreater(len(self.history("setup_comfy")), tests, "the engine was tested once more")
        setup.act("close")

    def repair(self, setup):
        """The engine comes anew. The models and what is hers are put into it."""
        main, hers = self.comfy / "ComfyUI" / "main.py", self.comfy / "ComfyUI" / "output" / "mine.png"
        hers.parent.mkdir(parents=True, exist_ok=True)
        hers.write_bytes(b"mine")
        main.write_text("raise SystemExit('broken')", encoding="utf-8")
        before, sent = engine_state(self.place)["tested"], self.line.sent
        setup.open("service")
        setup.act("repair")
        self.until(setup, lambda: (engine_state(self.place).get("tested") or 0) > before and engine_state(self.place).get("step") == "done" and self.idle(), "a new engine")
        self.assertEqual((main.read_text(encoding="utf-8"), hers.read_bytes(), self.right()), (sw.ENGINE_MAIN, b"mine", True))
        self.assertLess(self.line.sent - sent, 1.05 * self.small.facts[sw.ARCHIVE][0], "no model is loaded a second time")
        self.assertTrue(setup.settle(10))

    def one_part_off_and_on(self, setup):
        setup.open()
        setup.act("remove", "people")
        self.until(setup, lambda: not self.file(PEOPLE).exists() and self.idle(), "the part is off", 30)
        time.sleep(0.6)
        self.assertFalse(self.file(PEOPLE).exists(), "it does not come back by itself")
        sent = self.line.sent
        setup.act("get", "people")
        self.until(setup, lambda: self.right(PEOPLE) and self.idle(), "it is here again", 40)
        self.assertLess(self.line.sent - sent, 1.05 * self.small.facts[PEOPLE][0], "nothing else is loaded")

    def take_off(self, setup):
        """In the middle of a download. What is hers stays, and the next setup puts it back into its place."""
        setup.act("remove", "select")
        self.until(setup, lambda: not self.file(SELECT).exists() and self.idle(), "one part is off", 30)
        self.line.rate = 1.5 * sw.MB
        setup.act("get", "select")
        self.until(setup, lambda: self.current().get("model_id") == SELECT, "it loads", 30)
        setup.open("off")
        setup.act("off_yes")
        self.until(setup, self.screen(setup, "gone"), "the AI is off")
        self.assertEqual((self.place / "kept" / "output" / "mine.png").read_bytes(), b"mine")
        self.assertFalse(held(self.base / setup_state.WORKER_LOCK), "the worker went home")
        time.sleep(0.8)
        self.assertEqual(([p.name for p in self.place.iterdir()], list((self.base / "tasks").glob("*"))), (["kept"], []), "nothing comes back by itself")
        self.line.rate = 40 * sw.MB
        setup.act("close")
        self.assertTrue(setup.settle(10))
        setup.open()
        self.until(setup, self.screen(setup, "plan"), "the question again", 20)
        setup.act("start")
        self.until(setup, lambda: self.finished() and self.idle(), "a second setup")
        self.assertTrue(self.right())
        self.assertEqual((self.comfy / "ComfyUI" / "output" / "mine.png").read_bytes(), b"mine")


def evening(seed, stock):
    case = Whole("test_from_the_press_to_taking_it_off")
    case.seed, case.stock = seed, Path(stock)
    with open(os.devnull, "w", encoding="utf-8") as nowhere:
        out = unittest.TextTestRunner(stream=nowhere, verbosity=0).run(case)
    for _case, text in out.failures + out.errors:
        print(f"BAD evening {seed}\n{text[-9000:]}", flush=True)
    if out.wasSuccessful():
        print(f"ok  evening {seed}: {dict(sorted(case.count.items()))}, {len(case.workers)} workers, {case.twice:.0%} loaded twice", flush=True)
    return out.wasSuccessful()


if __name__ == "__main__":
    if len(sys.argv) < 3:
        unittest.main()
    seeds = range(int(sys.argv[1]), int(sys.argv[2]))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as there:
        ready = str(sw.make_stock(Path(there) / "stock"))
        with ProcessPoolExecutor(min(8, len(seeds))) as pool:
            good = sum(pool.map(evening, seeds, [ready] * len(seeds)))
    print(f"{good} of {len(seeds)} evenings ended well")
    raise SystemExit(good < len(seeds))
