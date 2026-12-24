# SPDX-License-Identifier: Apache-2.0
"""Evenings on which everything is cut off: the worker is killed, the line goes, answers are wrong, the person pauses, asks
for a part first, starts the program anew, and closes every window for a while. However it goes, in the end all is there.

The suite plays three fixed evenings. Forty others, before a release:

    python tests/test_setup_cuts.py 100 140
"""

from __future__ import annotations

import hashlib
import json
import random
import subprocess
import sys
import tempfile
import time
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "gimp-roodini")]
from roodini.config import ENGINE_FOLDER, ENGINE_STATE_FILE, engine_state  # noqa: E402
from roodini.setup_state import ENGINE, Host, Looks, Wish, key_of, press  # noqa: E402
from roodini.shared_files import read_json, write_json  # noqa: E402
from tests.setup_world import ARCHIVE, MB, MODELS, Line, World, make_stock  # noqa: E402

BAD_LINE = {"cut": 0.15, "reset": 0.12, "silence": 0.06, "page": 0.06, "busy": 0.06}
EVENTS = ("kill", "line", "pause", "restart", "leave", "first")


def play(stock: Path, seed: int, most: float = 0.05, limit: float = 300.0) -> tuple[list[str], str]:
    """One evening. What went wrong (nothing, it is hoped), and a line about it. ``most``: the share that may be loaded
    twice."""
    with tempfile.TemporaryDirectory() as folder:
        return _play(stock, Path(folder) / "Zofia Węgłowska", seed, most, limit)


def _play(stock: Path, folder: Path, seed: int, most: float, limit: float) -> tuple[list[str], str]:
    rnd, base, place = random.Random(seed), folder / "roodini", folder / "drive D" / "Roodini" / "ComfyUI"
    (base / "tasks").mkdir(parents=True)
    write_json(base / "config.json", {"comfy_dir": str(place / ENGINE_FOLDER)})
    line = Line(stock, BAD_LINE, rate=3 * MB, seed=seed)  # slow enough for a dozen events
    entries = World(stock, line.url).entries
    workers: list[subprocess.Popen] = []
    count, wrong, order = Counter(), [], []

    def alive() -> list[subprocess.Popen]:
        return [p for p in workers if p.poll() is None]

    def wake() -> None:
        with open(folder / "errors.txt", "ab") as errors:
            workers.append(subprocess.Popen(
                [sys.executable, "-B", str(Path(__file__).with_name("setup_world.py")), str(base), str(stock), str(line.port)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=errors,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ))

    def queue(task: dict) -> None:
        write_json(base / "tasks" / f"{task['id']}.json", task)

    wish, looks, host = Wish(made=time.time(), engine_dir=str(place), build="nvidia", models=list(MODELS)), Looks(), Host(base)
    wish.save(base)
    if not host.take():
        wrong.append("no window could show it")
    began = now = time.monotonic()
    event, unpause, line_back, window_back = began + rnd.uniform(0.4, 1.6), 0.0, 0.0, 0.0
    while now - began < limit and not wish.finished and not wrong:
        now = time.monotonic()
        if window_back:  # nobody looks, queues or wakes
            if now < window_back:
                time.sleep(0.1)
                continue
            window_back = 0.0
            if not host.take():
                wrong.append("the window that came back was turned away")
            wish, looks = Wish.load(base), Looks()
            unpause = now + 0.1 if wish.paused else 0.0
        items = looks.go_on(wish, base, entries, str(place / ENGINE_FOLDER), queue, wake)
        if sum(i.state in ("running", "waiting") for i in items) > 1:
            wrong.append(f"at once: {items}")
        for item in items:
            if item.state == "done" and item.key not in order:
                order.append(item.key)
                if order[0] != ENGINE:
                    wrong.append(f"{item.key} before the engine")
            elif item.state == "failed":  # what a person does: Try again
                press(wish, base, item.key)
                count["again: " + item.why] += 1
        if line_back and now > line_back:
            line.down, line_back = False, 0.0
        if unpause and now > unpause:
            wish.paused, unpause = False, 0.0
            wish.save(base)
        if now > event and not wish.finished:
            event, what = now + rnd.uniform(0.15, 1.2), rnd.choice(EVENTS)
            waits = [i.key for i in items if i.state not in ("done", "removed") and i.key != ENGINE]
            if what == "kill" and alive():
                for p in alive():
                    p.kill()
            elif what == "line" and not line_back:
                line.down, line_back = True, now + rnd.uniform(0.3, 1.0)
            elif what == "pause" and not unpause:
                wish.paused, unpause = True, now + rnd.uniform(0.3, 1.0)
                wish.save(base)
            elif what == "restart":  # only the files are left
                wish, looks = Wish.load(base), Looks()
                unpause = now + 0.1 if wish.paused else 0.0
            elif what == "leave" and count[what] < 3:
                host.leave()
                window_back = now + rnd.uniform(0.5, 2.5)  # the worker waits for one second here
            elif what == "first" and waits:
                wish.first = rnd.choice(waits)
                wish.save(base)
            else:
                continue
            count[what] += 1
        time.sleep(0.12)
    took = time.monotonic() - began
    host.leave()
    for p in workers:  # the last one goes home by itself
        try:
            p.wait(60)
        except subprocess.TimeoutExpired:
            wrong.append("a worker did not go home")
            p.kill()
            p.wait()
    line.close()

    facts = json.loads((stock / "facts.json").read_text(encoding="utf-8"))
    if not wish.finished:
        wrong.append(f"not finished after {limit:.0f} s: {[(i.key, i.state, i.why) for i in items]}")
    for name in MODELS:
        path = place / ENGINE_FOLDER / "ComfyUI/models/checkpoints" / f"{name}.safetensors"
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != facts[name][1]:
            wrong.append(f"{name} is not right")
    if engine_state(place).get("step") != "done":
        wrong.append(f"the engine: {engine_state(place)}")
    done = Counter(key_of(h) for h in read_json(base / "tasks-status.json").get("history") or [] if h.get("state") == "done")
    wrong += [f"{key} was finished {n} times" for key, n in done.items() if n > 1]
    left = [p.name for p in place.iterdir() if p.name not in (ENGINE_FOLDER, ENGINE_STATE_FILE, ".roodini.lock")]
    left += [p.name for p in (base / "tasks").iterdir()]
    if left:
        wrong.append(f"left over: {left}")
    need = facts[ARCHIVE][0] + sum(facts[name][0] for name in MODELS)
    twice = line.sent / need - 1
    if twice > most:
        wrong.append(f"{twice:.0%} were loaded twice")
    told = (f"evening {seed}: {took:.1f} s, {len(workers)} workers, {sum(line.met.values())} bad answers, {twice:.0%} loaded twice, "
            f"{dict(sorted(count.items()))}")
    if wrong:
        errors = (folder / "errors.txt").read_text(encoding="utf-8", errors="replace") if (folder / "errors.txt").exists() else ""
        log = (base / "roodini.log").read_text(encoding="utf-8", errors="replace") if (base / "roodini.log").exists() else ""
        told += f"\n{errors[-3000:]}\n{log[-6000:]}"
    return wrong, told


class CutsTests(unittest.TestCase):
    def test_three_evenings(self):
        print(__doc__.strip().splitlines()[-1].strip() + "   plays forty others", file=sys.stderr)
        with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(3) as pool:
            stock = make_stock(Path(folder) / "stock")
            # What is under way at a cut is lost. That is more on a computer that has other tests to run as well.
            for wrong, told in pool.map(lambda seed: play(stock, seed, most=0.25), (1, 2, 3)):
                print(told.splitlines()[0], file=sys.stderr)
                self.assertEqual(wrong, [], told)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        unittest.main()
    first, last = int(sys.argv[1]), int(sys.argv[2])
    with tempfile.TemporaryDirectory() as folder_, ThreadPoolExecutor(6) as pool_:
        stock_, bad = make_stock(Path(folder_) / "stock"), 0
        for wrong_, told_ in pool_.map(lambda seed: play(stock_, seed), range(first, last)):
            bad += bool(wrong_)
            print("BAD" if wrong_ else "ok ", told_, *wrong_, flush=True)
    print(f"{last - first - bad} of {last - first} ended well")
    raise SystemExit(bool(bad))
